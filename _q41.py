from data.database import Database
db = Database()
for r in db.query("SELECT session_id, status, current_stage, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 6"):
    print("SESSION:", r)
print("--- recent ---")
for r in db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 18"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
