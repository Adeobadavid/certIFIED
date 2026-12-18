"""Core course workflow automation for the Thinkific YEP course.

Executes one participant session end to end:

1. **register_or_login** - create the participant account (probe26 recipe)
2. **enter_course**      - enrol into the free course, land on the player
3. **complete_lessons**  - harvest the curriculum and complete every item
                           chapter by chapter (prerequisite gated), in
                           parallel within a chapter using forked pages
4. **assessments / surveys** - verified summaries of the inline work
5. **certificate**        - click GET YOUR CERTIFICATE, snapshot the
                           certificate element (never the PDF)
6. **finalize**          - persist the evidence + certificate record

All site interaction lives in :mod:`.thinkific`; this module owns the
stage trace, retries, diagnostics and evidence.
"""
from __future__ import annotations

import asyncio
import os
import re
import time

from .browser import BrowserSession
from .thinkific import (PAGE_STATE_JS, PLAYER, LessonItem, Outcome, ThinkificDriver,
                        parse_kind)


class StageResult:
    def __init__(self, name: str, status: str, detail: str = "",
                 url: str = "", observations: dict | None = None):
        self.name = name
        self.status = status          # ok | skipped | failed
        self.detail = detail
        self.url = url
        self.observations = observations or {}

    def to_dict(self) -> dict:
        return {"name": self.name, "status": self.status,
                "detail": self.detail, "url": self.url,
                "observations": self.observations}


class CourseWorkflow:
    """Executes one participant session against the course website."""

    def __init__(self, config: dict, db, evidence, screenshot_dir_fn=None,
                 vpn=None):
        self.config = config
        self.course = config.get("course", {})
        self.db = db
        self.evidence = evidence
        self.vpn = vpn
        self.trace: list[StageResult] = []
        self.session: dict = {}
        self.participant: dict = {}
        self.browser: BrowserSession | None = None
        self.driver: ThinkificDriver | None = None
        self.items: list[LessonItem] = []
        self.item_results: dict[str, Outcome] = {}
        self._workers: list[ThinkificDriver] = []

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _record(self, result: StageResult) -> None:
        self.trace.append(result)
        self.db.update_session(self.session["session_id"],
                              current_stage=result.name,
                              stage_trace=_json(self.trace_dicts()))

    def trace_dicts(self) -> list[dict]:
        """JSON-safe trace; internal keys (leading _) stay in memory only."""
        out = []
        for t in self.trace:
            d = t.to_dict()
            d["observations"] = {k: v for k, v in d["observations"].items()
                                 if not k.startswith("_")}
            out.append(d)
        return out

    async def _diagnostic(self, stage: str) -> str | None:
        if not self.browser or not self.browser.page:
            return None
        try:
            return self.evidence.save_screenshot(
                self.session["session_id"],
                await self.browser.page.screenshot(),
                tag=f"fail_{stage}",
            )
        except Exception:
            return None

    # click recorder injected into every page a human navigates to
    # during handover; Python drains the buffer and logs it
    _REC_CLICK_JS = """() => {
  if (window.__CERT_CLICKS_ATTACHED) return;
  window.__CERT_CLICKS_ATTACHED = true;
  window.__CERT_CLICKS = window.__CERT_CLICKS || [];
  document.addEventListener('click', (e) => {
    const t = e.target || {};
    const txt = (t.innerText || t.value || t.tagName || '')
      .toString().trim().replace(/\\s+/g, ' ').slice(0, 80);
    window.__CERT_CLICKS.push(txt + ' @ ' + location.href.slice(-70));
  }, true);
}"""


    async def _stage(self, name: str, fn, *args, **kwargs) -> StageResult:
        """Run one stage with configured retries."""
        if self._stop_event is not None and self._stop_event.is_set():
            return StageResult(name, "skipped", "engine stopped")
        await self._wait_if_paused()
        if self._stop_event is not None and self._stop_event.is_set():
            return StageResult(name, "skipped", "engine stopped")
        retries = int(self.course.get("step_retries", 2))
        last_err = ""
        for attempt in range(retries + 1):
            if self._stop_event is not None and self._stop_event.is_set():
                return StageResult(name, "skipped", "engine stopped")
            await self._wait_if_paused()
            try:
                result = await fn(*args, **kwargs)
                result.url = self._url()
                self._record(result)
                if result.status != "failed":
                    return result
                last_err = result.detail or f"{name} reported failure"
            except Exception as exc:  # noqa: BLE001
                last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                self.db.log(
                    f"{name}: retry {attempt + 1}/{retries} after {last_err}",
                    session_id=self.session.get("session_id"),
                )
                await asyncio.sleep(2)
        shot = await self._diagnostic(name)
        result = StageResult(name, "failed", last_err, self._url())
        self._record(result)
        self.db.record_error(last_err, session_id=self.session.get("session_id"),
                             batch_id=self.session.get("batch_id"),
                             stage=name, screenshot=shot)
        return result

    def _url(self) -> str:
        try:
            return self.browser.page.url if self.browser and self.browser.page else ""
        except Exception:
            return ""

    async def _wait_if_paused(self) -> None:
        while self._pause_event is not None and self._pause_event.is_set():
            if self._stop_event is not None and self._stop_event.is_set():
                return
            await asyncio.sleep(0.25)

    def _profile_dir(self) -> str | None:
        """Local persistent browser profile (diagnostics only)."""
        rel = self.course.get("browser_profile_dir", "")
        if not rel:
            return None
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return rel if os.path.isabs(rel) else os.path.join(base, rel)

    # ------------------------------------------------------------------
    # stages
    # ------------------------------------------------------------------
    async def _save_cf_cookies(self) -> None:
        """Store this participant's Cloudflare clearance cookies so the
        NEXT loop of the same account replays them and usually skips the
        interstitial altogether."""
        try:
            pid = (self.session or {}).get("participant_id")
            if not pid or self.browser is None:
                return
            cookies = await self.browser.page.context.cookies()
            keep = [c for c in cookies
                    if "msmehub.org" in (c.get("domain") or "")]
            if keep:
                self.db.save_cf_cookies(pid, _json(keep))
        except Exception:
            pass

    async def stage_register_or_login(self) -> StageResult:
        # Reused sessions: try sign-in first; if that fails (account never
        # fully created), fall back to register. New accounts use normal flow.
        session = self.session or {}
        is_reused = session.get("reused", False)
        try:
            if is_reused:
                out = await self.driver.authenticate_reused(self.participant)
            else:
                out = await self.driver.authenticate(self.participant)
        except Exception as exc:
            out = Outcome(False, f"{type(exc).__name__}: {exc}")
        if not out.ok and getattr(self.browser, "_proxy", None):
            # the free proxy stalled or blocked the signup form: drop
            # it and retry once on the raw / WARP egress
            self.db.log("Signup via proxy failed - retrying on the raw "
                        "egress", session_id=session.get("session_id"))
            await self._drop_signup_proxy()
            try:
                if is_reused:
                    out = await self.driver.authenticate_reused(
                        self.participant)
                else:
                    out = await self.driver.authenticate(self.participant)
            except Exception as exc:
                out = Outcome(False, f"{type(exc).__name__}: {exc}")
        if out.ok:
            await self._save_cf_cookies()
            await self._drop_signup_proxy()
            return StageResult("register_or_login", "ok", out.detail,
                               observations=out.data)
        return StageResult("register_or_login", "failed", out.detail,
                           observations=out.data)

    async def _drop_signup_proxy(self) -> None:
        """Proxies serve the registration stage ONLY: once the account
        exists, recreate the context on the raw / WARP egress - proxy
        hops are slow and Cloudflare stops judging course pages."""
        try:
            if self.browser is None or not getattr(
                    self.browser, "_proxy", None):
                return
            await self.browser.swap_context(proxy=None)
            if self.driver is not None:
                self.driver.page = self.browser.page
            self.db.log("Signup done - course runs on the raw/WARP "
                        "egress (proxy dropped)",
                        session_id=(self.session or {}).get("session_id"))
        except Exception:
            pass

    async def stage_enter_course(self) -> StageResult:
        out = await self.driver.enrol()
        if not out.ok:
            return StageResult("enter_course", "failed", out.detail,
                              observations=out.data)
        items = await self.driver.harvest(reload=False)
        self.items = items
        if not items:
            return StageResult("enter_course", "failed",
                              "player loaded but no curriculum items found",
                              observations=out.data)
        return StageResult("enter_course", "ok",
                           f"enrolled; {len(items)} curriculum items",
                           observations={**out.data, "items": len(items)})

    async def stage_complete_lessons(self, stop_event=None) -> StageResult:
        """Complete every curriculum item with a work-stealing queue.

        Items are prerequisite-gated chapter by chapter, so a naive
        chapter-ordered pass leaves most workers idle. Instead all
        workers pull from one ordered queue: gated items are requeued
        behind the remaining work (at most twice), so predecessors
        finish first and successors unlock naturally. Workers keep one
        page each and use fast in-app navigation between items.
        """
        driver = self.driver
        items = self.items
        if not items:
            return StageResult("complete_lessons", "failed", "no items")
        if self.course.get("sequential", True):
            # the proven human flow: finish, CONTINUE, next item -
            # chapters unlock on their own
            return await self._stage_sequential(stop_event)

        n_workers = max(1, min(int(self.course.get("lesson_workers", 6)),
                               len(items)))
        while len(self._workers) < n_workers:
            self._workers.append(await driver.fork())

        queue: list[LessonItem] = list(items)
        requeues: dict[str, int] = {}
        lock = asyncio.Lock()
        started = time.monotonic()

        async def worker(w: ThinkificDriver) -> None:
            await self._prime_worker(w)
            while True:
                if stop_event is not None and stop_event.is_set():
                    return
                async with lock:
                    item = queue.pop(0) if queue else None
                if item is None:
                    return
                try:
                    out = await w.complete_item(item, self.participant)
                except Exception as exc:  # noqa: BLE001
                    out = Outcome(False, str(exc))
                async with lock:
                    self.item_results[item.ident] = out
                    self._log_item(item.ident, item.kind, out)
                    if not out.ok and requeues.get(item.ident, 0) < 2:
                        requeues[item.ident] = requeues.get(item.ident, 0) + 1
                        queue.append(item)

        await asyncio.gather(*(worker(w) for w in self._workers[:n_workers]))

        elapsed = time.monotonic() - started
        completed = [it for it in items
                     if (self.item_results.get(it.ident) or Outcome(False)).ok]
        failed = [it for it in items if it not in completed]
        detail = (f"{len(completed)}/{len(items)} items in "
                  f"{elapsed:.0f}s on {n_workers} workers")
        if failed:
            detail += "; failed: " + ", ".join(
                (f.title or f.ident) for f in failed[:6])
        return StageResult("complete_lessons",
                          "ok" if not failed else "failed",
                          detail,
                          observations={"completed": len(completed),
                                         "total": len(items),
                                         "seconds": round(elapsed, 1)})

    def _log_item(self, item: LessonItem, res: Outcome) -> None:
        self.db.log(
            f"item {item.index}/{len(self.items)} [{item.kind}] "
            f"{item.ident}: {'ok' if res.ok else 'FAIL'} "
            f"{res.detail[:110]}",
            session_id=self.session.get("session_id"))

    async def _prime_worker(self, worker: ThinkificDriver) -> None:
        """Load the player on a worker page and cache curriculum indices.

        With the curriculum cached, later items open via fast in-app
        navigation instead of full page reloads.
        """
        if worker._fast_nav_ready:
            return
        try:
            # Worker page is already on the player; avoid full reload
            own = await worker.harvest(reload=False)
            by_url = {i.url: i for i in own}
            for it in self.items:
                mine = by_url.get(it.url)
                if mine is not None:
                    it.dom_index = mine.dom_index
        except Exception:
            pass

    async def _stage_sequential(self, stop_event) -> StageResult:
        """Complete every item in platform order - strictly progressive.

        Invariants enforced here (these are what the old chain broke):

        * an item counts as done ONLY when the platform confirms it;
        * a failed item is NEVER dropped from the queue and is NEVER
          marked "ok" - it stays pending and is retried;
        * the chain never advances past an unfinished item: the next
          item is opened only once the current one verified complete;
        * partially completed work is detected (module "3/5", survey
          "Question 6 of 7") and finished, never skipped;
        * when the course is done, the end-of-course CONTINUE is
          pressed and the final survey is completed before the CTA;
        * if the sweep ends with work left, the curriculum is
          re-harvested and a recovery sweep re-takes every missing
          item through the very same normal path.
        """
        from .engine import _BrowserLost
        from .thinkific import PAGE_STATE_JS
        driver = self.driver
        sid = self.session.get("session_id")

        MAX_ITEM_ATTEMPTS = 4       # attempts per item inside one sweep
        MAX_SWEEPS = 3              # recovery sweeps after the first pass

        attempts: dict[str, int] = {}
        tried: set[str] = set()
        stalls = 0
        gate_visits: dict = {}
        surv_visits: dict = {}
        lesson_visits: dict = {}
        done_presses = 0
        sweep = 0
        # chapters the platform reports as PARTIALLY complete ("3/5"):
        # their unfinished items are taken first so a half-finished
        # module can never be walked past
        partial_chapters: set[str] = set()
        # items the platform still reports as unfinished inside a
        # partial module - they are ALWAYS retried, even when the
        # curriculum harvest wrongly flags them as complete
        force_reopen: set[str] = set()

        def norm(text: str) -> str:
            return " ".join((text or "").lower().split())

        def chapter_key(text: str) -> str:
            """Chapter name without the platform's "3 / 4 Completed" tail."""
            t = norm(text)
            t = re.sub(r"\b\d+\s*(?:/|of)\s*\d+\s*(?:completed)?\s*$", "", t)
            t = re.sub(r"\s*\(\s*\d+\s*(?:/|of)\s*\d+\s*\)\s*$", "", t)
            return t.strip()

        def pending_items(exclude: str = "") -> list[LessonItem]:
            """Every item the platform has not confirmed complete.

            A failed item stays in this list forever - dropping it was
            the bug that let whole modules be skipped.

            IMPORTANT: Do NOT trust `platform_completed` from harvest -
            the DOM "completed" class is unreliable. Only trust:
            1. Our own verified completions (item_results with ok=True)
            2. force_reopen set (items we KNOW need re-doing)
            """
            out = []
            for i in self.items:
                if i.ident == exclude:
                    continue
                # Only skip if WE verified it complete (item_results)
                res = self.item_results.get(i.ident)
                if res is not None and res.ok and i.ident not in force_reopen:
                    continue
                out.append(i)
            return out

        def completed_count() -> int:
            return len(self.items) - len(pending_items())

        def next_target(exclude: str = "") -> LessonItem | None:
            """Next pending item we have not attempted in this sweep.

            Items inside a partially completed module ("3/5") come
            first - the platform is explicitly telling us that module
            still has work in it.
            """
            pending = [i for i in pending_items(exclude)
                       if i.ident not in tried]
            if not pending:
                return None
            # only the recovery sweeps jump to a partially completed
            # module - the first pass always walks the course in order
            if partial_chapters and sweep >= 1:
                for i in pending:
                    if chapter_key(i.chapter) in partial_chapters:
                        return i
            return pending[0]

        def next_pending_after(ident: str) -> LessonItem | None:
            """Next pending item strictly after `ident` (platform order)."""
            remaining = pending_items()
            if not remaining:
                return None
            order = [i.ident for i in self.items]
            if ident in order:
                later = [i for i in remaining
                         if order.index(i.ident) > order.index(ident)]
                if later:
                    return later[0]
            return remaining[0]

        def current_item():
            url = driver.page.url or ""
            item = self._item_for_url(url)
            if item is None:
                _, parsed_ident = parse_kind(url)
                item = next((i for i in self.items
                             if i.ident == parsed_ident), None)
            return item

        async def page_state():
            try:
                return await driver.page.evaluate(PAGE_STATE_JS)
            except Exception:
                return None

        async def goto_item(item):
            # Use fast in-app navigation when ready; fall back to full page load
            used_fast = await driver.open_item(item)
            if not used_fast:
                await driver.goto(item.url)
            await driver.wait_content(timeout=8000)
            # SURVEY REDIRECT CHECK: if we tried to go to a survey URL but the
            # platform redirected to a lesson/module, the survey is already done.
            if item.kind == "survey":
                current_kind, current_ident = parse_kind(driver.page.url or "")
                if current_kind != "survey" or current_ident != item.ident:
                    self.db.log(f"Survey {item.ident} redirected to {current_kind}/{current_ident} - treating as complete", session_id=sid)
                    self.item_results[item.ident] = Outcome(True, "survey redirected - already complete on platform")
                    tried.add(item.ident)
                    force_reopen.discard(item.ident)
                    return

        # not standing on an item yet (fresh login): jump straight to
        # the first incomplete item - use fast navigation when ready
        if parse_kind(driver.page.url or "")[0] is None:
            nxt0 = next_target()
            if nxt0 is not None:
                used_fast = await driver.open_item(nxt0)
                if not used_fast:
                    await driver.goto(nxt0.url)
                    # Check for survey redirect after navigation
                    if nxt0.kind == "survey":
                        current_kind, current_ident = parse_kind(driver.page.url or "")
                        if current_kind != "survey" or current_ident != nxt0.ident:
                            self.db.log(f"Survey {nxt0.ident} redirected to {current_kind}/{current_ident} - treating as complete", session_id=sid)
                            self.item_results[nxt0.ident] = Outcome(True, "survey redirected - already complete on platform")
                            tried.add(nxt0.ident)
                            force_reopen.discard(nxt0.ident)
            else:
                await driver.goto(PLAYER)
            await asyncio.sleep(300 / 1000)

        async def check_partial_modules():
            """Check for partially complete modules and force-reopen ONLY the
            incomplete items. Returns True if partial modules were found and items re-opened."""
            try:
                mods = await driver.incomplete_modules()
            except Exception:
                mods = []
            if not mods:
                return False
            self.db.log(
                f"all {len(self.items)} items marked done but "
                f"{len(mods)} module(s) still report partial progress - "
                f"re-opening incomplete items only", session_id=sid)
            for m in mods:
                # Use the items array with completed status - only re-open items
                # where platform says completed=false
                for item_info in m.get("items", []):
                    ident = item_info.get("ident")
                    completed = item_info.get("completed", False)
                    if not ident or completed:
                        continue
                    for i in self.items:
                        if i.ident != ident:
                            continue
                        self.item_results.pop(i.ident, None)
                        i.platform_completed = False
                        force_reopen.add(i.ident)
                        self.db.log(
                            f"  re-opening {i.ident} [{i.kind}] in partially "
                            f"complete module '{m.get('title')}' "
                            f"({m.get('done')}/{m.get('total')}) - platform says incomplete",
                            session_id=sid)
            partial_chapters.discard("")
            return True

        while sweep < MAX_SWEEPS:
            tried = set()
            attempts = {}
            stalls = 0
            done_presses = 0
            finished = False
            cta_handled_for = None  # Track which pending item we already navigated for

            for _ in range(400):
                if stop_event is not None and stop_event.is_set():
                    finished = True
                    break

                st = await page_state()
                
                # If the certificate CTA is visible, go straight to certificate.
                # The CTA ("Get your certificate" / "Visit completion page") 
                # is the authoritative signal that the course is complete.
                if st and st.get("certificate_cta"):
                    pending = pending_items()
                    if not pending:
                        self.db.log("GET YOUR CERTIFICATE visible - proceeding "
                                    "directly to certificate", session_id=sid)
                        finished = True
                        break
                    # The CTA can appear while a trivial item is still
                    # pending (e.g. the "Congratulations!" text page):
                    # take that item first - it is one pass-through click -
                    # instead of jumping to the certificate and leaving
                    # the course at 65/66.
                    tgt = next_target()
                    cur = current_item()
                    if tgt is not None and (cur is None or
                                            cur.ident != tgt.ident):
                        if cta_handled_for != tgt.ident:
                            cta_handled_for = tgt.ident
                            self.db.log(
                                f"CTA visible but {tgt.ident} [{tgt.kind}] "
                                f"still pending - taking it first before the "
                                f"certificate", session_id=sid)
                            await goto_item(tgt)
                            continue
                    # already standing on (or navigated for) the pending
                    # item: fall through and process it normally below
                 
                # Check for partial modules BEFORE any early exit.
                # If modules are partial, we MUST re-open their items first.
                # ONLY run this when CTA is NOT active (below 100%).
                if self.items and completed_count() == len(self.items):
                    if await check_partial_modules():
                        # Items re-opened - continue the loop to process them
                        continue
                    # No partial modules - truly complete
                    finished = True
                    break

                item = current_item()

                # ---------------------------------------------------------
                # end-of-course screen: press Complete & Continue, then
                # the final survey "Let's hear from you" appears
                # ---------------------------------------------------------
                if st and st.get("course_done") and st.get("has_continue"):
                    # An unfinished item standing on this screen (the
                    # "Congratulations!" text page) is processed by the
                    # normal path below; the banner is only pressed
                    # through when nothing pending stands on it.
                    if item is not None and item.ident not in tried and not (
                            self.item_results.get(item.ident)
                            or Outcome(False)).ok:
                        pass
                    else:
                        done_presses += 1
                        if done_presses <= 2:
                            self.db.log(
                                "Course completion screen: pressing "
                                "Complete & Continue", session_id=sid)
                            await driver.advance()
                            for _ in range(12):
                                await asyncio.sleep(250 / 1000)
                                st2 = await page_state()
                                if st2 and (st2.get("has_radio")
                                            or st2.get("has_textarea")
                                            or st2.get("has_input")
                                            or st2.get("selects")
                                            or st2.get("course_done")):
                                    break
                            continue
                        # the button stopped advancing - go straight to
                        # the pending survey instead of spinning
                        surv = next((i for i in pending_items()
                                     if i.kind == "survey"), None)
                        if surv is not None:
                            self.db.log(
                                "End-of-course banner did not advance - "
                                f"opening survey {surv.ident} directly",
                                session_id=sid)
                            await goto_item(surv)
                            continue
                        break

                # ---------------------------------------------------------
                # a completed page with a CONTINUE button: verify the
                # platform really marked the item done, record it, then
                # advance exactly one step
                # ---------------------------------------------------------
                if st and st.get("completed") and st.get("has_continue"):
                    if item is not None and item.ident not in tried:
                        done = False
                        try:
                            done = await driver.is_completed()
                        except Exception:
                            done = False
                        if not done and st.get("completed"):
                            # surveys (and quizzes) never render the
                            # "Mark Incomplete" marker: the platform's OWN
                            # "Survey completed" banner + CONTINUE is the
                            # proof. Rejecting it left the chain walking
                            # past a finished survey without recording it -
                            # the survey<->module ping-pong.
                            done = True
                        if done:
                            self.item_results[item.ident] = Outcome(
                                True, "completed on platform")
                            self._log_item(item.ident, item.kind,
                                           self.item_results[item.ident])
                            tried.add(item.ident)
                            force_reopen.discard(item.ident)
                        else:
                            # the banner lied - treat as an unfinished
                            # item and finish it properly below
                            await driver.advance()
                            continue
                    else:
                        # no item to record here: move on to the next
                        # pending one instead of spinning on the banner
                        nxt = next_target()
                        if nxt is None:
                            break
                        if (driver.page.url or "").rstrip("/") == nxt.url.rstrip("/"):
                            await driver.advance()
                        else:
                            await goto_item(nxt)
                        continue
                    advanced = await driver.advance()
                    if not advanced:
                        nxt = next_target(item.ident if item else "")
                        if nxt is None:
                            break
                        await goto_item(nxt)
                    continue

                # ---------------------------------------------------------
                # prerequisite gate: complete the earlier item first
                # ---------------------------------------------------------
                if st and st.get("gated"):
                    nxt = next_target()
                    if nxt is None:
                        break
                    if (driver.page.url or "").rstrip("/") == nxt.url.rstrip("/"):
                        try:
                            gout = await driver.complete_item(
                                nxt, self.participant)
                            self.item_results[nxt.ident] = gout
                            self._log_item(nxt.ident, nxt.kind, gout)
                            tried.add(nxt.ident)
                            if gout.ok:
                                force_reopen.discard(nxt.ident)
                        except Exception as exc:
                            self.item_results[nxt.ident] = Outcome(
                                False, f"{type(exc).__name__}: {exc}")
                        await driver.wait_content(timeout=3500)
                        continue
                    await goto_item(nxt)
                    continue

                # ---------------------------------------------------------
                # not on a known item: recovery navigation
                # ---------------------------------------------------------
                if item is None:
                    nxt = next_target()
                    if nxt is None:
                        break
                    try:
                        await goto_item(nxt)
                    except Exception as exc:
                        return StageResult("complete_lessons", "failed",
                                           f"navigation recovery: {exc}")
                    continue

                ident = item.ident
                prev = self.item_results.get(ident)

                if prev is not None and prev.ok:
                    # already handled this run: advance one step, never
                    # re-open it (that is what caused loops to lesson one)
                    tried.add(ident)
                    advanced = await driver.advance()
                    if not advanced:
                        nxt = next_target(ident)
                        if nxt is None:
                            break
                        await goto_item(nxt)
                    continue

                if ident in tried:
                    # attempted and still failing this sweep - move on to
                    # the next untried item; it stays PENDING and will be
                    # retried in the recovery sweep
                    nxt = next_target()
                    if nxt is None:
                        break
                    await goto_item(nxt)
                    continue

                # the platform remembers completed items across requeues:
                # recognize them and move on instead of redoing them
                try:
                    if await driver.is_completed():
                        self.item_results[ident] = Outcome(
                            True, "already complete on platform")
                        self._log_item(ident, item.kind,
                                       self.item_results[ident])
                        tried.add(ident)
                        force_reopen.discard(ident)
                        advanced = await driver.advance()
                        if not advanced:
                            nxt = next_target(ident)
                            if nxt is not None:
                                await goto_item(nxt)
                        continue
                except Exception:
                    pass

                t0 = time.monotonic()
                try:
                    out = await driver.complete_item(item, self.participant)
                except Exception as exc:
                    out = Outcome(False, f"{type(exc).__name__}: {exc}")
                ms = int((time.monotonic() - t0) * 1000)

                # ---------------------------------------------------------
                # RECOVERY PATH: a lesson whose video never reports
                # metadata gets a forced recovery (reload + play/seek +
                # mark-complete) and is VERIFIED against the platform
                # ---------------------------------------------------------
                if out is not None and not out.ok and item.kind == "lesson":
                    lesson_visits[ident] = lesson_visits.get(ident, 0) + 1
                    if lesson_visits[ident] >= 1:
                        self.db.log(f"RECOVERY: forcing lesson {ident}",
                                    session_id=sid)
                        rout = await driver.force_lesson(item)
                        if rout.ok:
                            if await driver.is_completed():
                                out = rout
                                ms = int((time.monotonic() - t0) * 1000)
                            else:
                                self.db.log(
                                    f"RECOVERY force_lesson reported ok but "
                                    f"item {ident} not complete on platform",
                                    session_id=sid)
                                out = Outcome(False, "recovery reported ok "
                                                 "but platform not complete")
                        elif any(k in rout.detail.lower() for k in (
                                "browser context closed", "context closed",
                                "target page, context or browser has been "
                                "closed")):
                            raise _BrowserLost(
                                f"browser context closed during lesson "
                                f"recovery: {rout.detail}")

                # ---------------------------------------------------------
                # RECOVERY PATH: a survey that stalls gets walked to the
                # end (answer or skip every question) so the gated
                # modules downstream open
                # ---------------------------------------------------------
                if out is not None and not out.ok and item.kind == "survey":
                    surv_visits[ident] = surv_visits.get(ident, 0) + 1
                    if surv_visits[ident] >= 1:
                        self.db.log(
                            f"RECOVERY: walking survey {ident} to the end",
                            session_id=sid)
                        rout = await driver.force_survey(item, self.participant)
                        if rout.ok:
                            done_ok = await driver.page_completed()
                            if not done_ok:
                                # the platform may have registered the survey
                                # and navigated away: any URL that is no
                                # longer this survey means it is complete
                                cur_kind, _cid = parse_kind(
                                    driver.page.url or "")
                                done_ok = cur_kind != "survey"
                            if done_ok:
                                out = rout
                                ms = int((time.monotonic() - t0) * 1000)
                            else:
                                self.db.log(
                                    f"RECOVERY force_survey reported ok but "
                                    f"item {ident} not complete on platform",
                                    session_id=sid)
                                out = Outcome(False, "recovery reported ok "
                                                 "but platform not complete")
                        elif any(k in rout.detail.lower() for k in (
                                "browser context closed", "context closed",
                                "target page, context or browser has been "
                                "closed")):
                            raise _BrowserLost(
                                f"browser context closed during survey "
                                f"recovery: {rout.detail}")

                # gated items: complete the prerequisite item FIRST, then
                # come back - never record a gate as a plain success
                if out is not None and not out.ok and (out.data or {}).get("gated"):
                    gate_visits[ident] = gate_visits.get(ident, 0) + 1
                    self.db.log(
                        f"item {ident} [{item.kind}]: prerequisite gate "
                        f"(visit {gate_visits[ident]}) - completing the "
                        f"earlier item first", session_id=sid)
                    pre = next_target()
                    if pre is not None and pre.ident != ident:
                        await goto_item(pre)
                        continue
                    # the gate is on the very first pending item: try to
                    # clear the modal in place
                    await driver.wait_content(timeout=3500)
                    continue

                self.item_results[ident] = out
                self._log_item(ident, item.kind, out)
                self.db.log(f"timing item {ident} [{item.kind}]: {ms}ms",
                            session_id=sid)

                if not out.ok:
                    attempts[ident] = attempts.get(ident, 0) + 1
                    stalls += 1
                    if attempts[ident] < MAX_ITEM_ATTEMPTS:
                        # stay on the item and retry it - the chain is
                        # progressive, we do NOT walk past unfinished work
                        self.db.log(
                            f"item {ident} [{item.kind}] not complete "
                            f"(attempt {attempts[ident]}/{MAX_ITEM_ATTEMPTS}) "
                            f"- retrying in place", session_id=sid)
                        await driver.wait_content(timeout=2000)
                        continue
                    # out of attempts for this sweep: park it (it stays
                    # PENDING) and let the recovery sweep take it again
                    self.db.log(
                        f"item {ident} [{item.kind}] still incomplete after "
                        f"{attempts[ident]} attempts - parked for the "
                        f"recovery sweep", session_id=sid)
                    tried.add(ident)
                    nxt = next_target()
                    if nxt is None:
                        break
                    await goto_item(nxt)
                    continue

                stalls = 0
                tried.add(ident)
                force_reopen.discard(ident)
                if self.items and completed_count() == len(self.items):
                    break
                if not (out.data or {}).get("advanced"):
                    advanced = await driver.advance()
                    if not advanced:
                        nxt = next_target(ident)
                        if nxt is not None:
                            await goto_item(nxt)
                    else:
                        # SURVEY BOUNCE PREVENTION: after advancing from a
                        # survey, let any redirect SETTLE before judging.
                        # Poll up to ~6s (re-pressing CONTINUE while the
                        # player stands on this exact survey): only a
                        # survey the player still refuses to leave is a
                        # genuine bounce that needs re-processing.
                        if item.kind == "survey":
                            bounced = True
                            for _ in range(12):
                                await asyncio.sleep(500/1000)
                                ck, ci = parse_kind(driver.page.url or "")
                                if not (ck == "survey" and ci == ident):
                                    bounced = False
                                    break
                                await driver.advance()
                            if bounced:
                                self.db.log(
                                    f"Survey bounce detected for {ident} - "
                                    f"re-processing", session_id=sid)
                                # Remove from completed so it gets
                                # re-processed properly
                                self.item_results.pop(ident, None)
                                force_reopen.add(ident)
                                await goto_item(item)
                                continue

            if finished or not self.items:
                break
            if completed_count() == len(self.items):
                # every item looks done - but the platform may still
                # report a PARTIALLY complete module ("3/5"). When it
                # does, the items of that module are re-opened and
                # finished through the normal path.
                st = await page_state()
                if st and st.get("certificate_cta"):
                    self.db.log("Certificate CTA visible - skipping partial "
                                "module sweep and proceeding to certificate",
                                session_id=sid)
                    break
                try:
                    mods = await driver.incomplete_modules()
                except Exception:
                    mods = []
                if not mods:
                    break
                self.db.log(
                    f"all {len(self.items)} items marked done but "
                    f"{len(mods)} module(s) still report partial progress - "
                    f"re-opening those modules", session_id=sid)
                for m in mods:
                    # use the exact idents from the platform's module data
                    for ident in m.get("idents", []):
                        for i in self.items:
                            if i.ident != ident:
                                continue
                            self.item_results.pop(i.ident, None)
                            i.platform_completed = False
                            force_reopen.add(i.ident)
                            self.db.log(
                                f"  re-opening {i.ident} [{i.kind}] in partially "
                                f"complete module '{m.get('title')}' "
                                f"({m.get('done')}/{m.get('total')})",
                                session_id=sid)
                partial_chapters.discard("")
                # items were re-opened - go back to the top of the main loop
                # and process them normally. Do NOT fall through to recovery.
                continue

            # -----------------------------------------------------------------
            # RECOVERY SWEEP: re-harvest the curriculum (fresh platform state)
            # and re-take EVERY missing item through the normal path
            # -----------------------------------------------------------------
            sweep += 1
            if sweep >= MAX_SWEEPS:
                break
            missing = pending_items()
            self.db.log(
                f"RECOVERY SWEEP {sweep}: {len(missing)} item(s) still "
                f"incomplete - re-harvesting the curriculum and re-taking "
                f"them in order", session_id=sid)
            for i in missing:
                self.db.log(f"  missing: {i.ident} [{i.kind}] "
                            f"{str(i.title or '')[:60]}", session_id=sid)
            try:
                await driver.goto(PLAYER)
                await driver.wait_content(timeout=10000)
                fresh = await driver.harvest(reload=False)
                if fresh:
                    # keep the completion flags we already know about:
                    # a fresh harvest can drop them and then every item
                    # would look pending again
                    old = {i.ident: i for i in self.items}
                    for fi in fresh:
                        oi = old.get(fi.ident)
                        if oi is not None and getattr(
                                oi, "platform_completed", False):
                            fi.platform_completed = True
                        if fi.ident in force_reopen:
                            fi.platform_completed = False
                    self.items = fresh
                    self.db.log(f"RECOVERY SWEEP {sweep}: re-harvested "
                                f"{len(self.items)} items", session_id=sid)
            except Exception as exc:
                self.db.log(f"RECOVERY SWEEP {sweep}: re-harvest failed "
                            f"({exc}) - retrying with the cached curriculum",
                            session_id=sid)
            # drop the failed results so the items are retried, but keep
            # the successes (they are platform verified)
            for i in list(self.item_results.keys()):
                res = self.item_results.get(i)
                if res is not None and not res.ok:
                    self.item_results.pop(i, None)
            nxt = next_target()
            if nxt is not None:
                await goto_item(nxt)

        done = completed_count()
        ok = done == len(self.items) and bool(self.items)
        detail = f"{done}/{len(self.items)} items in sequential chain mode"
        if not ok:
            missing = pending_items()
            detail += (" - still missing: "
                       + ", ".join(f"{i.ident}[{i.kind}]" for i in missing[:12]))
        return StageResult(
            "complete_lessons", "ok" if ok else "failed", detail,
            observations={"completed": done, "total": len(self.items),
                          "missing": [i.ident for i in pending_items()]})


    def _item_for_url(self, url: str):
        for item in self.items:
            if url and (url == item.url or url.rstrip("/") ==
                        (item.url or "").rstrip("/")):
                return item
        return None

    def _item_verified(self, item) -> bool:
        """True when the PLATFORM confirmed this item is complete.

        The old counter only looked at ``item_results`` - items that the
        platform already had marked complete (harvested with
        ``platform_completed``) were never in there, which is why the
        reports said "0/10 quizzes completed" on a 66/66 course.
        """
        res = self.item_results.get(item.ident)
        if res is not None and res.ok:
            return True
        if getattr(item, "platform_completed", False):
            return True
        return False

    def _log_item(self, ident: str, kind: str, out) -> None:
        self.db.log(f"item {ident} [{kind}]: "
                    f"{'ok' if out.ok else 'FAIL'} {out.detail[:140]}",
                    session_id=self.session.get("session_id"))

    async def stage_handover(self) -> StageResult:
        """Human-in-the-loop handover.

        The automation created the account and entered the course; a
        human now takes the course over. Meanwhile the automation keeps
        recording - every navigation and every click - snaps the
        certificate the moment it appears, and the session ends when the
        human closes the browser window.
        """
        page = self.browser.page
        self._logf("HANDOVER: account created, course entered - a human "
                   "takes over; automation records every step")
        seen: set = set()

        async def _nav(frame) -> None:
            try:
                if frame != frame.page.main_frame:
                    return
                u = frame.url or ""
                if u and u not in seen:
                    seen.add(u)
                    self.db.log(f"HUMAN NAV -> {u}",
                                session_id=self.session.get("session_id"))
                    await frame.evaluate(self._REC_CLICK_JS)
            except Exception:
                pass

        page.on("framenavigated",
                lambda f: asyncio.ensure_future(_nav(f)))
        try:
            await _nav(page.main_frame)
        except Exception:
            pass

        closed = asyncio.Event()
        page.on("close", lambda *_: closed.set())

        cert_detail = ""
        cert_data: dict = {}
        started = time.time()
        while not closed.is_set():
            await self._wait_if_paused()
            if self._stop_event is not None and self._stop_event.is_set():
                closed.set()
                break
            if time.time() - started > 5400:
                break
            try:
                clicks = await page.evaluate(
                    "() => { const r = window.__CERT_CLICKS || [];"
                    " window.__CERT_CLICKS = []; return r; }")
            except Exception:
                clicks = []
            for c in (clicks or [])[:20]:
                self.db.log(f"HUMAN CLICK -> {str(c)[:140]}",
                            session_id=self.session.get("session_id"))
            try:
                body = await page.evaluate(
                    "() => (document.body.innerText || '')"
                    ".toLowerCase().slice(0, 6000)")
                # strict: the real certificate page says so; the course
                # pages merely mention the word
                if (("get your certificate" in body
                      or "certificate of" in body
                      or "certificate" in (page.url or "").lower())
                        and not cert_detail):
                    out = await self.driver.capture_certificate((self.participant or {}).get("full_name") or "")
                    if out.ok:
                        cert_detail = out.detail
                        cert_data = dict(out.data or {})
                        self.db.log(
                            f"CERTIFICATE page reached: {cert_detail}",
                            session_id=self.session.get("session_id"))
            except Exception:
                pass
            await asyncio.sleep(2)
        self.db.log("HUMAN closed the browser - session ends here",
                    session_id=self.session.get("session_id"))
        if cert_detail:
            return StageResult("handover", "ok", cert_detail,
                               observations=cert_data)
        return StageResult("handover", "failed",
                           "browser closed before the certificate",
                           observations=cert_data)

    async def stage_assessments(self) -> StageResult:
        quizzes = [i for i in self.items if i.kind == "quiz"]
        if not quizzes:
            return StageResult("assessments", "skipped", "no quizzes in course")
        done = [q for q in quizzes if self._item_verified(q)]
        missing = [q.ident for q in quizzes if not self._item_verified(q)]
        detail = f"{len(done)}/{len(quizzes)} quizzes completed"
        if missing:
            detail += " - missing: " + ", ".join(missing[:8])
        return StageResult(
            "assessments", "ok" if len(done) == len(quizzes) else "failed",
            detail, observations={"completed": len(done),
                                  "total": len(quizzes),
                                  "missing": missing})

    async def stage_surveys(self) -> StageResult:
        surveys = [i for i in self.items if i.kind == "survey"]
        if not surveys:
            return StageResult("surveys", "skipped", "no surveys in course")
        done = []
        missing = []
        for s in surveys:
            if self._item_verified(s):
                done.append(s)
            else:
                missing.append(s.ident)
        detail = f"{len(done)}/{len(surveys)} surveys completed"
        if missing:
            detail += " - missing: " + ", ".join(missing[:8])
        return StageResult(
            "surveys", "ok" if len(done) == len(surveys) else "failed",
            detail, observations={"completed": len(done),
                                  "total": len(surveys),
                                  "missing": missing})

    async def stage_certificate(self) -> StageResult:
        out = await self.driver.capture_certificate((self.participant or {}).get("full_name") or "")
        if out.ok:
            await self._save_cf_cookies()
            return StageResult("certificate", "ok", out.detail,
                              observations=out.data)
        return StageResult("certificate", "failed", out.detail,
                           observations=out.data)

    async def stage_finalize(self) -> StageResult:
        # the certificate stage may retry: use the LAST successful
        # certificate trace entry, not the first (failed) attempt
        cert = next((t for t in reversed(self.trace)
                     if t.name == "certificate" and t.status == "ok"),
                    next((t for t in self.trace
                          if t.name == "certificate"), None))
        if cert and cert.status == "ok" and cert.observations.get("_image"):
            rec = self.evidence.save_certificate(
                self.session, self.participant,
                cert.observations["_image"],
                cert.observations.get("width", 0),
                cert.observations.get("height", 0),
                stage_details={"selector": cert.observations.get("selector")},
            )
            return StageResult("finalize", "ok",
                               f"evidence saved: {rec['image_path']}")
        return StageResult("finalize", "skipped", "no certificate to finalize")

    # ------------------------------------------------------------------
    async def run(self, session: dict, participant: dict,
                 stop_event=None, browser: BrowserSession | None = None,
                 pause_event=None) -> list[dict]:
        """Execute the full workflow for one session; return the trace.

        When `browser` is supplied the session reuses it (batch-scoped
        Chromium keeps Cloudflare clearance warm); otherwise the
        workflow owns - and closes - a fresh one.
        """
        self.session = session
        self.participant = participant
        self._stop_event = stop_event
        self._pause_event = pause_event
        self.trace = []
        self.items = []
        self.item_results = {}
        self._workers = []
        timeout_ms = int(self.course.get("navigation_timeout_ms", 60000))
        owns_browser = browser is None
        self.browser = browser or BrowserSession(
            headless=bool(self.course.get("headless", True)),
            timeout_ms=timeout_ms,
            user_data_dir=self._profile_dir()
            if self.course.get("use_persistent_profile") else None,
            assist_extension=bool(self.course.get("assist_extension")),
            cloak=bool(self.course.get("cloak_browser", True)),
            engine=str(self.course.get("browser_engine", "playwright")),
            block_assets=bool(self.course.get("block_assets", False)),
        )
        if owns_browser:
            await self.browser.start()
        else:
            await self._swap_identity()
        sid = session.get("session_id")

        def _log(message: str) -> None:
            self.db.log(str(message), session_id=sid)

        self._logf = _log

        self.driver = ThinkificDriver(
            self.browser.page, timeout_ms=timeout_ms, log=_log,
            assessment_option=participant.get("assessment_option", "B"),
            solve_captcha=self.browser.solve_captcha,
            db=self.db,
            vpn=self.vpn,
        )
        try:
            await self._stage("register_or_login",
                              self.stage_register_or_login)
            if self.trace[-1].status == "failed":
                return self.trace_dicts()
            await self._stage("enter_course", self.stage_enter_course)
            if self.trace[-1].status == "failed":
                return self.trace_dicts()
            if self.course.get("handover"):
                # human-in-the-loop: the human takes the course over;
                # the automation records, snaps the certificate and ends
                # when the human closes the browser
                await self._stage("handover", self.stage_handover)
                hv = self.trace[-1]
                if hv.status == "ok" and hv.observations.get("_image"):
                    self._record(StageResult(
                        "certificate", "ok", hv.detail,
                        observations=hv.observations))
                await self._stage("finalize", self.stage_finalize)
                return self.trace_dicts()
            await self._stage("complete_lessons",
                             self.stage_complete_lessons, stop_event)
            await self._stage("assessments", self.stage_assessments)
            await self._stage("surveys", self.stage_surveys)

            # GUARD: If certificate CTA is visible, go straight to certificate.
            # The CTA is the authoritative signal that course is complete.
            try:
                st = await self.driver.page.evaluate(PAGE_STATE_JS)
                if st and st.get("certificate_cta"):
                    self.db.log("Certificate CTA visible - bypassing module "
                                "completion check and proceeding to certificate",
                                session_id=sid)
                else:
                    # No CTA - check for incomplete modules as fallback
                    mods = await self.driver.incomplete_modules()
                    if mods:
                        self.db.log(
                            f"course incomplete - {len(mods)} module(s) still partial: "
                            + ", ".join(f"{m.get('title')} ({m.get('done')}/{m.get('total')})"
                                        for m in mods),
                            session_id=sid)
                        # force a recovery sweep to finish the partial modules
                        self.trace.append(StageResult(
                            "certificate", "failed",
                            f"course not 100% complete: {len(mods)} partial module(s)",
                            observations={"partial_modules": [
                                {"title": m.get("title"), "done": m.get("done"),
                                 "total": m.get("total")} for m in mods]}))
                        return self.trace_dicts()
            except Exception as exc:
                self.db.log(f"course completion check failed: {exc}",
                            session_id=sid)

            cert_result = await self._stage("certificate", self.stage_certificate)
            if cert_result.status == "ok":
                await self._stage("finalize", self.stage_finalize)
            else:
                # Certificate failed - DO NOT close the browser.
                # Leave it open so the failure can be inspected.
                self.db.log("Certificate stage failed - browser left open "
                            "for inspection. NOT calling browser.stop()",
                            session_id=sid)
        finally:
            for worker in self._workers:
                await worker.close()
            self._workers = []
            # Only stop the browser if we own it AND the certificate succeeded.
            # If certificate failed, leave browser open for debugging.
            cert_ok = any(t.name == "certificate" and t.status == "ok" 
                          for t in self.trace)
            if owns_browser and cert_ok:
                await self.browser.stop()
                self.browser = None
            elif owns_browser:
                self.db.log("Browser NOT stopped (certificate failed) - "
                            "inspect manually", session_id=sid)
            else:
                await self._reset_page()
        return self.trace_dicts()

    async def _swap_identity(self) -> None:
        """Drop every cookie between participants.

        The Thinkific session cookie carries identity and must not leak;
        Cloudflare's clearance does not transfer usefully across the
        www/course zones either, so a clean jar draws a fresh verdict.
        """
        ctx = self.browser.context
        try:
            await ctx.clear_cookies()
        except Exception:
            pass
        # cache is left intact between loops (normal browser loading);
        # only cookies - which carry identity - are dropped
        if self.course.get("clear_cache_per_loop", False):
            try:
                page = self.browser.page
                if page is not None:
                    cdp = await ctx.new_cdp_session(page)
                    await cdp.send("Network.clearBrowserCache")
            except Exception:
                pass

    async def _reset_page(self) -> None:
        """Collapse a shared context back to a single clean page.

        The old main page can be a dead CDP target after a crash; verify
        it answers before keeping it, otherwise open a fresh one.
        """
        ctx = self.browser.context
        try:
            pages = ctx.pages
            for p in pages[1:]:
                await p.close()
            keep = pages[0] if pages else None
            alive = False
            if keep is not None:
                try:
                    await keep.evaluate("() => 1")
                    alive = True
                except Exception:
                    alive = False
            if not alive:
                if keep is not None:
                    try:
                        await keep.close()
                    except Exception:
                        pass
                keep = await ctx.new_page()
            self.browser.page = keep
        except Exception:
            pass


def _json(obj) -> str:
    import json
    return json.dumps(obj, default=str)
