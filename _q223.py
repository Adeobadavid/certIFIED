from data.database import Database
import re
db = Database()
rows = db.query("SELECT url, html FROM page_cache WHERE url LIKE '%72020029%' ORDER BY rowid DESC LIMIT 3")
print("rows:", len(rows))
for r in rows:
    html = r["html"] or ""
    # strip tags to see text
    txt = re.sub(r"<[^>]+>", " ", html)
    txt = re.sub(r"\s+", " ", txt)
    print("URL:", r["url"])
    print(txt[:1500])
    print("---- buttons:", re.findall(r"<button[^>]*>(.*?)</button>", html, re.S)[:10])
