from data.database import Database
db = Database()
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE rowid > 23952 ORDER BY rowid DESC LIMIT 34"):
    m = r["message"]
    if any(k in m for k in ("recovery", "survey q", "sequential", "Certificate saved", "item ", "[surveys]", "[assessments]", "[certificate]", "registered", "signed in", "sign-up", "requeued", "Diagnostics", "verification", "timing", "GET YOUR")):
        print(r["rid"], "|", m[:170].replace("\n", " "))
for r in db.query("SELECT session_id, status, duration_seconds, last_error FROM sessions ORDER BY rowid DESC LIMIT 3"):
    print("SESSION:", r)
for r in db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 2"):
    print("CERT:", r)
