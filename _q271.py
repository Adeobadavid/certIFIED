from data.database import Database
db = Database()
rows = db.query("SELECT id AS rid, created_at, message FROM logs ORDER BY id DESC LIMIT 30")
for r in rows:
    print(r["rid"], r["created_at"], "|", r["message"][:180].replace("\n", " "))
