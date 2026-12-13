from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261213-041511586583",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:60])
for r in db.query("SELECT id AS rid, message FROM logs WHERE message LIKE '%survey [72020029]%' OR message LIKE '%survey stalled%' OR message LIKE '%survey answered%' ORDER BY id DESC LIMIT 10"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
