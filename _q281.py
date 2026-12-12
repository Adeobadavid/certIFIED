from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-122420158188",)):
    print("SESSION:", s)
rows = db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 14")
for r in rows:
    print(r["rid"], "|", r["message"][:150].replace("\n", " "))
