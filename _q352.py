from data.database import Database
db = Database()
# Check a few sessions that show "0/10 quizzes" but completed
for s in db.query("SELECT session_id, stage_trace FROM sessions WHERE session_id IN ('BATCH-20261213-041511586583-S001-00790F', 'BATCH-20261213-041511586583-S002-3AB460')"):
    import json
    trace = json.loads(s["stage_trace"] or "[]")
    for t in trace:
        if t.get("name") in ("assessments", "certificate", "finalize"):
            print(f"{t.get('name')}: {t.get('status')} - {str(t.get('detail'))[:100]}")
            print(f"  obs: {str(t.get('observations'))[:200]}")
