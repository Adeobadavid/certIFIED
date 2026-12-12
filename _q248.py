from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, created_at, message FROM logs ORDER BY id DESC LIMIT 14"):
    print(r["rid"], r["created_at"], "|", r["message"][:180].replace("\n", " "))
s = db.query("SELECT session_id, status FROM sessions WHERE session_id LIKE '%8037FE'")[0]
print("STATUS:", s)
