import asyncio, os, sys
sys.path.insert(0, ".")
from playwright.async_api import async_playwright
EXT = os.path.join(os.path.abspath("tools"), "turnstile-assist")
ARGS = ["--disable-blink-features=AutomationControlled",
        f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"]
async def main():
    async with async_playwright() as pw:
        for headless in (False, True):
            try:
                b = await pw.chromium.launch(headless=headless, args=ARGS)
                p = await (await b.new_context()).new_page()
                await p.goto("https://course.msmehub.org/users/sign_up",
                            wait_until="domcontentloaded", timeout=60000)
                await p.wait_for_timeout(8000)
                form = await p.locator("[name='user[first_name]']").count()
                print(f"headless={headless}: OK form={form}", flush=True)
                await b.close()
            except Exception as exc:
                print(f"headless={headless}: CRASH {str(exc)[:120]}",
                      flush=True)
asyncio.run(main())
