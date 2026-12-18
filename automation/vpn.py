"""Cloudflare-wave relief through egress-IP rotation.

Cloudflare draws its verdict per connection AND weighs the reputation
of the egress IP: a blocked/interstitialled IP keeps failing the same
way no matter how many cookies are re-rolled. Switching the VPN gives
a new egress IP, which draws a brand new verdict - the wave breaks.

Profiles come from config (`vpn.profiles`, each `{name, connect,
disconnect}` as command lists) or are discovered on the machine
(Cloudflare WARP CLI, Windows rasdial connections). With no profile
available the manager degrades to a no-op and the cookie re-rolls stay
the relief valve - nothing else about the automation changes.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request

WARP_CLI_CANDIDATES = (
    r"C:\Program Files\Cloudflare\Cloudflare WARP\warp-cli.exe",
    r"C:\Program Files (x86)\Cloudflare\Cloudflare WARP\warp-cli.exe",
    r"C:\Program Files\WARP\warp-cli.exe",
)


def find_warp_cli() -> str | None:
    """warp-cli ships OUTSIDE PATH on Windows; look where WARP installs."""
    cli = shutil.which("warp-cli")
    if cli:
        return cli
    for cand in WARP_CLI_CANDIDATES:
        if os.path.exists(cand):
            return cand
    return None


class VpnManager:
    """One manager per process: the switched profile persists across
    batches, so a block relieved mid-batch keeps the new IP for every
    later signup in that batch (and the next ones)."""

    def __init__(self, config: dict, log=None):
        cfg = (config or {}).get("vpn") or {}
        self.enabled = bool(cfg.get("enabled", True))
        self.switch_on_block = bool(cfg.get("switch_on_block", True))
        # Prewarm: start sessions on the VPN egress so the signup pages
        # (the most-blocked ones) never meet a flagged raw IP
        self.prewarm = bool(cfg.get("prewarm_on_start", True))
        self.ip_check_url = cfg.get(
            "ip_check_url", "https://api.ipify.org?format=json")
        self._profiles = [dict(p) for p in (cfg.get("profiles") or [])]
        # per-browser egress pool: proxy i gives worker i its own IP
        self.proxy_pool = [str(p) for p in (cfg.get("proxy_pool") or [])]
        self.log = log or (lambda *a, **k: None)
        self.current: str | None = None
        self.switches = 0
        self.ip: str | None = None
        self.last_switch: dict | None = None
        self._discovered: list[dict] | None = None

    # -- probes ---------------------------------------------------------
    def public_ip(self) -> str | None:
        try:
            with urllib.request.urlopen(self.ip_check_url, timeout=8) as fh:
                body = fh.read().decode("utf-8", "replace").strip()
            try:
                return json.loads(body).get("ip") or body
            except Exception:
                return body or None
        except Exception:
            return None

    def discover(self) -> list[dict]:
        """VPN switches this machine actually offers."""
        if self._discovered is not None:
            return self._discovered
        out: list[dict] = []
        cli = find_warp_cli()
        if cli:
            out.append({"name": "warp",
                        "connect": [cli, "connect"],
                        "disconnect": [cli, "disconnect"],
                        # best-effort first-run registration
                        "pre": [[cli, "registration", "new"]]})
        try:
            res = subprocess.run(["rasdial"], capture_output=True,
                                 text=True, timeout=10)
            for line in (res.stdout or "").splitlines():
                name = line.strip()
                if not name or name.lower().startswith(("connection", "no ")):
                    continue
                # junk lines from the CLI ("Command completed
                # successfully.", prose) are not connection names
                if name.endswith(".") or "successfully" in name.lower():
                    continue
                out.append({"name": name,
                            "connect": ["rasdial", name],
                            "disconnect": ["rasdial", name, "/d"]})
        except Exception:
            pass
        self._discovered = out
        return out

    def profiles(self) -> list[dict]:
        return self._profiles or self.discover()

    # -- switching ------------------------------------------------------
    def _run(self, cmd) -> bool:
        if not cmd:
            return False
        if isinstance(cmd, str):
            cmd = cmd.split()
        try:
            res = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=90)
            return res.returncode == 0
        except Exception:
            return False

    def switch(self) -> dict:
        """Rotate to the next profile and wait for the egress IP to move."""
        if not self.enabled:
            return {"ok": False, "reason": "vpn disabled in config"}
        profiles = self.profiles()
        if not profiles:
            self.last_switch = {"ok": False,
                                "reason": "no VPN profile on this machine"}
            return self.last_switch
        names = [p.get("name") for p in profiles]
        idx = 0
        if self.current in names:
            idx = (names.index(self.current) + 1) % len(profiles)
        prof = profiles[idx]
        ip_before = self.ip or self.public_ip()
        self.ip = ip_before
        if prof.get("name") == self.current:
            # the same profile came round again: toggle it OFF so the
            # egress rotates between the VPN IP and the raw ISP IP
            ok = self._run(prof.get("disconnect"))
            self.current = None
            new_ip = ip_before
            for _ in range(10):
                new_ip = self.public_ip() or ip_before
                if new_ip != ip_before:
                    break
                time.sleep(2)
            self.switches += 1
            self.ip = new_ip
            self.last_switch = {"ok": ok, "profile": None,
                                "ip_before": ip_before, "ip_after": new_ip,
                                "toggled": "off"}
            self.log(f"VPN toggled OFF: {ip_before} -> {new_ip}")
            return self.last_switch
        for pre in (prof.get("pre") or []):
            self._run(pre)
        ok = self._run(prof.get("connect"))
        new_ip = ip_before
        for _ in range(10):
            new_ip = self.public_ip() or ip_before
            if new_ip != ip_before:
                break
            time.sleep(2)
        self.current = prof.get("name")
        self.switches += 1
        self.ip = new_ip
        self.last_switch = {"ok": ok, "profile": self.current,
                            "ip_before": ip_before, "ip_after": new_ip}
        self.log(f"VPN switch -> {self.current}: {ip_before} -> {new_ip} "
                 f"(connect ok={ok})")
        return self.last_switch

    def status(self) -> dict:
        return {"enabled": self.enabled,
                "switch_on_block": self.switch_on_block,
                "prewarm": self.prewarm,
                "proxy_pool_size": len(self.proxy_pool),
                "configured_profiles": [p.get("name") for p in self._profiles],
                "discovered_profiles": [p.get("name") for p in self.discover()],
                "current": self.current,
                "switches": self.switches,
                "last_switch": self.last_switch,
                "ip": self.ip or self.public_ip()}