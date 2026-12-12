from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds FROM sessions ORDER BY rowid DESC LIMIT 3"):
    print("SESSION:", s)
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 1"):
    print("CERT:", r)
