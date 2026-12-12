from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 40"):
    m = r["message"]
    if any(k in m for k in ("survey q", "end-of-course", "sequential", "Certificate saved", "item ", "[surveys]", "[assessments]", "[certificate]", "registered", "sign-up", "requeued", "GET YOUR", "prerequisite", "recovery", "finalize", "timing", "module", "chapter")):
        print(r["rid"], "|", m[:170].replace("\n", " "))
for r in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 2"):
    print("SESSION:", r)
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
