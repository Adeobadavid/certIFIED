from data.database import Database
db = Database()
for r in db.query("SELECT id, created_at, message FROM logs WHERE id BETWEEN 28120 AND 28132"):
    print(r["id"], r["created_at"], "|", r["message"][:150].replace("\n", " "))
