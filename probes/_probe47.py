"""Probe 47: dump the Get-to-know-you survey page's real DOM -
every input/textarea/select/button with type, name, placeholder,
value, visibility - to find why the phone fill doesn't advance."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DUMP_JS = """
() => {
  const rows = [];
  for (const el of document.querySelectorAll(
        'input, textarea, select, button, [role="radio"]')) {
    rows.push({
      tag: el.tagName,
      type: el.getAttribute('type') || '',
      name: el.getAttribute('name') || '',
      placeholder: el.getAttribute('placeholder') || '',
      value: (el.value || '').slice(0, 40),
      visible: el.offsetParent !== null,
      disabled: !!el.disabled,
      text: (el.innerText || '').trim().slice(0, 40),
      cls: (el.className || '').toString().slice(0, 60),
      role: el.getAttribute('role') || '',
      aria: el.getAttribute('aria-checked') || '',
    });
  }
  return rows;
}
"""


async def main():
    from automation.browser import BrowserSession
    from automation.thinkific import ThinkificDriver, SIGN_IN

    browser = BrowserSession(headless=False,
                             timeout_ms=60000, user_data_dir=None,
                             assist_extension=False, cloak=True,
                             engine="seleniumbase", block_assets=False)
    await browser.start()
    driver = ThinkificDriver(browser.page, timeout_ms=60000,
                             solve_captcha=browser.solve_captcha)
    await driver.goto(SIGN_IN)
    # any account from the DB can be used; use the most recent participant
    from data.database import Database
    db = Database()
    p = db.query("SELECT * FROM participants ORDER BY id DESC LIMIT 1")[0]
    out = await driver.sign_in(p)
    print("SIGN IN:", out.ok, out.detail[:120], flush=True)
    await driver.goto(
        "https://course.msmehub.org/courses/take/YEP/surveys/"
        "72130357-get-to-know-you")
    await driver.wait_content(timeout=15000)
    for i, frame in enumerate([driver.page.main_frame,
                               *driver.page.frames[1:]]):
        rows = await frame.evaluate(DUMP_JS)
        interesting = [r for r in rows if r["visible"]
                       and (r["tag"] in ("INPUT", "TEXTAREA", "SELECT")
                            or r["text"] or r["role"] == "radio")]
        if interesting:
            print(f"--- frame {i} {frame.url[:80]} ---", flush=True)
            for r in interesting[:25]:
                print(r, flush=True)
    await browser.stop()


if __name__ == "__main__":
    asyncio.run(main())
