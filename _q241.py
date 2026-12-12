from data.database import Database
db = Database()
rows = db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id LIKE '%005AE2' ORDER BY id ASC LIMIT 40")
for r in rows:
    print(r["rid"], r["created_at"], "|", r["message"][:160].replace("\n", " "))
