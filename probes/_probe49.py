"""Probe 49: dump the failing lesson page - buttons, video/iframe state -
and test whether playing the embed to the end marks it complete."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from automation.browser import BrowserSession
from data.database import Database

LESSON = ("https://course.msmehub.org/courses/take/YEP/lessons/"
          "78770541-defining-adaptability-and-resilience")

DUMP = """() => {
  const out = {url: location.href, buttons: [], videos: 0,
               iframes: [], body: ''};
  document.querySelectorAll('button, a[role="button"], input[type="submit"]')
    .forEach(b => out.buttons.push({
      t: (b.innerText || b.value || '').trim().slice(0, 40),
      dis: !!b.disabled}));
  out.videos = document.querySelectorAll('video').length;
  document.querySelectorAll('iframe').forEach(f =>
    out.iframes.push((f.src || '').slice(0, 90)));
  out.body = (document.body.innerText || '').slice(0, 400);
  return out;
}"""


async def main() -> None:
    db = Database()
    s = db.query("SELECT participant_id FROM sessions"
                 " WHERE session_id LIKE '%B173DA'")[0]
    p = db.query("SELECT * FROM participants WHERE id = ?",
                 (s["participant_id"],))[0]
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
    from automation.thinkific import ThinkificDriver
    drv = ThinkificDriver(page, log=print, db=db)
    await drv.goto(LESSON)
    await page.wait_for_timeout(10000)
    st = await page.evaluate(DUMP)
    print("URL:", st["url"])
    print("videos:", st["videos"], "iframes:", st["iframes"])
    print("buttons:", st["buttons"])
    print("body:", st["body"].replace("\n", " | ")[:300])
    # frames scan
    for f in page.frames:
        try:
            v = await f.evaluate("() => { const x = document.querySelector('video');"
                                 " return x ? {d: x.duration, r: x.paused} : null; }")
            if v:
                print("FRAME", f.url[:70], v)
        except Exception:
            pass
    await bs.stop()


asyncio.run(main())
