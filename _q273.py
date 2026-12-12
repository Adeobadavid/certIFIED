from data.database import Database
db = Database()
db.execute("UPDATE sessions SET status = 'failed' WHERE batch_id = ? AND status = 'pending'", ("BATCH-20261212-122420158188",))
print("reset 5")
