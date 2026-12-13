from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id LIKE '%143D1E%' ORDER BY id DESC LIMIT 15"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
