"""Core course workflow automation for the Thinkific YEP course.

Executes one participant session end to end:

1. **register_or_login** - create the participant account (probe26 recipe)
2. **enter_course**      - enrol into the free course, land on the player
3. **complete_lessons**  - harvest the curriculum and complete every item
                           chapter by chapter (prerequisite gated), in
                           parallel within a chapter using forked pages
4. **assessments / surveys** - verified summaries of the inline work
5. **certificate**        - wait for the participant to open the issued
                           certificate, then verify and capture it
6. **finalize**          - persist the evidence + certificate record

All site interaction lives in :mod:`.thinkific`; this module owns the
stage trace, retries, diagnostics and evidence.
"""
from __future__ import annotations

import asyncio
import os
import time

from .browser import BrowserSession
from .thinkific import (PAGE_STATE_JS, LessonItem, Outcome, ThinkificDriver,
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

    def __init__(self, config: dict, db, evidence, screenshot_dir_fn=None):
        self.config = config
        self.course = config.get("course", {})
        self.db = db
        self.evidence = evidence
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
        retries = 0 if name in {"certificate", "handover"} else int(
            self.course.get("step_retries", 2))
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
        shot = None
        if name not in {"certificate", "handover"}:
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
    async def stage_register_or_login(self) -> StageResult:
        out = await self.driver.authenticate(self.participant)
        if out.ok:
            return StageResult("register_or_login", "ok", out.detail,
                               observations=out.data)
        return StageResult("register_or_login", "failed", out.detail,
                           observations=out.data)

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
        handoff = asyncio.Event()
        started = time.monotonic()

        async def worker(w: ThinkificDriver) -> None:
            await self._prime_worker(w)
            while True:
                if stop_event is not None and stop_event.is_set():
                    return
                async with lock:
                    if handoff.is_set():
                        return
                    item = queue.pop(0) if queue else None
                if item is None:
                    return
                try:
                    out = await w.complete_item(item, self.participant)
                except Exception as exc:  # noqa: BLE001
                    out = Outcome(False, str(exc))
                async with lock:
                    if out.data.get("handoff_required"):
                        if not handoff.is_set():
                            driver.page = w.page
                            handoff.set()
                        return
                    self.item_results[item.ident] = out
                    self._log_item(item.ident, item.kind, out)
                    if not out.ok and requeues.get(item.ident, 0) < 2:
                        requeues[item.ident] = requeues.get(item.ident, 0) + 1
                        queue.append(item)

        await asyncio.gather(*(worker(w) for w in self._workers[:n_workers]))
        if handoff.is_set():
            return StageResult("complete_lessons", "skipped",
                               "Final course steps handed to the participant")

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
            own = await worker.harvest(reload=True)
            by_url = {i.url: i for i in own}
            for it in self.items:
                mine = by_url.get(it.url)
                if mine is not None:
                    it.dom_index = mine.dom_index
        except Exception:
            pass

    async def _stage_sequential(self, stop_event) -> StageResult:
        """Complete items in platform order with exactly one advancement.

        A completed page is never re-opened merely to press CONTINUE;
        when Ember does not change the URL, the next pending item is
        opened directly. This removes the old completed-lesson loop.
        """
        driver = self.driver
        attempts: dict[str, int] = {}
        stalls = 0
        def pending_items(exclude: str = "") -> list[LessonItem]:
            # failed items with attempts left stay in the queue - quizzes
            # are the certificate gate, they must be retried
            out = []
            for i in self.items:
                if i.ident == exclude:
                    continue
                if getattr(i, "platform_completed", False):
                    continue
                res = self.item_results.get(i.ident)
                if res is not None and res.ok:
                    continue
                if res is not None and attempts.get(i.ident, 0) >= 2:
                    continue
                out.append(i)
            return out

        def completed_count() -> int:
            return len(self.items) - len(pending_items())

        def next_pending_after(ident: str) -> LessonItem | None:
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

        def first_incomplete_item() -> LessonItem | None:
            """The earliest curriculum item not yet completed - used when a
            prerequisite gate names an earlier module: go back and finish
            the missed lesson/quiz there instead of reloading forward."""
            remaining = pending_items()
            return remaining[0] if remaining else None

        async def advance_or_handoff() -> bool:
            if await driver.advance():
                return True
            try:
                return bool((await driver.page.evaluate(PAGE_STATE_JS)).get("manual_finish"))
            except Exception:
                return False

        for _ in range(240):
            if stop_event is not None and stop_event.is_set():
                break
            # classify the current page in one round-trip and act on it
            try:
                st = await driver.page.evaluate(PAGE_STATE_JS)
            except Exception:
                st = None

            if st and st.get("manual_finish"):
                return StageResult("complete_lessons", "skipped",
                                   "Final course steps handed to the participant")
            if self.items and completed_count() == len(self.items):
                break
            if st and st.get("completed") and st.get("has_continue"):
                # any completion screen (survey/quiz/lesson): press
                # CONTINUE immediately and move on
                await driver.advance()
                continue
            if st and st.get("gated"):
                # Prerequisite gate ("complete all prerequisites in
                # MODULE X"): jump back to the earliest incomplete item -
                # the missed video/quiz in that earlier module - instead
                # of walking forward into more locked chapters.
                back = first_incomplete_item()
                self.db.log(
                    "prerequisite gate: returning to first incomplete item "
                    f"{back.ident if back else 'none'}"
                    f" (chapter {back.chapter if back else '?'})",
                    session_id=self.session.get("session_id"))
                if back is None:
                    break
                await driver.goto(back.url)
                await driver.wait_content(timeout=8000)
                continue

            url = driver.page.url or ""
            item = self._item_for_url(url)
            if item is None:
                _, parsed_ident = parse_kind(url)
                item = next((i for i in self.items
                             if i.ident == parsed_ident), None)
            if item is None:
                # Recovery for the player root, an expired session, or a
                # half-finished Ember transition. Never synthesize an
                # "unknown" lesson from sign-in/completion URLs.
                nxt = next_pending_after("")
                if nxt is None:
                    break
                try:
                    await driver.goto(nxt.url)
                    await driver.wait_content(timeout=3500)
                except Exception as exc:
                    return StageResult("complete_lessons", "failed",
                                       f"navigation recovery: {exc}")
                continue

            if item.is_final_survey:
                return StageResult("complete_lessons", "skipped",
                                   "Final survey handed to the participant")
            ident = item.ident
            prev = self.item_results.get(ident)
            if prev is not None:
                # already handled this run: advance or move past it, never
                # rework it - that is what caused loops back to lesson one
                if prev.ok:
                    advanced = await advance_or_handoff()
                    if not advanced:
                        nxt = next_pending_after(ident)
                        if nxt is None:
                            break
                        await driver.goto(nxt.url)
                        await driver.wait_content(timeout=8000)
                else:
                    nxt = next_pending_after(ident)
                    if nxt is None:
                        break
                    await driver.goto(nxt.url)
                    await driver.wait_content(timeout=8000)
                continue

            # the platform remembers completed items across requeues:
            # recognize them and move on instead of redoing them
            try:
                if await driver.is_completed():
                    self.item_results[ident] = Outcome(
                        True, "already complete on platform")
                    self.db.log(f"item {ident} [{item.kind}]: "
                                f"already complete on platform",
                                session_id=self.session.get("session_id"))
                    advanced = await advance_or_handoff()
                    if not advanced:
                        nxt = next_pending_after(ident)
                        if nxt is not None:
                            await driver.goto(nxt.url)
                            await driver.wait_content(timeout=8000)
                    continue
            except Exception:
                pass

            t0 = time.monotonic()
            try:
                out = await driver.complete_item(item, self.participant)
            except Exception as exc:
                out = Outcome(False, f"{type(exc).__name__}: {exc}")
            if out.data.get("handoff_required"):
                return StageResult("complete_lessons", "skipped",
                                   "Final course steps handed to the participant")
            ms = int((time.monotonic() - t0) * 1000)
            self.item_results[ident] = out
            self._log_item(ident, item.kind, out)
            self.db.log(f"timing item {ident} [{item.kind}]: {ms}ms",
                        session_id=self.session.get("session_id"))

            if not out.ok:
                attempts[ident] = attempts.get(ident, 0) + 1
                stalls += 1
                if attempts[ident] >= 2:
                    # give up on this item and walk on; gated items fail
                    # fast, so the chain still sweeps the course
                    nxt = next_pending_after(ident)
                    if nxt is None or stalls >= 8:
                        break
                    await driver.goto(nxt.url)
                    await driver.wait_content(timeout=8000)
                    continue

            stalls = 0
            if self.items and completed_count() == len(self.items):
                break
            if not out.data.get("advanced"):
                advanced = await advance_or_handoff()
                if not advanced:
                    nxt = next_pending_after(ident)
                    if nxt is not None:
                        await driver.goto(nxt.url)
                        await driver.wait_content(timeout=8000)

        done = completed_count()
        ok = done == len(self.items) and bool(self.items)
        return StageResult(
            "complete_lessons", "ok" if ok else "failed",
            f"{done}/{len(self.items)} items in sequential chain mode",
            observations={"completed": done, "total": len(self.items)})

    def _item_for_url(self, url: str):
        for item in self.items:
            if url and (url == item.url or url.rstrip("/") ==
                        (item.url or "").rstrip("/")):
                return item
        return None

    def _log_item(self, ident: str, kind: str, out) -> None:
        self.db.log(f"item {ident} [{kind}]: "
                    f"{'ok' if out.ok else 'FAIL'} {out.detail[:140]}",
                    session_id=self.session.get("session_id"))

    async def stage_handover(self) -> StageResult:
        """Record the participant's navigation until a verified certificate opens."""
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
            out = await self.driver.capture_certificate(
                self.participant.get("full_name") or "")
            if out.ok:
                self.db.log(out.detail, session_id=self.session.get("session_id"))
                return StageResult("handover", "ok", out.detail, observations=out.data)
            await asyncio.sleep(2)
        return StageResult("handover", "failed",
                           "handover ended before a certificate could be verified")

    async def stage_assessments(self) -> StageResult:
        quizzes = [i for i in self.items if i.kind == "quiz"]
        if not quizzes:
            return StageResult("assessments", "skipped", "no quizzes in course")
        done = [q for q in quizzes
                if (self.item_results.get(q.ident) or Outcome(False)).ok]
        return StageResult(
            "assessments", "ok" if len(done) == len(quizzes) else "failed",
            f"{len(done)}/{len(quizzes)} quizzes completed")

    async def stage_surveys(self) -> StageResult:
        surveys = [i for i in self.items if i.kind == "survey"]
        if not surveys:
            return StageResult("surveys", "skipped", "no surveys in course")
        done = [s for s in surveys
                if (self.item_results.get(s.ident) or Outcome(False)).ok]
        return StageResult(
            "surveys", "ok" if len(done) == len(surveys) else "failed",
            f"{len(done)}/{len(surveys)} surveys completed")

    async def stage_certificate(self) -> StageResult:
        name = self.participant.get("full_name") or ""
        instruction = (
            "Complete all lessons, assessments, and surveys until the course "
            "player shows 100%. In the open course tab, finish Let's hear from you and use "
            "Complete & Continue if shown. Then open Get your certificate "
            "from the sidebar to save the verified certificate."
        )
        out = await self.driver.capture_certificate(name)
        if not out.ok and self.browser.headless:
            return StageResult("certificate", "failed",
                               "Certificate handoff needs a visible browser")
        if not out.ok:
            page = self.driver.page
            self._record(StageResult("awaiting_certificate", "waiting",
                                     instruction, page.url))
            self._logf(instruction)
            if not page.is_closed():
                await page.bring_to_front()
            while page.context.pages:
                await self._wait_if_paused()
                if self._stop_event is not None and self._stop_event.is_set():
                    return StageResult("certificate", "skipped",
                                       "Stopped while waiting for certificate")
                out = await self.driver.capture_certificate(name)
                if out.ok:
                    break
                await asyncio.sleep(1)
            else:
                return StageResult("certificate", "failed",
                                   "Course browser closed before certificate verification")
        return StageResult("certificate", "ok" if out.ok else "failed", out.detail,
                           observations=out.data)

    async def stage_finalize(self) -> StageResult:
        cert = next((t for t in reversed(self.trace) if t.name == "certificate"), None)
        if (cert and cert.status == "ok" and cert.observations.get("_image")
                and cert.observations.get("verification") == "issuer_record"
                and cert.observations.get("course_progress_percent") == 100):
            rec = self.evidence.save_certificate(
                self.session, self.participant,
                cert.observations["_image"],
                cert.observations.get("width", 0),
                cert.observations.get("height", 0),
                stage_details={
                    "selector": cert.observations.get("selector"),
                    "verification": cert.observations["verification"],
                    "course_progress_percent": 100,
                },
            )
            return StageResult("finalize", "ok",
                               f"evidence saved: {rec['image_path']}")
        return StageResult("finalize", "skipped", "no verified certificate to finalize")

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
                # The participant takes the course and opens their certificate.
                await self._stage("handover", self.stage_handover)
                hv = self.trace[-1]
                if hv.status == "ok" and hv.observations.get("_image"):
                    self._record(StageResult(
                        "certificate", "ok", hv.detail,
                        observations=hv.observations))
                await self._stage("finalize", self.stage_finalize)
                return self.trace_dicts()
            lessons = await self._stage("complete_lessons",
                                        self.stage_complete_lessons, stop_event)
            if lessons.status != "skipped":
                await self._stage("assessments", self.stage_assessments)
                await self._stage("surveys", self.stage_surveys)
            await self._stage("certificate", self.stage_certificate)
            await self._stage("finalize", self.stage_finalize)
        finally:
            for worker in self._workers:
                await worker.close()
            self._workers = []
            if owns_browser:
                await self.browser.stop()
                self.browser = None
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
