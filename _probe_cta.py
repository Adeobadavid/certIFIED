import sqlite3, re
db = sqlite3.connect(r'data/Cert_remote.sqlite3')
db.row_factory = sqlite3.Row
rows = db.execute("select url,html,saved_at from page_cache").fetchall()
print(f'{"pct":>4} {"getcert":>8} {"visit":>6}  url')
for r in sorted(rows, key=lambda x: x['saved_at'] or ''):
    h = r['html'] or ''
    m = re.search(r'course-progress__percent-complete[^>]*>\s*<span>(\d{1,3})%', h)
    pct = m.group(1) if m else '-'
    low = h.lower()
    gc = 'YES' if 'get your certificate' in low else 'no'
    vc = 'YES' if 'visit completion page' in low else 'no'
    if pct != '-' or gc == 'YES' or vc == 'YES':
        print(f'{pct:>4} {gc:>8} {vc:>6}  {r["url"][-52:]} @{r["saved_at"]}')
