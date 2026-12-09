"""Stealthy Playwright Mode (SYNC) - SeleniumBase CDP + Playwright.

Launch a stealthy SeleniumBase browser, then attach Playwright over CDP
instead of using Playwright's own p.chromium.launch(). SeleniumBase's
browser passes the bot-detection waves; Playwright gives us the modern
selector/wait API; sb.solve_captcha() clears the captcha when one shows.

    python -m venv .venv && .venv\\Scripts\\activate
    pip install seleniumbase playwright
"""
from seleniumbase import sb_cdp
from playwright.sync_api import sync_playwright

URL = "https://course.msmehub.org/users/sign_up"


def main() -> None:
    # 1. stealthy browser, owned by SeleniumBase
    sb = sb_cdp.Chrome(headless=False, chromium_arg="--disable-gpu")
    endpoint_url = sb.get_endpoint_url()

    with sync_playwright() as p:
        # 2. attach Playwright over CDP - no separate Chromium launch
        pw_browser = p.chromium.connect_over_cdp(endpoint_url)
        context = pw_browser.contexts[0]
        page = context.pages[0]

        # 3. normal Playwright navigation / interaction
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)

        if page.locator("[name='user[first_name]']").count() == 0:
            # 4. hand the captcha to SeleniumBase when one appears
            sb.solve_captcha()
            page.wait_for_timeout(3000)

        form = page.locator("[name='user[first_name]']").count()
        print("sign-up form present:", bool(form))
        page.screenshot(path="_sb_sync.png")

        # 5. cleanup: Playwright detaches, SeleniumBase closes the browser
        pw_browser.close()
    sb.quit()


if __name__ == "__main__":
    main()
