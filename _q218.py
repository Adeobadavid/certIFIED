from data.database import Database
import re
db = Database()
rows = db.query("SELECT url, html FROM page_cache ORDER BY rowid DESC LIMIT 60")
print("rows:", len(rows))
for r in rows:
    url = r["url"] or ""
    html = r["html"] or ""
    hits = set(re.findall(r'href="([^"]*certificate[^"]*)"', html, re.I))
    hits |= set(re.findall(r"href='([^']*certificate[^']*)'", html, re.I))
    if hits:
        print(url[:90], "->", sorted(hits)[:8])
