from data.database import Database
db = Database()
for rid in (12612, 12601):
    for r in db.query("SELECT message FROM logs WHERE rowid = ?", (rid,)):
        print(rid, "|", r["message"])
print("--- latest timed loop ---")
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE 'timing item%' OR message LIKE '%sequential chain%' OR message LIKE '%Certificate saved%' ORDER BY rowid DESC LIMIT 22"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
