from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-102541500674",)):
    print(s)
