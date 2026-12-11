"""Session diagnostics & learning layer for CertIFIED.

Answers four operator questions after a run:
  1. Where did the session get to?      -> last_confirmed_stage
  2. What happened there?               -> first_unresolved_failure + evidence
  3. Has this happened before?          -> comparable-run statistics
  4. What is the most useful next check? -> next_check

Evidence discipline:
  - Every observation gets a short reference (E1, E2, ...) the diagnosis
    can cite.
  - "unknown" stays available: a missing video duration establishes only
    that the player did not report usable metadata - not a network outage.
  - A module is "unexpected" only when the trace records which transition
    was expected.
  - Manual certificate handoff = waiting state. Stop = operator action.
"""
from __future__ import annotations

import hashlib
import json
import re

NETWORK_CODES = (
    "ERR_INTERNET_DISCONNECTED", "ERR_NETWORK_CHANGED",
    "ERR_CONNECTION_RESET", "ERR_NAME_NOT_RESOLVED",
    "ERR_ADDRESS_UNREACHABLE", "ERR_ABORTED", "ERR_TIMED_OUT",
)
BROWSER_CODES = ("Target page, context or browser has been closed",
                 "TargetClosedError", "browser lost", "CDP browser disconnected")
CF_MARKERS = ("sign-up form never rendered", "security verification",
              "verify you are human", "just a moment", "cloudflare")
PLAYER_MARKERS = ("video metadata unavailable", "video did not report",
                  "no-duration", "no-video")

WAITING_STAGES = {"handover", "awaiting_certificate"}
STOP_MARKERS = ("stopped", "stop requested", "operator")


def trace_hash(trace) -> str:
    return hashlib.sha256(
        json.dumps(trace or [], default=str, sort_keys=True).encode()
    ).hexdigest()[:16]


def categorize(text: str) -> str:
    t = (text or "").lower()
    if any(c.lower() in t for c in NETWORK_CODES):
        return "network"
    if any(c.lower() in t for c in BROWSER_CODES):
        return "browser_lost"
    if any(m in t for m in CF_MARKERS):
        return "cloudflare"
    if any(m in t for m in PLAYER_MARKERS):
        return "player_metadata"
    if "prerequisite" in t:
        return "prerequisite_gate"
    if "quiz" in t:
        return "quiz"
    if "survey" in t:
        return "survey"
    if "certificate" in t:
        return "certificate"
    if "sign-up" in t or "sign in" in t or "register" in t:
        return "onboarding"
    return "unknown"


def _err_codes(texts) -> list[str]:
    codes = []
    for t in texts:
        for c in NETWORK_CODES + BROWSER_CODES:
            if c.lower() in (t or "").lower() and c not in codes:
                codes.append(c)
    return codes


def build_evidence(session: dict, logs: list[dict], errors: list[dict]) -> dict:
    """Derive a compact, citable evidence record from one session run."""
    sid = session.get("session_id")
    try:
        trace = json.loads(session.get("stage_trace") or "[]")
    except (ValueError, TypeError):
        trace = []
    logs = [l for l in (logs or []) if l.get("session_id") == sid]
    errors = [e for e in (errors or []) if e.get("session_id") == sid]

    evidence: list[dict] = []

    def ref(category, stage, detail, source="trace"):
        evidence.append({"ref": f"E{len(evidence) + 1}", "category": category,
                         "stage": stage or "—", "detail": detail[:160],
                         "source": source})
        return evidence[-1]["ref"]

    # stage walk -------------------------------------------------------
    last_ok = None
    first_fail = None
    recovered = False
    for i, st in enumerate(trace):
        if not isinstance(st, dict):
            continue
        if st.get("status") == "ok" and st.get("name") != "finalize":
            last_ok = st
        if st.get("status") == "failed" and first_fail is None:
            first_fail = st
            ref(categorize(st.get("detail", "")), st.get("name"),
                st.get("detail", "") or "failed", "trace")
        elif st.get("status") == "failed":
            # a later ok for the same stage = observed recovery
            later = [x for x in trace[i + 1:]
                     if isinstance(x, dict) and x.get("name") == st.get("name")
                     and x.get("status") == "ok"]
            if later:
                recovered = True
                ref("recovered", st.get("name"),
                    f"stage later recorded ok after failing "
                    f"({len(later)} confirmation(s))", "trace")
    if last_ok:
        ref("stage_ok", last_ok.get("name"),
            f"last confirmed stage: {last_ok.get('name')} "
            f"({str(last_ok.get('detail') or 'ok')[:80]})", "trace")

    # end state ----------------------------------------------------------
    status = session.get("status")
    end_state = "ended"
    if any(isinstance(st, dict) and st.get("name") in WAITING_STAGES
           for st in trace) or (status == "running"):
        end_state = "waiting_participant"
        ref("waiting", "certificate",
            "manual certificate handoff / awaiting_certificate is a waiting "
            "state, not a failure", "trace")
    if status == "pending" or (status == "failed"
                               and any("stop" in str(st.get("detail", "")).lower()
                                       for st in trace if isinstance(st, dict))):
        end_state = "stopped_or_requeued"
        ref("operator", "engine", "Stop / requeue is an operator action", "trace")

    # counts with denominators -------------------------------------------
    item_fails = [l for l in logs if "item " in (l.get("message") or "")
                  and "FAIL" in (l.get("message") or "")]
    if item_fails:
        cats: dict[str, int] = {}
        for l in item_fails:
            cats[categorize(l["message"])] = cats.get(categorize(l["message"]), 0) + 1
        for cat, n in sorted(cats.items(), key=lambda kv: -kv[1]):
            ref(cat, "complete_lessons",
                f"{n} lesson/item failure(s) in this session "
                f"(one affected session, {n} item failures)", "logs")

    # error codes ----------------------------------------------------------
    codes = _err_codes([l.get("message", "") for l in logs]
                       + [e.get("message", "") for e in errors]
                       + [str(s.get("last_error") or "") for s in [session]])
    for c in codes:
        ref("network" if c in NETWORK_CODES else "browser_lost", "engine",
            f"error code recorded: {c}", "events")

    if not first_fail and status == "completed":
        ref("completed", "finalize", "run completed; certificate captured"
            if session.get("certificate_path") else "run ended ok", "trace")

    return {
        "session_id": sid,
        "mode": session.get("mode") or "automatic",
        "status": status,
        "end_state": end_state,
        "last_confirmed_stage": (last_ok or {}).get("name") or "unknown",
        "first_unresolved_failure": (first_fail or {}).get("name") or "none",
        "failure_category": (categorize((first_fail or {}).get("detail", ""))
                             if first_fail else "none"),
        "retry_recovered": recovered,
        "elapsed_seconds": session.get("duration_seconds"),
        "error_codes": codes,
        "trace_hash": trace_hash(trace),
        "evidence": evidence,
    }


def local_report(ev: dict, stats: dict) -> dict:
    """Deterministic local diagnosis in the same schema the model returns."""
    refs = [e["ref"] for e in ev["evidence"]]
    summary = (f"Reached {ev['last_confirmed_stage']}; "
               f"first unresolved failure: {ev['first_unresolved_failure']}"
               f" ({ev['failure_category']}). End state: {ev['end_state']}.")
    if ev["retry_recovered"]:
        summary += " A later retry confirmed recovery."
    if ev["error_codes"]:
        summary += f" Recorded error codes: {', '.join(ev['error_codes'])}."
    cause = ev["failure_category"]
    if cause == "player_metadata":
        possible = ("Player did not report usable video metadata; the evidence "
                    "cannot distinguish a player-loading failure from an "
                    "observation failure.")
        nxt = ("Open one affected lesson manually in the same signed-in tab "
               "and check whether the video starts and reports a duration.")
    elif cause == "network":
        possible = "Browser-reported network error during the run."
        nxt = "Check connectivity and retry the session in the next window."
    elif cause == "browser_lost":
        possible = "The browser process died mid-session (OS or security tool)."
        nxt = "Check whether the browser process was killed by the OS and requeue."
    elif cause == "cloudflare":
        possible = ("Cloudflare verification wave; the sign-up form never "
                    "rendered.")
        nxt = "Wait for the wave to clear; the 90 s requeue already covers it."
    elif cause == "none":
        possible = "No unresolved failure recorded."
        nxt = "No action needed."
    else:
        possible = f"Failure category '{cause}' at {ev['first_unresolved_failure']}."
        nxt = f"Inspect the {ev['first_unresolved_failure']} stage detail and screenshot."
    unc = "high" if cause in ("player_metadata", "unknown") else "low"
    return {"summary": summary, "evidence_refs": refs,
            "possible_cause": possible, "next_check": nxt, "uncertainty": unc,
            "comparable": stats}


def comparable_stats(db, ev: dict) -> dict:
    """Counts with denominators across comparable finished attempts."""
    return db.comparable_attempt_stats(
        mode=ev.get("mode") or "automatic",
        stage=ev.get("first_unresolved_failure"),
        category=ev.get("failure_category"))
