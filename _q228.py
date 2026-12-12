from data.database import Database
import json
db = Database()
for s in db.query("SELECT * FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-091429651850",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"])
    for t in json.loads(s["stage_trace"] or "[]"):
        print("   ", t.get("name"), t.get("status"), str(t.get("detail"))[:110])
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 20"):
    m = r["message"]
    if any(k in m for k in ("Certificate saved", "Verified issuer", "certificate", "GET YOUR", "Complete", "surveys", "sequential", "browser", "Reus")):
        print(r["rid"], "|", m[:170].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 3"):
    print("CERT:", r)
