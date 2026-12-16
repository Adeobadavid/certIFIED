from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id IN ('BATCH-20261213-120612649764-S001-7E4E28', 'BATCH-20261213-120612649764-S002-EE2CC5', 'BATCH-20261213-120612649764-S003-D0AE9C') ORDER BY id DESC LIMIT 60"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
