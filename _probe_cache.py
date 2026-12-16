import sqlite3, re, sys
db = sqlite3.connect(r'data/Cert_remote.sqlite3')
db.row_factory = sqlite3.Row
cols = [c['name'] for c in db.execute("pragma table_info(page_cache)")]
print('page_cache cols:', cols)
rows = db.execute("select * from page_cache").fetchall()
print('rows:', len(rows))
for r in rows[:3]:
    d = dict(r)
    for k, v in d.items():
        if isinstance(v, str) and len(v) > 200:
            d[k] = v[:200] + '...'
    print(d)
