"""Probe 48: dump the 'Let's hear from you' survey widget DOM - radios,
buttons, disabled states, frames - then simulate one answer+confirm."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from automation.browser import BrowserSession
from data.database import Database

SURVEY = ("https://course.msmehub.org/courses/take/YEP/surveys/"
          "72020029-let-s-hear-from-you")

DUMP = """() => {
  const out = { url: location.href, frames: [], radios: [], buttons: [] };
  const scan = (doc, tag) => {
    doc.querySelectorAll('[role="radio"], input[type="radio"]').forEach(
      (el, i) => out.radios.push({
        where: tag, i, tag: el.tagName,
        role: el.getAttribute('role'),
        checked: el.getAttribute('aria-checked'),
        cls: (el.className || '').toString().slice(0, 80),
        text: (el.innerText || el.value || '').trim().slice(0, 40) }));
    doc.querySelectorAll('button').forEach((b) => out.buttons.push({
      where: tag, t: (b.innerText || '').trim().slice(0, 30),
      dis: !!b.disabled }));
  };
  scan(document, 'main');
  return out;
}"""


async def main() -> None:
    db = Database()
    p = db.query("SELECT * FROM participants WHERE email = ?",
                 ("kabir.odhiambo@yahoo.com",))[0]
    print("USING", p["email"])
    bs = BrowserSession(headless=False, engine="seleniumbase")
    await bs.start()
    page = bs.page
    await page.goto("https://course.msmehub.org/users/sign_in",
                    wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_selector("[name='user[email]']", timeout=30000)
    await page.type("[name='user[email]']", p["email"], delay=20)
    await page.type("[name='user[password]']", p["password"], delay=20)
    import re as _re
    btn = page.locator("button").filter(
        has_text=_re.compile("sign in|log in", _re.I)).first
    await btn.click(timeout=8000)
    await page.wait_for_timeout(4000)
    print("after login url:", page.url)
    from automation.thinkific import ThinkificDriver
    drv = ThinkificDriver(page, log=print, db=db)
    await drv.goto(SURVEY)
    await page.wait_for_timeout(6000)
    print("frames:", [(f.url or "")[:80] for f in page.frames])
    st = await page.evaluate(DUMP)
    print("radios:", st["radios"])
    print("buttons:", st["buttons"])
    # click first radio, then confirm
    clicked = await page.evaluate("""() => {
        const els = Array.from(document.querySelectorAll(
            '[role="radio"], input[type="radio"]'));
        if (!els.length) return 'none';
        els[0].click();
        return 'clicked ' + els[0].tagName;
    }""")
    print("radio click:", clicked)
    await page.wait_for_timeout(1500)
    st2 = await page.evaluate(DUMP)
    print("radios after click:", st2["radios"])
    print("buttons after click:", st2["buttons"])
    conf = await page.evaluate("""() => {
        const b = Array.from(document.querySelectorAll('button')).find(
            x => /confirm/i.test(x.innerText || ''));
        if (!b) return 'no confirm';
        if (b.disabled) return 'confirm disabled';
        b.click(); return 'confirm clicked';
    }""")
    print("confirm:", conf)
    await page.wait_for_timeout(2500)
    st3 = await page.evaluate(DUMP)
    print("url after confirm:", st3["url"])
    print("radios after confirm:", st3["radios"][:6])
    print("buttons after confirm:", st3["buttons"])
    body = await page.evaluate("() => (document.body.innerText||'').slice(0,400)")
    print("body:", body.replace("\n", " | ")[:400])
    await bs.stop()


asyncio.run(main())
