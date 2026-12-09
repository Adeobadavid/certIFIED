from data.database import Database
db = Database()
r = db.query_one("SELECT message FROM logs WHERE rowid = 5813")
print(r["message"][:600])
