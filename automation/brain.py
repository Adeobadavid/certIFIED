"""The local LLM brain: a real understanding layer over session traces.

Runs on Ollama (localhost, free, no cloud). When Ollama is unavailable
everything falls back to the heuristic analyzer, so the app never needs
the brain to function - it just thinks better with it.
"""
from __future__ import annotations

import json
import urllib.request

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "huihui-coding:latest"

SYSTEM = """You are the brain of CertIFIED, a local automation that walks
Nigerian participants through the Thinkific course "The Youth Empowered
Programme" at course.msmehub.org. Domain facts you must respect:
- A participant registers an account, then enrols into the free course.
  The certificate is NOT immediate: you are onboarded into the course and
  must FINISH it first.
- The course has 66 items across 14 chapters. Chapters are
  prerequisite-gated: chapter N opens only when chapter N-1 is complete.
- Item types: videos (fast-forwarded to the end so the platform
  auto-completes them), quizzes (pick the configured option letter,
  then Confirm), surveys (one question at a time; every question needs
  an answer AND a Confirm click), PDFs and text pages (pass-through:
  clicking mark-complete if a control exists, otherwise viewing is
  enough - never a hard failure).
- The button "GET YOUR CERTIFICATE" appears in the left panel ONLY
  after every item is marked complete; afterwards the certificate page
  is opened and snapshotted (the PDF itself is never downloaded).
- Cloudflare guards the site in time-waves: during a bad wave the
  sign-up form does not render and every attempt fails; the batch then
  requeues failed sessions with a cooldown instead of losing work.

Given a session trace (stage names, statuses, details), answer in at
most 3 sentences: what happened, why (using the facts above), and the
single most valuable next action."""


NVIDIA_URL = "https://integrate.api.nvidia.com/v1"
NVIDIA_MODEL = "meta/llama-3.1-8b-instruct"


def _key(cfg: dict) -> str:
    import os
    return str(cfg.get("api_key")
               or os.environ.get("NVIDIA_API_KEY")
               or os.environ.get("NIM_API_KEY") or "")


def ask(prompt: str, url: str = DEFAULT_URL, model: str = DEFAULT_MODEL,
        timeout: int = 90, api_key: str = "",
        openai_style: bool = False) -> str:
    """One chat completion; raises when the provider is unreachable.

    openai_style=True speaks the OpenAI-compatible protocol served by
    NVIDIA's free inference endpoints (build.nvidia.com); otherwise the
    local Ollama protocol is used.
    """
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": prompt}]
    if openai_style:
        payload = json.dumps({"model": model, "stream": False,
                              "messages": messages}).encode("utf-8")
        headers = {"Content-Type": "application/json",
                   "Authorization": f"Bearer {api_key}"}
        req = urllib.request.Request(url.rstrip("/") + "/chat/completions",
                                     data=payload, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        return ((choices[0].get("message") or {}).get("content") or "").strip()
    payload = json.dumps({"model": model, "stream": False,
                          "messages": messages}).encode("utf-8")
    req = urllib.request.Request(url + "/api/chat", data=payload,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return ((data.get("message") or {}).get("content") or "").strip()


def resolve(cfg: dict | None) -> dict:
    """Pick the brain route: NVIDIA free endpoint when a key exists,
    otherwise local Ollama, otherwise disabled."""
    cfg = dict(cfg or {})
    key = _key(cfg)
    if key:
        return {"openai_style": True,
                "url": cfg.get("url", NVIDIA_URL),
                "model": cfg.get("model", NVIDIA_MODEL),
                "api_key": key}
    # no NVIDIA key: fall back to local Ollama when it is running
    f_url = cfg.get("fallback_url", DEFAULT_URL)
    f_model = cfg.get("fallback_model", DEFAULT_MODEL)
    if available(f_url):
        return {"openai_style": False, "url": f_url, "model": f_model,
                "api_key": ""}
    return {}


def available(url: str = DEFAULT_URL) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/tags", timeout=5) as resp:
            return resp.status == 200
    except Exception:
        return False
