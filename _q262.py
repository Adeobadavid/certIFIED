from data.database import Database
db = Database()
r = db.query("SELECT message FROM logs WHERE id = 29919")[0]
print(r["message"])
rows = db.query("SELECT id AS rid, message FROM logs WHERE message LIKE '%survey q%' ORDER BY id DESC LIMIT 8")
for x in rows:
    print("Q|", x["rid"], x["message"][:200].replace("\n", " "))
