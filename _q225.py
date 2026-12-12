from data.database import Database
db = Database()
r = db.query("SELECT message FROM logs WHERE id = 27060")[0]
print(r["message"])
r2 = db.query("SELECT message FROM logs WHERE message LIKE '%survey q%' ORDER BY id DESC LIMIT 12")
for x in r2:
    print("Q|", x["message"][:220].replace("\n", " "))
