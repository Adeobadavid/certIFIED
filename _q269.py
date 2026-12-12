from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions WHERE session_id LIKE '%2B041A' ORDER BY rowid DESC LIMIT 1")[0]
print("SESSION:", s["status"], s["duration_seconds"])
for t in json.loads(s["stage_trace"] or "[]"):
    if t.get("name") in ("certificate", "finalize"):
        print(t.get("name"), t.get("status"), str(t.get("detail"))[:100], json.dumps(t.get("observations") or {})[:180])
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 1"):
    print("CERT:", r)
