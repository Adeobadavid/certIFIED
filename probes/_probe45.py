"""Probe 45: drive one real account to the first quiz and dump every
question's DOM state + button states after CONFIRM, so the quiz loop
can be matched to reality. Uses an existing participant's credentials."""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from automation.browser import BrowserSession
from data.database import Database

QUIZ = "https://course.msmehub.org/courses/take/YEP/quizzes/71890162-lesson-assessment"

DUMP = """() => {
  const root = document.querySelector('.course-player__content') || document;
  return {
    url: location.href,
    counter: (document.querySelector('.course-player__proctor-progress')
              || {}).innerText || '',
    prompt: (document.querySelector('.course-player__quiz__prompt')
             || {}).innerText || '',
    radios: Array.from(document.querySelectorAll('[role="radio"]')).map(
      (el, i) => ({ i, checked: el.getAttribute('aria-checked'),
                    cls: el.className.slice(0, 90),
                    text: (el.innerText || '').trim().slice(0, 60) })),
    buttons: Array.from(root.querySelectorAll('button')).map(
      (b) => ({ t: (b.innerText || '').trim(), dis: !!b.disabled })),
    body_head: (document.body.innerText || '').slice(0, 300),
  };
}"""


async def main() -> None:
    db = Database()
    rows = db.query(
        "SELECT * FROM participants WHERE session_id IS NOT NULL "
        "ORDER BY rowid DESC LIMIT 5")
    p = rows[0]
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
    # the sign-in may land on a Cloudflare interstitial or the login may
    # need a retry; wait for a real page then drive via the driver's own
    # goto so challenge handling applies
    from automation.thinkific import ThinkificDriver
    drv = ThinkificDriver(page, log=print, db=db)
    await drv.goto(QUIZ)
    for step in range(8):
        await page.wait_for_timeout(1500)
        st = await page.evaluate(DUMP)
        print(f"--- step {step} url={st['url']}")
        print("  counter:", st["counter"])
        print("  prompt:", st["prompt"][:90])
        print("  radios:", [(r["i"], r["checked"], r["text"][:30])
                            for r in st["radios"]])
        print("  buttons:", [(b["t"][:20], b["dis"]) for b in st["buttons"]])
        if not st["radios"]:
            break
        # click option B (idx 1) via DOM
        await page.evaluate(
            "() => { const e = document.querySelectorAll("
            "'[role=\"radio\"]')[1]; if (e) e.click(); }")
        await page.wait_for_timeout(400)
        st2 = await page.evaluate(DUMP)
        print("  after click B checked:",
              [r["checked"] for r in st2["radios"]])
        # click confirm via DOM
        clicked = await page.evaluate("""() => {
            const b = Array.from(document.querySelectorAll('button'))
              .find(x => /confirm/i.test((x.innerText || '')));
            if (b) { b.click(); return !b.disabled; } return false;
        }""")
        print("  confirm clicked:", clicked)
    await page.screenshot(path="_p45_quiz.png")
    await bs.stop()


if __name__ == "__main__":
    asyncio.run(main())
