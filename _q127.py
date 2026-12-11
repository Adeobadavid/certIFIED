from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 14"):
    print(r["rid"], "|", r["message"][:160].replace("\n", " "))
for r in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 2"):
    print("SESSION:", r)
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
