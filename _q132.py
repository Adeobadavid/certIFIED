from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE rowid > 23790 ORDER BY rowid LIMIT 45"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
