s = open("automation/engine.py", encoding="utf-8", newline="").read()
i = s.find("profiles = generate_batch(count")
i = s.rfind("                ", 0, i)  # block start (16 spaces)
j = s.find("queued = count", i) + len("queued = count")
new = (
    "                # REUSE FIRST: participants whose account exists but whose\r\n"
    "                # session never produced a certificate are re-queued with\r\n"
    "                # their existing identity; new accounts only when exhausted.\r\n"
    "                from data.generator import generate_session_id\r\n"
    "                reused = self._reusable_participants(count)\r\n"
    "                for i, p in enumerate(reused, 1):\r\n"
    "                    sid = generate_session_id(batch_id, i)\r\n"
    "                    self.db.insert_session(sid, batch_id,\r\n"
    "                                           participant_id=p[\"id\"])\r\n"
    "                    self.db.log(f\"Reusing existing account for {sid} \"\r\n"
    "                                 f\"({p['email']})\", session_id=sid)\r\n"
    "                remaining = count - len(reused)\r\n"
    "                if remaining > 0:\r\n"
    "                    profiles = generate_batch(\r\n"
    "                        remaining, batch_id,\r\n"
    "                        scenario=scenario or \"default\",\r\n"
    "                        scenarios=scenarios)\r\n"
    "                    for p in profiles:\r\n"
    "                        pid = self.db.insert_participant(\r\n"
    "                            p, session_id=p[\"session_id\"])\r\n"
    "                        self.db.insert_session(p[\"session_id\"], batch_id,\r\n"
    "                                               participant_id=pid)\r\n"
    "                queued = count")
s2 = s[:i] + new + s[j:]
open("automation/engine.py", "w", encoding="utf-8", newline="").write(s2)
print("SPLICED")
