from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id LIKE '%2B041A' ORDER BY id DESC LIMIT 26"):
    print(r["rid"], r["created_at"], "|", r["message"][:170].replace("\n", " "))
