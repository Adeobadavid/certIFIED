from data.database import Database
import json
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 20"):
    m = r["message"]
    if any(k in m for k in ("Certificate saved", "Verified issuer", "Reusing", "sign in", "sign up", "register", "sequential", "certificate", "GET YOUR", "requeued", "finalize", "browser closed", "enter_course", "sign in directly", "sign up page", "exists")):
        print(r["rid"], "|", m[:190].replace("\n", " "))
for r in db.query("SELECT session_id, status, duration_seconds, reused FROM sessions ORDER BY rowid DESC LIMIT 6"):
    print("SESSION:", r)
for r in db.query("SELECT session_id, image_path FROM certificates ORDER BY rowid DESC LIMIT 3"):
    print("CERT:", r)
