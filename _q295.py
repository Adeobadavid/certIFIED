from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, created_at, message FROM logs WHERE session_id = 'BATCH-20261213-041511586583-S003-A68A01' ORDER BY id DESC LIMIT 30"):
    print(r["rid"], r["created_at"], "|", r["message"][:180].replace("\n", " "))
