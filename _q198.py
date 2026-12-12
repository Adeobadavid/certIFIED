from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions ORDER BY rowid DESC LIMIT 1")[0]
print("SESSION:", s["session_id"], s["status"], s["duration_seconds"])
for t in json.loads(s["stage_trace"] or "[]"):
    if t.get("name") in ("certificate", "finalize"):
        print(t.get("name"), t.get("status"), str(t.get("detail"))[:160], str(t.get("observations"))[:220])
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 10"):
    m = r["message"]
    if any(k in m for k in ("Certificate saved", "Verified issuer", "certificate", "GET YOUR", "requeued", "finalize", "course_done", "Complete")):
        print(r["rid"], "|", m[:190].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 1"):
    print("CERT:", r)
