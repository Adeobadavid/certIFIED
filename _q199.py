from data.database import Database
import json
db = Database()
for r in db.query("SELECT id AS rid, message FROM logs ORDER BY id DESC LIMIT 15"):
    m = r["message"]
    if any(k in m for k in ("Certificate saved", "Verified issuer", "certificate", "GET YOUR", "course_done", "Complete", "sequential", "finalize", "Verified issuer")):
        print(r["rid"], "|", m[:190].replace("\n", " "))
