from data.database import Database
db = Database()
cols = db.query("PRAGMA table_info(participants)")
for c in cols:
    print("COL:", c["name"])
rows = db.query("SELECT status, COUNT(*) AS n FROM sessions GROUP BY status")
for r in rows:
    print("STATUS:", r)
