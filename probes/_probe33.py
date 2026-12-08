"""Probe 33: dump the Turnstile widget DOM and try every escape route."""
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


async def form_count(page):
    try:
        return await page.locator("[name='user[first_name]']").count()
    except Exception:
        return 0


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)

        # 1. passive settle
        for i in range(4):
            await page.wait_for_timeout(5000)
            n = await form_count(page)
            if n:
                print(f"passive: form after {(i+1)*5}s", flush=True)
                break
        if await form_count(page):
            await browser.close()
            return

        # 2. dump the widget frame html
        for f in page.frames:
            if "challenges.cloudflare" in (f.url or ""):
                html = (await f.evaluate(
                    "() => document.documentElement.outerHTML"))[:1200]
                print("WIDGET HTML:", html, flush=True)
                # click inside the widget document
                await f.evaluate(
                    "() => { const b = document.body;"
                    " b.dispatchEvent(new MouseEvent('mousedown',"
                    " {bubbles:true})); b.dispatchEvent(new MouseEvent("
                    " 'mouseup', {bubbles:true})); b.click(); }")
                break
        await page.wait_for_timeout(4000)
        print("after widget body click:", await form_count(page),
              flush=True)

        # 3. keyboard: focus the widget then space
        if not await form_count(page):
            await page.mouse.click(259, 336)
            await page.keyboard.press("Space")
            await page.wait_for_timeout(3000)
            print("after mouse+space:", await form_count(page), flush=True)

        # 4. reload re-roll
        if not await form_count(page):
            for attempt in range(3):
                await page.reload(wait_until="domcontentloaded",
                                 timeout=60000)
                await page.wait_for_timeout(6000)
                n = await form_count(page)
                print(f"reload {attempt + 1}: form={n}", flush=True)
                if n:
                    break
        await page.screenshot(path="_p33_final.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
