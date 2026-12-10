from data.database import Database
db = Database()
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE '%challeng%' OR message LIKE '%verif%' OR message LIKE '%interstitial%' OR message LIKE '%sign-up form%' ORDER BY rowid DESC LIMIT 10")
for r in reversed(rows):
    print(r["rid"], "|", r["message"][:150].replace("\n", " "))
cols = db.query("PRAGMA table_info(sessions)")
for c in cols:
    print("COL:", c["name"])
