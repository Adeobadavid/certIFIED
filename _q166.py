from data.database import Database
db = Database()
rows = db.query("SELECT full_name, phone FROM participants ORDER BY id DESC LIMIT 5")
for r in rows:
    print(r["full_name"], "|", r["phone"])
