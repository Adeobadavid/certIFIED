from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE '%sequential%' OR message LIKE '%Certificate saved%' OR message LIKE '%[certificate]%' OR message LIKE '%GET YOUR CERTIFICATE%' OR message LIKE '%congratulations%' OR message LIKE '%[surveys]%' OR message LIKE '%[assessments]%' OR message LIKE '%registered%' OR message LIKE '%signed in%' ORDER BY rowid DESC LIMIT 24"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
for r in db.query("SELECT session_id, status, current_stage, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 2"):
    print("SESSION:", r)
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
