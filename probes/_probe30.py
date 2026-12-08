"""Probe 30: verbose chapter-1 completion trace (videos + survey)."""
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
    batch_id = new_batch_id(prefix="PROBE30")
    p = generate_profile(scenario="default")
    p["session_id"] = generate_session_id(batch_id, 1)
    pid = db.insert_participant(p, session_id=p["session_id"])
    db.insert_session(p["session_id"], batch_id, participant_id=pid)
    session = db.get_session(p["session_id"])

    timeout_ms = int(config["course"].get("navigation_timeout_ms", 60000))
    browser = BrowserSession(headless=True, timeout_ms=timeout_ms)
    await browser.start()
    driver = ThinkificDriver(browser.page, timeout_ms=timeout_ms,
                             log=lambda m: print("  LOG:", m, flush=True),
                             assessment_option="B")
    try:
        auth = await driver.authenticate(p)
        print("AUTH:", auth.ok, auth.detail, flush=True)
        enrol = await driver.enrol()
        print("ENROL:", enrol.ok, enrol.detail, flush=True)
        items = await driver.harvest(reload=False)
        print(f"ITEMS: {len(items)}", flush=True)
        for it in items[:4]:
            print(f"  [{it.index}] kind={it.kind} ident={it.ident} "
                  f"chapter={it.chapter[:40]!r} title={it.title[:60]!r} "
                  f"dom={it.dom_index}", flush=True)
        ch1 = [it for it in items
               if it.chapter == (items[0].chapter if items else "")][:3]
        for it in ch1:
            print(f"\n=== ITEM {it.index}: {it.title[:70]!r} "
                  f"({it.kind}) ===", flush=True)
            out = await driver.complete_item(it, p)
            print(f"    OUTCOME: ok={out.ok} detail={out.detail[:200]}",
                  flush=True)
            print(f"    data={json.dumps(out.data, default=str)[:300]}",
                  flush=True)
            body = await driver.body_text()
            print(f"    body[:220]={body[:220]!r}", flush=True)
            frames = [(f.url or "")[:90] for f in driver.page.frames]
            print(f"    frames={frames}", flush=True)
    finally:
        await browser.stop()


if __name__ == "__main__":
    asyncio.run(main())
