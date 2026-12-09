from data.database import Database
import time
db = Database()
for i in range(36):
    c = db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 1")
    closed = db.query("SELECT message FROM logs WHERE message LIKE '%closed the browser%' ORDER BY rowid DESC LIMIT 1")
    if c and c[0]["session_id"].startswith("BATCH-20261209-014210"):
        break
    if closed:
        break
    time.sleep(15)
rows = db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 12")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:160].replace("\n", " "))
s = db.query("SELECT session_id, status, current_stage FROM sessions ORDER BY rowid DESC LIMIT 1")
for r in s:
    print("SESSION:", r)
c = db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 1")
for r in c:
    print("CERT:", r)
