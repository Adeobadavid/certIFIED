import sqlite3, re, collections, os

db_path = os.path.join(os.path.dirname(__file__), 'data', 'Cert_remote.sqlite3')
db = sqlite3.connect(db_path)
rows = db.execute(
    "select session_id, message from logs order by id desc limit 20000").fetchall()
pat = re.compile(r'^item\s+(\S+)\s+\[(\w+)\]:\s*(.*)')
by_sess = collections.defaultdict(list)
for s, m in rows:
    mm = pat.match(m or '')
    if mm:
        by_sess[s].append((mm.group(1), mm.group(2), mm.group(3)[:70]))
if not by_sess:
    print('no item logs found in last 20000 rows')
    for s, m in rows[:25]:
        print(repr(m[:120]))
    raise SystemExit
sess = max(by_sess, key=lambda k: len(by_sess[k]))
items = by_sess[sess]
seen = set()
out = []
for it in items:
    if it[0] in seen:
        continue
    seen.add(it[0])
    out.append(it)
print('session', sess, 'unique items', len(out))
print(collections.Counter(k for _, k, _ in out))
for it in out[:10]:
    print(it)
print('...')
for it in out[-16:]:
    print(it)
