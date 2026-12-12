from data.database import Database
db = Database()
for r in db.query("SELECT session_id, image_path FROM certificates WHERE session_id LIKE '%1E1C31'"):
    print("CERT:", r)
s = db.query("SELECT stage_trace FROM sessions WHERE session_id LIKE '%1E1C31'")[0]
import json
for t in json.loads(s["stage_trace"] or "[]"):
    print("   ", t.get("name"), t.get("status"), str(t.get("detail"))[:110])
