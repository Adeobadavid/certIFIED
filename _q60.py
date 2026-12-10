from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE 'quiz %' OR message LIKE '%sequential chain%' OR message LIKE '%Certificate saved%' OR message LIKE '%[certificate]%' OR message LIKE '%[surveys]%' OR message LIKE '%[assessments]%' ORDER BY rowid DESC LIMIT 34"):
    print(r["rid"], "|", r["message"][:190].replace("\n", " "))
for r in db.query("SELECT session_id, status, current_stage, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 3"):
    print("SESSION:", r)
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
