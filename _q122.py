from data.database import Database
import json
db = Database()
# successful sessions with certificates
certs = db.query("SELECT session_id FROM certificates ORDER BY rowid DESC LIMIT 6")
for c in certs:
    sid = c["session_id"]
    rows = db.query("SELECT message FROM logs WHERE session_id = ? AND (message LIKE '%survey%' OR message LIKE 'item %') ORDER BY rowid LIMIT 40", (sid,))
    print("=====", sid)
    for r in rows[:24]:
        print("  ", r["message"][:150].replace("\n", " "))
