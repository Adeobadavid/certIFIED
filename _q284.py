from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-122420158188",)):
    print("SESSION:", s)
rows = db.query("SELECT id AS rid, created_at, message FROM logs WHERE message LIKE '%video metadata%' OR message LIKE '%video completed%' OR message LIKE '%RECOVERY%' OR message LIKE '%unrecoverable%' ORDER BY id DESC LIMIT 14")
for r in rows:
    print(r["rid"], r["created_at"], "|", r["message"][:150].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
