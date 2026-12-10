import json
from data.database import Database
db = Database()
for sid in ("BATCH-20261209-065909-S001-9B8FF8", "BATCH-20261209-092706-S001-511619"):
    s = db.get_session(sid)
    print("SESSION", sid, s.get("status"), s.get("duration_seconds"), s.get("last_error"))
    trace = json.loads(s.get("stage_trace") or "[]")
    for t in trace:
        print(" ", t.get("name"), t.get("status"), str(t.get("detail"))[:160])
