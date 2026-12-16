from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id IN ('BATCH-20261213-115046270880-S001-0A40E4', 'BATCH-20261213-115046270880-S002-55B0EE', 'BATCH-20261213-115046270880-S003-ECEC63', 'BATCH-20261213-115046270880-S004-FD9B06') ORDER BY id DESC LIMIT 80"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
