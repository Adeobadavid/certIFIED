"""Probe page_cache for REAL platform completion markers.

We need signals that are emitted by Thinkific itself, never prose.
Candidates:
  A. .course-player__quiz__complete  (quiz results screen)
  B. content-item__progress--complete (sidebar li for a finished item)
  C. question N of M counter semantics
"""
import re
import sqlite3
import sys

DB = "data/Cert_remote.sqlite3"

con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row
rows = con.execute(
    "SELECT url, html, saved_at FROM page_cache ORDER BY saved_at DESC"
).fetchall()
print(f"page_cache rows: {len(rows)}")

MARKERS = [
    ("quiz__complete", "course-player__quiz__complete"),
    ("li_progress_complete", "content-item__progress--complete"),
    ("content_item_complete", "content-item__complete"),
    ("mark_incomplete", "Mark Incomplete"),
    ("quiz_complete_class", "quiz__complete"),
    ("result_class", "course-player__quiz__result"),
    ("survey_complete", "course-player__survey__complete"),
]

summary = {}
for r in rows:
    h = r["html"] or ""
    for name, needle in MARKERS:
        if needle in h:
            summary.setdefault(name, []).append(
                (r["saved_at"], r["url"], len(h), h.count(needle)))

print("\n=== marker counts across page_cache ===")
for name, hits in summary.items():
    print(f"\n-- {name}: {len(hits)} pages")
    for sa, u, ln, c in hits[:12]:
        print(f"   x{c:<3} {sa} len={ln:<6} {u[-70:]}")

print("\n=== question-counter contexts ===")
qre = re.compile(r"question\s*(\d+)\s*(?:/|of)\s*(\d+)", re.I)
seen = 0
for r in rows:
    h = r["html"] or ""
    for m in qre.finditer(h):
        ctx = h[max(0, m.start() - 160):m.end() + 160]
        ctx = re.sub(r"\s+", " ", ctx)
        print(f"  [{m.group(1)}/{m.group(2)}] {r['saved_at']} {r['url'][-60:]}")
        print(f"      ...{ctx}...")
        seen += 1
        break
    if seen >= 14:
        break

print("\n=== content-item__progress--complete context samples ===")
n = 0
for r in rows:
    h = r["html"] or ""
    idx = h.find("content-item__progress--complete")
    if idx >= 0:
        ctx = re.sub(r"\s+", " ", h[max(0, idx - 420):idx + 120])
        print(f"  {r['saved_at']} {r['url'][-60:]}")
        print(f"      ...{ctx}...")
        n += 1
        if n >= 8:
            break

print("\n=== course-player__quiz__complete context samples ===")
n = 0
for r in rows:
    h = r["html"] or ""
    idx = h.find("course-player__quiz__complete")
    if idx >= 0:
        ctx = re.sub(r"\s+", " ", h[max(0, idx - 300):idx + 300])
        print(f"  {r['saved_at']} {r['url'][-60:]}")
        print(f"      ...{ctx}...")
        n += 1
        if n >= 6:
            break
con.close()
