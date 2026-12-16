from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs WHERE session_id IN ('BATCH-20261213-041511586583-S007-805552', 'BATCH-20261213-041511586583-S008-72F075', 'BATCH-20261213-041511586583-S005-143D1E', 'BATCH-20261213-041511586583-S006-D17226') ORDER BY id DESC LIMIT 60"):
    print(r["rid"], "|", r["message"][:180].replace("\n", " "))
