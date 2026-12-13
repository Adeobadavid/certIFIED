from data.database import Database
db = Database()
db.execute("UPDATE sessions SET status = 'failed', current_stage = NULL, last_error = NULL WHERE batch_id = ? AND status IN ('pending','running') AND session_id NOT LIKE '%S001%' AND session_id NOT LIKE '%S002%' AND session_id NOT LIKE '%S003%' AND session_id NOT LIKE '%S004%'", ("BATCH-20261213-041511586583",))
print("reset pending")
