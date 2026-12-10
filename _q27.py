from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE '%sequential%' OR message LIKE '%item %ok %' OR message LIKE '%item %FAIL %' ORDER BY rowid DESC LIMIT 24")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
s = db.query("SELECT session_id, status, current_stage FROM sessions ORDER BY rowid DESC LIMIT 2")
for r in s:
    print("SESSION:", r)
