"""Probe 42: landing -> 'Create account' link vs direct goto, headed."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright.async_api import async_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
ARGS = ["--disable-blink-features=AutomationControlled"]
INIT = "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
EXT = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "tools", "turnstile-assist")


async def trial(page, label: str) -> None:
    for i in range(6):
        await page.wait_for_timeout(5000)
        form = await page.locator("[name='user[first_name]']").count()
        if form:
            print(f"{label}: FORM at t={5 * (i + 1)}s url={page.url}",
                  flush=True)
            return
    body = ((await page.inner_text("body")) or "")[:80].replace("\n", " ")
    print(f"{label}: NO FORM body={body!r} url={page.url}", flush=True)


async def main() -> None:
    args = list(ARGS)
    if os.path.isdir(EXT):
        args += [f"--disable-extensions-except={EXT}",
                 f"--load-extension={EXT}"]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False, args=args)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()

        # A: direct goto to sign_up
        await page.goto("https://course.msmehub.org/users/sign_up",
                        wait_until="domcontentloaded", timeout=60000)
        await trial(page, "DIRECT")

        # B: landing page -> click the create-account link
        await page.goto("https://msmehub.org/youthempoweredng/",
                        wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(4000)
        link = page.locator(
            "a:has-text('Create account'), a:has-text('Create an account'), "
            "a:has-text('Sign up'), a:has-text('Register')").first
        if await link.count():
            await link.click(timeout=8000)
            print("LINK CLICKED ->", page.url, flush=True)
        else:
            print("no create-account link on landing", flush=True)
        await trial(page, "VIA-LINK")

        # C: fresh context, direct goto again (verdict per context?)
        ctx2 = await browser.new_context(viewport={"width": 1366,
                                                   "height": 900},
                                          locale="en-NG", user_agent=UA)
        await ctx2.add_init_script(INIT)
        page2 = await ctx2.new_page()
        await page2.goto("https://course.msmehub.org/users/sign_up",
                         wait_until="domcontentloaded", timeout=60000)
        await trial(page2, "DIRECT2")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
