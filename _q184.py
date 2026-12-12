from data.database import Database
db = Database()

# Priority 1: Sessions that reached enter_course but no certificate
rows = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage, s.duration_seconds,
           p.email, p.full_name, s.stage_trace
    FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.certificate_path IS NULL
    AND NOT EXISTS (SELECT 1 FROM certificates c WHERE c.session_id = s.session_id)
    AND s.stage_trace LIKE '%enter_course%'
    AND s.status IN ('failed', 'pending', 'paused', 'completed')
    ORDER BY s.rowid DESC LIMIT 10
""")
print("PRIORITY 1 - reached enter_course, no cert:")
for r in rows:
    trace = r["stage_trace"][:200] if r["stage_trace"] else ""
    print(f"  {r['session_id']} | {r['status']} | {r['current_stage']} | {r['email']}")
    print(f"  trace: {trace}")

# Priority 2: pending/paused
rows2 = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage
    FROM sessions s
    WHERE s.status IN ('pending', 'paused')
    ORDER BY s.rowid DESC LIMIT 10
""")
print("\nPRIORITY 2 - pending/paused:")
for r in rows2:
    print(f"  {r['session_id']} | {r['status']} | {r['current_stage']}")
