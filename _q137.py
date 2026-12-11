from data.database import Database
db = Database()
sid = "BATCH-20261211-114255338540-S001-FBB6D4"
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id = ? OR rowid > 23890 ORDER BY id LIMIT 50", (sid,)):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
