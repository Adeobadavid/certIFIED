from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-095420504300",)):
    print("SESSION:", s)
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 14"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
