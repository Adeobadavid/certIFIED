from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id IN ('BATCH-20261213-124912547812-S001-BB8D9A', 'BATCH-20261213-124912547812-S002-06DCC2') ORDER BY id DESC LIMIT 60"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
