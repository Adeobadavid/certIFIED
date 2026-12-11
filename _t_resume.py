import json, sys
sys.path.insert(0, ".")
from data.database import Database
db = Database()
# offline eligibility smoke test against the real DB (read-only)
rows = db.resumable_sessions(limit=10)
print("resumable count (sample):", len(rows))
for r in rows[:5]:
    print(" -", r["session_id"], r["status"], "| cert:", bool(r["certificate_path"]))
ok, reason = db.session_resumable(rows[0]["session_id"]) if rows else (False, "none")
print("check first:", ok, reason)
# a completed session with cert must NOT be resumable
comp = db.query("SELECT session_id FROM sessions WHERE certificate_path IS NOT NULL LIMIT 1")
if comp:
    print("completed-with-cert resumable?", db.session_resumable(comp[0][0]))
