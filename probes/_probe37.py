"""Probe 37: engine-shaped batch - one browser, two sessions, timed."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database
from data.generator import generate_profile, generate_session_id, new_batch_id
from automation.evidence import EvidenceManager
from automation.workflow import CourseWorkflow
from automation.browser import BrowserSession


async def main() -> None:
    db = Database()
    ev = EvidenceManager(db)
    with open("config/config.json", encoding="utf-8") as fh:
        config = json.load(fh)
    batch_id = new_batch_id(prefix="PROBE37")
    browser = await BrowserSession(headless=True,
                                   timeout_ms=60000).start()
    try:
        for seq in (1, 2):
            p = generate_profile(scenario="default")
            sid = generate_session_id(batch_id, seq)
            p["session_id"] = sid
            pid = db.insert_participant(p, session_id=sid)
            db.insert_session(sid, batch_id, participant_id=pid)
            session = db.get_session(sid)
            wf = CourseWorkflow(config, db, ev)
            t0 = time.monotonic()
            trace = await wf.run(session, p, browser=browser)
            dt = time.monotonic() - t0
            print(f"== SESSION {seq} {p['full_name']}: {dt:.1f}s",
                  flush=True)
            for t in trace:
                print(f"   {t['name']:<18} {t['status']:<8} "
                      f"{str(t['detail'])[:110]}", flush=True)
            cert = [t for t in trace if t["name"] == "certificate"]
            if cert and cert[0]["status"] == "ok":
                print("   cert observations:",
                      json.dumps(cert[0]["observations"], default=str)[:200],
                      flush=True)
    finally:
        await browser.stop()


if __name__ == "__main__":
    asyncio.run(main())
