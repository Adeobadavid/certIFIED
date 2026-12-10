from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE 'timing item%' OR message LIKE '%sequential%' OR message LIKE '%Certificate saved%' OR message LIKE '%quiz%' OR message LIKE '%survey%' ORDER BY rowid DESC LIMIT 30")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
s = db.query("SELECT session_id, status, current_stage, duration_seconds FROM sessions ORDER BY rowid DESC LIMIT 1")
for r in s:
    print("SESSION:", r)
