from data.database import Database
import json
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-111413755870",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:70])
for r in db.query("SELECT id AS rid, created_at, message FROM logs ORDER BY id DESC LIMIT 18"):
    m = r["message"]
    if any(k in m for k in ("survey", "skip", "RECOVERY", "gate", "Certificate saved", "Verified issuer", "certificate", "GET YOUR", "started")):
        print(r["rid"], r["created_at"], "|", m[:170].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
