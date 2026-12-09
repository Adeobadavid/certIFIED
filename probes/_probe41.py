"""Probe 41: does the 'Verifying...' widget ever clear? 90 s of patience."""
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
SIGN_UP = "https://course.msmehub.org/users/sign_up"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
        for i in range(9):
            await page.wait_for_timeout(10000)
            form = await page.locator("[name='user[first_name]']").count()
            body = ((await page.inner_text("body")) or "")[:70].replace(
                "\n", " ")
            print(f"t={10 * (i + 1):>3}s form={form} body={body!r}",
                  flush=True)
            if form:
                break
        html = ""
        for f in page.frames:
            if "challenges.cloudflare" in (f.url or ""):
                html = (await f.evaluate(
                    "() => document.documentElement.outerHTML"))[:600]
        print("WIDGET HTML:", html, flush=True)
        await page.screenshot(path="_p41_final.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
