import sys
sys.path.insert(0, ".")
from data.database import Database

db = Database()
rows = db.query(
    "SELECT DISTINCT p.* FROM participants p"
    " JOIN sessions s ON s.participant_id = p.id"
    " WHERE NOT EXISTS (SELECT 1 FROM certificates c"
    "                 JOIN sessions s2 ON s2.session_id = c.session_id"
    "                 WHERE s2.participant_id = p.id)"
    " AND p.email IS NOT NULL AND p.email <> ''"
    " ORDER BY s.rowid DESC LIMIT 12")
for r in rows:
    print(dict(r))
print("--- sessions for those participants ---")
for r in db.query("SELECT session_id, participant_id, status, current_stage, "
                  "started_at FROM sessions WHERE status != 'completed' "
                  "ORDER BY rowid DESC LIMIT 12"):
    print(dict(r))
