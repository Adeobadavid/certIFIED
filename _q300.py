from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions WHERE session_id = 'BATCH-20261213-041511586583-S003-A68A01'")[0]
print("SESSION:", s["session_id"], s["status"], s["duration_seconds"])
for t in json.loads(s["stage_trace"] or "[]"):
    print("   ", t.get("name"), t.get("status"), str(t.get("detail"))[:100])
for r in db.query("SELECT session_id, image_path FROM certificates WHERE session_id LIKE '%A68A01%'"):
    print("CERT:", r)
