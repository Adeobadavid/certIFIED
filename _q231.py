from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE message LIKE '%72020029%' ORDER BY id DESC LIMIT 8"):
    print(r["rid"], "|", r["message"][:260].replace("\n", " "))
