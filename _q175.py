from data.database import Database
import json
db = Database()
s = db.query("SELECT stage_trace FROM sessions ORDER BY rowid DESC LIMIT 1")[0]
for t in json.loads(s["stage_trace"] or "[]"):
    if t.get("name") in ("certificate", "finalize"):
        print(t.get("name"), t.get("status"), str(t.get("detail"))[:200], str(t.get("observations"))[:200])
