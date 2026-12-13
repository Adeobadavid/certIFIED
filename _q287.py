from data.database import Database
import json
db = Database()
for r in db.query("SELECT session_id, image_path FROM certificates WHERE session_id LIKE '%122420%' ORDER BY rowid"):
    print("CERT:", r)
s = db.query("SELECT stage_trace FROM sessions WHERE session_id LIKE '%0B0437'")[0]
for t in json.loads(s["stage_trace"] or "[]"):
    print("   ", t.get("name"), t.get("status"), str(t.get("detail"))[:120])
