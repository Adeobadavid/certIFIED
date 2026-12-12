from data.database import Database
db = Database()

# Sessions with successful register/login but no certificate
rows = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage, s.duration_seconds,
           p.email, p.full_name
    FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.certificate_path IS NULL
    AND NOT EXISTS (SELECT 1 FROM certificates c WHERE c.session_id = s.session_id)
    AND s.status IN ('failed', 'pending', 'paused', 'completed')
    AND s.stage_trace LIKE '%register_or_login%'
    ORDER BY s.rowid DESC LIMIT 20
""")
for r in rows:
    print(r)

# Also check pending/paused
rows2 = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage
    FROM sessions s
    WHERE s.status IN ('pending', 'paused')
    ORDER BY s.rowid DESC LIMIT 10
""")
print("\nPENDING/PAUSED:")
for r in rows2:
    print(r)
