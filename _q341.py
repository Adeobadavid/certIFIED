from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, session_id, message FROM logs ORDER BY id DESC LIMIT 80"):
    print(r["rid"], r["session_id"], "|", r["message"][:180].replace("\n", " "))
