s = open("automation/engine.py", encoding="utf-8", newline="").read()
old = '''                profiles = generate_batch(count, batch_id,
                                          scenario=scenario or "default",
                                          scenarios=scenarios)
                for p in profiles:
                    pid = self.db.insert_participant(p,
                                                     session_id=p["session_id"])
                    self.db.insert_session(p["session_id"], batch_id,
                                           participant_id=pid)
                queued = count'''
old = old.replace("\r\n", "\n")
nl = "\r\n" if "\r\n" in s else "\n"
o = old.replace("\n", nl)
new = '''                # REUSE FIRST: participants whose account exists but whose
                # session never produced a certificate are re-queued with
                # their existing identity; new accounts only when exhausted.
                from data.generator import generate_session_id
                reused = self._reusable_participants(count)
                for i, p in enumerate(reused, 1):
                    sid = generate_session_id(batch_id, i)
                    self.db.insert_session(sid, batch_id,
                                           participant_id=p["id"])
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
                queued = count'''.replace("\r\n", "\n").replace("\n", nl)
if o in s:
    s = s.replace(o, new, 1)
    open("automation/engine.py", "w", encoding="utf-8", newline="").write(s)
    print("PATCHED")
else:
    print("STILL NOT FOUND")
