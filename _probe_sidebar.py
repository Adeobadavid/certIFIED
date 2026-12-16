"""Dump the sidebar DOM structure so MODULE_PROGRESS_JS can parse it exactly."""
import re
import sqlite3

con = sqlite3.connect("data/Cert_remote.sqlite3")
con.row_factory = sqlite3.Row
url = ("https://course.msmehub.org/courses/take/YEP/quizzes/71890649"
       "-lesson-assessment")
row = con.execute(
    "SELECT html, saved_at FROM page_cache WHERE url=? ORDER BY saved_at DESC "
    "LIMIT 1", (url,)).fetchone()
h = row["html"]
print("saved_at", row["saved_at"], "len", len(h))

# 1. locate the sidebar region
i = h.find("chapter-item__header")
print("\n=== raw around first chapter-item__header ===")
print(h[i - 200:i + 3000].replace("><", ">\n<")[:5000])

print("\n\n=== all li[data-qa=content-item] entries (first 12) ===")
for mm in list(re.finditer(
        r'<li[^>]*data-qa="content-item"[^>]*>', h))[:12]:
    seg = h[mm.start():mm.start() + 700]
    cls = re.search(r'class="([^"]*)"', seg)
    href = re.search(r'<a[^>]*href="([^"]*)"', seg)
    aria = re.search(r'<a[^>]*aria-current="([^"]*)"', seg)
    print(f"  li.class={cls.group(1) if cls else None}")
    print(f"     href={href.group(1) if href else None} "
          f"aria-current={aria.group(1) if aria else None}")

print("\n=== does <a> carry any complete/check class? ===")
for mm in list(re.finditer(
        r'<li[^>]*data-qa="content-item"[^>]*>.*?</li>', h, re.S))[:8]:
    li = mm.group(0)
    li_cls = re.search(r'<li[^>]*class="([^"]*)"', li)
    a = re.search(r'<a([^>]*)>', li)
    li_c = "content-item__progress--complete" in (li_cls.group(1)
                                                  if li_cls else "")
    a_tag = a.group(1) if a else ""
    a_cls = re.search(r'class="([^"]*)"', a_tag)
    inner = re.findall(r'class="([^"]*)"', li)
    print(f"  li_complete={li_c!s:<5} a_class={a_cls.group(1) if a_cls else '-'}"
          f"  inner_classes={inner[1:4]}")
con.close()
