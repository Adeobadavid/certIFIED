from data.database import Database
db = Database()

# Check Omidokun
rows = db.query("""
    SELECT p.id, p.email, p.full_name,
           s.session_id, s.certificate_path, s.status,
           (SELECT COUNT(*) FROM certificates c WHERE c.session_id = s.session_id) as cert_count
    FROM participants p
    JOIN sessions s ON s.participant_id = p.id
    WHERE p.email = ?
    ORDER BY s.rowid DESC LIMIT 10
""", ("omidokun.asomugha@ymail.com",))
for r in rows:
    print(r)

# Check Perfect Nwafor
rows2 = db.query("""
    SELECT p.id, p.email, p.full_name,
           s.session_id, s.certificate_path, s.status,
           (SELECT COUNT(*) FROM certificates c WHERE c.session_id = s.session_id) as cert_count
    FROM participants p
    JOIN sessions s ON s.participant_id = p.id
    WHERE p.email = ?
    ORDER BY s.rowid DESC LIMIT 10
""", ("perfect.nwafor@icloud.com",))
print("\nPerfect Nwafor:")
for r in rows2:
    print(r)
