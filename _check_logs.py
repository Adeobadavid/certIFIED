import sqlite3
con = sqlite3.connect('data/Cert_remote.sqlite3')
rows = con.execute("SELECT message FROM logs WHERE session_id LIKE 'BATCH-20261214-204359395948-S003%' AND message LIKE '%quiz%' ORDER BY created_at LIMIT 30").fetchall()
for r in rows:
    print(r[0][:200])
con.close()