from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions WHERE session_id = 'BATCH-20261210-131629-S001-507DFC'")[0]
trace = json.loads(s["stage_trace"] or "[]")
for t in trace:
    print(t.get("name"), t.get("status"), str(t.get("detail"))[:130])
print("---logs around survey---")
for r in db.query("SELECT rowid, message FROM logs WHERE session_id = ? AND (message LIKE '%72130357%' OR message LIKE '%survey%') ORDER BY rowid", (s["session_id"],)):
    print(r["rowid"], "|", r["message"][:180].replace("\n", " "))
