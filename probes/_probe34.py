"""Probe 34: does a reload re-roll the Cloudflare verdict? Persistent vs fresh."""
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
PROFILE = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data", "browser-profile")


async def probe(pw, label: str, user_data_dir: str | None) -> None:
    if user_data_dir:
        ctx = await pw.chromium.launch_persistent_context(
            user_data_dir, headless=True, args=ARGS, user_agent=UA,
            viewport={"width": 1366, "height": 900}, locale="en-NG")
    else:
        browser = await pw.chromium.launch(headless=True, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
    await ctx.add_init_script(INIT)
    page = await ctx.new_page() if not user_data_dir else (
        ctx.pages[0] if ctx.pages else await ctx.new_page())
    t0 = time.monotonic()
    await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
    print(f"{label} load1 t={time.monotonic() - t0:.1f}s", flush=True)
    for i in range(4):
        await page.wait_for_timeout(6000)
        body = ((await page.inner_text("body")) or "")[:80].lower()
        form = await page.locator("[name='user[first_name]']").count()
        print(f"  {label} t+{6 * (i + 1)}s form={form} "
              f"challenged={'security verification' in body}", flush=True)
        if form:
            break
        if i < 3:
            await page.reload(wait_until="domcontentloaded", timeout=60000)
            print(f"  {label} reload t={time.monotonic() - t0:.1f}s",
                  flush=True)
    if user_data_dir:
        await ctx.close()
    else:
        await browser.close()


async def main() -> None:
    async with async_playwright() as pw:
        await probe(pw, "PERSIST", PROFILE)
        await probe(pw, "FRESH ", None)


if __name__ == "__main__":
    asyncio.run(main())
