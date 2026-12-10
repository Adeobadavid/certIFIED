from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 14"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
