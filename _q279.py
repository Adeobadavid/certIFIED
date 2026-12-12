from data.database import Database
db = Database()
db.execute("UPDATE sessions SET status = 'failed', current_stage = NULL, last_error = NULL WHERE batch_id = ? AND status IN ('pending','running')", ("BATCH-20261212-122420158188",))
print("reset")
