"""Probe v9: why does sign-in fail? Dump submit buttons and retry slowly."""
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
    pg.wait_for_timeout(3000)
    subs = pg.locator("button[type='submit'], input[type='submit']")
    print("submit buttons:", subs.count())
    for i in range(subs.count()):
        print(f"  submit[{i}]:", subs.nth(i).evaluate(
            "el => el.outerHTML")[:200])
    pg.fill("input[type='email']", "ifeanyi.wale@gmail.com")
    pg.fill("input[type='password']", "YNMvW#956v")
    # click the visible submit that says Sign in
    target = None
    for i in range(subs.count()):
        s = subs.nth(i)
        try:
            txt = (s.inner_text(timeout=1000) or "").strip()
        except Exception:
            txt = ""
        if "sign" in txt.lower() or txt == "":
            target = s
            print("clicking submit with text:", repr(txt))
            break
    if target is None:
        target = subs.first
    target.click(timeout=8000)
    pg.wait_for_timeout(6000)
    print("URL after submit:", pg.url)
    if "sign_in" in pg.url:
        # error message?
        try:
            print("errors:", pg.inner_text("[class*='error'], .flash, "
                      "[role='alert']")[:300])
        except Exception:
            pass
        # retry with Enter key
        pg.fill("input[type='email']", "ifeanyi.wale@gmail.com")
        pg.fill("input[type='password']", "YNMvW#956v")
        pg.press("input[type='password']", "Enter")
        pg.wait_for_timeout(6000)
        print("URL after Enter:", pg.url)
    # now check enrolled course page
    pg.goto("https://course.msmehub.org/courses/YEP", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(4000)
    spans = pg.locator("span[class*='chapter-lesson']")
    vis = 0
    for i in range(spans.count()):
        try:
            if spans.nth(i).is_visible():
                vis += 1
        except Exception:
            pass
    print("course URL:", pg.url, "| spans:", spans.count(),
          "| visible:", vis)
    gc = pg.locator("button:has-text('GET YOUR CERTIFICATE'), "
                    "a:has-text('GET YOUR CERTIFICATE')")
    print("get-cert buttons:", gc.count())
    if gc.count():
        gc.first.click(timeout=8000)
        pg.wait_for_timeout(5000)
        print("cert URL:", pg.url, "| title:", pg.title())
        imgs = pg.locator("img")
        print("imgs:", imgs.count())
        for i in range(min(imgs.count(), 8)):
            im = imgs.nth(i)
            print(f"  img[{i}]:", im.evaluate(
                "el => (el.className||'') + ' | ' + (el.src||'').slice(0,90)"
            ))
        import re
        html = pg.content()
        for m in re.findall(r'<[^>]{0,140}certificate[^>]{0,140}>', html,
                           re.I)[:8]:
            print("  cert-el:", m[:140])
    b.close()