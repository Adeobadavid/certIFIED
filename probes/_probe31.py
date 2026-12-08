"""Probe 31: dissect the Cloudflare interstitial - frames, boxes, clicks."""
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


async def body(page) -> str:
    try:
        return (await page.inner_text("body") or "")[:100].replace("\n", " ")
    except Exception:
        return "<err>"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=ARGS)
        ctx = await browser.new_context(viewport={"width": 1366, "height": 900},
                                        locale="en-NG", user_agent=UA)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        await page.goto(SIGN_UP, wait_until="domcontentloaded", timeout=60000)

        print("t=0  body:", await body(page), flush=True)
        # passive: does it self-resolve?
        for wait in (5, 10, 15):
            await page.wait_for_timeout(5000)
            print(f"t={wait}  body:", await body(page), flush=True)
            if "verify you are human" not in (await body(page)).lower():
                break

        print("\nFRAMES:", flush=True)
        for f in page.frames:
            info = {"url": (f.url or "")[:90]}
            try:
                el = await f.frame_element()
                box = await el.bounding_box()
                info["box"] = box
            except Exception as exc:
                info["box_err"] = str(exc)[:60]
            try:
                info["n_inputs"] = await f.evaluate(
                    "() => document.querySelectorAll('input').length")
                info["n_labels"] = await f.evaluate(
                    "() => document.querySelectorAll('label').length")
                info["has_cb"] = await f.evaluate(
                    "() => !!document.querySelector('input[type=checkbox]')")
            except Exception as exc:
                info["eval_err"] = str(exc)[:60]
            print("  ", info, flush=True)

        # click strategy 1: checkbox input in any frame
        for f in page.frames:
            if f == page.main_frame:
                continue
            try:
                cb = f.locator("input[type='checkbox']").first
                if await cb.count():
                    await cb.click(timeout=3000)
                    print("\nclicked frame checkbox in", (f.url or "")[:60],
                          flush=True)
                    break
            except Exception as exc:
                print("cb click err:", str(exc)[:80], flush=True)
        await page.wait_for_timeout(4000)
        print("after cb click:", await body(page), flush=True)

        # click strategy 2: coordinates on the widget box
        for f in page.frames:
            try:
                el = await f.frame_element()
                box = await el.bounding_box()
            except Exception:
                continue
            if box and 100 < box["width"] < 500 and 40 < box["height"] < 120:
                x, y = box["x"] + 24, box["y"] + box["height"] / 2
                await page.mouse.click(x, y)
                print(f"mouse click at ({x:.0f},{y:.0f})", flush=True)
                break
        await page.wait_for_timeout(5000)
        print("after mouse click:", await body(page), flush=True)
        form = await page.locator("[name='user[first_name]']").count()
        print("FORM COUNT:", form, "url:", page.url, flush=True)
        await page.screenshot(path="_p31_final.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
