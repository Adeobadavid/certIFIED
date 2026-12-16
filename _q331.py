from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id IN ('BATCH-20261213-114028097466-S001-ADC7BE', 'BATCH-20261213-114028097466-S002-9613DD') ORDER BY id DESC LIMIT 80"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
