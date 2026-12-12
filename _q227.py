from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions ORDER BY rowid DESC LIMIT 1")[0]
print("SESSION:", s["session_id"], s["status"], s["duration_seconds"])
for t in json.loads(s["stage_trace"] or "[]"):
    print(t.get("name"), t.get("status"), str(t.get("detail"))[:140])
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 30"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
