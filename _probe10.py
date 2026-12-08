"""Probe v10: sign-in across stored accounts."""
from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

with sync_playwright() as p:
    b = p.chromium.launch(headless=True,
                          args=["--disable-blink-features=AutomationControlled"])
    ctx = b.new_context(user_agent=UA, locale="en-NG")
    ctx.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
    pg = ctx.new_page()
    for email, pw in [("kofi.amanze@aol.com", "SrvDQ#518e"),
                      ("gbada.babawale@zoho.com", "COQkX#472c"),
                      ("danladi.iwu@icloud.com", "hhnVl#466k")]:
        pg.goto("https://course.msmehub.org/users/sign_in", timeout=60000,
                wait_until="domcontentloaded")
        pg.wait_for_timeout(2500)
        pg.fill("input[type=email]", email)
        pg.fill("input[type=password]", pw)
        pg.click("button[type=submit]")
        pg.wait_for_timeout(4000)
        err = ""
        try:
            err = pg.inner_text("[class*='error']")[:60]
        except Exception:
            pass
        print(email, "->", pg.url, "|", err)
    b.close()