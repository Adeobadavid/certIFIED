from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE '%recovery%' OR message LIKE 'survey q%' OR message LIKE '%sequential%' OR message LIKE '%Certificate saved%' OR message LIKE 'item %' OR message LIKE '%[surveys]%' OR message LIKE '%[assessments]%' OR message LIKE '%[certificate]%' OR message LIKE '%registered%' OR message LIKE '%verification%' OR message LIKE '%Diagnostics%' ORDER BY rowid DESC LIMIT 30"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
for r in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 2"):
    print("SESSION:", r)
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
