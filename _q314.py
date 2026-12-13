from data.database import Database
db = Database()
# Mark pending/running as failed so they get retried
db.execute("UPDATE sessions SET status = 'failed', current_stage = NULL, last_error = NULL WHERE batch_id = ? AND status IN ('pending','running')", ("BATCH-20261213-041511586583",))
print("reset done")
