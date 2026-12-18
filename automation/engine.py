"""Session runner engine: batch orchestration with Start/Pause/Resume/Stop.

Runs in a background thread. Each session generates a Nigerian participant
profile, executes the course workflow through Playwright/Chromium, records
stages, captures certificates, and analyses the result against the learned
workflow baseline.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import threading
import time
from datetime import datetime

from data.database import Database
from data.generator import generate_batch, new_batch_id
from workflows import analyzer

from .evidence import EvidenceManager
from .workflow import CourseWorkflow


class _BrowserLost(Exception):
    """The shared browser died mid-session; reopen and requeue."""


class Engine:
    """Coordinates batches of course sessions."""

    IDLE, RUNNING, PAUSED, STOPPED = "idle", "running", "paused", "stopped"

    STOPPING = "stopping"

    def __init__(self, config: dict, db: Database | None = None):
        self.config = config
        self.db = db or Database(config.get("database", {}).get("path"))
        ev_cfg = config.get("evidence", {})
        self.evidence = EvidenceManager(
            self.db,
            drive_folder=ev_cfg.get("drive_folder", ""),
            dedupe=bool(ev_cfg.get("dedupe_by_sha256", True)),
        )
        self.state = self.IDLE
        # sessions left "running" by a killed server rejoin the queue
        try:
            self.db.execute(
                "UPDATE sessions SET status='pending' "
                "WHERE status='running'")
        except Exception:
            pass
        self.lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._batch_task: asyncio.Task | None = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._paused = threading.Event()
        self.current_session: str | None = None
        self.started_at: str | None = None
        self._browser = None
        # Cloudflare-wave relief: one manager per process, so a profile
        # switched mid-batch keeps serving every later signup
        from automation.vpn import VpnManager
        self.vpn = VpnManager(
            config,
            log=lambda msg, *a, **k: self.db.log(str(msg)),
        )
        # active manual-resume attempts: session_id -> attempt record
        self._resume_attempts: dict[str, dict] = {}

    # ------------------------------------------------------------------
    # public controls
    # ------------------------------------------------------------------
    def start(self, sessions: int | None = None, interval: float | None = None,
              scenario: str | None = None,
              scenarios: list[str] | None = None,
              batch_override: str | None = None) -> dict:
        with self.lock:
            if self.state in (self.RUNNING, self.PAUSED, self.STOPPING):
                return {"ok": False, "message": f"Engine is {self.state}"}
            batch_cfg = self.config.get("batch", {})
            count = int(sessions or batch_cfg.get("sessions_per_batch", 5))
            gap = float(interval if interval is not None
                        else batch_cfg.get("interval_seconds", 30))
            if count < 1 or count > 100:
                return {"ok": False, "message": "sessions must be between 1 and 100"}
            if gap < 0 or gap > 3600:
                return {"ok": False, "message": "interval_seconds must be between 0 and 3600"}
            batch_id = batch_override or new_batch_id()
            if not (batch_override
                    and self.db.count_sessions(batch_id=batch_id)):
                # REUSE FIRST: participants whose account exists but whose
                # session never produced a certificate are re-queued with
                # their existing identity; new accounts only when exhausted.
                from data.generator import generate_session_id
                reused = self._reusable_participants(count)
                for i, p in enumerate(reused, 1):
                    sid = generate_session_id(batch_id, i)
                    self.db.insert_session(sid, batch_id,
                                           participant_id=p["id"],
                                           reused=True)
                    self.db.log(f"Reusing existing account for {sid} "
                                 f"({p['email']})", session_id=sid)
                remaining = count - len(reused)
                if remaining > 0:
                    profiles = generate_batch(
                        remaining, batch_id,
                        scenario=scenario or "default",
                        scenarios=scenarios)
                    for p in profiles:
                        pid = self.db.insert_participant(
                            p, session_id=p["session_id"])
                        self.db.insert_session(p["session_id"], batch_id,
                                               participant_id=pid)
                queued = count
            else:
                queued = len(self.db.pending_session_ids(batch_id))
            self.db.log(f"Batch {batch_id} queued with {queued} session(s)")
            self._stop.clear()
            self._paused.clear()
            self._wake.set()
            self.state = self.RUNNING
            self.started_at = datetime.now().isoformat(timespec="seconds")
            self._thread = threading.Thread(
                target=self._run_batch, args=(batch_id, gap),
                name="certified-engine", daemon=True)
            self._thread.start()
            return {"ok": True, "batch_id": batch_id, "sessions": queued,
                    "interval_seconds": gap}

    def pause(self) -> dict:
        with self.lock:
            if self.state != self.RUNNING:
                return {"ok": False, "message": "Not running"}
            self.state = self.PAUSED
            self._paused.set()
            self.db.log("Engine paused")
            return {"ok": True}

    def resume(self) -> dict:
        with self.lock:
            if self.state != self.PAUSED:
                return {"ok": False, "message": "Not paused"}
            self.state = self.RUNNING
            self._paused.clear()
            self._wake.set()
            self.db.log("Engine resumed")
            return {"ok": True}

    def stop(self) -> dict:
        with self.lock:
            if self.state not in (self.RUNNING, self.PAUSED):
                return {"ok": False, "message": "Nothing to stop"}
            self.state = self.STOPPING
            self._stop.set()
            self._wake.set()
            task = self._batch_task
            if task is not None:
                task.get_loop().call_soon_threadsafe(task.cancel)
            self.db.log("Stop requested")
            return {"ok": True}

    def _reusable_participants(self, count: int) -> list[dict]:
        """Participants with an existing account who NEVER got a certificate.
        
        Priority order:
        1. Sessions that logged in (past register_or_login) but didn't finish - 
           ordered by furthest stage reached (furthest first)
        2. Sessions that never got past registration
        """
        # Use a simpler approach: find max stage per participant via stage_trace
        # SQLite JSON1 extension: use json_each to iterate array elements
        rows = self.db.query("""
            WITH participant_stages AS (
                SELECT s.participant_id, s.rowid as session_rowid,
                       json_each.value->>'$.name' as stage_name
                FROM sessions s, json_each(s.stage_trace)
                WHERE s.participant_id IS NOT NULL
            ),
            participant_max_stage AS (
                SELECT participant_id, 
                       MAX(session_rowid) as last_rowid,
                       MAX(CASE 
                           WHEN stage_name LIKE '%certificate%' THEN 5
                           WHEN stage_name LIKE '%survey%' THEN 4
                           WHEN stage_name LIKE '%assessment%' THEN 3
                           WHEN stage_name LIKE '%complete_lesson%' THEN 2
                           WHEN stage_name LIKE '%enter_course%' THEN 1
                           WHEN stage_name LIKE '%register_or_login%' THEN 1
                           ELSE 0 
                       END) as max_stage
                FROM participant_stages
                GROUP BY participant_id
            )
            SELECT DISTINCT p.*, pms.max_stage, pms.last_rowid
            FROM participants p
            JOIN participant_max_stage pms ON pms.participant_id = p.id
            WHERE NOT EXISTS (
                SELECT 1 FROM certificates c
                JOIN sessions s2 ON s2.session_id = c.session_id
                WHERE s2.participant_id = p.id
            )
            /* HISTORY TRUTH: a certificate row can be deleted later, but
               the session history remembers it - any loop whose trace
               captured a certificate (or saved evidence) disqualifies
               the credential from reuse. */
            AND NOT EXISTS (
                SELECT 1 FROM sessions s3
                WHERE s3.participant_id = p.id
                  AND ((s3.certificate_path IS NOT NULL
                        AND s3.certificate_path <> '')
                       OR s3.stage_trace LIKE
                          '%"name": "certificate", "status": "ok"%'
                       OR s3.stage_trace LIKE
                          '%"name": "finalize", "status": "ok"%')
            )
            AND p.email IS NOT NULL AND p.email <> ''
            ORDER BY pms.max_stage DESC, pms.last_rowid DESC
            LIMIT ?
        """, (count,))
        return rows

    # ------------------------------------------------------------------
    # manual resume: participant signs in by hand, we watch for the
    # verified certificate and attach it to the ORIGINAL session
    # ------------------------------------------------------------------
    def resume_session(self, session_id: str) -> dict:
        """Start (or reuse) a manual-resume attempt for one session.

        Eligibility is re-checked server-side here: the saved trace must
        contain a successful register_or_login / enter_course and no
        certificate may exist for the session. The stored participant
        password is never read, displayed, or logged.
        """
        ok, reason = self.db.session_resumable(session_id)
        if not ok:
            return {"ok": False, "message": f"Not resumable: {reason}"}
        with self.lock:
            existing = self._resume_attempts.get(session_id)
            if existing and existing.get("status") == "running":
                return {"ok": True, "session_id": session_id,
                        "already_running": True,
                        "message": "Resume attempt already active"}
            self._resume_attempts[session_id] = {
                "session_id": session_id, "status": "running",
                "started_at": datetime.now().isoformat(timespec="seconds"),
            }
            thread = threading.Thread(
                target=self._resume_thread, args=(session_id,),
                name=f"resume-{session_id[-8:]}", daemon=True)
            thread.start()
        self.db.log(f"Resume requested for {session_id}: participant signs "
                    f"in manually on the course sign-in page",
                    session_id=session_id)
        return {"ok": True, "session_id": session_id,
                "message": "Resume started - sign in in the opened browser, "
                           "then open your certificate"}

    def _resume_thread(self, session_id: str) -> None:
        try:
            asyncio.run(self._resume_session_async(session_id))
        except Exception as exc:  # noqa: BLE001
            self.db.log(f"Resume attempt crashed: {exc}", level="ERROR",
                        session_id=session_id)
        finally:
            with self.lock:
                att = self._resume_attempts.get(session_id)
                if att:
                    att["status"] = "done"
                    att["finished_at"] = datetime.now().isoformat(
                        timespec="seconds")

    async def _resume_session_async(self, session_id: str) -> None:
        from .browser import BrowserSession
        from .thinkific import MODULE_PROGRESS_JS, SIGN_IN
        session = self.db.get_session(session_id)
        if not session:
            return
        participant = (self.db.get_participant(session["participant_id"])
                       if session.get("participant_id") else None)
        # NOTE: participant["password"] is intentionally never accessed.
        recipient = (participant or {}).get("full_name") or ""
        course = self.config.get("course", {})
        browser = BrowserSession(
            headless=False,  # the participant must type credentials by hand
            timeout_ms=int(course.get("navigation_timeout_ms", 60000)),
            user_data_dir=None,
            assist_extension=bool(course.get("assist_extension")),
            cloak=bool(course.get("cloak_browser", True)),
            engine=str(course.get("browser_engine", "playwright")),
            block_assets=bool(course.get("block_assets", False)),
        )
        trace_add: list[dict] = []
        try:
            await browser.start()
            from .thinkific import ThinkificDriver
            driver = ThinkificDriver(browser.page, db=self.db,
                                     solve_captcha=browser.solve_captcha,
                                     vpn=self.vpn)
            await driver.goto(SIGN_IN)
            self.db.log(
                f"RESUME {session_id}: course sign-in page open "
                f"({SIGN_IN}) - participant signs in manually; watching "
                f"for a verified certificate page",
                session_id=session_id)
            closed = asyncio.Event()
            browser.page.on("close", lambda *_: closed.set())
            started = time.monotonic()
            last_checkpoint = None
            while not closed.is_set():
                if time.monotonic() - started > 1800:  # 30 min cap
                    break
                try:
                    modules = await browser.page.evaluate(MODULE_PROGRESS_JS)
                except Exception:
                    modules = []
                if modules and all(m["total"] is not None for m in modules):
                    remaining = next((m for m in modules if m["done"] < m["total"]), None)
                    checkpoint = (
                        f"Continue in {remaining['title']} "
                        f"({remaining['done']}/{remaining['total']} complete)"
                        if remaining else "All modules complete"
                    )
                    if checkpoint != last_checkpoint:
                        self.db.log(checkpoint, session_id=session_id)
                        last_checkpoint = checkpoint
                try:
                    out = await driver.capture_certificate(recipient)
                except Exception:
                    out = None
                if out and out.ok:
                    img = (out.data or {}).get("_image")
                    if img:
                        record = self.evidence.save_certificate(
                            session, participant, img,
                            width=(out.data or {}).get("width"),
                            height=(out.data or {}).get("height"),
                            stage_details={"flow": "manual_resume",
                                           "course_progress_percent": out.data["course_progress_percent"],
                                           "url": (out.data or {}).get("url")})
                        trace_add.append({
                            "name": "resume_session", "status": "ok",
                            "detail": "verified certificate captured during "
                                      f"manual resume: {record['image_path']}",
                            "at": datetime.now().isoformat(timespec="seconds")})
                        self._append_trace(session_id, trace_add)
                        self.db.log(
                            f"RESUME {session_id}: certificate verified and "
                            f"attached to the original session "
                            f"({os.path.basename(record['image_path'])})",
                            session_id=session_id)
                    return
                await asyncio.sleep(2)
            trace_add.append({
                "name": "resume_session", "status": "failed",
                "detail": "browser closed before a certificate could be "
                          "verified; session stays eligible to resume",
                "at": datetime.now().isoformat(timespec="seconds")})
            self._append_trace(session_id, trace_add)
            self.db.log(f"RESUME {session_id}: browser closed before "
                        f"verification - session remains resumable",
                        session_id=session_id)
        finally:
            try:
                await browser.stop()
            except Exception:
                pass

    def _append_trace(self, session_id: str, entries: list[dict]) -> None:
        """Append stage entries to the saved trace, preserving history."""
        s = self.db.get_session(session_id) or {}
        try:
            trace = json.loads(s.get("stage_trace") or "[]")
        except (ValueError, TypeError):
            trace = []
        trace.extend(entries)
        self.db.update_session(session_id, stage_trace=json.dumps(trace))

    def retry_failed(self, batch_id: str | None = None) -> dict:
        """Re-queue failed sessions for another attempt."""
        batch_id = batch_id or self.db.current_batch()
        ids = self.db.failed_session_ids(batch_id)
        for sid in ids:
            sess = self.db.get_session(sid)
            self.db.update_session(
                sid, status="pending", current_stage=None, last_error=None,
                retry_count=(sess or {}).get("retry_count", 0) + 1)
        self.db.log(f"Retry queued for {len(ids)} failed session(s) "
                   f"in {batch_id}")
        if ids and self.state == self.IDLE:
            return self.start(sessions=None, batch_override=batch_id)
        return {"ok": True, "requeued": len(ids), "batch_id": batch_id}

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------
    def _wait_if_paused(self) -> bool:
        """Block while paused. Returns False when stopping."""
        while self.state == self.PAUSED and not self._stop.is_set():
            self._wake.wait(timeout=1.0)
            self._wake.clear()
        return not self._stop.is_set()

    def _run_batch(self, batch_id: str, gap: float) -> None:
        """Run the whole batch on one event loop and one browser."""
        try:
            asyncio.run(self._run_batch_async(batch_id, gap))
        except Exception as exc:  # noqa: BLE001
            self.db.log(f"Engine crashed: {exc}", level="ERROR")
        finally:
            with self.lock:
                self.state = self.STOPPED if self._stop.is_set() else self.IDLE
            self.db.log("Batch finished" if not self._stop.is_set()
                        else "Batch stopped")

    async def _open_browser(self, own_browser: bool = True,
                            cookies: list | None = None,
                            proxy: str | None = None):
        from .browser import BrowserSession
        course = self.config.get("course", {})
        browser = BrowserSession(
            headless=bool(course.get("headless", True)),
            timeout_ms=int(course.get("navigation_timeout_ms", 60000)),
            user_data_dir=None,
            assist_extension=bool(course.get("assist_extension")),
            cloak=bool(course.get("cloak_browser", True)),
            engine=str(course.get("browser_engine", "playwright")),
            block_assets=bool(course.get("block_assets", False)),
            cookies=cookies,
            proxy=proxy,
        )
        try:
            await browser.start()
        except asyncio.CancelledError:
            await browser.stop()
            raise
        if not own_browser:
            self._browser = browser
        return browser

    async def _run_batch_async(self, batch_id: str, gap: float) -> None:
        try:
            with self.lock:
                if self._stop.is_set():
                    return
                self._batch_task = asyncio.create_task(self._run_rounds(batch_id, gap))
            await self._batch_task
        except asyncio.CancelledError:
            if not self._stop.is_set():
                raise
        finally:
            with self.lock:
                self._batch_task = None
            # requeue any session left mid-flight: a stopped or crashed
            # batch must never lose work
            try:
                for r in self.db.query(
                        "SELECT session_id FROM sessions "
                        "WHERE status = 'running' AND batch_id = ?", (batch_id,)):
                    self.db.update_session(r["session_id"], status="pending",
                                           current_stage=None)
            except Exception:
                pass
            if self._browser is not None:
                try:
                    await self._browser.stop()
                except Exception:
                    pass
                self._browser = None

    async def _run_rounds(self, batch_id: str, gap: float) -> None:
        # Continuous worker pool: `parallel` workers each pull the next
        # runnable session the MOMENT their previous one ends, so a
        # finished loop is immediately replaced - no batch barrier, no
        # waiting for the slowest session. Failed sessions are requeued
        # with a cooldown (Cloudflare time-waves) and picked up by any
        # free worker.
        retry_at: dict[str, float] = {}
        failures: dict[str, int] = {}
        batch_cfg = self.config.get("batch", {})
        continuous_mode = batch_cfg.get("continuous_mode", True)
        max_concurrent = batch_cfg.get("max_concurrent_browsers", 20)
        parallel = max(1, min(max_concurrent, int(
            batch_cfg.get("parallel", 1))))
        inflight: set[str] = set()
        claim_lock = asyncio.Lock()
        gen_lock = asyncio.Lock()

        async def paused_wait() -> bool:
            while self.state == self.PAUSED and not self._stop.is_set():
                await asyncio.sleep(0.5)
            return not self._stop.is_set()

        async def claim() -> str | None:
            """Atomically claim the next runnable pending session."""
            async with claim_lock:
                if self._stop.is_set():
                    return None
                pending = self.db.pending_session_ids(batch_id)
                now = time.monotonic()
                for sid in pending:
                    if sid in inflight:
                        continue
                    if retry_at.get(sid, 0.0) > now:
                        continue
                    inflight.add(sid)
                    try:
                        self.db.update_session(
                            sid, status="running",
                            started_at=Database.now())
                    except Exception:
                        pass
                    return sid
                return None

        async def generate_more() -> None:
            """Continuous mode: refill the queue when it runs dry.
            REUSE FIRST: existing accounts that never got a certificate
            are re-queued before registering brand-new ones."""
            async with gen_lock:
                if self.db.pending_session_ids(batch_id):
                    return
                from data.generator import generate_batch, generate_session_id
                count = 10
                reused = self._reusable_participants(count)
                for i, p in enumerate(reused, 1):
                    sid = generate_session_id(batch_id, 9000 + i)
                    self.db.insert_session(sid, batch_id,
                                           participant_id=p["id"],
                                           reused=True)
                self.db.log(f"Continuous mode: reusing {len(reused)} "
                            f"existing account(s) for {batch_id}")
                remaining = count - len(reused)
                if remaining > 0:
                    profiles = generate_batch(remaining, batch_id,
                                              scenario="default")
                    for p in profiles:
                        pid = self.db.insert_participant(
                            p, session_id=p["session_id"])
                        self.db.insert_session(p["session_id"], batch_id,
                                               participant_id=pid)

        async def worker(idx: int) -> None:
            if idx:
                # stagger launches: one-IP bursts trip Cloudflare
                await asyncio.sleep(idx * 1.0)
            while not self._stop.is_set():
                if not await paused_wait():
                    break
                sid = await claim()
                if sid is None:
                    pending = self.db.pending_session_ids(batch_id)
                    if not pending and continuous_mode:
                        await generate_more()
                        sid = await claim()
                    if sid is None:
                        if not pending and not continuous_mode:
                            break  # queue empty and no refills
                        # nothing runnable right now (cooldowns): poll
                        await asyncio.sleep(2.0)
                        continue
                try:
                    await self._run_one(sid, batch_id, retry_at,
                                        failures, worker_idx=idx)
                finally:
                    inflight.discard(sid)
                if gap > 0:
                    await asyncio.sleep(gap)

        await asyncio.gather(*(worker(i) for i in range(parallel)))

    async def _run_one(self, sid: str, batch_id: str,
                       retry_at: dict, failures: dict,
                       worker_idx: int = 0) -> None:
        """Run one session. Each session owns a dedicated stealth browser
        that is closed after certificate capture (fastest reliable mode)."""
        parallel = max(1, min(20, int(
            self.config.get("batch", {}).get("parallel", 1))))
        own_browser = True  # Always close browser after each session
        session = self.db.get_session(sid)
        participant_row = None
        if session and session.get("participant_id"):
            participant_row = self.db.get_participant(
                session["participant_id"])
        profile = dict(participant_row or {})
        from data.generator import SCENARIOS
        scen = profile.get("scenario") or "default"
        scen_cfg = SCENARIOS.get(scen, SCENARIOS["default"])
        # Restore the exact generated survey (incl. the ~35% school
        # answers) when the session is retried.
        try:
            stored_survey = json.loads(profile.get("survey_json") or "null")
        except (TypeError, ValueError):
            stored_survey = None
        profile["survey"] = stored_survey or dict(scen_cfg["survey"])
        profile["assessment_option"] = scen_cfg["assessment_option"]
        profile.setdefault("full_name", profile.get("full_name"))

        self.current_session = sid
        self.db.update_session(sid, status="running",
                              started_at=Database.now())
        self.db.log(f"Session {sid} started", session_id=sid)
        started = time.monotonic()
        # Prewarm the VPN egress so the most-blocked pages (signup /
        # sign-in) never meet a flagged raw IP; once switched the
        # profile persists process-wide and later blocks rotate again.
        if (self.vpn.enabled and self.vpn.prewarm
                and self.vpn.current is None):
            self.vpn.switch()
        cookies = None
        if session and session.get("participant_id"):
            raw = self.db.get_cf_cookies(session["participant_id"])
            if raw:
                try:
                    cookies = json.loads(raw)
                except Exception:
                    cookies = None
        # per-browser egress: worker i gets proxy pool slot i, so 10-20
        # parallel browsers run on 10-20 distinct IPs when a pool is
        # configured; without one they all share the machine egress
        proxy = None
        pool = self.vpn.proxy_pool
        if pool:
            proxy = pool[worker_idx % len(pool)]
            self.db.log(f"worker {worker_idx} signs up via proxy "
                        f"{proxy}", session_id=sid)
        browser = None
        try:
            if own_browser:
                # fresh stealth browser per session, closed in finally:
                # never reuse a stopped one from self._browser
                browser = await self._open_browser(own_browser=True,
                                                   cookies=cookies,
                                                   proxy=proxy)
            else:
                browser = (self._browser
                           or await self._open_browser(own_browser=False,
                                                      cookies=cookies,
                                                      proxy=proxy))
            try:
                wf = CourseWorkflow(self.config, self.db, self.evidence,
                                   vpn=self.vpn)
                trace = await wf.run(session, profile,
                                     stop_event=self._stop,
                                     pause_event=self._paused,
                                     browser=browser)
            except Exception as exc:
                # a dead browser must not kill the queue: drop it, requeue
                # the session, reopen fresh on the next iteration
                if ("closed" in str(exc).lower()
                        or "Target" in str(exc)
                        or "different loop" in str(exc)):
                    self.db.log(
                        f"Browser lost mid-session ({str(exc)[:80]});"
                        " reopening", session_id=sid)
                    if own_browser:
                        try:
                            await browser.stop()
                        except Exception:
                            pass
                    else:
                        try:
                            await self._browser.stop()
                        except Exception:
                            pass
                        self._browser = None
                    raise _BrowserLost(str(exc)) from exc
                raise
            ok = any(t["name"] == "finalize" and t["status"] == "ok"
                     for t in trace)
            if not ok:
                # a captured certificate IS the successful loop: count the
                # session as completed even when a trailing stage tripped
                # after the snip (evidence save, finalize retry, ...)
                ok = bool(self.db.query(
                    "SELECT id FROM certificates WHERE session_id = ?",
                    (sid,)))
            failed_stage = next((t for t in trace
                                 if t["status"] == "failed"), None)
            status = "completed" if ok else "failed"
            duration = round(time.monotonic() - started, 1)
            self.db.update_session(
                sid, status=status, completed_at=Database.now(),
                duration_seconds=duration,
                last_error=(failed_stage or {}).get("detail"))
            reached_handoff = any(
                stage["name"] in {"handover", "awaiting_certificate", "certificate"}
                for stage in trace)
            if status != "completed" and not reached_handoff and not self._stop.is_set():
                failures[sid] = failures.get(sid, 0) + 1
                if failures[sid] <= 3:
                    # Browser loss = 10s retry, other failures = 90s
                    is_browser_loss = failed_stage and (
                        "browser lost" in failed_stage.get("detail", "").lower()
                        or "target" in failed_stage.get("detail", "").lower()
                        or "closed" in failed_stage.get("detail", "").lower()
                    )
                    retry_delay = 10 if is_browser_loss else 90
                    retry_at[sid] = time.monotonic() + retry_delay
                    self.db.update_session(
                        sid, status="pending",
                        current_stage=None, completed_at=None)
                    self.db.log(
                        f"Session {sid} requeued "
                        f"(attempt {failures[sid]}, retry in {retry_delay}s)",
                        session_id=sid)
            # diagnosis tail runs in the background: the certificate is
            # already saved, so the browser closes and the next loop
            # starts within seconds instead of waiting on the brain
            flow = "handover" if wf.course.get("handover") else "automatic"
            asyncio.create_task(
                self._diagnose_tail(sid, trace, flow, session,
                                    failed_stage))
            if failed_stage:
                self.db.record_error(
                    failed_stage["detail"], session_id=sid,
                    batch_id=batch_id, stage=failed_stage["name"])
        except _BrowserLost as exc:
            self.db.update_session(
                sid, status="pending", current_stage=None,
                last_error=f"browser lost: {str(exc)[:80]}")
            failures[sid] = failures.get(sid, 0) + 1
            if failures[sid] <= 3:
                retry_at[sid] = time.monotonic() + 10
                self.db.log(
                    f"Session {sid} requeued after browser loss "
                    f"(attempt {failures[sid]})", session_id=sid)
            else:
                self.db.update_session(sid, status="failed",
                                       last_error=str(exc))
        except Exception as exc:  # noqa: BLE001
            self.db.update_session(
                sid, status="failed", completed_at=Database.now(),
                last_error=str(exc))
            self.db.record_error(str(exc), session_id=sid,
                                  batch_id=batch_id, stage="engine")
        finally:
            self.current_session = None
            if own_browser and browser is not None:
                try:
                    await browser.stop()
                except Exception:
                    pass

    async def _diagnose_tail(self, sid: str, trace: list, flow: str,
                             session: dict, failed_stage: dict | None) -> None:
        """Background diagnosis: workflow history, brain assist and the
        diagnostics learning layer - off the critical path so the next
        loop starts the moment the browser closes."""
        try:
            history_note = analyzer.learn_from_trace(trace, self.db, flow)
            if history_note:
                self.db.log(f"Workflow history: {history_note}",
                           session_id=sid)
            report = analyzer.diagnose(trace, None, db=self.db)
            note = await asyncio.to_thread(
                analyzer.ai_assist, report, self.config.get("brain"))
            self.db.log(f"Diagnosis [{sid}]: {note}", session_id=sid)
            try:
                from automation import diagnostics
                sess = self.db.get_session(sid) or session
                logs = self.db.query(
                    "SELECT message, session_id FROM logs"
                    " WHERE session_id = ? ORDER BY rowid DESC LIMIT 400",
                    (sid,))
                errs = self.db.query(
                    "SELECT message, session_id FROM errors"
                    " WHERE session_id = ? ORDER BY rowid DESC LIMIT 50",
                    (sid,))
                sess = dict(sess)
                sess["mode"] = flow
                ev = diagnostics.build_evidence(sess, logs, errs)
                if self.db.record_attempt(ev):
                    self.db.log(
                        f"Diagnostics: attempt recorded "
                        f"({ev['failure_category']} @ "
                        f"{ev['first_unresolved_failure']})",
                        session_id=sid)
            except Exception as exc:  # noqa: BLE001
                self.db.log(f"Diagnostics record skipped: {exc}",
                            level="WARNING", session_id=sid)
        except Exception as exc:  # noqa: BLE001
            self.db.log(f"Workflow diagnosis unavailable: {exc}",
                        level="WARNING", session_id=sid)

    # ------------------------------------------------------------------
    def status(self) -> dict:
        stats = self.db.stats()
        with self.lock:
            attempts = [dict(a) for a in self._resume_attempts.values()]
        stats["vpn"] = self.vpn.status()
        stats.update({
            "engine_state": self.state,
            "current_session": self.current_session,
            "started_at": self.started_at,
            "speed_sessions_per_hour": self._speed(),
            "playwright": _pw_status(),
            "resume_attempts": attempts,
        })
        return stats

    def _speed(self) -> float:
        rows = self.db.query(
            "SELECT AVG(duration_seconds) AS avg_d, COUNT(*) AS n"
            " FROM sessions WHERE status = 'completed'"
            " AND duration_seconds IS NOT NULL")
        avg = rows[0]["avg_d"]
        if not avg:
            return 0.0
        return round(3600.0 / avg, 2)


def _pw_status() -> dict:
    from .browser import playwright_available
    ok, detail = playwright_available()
    return {"available": ok, "detail": detail}
