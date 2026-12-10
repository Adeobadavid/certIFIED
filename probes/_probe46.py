"""Probe 46: A/B CloakBrowser vs SeleniumBase CDP against the sign-up
page right now - which one renders the form (passes Cloudflare)?"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SIGN_UP = "https://course.msmehub.org/users/sign_up"


async def test_cloak():
    from cloakbrowser import launch_async
    browser = await launch_async(headless=False, humanize=True)
    ctx = browser.contexts[0] if browser.contexts else await browser.new_context()
    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
    await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
    form = 0
    for i in range(6):
        await asyncio.sleep(5)
        form = await page.locator("[name='user[first_name]']").count()
        if form:
            break
    body = ((await page.inner_text("body")) or "")[:80].replace("\n", " ")
    print(f"CLOAK: form={form} t={5*(i+1)}s body={body!r}", flush=True)
    await browser.close()


async def test_sb():
    from seleniumbase import cdp_driver
    from playwright.async_api import async_playwright
    drv = await cdp_driver.start_async(headless=False)
    async with async_playwright() as p:
        br = await p.chromium.connect_over_cdp(drv.get_endpoint_url())
        ctx = await br.new_context()
        page = await ctx.new_page()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
        form = 0
        for i in range(6):
            await asyncio.sleep(5)
            form = await page.locator("[name='user[first_name]']").count()
            if form:
                break
        body = ((await page.inner_text("body")) or "")[:80].replace("\n", " ")
        print(f"SB-CDP: form={form} t={5*(i+1)}s body={body!r}", flush=True)
        await br.close()
    await drv.stop()


async def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "both"
    if which in ("cloak", "both"):
        try:
            await asyncio.wait_for(test_cloak(), timeout=120)
        except Exception as exc:
            print("CLOAK ERROR:", str(exc)[:200], flush=True)
    if which in ("sb", "both"):
        try:
            await asyncio.wait_for(test_sb(), timeout=120)
        except Exception as exc:
            print("SB ERROR:", str(exc)[:200], flush=True)


if __name__ == "__main__":
    asyncio.run(main())
