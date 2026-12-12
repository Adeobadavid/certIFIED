from data.database import Database
db = Database()
db.execute("UPDATE sessions SET status = 'failed' WHERE session_id = ?", ("BATCH-20261212-111413755870-S001-8037FE",))
print("set failed")
