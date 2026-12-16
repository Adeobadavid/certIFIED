"""Validate the per-item completion signal against the platform's own percent.

For every cached page we:
  1. take the ident from the URL,
  2. find the sidebar <li data-qa="content-item"> whose <a href> matches it,
  3. report whether that li carries content-item__progress--complete,
  4. report the course percent and the module header counters.
A reliable signal must agree with the percent on every page.
"""
import re
import sqlite3

DB = "data/Cert_remote.sqlite3"
con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row
rows = con.execute(
    "SELECT url, html, saved_at FROM page_cache ORDER BY saved_at DESC"
).fetchall()

PCT = re.compile(
    r"course-progress__percent-complete[^>]*>\s*<span>\s*(\d{1,3})\s*%", re.I)
MOD = re.compile(
    r"chapter-item__header[^>]*>(.{0,400}?)</", re.I | re.S)


def tag_balance(html):
    return html


print(f"{'saved_at':<21} {'pct':>4} {'self':>5} {'#done':>6} {'#tot':>5}  url")
print("-" * 110)
for r in rows:
    h = r["html"] or ""
    u = r["url"] or ""
    m = re.search(r"/(?:lessons|quizzes|surveys|pdfs|texts)/(\d+)", u)
    ident = m.group(1) if m else None
    pct = PCT.search(h)
    pctv = pct.group(1) if pct else "?"
    ndone = h.count("content-item__progress--complete")
    # total li content items
    ntot = len(re.findall(r'data-qa="content-item"', h))
    self_complete = "?"
    if ident:
        # find every li that links to this ident
        hits = re.findall(
            r'<li[^>]*data-qa="content-item"[^>]*>.*?</li>', h, re.S)
        states = []
        for li in hits:
            if ident in li:
                states.append("C" if "content-item__progress--complete" in li
                              else "-")
        if states:
            self_complete = "".join(states)
    print(f"{r['saved_at'][11:19]:<21} {pctv:>4} {self_complete:>5} "
          f"{ndone:>6} {ntot:>5}  {u[-58:]}")

print("\n=== module header counters per page (sample) ===")
for r in rows[:6]:
    h = r["html"] or ""
    print(f"\n-- {r['saved_at']} {r['url'][-60:]}")
    for mm in re.finditer(
            r'chapter-item__header[^>]*>(.*?)</div>', h, re.S | re.I):
        t = re.sub(r"<[^>]+>", " ", mm.group(1))
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            print(f"     {t[:90]}")
con.close()
