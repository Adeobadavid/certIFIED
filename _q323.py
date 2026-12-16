from data.database import Database
db = Database()
# Mark all failed/running as failed for retry
db.execute("UPDATE sessions SET status = 'failed', current_stage = NULL, last_error = NULL WHERE batch_id = ? AND status IN ('failed', 'running')", ("BATCH-20261213-041511586583",))
print("reset done")
