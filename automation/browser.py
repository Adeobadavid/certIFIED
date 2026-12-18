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

try:  # optional stealth engine: source-patched Chromium, free key
    from cloakbrowser import launch_async as _cloak_launch_async
except Exception:  # pragma: no cover
    _cloak_launch_async = None

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSIST_EXT_DIR = os.path.join(BASE_DIR, "tools", "turnstile-assist")


def launch_args(assist: bool = False) -> list[str]:
    """Chromium args: stealth flag, optionally plus the assist extension.

    The extension content scripts see inside Cloudflare's nested
    iframes, but their repeated clicks were measured to reset the
    Turnstile verification loop - hence opt-in via config rather than
    on by default.
    """
    args = ["--disable-blink-features=AutomationControlled",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-background-timer-throttling"]
    if assist and os.path.isdir(ASSIST_EXT_DIR):
        args += [f"--disable-extensions-except={ASSIST_EXT_DIR}",
                 f"--load-extension={ASSIST_EXT_DIR}"]
    return args

# Block heavy static assets at the network layer: images/fonts are pure
# payload for automation (all interaction is DOM-level) and typically
# shave seconds off every page load. Media/video is allowed so course
# videos still load their metadata.
# Third-party analytics/tracking domains never matter for the course and
# each one costs a DNS+TLS handshake per page load.
BLOCKED_HOSTS = ("newrelic", "nr-data.net", "google-analytics",
                 "googletagmanager", "doubleclick", "facebook.net",
                 "analytics", "hotjar", "clarity.ms", "fullstory",
                 "segment.io", "amplitude")


async def _route_block_heavy(route):
    url = route.request.url or ""
    if any(h in url for h in BLOCKED_HOSTS):
        await route.abort()
        return
    rtype = route.request.resource_type
    if rtype in ("image", "font"):
        await route.abort()
        return
    await route.continue_()


async def _ensure_process_gone(pid: int, timeout: float = 3.0) -> bool:
    """Make sure a Chrome process we own is really terminated.

    SeleniumBase's ``Browser.stop()`` terminates the browser process it
    spawned, but the kill can silently fail (antivirus, a stuck child).
    A surviving instance keeps its profile lock, eats RAM and can take
    down sibling instances - the classic source of "Target page,
    context or browser has been closed" half-way through a course.
    """
    try:
        import psutil
    except Exception:
        return True
    try:
        proc = psutil.Process(pid)
    except Exception:
        return True  # already gone
    try:
        children = proc.children(recursive=True)
    except Exception:
        children = []
    for child in children:
        try:
            child.terminate()
        except Exception:
            pass
    try:
        proc.terminate()
    except Exception:
        pass
    gone, alive = psutil.wait_procs([proc] + children, timeout=timeout)
    for p in alive:
        try:
            p.kill()
        except Exception:
            pass
    if alive:
        try:
            gone2, alive2 = psutil.wait_procs(alive, timeout=1.5)
            alive = alive2
        except Exception:
            pass
    return not alive


INIT_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
try {
  Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
  Object.defineProperty(navigator, 'languages',
                        {get: () => ['en-NG', 'en', 'en-US']});
  if (!window.chrome) { window.chrome = {runtime: {}}; }
} catch (e) {}
"""

# Cookies that are safe to copy from a shared profile: they only carry
# anti-bot clearance, never a participant's identity.
CLEARANCE_COOKIE_NAMES = {"cf_clearance", "__cf_bm", "cf_chl_2",
                           "clearance_token", "_cfuvid"}

_SHARED: dict[str, dict] = {}


async def get_shared_browser(playwright, headless: bool,
                            assist: bool = False) -> Browser:
    """Return a Chromium for this event loop, launching it if needed.

    Sessions run inside their own ``asyncio.run`` loop, so the cache only
    ever helps within a single loop; a stale entry from a dead loop is
    detected and replaced.
    """
    loop = asyncio.get_running_loop()
    key = f"{'headless' if headless else 'headed'}-{assist}-{id(loop)}"
    entry = _SHARED.get(key)
    if entry is not None and entry.get("loop") is loop:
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
                                               args=launch_args(assist))
    _SHARED[key] = {"playwright": playwright, "browser": browser,
                    "loop": loop}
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
                 user_data_dir: str | None = None, isolated: bool = True,
                 assist_extension: bool = False, cloak: bool = False,
                 engine: str = "playwright", block_assets: bool = False,
                 cookies: list | None = None, proxy: str | None = None):
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.user_data_dir = user_data_dir
        self.isolated = isolated and not user_data_dir
        self.assist_extension = assist_extension
        self.cloak = cloak and _cloak_launch_async is not None
        self.engine = engine
        self.block_assets = block_assets
        # Cloudflare clearance cookies replayed into the fresh context:
        # a known cf_clearance often skips the interstitial entirely
        self._init_cookies = cookies or None
        # per-browser egress: one proxy per context = one IP per
        # parallel browser (empty pool = all share the machine egress)
        self._proxy = proxy or None
        self._owns_browser = False
        self.last_cloak_error = ""
        self._cdp_driver = None
        self._watchdog: asyncio.Task | None = None
        self._playwright = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    async def __aenter__(self) -> "BrowserSession":
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.stop()

    async def _start_seleniumbase(self) -> None:
        """Stealthy Playwright Mode: SeleniumBase owns the browser,
        Playwright attaches over CDP (tools/SB_CDP_NOTES.md)."""
        from seleniumbase import cdp_driver
        # unbranded Chromium avoids Chrome-branding signals that stricter
        # Cloudflare configs key on; headed mode renders the Turnstile
        # widget so solve_captcha() can click it
        # Unbranded Chromium: point browser_executable_path at SeleniumBase's
        # own downloaded Chromium (auto-downloaded on first use), falling
        # back to autodetect. Config kwargs carry the binary choice.
        # Default launcher: SeleniumBase autodetects the installed,
        # branded Chrome (the browser the successful certificate runs
        # used). Bundled unbranded Chromium is NOT forced here - its
        # video player never reports metadata on this course.
        self._cdp_driver = await cdp_driver.start_async(
            headless=self.headless)
        endpoint = self._cdp_driver.get_endpoint_url()
        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.connect_over_cdp(
            endpoint)
        # Always create a FRESH context: SeleniumBase's default context
        # owns the page it opened, and closing/reusing it kills the CDP
        # target ("Target page, context or browser has been closed").
        self.context = await self.browser.new_context(
            viewport={"width": 1366, "height": 900},
            locale="en-NG",
            timezone_id="Africa/Lagos",
            user_agent=USER_AGENT,
            proxy={"server": self._proxy} if self._proxy else None,
            ignore_https_errors=True,
        )
        await self.context.add_init_script(INIT_SCRIPT)
        if self._init_cookies:
            try:
                await self.context.add_cookies(self._init_cookies)
            except Exception:
                pass
        self.page = await self.context.new_page()
        try:
            self.context.set_default_timeout(self.timeout_ms)
        except Exception:
            pass
        if self.block_assets:
            try:
                await self.context.route("**/*", _route_block_heavy)
            except Exception:
                pass
        # watchdog: a dead browser (blocked/killed process) fails fast so
        # the engine reopens instead of hanging on "Target ... closed"
        self._watchdog = asyncio.create_task(self._watch_browser())

    async def _watch_browser(self) -> None:
        while self._cdp_driver is not None:
            await asyncio.sleep(2)  # Check every 2s instead of 4s
            try:
                if self.browser is not None and not self.browser.is_connected():
                    raise RuntimeError("CDP browser disconnected")
                if self.page is not None:
                    await self.page.evaluate("() => 1")
            except asyncio.CancelledError:
                return
            except Exception as exc:
                self.last_cloak_error = str(exc)[:120]
                raise RuntimeError(f"browser lost: {exc}") from exc

    async def solve_captcha(self) -> bool:
        """Hand the captcha to SeleniumBase when one appears."""
        if self._cdp_driver is None:
            return False
        try:
            await self._cdp_driver.solve_captcha()
            return True
        except Exception:
            return False

    async def start(self) -> "BrowserSession":
        if self.engine == "chrome":
            self._playwright = await async_playwright().start()
            try:
                self.browser = await self._playwright.chromium.launch(
                    channel="chrome", headless=self.headless)
                self._owns_browser = True
                self.context = await self.browser.new_context()
                self.context.set_default_timeout(self.timeout_ms)
                self.page = await self.context.new_page()
            except BaseException:
                await self.stop()
                raise
            return self
        if self.engine == "seleniumbase":
            try:
                await self._start_seleniumbase()
                return self
            except Exception as exc:
                self.last_cloak_error = str(exc)[:160]
                self._cdp_driver = None
                self._playwright = None
                self.engine = "playwright"
        if not self.cloak:
            self._playwright = await async_playwright().start()
        elif self.user_data_dir and self._playwright is None:
            self._playwright = await async_playwright().start()
        if self.user_data_dir:
            os.makedirs(self.user_data_dir, exist_ok=True)
            self.context = await self._playwright.chromium.launch_persistent_context(
                self.user_data_dir, headless=self.headless,
                args=launch_args(self.assist_extension),
                user_agent=USER_AGENT,
                viewport={"width": 1366, "height": 900}, locale="en-NG")
            try:
                await self.context.add_init_script(INIT_SCRIPT)
            except Exception:
                pass
            self.context.set_default_timeout(self.timeout_ms)
            # Warm disk cache, cold cookies: a stale cf_clearance makes
            # Cloudflare re-issue the interstitial on every reload, so
            # every run starts with a fresh verdict. Each participant
            # registers/signs in anyway, so no cookies need to survive.
            try:
                await self.context.clear_cookies()
            except Exception:
                pass
            self.page = (self.context.pages[0]
                         if self.context.pages else await self.context.new_page())
        else:
            if self.cloak:
                # stealth Chromium: source-level patches pass Cloudflare's
                # managed Turnstile with a single click. Without a license
                # key (or offline) fall back to stock Playwright Chromium.
                try:
                    self.browser = await _cloak_launch_async(
                        headless=self.headless, humanize=True)
                    self._owns_browser = True
                except Exception as exc:
                    self.last_cloak_error = str(exc)[:160]
                    if self._playwright is None:
                        self._playwright = await async_playwright().start()
                    self.browser = await get_shared_browser(
                        self._playwright, self.headless,
                        self.assist_extension)
            else:
                self.browser = await get_shared_browser(self._playwright,
                                                       self.headless,
                                                       self.assist_extension)
            self.context = await self.browser.new_context(
                viewport={"width": 1366, "height": 900},
                locale="en-NG",
                timezone_id="Africa/Lagos",
                user_agent=USER_AGENT,
                proxy={"server": self._proxy} if self._proxy else None,
                ignore_https_errors=True,
            )
            await self.context.add_init_script(INIT_SCRIPT)
            if self._init_cookies:
                try:
                    await self.context.add_cookies(self._init_cookies)
                except Exception:
                    pass
            self.context.set_default_timeout(self.timeout_ms)
            if self.block_assets:
                try:
                    await self.context.route("**/*", _route_block_heavy)
                except Exception:
                    pass
            self.page = await self.context.new_page()
        return self

    async def swap_context(self, proxy: str | None = None,
                          cookies: list | None = None) -> None:
        """Recreate the page/context on a DIFFERENT egress, keeping the
        same CDP browser process.

        Used after signup: the registration runs behind a proxy IP, then
        the course itself runs on the raw / WARP egress (proxies are
        slow and only needed while Cloudflare is judging the new
        account). Cookies captured in the old context travel over.
        """
        old = self.context
        old_cookies: list = []
        if old is not None:
            try:
                old_cookies = await old.cookies()
            except Exception:
                old_cookies = []
        self.context = await self.browser.new_context(
            viewport={"width": 1366, "height": 900},
            locale="en-NG",
            timezone_id="Africa/Lagos",
            user_agent=USER_AGENT,
            proxy={"server": proxy} if proxy else None,
            ignore_https_errors=True,
        )
        await self.context.add_init_script(INIT_SCRIPT)
        carry = list(old_cookies or [])
        carry += list(cookies or [])
        if carry:
            try:
                await self.context.add_cookies(carry)
            except Exception:
                pass
        try:
            self.context.set_default_timeout(self.timeout_ms)
        except Exception:
            pass
        if self.block_assets:
            try:
                await self.context.route("**/*", _route_block_heavy)
            except Exception:
                pass
        self.page = await self.context.new_page()
        self._proxy = proxy
        if old is not None:
            try:
                await old.close()
            except Exception:
                pass

    async def new_page(self) -> Page:
        """Open another page in the same (isolated) context."""
        assert self.context is not None
        return await self.context.new_page()

    async def stop(self) -> None:
        """Tear down the browser this session owns.

        CRITICAL: SeleniumBase's ``Browser.stop()`` is a SYNCHRONOUS
        method (see seleniumbase/undetected/cdp_driver/browser.py:
        ``def stop(self, deconstruct=False):``).  Awaiting it raises
        ``TypeError: object NoneType can't be used in 'await' expression``
        which used to be swallowed by ``except Exception: pass`` - so the
        SeleniumBase-owned Chrome process was NEVER terminated.  The
        stale instances then exhausted memory and killed each other,
        producing the "Target page, context or browser has been closed"
        premature closes mid-course.
        """
        if self._watchdog is not None:
            self._watchdog.cancel()
            self._watchdog = None
        if self._cdp_driver is not None:
            # capture the PID BEFORE stop() nulls it, so we can verify
            # the Chrome process really died
            pid = getattr(self._cdp_driver, "_process_pid", None)
            # close only OUR context, then detach Playwright
            try:
                if self.context is not None:
                    await self.context.close()
            except Exception:
                pass
            try:
                if self._playwright is not None:
                    await self._playwright.stop()
            except Exception:
                pass
            try:
                if self._cdp_driver is not None:
                    # SYNCHRONOUS call - DO NOT await
                    self._cdp_driver.stop()
            except Exception as exc:
                self.last_cloak_error = f"cdp stop: {str(exc)[:120]}"
            # belt and braces: if the Chrome process is still alive,
            # kill it - a leaked instance poisons every later loop
            if pid:
                await _ensure_process_gone(pid)
            self._cdp_driver = None
            self._playwright = self.browser = self.context = self.page = None
            return
        try:
            if self.context is not None:
                await self.context.close()
        except Exception:
            pass
        if self._owns_browser and self.browser is not None:
            try:
                await self.browser.close()
            except Exception:
                pass
            self._owns_browser = False
        if self.user_data_dir:
            try:
                if self.browser is not None:
                    await self.browser.close()
            except Exception:
                pass
        if self.user_data_dir or self.engine == "chrome":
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
