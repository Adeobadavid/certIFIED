"""Probe 35: what is on the survey page, and where does the widget live?"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database
from data.generator import generate_profile, generate_session_id, new_batch_id
from automation.evidence import EvidenceManager
from automation.thinkific import ThinkificDriver
from automation.browser import BrowserSession


async def main() -> None:
    db = Database()
    ev = EvidenceManager(db)
    with open("config/config.json", encoding="utf-8") as fh:
        config = json_load = __import__("json").load(fh)
    batch_id = new_batch_id(prefix="PROBE35")
    p = generate_profile(scenario="default")
    p["session_id"] = generate_session_id(batch_id, 1)
    pid = db.insert_participant(p, session_id=p["session_id"])
    db.insert_session(p["session_id"], batch_id, participant_id=pid)
    session = db.get_session(p["session_id"])

    timeout_ms = int(config["course"].get("navigation_timeout_ms", 60000))
    browser = BrowserSession(headless=True, timeout_ms=timeout_ms)
    await browser.start()
    driver = ThinkificDriver(browser.page, timeout_ms=timeout_ms,
                             log=lambda m: print("  LOG:", m, flush=True))
    try:
        print("AUTH:", (await driver.authenticate(p)).ok, flush=True)
        print("ENROL:", (await driver.enrol()).ok, flush=True)
        items = await driver.harvest(reload=False)
        survey = next((i for i in items if i.kind == "survey"), None)
        print("SURVEY ITEM:", survey.ident, survey.url if survey else None,
              flush=True)
        if not survey:
            return
        video = next((i for i in items if i.ident == "74933590"), None)
        if video:
            out = await driver.complete_item(video, p)
            print("VIDEO:", out.ok, out.detail, flush=True)
        await driver.goto(survey.url)
        await driver.wait_content(timeout=20000)
        await driver.page.wait_for_timeout(4000)
        dump = await driver.page.evaluate("""() => {
            const q = (sel, root) => Array.from(
                (root || document).querySelectorAll(sel)).length;
            const main = document.querySelector('main')
                        || document.body;
            return {
              url: location.href,
              mainText: (main.innerText || '').trim().slice(0, 500),
              radios: q('[role="radio"]'),
              radiosInFrames: 0,
              textareas: q('textarea'),
              inputs: q('input'),
              buttons: Array.from(main.querySelectorAll('button'))
                  .map(b => (b.innerText || '').trim()).filter(Boolean).slice(0, 10),
              bodyHead: (document.body.innerText || '').trim().slice(0, 200),
            };
        }""")
        print("DUMP:", dump, flush=True)
        for f in driver.page.frames:
            if f == driver.page.main_frame:
                continue
            info = {"url": (f.url or "")[:80]}
            try:
                info["radios"] = await f.evaluate(
                    "() => document.querySelectorAll('[role=radio]').length")
                info["textareas"] = await f.evaluate(
                    "() => document.querySelectorAll('textarea').length")
                info["text"] = (await f.evaluate(
                    "() => (document.body.innerText || '')"))[:200]
            except Exception as exc:
                info["err"] = str(exc)[:80]
            print("FRAME:", info, flush=True)
        await driver.page.screenshot(path="_p35_survey.png")
    finally:
        await browser.stop()


if __name__ == "__main__":
    asyncio.run(main())
