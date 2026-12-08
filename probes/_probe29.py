import asyncio, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.async_api import async_playwright
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
async def main():
    async with async_playwright() as pw:
        b = await pw.chromium.launch(headless=True,
              args=["--disable-blink-features=AutomationControlled"])
        ctx = await b.new_context(viewport={"width":1366,"height":900},
                                  locale="en-NG", user_agent=UA)
        await ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        p = await ctx.new_page()
        await p.goto("https://course.msmehub.org/users/sign_up",
                     wait_until="domcontentloaded", timeout=60000)
        await p.wait_for_timeout(6000)
        info = await p.evaluate("""() => {
          const out = {inputs: [], buttons: [], forms: 0};
          out.forms = document.querySelectorAll('form').length;
          document.querySelectorAll('input,textarea,select,button').forEach(e => {
            out.inputs.push({tag: e.tagName, id: e.id, name: e.name,
                             type: e.type || '', ph: e.placeholder || '',
                             vis: !!(e.offsetWidth || e.offsetHeight)});
          });
          return out;
        }""")
        import json
        print(json.dumps(info, indent=1)[:3000])
        await b.close()
asyncio.run(main())
