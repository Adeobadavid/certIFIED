from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE '%72130357%' OR message LIKE '%complete_lessons]%' OR message LIKE '%assessments]%' OR message LIKE '%surveys]%' OR message LIKE '%certificate%' ORDER BY rowid DESC LIMIT 16")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:200].replace("\n", " "))
s = db.query("SELECT session_id, status, current_stage FROM sessions ORDER BY rowid DESC LIMIT 4")
for r in s:
    print("SESSION:", r)
