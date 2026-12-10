from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE session_id LIKE '%0650A1%' ORDER BY rowid ASC LIMIT 40")
for r in rows:
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
