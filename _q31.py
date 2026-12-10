from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE rowid IN (11486, 11496, 11504)")
for r in rows:
    print(r["rid"], "|", r["message"][:500].replace("\n", " "))
