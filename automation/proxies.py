"""Free proxy sourcing + health checking for the VPN proxy pool.

Cloudflare waves hit the shared egress IP; a pool of free public
proxies gives every parallel worker its own IP. Public lists are
cheap but die quickly, so every entry is health-checked (does it
actually fetch the internet, and what IP does it report) before it
joins the pool - only live, distinct-IP proxies survive.
"""
from __future__ import annotations

import concurrent.futures
import json
import time
import urllib.request

SOURCES = (
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
    "https://api.proxyscrape.com/v2/?request=displayproxies"
    "&protocol=http&timeout=8000&country=all&ssl=all&anonymity=elite",
    "https://api.proxyscrape.com/v2/?request=getproxies"
    "&protocol=http&timeout=9000&country=all",
    "https://proxylist.codetabs.com/v1/proxy?quest=150",
    "https://spys.me/proxy.txt",
)

IP_ECHO = "https://api.ipify.org?format=json"
TIMEOUT = 9


def _scrape_free_proxy_list() -> list[str]:
    """free-proxy-list.net renders a plain HTML table; pull ip:port
    pairs out of it with a regex (no parser dependency)."""
    import re
    try:
        with urllib.request.urlopen("https://free-proxy-list.net/",
                                    timeout=12) as fh:
            body = fh.read().decode("utf-8", "replace")
    except Exception:
        return []
    return [f"http://{m.group(1)}:{m.group(2)}"
            for m in re.finditer(
                r"<td>(\d+\.\d+\.\d+\.\d+)</td>\s*<td>(\d+)</td>", body)]


def fetch_candidates(limit: int = 150) -> list[str]:
    """Pull candidate proxy URLs from the public lists."""
    out: list[str] = []
    seen = set()
    for url in SOURCES:
        try:
            with urllib.request.urlopen(url, timeout=12) as fh:
                body = fh.read().decode("utf-8", "replace")
        except Exception:
            continue
        for line in body.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # spys.me lines look like "1.2.3.4:8080 HTTP"
            if " " in line:
                line = line.split()[0]
            if ":" not in line:
                continue
            if line in seen:
                continue
            seen.add(line)
            out.append(f"http://{line}")
            if len(out) >= limit:
                return out
    out.extend(_scrape_free_proxy_list())
    return out[:limit * 2]


def health_check(proxy: str) -> tuple[bool, str, float]:
    """(alive, reported_ip, latency_ms) through this proxy."""
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    t0 = time.monotonic()
    try:
        with opener.open(IP_ECHO, timeout=TIMEOUT) as fh:
            body = fh.read().decode("utf-8", "replace").strip()
        ms = (time.monotonic() - t0) * 1000
        try:
            ip = json.loads(body).get("ip") or body
        except Exception:
            ip = body
        return bool(ip), ip, ms
    except Exception:
        return False, "", (time.monotonic() - t0) * 1000


def refresh_pool(want: int = 15, candidates: int = 150) -> list[dict]:
    """Health-check candidates and return the best live, distinct-IP
    proxies: [{proxy, ip, latency_ms}, ...] fastest first."""
    alive: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
        futures = {pool.submit(health_check, p): p
                   for p in fetch_candidates(candidates)}
        for fut in concurrent.futures.as_completed(futures):
            ok, ip, ms = fut.result()
            if ok and ip:
                alive.append({"proxy": futures[fut], "ip": ip,
                              "latency_ms": round(ms)})
    alive.sort(key=lambda r: r["latency_ms"])
    picked: list[dict] = []
    seen_ips = set()
    for row in alive:
        if row["ip"] in seen_ips:
            continue
        seen_ips.add(row["ip"])
        picked.append(row)
        if len(picked) >= want:
            break
    return picked