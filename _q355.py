from data.database import Database
import json
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261213-133100053714",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:80])
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 10"):
    print("CERT:", r)
