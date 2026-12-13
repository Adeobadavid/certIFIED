from data.database import Database
db = Database()
db.execute("UPDATE sessions SET status = 'failed', current_stage = NULL, last_error = NULL WHERE session_id = ?", ("BATCH-20261213-041511586583-S005-143D1E",))
print("reset S005")
