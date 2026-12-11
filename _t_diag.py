import json, sys
sys.path.insert(0, ".")
from data.database import Database
from automation import diagnostics, brain

db = Database()
# synthetic session
sid = "TEST-DIAG-0001"
trace = [
    {"name": "register_or_login", "status": "ok", "detail": "registered"},
    {"name": "enter_course", "status": "ok", "detail": "enrolled; 66 items"},
    {"name": "complete_lessons", "status": "failed", "detail": "9/66 items: video metadata unavailable"},
    {"name": "complete_lessons", "status": "failed", "detail": "retry: video metadata unavailable"},
]
db.execute("INSERT OR REPLACE INTO sessions(session_id, batch_id, status, stage_trace, duration_seconds) VALUES (?,?,?,?,?)",
           (sid, "TEST-B", "failed", json.dumps(trace), 123.0))
db.execute("INSERT INTO logs(level, message, session_id, created_at) VALUES ('INFO', 'item 1 [lesson]: FAIL video metadata unavailable', ?, ?)", (sid, db.now()))
db.execute("INSERT INTO logs(level, message, session_id, created_at) VALUES ('INFO', 'item 2 [lesson]: FAIL video metadata unavailable', ?, ?)", (sid, db.now()))
s = db.get_session(sid)
logs = db.query("SELECT message, session_id FROM logs WHERE session_id = ?", (sid,))
ev = diagnostics.build_evidence(s, logs, [])
print("last stage:", ev["last_confirmed_stage"], "| fail:", ev["first_unresolved_failure"], ev["failure_category"], "| end:", ev["end_state"])
print("evidence refs:", [e["ref"] for e in ev["evidence"]])
rep = diagnostics.local_report(ev, diagnostics.comparable_stats(db, ev))
print("local summary:", rep["summary"][:120])
print("next check:", rep["next_check"][:100])
print("recorded once:", db.record_attempt(ev), "| again:", db.record_attempt(ev))
print("stats:", json.dumps(diagnostics.comparable_stats(db, ev))[:200])
# validation: invented ref rejected
good = brain.validate_diag_response('{"summary":"s","evidence_refs":["E1"],"possible_cause":"c","next_check":"n","uncertainty":"low"}', [e["ref"] for e in ev["evidence"]])
bad = brain.validate_diag_response('{"summary":"s","evidence_refs":["E99"],"possible_cause":"c","next_check":"n","uncertainty":"low"}', [e["ref"] for e in ev["evidence"]])
print("validate good:", bool(good), "| invented ref rejected:", bad is None)
# allowlist excludes secrets
summ = brain.allowlist_summary(ev)
blob = json.dumps(summ)
print("allowlist clean:", all(x not in blob for x in ("password", "nvapi", "@", "http")))
db.execute("DELETE FROM logs WHERE session_id = ?", (sid,))
db.execute("DELETE FROM run_attempts WHERE session_id = ?", (sid,))
db.execute("DELETE FROM sessions WHERE session_id = ?", (sid,))
print("cleanup done")
