from data.database import Database
import re
db = Database()
r = db.query("SELECT html FROM page_cache WHERE url LIKE '%72020029%' ORDER BY rowid DESC LIMIT 1")[0]
html = r["html"]
print("len:", len(html))
print("iframes:", re.findall(r'<iframe[^>]*src="([^"]*)"', html)[:5])
print("role=radio count:", html.count('role="radio"'))
print("choice classes:", set(re.findall(r'class="([^"]*choice[^"]*)"', html))[:0] or list(set(re.findall(r'class="([^"]*choice[^"]*)"', html)))[:8])
i = html.find("Let's hear")
print("hear idx:", i)
seg = html[i-200:i+2500] if i > 0 else html[:2500]
print(re.sub(r"\s+", " ", seg)[:2200])
