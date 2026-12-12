from data.database import Database
import json
db = Database()

# Check Kurfi Alawese batch
rows = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage, s.duration_seconds,
           p.email, p.full_name, s.stage_trace
    FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.batch_id = 'BATCH-20261210-131629'
    ORDER BY s.rowid
""")
print("=== KURFI ALAWESE BATCH ===")
for r in rows:
    trace = json.loads(r["stage_trace"] or "[]")
    for t in trace:
        print(f"  {t.get('name')}: {t.get('status')} - {str(t.get('detail'))[:100]}")

# Check Andi Wale batch
rows2 = db.query("""
    SELECT s.session_id, s.batch_id, s.status, s.current_stage, s.duration_seconds,
           p.email, p.full_name, s.stage_trace
    FROM sessions s
    JOIN participants p ON p.id = s.participant_id
    WHERE s.batch_id = 'BATCH-20261212-072715853221'
    ORDER BY s.rowid
""")
print("\n=== ANDI WALE BATCH ===")
for r in rows2:
    trace = json.loads(r["stage_trace"] or "[]")
    for t in trace:
        print(f"  {t.get('name')}: {t.get('status')} - {str(t.get('detail'))[:100]}")
