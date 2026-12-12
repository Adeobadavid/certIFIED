from data.database import Database
db = Database()

rows = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage, s.reused,
           p.email
    FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.batch_id = 'BATCH-20261212-062151154858'
    ORDER BY s.rowid
""")
for r in rows:
    print(r)

emails = [r["email"] for r in db.query("""
    SELECT p.email FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.batch_id = 'BATCH-20261212-062151154858'
""")]
print("Emails:", emails)
