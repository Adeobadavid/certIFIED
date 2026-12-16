import sys
sys.path.insert(0, ".")
from data.database import Database

db = Database()
sid = sys.argv[1]
filt = sys.argv[2] if len(sys.argv) > 2 else None
rows = db.query("SELECT rowid AS rid, message FROM logs WHERE session_id LIKE ? "
                "ORDER BY rowid", (f"%{sid}%",))
for r in rows:
    m = (r["message"] or "").replace("\n", " ")
    if filt and filt.lower() not in m.lower():
        continue
    print(r["rid"], "|", m[:230])
print("---- session row ----")
for r in db.query("SELECT * FROM sessions WHERE session_id LIKE ?", (f"%{sid}%",)):
    print(dict(r))
print("---- cert rows ----")
for r in db.query("SELECT * FROM certificates WHERE session_id LIKE ?", (f"%{sid}%",)):
    print(dict(r))
