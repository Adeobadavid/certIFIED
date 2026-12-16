"""Tail the live automation loop for the newest session."""
import json
import sys
import time

sys.path.insert(0, ".")
from data.database import Database

db = Database()
last = 0
deadline = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 900)
sid_filter = sys.argv[2] if len(sys.argv) > 2 else None
while time.time() < deadline:
    rows = db.query("SELECT rowid AS rid, message, session_id FROM logs "
                    "WHERE rowid > ? ORDER BY rowid", (last,))
    for r in rows:
        last = r["rid"]
        sid = r["session_id"] or ""
        if sid_filter and sid_filter not in sid:
            continue
        print(r["rid"], "|", sid[-18:], "|",
              (r["message"] or "")[:200].replace("\n", " "), flush=True)
    try:
        s = db.query("SELECT session_id, status, duration_seconds, last_error "
                     "FROM sessions ORDER BY rowid DESC LIMIT 1")[0]
        if sid_filter and sid_filter not in (s["session_id"] or ""):
            s = None
    except Exception:
        s = None
    if s and s["status"] in ("completed", "failed", "error", "cancelled"):
        print("SESSION FINAL:", dict(s), flush=True)
        break
    time.sleep(4)
print("MONITOR DONE", flush=True)
