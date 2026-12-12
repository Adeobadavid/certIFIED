from data.database import Database
db = Database()
db.execute("UPDATE sessions SET status = 'failed', current_stage = NULL, last_error = NULL WHERE session_id = ?", ("BATCH-20261212-111413755870-S002-2B041A",))
print("reset")
