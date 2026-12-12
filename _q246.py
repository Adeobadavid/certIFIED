from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions WHERE session_id LIKE '%005AE2'")[0]
print("SESSION:", s["status"], s["duration_seconds"])
for t in json.loads(s["stage_trace"] or "[]"):
    print("   ", t.get("name"), t.get("status"), str(t.get("detail"))[:110])
for r in db.query("SELECT id AS rid, created_at, message FROM logs ORDER BY id DESC LIMIT 10"):
    m = r["message"]
    if any(k in m for k in ("RECOVERY", "survey", "gate", "Certificate saved", "Verified issuer", "certificate", "GET YOUR")):
        print(r["rid"], r["created_at"], "|", m[:160].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
