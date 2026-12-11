import json, sys
sys.path.insert(0, ".")
from data.database import Database
db = Database()
# synthetic: insert temp session with a successful register_or_login trace
import datetime
sid = "TEST-RESUME-0001"
db.execute("INSERT OR REPLACE INTO sessions(session_id, batch_id, status, stage_trace) VALUES (?,?,?,?)",
           (sid, "TEST-BATCH", "failed",
            json.dumps([{"name": "register_or_login", "status": "ok", "detail": "registered"}])))
print("synthetic resumable:", db.session_resumable(sid))
# now attach a certificate row -> not resumable
db.execute("INSERT OR REPLACE INTO certificates(session_id, image_path, sha256, captured_at) VALUES (?,?,?,?)",
           (sid, "/tmp/x.png", "deadbeef"*8, db.now()))
print("after cert row:", db.session_resumable(sid))
db.execute("DELETE FROM certificates WHERE session_id = ?", (sid,))
db.execute("UPDATE sessions SET certificate_path = '/tmp/x.png' WHERE session_id = ?", (sid,))
print("after cert path:", db.session_resumable(sid))
db.execute("UPDATE sessions SET certificate_path = NULL, stage_trace = ? WHERE session_id = ?",
           (json.dumps([{"name": "register_or_login", "status": "failed"}]), sid))
print("failed trace only:", db.session_resumable(sid))
db.execute("DELETE FROM sessions WHERE session_id = ?", (sid,))
print("cleanup done")
