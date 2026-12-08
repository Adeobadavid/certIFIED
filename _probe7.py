"""Probe v7: expand a chapter, inspect lessons, check dashboard pages."""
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

    pg.goto("https://course.msmehub.org/users/sign_in", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(2000)
    pg.fill("input[type='email']", "kofi.amanze@aol.com")
    pg.fill("input[type='password']", "SrvDQ#518e")
    pg.click("button[type='submit']")
    pg.wait_for_timeout(5000)
    print("signed in ->", pg.url)

    pg.goto("https://course.msmehub.org/courses/YEP", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(4000)

    # Expand first chapter
    headers = pg.locator("button[class*='chapter-header']")
    print("chapter headers:", headers.count())
    if headers.count():
        headers.nth(0).click(timeout=5000)
        pg.wait_for_timeout(2500)
    html = pg.content()
    m = re.search(r'chapter-1.{0,5000}', html, re.S)
    if m:
        print("---CHAPTER 1---")
        print(re.sub(r'\s+', ' ', m.group(0))[:3000])
    # anchors after expansion
    anchors = pg.locator("a[href]")
    print("anchors now:", anchors.count())
    seen = set()
    for i in range(anchors.count()):
        href = anchors.nth(i).get_attribute("href") or ""
        if href in seen or href.startswith("#") or href.startswith("mailto"):
            continue
        seen.add(href)
        if "YEP" in href or "lesson" in href.lower():
            txt = ""
            try:
                txt = anchors.nth(i).inner_text(timeout=800)
            except Exception:
                pass
            print(f"  LESSON? {href!r} text={txt[:60]!r}")

    # Dashboard pages
    for url in ("https://course.msmehub.org/enrollments",
                "https://course.msmehub.org/account"):
        pg.goto(url, timeout=60000, wait_until="domcontentloaded")
        pg.wait_for_timeout(3000)
        print(f"--- {url} -> {pg.url} ({pg.title()}) ---")
        try:
            print(pg.inner_text("body")[:700].replace("\n", " | "))
        except Exception as exc:
            print("body failed:", exc)
        cert = pg.locator("[class*='certificate'], a:has-text('Certificate'), "
                         "img[alt*='certificate' i]")
        print("certificate elements:", cert.count())
        for i in range(min(cert.count(), 6)):
            try:
                print("   ", cert.nth(i).evaluate("el => el.outerHTML")[:200])
            except Exception:
                pass
    b.close()