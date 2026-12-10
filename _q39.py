from data.database import Database
db = Database()
for r in db.query("SELECT session_id, status, current_stage, duration_seconds FROM sessions ORDER BY rowid DESC LIMIT 4"):
    print("SESSION:", r)
for r in db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 12"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
for r in db.query("SELECT COUNT(*) AS n FROM answers_memory"):
    print("LEARNED:", r)
