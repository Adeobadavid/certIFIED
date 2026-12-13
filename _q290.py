from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id IN ('BATCH-20261213-041511586583-S001-00790F', 'BATCH-20261213-041511586583-S002-3AB460') ORDER BY id DESC LIMIT 40"):
    print(r["rid"], r["created_at"], "|", r["message"][:180].replace("\n", " "))
