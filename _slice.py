import sys
sys.path.insert(0, ".")
from data.database import Database

db = Database()
lo = int(sys.argv[1])
hi = int(sys.argv[2])
sid = sys.argv[3] if len(sys.argv) > 3 else None
for r in db.query("SELECT rowid AS rid, message, session_id FROM logs "
                  "WHERE rowid BETWEEN ? AND ? ORDER BY rowid", (lo, hi)):
    if sid and sid not in (r["session_id"] or ""):
        continue
    print(r["rid"], "|", (r["session_id"] or "")[-18:], "|",
          (r["message"] or "")[:220].replace("\n", " "))
