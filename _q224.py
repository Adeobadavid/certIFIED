from data.database import Database
import json
db = Database()
s = db.query("SELECT session_id, participant_id FROM sessions ORDER BY rowid DESC LIMIT 1")[0]
p = db.query("SELECT * FROM participants WHERE id = ?", (s["participant_id"],))[0]
print("PARTICIPANT:", p["full_name"], p["email"])
for r in db.query("SELECT id AS rid, message FROM logs WHERE message LIKE '%72020029%' ORDER BY id DESC LIMIT 8"):
    print(r["rid"], "|", r["message"][:200].replace("\n", " "))
