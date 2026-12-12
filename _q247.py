from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id LIKE '%8037FE' ORDER BY id DESC LIMIT 25"):
    print(r["rid"], r["created_at"], "|", r["message"][:180].replace("\n", " "))
