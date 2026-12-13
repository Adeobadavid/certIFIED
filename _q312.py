from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id LIKE '%D17226%' ORDER BY id DESC LIMIT 30"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
