import sys
sys.path.insert(0, ".")
from data.database import Database

db = Database()
batch = sys.argv[1]
rows = db.query("SELECT session_id, participant_id, status, current_stage, "
                "duration_seconds, last_error FROM sessions WHERE batch_id = ? "
                "ORDER BY rowid", (batch,))
for r in rows:
    print(r["session_id"][-24:], "|", r["status"], "|", r["current_stage"], "|",
          r["duration_seconds"], "|", (r["last_error"] or "")[:90])
print("--- certs in batch ---")
for r in db.query("SELECT session_id, image_path FROM certificates WHERE batch_id = ?",
                  (batch,)):
    print(r["session_id"][-24:], r["image_path"])
