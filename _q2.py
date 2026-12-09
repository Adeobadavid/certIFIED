from data.database import Database
db = Database()
rows = db.query("SELECT message FROM logs WHERE rowid = 5813")
m = rows[0]["message"]
print(len(m))
print(m[400:1400])
