"""Probe 36: patchright vs playwright on the Turnstile interstitial."""
from __future__ import annotations

import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
ARGS = ["--disable-blink-features=AutomationControlled"]
INIT = "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
SIGN_UP = "https://course.msmehub.org/users/sign_up"


async def trial(pw_mod, label: str) -> None:
    async with pw_mod.async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                 "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        t0 = time.monotonic()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
        form = 0
        for i in range(6):
            await page.wait_for_timeout(3000)
            form = await page.locator("[name='user[first_name]']").count()
            if form:
                break
        body = ((await page.inner_text("body")) or "")[:60].lower()
        print(f"{label}: form={form} at t={time.monotonic() - t0:.1f}s "
              f"challenged={'security verification' in body}", flush=True)
        await browser.close()


async def main() -> None:
    from playwright import async_api as pw_plain
    await trial(pw_plain, "PLAYWRIGHT")
    try:
        from patchright import async_api as pw_pr
    except Exception as exc:
        print("patchright import failed:", exc, flush=True)
        return
    await trial(pw_pr, "PATCHRIGHT")


if __name__ == "__main__":
    asyncio.run(main())
