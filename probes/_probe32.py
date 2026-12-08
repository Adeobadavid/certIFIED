"""Probe 32: crack the interstitial - nested-frame checkbox vs headed mode."""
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


async def click_nested_checkbox(page, rounds: int = 10) -> bool:
    """Poll frames until the nested challenge frame exposes a checkbox."""
    for _ in range(rounds):
        for f in page.frames:
            if f == page.main_frame:
                continue
            try:
                has = await f.evaluate(
                    "() => !!document.querySelector("
                    "'input[type=checkbox], label, .cb-c')")
            except Exception:
                continue
            if has:
                try:
                    await f.locator(
                        "input[type='checkbox'], label, .cb-c").first.click(
                        timeout=3000)
                    return True
                except Exception:
                    pass
        await page.wait_for_timeout(1500)
    return False


async def main() -> None:
    async with async_playwright() as pw:
        # ---- phase 1: headless + nested frame polling ----------------
        browser = await pw.chromium.launch(headless=True, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
        clicked = await click_nested_checkbox(page)
        print("HEADLESS nested click:", clicked, flush=True)
        await page.wait_for_timeout(4000)
        n = await form_count(page)
        print("HEADLESS form count:", n, "url:", page.url, flush=True)
        await browser.close()

        if n:
            return

        # ---- phase 2: headed browser -------------------------------
        browser = await pw.chromium.launch(headless=False, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
        for _ in range(6):
            await page.wait_for_timeout(3000)
            n = await form_count(page)
            if n:
                break
        if not n:
            clicked = await click_nested_checkbox(page, rounds=4)
            print("HEADED nested click:", clicked, flush=True)
            await page.wait_for_timeout(4000)
            n = await form_count(page)
        print("HEADED form count:", n, "url:", page.url, flush=True)
        await page.screenshot(path="_p32_headed.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
