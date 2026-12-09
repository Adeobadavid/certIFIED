"""Probe 38: headed vs headless on the Turnstile verification."""
from __future__ import annotations

import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright.async_api import async_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
ARGS = ["--disable-blink-features=AutomationControlled"]
INIT = "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
SIGN_UP = "https://course.msmehub.org/users/sign_up"


async def trial(headless: bool) -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=headless, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        t0 = time.monotonic()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
        form = 0
        for i in range(8):
            await page.wait_for_timeout(4000)
            form = await page.locator("[name='user[first_name]']").count()
            if form:
                break
        mode = "HEADED  " if not headless else "HEADLESS"
        print(f"{mode}: form={form} at t={time.monotonic() - t0:.1f}s",
              flush=True)
        if not form:
            await page.screenshot(path=f"_p38_{'headed' if not headless else 'headless'}.png")
        await browser.close()


async def main() -> None:
    await trial(True)
    await trial(False)


if __name__ == "__main__":
    asyncio.run(main())
