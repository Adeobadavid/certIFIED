from pathlib import Path
p = Path("automation/engine.py")
src = p.read_text(encoding="utf-8")
start = src.index("    async def _run_batch_async")
end = src.index("    # ------------------------------------------------------------------\n    def status")
new = '''    async def _run_batch_async(self, batch_id: str, gap: float) -> None:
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
                # run up to `parallel` sessions at the same time; with
                # parallel > 1 each gets its OWN stealth browser (own
                # cookies, own Cloudflare verdict)
                parallel = max(1, int(self.config.get("batch", {})
                                      .get("parallel", 1)))
                batch_now = runnable[:parallel]
                await asyncio.gather(*(
                    self._run_one(sid, batch_id, retry_at, failures)
                    for sid in batch_now))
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
        parallel = max(1, int(self.config.get("batch", {})
                              .get("parallel", 1)))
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
            if own_browser:
                browser = await self._open_browser()
            else:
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
            if status != "completed":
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
            # workflow intelligence
            report = analyzer.diagnose(trace, None, db=self.db)
            note = await asyncio.to_thread(
                analyzer.ai_assist, report, self.config.get("brain"))
            self.db.log(f"Diagnosis [{sid}]: {note}", session_id=sid)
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

'''
p.write_text(src[:start] + new + src[end:], encoding="utf-8")
print("rewritten")
