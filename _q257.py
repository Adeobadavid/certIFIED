from data.database import Database
import re
db = Database()
rows = db.query("SELECT url, html FROM page_cache WHERE url LIKE '%71889405%' ORDER BY rowid DESC LIMIT 2")
print("rows:", len(rows))
for r in rows:
    html = r["html"] or ""
    print("URL:", r["url"])
    print("iframes:", re.findall(r'<iframe[^>]*src="([^"]+)"', html)[:6])
    print("video tags:", html.count("<video"))
    print("wistia:", "wistia" in html.lower(), "youtube:", "youtube" in html.lower(),
          "vimeo:", "vimeo" in html.lower())
    txt = re.sub(r"<[^>]+>", " ", html)
    txt = re.sub(r"\s+", " ", txt)
    i = txt.lower().find("cash flow")
    print("TEXT:", txt[max(0, i-100):i+700])
