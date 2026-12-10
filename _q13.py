from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 18")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:160].replace("\n", " "))
s = db.query("SELECT session_id, status, current_stage FROM sessions ORDER BY rowid DESC LIMIT 4")
for r in s:
    print("SESSION:", r)
