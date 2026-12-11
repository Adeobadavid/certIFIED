"""Workflow intelligence: baseline capture, stage comparison, diagnostics."""
from __future__ import annotations

import json
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE_PATH = os.path.join(BASE_DIR, "workflows", "baseline.json")

# Canonical stage order for the course workflow.
CANONICAL_STAGES = [
    "register_or_login",
    "enter_course",
    "complete_lessons",
    "assessments",
    "surveys",
    "certificate",
    "finalize",
]


def save_baseline_file(stages: list[dict], notes: str = "") -> str:
    os.makedirs(os.path.dirname(BASELINE_PATH), exist_ok=True)
    payload = {"stages": stages, "notes": notes}
    with open(BASELINE_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)
    return BASELINE_PATH


def load_baseline_file() -> dict | None:
    if not os.path.exists(BASELINE_PATH):
        return None
    with open(BASELINE_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def compare(trace: list[dict], baseline: list[dict] | None) -> dict:
    """Compare an execution trace against the saved baseline.

    Returns a diagnostic report with missing elements, failed steps and
    unexpected page changes, plus actionable suggestions.
    """
    report = {
        "expected_stages": [s["name"] for s in (baseline or [])] or CANONICAL_STAGES,
        "actual_stages": [s["name"] for s in trace],
        "missing": [],
        "failed": [],
        "unexpected": [],
        "url_changes": [],
        "suggestions": [],
    }
    expected = {s["name"] for s in (baseline or [])} or set(CANONICAL_STAGES)
    actual = {s["name"] for s in trace}
    report["missing"] = sorted(expected - actual)
    report["failed"] = [s["name"] for s in trace if s.get("status") == "failed"]
    report["unexpected"] = sorted(actual - expected)
    prev_url = None
    for s in trace:
        url = s.get("url")
        if url and prev_url and url != prev_url:
            report["url_changes"].append({"from": prev_url, "to": url,
                                          "at_stage": s["name"]})
        if url:
            prev_url = url
    for name in report["missing"]:
        report["suggestions"].append(
            f"Stage '{name}' never ran — check navigation/selectors in config.")
    for name in report["failed"]:
        report["suggestions"].append(
            f"Stage '{name}' failed — inspect the diagnostic screenshot and "
            f"the error row for this session.")
    return report


def diagnose(trace: list[dict], baseline: list[dict] | None,
             db=None, name: str = "course") -> dict:
    """Full diagnosis used after every session.

    - First successful execution saves its structure as the baseline.
    - Later runs are compared against it.
    - A local heuristic stands in for an optional local AI model, which can
      be plugged in later via `ai_assist`.
    """
    stored = baseline
    if not stored and db:
        row = db.load_baseline(name)
        stored = (row or {}).get("stages")
    if not stored:
        stored = (load_baseline_file() or {}).get("stages")
    # Only a fully successful run (finalize ok) defines the baseline;
    # re-save when the stored baseline came from an incomplete run or
    # from a different stage structure (workflow refactor).
    succeeded = any(s.get("name") == "finalize" and s.get("status") == "ok"
                    for s in trace)
    stored_complete = bool(stored) and any(
        s.get("name") == "finalize" and s.get("status") == "ok"
        for s in stored)
    stored_names = {s.get("name") for s in (stored or [])}
    actual_names = {s.get("name") for s in trace}
    if succeeded and (not stored_complete or stored_names != actual_names):
        save_baseline_file(trace, notes="Auto-saved from latest successful run")
        if db:
            db.save_baseline(name, trace,
                             "Auto-saved from latest successful run")
        stored = trace
    report = compare(trace, stored)
    report["baseline_saved_now"] = succeeded and (
        not stored_complete or stored_names != actual_names)
    return report


def learn_from_trace(trace: list[dict], db, flow: str) -> str:
    """Remember stage outcomes locally and surface the strongest recurring failure."""
    terminal = {stage["name"]: stage for stage in trace}
    outcomes = {name: stage["status"] for name, stage in terminal.items()}
    history = db.record_workflow_outcomes(flow, outcomes)
    network_errors = (
        "ERR_INTERNET_DISCONNECTED", "ERR_NETWORK_CHANGED",
        "ERR_CONNECTION_RESET", "ERR_NAME_NOT_RESOLVED",
    )
    notes = []
    for name, stage in terminal.items():
        if stage["status"] == "failed":
            detail = str(stage.get("detail") or "").upper()
            code = next((code for code in network_errors if code in detail), None)
            if code:
                notes.append(f"The browser reported {code} during {name}.")
    repeated = [
        row for row in history
        if outcomes.get(row["stage"]) == "failed" and row["failures"] >= 2
    ]
    if not repeated:
        return " ".join(notes)
    priority = max(repeated, key=lambda row: (
        row["consecutive_failures"], row["failures"] / row["runs"], row["failures"]
    ))
    stage = priority["stage"]
    notes.append(
        f"Review {stage} first. It failed in {priority['failures']} of "
        f"{priority['runs']} observed runs in {flow} mode. "
        f"Current failure streak is {priority['consecutive_failures']}."
    )
    return " ".join(notes)


def ai_assist(report: dict, brain_cfg: dict | None = None) -> str:
    """Plain-language diagnosis: local LLM brain first, heuristic fallback.

    The brain (automation.brain, Ollama on localhost) understands the
    course domain - onboarding, prerequisite gating, the certificate
    button that only appears after everything is complete - and
    explains traces in one short paragraph. Without Ollama the
    heuristic below still ships a useful note.
    """
    cfg = brain_cfg if brain_cfg is not None else {}
    if cfg.get("enabled", True):
        try:
            from automation import brain
            route = brain.resolve(cfg)
            if route:
                prompt = ("Session trace:\n"
                          + json.dumps(report, default=str)[:2400])
                answer = brain.ask(prompt, url=route["url"],
                                   model=route["model"],
                                   api_key=route["api_key"],
                                   openai_style=route["openai_style"])
                if answer:
                    return "Brain: " + answer
        except Exception:
            pass
    parts = []
    if report["failed"]:
        parts.append("Failed steps: " + ", ".join(report["failed"]) + ".")
    if report["missing"]:
        parts.append("Missing stages: " + ", ".join(report["missing"]) + ".")
    if report["unexpected"]:
        parts.append("Unexpected stages observed: "
                    + ", ".join(report["unexpected"]) + ".")
    if report["url_changes"]:
        last = report["url_changes"][-1]
        parts.append(f"Unexpected page change at '{last['at_stage']}': "
                     f"{last['from']} -> {last['to']}.")
    if not parts:
        parts.append("Workflow matched the baseline; no anomalies detected.")
    return " ".join(parts)
