from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 45"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
