"""Probe v4: sign-up page, order page, and enrolled lesson page."""
import re
from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def dump(pg, label, limit_links=30, limit_inputs=25):
    print(f"===== {label} =====")
    print("TITLE:", pg.title())
    print("URL:", pg.url)
    html = pg.content()
    print("LEN:", len(html))
    print("---LINKS---")
    for m in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([^<]{0,40})', html)[:limit_links]:
        print(m)
    print("---INPUTS---")
    for m in re.findall(r'<(?:input|button|select|label)[^>]{0,140}', html)[:limit_inputs]:
        print(m)
    try:
        print("---BODY---")
        print(pg.inner_text("body")[:900].replace("\n", " | "))
    except Exception as exc:
        print("body failed:", exc)
    print()


with sync_playwright() as p:
    b = p.chromium.launch(headless=True,
                          args=["--disable-blink-features=AutomationControlled"])
    ctx = b.new_context(user_agent=UA, viewport={"width": 1366, "height": 900},
                        locale="en-NG")
    ctx.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    pg = ctx.new_page()

    pg.goto("https://course.msmehub.org/users/sign_up", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    dump(pg, "SIGN UP")

    pg.goto("https://course.msmehub.org/order?ct=ea3e19ed-2e4d-4a7d-82ec-c6988afb014d",
            timeout=60000, wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    dump(pg, "ORDER PAGE")

    pg.goto("https://course.msmehub.org/courses/YEP", timeout=60000,
            wait_until="domcontentloaded")
    pg.wait_for_timeout(3000)
    dump(pg, "COURSE PAGE", limit_links=40)
    b.close()