"""End-to-end probe: one full participant session through the new stack."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time

# probes live one level below the repo root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database
from data.generator import generate_profile, generate_session_id, new_batch_id
from automation.evidence import EvidenceManager
from automation.workflow import CourseWorkflow


def main() -> None:
    db = Database()
    ev = EvidenceManager(db)
    with open("config/config.json", encoding="utf-8") as fh:
        config = json.load(fh)
    batch_id = new_batch_id(prefix="PROBE27")
    p = generate_profile(scenario="default")
    p["session_id"] = generate_session_id(batch_id, 1)
    pid = db.insert_participant(p, session_id=p["session_id"])
    db.insert_session(p["session_id"], batch_id, participant_id=pid)
    session = db.get_session(p["session_id"])
    print(f"participant: {p['full_name']} <{p['email']}>", flush=True)
    wf = CourseWorkflow(config, db, ev)
    t0 = time.monotonic()
    trace = asyncio.run(wf.run(session, p))
    dt = time.monotonic() - t0
    print("=" * 70, flush=True)
    for t in trace:
        print(f"{t['name']:<20} {t['status']:<8} {str(t['detail'])[:140]}",
              flush=True)
    print("=" * 70, flush=True)
    print(f"ELAPSED {dt:.1f}s", flush=True)
    certs = db.query("SELECT * FROM certificates ORDER BY id DESC LIMIT 3")
    for c in certs:
        print("CERT:", c.get("image_path"), c.get("width"), "x", c.get("height"),
              flush=True)


if __name__ == "__main__":
    main()
