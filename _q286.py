from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-122420158188",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:80])
rows = db.query("SELECT id AS rid, created_at, message FROM logs ORDER BY id DESC LIMIT 30")
for r in rows:
    print(r["rid"], r["created_at"], "|", r["message"][:170].replace("\n", " "))
