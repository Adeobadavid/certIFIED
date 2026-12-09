import asyncio, os, sys
sys.path.insert(0, ".")
from playwright.async_api import async_playwright
EXT = os.path.join(os.path.abspath("tools"), "turnstile-assist")
BASE = ["--disable-blink-features=AutomationControlled"]
async def run(label, args, headless):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(headless=headless, args=args)
        p = await (await b.new_context()).new_page()
        await p.goto("https://course.msmehub.org/users/sign_up",
                    wait_until="domcontentloaded", timeout=60000)
        form = 0
        for i in range(4):
            await p.wait_for_timeout(5000)
            form = await p.locator("[name='user[first_name]']").count()
            if form:
                break
        print(f"{label}: form={form} t={5 * (i + 1)}s", flush=True)
        await b.close()
async def main():
    await run("NO-EXT headless", BASE, True)
    await run("NO-EXT headed  ", BASE, False)
    await run("EXT   headless  ", BASE + [f"--disable-extensions-except={EXT}",
                    f"--load-extension={EXT}"], True)
asyncio.run(main())
