"""Probe v5: inspect the certificate element and what clicking it does."""
import re
from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

EMAIL = "danladi.iwu@icloud.com"
PASSWORD = "hhnVl#466k"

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
    pg.fill("input[type='email']", EMAIL)
    pg.fill("input[type='password']", PASSWORD)
    pg.click("button[type='submit']")
    pg.wait_for_timeout(4000)
    print("after sign-in URL:", pg.url)

    pg.goto("https://course.msmehub.org/courses/YEP", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(4000)
    print("course URL:", pg.url)

    html = pg.content()
    print("---certificate-ish elements---")
    for m in re.findall(r'<[^>]{0,200}certificate[^>]{0,200}>', html,
                         re.IGNORECASE)[:20]:
        print(m[:220])
    print("---anchors with certificate---")
    for m in re.findall(r'<a[^>]{0,300}>', html)[:0]:
        print(m)
    anchors = pg.locator("a")
    for i in range(anchors.count()):
        href = anchors.nth(i).get_attribute("href") or ""
        cls = anchors.nth(i).get_attribute("class") or ""
        txt = ""
        try:
            txt = anchors.nth(i).inner_text(timeout=1000)
        except Exception:
            pass
        if "cert" in href.lower() or "cert" in cls.lower() \
                or "cert" in txt.lower():
            print(f"anchor[{i}] href={href!r} class={cls!r} text={txt!r}")

    # Try clicking the certificate element
    loc = pg.locator("[class*='certificate']").first
    if loc.count() > 0:
        print("---cert element HTML---")
        try:
            print(loc.evaluate("el => el.outerHTML")[:600])
        except Exception as exc:
            print("outerHTML failed:", exc)
        before = len(ctx.pages)
        try:
            loc.click(timeout=8000)
            pg.wait_for_timeout(4000)
        except Exception as exc:
            print("click failed:", exc)
        print("pages before/after:", before, len(ctx.pages))
        if len(ctx.pages) > before:
            np = ctx.pages[-1]
            print("new page URL:", np.url)
            print("new page title:", np.title())
        else:
            print("same page URL:", pg.url)
        # look for images/pdf on resulting page
        try:
            print("imgs:", pg.locator("img").count())
            print("videos:", pg.locator("video").count())
        except Exception:
            pass
    b.close()