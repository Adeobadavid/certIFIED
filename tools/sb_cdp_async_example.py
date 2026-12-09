"""Stealthy Playwright Mode (ASYNC) - SeleniumBase CDP + Playwright.

The shape CertIFIED actually runs: one event loop, an async SeleniumBase
driver exposing a CDP endpoint, and Playwright attached over it.
`await driver.solve_captcha()` clears the captcha when one appears.

    pip install seleniumbase playwright
"""
import asyncio

from seleniumbase import cdp_driver
from playwright.async_api import async_playwright

URL = "https://course.msmehub.org/users/sign_up"


async def main() -> None:
    driver = await cdp_driver.start_async(headless=False)
    endpoint_url = driver.get_endpoint_url()
    pw = None
    try:
        pw = await async_playwright().start()
        browser = await pw.chromium.connect_over_cdp(endpoint_url)
        context = browser.contexts[0]
        page = context.pages[0]

        await page.goto(URL, wait_until="domcontentloaded", timeout=60000)

        if await page.locator("[name='user[first_name]']").count() == 0:
            await driver.solve_captcha()
            await asyncio.sleep(3)

        form = await page.locator("[name='user[first_name]']").count()
        print("sign-up form present:", bool(form))
        await page.screenshot(path="_sb_async.png")

        await browser.close()
    finally:
        # cleanup in a finally block: Playwright first, then the driver
        if pw is not None:
            await pw.stop()
        await driver.stop()


if __name__ == "__main__":
    asyncio.run(main())
