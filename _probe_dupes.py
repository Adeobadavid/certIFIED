"""How many copies of the sidebar exist, and do they AGREE?"""
import re
import sqlite3

con = sqlite3.connect("data/Cert_remote.sqlite3")
con.row_factory = sqlite3.Row
rows = con.execute(
    "SELECT url, html, saved_at FROM page_cache ORDER BY saved_at DESC"
).fetchall()

NAV = re.compile(r'<nav[^>]*class="[^"]*left-drawer[^"]*"[^>]*>', re.I)
UL = re.compile(r'<ul[^>]*class="[^"]*chapter-item__contents[^"]*"[^>]*>', re.I)
HDR = re.compile(
    r'class="[^"]*chapter-item__header[^"]*"[^>]*>(.{0,400}?)</', re.S | re.I)


def headers(h):
    out = []
    for mm in HDR.finditer(h):
        t = re.sub(r"<[^>]+>", " ", mm.group(1))
        t = re.sub(r"\s+", " ", t).strip()
        if t and re.search(r"\d+\s*/\s*\d+", t):
            out.append(t)
    return out


for r in rows[:14]:
    h = r["html"] or ""
    navs = len(NAV.findall(h))
    uls = len(UL.findall(h))
    hs = headers(h)
    uniq = []
    for t in hs:
        if t not in uniq:
            uniq.append(t)
    pct = re.search(r"course-progress__percent-complete[^>]*>\s*<span>\s*(\d+)%", h)
    print(f"\n{r['saved_at'][11:19]} navs={navs} uls={uls} "
          f"pct={pct.group(1) if pct else '?'} {r['url'][-52:]}")
    print(f"   header texts (unique {len(uniq)}): {uniq[:4]}")
    # count how many times each module header string occurs
    from collections import Counter
    c = Counter(hs)
    print(f"   occurrences: {dict(list(c.items())[:4])}")

con.close()
