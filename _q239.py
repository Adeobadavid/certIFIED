from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions WHERE session_id LIKE '%1E1C31'")[0]
print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], s["last_error"])
for t in json.loads(s["stage_trace"] or "[]"):
    print("   ", t.get("name"), t.get("status"), str(t.get("detail"))[:130])
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id = ? ORDER BY id DESC LIMIT 14", (s["session_id"],)):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
