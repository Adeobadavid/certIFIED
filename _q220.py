from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 25"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
