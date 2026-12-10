from data.database import Database
import json
db = Database()
s = db.query("SELECT session_id, status, duration_seconds, last_error, stage_trace FROM sessions ORDER BY rowid DESC LIMIT 1")[0]
print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], s["last_error"])
for t in json.loads(s["stage_trace"] or "[]"):
    print(" ", t.get("name"), t.get("status"), str(t.get("detail"))[:120])
for r in db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 8"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
