import sqlite3
con = sqlite3.connect('data/Cert_remote.sqlite3')
con.row_factory = sqlite3.Row
rows = con.execute("SELECT message, created_at FROM logs WHERE session_id = 'TEST-2PAR-20261215-124947-S001-B88D24' ORDER BY created_at").fetchall()
for r in rows:
    print(f"{r['created_at']} | {r['message'][:200]}")
con.close()