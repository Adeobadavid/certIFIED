from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261213-125701810491",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:80])
