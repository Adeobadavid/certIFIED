from data.database import Database
db = Database()
rows = db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id LIKE '%2B041A' ORDER BY id DESC LIMIT 20")
for r in rows:
    print(r["rid"], r["created_at"], "|", r["message"][:200].replace("\n", " "))
