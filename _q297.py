from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds FROM sessions WHERE session_id = 'BATCH-20261213-041511586583-S003-A68A01'"):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"])
