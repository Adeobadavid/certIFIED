"""Probe 28: crack the Cloudflare Turnstile interstitial on sign_up."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.async_api import async_playwright

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
ARGS = ["--disable-blink-features=AutomationControlled"]
INIT = "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
SIGN_UP = "https://course.msmehub.org/users/sign_up"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366,
                                                  "height": 900},
                                        locale="en-NG", user_agent=USER_AGENT)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)
        for i in range(4):
            await page.wait_for_timeout(3000)
            body = (await page.inner_text("body") or "")[:120].lower()
            has_form = await page.locator("#user[first_name]").count()
            frames = [(f.url or "")[:80] for f in page.frames]
            print(f"[{i}] form={has_form} body={body!r}", flush=True)
            print(f"    frames={frames}", flush=True)
            if has_form:
                print("FORM PRESENT", flush=True)
                break
            # strategy A: checkbox inside any frame
            done = False
            for f in page.frames:
                if f == page.main_frame:
                    continue
                try:
                    cb = f.locator("input[type='checkbox']").first
                    if await cb.count():
                        await cb.click(timeout=3000)
                        done = True
                        print("    A: clicked frame checkbox", flush=True)
                        break
                except Exception as exc:
                    print(f"    A fail: {exc}", flush=True)
            # strategy B: mouse click on the widget iframe position
            if not done:
                try:
                    iframe = page.locator("iframe").first
                    box = await iframe.bounding_box()
                    if box:
                        x = box["x"] + 24
                        y = box["y"] + box["height"] / 2
                        await page.mouse.click(x, y)
                        print(f"    B: mouse click at ({x:.0f},{y:.0f})",
                              flush=True)
                        done = True
                except Exception as exc:
                    print(f"    B fail: {exc}", flush=True)
            if not done:
                print("    no strategy applied", flush=True)
        has_form = await page.locator("#user[first_name]").count()
        print(f"FINAL form={has_form} url={page.url}", flush=True)
        await page.screenshot(path="_p28_final.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
