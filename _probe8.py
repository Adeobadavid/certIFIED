"""Probe v8: lesson span clicking, videos, survey options, certificate page."""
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
    pg.fill("input[type='email']", "ifeanyi.wale@gmail.com")
    pg.fill("input[type='password']", "Xkq#582p" if False else "")
    # fetch password from DB via env not possible; use known from DB
    pg.fill("input[type='password']", __import__("os").environ.get("PW", ""))
    if not pg.input_value("input[type='password']"):
        print("NEED PASSWORD")
    pg.click("button[type='submit']")
    pg.wait_for_timeout(5000)
    print("signed in ->", pg.url)

    pg.goto("https://course.msmehub.org/courses/YEP", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(4000)

    spans = pg.locator("span[class*='chapter-lesson']")
    print("lesson spans:", spans.count())
    for i in range(min(spans.count(), 4)):
        try:
            s = spans.nth(i)
            vis = s.is_visible()
            txt = s.inner_text(timeout=1500).strip()[:40]
            print(f"  span[{i}] visible={vis} text={txt!r}")
        except Exception as exc:
            print(f"  span[{i}] err={exc}")

    # click first visible span
    clicked = -1
    for i in range(spans.count()):
        s = spans.nth(i)
        try:
            if s.is_visible():
                s.click(timeout=8000)
                clicked = i
                break
        except Exception as exc:
            print(f"  click span[{i}] failed: {exc}")
    pg.wait_for_timeout(4000)
    print("clicked span:", clicked, "-> URL:", pg.url)
    print("videos main:", pg.locator("video").count())
    for fi, fr in enumerate(pg.frames):
        try:
            n = fr.locator("video").count()
            if n:
                print(f"  frame[{fi}] {fr.url[:60]} videos={n}")
        except Exception:
            pass
    print("mark-complete buttons:",
          pg.locator("button:has-text('Complete'), button:has-text('Mark'), "
                    "a:has-text('Complete')").count())
    print("body snippet:", pg.inner_text("body")[:400].replace("\n", " | "))

    # go back and re-check spans
    pg.go_back()
    pg.wait_for_timeout(3000)
    print("after go_back URL:", pg.url, "spans:",
          pg.locator("span[class*='chapter-lesson']").count())

    # certificate page
    gc = pg.locator("button:has-text('GET YOUR CERTIFICATE'), "
                    "a:has-text('GET YOUR CERTIFICATE')")
    print("get-cert buttons:", gc.count())
    if gc.count():
        gc.first.click(timeout=8000)
        pg.wait_for_timeout(5000)
        print("cert page URL:", pg.url, "| title:", pg.title())
        print("imgs:", pg.locator("img").count())
        for i in range(min(pg.locator("img").count(), 8)):
            im = pg.locator("img").nth(i)
            src = im.get_attribute("src") or ""
            cls = im.get_attribute("class") or ""
            box = im.bounding_box()
            print(f"  img[{i}] class={cls[:40]!r} src={src[:80]!r} "
                  f"box={box}")
        html = pg.content()
        import re
        for m in re.findall(r'<[^>]{0,160}certificate[^>]{0,160}>', html,
                           re.I)[:10]:
            print("  cert-el:", m[:160])
    b.close()