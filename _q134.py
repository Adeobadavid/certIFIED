from data.database import Database
db = Database()
sid = "BATCH-20261210-131629-S001-507DFC"
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id = ? AND (message LIKE '%72130357%' OR message LIKE '%survey%') ORDER BY id", (sid,)):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
