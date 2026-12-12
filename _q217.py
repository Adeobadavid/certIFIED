from data.database import Database
import re
db = Database()
rows = db.query("SELECT url, html FROM page_html ORDER BY rowid DESC LIMIT 40")
seen = set()
for r in rows:
    url = r["url"] or ""
    html = r["html"] or ""
    key = url.split("/courses/")[0] + ("player" if "/courses/" in url else url)
    hits = set(re.findall(r'href="([^"]*certificate[^"]*)"', html, re.I))
    hits |= set(re.findall(r"href='([^']*certificate[^']*)'", html, re.I))
    if hits:
        print(url[:90], "->", sorted(hits)[:6])
