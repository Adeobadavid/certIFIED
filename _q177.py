from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 15"):
    m = r["message"]
    if any(k in m for k in ("Certificate saved", "Verified issuer", "survey", "sequential", "item ", "[surveys]", "[assessments]", "Reusing", "GET YOUR", "requeued", "finalize")):
        print(r["rid"], "|", m[:190].replace("\n", " "))
for r in db.query("SELECT session_id, status, duration_seconds FROM sessions ORDER BY rowid DESC LIMIT 1"):
    print("SESSION:", r)
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 1"):
    print("CERT:", r)
