from data.database import Database
import json
db = Database()
for batch in ("BATCH-20261212-072715853221", "BATCH-20261212-074043907341",
              "BATCH-20261212-063430282176", "BATCH-20261212-081347844758"):
    s = db.query("SELECT stage_trace FROM sessions WHERE batch_id = ?", (batch,))
    if not s:
        continue
    print("=====", batch)
    for t in json.loads(s[0]["stage_trace"] or "[]"):
        if t.get("name") == "certificate":
            print("  cert:", t.get("status"), str(t.get("detail"))[:80])
            print("  obs:", json.dumps(t.get("observations") or {})[:300])
