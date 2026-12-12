from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions WHERE session_id LIKE '%BBF162'")[0]
print("SESSION:", s["session_id"], s["status"], s["duration_seconds"])
for t in json.loads(s["stage_trace"] or "[]"):
    print("   ", t.get("name"), t.get("status"), str(t.get("detail"))[:150])
for r in db.query("SELECT id AS rid, message FROM logs WHERE message LIKE '%72020029%' OR message LIKE '%survey%' ORDER BY id DESC LIMIT 15"):
    print(r["rid"], "|", r["message"][:200].replace("\n", " "))
