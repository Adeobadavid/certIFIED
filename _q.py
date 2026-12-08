from data.database import Database
db = Database()
for r in db.query("SELECT message FROM logs WHERE message LIKE 'item %' ORDER BY id DESC LIMIT 14"):
    print(r["message"][:140])
print("----")
for r in db.query("SELECT message FROM logs ORDER BY id DESC LIMIT 8"):
    print(r["message"][:140])
