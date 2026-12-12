from data.database import Database
import json
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-122420158188",)):
    print("SESSION:", s)
rows = db.query("SELECT id AS rid, message FROM logs WHERE message LIKE '%survey [72130357]%' OR message LIKE '%survey [72020029]%' ORDER BY id DESC LIMIT 10")
for r in rows:
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 3"):
    print("CERT:", r)
