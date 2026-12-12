from data.database import Database
import json
db = Database()
s = db.query("SELECT * FROM sessions WHERE session_id = 'BATCH-20261211-132114175336-S001-15C2B1'")[0]
trace = json.loads(s["stage_trace"] or "[]")
print("=== TRACE ===")
for t in trace:
    print(t.get("name"), t.get("status"), str(t.get("detail"))[:120])
print("\n=== ITEM LOGS ===")
for r in db.query("SELECT message FROM logs WHERE session_id = ? AND message LIKE 'item %' ORDER BY id", (s["session_id"],)):
    print(r["message"])
