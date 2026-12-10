from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE session_id LIKE '%890E82%' ORDER BY rowid ASC LIMIT 30")
for r in rows:
    print(r["rid"], "|", r["message"][:150].replace("\n", " "))
