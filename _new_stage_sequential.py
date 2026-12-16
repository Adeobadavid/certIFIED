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

        def pending_items(exclude: str = "") -> list[LessonItem]:
            """Every item the platform has not confirmed complete.

            A failed item stays in this list forever - dropping it was
            the bug that let whole modules be skipped.
            """
            out = []
            for i in self.items:
                if i.ident == exclude:
                    continue
                if getattr(i, "platform_completed", False):
                    continue
                res = self.item_results.get(i.ident)
                if res is not None and res.ok:
                    continue
                out.append(i)
            return out

        def completed_count() -> int:
            return len(self.items) - len(pending_items())

        def next_target(exclude: str = "") -> LessonItem | None:
            """Next pending item we have not attempted in this sweep."""
            for i in pending_items(exclude):
                if i.ident not in tried:
                    return i
            return None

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
            await driver.goto(item.url)
            await driver.wait_content(timeout=8000)

        # not standing on an item yet (fresh login): jump straight to
        # the first incomplete item - no detour through the player root
        if parse_kind(driver.page.url or "")[0] is None:
            nxt0 = next_target()
            await driver.goto(nxt0.url if nxt0 is not None else PLAYER)
            await asyncio.sleep(300 / 1000)

        while sweep < MAX_SWEEPS:
            tried = set()
            attempts = {}
            stalls = 0
            done_presses = 0
            finished = False

            for _ in range(400):
                if stop_event is not None and stop_event.is_set():
                    finished = True
                    break
                if self.items and completed_count() == len(self.items):
                    finished = True
                    break

                st = await page_state()
                item = current_item()

                # ---------------------------------------------------------
                # certificate CTA is visible but work is still pending:
                # finish the remaining items FIRST (the final survey)
                # ---------------------------------------------------------
                if st and st.get("certificate_cta"):
                    nxt = next_target()
                    if nxt is None:
                        self.db.log("GET YOUR CERTIFICATE visible in panel",
                                    session_id=sid)
                        break
                    self.db.log(f"CTA visible but '{nxt.ident}' pending - "
                                f"finishing remaining items first",
                                session_id=sid)
                    await goto_item(nxt)
                    continue

                # ---------------------------------------------------------
                # end-of-course screen: press Complete & Continue, then
                # the final survey "Let's hear from you" appears
                # ---------------------------------------------------------
                if st and st.get("course_done") and st.get("has_continue"):
                    done_presses += 1
                    if done_presses <= 2:
                        self.db.log("Course completion screen: pressing "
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
                    # the button stopped advancing - go straight to the
                    # pending survey instead of spinning on the banner
                    surv = next((i for i in pending_items()
                                 if i.kind == "survey"), None)
                    if surv is not None:
                        self.db.log("End-of-course banner did not advance - "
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
                        if done:
                            self.item_results[item.ident] = Outcome(
                                True, "completed on platform")
                            self._log_item(item.ident, item.kind,
                                           self.item_results[item.ident])
                            tried.add(item.ident)
                        else:
                            # the banner lied - treat as an unfinished
                            # item and finish it properly below
                            await driver.advance()
                            continue
                    else:
                        await driver.advance()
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
                            if await driver.is_completed():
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
                if self.items and completed_count() == len(self.items):
                    break
                if not (out.data or {}).get("advanced"):
                    advanced = await driver.advance()
                    if not advanced:
                        nxt = next_target(ident)
                        if nxt is not None:
                            await goto_item(nxt)

            if finished or not self.items:
                break
            if completed_count() == len(self.items):
                break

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
                fresh = await driver.harvest()
                if fresh:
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
            # modules the platform reports as partially complete
            try:
                mods = await driver.incomplete_modules()
                if mods:
                    self.db.log(
                        "partial modules on platform: "
                        + ", ".join(f"{m.get('title')} "
                                    f"({m.get('done')}/{m.get('total')})"
                                    for m in mods), session_id=sid)
            except Exception:
                pass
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
