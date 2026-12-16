from data.database import Database
db = Database()
for r in db.query("SELECT id AS rid, session_id, message FROM logs ORDER BY id DESC LIMIT 80"):
    m = r["message"]
    if any(k in m.lower() for k in ["quiz", "certificate", "survey", "video", "browser", "context closed", "target page", "closed"]):
        print(r["rid"], r["session_id"], "|", r["message"][:180].replace("\n", " "))
