from data.database import Database
db = Database()

# Check current batch sessions
rows = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage, s.reused,
           p.email
    FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.batch_id = 'BATCH-20261212-062151154858'
    ORDER BY s.rowid
""")
for r in rows:
    print(f"  {r['session_id']} | reused={r['reused']} | {r['status']} | {r['current_stage']} | {r['email']}")

# Also check which emails are already in the batch
print("\nEmails in current batch:")
emails = [r['email'] for r in db.query("""
    SELECT p.email FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.batch_id = 'BATCH-20261212-062151154858'
")]
print(emails)
