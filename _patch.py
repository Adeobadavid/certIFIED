import io
s = open("automation/engine.py", encoding="utf-8", newline="").read()
old = '''            batch_id = batch_override or new_batch_id()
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
                queued = len(self.db.pending_session_ids(batch_id))'''.replace("\n", "\r\n")
new = '''            batch_id = batch_override or new_batch_id()
            if not (batch_override
                    and self.db.count_sessions(batch_id=batch_id)):
                # REUSE FIRST: participants whose account exists (they got
                # past login) but whose session never produced a
                # certificate are re-queued with their existing identity;
                # only when that list is exhausted do new accounts get
                # generated.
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
                queued = count
            else:
                queued = len(self.db.pending_session_ids(batch_id))'''.replace("\n", "\r\n")
if old in s:
    s = s.replace(old, new, 1)
    open("automation/engine.py", "w", encoding="utf-8", newline="").write(s)
    print("PATCHED (CRLF)")
else:
    old2 = old.replace("\r\n", "\n")
    if old2 in s:
        s = s.replace(old2, new.replace("\r\n", "\n"), 1)
        open("automation/engine.py", "w", encoding="utf-8", newline="").write(s)
        print("PATCHED (LF)")
    else:
        print("NOT FOUND")
