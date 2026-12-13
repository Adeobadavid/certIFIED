from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE session_id LIKE '%3AB460%' OR session_id LIKE '%00790F%' ORDER BY rowid"):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:80])
if not [1 for _ in db.query("SELECT 1 FROM sessions WHERE session_id LIKE '%3AB460%' OR session_id LIKE '%00790F%'")]:
    print("Not found, showing recent sessions:")
    for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 10"):
        print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:80])
