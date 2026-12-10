import asyncio, os
import seleniumbase
from seleniumbase import cdp_driver
from seleniumbase.undetected.cdp_driver.config import Config

exe = os.path.join(os.path.dirname(seleniumbase.__file__), "drivers",
                   "chromium_drivers", "chrome-win", "chrome.exe")
print("exe exists:", os.path.exists(exe), exe)

async def main():
    cfg = Config(headless=False, browser_executable_path=exe)
    b = await cdp_driver.start_async(config=cfg)
    print("endpoint:", b.get_endpoint_url())
    page = b.pages[0] if hasattr(b, "pages") else None
    import playwright.async_api as pa
    async with pa.async_playwright() as p:
        br = await p.chromium.connect_over_cdp(b.get_endpoint_url())
        pg = br.contexts[0].pages[0]
        await pg.goto("chrome://version", timeout=15000)
        txt = await pg.inner_text("body")
        print(txt[:300])
    await b.stop()

asyncio.run(main())
