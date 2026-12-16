from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id IN ('BATCH-20261213-122238664243-S001-0A40E4', 'BATCH-20261213-122238664243-S002-0100C3') ORDER BY id DESC LIMIT 60"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
