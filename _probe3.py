"""Probe v3: inspect the course platform page structure."""
import re
from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

with sync_playwright() as p:
    b = p.chromium.launch(headless=True,
                          args=["--disable-blink-features=AutomationControlled"])
    ctx = b.new_context(user_agent=UA, viewport={"width": 1366, "height": 900},
                        locale="en-NG")
    ctx.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    pg = ctx.new_page()
    pg.goto("https://course.msmehub.org/courses/YEP", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(15000)
    print("TITLE:", pg.title())
    print("URL:", pg.url)
    html = pg.content()
    print("LEN:", len(html))
    print("---LINKS---")
    for m in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([^<]{0,50})', html)[:50]:
        print(m)
    print("---INPUTS---")
    for m in re.findall(r'<(?:input|button|select)[^>]{0,160}', html)[:40]:
        print(m)
    print("---BODY---")
    try:
        print(pg.inner_text("body")[:1200].replace("\n", " | "))
    except Exception as exc:
        print("body failed:", exc)
    b.close()