"""Probe v6: enrolled user's course page — curriculum + links."""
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
    print("after sign-in URL:", pg.url)

    pg.goto("https://course.msmehub.org/courses/YEP", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(5000)
    print("course URL:", pg.url, "| title:", pg.title())

    # All anchors
    anchors = pg.locator("a[href]")
    print("anchor count:", anchors.count())
    seen = set()
    for i in range(anchors.count()):
        href = anchors.nth(i).get_attribute("href") or ""
        if href in seen:
            continue
        seen.add(href)
        txt = ""
        try:
            txt = anchors.nth(i).inner_text(timeout=800)
        except Exception:
            pass
        print(f"  {href!r}  text={txt[:50]!r}")

    # Curriculum section HTML
    html = pg.content()
    m = re.search(r'course-curriculum.{0,4000}', html, re.S)
    if m:
        print("---CURRICULUM SNIPPET---")
        print(re.sub(r'\s+', ' ', m.group(0))[:2500])
    # Buttons in curriculum
    btns = pg.locator("button")
    print("button count:", btns.count())
    for i in range(min(btns.count(), 40)):
        cls = btns.nth(i).get_attribute("class") or ""
        txt = ""
        try:
            txt = btns.nth(i).inner_text(timeout=800)
        except Exception:
            pass
        if txt.strip() or "chapter" in cls or "lesson" in cls:
            print(f"  button[{i}] class={cls[:60]!r} text={txt[:50]!r}")
    b.close()