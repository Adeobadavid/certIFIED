import sqlite3, sys
db = sqlite3.connect(r'data/Cert_remote.sqlite3')
db.row_factory = sqlite3.Row
mode = sys.argv[1] if len(sys.argv) > 1 else 'tail'
if mode == 'cta':
    q = ("select id,session_id,message from logs where message like '%CTA%' "
         "or message like '%partial%' or message like '%certificate%' "
         "or message like '%re-opening%' order by id desc limit 60")
    for r in db.execute(q).fetchall()[::-1]:
        print(r['id'], r['session_id'][:34], r['message'][:140])
else:
    for r in db.execute('select id,session_id,message from logs order by id desc limit 50').fetchall()[::-1]:
        print(r['id'], r['session_id'][:34], r['message'][:140])
