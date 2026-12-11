from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE message LIKE 'timing item%' OR message LIKE '%sequential%' OR message LIKE '%Certificate saved%' OR message LIKE '%registered%' OR message LIKE '%signed in%' OR message LIKE '%requeued%' OR message LIKE 'item %' ORDER BY rowid DESC LIMIT 24"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
for r in db.query("SELECT status, COUNT(*) AS n FROM sessions GROUP BY status"):
    print("STATUS:", r)
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 3"):
    print("CERT:", r)
