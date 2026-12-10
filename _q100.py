from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE '%sequential%' OR message LIKE '%Certificate saved%' OR message LIKE '%registered%' OR message LIKE '%signed in%' OR message LIKE '%sign-up form%' OR message LIKE '%browser lost%' OR message LIKE 'item %' OR message LIKE '%[certificate]%' ORDER BY rowid DESC LIMIT 18"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
for r in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 2"):
    print("SESSION:", r)
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
