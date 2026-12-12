from data.database import Database
import json
db = Database()
s = db.query("SELECT stage_trace FROM sessions WHERE session_id LIKE '%2B041A' ORDER BY rowid DESC LIMIT 1")[0]
for t in json.loads(s["stage_trace"] or "[]"):
    if t.get("name") in ("certificate", "finalize"):
        print(t.get("name"), t.get("status"), str(t.get("detail"))[:120])
        print("   obs:", json.dumps(t.get("observations") or {})[:260])
rows = db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 2")
for r in rows:
    print("CERT:", r)
