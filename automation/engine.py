"""Session runner engine: batch orchestration with Start/Pause/Resume/Stop.

Runs in a background thread. Each session generates a Nigerian participant
profile, executes the course workflow through Playwright/Chromium, records
stages, captures certificates, and analyses the result against the learned
workflow baseline.
"""
from __future__ import annotations

import asyncio
import json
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
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._paused = threading.Event()
        self.current_session: str | None = None
        self.started_at: str | None = None
        self._browser = None

    # ------------------------------------------------------------------
    # public controls
    # ------------------------------------------------------------------
    def start(self, sessions: int | None = None, interval: float | None = None,
              scenario: str | None = None,
              scenarios: list[str] | None = None,
              batch_override: str | None = None) -> dict:
        with self.lock:
            if self.state == self.RUNNING:
                return {"ok": False, "message": "Already running"}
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
                profiles = generate_batch(count, batch_id,
                                          scenario=scenario or "default",
                                          scenarios=scenarios)
                for p in profiles:
                    pid = self.db.insert_participant(p,
                                                     session_id=p["session_id"])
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
            self.state = self.STOPPED
            self._stop.set()
            self._wake.set()
            self.db.log("Engine stopped")
            return {"ok": True}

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
                if self.state != self.STOPPED:
                    self.state = self.IDLE
            self.db.log("Batch finished" if not self._stop.is_set()
                        else "Batch stopped")

    async def _open_browser(self):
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
        )
        await browser.start()
        self._browser = browser
        return browser

    async def _run_batch_async(self, batch_id: str, gap: float) -> None:
        # Cloudflare hands out verdicts in time-waves: a bad window makes
        # every sign-up lose. Failed sessions are requeued with a cooldown
        # so the batch keeps making progress instead of stalling.
        retry_at: dict[str, float] = {}
        failures: dict[str, int] = {}
        try:
            while not self._stop.is_set():
                pending = self.db.pending_session_ids(batch_id)
                if not pending:
                    break
                waiting = [s for s in pending
                           if retry_at.get(s, 0.0) > time.monotonic()]
                runnable = [s for s in pending if s not in set(waiting)]
                if not runnable:
                    if waiting:
                        wake = min(retry_at[s] for s in waiting)
                        await asyncio.sleep(max(1.0, wake - time.monotonic()))
                        continue
                    break
                # run up to `parallel` sessions concurrently, each on its
                # OWN stealth browser with a staggered launch (one-IP
                # bursts trip Cloudflare rate limits, so launches are
                # spaced out)
                parallel = max(1, min(10, int(
                    self.config.get("batch", {}).get("parallel", 1))))
                batch_now = runnable[:parallel]
                if len(batch_now) == 1:
                    await self._run_one(batch_now[0], batch_id, retry_at,
                                        failures)
                else:
                    async def staggered(sid, idx):
                        await asyncio.sleep(idx * 2.0)
                        await self._run_one(sid, batch_id, retry_at,
                                            failures)
                    await asyncio.gather(*(
                        staggered(sid, i)
                        for i, sid in enumerate(batch_now)))
                # interval between rounds: zero means the next loops start
                # immediately after these finish
                deadline = time.monotonic() + max(0.0, gap)
                while time.monotonic() < deadline:
                    if self._stop.is_set():
                        break
                    if self.state == self.PAUSED:
                        if not self._wait_if_paused():
                            break
                        deadline = time.monotonic() + gap
                    await asyncio.sleep(0.5)
        finally:
            # requeue any session left mid-flight: a stopped or crashed
            # batch must never lose work
            try:
                for r in self.db.query(
                        "SELECT session_id FROM sessions "
                        "WHERE status = 'running'"):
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

    async def _run_one(self, sid: str, batch_id: str,
                       retry_at: dict, failures: dict) -> None:
        """Run one session. With parallel > 1 each call owns a dedicated
        stealth browser; with parallel == 1 the batch-shared browser is
        reused (fastest single-loop mode)."""
        # parallel > 1: each concurrent loop owns a dedicated stealth
        # browser; parallel == 1 reuses the single batch-shared browser
        parallel = max(1, min(10, int(
            self.config.get("batch", {}).get("parallel", 1))))
        own_browser = parallel > 1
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
        browser = None
        try:
            browser = self._browser or await self._open_browser()
            try:
                wf = CourseWorkflow(self.config, self.db, self.evidence)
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
                    retry_at[sid] = time.monotonic() + 90
                    self.db.update_session(
                        sid, status="pending",
                        current_stage=None, completed_at=None)
                    self.db.log(
                        f"Session {sid} requeued "
                        f"(attempt {failures[sid]}, retry in 90s)",
                        session_id=sid)
            try:
                flow = "handover" if wf.course.get("handover") else "automatic"
                history_note = analyzer.learn_from_trace(trace, self.db, flow)
                if history_note:
                    self.db.log(f"Workflow history: {history_note}", session_id=sid)
                report = analyzer.diagnose(trace, None, db=self.db)
                note = await asyncio.to_thread(
                    analyzer.ai_assist, report, self.config.get("brain"))
                self.db.log(f"Diagnosis [{sid}]: {note}", session_id=sid)
            except Exception as exc:  # noqa: BLE001
                self.db.log(f"Workflow diagnosis unavailable: {exc}",
                            level="WARNING", session_id=sid)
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

    # ------------------------------------------------------------------
    def status(self) -> dict:
        stats = self.db.stats()
        stats.update({
            "engine_state": self.state,
            "current_session": self.current_session,
            "started_at": self.started_at,
            "speed_sessions_per_hour": self._speed(),
            "playwright": _pw_status(),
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
