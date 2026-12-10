from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs ORDER BY rowid DESC LIMIT 8"):
    print(r["rid"], "|", r["message"][:160].replace("\n", " "))
