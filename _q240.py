from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id LIKE '%005AE2' ORDER BY id DESC LIMIT 30"):
    print(r["rid"], r["created_at"], "|", r["message"][:160].replace("\n", " "))
