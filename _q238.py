from data.database import Database
db = Database()
for s in db.query("SELECT session_id, status, duration_seconds FROM sessions WHERE batch_id = ? ORDER BY rowid", ("BATCH-20261212-102541500674",)):
    print("SESSION:", s)
for r in db.query("SELECT id, created_at, message FROM logs WHERE message LIKE '%Certificate saved%' OR message LIKE '%started%' OR message LIKE '%Verified issuer%' OR message LIKE '%survey answered%' ORDER BY id DESC LIMIT 10"):
    print(r["id"], r["created_at"], "|", r["message"][:150].replace("\n", " "))
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
