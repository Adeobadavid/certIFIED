"""Playwright / Chromium helpers for authorized local browser testing.

All browsing happens locally through Playwright's bundled Chromium.
No cloud services are involved. Stealth-ish defaults (realistic UA,
automation-controlled disabled, webdriver hidden) let the browser pass
the Cloudflare Turnstile interstitial on msmehub.org.

Two browser modes are supported:

``persistent``
    One Chromium profile directory reused between runs (used by the
    diagnostic probes only).

``isolated`` (default for the app)
    A fresh, cookie-isolated browser context per participant, created from
    a **single reused Chromium process**.  Every participant therefore owns
    their own authenticated session - no participant can ever inherit
    another participant's cookies - while the browser binary is only
    launched once, which keeps each loop fast.
"""
from __future__ import annotations

import asyncio
import os
import time

from playwright.async_api import (Browser, BrowserContext, Page,
                                 async_playwright)

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
]

INIT_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
"""

# Cookies that are safe to copy from a shared profile: they only carry
# anti-bot clearance, never a participant's identity.
CLEARANCE_COOKIE_NAMES = {"cf_clearance", "__cf_bm", "cf_chl_2",
                           "clearance_token", "_cfuvid"}

_SHARED: dict[str, dict] = {}


async def get_shared_browser(playwright, headless: bool) -> Browser:
    """Return a Chromium for this event loop, launching it if needed.

    Sessions run inside their own ``asyncio.run`` loop, so the cache only
    ever helps within a single loop; a stale entry from a dead loop is
    detected and replaced.
    """
    key = "headless" if headless else "headed"
    entry = _SHARED.get(key)
    if entry is not None:
        try:
            if entry["browser"].is_connected():
                return entry["browser"]
        except Exception:
            pass
        try:
            await entry["browser"].close()
        except Exception:
            pass
        try:
            await entry["playwright"].stop()
        except Exception:
            pass
    browser = await playwright.chromium.launch(headless=headless,
                                               args=LAUNCH_ARGS)
    _SHARED[key] = {"playwright": playwright, "browser": browser}
    return browser


async def close_shared_browsers() -> None:
    """Close every reused Chromium process (called on shutdown)."""
    for entry in list(_SHARED.values()):
        try:
            await entry["browser"].close()
        except Exception:
            pass
        try:
            await entry["playwright"].stop()
        except Exception:
            pass
    _SHARED.clear()


class BrowserSession:
    """Owns one Playwright instance + Chromium context for a session run.

    With `user_data_dir` set, Chromium runs a *persistent profile*: a
    safe, native-browser-like local environment whose cookies, session
    and Turnstile clearance survive between runs.

    Without it, an **isolated** context is created from the shared
    Chromium process - cookies never leak between participants.
    """

    def __init__(self, headless: bool = True, timeout_ms: int = 60000,
                 user_data_dir: str | None = None, isolated: bool = True):
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.user_data_dir = user_data_dir
        self.isolated = isolated and not user_data_dir
        self._playwright = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    async def __aenter__(self) -> "BrowserSession":
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.stop()

    async def start(self) -> "BrowserSession":
        self._playwright = await async_playwright().start()
        if self.user_data_dir:
            os.makedirs(self.user_data_dir, exist_ok=True)
            self.context = await self._playwright.chromium.launch_persistent_context(
                self.user_data_dir, headless=self.headless,
                args=LAUNCH_ARGS, user_agent=USER_AGENT,
                viewport={"width": 1366, "height": 900}, locale="en-NG")
            try:
                await self.context.add_init_script(INIT_SCRIPT)
            except Exception:
                pass
            self.context.set_default_timeout(self.timeout_ms)
            self.page = (self.context.pages[0]
                         if self.context.pages else await self.context.new_page())
        else:
            self.browser = await get_shared_browser(self._playwright,
                                                    self.headless)
            self.context = await self.browser.new_context(
                viewport={"width": 1366, "height": 900},
                locale="en-NG",
                user_agent=USER_AGENT,
            )
            await self.context.add_init_script(INIT_SCRIPT)
            self.context.set_default_timeout(self.timeout_ms)
            self.page = await self.context.new_page()
        return self

    async def new_page(self) -> Page:
        """Open another page in the same (isolated) context."""
        assert self.context is not None
        return await self.context.new_page()

    async def stop(self) -> None:
        """Close this participant's context; keep the shared Chromium alive."""
        try:
            if self.context is not None:
                await self.context.close()
        except Exception:
            pass
        if self.user_data_dir:
            try:
                if self.browser is not None:
                    await self.browser.close()
            except Exception:
                pass
            try:
                if self._playwright is not None:
                    await self._playwright.stop()
            except Exception:
                pass
        self._playwright = self.browser = self.context = self.page = None

    # ------------------------------------------------------------------
    async def navigate(self, url: str, wait_for_challenge: float = 0.0) -> Page:
        """Navigate to `url`, politely waiting through anti-bot interstitials."""
        assert self.page is not None
        await self.page.goto(url, wait_until="domcontentloaded",
                             timeout=self.timeout_ms)
        if wait_for_challenge > 0:
            deadline = time.monotonic() + wait_for_challenge
            while time.monotonic() < deadline:
                title = ((await self.page.title()) or "").lower()
                body = ""
                try:
                    body = ((await self.page.inner_text("body")) or "")[:400].lower()
                except Exception:
                    pass
                if ("moment" in title or "checking" in body
                        or "verify you are human" in body):
                    await self.page.wait_for_timeout(2000)
                    continue
                break
        return self.page

    async def screenshot(self, path: str) -> str:
        assert self.page is not None
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        await self.page.screenshot(path=path, full_page=False)
        return path

    async def safe_text(self, selector: str) -> str:
        try:
            return (await self.page.inner_text(selector)) or ""
        except Exception:
            return ""


def playwright_available() -> tuple[bool, str]:
    """Return (available, detail) without launching a browser."""
    try:
        from playwright._impl._driver import compute_driver_executable
        exe = compute_driver_executable()[0]
        if not os.path.exists(exe):
            return False, f"driver missing: {exe}"
        return True, f"driver ok: {exe}"
    except Exception as exc:
        return False, str(exc)
