from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE 'timing item%' OR message LIKE '%sequential%' OR message LIKE '%Certificate saved%' ORDER BY rowid DESC LIMIT 28")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
s = db.query("SELECT session_id, status, current_stage, duration_seconds FROM sessions ORDER BY rowid DESC LIMIT 3")
for r in s:
    print("SESSION:", r)
