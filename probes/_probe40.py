"""Probe 40: sniff the site's internal endpoints during one full item pass.

Registers, enrols, then completes a video and a survey while recording
every network request - the completion POSTs are the endpoints a local
custom API can replay in bulk.
"""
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

RECORDED: list[dict] = []


async def main() -> None:
    db = Database()
    ev = EvidenceManager(db)
    with open("config/config.json", encoding="utf-8") as fh:
        config = json.load(fh)
    batch_id = new_batch_id(prefix="PROBE40")
    p = generate_profile(scenario="default")
    p["session_id"] = generate_session_id(batch_id, 1)
    pid = db.insert_participant(p, session_id=p["session_id"])
    db.insert_session(p["session_id"], batch_id, participant_id=pid)
    session = db.get_session(p["session_id"])

    browser = await BrowserSession(headless=True, timeout_ms=60000).start()
    driver = ThinkificDriver(browser.page, timeout_ms=60000,
                             log=lambda m: print("  LOG:", m, flush=True))
    page = driver.page
    page.on("request", lambda r: RECORDED.append(
        {"m": r.method, "u": r.url, "p": (r.post_data or "")[:220]}))
    try:
        print("AUTH:", (await driver.authenticate(p)).ok, flush=True)
        print("ENROL:", (await driver.enrol()).ok, flush=True)
        items = await driver.harvest(reload=False)
        video = next((i for i in items if i.ident == "74933590"), None)
        survey = next((i for i in items if i.kind == "survey"), None)
        RECORDED.clear()
        if video:
            out = await driver.complete_item(video, p)
            print("VIDEO:", out.ok, out.detail, flush=True)
        await asyncio.sleep(1)
        video_reqs = list(RECORDED)
        RECORDED.clear()
        if survey:
            out = await driver.complete_item(survey, p)
            print("SURVEY:", out.ok, out.detail, flush=True)
        await asyncio.sleep(1)
        print("\n--- VIDEO REQUESTS ---", flush=True)
        for r in video_reqs:
            if "msmehub" in r["u"] and not any(
                    s in r["u"] for s in (".css", ".js", ".png", ".woff",
                                          ".svg", ".ico")):
                print(f"  {r['m']} {r['u'][:110]}", flush=True)
                if r["p"]:
                    print(f"      payload: {r['p'][:160]}", flush=True)
        print("\n--- SURVEY REQUESTS ---", flush=True)
        for r in RECORDED:
            if "msmehub" in r["u"] and not any(
                    s in r["u"] for s in (".css", ".js", ".png", ".woff",
                                          ".svg", ".ico")):
                print(f"  {r['m']} {r['u'][:110]}", flush=True)
                if r["p"]:
                    print(f"      payload: {r['p'][:160]}", flush=True)
    finally:
        await browser.stop()


if __name__ == "__main__":
    asyncio.run(main())
