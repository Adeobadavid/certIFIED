import sqlite3, json
db = sqlite3.connect(r'data/Cert_remote.sqlite3')
db.row_factory = sqlite3.Row
ids = ('71890213','71888822','71890649','71889382','71889387','72103984','71890972')
for r in db.execute("select session_id,status,current_stage,last_error,certificate_path from sessions where session_id like '%092149524378%' limit 8"):
    print(dict(r))
print()
print('=== logs for suspect idents in this batch ===')
q = ("select id,session_id,message from logs where session_id like 'BATCH-20261214-092149524378%' and ("
     + ' or '.join("message like '%" + i + "%'" for i in ids) + ") order by id")
for r in db.execute(q).fetchall():
    print(r['id'], r['session_id'][:30], r['message'][:170])
