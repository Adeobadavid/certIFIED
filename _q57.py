import json
from data.database import Database
db = Database()
s = db.get_session("BATCH-20261210-051144-S001-FC421F")
print("STATUS:", s.get("status"), "DURATION:", s.get("duration_seconds"), "ERR:", s.get("last_error"))
for t in json.loads(s.get("stage_trace") or "[]"):
    print("STAGE", t.get("name"), t.get("status"), str(t.get("detail"))[:160])
print("--- item outcomes ---")
for r in db.query("SELECT rowid AS rid, message FROM logs WHERE session_id='BATCH-20261210-051144-S001-FC421F' AND (message LIKE 'item %' OR message LIKE 'timing %') ORDER BY rowid ASC LIMIT 80"):
    print(r["rid"], "|", r["message"][:170].replace("\n", " "))
