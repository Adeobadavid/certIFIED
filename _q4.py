from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 18")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:160].replace("\n", " "))
s = db.query("SELECT session_id, status, current_stage, duration_seconds FROM sessions ORDER BY rowid DESC LIMIT 2")
for r in s:
    print("SESSION:", r)
c = db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 3")
for r in c:
    print("CERT:", r)
