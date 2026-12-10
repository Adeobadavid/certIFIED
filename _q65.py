from data.database import Database
import json
db = Database()
rows = db.query("SELECT session_id, status, duration_seconds, last_error, stage_trace FROM sessions WHERE duration_seconds IS NOT NULL AND duration_seconds > 100 ORDER BY duration_seconds DESC LIMIT 10")
for r in rows:
    trace = json.loads(r["stage_trace"] or "[]")
    lessons = [t for t in trace if t.get("name") == "complete_lessons"]
    best = max((t.get("detail") or "" for t in lessons), default="")
    print(r["session_id"], r["status"], r["duration_seconds"], "|", (r["last_error"] or "")[:60], "| best:", best[:50])
