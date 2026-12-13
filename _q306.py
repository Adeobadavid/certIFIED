from data.database import Database
import json
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261213-041511586583",)):
    print("SESSION:", s["session_id"], s["status"], s["duration_seconds"], str(s["last_error"])[:80])
rows = db.query("SELECT id AS rid, message FROM logs WHERE message LIKE '%survey [72020029]%' OR message LIKE '%survey stalled%' OR message LIKE '%survey answered%' OR message LIKE '%survey completed%' ORDER BY id DESC LIMIT 10")
for r in rows:
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
