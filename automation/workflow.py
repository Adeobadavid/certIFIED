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
import time

from .browser import BrowserSession
from .thinkific import LessonItem, Outcome, ThinkificDriver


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

    async def _stage(self, name: str, fn, *args, **kwargs) -> StageResult:
        """Run one stage with configured retries."""
        retries = int(self.course.get("step_retries", 2))
        last_err = ""
        for attempt in range(retries + 1):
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
        """Complete every curriculum item, chapter by chapter.

        Chapters are prerequisite-gated, so they run strictly in DOM
        order. Inside a chapter the items are independent, so they are
        split across forked pages (same authenticated context) and run
        concurrently. Failures are retried once sequentially.
        """
        driver = self.driver
        items = self.items
        if not items:
            return StageResult("complete_lessons", "failed", "no items")

        # group by chapter, preserving DOM order
        chapters: list[str] = []
        by_chapter: dict[str, list[LessonItem]] = {}
        for it in items:
            key = it.chapter or f"__chapter_{it.index}"
            if key not in by_chapter:
                by_chapter[key] = []
                chapters.append(key)
            by_chapter[key].append(it)

        workers = max(1, int(self.course.get("lesson_workers", 6)))
        completed: list[LessonItem] = []
        failed: list[LessonItem] = []

        for ch in chapters:
            if stop_event is not None and stop_event.is_set():
                break
            chunk = by_chapter[ch]
            if workers > 1 and len(chunk) > 1:
                await self._complete_chunk_parallel(chunk, stop_event)
            else:
                for it in chunk:
                    res = await driver.complete_item(it, self.participant)
                    self.item_results[it.ident] = res
                    self._log_item(it, res)
            # sequential retry for whatever failed (incl. prerequisite gates)
            for it in chunk:
                res = self.item_results.get(it.ident)
                if res is not None and res.ok:
                    continue
                res = await driver.complete_item(it, self.participant)
                self.item_results[it.ident] = res
                self._log_item(it, res)
            for it in chunk:
                res = self.item_results.get(it.ident)
                (completed if (res and res.ok) else failed).append(it)
            self.db.log(
                f"chapter '{ch[:60]}' done: "
                f"{sum(1 for i in chunk if self.item_results.get(i.ident) and self.item_results[i.ident].ok)}"
                f"/{len(chunk)}", session_id=self.session.get("session_id"))

        ok_count = len(completed)
        detail = f"{ok_count}/{len(items)} items completed"
        if failed:
            detail += "; failed: " + ", ".join(
                (f.title or f.ident) for f in failed[:6])
            if ok_count < len(items) * 0.5:
                return StageResult("complete_lessons", "failed", detail)
        return StageResult("complete_lessons", "ok" if not failed else "failed",
                          detail,
                          observations={"completed": ok_count,
                                         "total": len(items)})

    async def _complete_chunk_parallel(self, chunk: list[LessonItem],
                                       stop_event) -> None:
        """Run one chapter's items concurrently on forked pages."""
        n = min(len(chunk), int(self.course.get("lesson_workers", 6)))
        blocks: list[list[LessonItem]] = [[] for _ in range(n)]
        for i, it in enumerate(chunk):
            blocks[i % n].append(it)
        blocks = [b for b in blocks if b]
        # one persistent worker per block, reused across chapters
        while len(self._workers) < len(blocks):
            self._workers.append(await self.driver.fork())
        tasks = [self._worker_block(self._workers[i], block, stop_event)
                 for i, block in enumerate(blocks)]
        await asyncio.gather(*tasks)

    def _log_item(self, item: LessonItem, res: Outcome) -> None:
        self.db.log(
            f"item {item.index}/{len(self.items)} [{item.kind}] "
            f"{item.ident}: {'ok' if res.ok else 'FAIL'} "
            f"{res.detail[:110]}",
            session_id=self.session.get("session_id"))

    async def _worker_block(self, worker: ThinkificDriver,
                           block: list[LessonItem], stop_event) -> None:
        if not worker._fast_nav_ready:
            # load the player once so later items can use fast in-app
            # navigation instead of full page reloads
            try:
                own = await worker.harvest(reload=True)
                by_url = {i.url: i for i in own}
                for it in block:
                    mine = by_url.get(it.url)
                    if mine is not None:
                        it.dom_index = mine.dom_index
            except Exception:
                pass
        for it in block:
            if stop_event is not None and stop_event.is_set():
                self.item_results[it.ident] = Outcome(False, "stopped")
                continue
            try:
                res = await worker.complete_item(it, self.participant)
                self.item_results[it.ident] = res
                self._log_item(it, res)
            except Exception as exc:  # noqa: BLE001
                res = Outcome(False, str(exc))
                self.item_results[it.ident] = res
                self._log_item(it, res)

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
        out = await self.driver.capture_certificate()
        if out.ok:
            return StageResult("certificate", "ok", out.detail,
                              observations=out.data)
        return StageResult("certificate", "failed", out.detail,
                           observations=out.data)

    async def stage_finalize(self) -> StageResult:
        cert = next((t for t in self.trace if t.name == "certificate"), None)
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
                 stop_event=None) -> list[dict]:
        """Execute the full workflow for one session; return the trace."""
        self.session = session
        self.participant = participant
        self.trace = []
        self.items = []
        self.item_results = {}
        self._workers = []
        timeout_ms = int(self.course.get("navigation_timeout_ms", 60000))
        self.browser = BrowserSession(
            headless=bool(self.course.get("headless", True)),
            timeout_ms=timeout_ms,
            user_data_dir=self._profile_dir()
            if self.course.get("use_persistent_profile") else None,
        )
        await self.browser.start()
        sid = session.get("session_id")

        def _log(message: str) -> None:
            self.db.log(str(message), session_id=sid)

        self.driver = ThinkificDriver(
            self.browser.page, timeout_ms=timeout_ms, log=_log,
            assessment_option=participant.get("assessment_option", "B"),
        )
        try:
            await self._stage("register_or_login",
                              self.stage_register_or_login)
            if self.trace[-1].status == "failed":
                return self.trace_dicts()
            await self._stage("enter_course", self.stage_enter_course)
            if self.trace[-1].status == "failed":
                return self.trace_dicts()
            await self._stage("complete_lessons",
                             self.stage_complete_lessons, stop_event)
            await self._stage("assessments", self.stage_assessments)
            await self._stage("surveys", self.stage_surveys)
            await self._stage("certificate", self.stage_certificate)
            await self._stage("finalize", self.stage_finalize)
        finally:
            for worker in self._workers:
                await worker.close()
            await self.browser.stop()
            self.browser = None
        return self.trace_dicts()


def _json(obj) -> str:
    import json
    return json.dumps(obj, default=str)
