from data.database import Database
import json
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261213-041511586583",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:80])
rows = db.query("SELECT id AS rid, created_at, message FROM logs WHERE message LIKE '%RECOVERY%' OR message LIKE '%video completed%' OR message LIKE '%unrecoverable%' OR message LIKE '%browser context closed%' OR message LIKE '%video metadata%' ORDER BY id DESC LIMIT 14")
for r in rows:
    print(r["rid"], r["created_at"], "|", r["message"][:150].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
