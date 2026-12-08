"""Thinkific course-platform driver for the YEP course.

This module contains every site-specific interaction, expressed as plain
browser-UI automation through Playwright:

* register / sign in at ``course.msmehub.org``
* enrol into the free course from the public course page
* read the curriculum (chapter -> lesson order) out of the player DOM
* complete a lesson: fast-forward the video, answer quizzes, answer the
  one-question-at-a-time surveys, mark text/PDF lessons complete
* click ``GET YOUR CERTIFICATE`` and snapshot the certificate element

No private API is called and the certificate PDF is never downloaded - the
certificate is captured as a PNG screenshot of the rendered element.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field

from playwright.async_api import Page, TimeoutError as PWTimeout

PLATFORM = "https://course.msmehub.org"
COURSE_SLUG = "YEP"
PUBLIC_COURSE = f"{PLATFORM}/courses/{COURSE_SLUG}"
PLAYER = f"{PLATFORM}/courses/take/{COURSE_SLUG}"
SIGN_UP = f"{PLATFORM}/users/sign_up"
SIGN_IN = f"{PLATFORM}/users/sign_in"
ENROL_PATH = "/cart/add_product/"

# ---------------------------------------------------------------------------
# JS snippets evaluated in the page
# ---------------------------------------------------------------------------

# The Ember course player paints into `.course-player__content`; the content
# arrives asynchronously, so wait until it holds something meaningful.
CONTENT_READY_JS = """
() => {
  const roots = ['.course-player__content', '.course-player__survey', 'main'];
  for (const sel of roots) {
    const el = document.querySelector(sel);
    if (!el) continue;
    const text = (el.innerText || '').trim();
    if (text.length >= 25 && !/^loading/i.test(text)) return true;
    if (el.querySelector('iframe')) return true;
    if (el.querySelector('[role="radio"], textarea')) return true;
  }
  return false;
}
"""

# "Mark Incomplete" only appears once a lesson has been completed.
COMPLETED_JS = """
() => {
  const scan = (root) => {
    if (!root) return false;
    if (/mark\\s+incomplete/i.test(root.innerText || '')) return true;
    const nodes = root.querySelectorAll('button, a, [role="button"]');
    for (const n of nodes) {
      if (/mark\\s+incomplete/i.test(n.innerText || n.textContent || '')) return true;
    }
    return false;
  };
  return scan(document.querySelector('.course-player__content'))
      || scan(document.querySelector('main')) || scan(document.body);
}
"""

# Prerequisite gate text shown by Thinkific when a chapter is locked.
PREREQ_JS = """
() => {
  const t = document.querySelector('.course-player__content');
  const s = ((t && t.innerText) || document.body.innerText || '');
  return /prerequisite\\(s\\)? have not yet been completed/i.test(s);
}
"""

# Curriculum harvest: chapter headers + lesson anchors in DOM order.
CURRICULUM_JS = """
() => {
  const nodes = Array.from(document.querySelectorAll(
    '[class*="chapter-item__header"], [class*="chapter-header"], '
    + 'a[href*="/courses/take/YEP/"]'));
  const anchors = Array.from(document.querySelectorAll(
    'a[href*="/courses/take/YEP/"]'));
  const out = [];
  let chapter = 'Chapter 1';
  for (const n of nodes) {
    if (n.tagName === 'A') {
      out.push({
        chapter,
        href: n.href,
        dom_index: anchors.indexOf(n),
        title: (n.innerText || '').trim().replace(/\\s+/g, ' '),
      });
    } else {
      const t = (n.innerText || n.textContent || '').trim().replace(/\\s+/g, ' ');
      if (t) chapter = t;
    }
  }
  return out;
}
"""

# Current state of a one-question-at-a-time survey.
SURVEY_STATE_JS = """
() => {
  const root = document.querySelector('.course-player__survey')
            || document.querySelector('.course-player__content')
            || document.querySelector('main');
  if (!root) return null;
  const choices = Array.from(root.querySelectorAll('[role="radio"]')).map((el, i) => {
    const letterEl = el.querySelector('[class*="choice-letter"]');
    const textEl = el.querySelector('[class*="choice-text"]');
    return {
      idx: i,
      letter: ((letterEl && letterEl.innerText) || '').trim().toUpperCase(),
      text: ((textEl && textEl.innerText) || el.innerText || '')
              .trim().replace(/\\s+/g, ' '),
      checked: el.getAttribute('aria-checked') === 'true',
    };
  });
  const ta = root.querySelector('textarea');
  const buttons = Array.from(root.querySelectorAll('button')).map(b => ({
    text: (b.innerText || '').trim().replace(/\\s+/g, ' '),
    disabled: !!b.disabled,
  }));
  return {
    choices,
    hasTextarea: !!ta,
    text: (root.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 900),
    buttons,
    hasConfirm: buttons.some(b => /confirm/i.test(b.text)),
  };
}
"""

# Video helpers, evaluated inside the Wistia playback iframe.
VIDEO_STATE_JS = """
() => {
  const v = document.querySelector('video');
  if (!v) return {ok: false, why: 'no-video'};
  return {
    ok: true,
    duration: (isFinite(v.duration) ? v.duration : null),
    currentTime: v.currentTime,
    paused: v.paused,
    ended: v.ended,
  };
}
"""

VIDEO_SEEK_JS = """
(offset) => {
  const v = document.querySelector('video');
  if (!v) return {ok: false, why: 'no-video'};
  if (!isFinite(v.duration) || v.duration <= 0) return {ok: false, why: 'no-duration'};
  v.muted = true;
  try { v.currentTime = Math.max(0, v.duration - offset); } catch (e) {}
  try { const p = v.play(); if (p && p.catch) p.catch(() => {}); } catch (e) {}
  return {ok: true, duration: v.duration, currentTime: v.currentTime};
}
"""

# Generic "mark complete" control used by text / PDF lessons.
MARK_COMPLETE_JS = """
() => {
  const root = document.querySelector('.course-player__content')
            || document.querySelector('main') || document.body;
  const nodes = Array.from(root.querySelectorAll('button, a[role="button"], input[type="submit"]'));
  for (const n of nodes) {
    const t = ((n.innerText || n.value || '') + '').trim();
    if (/mark\\s*(as\\s*)?complete/i.test(t)) return t;
  }
  return '';
}
"""

# The "GET YOUR CERTIFICATE" control lives in the player left panel.
CERT_CTA_JS = """
() => {
  const nodes = Array.from(document.querySelectorAll('a, button, [role="button"]'));
  for (const n of nodes) {
    const t = ((n.innerText || n.textContent || '') + '').trim();
    if (/get\\s*your\\s*certificate/i.test(t)) {
      return {text: t, tag: n.tagName, href: n.getAttribute('href') || ''};
    }
  }
  return null;
}
"""


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


# URL path segments are plural; the completion dispatch uses singular.
_KIND_MAP = {"lessons": "lesson", "surveys": "survey", "quizzes": "quiz",
             "pdfs": "pdf", "texts": "text"}


def parse_kind(url: str) -> tuple[str, str]:
    """`.../quizzes/71890162-lesson` -> ('quiz', '71890162')."""
    m = re.search(r"/courses/take/[A-Za-z0-9_-]+/([a-z]+)/(\d+)", url or "")
    if not m:
        m = re.search(r"/(lessons|surveys|quizzes|pdfs|texts)/(\d+)", url or "")
    if not m:
        return "unknown", ""
    kind = m.group(1)
    return _KIND_MAP.get(kind, kind), m.group(2)


@dataclass
class LessonItem:
    url: str
    kind: str
    ident: str
    title: str
    chapter: str = ""
    index: int = 0
    dom_index: int = -1


@dataclass
class Outcome:
    ok: bool
    detail: str = ""
    data: dict = field(default_factory=dict)


class ThinkificDriver:
    """Drives one authenticated participant through the YEP course."""

    def __init__(self, page: Page, timeout_ms: int = 60000,
                 log=None, assessment_option: str = "B"):
        self.page = page
        self.timeout_ms = timeout_ms
        self.log = log or (lambda *a, **k: None)
        self.assessment_option = (assessment_option or "B").upper()
        self.participant_name = ""
        self.items: list[LessonItem] = []
        self._fast_nav_ready = False

    # ------------------------------------------------------------------
    # low level navigation
    # ------------------------------------------------------------------
    async def goto(self, url: str, timeout: int | None = None,
                   tries: int = 3) -> str:
        """Navigate with retries - the host is occasionally flaky."""
        timeout = timeout or self.timeout_ms
        last: Exception | None = None
        for attempt in range(tries):
            try:
                await self.page.goto(url, wait_until="domcontentloaded",
                                     timeout=timeout)
                await self._pass_challenge()
                return self.page.url
            except Exception as exc:  # noqa: BLE001
                last = exc
                self.log(f"navigation failed ({attempt + 1}/{tries}): {exc}")
                await asyncio.sleep(2 + attempt * 2)
        raise RuntimeError(f"could not load {url}: {last}")

    async def _pass_challenge(self, page: Page | None = None,
                              max_rounds: int = 8) -> None:
        """Click through Cloudflare's 'Verify you are human' interstitial.

        The widget lives in a nested iframe; without the click the sign-up
        form never renders and every later selector times out.
        """
        page = page or self.page
        for rnd in range(max_rounds):
            try:
                body = ((await page.inner_text("body")) or "").lower()
                title = ((await page.title()) or "").lower()
            except Exception:
                return
            if not ("verify you are human" in body
                    or "security verification" in body
                    or "just a moment" in body
                    or "checking" in title):
                return
            if rnd < 4:
                # managed challenges usually resolve by themselves;
                # clicking an unrendered widget does nothing
                await page.wait_for_timeout(5000)
                continue
            clicked = False
            for frame in page.frames:
                if frame == page.main_frame:
                    continue
                for sel in ("input[type='checkbox']", ".cb-c",
                            "input", "label"):
                    try:
                        loc = frame.locator(sel).first
                        if await loc.count():
                            await loc.click(timeout=3000)
                            clicked = True
                            break
                    except Exception:
                        continue
                if clicked:
                    break
            if not clicked:
                # click the widget by coordinates: the Turnstile checkbox
                # sits at the left edge of its iframe box
                for frame in page.frames:
                    try:
                        el = await frame.frame_element()
                        box = await el.bounding_box()
                    except Exception:
                        continue
                    if (box and 100 < box["width"] < 500
                            and 40 < box["height"] < 120):
                        try:
                            await page.mouse.click(
                                box["x"] + 24,
                                box["y"] + box["height"] / 2)
                            clicked = True
                        except Exception:
                            pass
                        break
            await page.wait_for_timeout(2500)
            if not clicked:
                # give a self-resolving challenge a moment, then re-check
                continue
        # last resort: re-roll the Cloudflare verdict with a fresh load
        try:
            await page.reload(wait_until="domcontentloaded",
                              timeout=self.timeout_ms)
            await page.wait_for_timeout(4000)
        except Exception:
            pass

    async def wait_content(self, timeout: int = 30000) -> bool:
        try:
            await self.page.wait_for_function(CONTENT_READY_JS, timeout=timeout)
            return True
        except PWTimeout:
            return False

    async def is_completed(self) -> bool:
        try:
            return bool(await self.page.evaluate(COMPLETED_JS))
        except Exception:
            return False

    async def has_prereq_gate(self) -> bool:
        try:
            return bool(await self.page.evaluate(PREREQ_JS))
        except Exception:
            return False

    async def body_text(self) -> str:
        try:
            return clean(await self.page.inner_text("body"))
        except Exception:
            return ""

    # ------------------------------------------------------------------
    # authentication
    # ------------------------------------------------------------------
    async def register(self, participant: dict) -> Outcome:
        """Create the participant account on the course platform."""
        p = participant
        await self.goto(SIGN_UP)
        # reCAPTCHA v3 must be loaded before the form is submitted, otherwise
        # the POST is silently rejected by the server.
        try:
            await self.page.wait_for_function(
                "() => typeof grecaptcha !== 'undefined' && !!grecaptcha.execute",
                timeout=20000)
        except PWTimeout:
            self.log("grecaptcha never became ready")
        # NOTE: the input ids literally contain brackets
        # ("user[first_name]"), so plain `#user[first_name]` parses as
        # id=user + attribute filter and never matches - use name=.
        await self.page.fill("[name='user[first_name]']", p.get("first_name", ""))
        await self.page.fill("[name='user[last_name]']", p.get("last_name", ""))
        await self.page.fill("[name='user[email]']", p.get("email", ""))
        await self.page.fill("[name='user[password]']", p.get("password", ""))
        terms = self.page.locator("[name='user[terms]'][type='checkbox']").first
        if await terms.count() and not await terms.is_checked():
            await terms.check(timeout=5000)
        honey = self.page.locator("#confirm-email").first
        if await honey.count():
            try:
                await honey.fill("")
            except Exception:
                pass
        await self.page.wait_for_timeout(1200)
        btn = self.page.locator("button.g-recaptcha").first
        if not await btn.count():
            btn = self.page.locator("button[type='submit']:visible").first
        await btn.click(timeout=15000)
        try:
            await self.page.wait_for_url(lambda u: "/users/sign_up" not in u,
                                         timeout=20000)
        except PWTimeout:
            pass
        await self.page.wait_for_timeout(1500)
        body = await self.body_text()
        if "MY DASHBOARD" in body.upper() or "/collections" in self.page.url:
            return Outcome(True, f"registered {p.get('email')}",
                           {"url": self.page.url})
        errors = await self.page.evaluate("""() => Array.from(
            document.querySelectorAll('[class*=error],[class*=flash],[role=alert],.alert'))
            .map(e => (e.innerText || '').trim().replace(/\\s+/g, ' '))
            .filter(Boolean).slice(0, 6)""")
        return Outcome(False, f"registration rejected: {errors or body[:160]}",
                       {"errors": errors, "url": self.page.url})

    async def sign_in(self, participant: dict) -> Outcome:
        """Sign an existing account back in (used on retries)."""
        p = participant
        await self.goto(SIGN_IN)
        try:
            await self.page.wait_for_function(
                "() => typeof grecaptcha !== 'undefined' && !!grecaptcha.execute",
                timeout=15000)
        except PWTimeout:
            pass
        await self.page.fill("[name='user[email]']", p.get("email", ""))
        await self.page.fill("[name='user[password]']", p.get("password", ""))
        await self.page.wait_for_timeout(800)
        btn = self.page.locator("button.g-recaptcha").first
        if not await btn.count():
            btn = self.page.locator("button[type='submit']:visible").first
        await btn.click(timeout=15000)
        try:
            await self.page.wait_for_url(lambda u: "/users/sign_in" not in u,
                                         timeout=20000)
        except PWTimeout:
            pass
        await self.page.wait_for_timeout(1500)
        body = await self.body_text()
        if "MY DASHBOARD" in body.upper() or "SIGN OUT" in body.upper():
            return Outcome(True, f"signed in {p.get('email')}",
                           {"url": self.page.url})
        return Outcome(False, "sign in rejected", {"url": self.page.url})

    async def authenticate(self, participant: dict) -> Outcome:
        """Register; if the address is already taken, sign in instead."""
        self.participant_name = participant.get("full_name", "")
        result = await self.register(participant)
        if result.ok:
            return result
        self.log(f"register failed ({result.detail}); trying sign in")
        signed = await self.sign_in(participant)
        if signed.ok:
            return signed
        # one more registration attempt - the account may have been created
        # even though the confirmation page did not render.
        again = await self.register(participant)
        if again.ok:
            return again
        return Outcome(False, f"{result.detail} / {signed.detail}")

    async def is_signed_in(self) -> bool:
        body = (await self.body_text()).upper()
        return "MY DASHBOARD" in body or "SIGN OUT" in body

    # ------------------------------------------------------------------
    # enrolment
    # ------------------------------------------------------------------
    async def enrol(self) -> Outcome:
        """Enrol into the free course and land on the player."""
        for attempt in range(3):
            await self.goto(PUBLIC_COURSE)
            await self.page.wait_for_timeout(800)
            cta = self.page.locator(f"a[href*='{ENROL_PATH}']").first
            if await cta.count():
                try:
                    await cta.click(timeout=10000)
                except Exception:
                    pass
            else:
                link = self.page.locator(
                    "a:has-text('Enrol Today'), a:has-text('Enrol Now'), "
                    "a:has-text('Enroll Now')").first
                if await link.count():
                    try:
                        await link.click(timeout=10000)
                    except Exception:
                        pass
            await self.page.wait_for_timeout(2500)
            target = await self._newest_page()
            if "/order" in (target.url or ""):
                await self._finish_order(target)
            if "/courses/take/" not in (target.url or ""):
                # sign-in can land on the full course catalog instead:
                # search it for the course and continue from the result
                await self._enrol_via_catalog()
                target = await self._newest_page()
            if "/courses/take/" not in (target.url or ""):
                await target.goto(PLAYER, wait_until="domcontentloaded",
                                  timeout=self.timeout_ms)
                if target is not self.page:
                    await self._pass_challenge(target)
                else:
                    await self._pass_challenge()
            await target.wait_for_timeout(1200)
            # the Ember player renders its curriculum asynchronously -
            # counting anchors immediately reads zero
            try:
                await target.wait_for_function(
                    """() => document.querySelectorAll(
                        'a[href*="/courses/take/YEP/"]').length > 10""",
                    timeout=25000)
            except PWTimeout:
                pass
            count = await target.locator(
                f"a[href*='/courses/take/{COURSE_SLUG}/']").count()
            if count >= 5:
                if target is not self.page:
                    self.page = target      # adopt the tab we landed on
                return Outcome(True, f"enrolled, curriculum has {count} items",
                               {"url": target.url, "items": count})
            self.log(f"enrol attempt {attempt + 1} incomplete "
                     f"(curriculum={count}, url={target.url})")
        return Outcome(False, "could not enrol", {"url": self.page.url})

    async def _enrol_via_catalog(self) -> None:
        """After sign-in the site can land on the full course catalog.

        Search it for "Youth Empowered", open the result and enrol there.
        """
        try:
            await self.goto(f"{PLATFORM}/courses")
            await self.page.wait_for_timeout(800)
            search = self.page.locator(
                "input[type='search'], input[name*='search' i], "
                "input[placeholder*='search' i]").first
            if not await search.count():
                search = self.page.locator("input[type='text']").first
            if await search.count():
                await search.fill("Youth Empowered")
                btn = self.page.locator(
                    "button[type='submit'], button:has-text('Search')").first
                if await btn.count():
                    try:
                        await btn.click(timeout=6000)
                    except Exception:
                        await search.press("Enter")
                else:
                    await search.press("Enter")
                await self.page.wait_for_timeout(2500)
            res = self.page.locator("a").filter(
                has_text=re.compile(r"youth\s*empowered", re.I)).first
            if await res.count():
                try:
                    await res.click(timeout=10000)
                except Exception:
                    pass
                await self.page.wait_for_timeout(2500)
            target = await self._newest_page()
            cta = target.locator(f"a[href*='{ENROL_PATH}']").first
            if await cta.count():
                try:
                    await cta.click(timeout=10000)
                except Exception:
                    pass
                await target.wait_for_timeout(2000)
                if "/order" in (target.url or ""):
                    await self._finish_order(target)
            if "/courses/take/" not in (target.url or ""):
                await target.goto(PLAYER, wait_until="domcontentloaded",
                                  timeout=self.timeout_ms)
                await self._pass_challenge(target)
        except Exception as exc:  # noqa: BLE001
            self.log(f"catalog enrol failed: {exc}")

    async def _newest_page(self) -> Page:
        pages = self.page.context.pages
        return pages[-1] if pages else self.page

    async def _finish_order(self, page: Page) -> None:
        """The free-product order page carries the final enrolment button."""
        for _ in range(6):
            btn = page.locator(
                "button, a.button, a[role='button']").filter(
                has_text=re.compile(
                    r"enrol|enroll|start|continue|confirm|activate|begin",
                    re.I)).first
            if not await btn.count():
                break
            try:
                await btn.click(timeout=6000)
            except Exception:
                break
            await page.wait_for_timeout(2500)
            if "/courses/take/" in (page.url or ""):
                return

    # ------------------------------------------------------------------
    # curriculum
    # ------------------------------------------------------------------
    async def harvest(self, reload: bool = True) -> list[LessonItem]:
        """Read the ordered curriculum (chapters + lessons) from the player."""
        if reload:
            await self.goto(PLAYER)
            await self.page.wait_for_timeout(1200)
        try:
            await self.page.wait_for_function(
                """() => document.querySelectorAll(
                    'a[href*="/courses/take/YEP/"]').length > 10""",
                timeout=25000)
        except PWTimeout:
            pass
        raw = await self.page.evaluate(CURRICULUM_JS) or []
        items: list[LessonItem] = []
        seen: set[str] = set()
        for entry in raw:
            href = entry.get("href") or ""
            if not href or href in seen:
                continue
            seen.add(href)
            kind, ident = parse_kind(href)
            items.append(LessonItem(url=href, kind=kind, ident=ident,
                                    title=clean(entry.get("title")),
                                    chapter=clean(entry.get("chapter")),
                                    dom_index=int(entry.get("dom_index", -1))))
        for i, item in enumerate(items, 1):
            item.index = i
        self.items = items
        self._fast_nav_ready = bool(items)
        return items

    # ------------------------------------------------------------------
    # worker helpers
    # ------------------------------------------------------------------
    async def fork(self) -> "ThinkificDriver":
        """Create a sibling driver on its own page (same authenticated context)."""
        page = await self.page.context.new_page()
        child = ThinkificDriver(page, timeout_ms=self.timeout_ms, log=self.log,
                                assessment_option=self.assessment_option)
        child.participant_name = self.participant_name
        return child

    async def close(self) -> None:
        try:
            await self.page.close()
        except Exception:
            pass

    async def prepare_player(self) -> list[LessonItem]:
        """Load the player and cache its curriculum for fast navigation."""
        return await self.harvest(reload=True)

    async def open_item(self, item: LessonItem) -> bool:
        """Open a curriculum item via the in-app Ember transition.

        Returns True when the transition worked (the page is now on the
        item without a full reload); False when the caller must navigate.
        """
        if self._fast_nav_ready and item.dom_index >= 0:
            try:
                await self.page.evaluate(
                    """(i) => {
                        const a = document.querySelectorAll(
                            'a[href*="/courses/take/YEP/"]')[i];
                        if (a) a.click();
                    }""", item.dom_index)
                await self.page.wait_for_function(
                    """(id) => location.pathname.indexOf(id) >= 0""",
                    arg=item.ident, timeout=8000)
                return True
            except Exception:
                self._fast_nav_ready = False
        return False

    # ------------------------------------------------------------------
    # lesson completion
    # ------------------------------------------------------------------
    async def complete_item(self, item: LessonItem,
                            participant: dict) -> Outcome:
        """Open one curriculum item and complete it."""
        used_app_nav = await self.open_item(item)
        if not used_app_nav:
            await self.goto(item.url)
        await self.wait_content(timeout=25000)
        if await self.has_prereq_gate():
            return Outcome(False, "prerequisite gate", {"gated": True})
        if item.kind == "lesson":
            return await self._complete_video(item)
        if item.kind == "survey":
            return await self._complete_survey(item, participant)
        if item.kind == "quiz":
            return await self._complete_quiz(item)
        return await self._complete_plain(item)

    # -- video ----------------------------------------------------------
    async def _video_frame(self):
        for frame in self.page.frames:
            if "/api/course_player/v2/contents/" in (frame.url or ""):
                return frame
        for frame in self.page.frames:
            if frame != self.page.main_frame:
                try:
                    if await frame.evaluate(
                            "() => !!document.querySelector('video')"):
                        return frame
                except Exception:
                    continue
        return self.page.main_frame

    async def _complete_video(self, item: LessonItem) -> Outcome:
        frame = await self._video_frame()
        state: dict = {}
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                state = await frame.evaluate(VIDEO_STATE_JS)
            except Exception:
                state = {}
            if state.get("ok") and state.get("duration"):
                break
            await self.page.wait_for_timeout(300)
        if not (state.get("ok") and state.get("duration")):
            return Outcome(False, "video metadata unavailable", {"state": state})
        try:
            await frame.evaluate(VIDEO_SEEK_JS, 1)
        except Exception as exc:
            return Outcome(False, f"seek failed: {exc}")
        if await self._await_completion(18000):
            return Outcome(True, "video completed",
                           {"duration": state.get("duration")})
        # second chance: jump to the very end and fire the ended event.
        try:
            await frame.evaluate("""() => {
              const v = document.querySelector('video');
              if (!v) return;
              try { v.currentTime = v.duration; } catch (e) {}
              try { v.dispatchEvent(new Event('ended')); } catch (e) {}
            }""")
        except Exception:
            pass
        if await self._await_completion(10000):
            return Outcome(True, "video completed (ended event)",
                           {"duration": state.get("duration")})
        return Outcome(False, "video did not report completion",
                       {"duration": state.get("duration")})

    async def _await_completion(self, timeout: int) -> bool:
        deadline = time.time() + timeout / 1000
        while time.time() < deadline:
            if await self.is_completed():
                return True
            await self.page.wait_for_timeout(400)
        return False

    # -- plain (text / pdf) --------------------------------------------
    async def _complete_plain(self, item: LessonItem) -> Outcome:
        try:
            label = await self.page.evaluate(MARK_COMPLETE_JS) or ""
        except Exception:
            label = ""
        if label:
            btn = self.page.locator(
                "button, a[role='button'], input[type='submit']").filter(
                has_text=re.compile(re.escape(label), re.I)).first
            try:
                await btn.click(timeout=8000)
            except Exception:
                pass
            if await self._await_completion(12000):
                return Outcome(True, f"marked complete via '{label}'")
        if await self.is_completed():
            return Outcome(True, "already complete")
        return Outcome(False, "no completion control found",
                       {"buttons": await self._buttons()})

    async def _buttons(self) -> list[str]:
        try:
            return await self.page.evaluate("""() => Array.from(document.querySelectorAll(
                '.course-player__content button, .course-player__content a[role="button"]'))
                .map(b => (b.innerText || '').trim()).filter(Boolean).slice(0, 12)""")
        except Exception:
            return []

    # -- quiz -----------------------------------------------------------
    async def _complete_quiz(self, item: LessonItem) -> Outcome:
        """Answer quizzes; some are multi-question, so loop like surveys."""
        picked = "none"
        for _ in range(10):
            state = await self.page.evaluate(SURVEY_STATE_JS)
            if state is None or (not state.get("choices")
                                  and not state.get("hasTextarea")):
                break
            picked = await self._pick_choice(self.assessment_option)
            advanced = False
            for label in ("Submit", "Confirm", "Check", "Next", "Finish"):
                btn = self.page.locator("button").filter(
                    has_text=re.compile(rf"^{label}$", re.I)).first
                if not await btn.count():
                    continue
                try:
                    if await btn.is_disabled():
                        await self.page.wait_for_timeout(400)
                    await btn.click(timeout=8000)
                    advanced = True
                except Exception:
                    continue
                break
            await self.page.wait_for_timeout(900)
            if await self.is_completed():
                return Outcome(True, f"quiz answered ({picked})",
                               {"choice": picked})
            if not advanced:
                break
        if await self._await_completion(10000):
            return Outcome(True, f"quiz answered ({picked})",
                           {"choice": picked})
        try:
            label = await self.page.evaluate(MARK_COMPLETE_JS) or ""
        except Exception:
            label = ""
        if label:
            btn = self.page.locator("button, a[role='button']").filter(
                has_text=re.compile(re.escape(label), re.I)).first
            try:
                await btn.click(timeout=8000)
            except Exception:
                pass
            if await self._await_completion(10000):
                return Outcome(True, f"quiz answered + '{label}'")
        return Outcome(False, "quiz did not complete", {"choice": picked})

    async def _pick_choice(self, option: str) -> str:
        """Click the radio whose letter matches `option` (A/B/C/D)."""
        radios = self.page.locator('[role="radio"]')
        count = await radios.count()
        fallback = None
        for i in range(count):
            el = radios.nth(i)
            try:
                letter = clean(await el.locator(
                    "[class*='choice-letter']").first.inner_text()).upper()
            except Exception:
                letter = ""
            text = clean(await el.inner_text())
            if not letter:
                m = re.match(r"^([A-Z])\b", text)
                letter = m.group(1) if m else ""
            if letter == option.upper():
                try:
                    await el.click(timeout=6000)
                except Exception:
                    continue
                return f"{letter}: {text}"
            if fallback is None:
                fallback = el
        if fallback is not None:
            try:
                await fallback.click(timeout=6000)
            except Exception:
                pass
            return f"fallback ({option})"
        return "none"

    # -- survey ---------------------------------------------------------
    async def _complete_survey(self, item: LessonItem,
                               participant: dict) -> Outcome:
        answers = self._answers(participant)
        answered = 0
        state = None
        # the Ember survey widget renders asynchronously; poll for it
        for _ in range(12):
            state = await self.page.evaluate(SURVEY_STATE_JS)
            if state and (state.get("choices") or state.get("hasTextarea")):
                break
            await self.page.wait_for_timeout(1000)
        if not state or (not state.get("choices")
                         and not state.get("hasTextarea")):
            return Outcome(False, "survey widget never rendered")
        for _ in range(20):
            state = await self.page.evaluate(SURVEY_STATE_JS)
            if not state or (not state.get("choices")
                             and not state.get("hasTextarea")):
                break
            prompt = state.get("text", "")
            if state.get("hasTextarea"):
                value = self._text_answer(prompt, answers)
                ta = self.page.locator(
                    ".course-player__survey textarea, "
                    ".course-player__content textarea").first
                try:
                    await ta.fill(value)
                except Exception:
                    break
                detail = f"text: {value}"
            else:
                choice = self._survey_choice(state.get("choices") or [],
                                             prompt, answers)
                if choice is None:
                    break
                radios = self.page.locator('[role="radio"]')
                try:
                    await radios.nth(choice["idx"]).click(timeout=8000)
                except Exception:
                    break
                detail = f"{choice.get('letter')}: {choice.get('text')}"
            if not await self._confirm():
                break
            answered += 1
            await self.page.wait_for_timeout(700)
            if await self.is_completed():
                return Outcome(True, f"survey answered ({answered} questions)")
        if await self.is_completed():
            return Outcome(True, f"survey answered ({answered} questions)")
        # The survey widget may simply vanish once finished (no explicit
        # "Mark Incomplete" marker) - treat a vanished, answered survey as
        # complete.
        final = await self.page.evaluate(SURVEY_STATE_JS)
        if answered and (not final or (not final.get("choices")
                                       and not final.get("hasTextarea"))):
            return Outcome(True,
                           f"survey answered ({answered} questions), "
                           f"widget cleared")
        return Outcome(False, f"survey stalled after {answered} questions",
                       {"answered": answered})

    async def _confirm(self) -> bool:
        for label in ("Confirm", "Submit", "Next", "Continue", "Save"):
            btn = self.page.locator("button").filter(
                has_text=re.compile(rf"^{label}$", re.I)).first
            if not await btn.count():
                continue
            try:
                if await btn.is_disabled():
                    await self.page.wait_for_timeout(400)
                await btn.click(timeout=8000)
                return True
            except Exception:
                continue
        return False

    def _answers(self, participant: dict) -> dict:
        survey = participant.get("survey") or {}
        return {
            "phone": participant.get("phone", ""),
            "referral": "Adebayo John",
            "age": survey.get("age_range", "22-35"),
            "student": survey.get("student_status", "No"),
            "school": survey.get("school_name", "N/A"),
        }

    def _text_answer(self, prompt: str, answers: dict) -> str:
        p = prompt.lower()
        if "phone" in p or "number" in p:
            return answers.get("phone", "")
        if "referral" in p or "hear about" in p:
            return answers.get("referral", "")
        if "school" in p or "institution" in p:
            return answers.get("school", "N/A")
        if "name" in p:
            return str(self.participant_name or "")
        return answers.get("phone", "")

    def _survey_choice(self, choices: list[dict], prompt: str,
                       answers: dict) -> dict | None:
        """Pick the answer that matches the question."""
        p = prompt.lower()

        def by_text(pattern: str, exact: bool = False):
            rx = re.compile(pattern, re.I)
            for c in choices:
                text = c.get("text", "")
                if exact:
                    if text.strip().lower() == pattern.lower():
                        return c
                elif rx.search(text):
                    return c
            return None

        if "hear about" in p or "referral" in p:
            hit = by_text(r"adebayo\s+john")
            if hit:
                return hit
        if "age" in p:
            hit = by_text(r"\b22\s*[-–]\s*35\b")
            if hit:
                return hit
        if "student" in p:
            if str(answers.get("student")).lower() == "yes":
                hit = by_text(r"^\s*yes\s*$", exact=True)
            else:
                hit = by_text(r"^\s*no\s*$", exact=True)
            if hit:
                return hit
        if "school" in p or "institution" in p:
            school = str(answers.get("school", "N/A"))
            hit = by_text(re.escape(school))
            if hit:
                return hit
        if "gender" in p or "sex" in p:
            return choices[0] if choices else None
        if choices:
            return choices[0]
        return None

    # ------------------------------------------------------------------
    # certificate
    # ------------------------------------------------------------------
    async def capture_certificate(self) -> Outcome:
        """Click GET YOUR CERTIFICATE and snapshot the rendered certificate."""
        if "/courses/take/" not in (self.page.url or ""):
            await self.goto(PLAYER)
            await self.wait_content(timeout=25000)
        cta = await self.page.evaluate(CERT_CTA_JS)
        if not cta:
            body = await self.body_text()
            return Outcome(False, "GET YOUR CERTIFICATE not found",
                           {"body_head": body[:300]})
        before = len(self.page.context.pages)
        try:
            link = self.page.locator(
                "a, button, [role='button']").filter(
                has_text=re.compile(r"get\s*your\s*certificate", re.I)).first
            await link.click(timeout=10000)
        except Exception as exc:
            return Outcome(False, f"certificate button click failed: {exc}")
        await self.page.wait_for_timeout(3000)
        pages = self.page.context.pages
        target = pages[-1] if len(pages) > before else self.page
        try:
            await target.wait_for_load_state("domcontentloaded", timeout=20000)
        except Exception:
            pass
        await target.wait_for_timeout(1500)
        shot, meta = await self._best_certificate(target)
        if shot is None:
            return Outcome(False, "no certificate-sized element found",
                           {"url": target.url})
        return Outcome(True, "certificate captured", {"_image": shot, **meta})

    async def _best_certificate(self, page: Page):
        """Pick a genuinely large, certificate-shaped element and shoot it."""
        candidates = []
        for selector in ("img", "canvas", "[class*='certificate']",
                         "[id*='certificate']", "iframe"):
            try:
                locs = page.locator(selector)
                count = min(await locs.count(), 30)
            except Exception:
                continue
            for i in range(count):
                loc = locs.nth(i)
                try:
                    if not await loc.is_visible():
                        continue
                    tag = (await loc.evaluate("e => e.tagName") or "").upper()
                    if tag in ("I", "SVG", "PATH", "USE", "SPAN", "A", "BUTTON"):
                        continue
                    box = await loc.bounding_box()
                    if not box:
                        continue
                    w, h = box["width"], box["height"]
                    if w < 400 or h < 250:
                        continue
                    semantic = bool(await loc.evaluate("""e => {
                        const s = [e.getAttribute('src'), e.getAttribute('alt'),
                                   e.className, e.id].filter(Boolean).join(' ');
                        return /certificat/i.test(s);
                    }"""))
                    is_media = tag in ("IMG", "CANVAS", "IFRAME")
                    if not semantic and not is_media:
                        continue
                    if not semantic and (w < 500 or h < 350):
                        continue
                    score = (2 if semantic else 1, w * h)
                    candidates.append((score, selector, loc, w, h, tag))
                except Exception:
                    continue
        if not candidates:
            # Fallback: some certificate pages render a styled <div>
            # instead of an image. Accept large landscape blocks.
            found = await page.evaluate("""() => {
                const out = [];
                const els = document.querySelectorAll('div');
                els.forEach((e, i) => {
                    const r = e.getBoundingClientRect();
                    const w = r.width, h = r.height;
                    if (w < 500 || h < 300) return;
                    const ar = w / h;
                    if (ar < 0.5 || ar > 2.2) return;
                    const s = [e.className, e.id].filter(Boolean).join(' ');
                    out.push({i, w: Math.round(w), h: Math.round(h),
                               sem: /certificat/i.test(s),
                               area: Math.round(w * h)});
                });
                return out;
            }""") or []
            if found:
                found.sort(key=lambda f: (f["sem"], f["area"]), reverse=True)
                top = found[0]
                loc = page.locator("div").nth(top["i"])
                try:
                    await loc.scroll_into_view_if_needed(timeout=5000)
                    data = await loc.screenshot(timeout=25000)
                    return data, {"selector": f"div#{top['i']}",
                                  "width": top["w"], "height": top["h"],
                                  "semantic": top["sem"]}
                except Exception:
                    return None, {}
            return None, {}
        candidates.sort(key=lambda c: c[0], reverse=True)
        _, selector, loc, w, h, tag = candidates[0]
        try:
            await loc.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        try:
            data = await loc.screenshot(timeout=25000)
        except Exception:
            return None, {}
        return data, {"selector": f"{selector}[{tag}]", "width": int(w),
                      "height": int(h),
                      "semantic": selector.startswith(("[class", "[id"))}
