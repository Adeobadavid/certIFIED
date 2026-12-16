import sqlite3, re, sys
db = sqlite3.connect(r'data/Cert_remote.sqlite3')
db.row_factory = sqlite3.Row
ids = ('71890213','71888822','72103984','71889382','71889387','71890972')
# the exact regex used by PAGE_STATE_JS
RX = re.compile(r'survey completed|quiz completed|lesson completed|certificate of|mark\s+incomplete|thank you for|thanks for|we appreciate|your feedback|submission received|survey submitted|survey is complete|survey has been completed|thanks!|thank you!', re.I)
for i in ids:
    row = db.execute("select html,saved_at from page_cache where url like ?", ('%' + i + '%',)).fetchone()
    if not row:
        print(i, 'NO CACHED HTML')
        continue
    html = row['html']
    # crude body text extraction
    txt = re.sub(r'<script.*?</script>', ' ', html, flags=re.S|re.I)
    txt = re.sub(r'<style.*?</style>', ' ', txt, flags=re.S|re.I)
    txt = re.sub(r'<[^>]+>', '\n', txt)
    txt = re.sub(r'&nbsp;?', ' ', txt)
    txt = re.sub(r'\s+', ' ', txt).strip()
    m = RX.search(txt)
    print('===', i, 'saved', row['saved_at'], 'len', len(txt))
    if m:
        print('   !! MATCH:', repr(m.group(0)), 'at', m.start())
        print('   ctx:', repr(txt[max(0,m.start()-160):m.start()+160]))
    else:
        print('   no match')
