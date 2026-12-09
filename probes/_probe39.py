"""Probe 39: what does a WORKER page see on the survey, via in-app nav?"""
from __future__ import annotations

import asyncio
import json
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
        config = json.load(fh)
    batch_id = new_batch_id(prefix="PROBE39")
    p = generate_profile(scenario="default")
    p["session_id"] = generate_session_id(batch_id, 1)
    pid = db.insert_participant(p, session_id=p["session_id"])
    db.insert_session(p["session_id"], batch_id, participant_id=pid)
    session = db.get_session(p["session_id"])

    browser = await BrowserSession(headless=True, timeout_ms=60000).start()
    driver = ThinkificDriver(browser.page, timeout_ms=60000,
                             log=lambda m: print("  LOG:", m, flush=True))
    try:
        print("AUTH:", (await driver.authenticate(p)).ok, flush=True)
        print("ENROL:", (await driver.enrol()).ok, flush=True)
        items = await driver.harvest(reload=False)
        survey = next((i for i in items if i.kind == "survey"), None)
        worker = await driver.fork()
        own = await worker.harvest(reload=True)
        by_url = {i.url: i for i in own}
        mine = by_url.get(survey.url)
        if mine is not None:
            survey.dom_index = mine.dom_index
        print("survey dom_index:", survey.dom_index, flush=True)
        used = await worker.open_item(survey)
        print("open_item used app nav:", used, flush=True)
        await worker.wait_content(timeout=20000)
        await worker.page.wait_for_timeout(4000)
        dump = await worker.page.evaluate("""() => {
            const frames = [];
            return {
              url: location.href,
              textareas: document.querySelectorAll('textarea').length,
              buttons: Array.from(document.querySelectorAll('button')).map(
                  b => ({t: (b.innerText || '').trim().slice(0, 30),
                          vis: !!(b.offsetWidth || b.offsetHeight),
                          dis: !!b.disabled})).slice(0, 12),
              mainHead: ((document.querySelector('main') || document.body)
                  .innerText || '').trim().slice(0, 300),
            };
        }""")
        print("WORKER DUMP:", json.dumps(dump, indent=1)[:1600], flush=True)
        for f in worker.page.frames:
            if f == worker.page.main_frame:
                continue
            try:
                info = {"url": (f.url or "")[:70],
                        "ta": await f.evaluate(
                            "() => document.querySelectorAll('textarea').length"),
                        "btn": await f.evaluate(
                            "() => Array.from(document.querySelectorAll('button'))"
                            ".map(b => (b.innerText||'').trim().slice(0,20))"
                            ".slice(0,6)")}
            except Exception as exc:
                info = {"url": (f.url or "")[:70], "err": str(exc)[:60]}
            print("FRAME:", info, flush=True)
        await worker.page.screenshot(path="_p39_worker.png")
    finally:
        await browser.stop()


if __name__ == "__main__":
    asyncio.run(main())
