from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE '%engine%' OR message LIKE '%browser%' OR message LIKE '%Error%' OR message LIKE '%error%' ORDER BY rowid DESC LIMIT 8"):
    print(r["rid"], "|", r["message"][:200].replace("\n", " "))
