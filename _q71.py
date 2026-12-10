from data.database import Database
import json
db = Database()
for r in db.query("SELECT session_id, started_at, status, duration_seconds, stage_trace, last_error FROM sessions WHERE stage_trace LIKE '%66%' ORDER BY started_at DESC LIMIT 12"):
    best = ""
    for t in json.loads(r["stage_trace"] or "[]"):
        if t.get("name") == "complete_lessons":
            d = t.get("detail") or ""
            import re
            m = re.match(r"(\d+)/66", d)
            if m and (not best or int(m.group(1)) > int(re.match(r"(\d+)/66", best).group(1) if re.match(r"(\d+)/66", best) else "0")):
                best = d
    print(r["started_at"], r["session_id"], r["status"], r["duration_seconds"], "| best:", best[:45])
