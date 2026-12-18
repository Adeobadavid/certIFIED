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
import random
import re
import time
from dataclasses import dataclass, field

from playwright.async_api import Page, TimeoutError as PWTimeout

PLATFORM = "https://course.msmehub.org"
COURSE_SLUG = "YEP"
PUBLIC_COURSE = f"{PLATFORM}/courses/{COURSE_SLUG}"
PLAYER = f"{PLATFORM}/courses/take/{COURSE_SLUG}"
COMPLETION = f"{PLAYER}/completion"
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
        completed: /completed/i.test(n.className)
          || !!n.querySelector('[class*="completed"], [class*="check"]'),
        blocked: /_blocked/i.test(n.className),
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
  const inp = root.querySelector('textarea, input[type="text"], '
                                + 'input[type="tel"], input:not([type])');
  const selects = Array.from(root.querySelectorAll('select')).map((s, i) => ({
    idx: i,
    options: Array.from(s.options).map(o => (o.text || '').trim()),
  }));
  const buttons = Array.from(root.querySelectorAll('button')).map(b => ({
    text: (b.innerText || '').trim().replace(/\\s+/g, ' '),
    disabled: !!b.disabled,
  }));
  const text = (root.innerText || '').trim().replace(/\\s+/g, ' ');
  const bodyText = ((document.body && document.body.innerText) || '')
    .replace(/\\s+/g, ' ');
  // PARTIAL PROGRESS: the platform prints "Question 6 of 7" (or "6/7")
  // so we know exactly how many questions the survey really has. Without
  // this we cannot tell a finished survey (6 answered of 6) from a
  // half-answered one (6 of 7).
  let question = null;
  const sources = [
    text,
    ((document.querySelector('.course-player__proctor-progress') || {})
      .innerText || ''),
    bodyText.slice(0, 2500),
  ];
  for (const src of sources) {
    if (!src) continue;
    const qm = src.match(/question\\s*(\\d+)\\s*(?:\\/|of)\\s*(\\d+)/i);
    if (qm) {
      question = {done: parseInt(qm[1], 10), total: parseInt(qm[2], 10),
                  text: qm[0]};
      break;
    }
  }
  if (!question) {
    // generic "6/7" counter that is NOT a date/ratio
    for (const src of [text, bodyText.slice(0, 1500)]) {
      if (!src) continue;
      const gm = src.match(/(?:^|\\s)(\\d{1,2})\\s*\\/\\s*(\\d{1,2})(?=\\s|$)/);
      if (gm) {
        const d = parseInt(gm[1], 10);
        const tt = parseInt(gm[2], 10);
        if (tt > 0 && d <= tt && tt <= 100) {
          question = {done: d, total: tt, text: gm[0].trim()};
          break;
        }
      }
    }
  }
  return {
    choices,
    selects,
    hasTextarea: !!ta,
    hasInput: !!inp,
    text: text.slice(0, 900),
    buttons,
    hasConfirm: buttons.some(b => /confirm/i.test(b.text)),
    question,
  };
}
"""

# One evaluate classifies the page (video / survey / quiz / completion /
# prerequisite / certificate) so the loop acts in a single round-trip.
PAGE_STATE_JS = """
() => {
  const body = ((document.body && document.body.innerText) || '')
    .slice(0, 4000);
  const root = document.querySelector('.course-player__content')
            || document.querySelector('main') || document;
  const btns = Array.from(root.querySelectorAll('button, a'));
  const label = (re) => { const b = btns.find(x => re.test(
      (x.innerText || x.textContent || '')));
    return b ? (b.innerText || b.textContent || '').trim() : ''; };
  // Question counter is read BEFORE the return so the completion check
  // can use it: "Question 6 of 7" means the questionnaire is unfinished.
  const qRoot = document.querySelector('.course-player__survey')
             || document.querySelector('.course-player__content')
             || document.body;
  const qText = qRoot ? ((qRoot.innerText || '').slice(0, 900)) : '';
  const qm = qText.match(/question\\s*(\\d+)\\s*(?:\\/|of)\\s*(\\d+)/i);
  const qDone = qm ? parseInt(qm[1], 10) : 0;
  const qTotal = qm ? parseInt(qm[2], 10) : 0;
  return {
    url: location.href,
    kind_hint: /quizzes\\//.test(location.pathname) ? 'quiz'
      : /surveys\\//.test(location.pathname) ? 'survey'
      : /lessons\\//.test(location.pathname) ? 'lesson'
      : /pdfs\\//.test(location.pathname) ? 'pdf'
      : /texts\\//.test(location.pathname) ? 'text' : 'other',
    has_radio: !!root.querySelector('[role="radio"]'),
    has_video: !!document.querySelector('video'),
    has_textarea: !!root.querySelector('textarea'),
    has_input: !!root.querySelector(
      'input[type="text"], input[type="tel"], input:not([type]),'
      + ' [contenteditable="true"]'),
    has_select: !!root.querySelector('select'),
    has_listbox: !!root.querySelector('[role="listbox"], [role="option"]'),
    has_continue: !!label(/continue|complete & continue/i),
    confirm_label: label(/confirm|submit|next|finish|skip/i),
    // COMPLETION MUST BE PROVEN, NEVER GUESSED FROM PROSE.
    // The old regex matched ordinary lesson copy ("your feedback",
    // "Thank you for your patience") and instantly fake-completed the
    // FEEDBACK and CUSTOMER SERVICE lessons. Only signals that the
    // PLATFORM itself emitted count:
    //   - the "Mark Incomplete" control (Thinkific shows it once done)
    //   - a dedicated completion banner for quiz/survey
    //   - a progress counter that reached the end
    completed: (function () {
      // 1) authoritative: Thinkific renders "Mark Incomplete" on a
      //    completed lesson (button/anchor), never in the prose.
      const marker = Array.from(document.querySelectorAll(
          'button, a, [role="button"], [class*="complete"]'))
        .some(e => /mark\\s+incomplete/i.test(
            ((e.innerText || e.value || e.textContent || '') + '').trim()));
      if (marker) return true;
      // 2) quiz / survey completion banner (platform chrome only)
      if (/survey completed|quiz completed|lesson completed/i.test(body)) {
        return true;
      }
      if (/you (have )?completed (this|the) (survey|quiz|lesson)/i.test(body)) {
        return true;
      }
      if (/submission received|survey submitted|survey is complete/i.test(body)) {
        return true;
      }
      // 3) end-of-questionnaire: the "Question N of M" counter shows the
      // CURRENT question index, NOT completion. "Question 6 of 7" means
      // we're ON question 6 (incomplete). Only the results screen
      // (no radios + has CONTINUE) or explicit banners prove done.
      return false;
    })(),
    gated: /prerequisite\\(s\\)? have not yet been completed/i.test(body),
    // the certificate CTA must be a REAL clickable control - a stray
    // sentence in the copy must never look like "course finished"
    certificate_cta: (function () {
      const re = /get\\s*your\\s*certificate|visit\\s*completion\\s*page/i;
      const els = Array.from(document.querySelectorAll(
          'button, a, [role="button"], input[type="submit"]'));
      return els.some(e => re.test(
          ((e.innerText || e.value || e.textContent || '') + '').trim()));
    })(),
    course_done: /congratulations/i.test(body) && /completed the course/i.test(body),
    // PARTIAL PROGRESS: the platform prints counters like "3/5" next to
    // a module or "Question 6 of 7" on a survey. A page that shows a
    // counter whose numerator is below the denominator is NOT done,
    // even when a generic "thank you" string is present.
    progress_counter: (function () {
      const el = document.querySelector('.course-player__proctor-progress');
      const t = el ? ((el.innerText || '').trim()) : '';
      const m = t.match(/(\\d+)\\s*(?:\\/|of)\\s*(\\d+)/i);
      if (m) return {text: t, done: parseInt(m[1], 10),
                      total: parseInt(m[2], 10)};
      return null;
    })(),
    // Course progress percentage from the progress bar element
    course_progress_pct: (function () {
      const el = document.querySelector('.course-progress__percent-complete span');
      if (el) {
        const m = (el.innerText || '').match(/(\\d{1,3})/);
        if (m) return parseInt(m[1], 10);
      }
      return null;
    })(),
    question_counter: qm ? {done: qDone, total: qTotal} : null,
    // the module/lesson list exposes per-module "done/total" counters
    module_progress: (function () {
      const out = [];
      let cur = null;
      const nodes = Array.from(document.querySelectorAll(
        '[class*="chapter-item__header"], [class*="chapter-header"], '
        + 'a[href*="/courses/take/"]'));
      for (const n of nodes) {
        if (n.tagName === 'A') {
          if (cur) {
            cur.total += 1;
            if (/completed/i.test(n.className)
                || n.querySelector('[class*="completed"], [class*="check"]')) {
              cur.done += 1;
            }
          }
        } else {
          const t = (n.innerText || n.textContent || '').trim()
            .replace(/\\s+/g, ' ');
          const m = t.match(/(\\d+)\\s*(?:\\/|of)\\s*(\\d+)/);
          if (t) {
            cur = {title: t, done: m ? parseInt(m[1], 10) : 0,
                   total: m ? parseInt(m[2], 10) : 0};
            out.push(cur);
          }
        }
      }
      return out;
    })(),
  };
}
"""

# MutationObserver wait: resolve the moment the widget appears instead
# of polling on a fixed interval.
MUTATION_WAIT_JS = """
() => new Promise(resolve => {
  const has = () => !!document.querySelector(
    'textarea, input[type="text"], input[type="tel"], input:not([type]),'
    + ' [role="radio"], select');
  if (has()) return resolve(true);
  const mo = new MutationObserver(() => {
    if (has()) { mo.disconnect(); resolve(true); }
  });
  mo.observe(document.documentElement,
            {childList: true, subtree: true, attributes: true});
  setTimeout(() => { mo.disconnect(); resolve(false); }, 15000);
})
"""

# Fill the survey's free-text field in-page: sets the value and fires
# the input/change events Ember listens to, so Confirm enables.
FILL_FIELD_JS = """
(args) => {
  const value = args[0];
  const root = document.querySelector('.course-player__survey')
            || document.querySelector('.course-player__content')
            || document;
  const sels = ['textarea', 'input[type="text"]', 'input[type="tel"]',
                'input:not([type])', 'input'];
  for (const s of sels) {
    const el = root.querySelector(s);
    if (el) {
      el.value = value;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      return s;
    }
  }
  return '';
}
"""

# Any of these answers the survey's location/state question.
NIGERIAN_STATES = [
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa",
    "Benue", "Borno", "Cross River", "Delta", "Ebonyi", "Edo",
    "Ekiti", "Enugu", "Gombe", "Imo", "Jigawa", "Kaduna", "Kano",
    "Katsina", "Kebbi", "Kogi", "Kwara", "Lagos", "Nasarawa",
    "Niger", "Ogun", "Ondo", "Osun", "Oyo", "Plateau", "Rivers",
    "Sokoto", "Taraba", "Yobe", "Zamfara", "Federal Capital Territory",
]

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
async (offset) => {
  const v = document.querySelector('video');
  if (!v) return {ok: false, why: 'no-video'};
  // wait for metadata instead of guessing: a video without duration
  // can neither be seeked nor auto-completed
  if (v.readyState < 1) {
    await new Promise((resolve, reject) => {
      v.addEventListener('loadedmetadata', resolve, {once: true});
      setTimeout(() => reject(new Error('metadata timeout')), 10000);
    }).catch(() => {});
  }
  if (!isFinite(v.duration) || v.duration <= 0) {
    return {ok: false, why: 'no-duration'};
  }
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

# The certificate control lives in the player left panel. The platform
# renders EITHER "GET YOUR CERTIFICATE" (direct link to the issuer
# record) OR "VISIT COMPLETION PAGE" (a link to /completion where the
# GET YOUR CERTIFICATE control lives). Both must be accepted.
CERT_CTA_JS = """
() => {
  // the CTA lives in the LEFT PANEL at the top, above the course modules;
  // match by text OR by a certificate/completion href on any element
  const nodes = Array.from(document.querySelectorAll(
    'a, button, [role="button"], div, span, li, p'));
  const CERT_RE = /get\\s*your\\s*certificate|certificate\\s+of\\s+completion/i;
  const COMPL_RE = /visit\\s*completion\\s*page|go\\s*to\\s*completion\\s*page/i;
  for (const n of nodes) {
    const t = ((n.innerText || n.textContent || '') + '').trim();
    const href = (n.getAttribute('href') || '');
    const low = href.toLowerCase();
    // only the CTA control itself (short label), never a paragraph that
    // merely mentions the certificate
    if (t.length <= 40) {
      if (CERT_RE.test(t)) {
        return {text: t, tag: n.tagName, href, kind: 'certificate'};
      }
      if (COMPL_RE.test(t)) {
        return {text: t, tag: n.tagName, href, kind: 'completion'};
      }
      if (/certificate/i.test(href)) {
        return {text: t, tag: n.tagName, href, kind: 'certificate'};
      }
      if (/\\/completion(\\/?$|\\?)/i.test(low)) {
        return {text: t, tag: n.tagName, href, kind: 'completion'};
      }
    }
  }
  return null;
}
"""

# Per-module progress (title, done, total) + item idents per module.
# The chapter header carries a "3/5" counter: the platform's own view of
# how many lessons in that module are done. A module whose counter is
# below its total is PARTIALLY complete and must be finished.
# IMPORTANT: the sidebar is rendered TWICE on Thinkific. The platform's
# header counter is the ONLY authoritative source - counting DOM anchors
# double-counts. We use the header counter for done/total, and ALSO
# collect the item idents that belong to each module so the recovery
# logic can re-open exactly those items.
MODULE_PROGRESS_JS = """
() => {
  const out = [];
  let cur = null;
  const nodes = Array.from(document.querySelectorAll(
    '[class*="chapter-item__header"], [class*="chapter-header"], '
    + 'a[href*="/courses/take/"]'));
  for (const n of nodes) {
    if (n.tagName === 'A') {
      if (cur) {
        const m = n.href.match(/(\\d+)(?:-[^\\/]+)?$/);
        const ident = m ? m[1] : null;
        // Deduplicate: sidebar renders twice, only add unique idents
        if (ident && !cur.items.some(it => it.ident === ident)) {
          cur.items.push({ident, href: n.href,
                          completed: /completed/i.test(n.className)
                            || !!n.querySelector('[class*="completed"], [class*="check"]')});
        }
      }
    } else {
      const t = (n.innerText || n.textContent || '').trim()
        .replace(/\\s+/g, ' ');
      if (t) {
        // parse the platform's own "3/5" counter out of the header
        const m = t.match(/(\\d+)\\s*(?:\\/|of)\\s*(\\d+)/);
        cur = {title: t,
               done: m ? parseInt(m[1], 10) : 0,
               total: m ? parseInt(m[2], 10) : 0,
               items: []};
        out.push(cur);
      }
    }
  }
  return out;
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
    platform_completed: bool = False


@dataclass
class Outcome:
    ok: bool
    detail: str = ""
    data: dict = field(default_factory=dict)


class ThinkificDriver:
    """Drives one authenticated participant through the YEP course."""

    def __init__(self, page: Page, timeout_ms: int = 60000,
                 log=None, assessment_option: str = "B",
                 solve_captcha=None, db=None, block_assets: bool = False,
                 vpn=None):
        self.page = page
        self.timeout_ms = timeout_ms
        self.log = log or (lambda *a, **k: None)
        self._solve_captcha = solve_captcha
        self._completion_tried = False
        self.db = db
        self._vpn = vpn
        # wrong answers remembered from earlier loops: question -> the
        # answer the platform revealed as correct
        self.memory = db.all_learned() if db is not None else {}
        self.assessment_option = (assessment_option or "B").upper()
        self.participant_name = ""
        self.items: list[LessonItem] = []
        self._fast_nav_ready = False
        self._last_confirm_err = ""
        self._assets_blocked = False
        # Asset blocking is OPT-IN and OFF by default: blocking images
        # prevents the certificate artwork from rendering, which forced a
        # full-page screenshot instead of the artwork-only snip.
        self._asset_blocking_allowed = bool(block_assets)

    # ------------------------------------------------------------------
    # asset blocking control
    # ------------------------------------------------------------------
    async def _block_assets(self, block: bool = True) -> None:
        """Enable/disable asset blocking via route interception.
        
        When enabled, blocks images, fonts, stylesheets, media.
        When disabled, allows all assets through.
        
        Blocking is OPT-IN (`_asset_blocking_allowed`): when off this is a
        no-op, so images/fonts/media always load - the certificate
        artwork must render for the artwork-only snip.
        """
        if not self._asset_blocking_allowed:
            return
        if block and not self._assets_blocked:
            # Block images, fonts, stylesheets, media
            await self.page.route("**/*", lambda route: route.abort() 
                if route.request.resource_type in {"image", "font", "stylesheet", "media", "other"} 
                else route.continue_())
            self._assets_blocked = True
        elif not block and self._assets_blocked:
            # Unblock everything
            await self.page.unroute("**/*")
            self._assets_blocked = False

    def _is_certificate_page(self, url: str) -> bool:
        """Check if URL is a certificate page that needs assets unblocked."""
        if not url:
            return False
        url_lower = url.lower()
        return ("/certificates/" in url_lower or 
                "certificate" in url_lower and "record" in url_lower)

    async def _ensure_assets_unblocked(self) -> None:
        """Ensure assets are unblocked (for certificate pages)."""
        if self._assets_blocked:
            await self._block_assets(False)

    async def _ensure_assets_blocked(self) -> None:
        """Ensure assets are blocked (for regular course pages)."""
        if not self._assets_blocked:
            await self._block_assets(True)

    async def _update_asset_blocking_for_url(self, url: str) -> None:
        """Smart asset blocking based on URL - unblock for certificate pages."""
        is_cert_page = self._is_certificate_page(url)
        if is_cert_page and self._assets_blocked:
            await self._block_assets(False)
        elif not is_cert_page and not self._assets_blocked:
            await self._block_assets(True)

    # ------------------------------------------------------------------
    # low level navigation
    # ------------------------------------------------------------------
    async def _relieve_block(self) -> bool:
        """Cloudflare survived the cookie re-rolls: rotate the egress IP
        through the VPN manager and reload with fresh cookies. A new IP
        draws a new verdict, which is what finally breaks the wave."""
        if self._vpn is None or not self._vpn.switch_on_block:
            return False
        if not await self._is_challenged():
            return False
        res = self._vpn.switch()
        if not res.get("ok"):
            return False
        self.log(f"Cloudflare block relieved by VPN switch "
                 f"({res.get('ip_before')} -> {res.get('ip_after')}); "
                 f"reloading with fresh cookies")
        try:
            await self.page.context.clear_cookies()
        except Exception:
            pass
        try:
            await self.page.reload(wait_until="domcontentloaded",
                                  timeout=self.timeout_ms)
        except Exception:
            return True
        await self._update_asset_blocking_for_url(self.page.url)
        await self._pass_challenge()
        return True

    async def goto(self, url: str, timeout: int | None = None,
                   tries: int = 3) -> str:
        """Navigate with retries - the host is occasionally flaky.

        Each navigation re-rolls Cloudflare's verdict: if the interstitial
        survives the challenge handler, the page is reloaded until it
        clears (a fresh verdict comes with every load).
        """
        timeout = timeout or self.timeout_ms
        last: Exception | None = None
        for attempt in range(tries):
            try:
                await self.page.goto(url, wait_until="domcontentloaded",
                                     timeout=timeout)
                # Check if the survey URL redirected to a lesson/module page
                # (platform redirects away from completed surveys)
                final_url = self.page.url
                if "/surveys/" in url and "/surveys/" not in final_url:
                    # Survey URL redirected away - survey is already complete on platform
                    self.log(f"Survey redirect detected: {url} -> {final_url} (survey already complete)")
                    await self._update_asset_blocking_for_url(final_url)
                    await self._pass_challenge()
                    await self._relieve_block()
                    return final_url
                # Update asset blocking based on new URL
                await self._update_asset_blocking_for_url(final_url)
                await self._pass_challenge()
                await self._relieve_block()
                return final_url
            except Exception as exc:  # noqa: BLE001
                last = exc
                self.log(f"navigation failed ({attempt + 1}/{tries}): {exc}")
                await asyncio.sleep(2 + attempt * 2)
        raise RuntimeError(f"could not load {url}: {last}")

    async def _is_challenged(self, page: Page | None = None) -> bool:
        page = page or self.page
        try:
            body = ((await page.inner_text("body")) or "").lower()
        except Exception:
            return False
        return ("verify you are human" in body
                or "security verification" in body
                or "just a moment" in body)

    async def _pass_challenge(self, page: Page | None = None,
                              max_rounds: int = 8) -> None:
        """Get through Cloudflare's 'Verify you are human' interstitial.

        The verdict is drawn per connection: managed challenges often
        self-resolve in a few seconds, otherwise the cookies are dropped
        and the page reloaded to draw a fresh one. Clicking the widget
        only helps once it has fully rendered, so it stays a last resort.
        """
        page = page or self.page
        for rnd in range(max_rounds):
            if not await self._is_challenged(page):
                return
            if rnd < 2:
                # ~20 s of patience: a clean verdict self-resolves, and a
                # human watching the visible window can click through
                await asyncio.sleep(10000/1000)
                continue
            if rnd == 2 and self._solve_captcha is not None:
                # SeleniumBase CDP solves the managed challenge directly -
                # no cookie reroll needed
                try:
                    await asyncio.wait_for(self._solve_captcha(), timeout=30.0)
                except asyncio.TimeoutError:
                    self.log("solve_captcha timed out after 30s")
                except Exception:
                    pass
                await asyncio.sleep(5000/1000)
                if not await self._is_challenged(page):
                    return
                continue
            try:
                await page.context.clear_cookies()
            except Exception:
                pass
            try:
                await page.reload(wait_until="domcontentloaded",
                                  timeout=self.timeout_ms)
            except Exception:
                return
            await self._update_asset_blocking_for_url(page.url)
            await asyncio.sleep(10000/1000)
        if not await self._is_challenged(page):
            return
        # last resort: let SeleniumBase solve the captcha, then click
        # the rendered widget box and wait it out
        if self._solve_captcha is not None:
            try:
                await asyncio.wait_for(self._solve_captcha(), timeout=30.0)
            except asyncio.TimeoutError:
                self.log("solve_captcha timed out after 30s (last resort)")
            except Exception:
                pass
        for frame in page.frames:
            try:
                el = await frame.frame_element()
                box = await el.bounding_box()
            except Exception:
                continue
            if (box and 100 < box["width"] < 500
                    and 40 < box["height"] < 120):
                try:
                    await page.mouse.click(box["x"] + 24,
                                          box["y"] + box["height"] / 2)
                except Exception:
                    pass
                break
        await asyncio.sleep(5000/1000)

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

    async def page_completed(self) -> bool:
        """Completion via any signal: Mark Incomplete marker OR a
        '... completed' banner (surveys/quizzes have no marker)."""
        try:
            st = await self.page.evaluate(PAGE_STATE_JS)
            if st and st.get("completed"):
                return True
        except Exception:
            pass
        return await self.is_completed()

    async def has_prereq_gate(self) -> bool:
        try:
            return bool(await self.page.evaluate(PREREQ_JS))
        except Exception:
            return False

    async def _dismiss_prereq_modal(self) -> None:
        """Click 'OK, got it' on the prerequisite modal if it is showing."""
        try:
            await self.page.evaluate("""() => {
                const btns = Array.from(document.querySelectorAll(
                    'button, a[role="button"], a'));
                const b = btns.find(x => /^\\s*ok(,|\\s*got it)?\\s*$/i.test(
                    (x.innerText || x.textContent || '').trim()));
                if (b) { b.click(); return true; }
                return false;
            }""")
        except Exception:
            pass

    async def body_text(self) -> str:
        try:
            return clean(await self.page.inner_text("body"))
        except Exception:
            return ""

    # ------------------------------------------------------------------
    # authentication
    # ------------------------------------------------------------------
    async def _open_create_account(self) -> bool:
        """Enter through the site's own link: the sign-in page carries a
        "Create account" button, and that path renders the form without
        tripping the interstitial. Returns True when the form shows."""
        for url in (SIGN_IN, PUBLIC_COURSE):
            try:
                await self.goto(url)
            except Exception:
                continue
            btn = self.page.locator(
                "a:has-text('Create account'), a:has-text('Create an "
                "account'), button:has-text('Create account'), "
                "a:has-text('Sign up'), a:has-text('Register')").first
            if not await btn.count():
                continue
            try:
                await btn.click(timeout=10000)
            except Exception:
                continue
            await asyncio.sleep(1500/1000)
            try:
                await self.page.wait_for_selector(
                    "[name='user[first_name]']", timeout=12000)
                return True
            except PWTimeout:
                continue
        return False

    async def register(self, participant: dict) -> Outcome:
        """Create the participant account on the course platform."""
        p = participant
        # The Cloudflare verdict is drawn per connection: keep navigating
        # (each goto re-rolls) until the sign-up form actually renders.
        # The site's own entry point: open the link, and when the
        # sign-in page comes up click its "Create account" button.
        rendered = await self._open_create_account()
        if not rendered:
            for _ in range(3):
                await self.goto(SIGN_UP)
                try:
                    await self.page.wait_for_selector(
                        "[name='user[first_name]']", timeout=25000)
                    rendered = True
                    break
                except PWTimeout:
                    continue
        if not rendered:
            return Outcome(False, "sign-up form never rendered")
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
        # typed keystrokes, not fill(): reCAPTCHA's behavioural analysis
        # flags values set without keyboard events
        await self.page.type("[name='user[first_name]']",
                            p.get("first_name", ""), delay=25)
        await self.page.type("[name='user[last_name]']",
                            p.get("last_name", ""), delay=25)
        await self.page.type("[name='user[email]']",
                            p.get("email", ""), delay=25)
        await self.page.type("[name='user[password]']",
                            p.get("password", ""), delay=25)
        terms = self.page.locator("[name='user[terms]'][type='checkbox']").first
        if await terms.count() and not await terms.is_checked():
            try:
                await terms.check(timeout=2500)
            except Exception:
                # DOM-level fallback: the checkbox is often custom-rendered
                try:
                    await terms.evaluate("el => { el.checked = true; }")
                    await terms.dispatch_event("click")
                except Exception:
                    pass
        honey = self.page.locator("#confirm-email").first
        if await honey.count():
            try:
                await honey.fill("")
            except Exception:
                pass
        await asyncio.sleep(1200/1000)
        btn = self.page.locator("button.g-recaptcha").first
        if not await btn.count():
            btn = self.page.locator("button[type='submit']:visible").first
        await btn.click(timeout=15000)
        try:
            await self.page.wait_for_url(lambda u: "/users/sign_up" not in u,
                                         timeout=20000)
        except PWTimeout:
            pass
        await asyncio.sleep(1500/1000)
        body = await self.body_text()
        if "MY DASHBOARD" in body.upper() or "/collections" in self.page.url:
            return Outcome(True, f"registered {p.get('email')}",
                           {"url": self.page.url})
        errors = await self.page.evaluate("""() => Array.from(
            document.querySelectorAll('[class*=error],[class*=flash],[role=alert],.alert'))
            .map(e => (e.innerText || '').trim().replace(/\\s+/g, ' '))
            .filter(Boolean).slice(0, 6)""")
        # account already exists -> this participant is a retry: report a
        # distinct outcome so authenticate() goes straight to sign-in
        # instead of burning another registration attempt
        blob = " ".join(errors) + " " + body
        if re.search(r"already (taken|registered|exists)|has already been",
                     blob, re.I):
            return Outcome(False, "email already registered",
                           {"errors": errors, "url": self.page.url,
                            "exists": True})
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
        await asyncio.sleep(800/1000)
        btn = self.page.locator("button.g-recaptcha").first
        if not await btn.count():
            btn = self.page.locator("button[type='submit']:visible").first
        await btn.click(timeout=15000)
        try:
            await self.page.wait_for_url(lambda u: "/users/sign_in" not in u,
                                         timeout=20000)
        except PWTimeout:
            pass
        await asyncio.sleep(1500/1000)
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
        if result.data.get("exists"):
            # onboarding is create-account; sign-in is ONLY for accounts
            # that were created earlier but never reached the certificate
            self.log("account exists; signing in")
            return await self.sign_in(participant)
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

    async def authenticate_reused(self, participant: dict) -> Outcome:
        """For reused credentials: try sign-in first (account should exist);
        if sign-in fails (account never fully created), fall back to register."""
        self.participant_name = participant.get("full_name", "")
        self.log("Reused session: attempting direct sign-in")
        signed = await self.sign_in(participant)
        if signed.ok:
            return signed
        # Sign-in failed - account may have been created but never confirmed.
        # Fall back to registration flow.
        self.log("Sign-in failed for reused creds; falling back to register")
        result = await self.register(participant)
        if result.ok:
            return result
        if result.data.get("exists"):
            # Race: account created between sign-in and register attempts
            self.log("Account exists after all; retrying sign-in")
            return await self.sign_in(participant)
        return Outcome(False, f"sign-in failed: {signed.detail} / register failed: {result.detail}")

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
            await asyncio.sleep(800/1000)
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
            await asyncio.sleep(2500/1000)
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
            await asyncio.sleep(1200/1000)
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
            await asyncio.sleep(800/1000)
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
                await asyncio.sleep(2500/1000)
            res = self.page.locator("a").filter(
                has_text=re.compile(r"youth\s*empowered", re.I)).first
            if await res.count():
                try:
                    await res.click(timeout=10000)
                except Exception:
                    pass
                await asyncio.sleep(2500/1000)
            target = await self._newest_page()
            cta = target.locator(f"a[href*='{ENROL_PATH}']").first
            if await cta.count():
                try:
                    await cta.click(timeout=10000)
                except Exception:
                    pass
                await asyncio.sleep(2000/1000)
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
            await asyncio.sleep(2500/1000)
            if "/courses/take/" in (page.url or ""):
                return

    # ------------------------------------------------------------------
    # curriculum
    # ------------------------------------------------------------------
    async def harvest(self, reload: bool = True) -> list[LessonItem]:
        """Read the ordered curriculum (chapters + lessons) from the player."""
        if reload:
            await self.goto(PLAYER)
            await asyncio.sleep(1200/1000)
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
            it = LessonItem(url=href, kind=kind, ident=ident,
                            title=clean(entry.get("title")),
                            chapter=clean(entry.get("chapter")),
                            dom_index=int(entry.get("dom_index", -1)))
            # DO NOT set platform_completed from harvest - DOM "completed"
            # class is unreliable (shows complete for partial modules).
            # We verify completion ONLY via is_completed() when visiting items.
            items.append(it)
        for i, item in enumerate(items, 1):
            item.index = i
        self.items = items
        self._fast_nav_ready = bool(items)
        return items

    # ------------------------------------------------------------------
    # worker helpers
    # ------------------------------------------------------------------
    async def module_progress(self) -> list[dict]:
        """Per-module (done, total) counters as the platform reports them.

        A module whose counter is below its total is PARTIALLY complete
        ("3/5") - it must be finished before the course can complete.
        """
        try:
            return await self.page.evaluate(MODULE_PROGRESS_JS) or []
        except Exception:
            return []

    async def incomplete_modules(self) -> list[dict]:
        """Only the modules the platform says are still partly unfinished."""
        out = []
        for m in await self.module_progress():
            try:
                done = int(m.get("done") or 0)
                total = int(m.get("total") or 0)
            except Exception:
                continue
            if total > 0 and done < total:
                # collect the item idents that belong to this module
                idents = [it.get("ident") for it in m.get("items", [])
                          if it.get("ident")]
                # ALSO pass the full items array with completed status
                # so the workflow can filter to only incomplete items
                items_with_status = [{"ident": it.get("ident"),
                                      "completed": it.get("completed", False)}
                                     for it in m.get("items", [])
                                     if it.get("ident")]
                out.append({"title": m.get("title", "")[:80],
                            "done": done, "total": total,
                            "idents": idents,
                            "items": items_with_status})
        return out

    async def partial_module_idents(self, module_title: str) -> list[str]:
        """Return the item idents for a specific partial module."""
        for m in await self.module_progress():
            if m.get("title", "").strip() == module_title.strip():
                return [it.get("ident") for it in m.get("items", [])
                        if it.get("ident")]
        return []

    async def fork(self) -> "ThinkificDriver":
        """Create a sibling driver on its own page (same authenticated context)."""
        page = await self.page.context.new_page()
        child = ThinkificDriver(page, timeout_ms=self.timeout_ms, log=self.log,
                                assessment_option=self.assessment_option,
                                db=self.db)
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
                # Update asset blocking for new URL after in-app navigation
                await self._update_asset_blocking_for_url(self.page.url)
                return True
            except Exception:
                self._fast_nav_ready = False
        return False

    # ------------------------------------------------------------------
    # lesson completion
    # ------------------------------------------------------------------
    async def complete_item(self, item: LessonItem,
                            participant: dict) -> Outcome:
        """Complete one item without advancing to the next one.

        Navigation and advancement are separate operations: the caller
        presses CONTINUE exactly once after this succeeds. Re-clicking
        the current sidebar entry reloads its iframe and was the main
        source of stale video frames and 30-second stalls.
        """
        current_kind, current_ident = parse_kind(self.page.url or "")
        if current_ident != item.ident:
            used_app_nav = await self.open_item(item)
            if not used_app_nav:
                await self.goto(item.url)
            await self.wait_content(timeout=3500)
        else:
            # already standing on this item (e.g. resumed after relogin):
            # no navigation wait at all
            pass
        # predictive memory: cache every visited page so later loops
        # read its structure instead of probing live
        if self.db is not None:
            try:
                html = await self.page.content()
                if html:
                    self.db.save_page_html(item.url or self.page.url, html)
            except Exception:
                pass
        if await self.has_prereq_gate():
            # dismiss the "Prerequisite(s) have not yet been completed!"
            # modal ("OK, got it") so the page underneath is usable
            await self._dismiss_prereq_modal()
            return Outcome(False, "prerequisite gate", {"gated": True})
        if await self.is_completed():
            return Outcome(True, "already complete")
        # completion screens (surveys especially) show a "... completed"
        # banner + CONTINUE but no Mark Incomplete marker
        st0 = await self.page.evaluate(PAGE_STATE_JS)
        if st0 and st0.get("completed"):
            old_url = self.page.url or ""
            await self._click_continue()
            # let Ember serve the next item; re-press CONTINUE while the
            # player is still standing on this completion screen
            for _ in range(6):
                await asyncio.sleep(500/1000)
                if (self.page.url or "") != old_url:
                    break
                await self._click_continue()
            _, ended_ident = parse_kind(self.page.url or "")
            return Outcome(True, "completion screen; continued",
                          {"advanced": bool(ended_ident
                                           and ended_ident != item.ident)})
        if item.kind == "lesson":
            out = await self._complete_video(item)
        elif item.kind == "survey":
            out = await self._complete_survey(item, participant)
        elif item.kind == "quiz":
            out = await self._complete_quiz(item)
        else:
            # PDFs and text pages: the human flow just continues past
            # them - click "mark complete" if a control exists, else
            # viewing is the completion (pass-through), never a failure.
            out = await self._complete_plain(item, passthrough=True)
        if out.ok:
            _, ended_ident = parse_kind(self.page.url or "")
            out.data["advanced"] = bool(ended_ident
                                        and ended_ident != item.ident)
        return out

    async def _context_alive(self) -> bool:
        """Check if the browser context/page is still usable."""
        try:
            # Simple evaluation to check if context is alive
            await self.page.evaluate("1")
            return True
        except Exception:
            return False

    async def force_lesson(self, item: LessonItem) -> Outcome:
        """Recovery path for a lesson whose video never reports
        metadata: wait patiently for the player (any frame), play and
        seek it to the end, then fall back to the embed URL and the
        document-wide mark-complete control."""
        if not await self._context_alive():
            return Outcome(False, "browser context closed; cannot recover")
        # EARLY EXIT: if already complete on platform or course 100%
        if getattr(item, "platform_completed", False):
            return Outcome(True, "lesson already complete on platform")
        st = await self.page.evaluate(PAGE_STATE_JS)
        if st and st.get("course_done"):
            return Outcome(True, "lesson already complete (course 100%)")
        if "/completion" in (self.page.url or ""):
            return Outcome(True, "lesson already complete (on completion page)")
        await self.goto(item.url)
        await asyncio.sleep(3)
        # wait up to 24s for a video element; PLAY it first (duration is
        # 0 until play() triggers the load), then wait for metadata
        frame = None
        for _ in range(12):
            for f in list(self.page.frames):
                try:
                    has = await f.evaluate(
                        "() => !!document.querySelector('video')")
                except Exception:
                    continue
                if not has:
                    continue
                try:
                    await f.evaluate("""() => {
                        const v = document.querySelector('video');
                        v.muted = true;
                        const p = v.play();
                        if (p && p.catch) p.catch(() => {});
                    }""")
                except Exception:
                    pass
                for _ in range(6):
                    try:
                        ready = await f.evaluate(
                            "() => { const v = document.querySelector('video');"
                            " return !!(v && v.duration > 0); }")
                    except Exception:
                        ready = False
                    if ready:
                        frame = f
                        break
                    await asyncio.sleep(2)
                if frame is not None:
                    break
            if frame is not None:
                break
            await asyncio.sleep(2)
        if frame is not None:
            try:
                await frame.evaluate(VIDEO_SEEK_JS, 1)
            except Exception:
                pass
            for _ in range(20):
                await asyncio.sleep(2)
                if await self.page_completed():
                    return Outcome(True, "video completed (recovery)")
                try:
                    ended = await frame.evaluate(
                        "() => { const v = document.querySelector('video');"
                        " return v ? v.ended : false; }")
                except Exception:
                    ended = False
                if ended:
                    await asyncio.sleep(2)
                    if await self.page_completed():
                        return Outcome(True, "video completed (recovery)")
                    break
        # the embed never initialised on the lesson page: open it
        # directly and play it through
        try:
            src = await self.page.evaluate("""() => {
                const f = Array.from(document.querySelectorAll('iframe'))
                    .find(x => /wistia|embed|video/i.test(x.src || ''));
                return f ? f.src : ''; }""")
        except Exception:
            src = ""
        if src:
            try:
                await self.page.goto(src, wait_until="domcontentloaded",
                                     timeout=30000)
                try:
                    await self.page.evaluate("""() => {
                        const v = document.querySelector('video');
                        if (v) { v.muted = true;
                          const p = v.play();
                          if (p && p.catch) p.catch(() => {}); } }""")
                except Exception:
                    pass
                for _ in range(12):
                    ready = await self.page.evaluate(
                        "() => { const v = document.querySelector('video');"
                        " return !!(v && v.duration > 0); }")
                    if ready:
                        break
                    await asyncio.sleep(2)
                await self.page.evaluate("""() => {
                    const v = document.querySelector('video');
                    if (v) { v.play();
                      if (v.duration) v.currentTime =
                          Math.max(0, v.duration - 1); } }""")
                for _ in range(20):
                    await asyncio.sleep(2)
                    done = await self.page.evaluate(
                        "() => { const v = document.querySelector('video');"
                        " return v ? (v.ended || !v.duration) : false; }")
                    if done:
                        break
            except Exception:
                pass
            try:
                await self.goto(item.url)
                await asyncio.sleep(2)
            except Exception:
                pass
        # VERIFY the item is actually complete on the platform
        if await self.page_completed():
            return Outcome(True, "video completed (recovery)")
        # mark-complete control anywhere on the document
        try:
            clicked = await self.page.evaluate("""() => {
                const nodes = Array.from(document.querySelectorAll(
                    'button, a[role="button"], input[type="submit"]'));
                const b = nodes.find(x =>
                    /mark\\s*(as\\s*)?complete/i.test(
                        (x.innerText || x.value || '')));
                if (b && !b.disabled) { b.click(); return true; }
                return false; }""")
        except Exception:
            clicked = False
        if clicked:
            await asyncio.sleep(2)
            if await self.page_completed():
                return Outcome(True, "marked complete (recovery)")
        if await self.is_completed():
            return Outcome(True, "already complete on platform (recovery)")
        return Outcome(False, "video metadata unavailable (recovery)")

    async def force_survey(self, item: LessonItem,
                           participant: dict) -> Outcome:
        """Recovery path: reload the survey and walk EVERY question to
        the end (answer or skip), so the gated modules downstream open
        instead of the chain ping-ponging between them."""
        if not await self._context_alive():
            return Outcome(False, "browser context closed; cannot recover")
        answers = self._answers(participant)
        await self.goto(item.url)
        # Wait patiently for the survey widget to fully render
        await asyncio.sleep(5)
        # Wait for the survey widget to actually appear
        frame, state = await self._survey_target()
        if not state or (not state.get("choices")
                         and not state.get("hasTextarea")
                         and not state.get("selects")
                         and not state.get("hasInput")):
            # Try one more time with longer wait
            self.log("Survey widget not found, waiting longer...")
            await asyncio.sleep(10)
            frame, state = await self._survey_target()
        if not state or (not state.get("choices")
                         and not state.get("hasTextarea")
                         and not state.get("selects")
                         and not state.get("hasInput")):
            return Outcome(False, "survey widget never rendered in recovery")
        self.log(f"Survey recovery: widget found, walking {len(state.get('choices') or [])} questions")
        expected_total = 0
        last_done = 0
        walked = 0
        qc0 = state.get("question") or {}
        if qc0.get("total"):
            expected_total = int(qc0.get("total") or 0)
            last_done = int(qc0.get("done") or 0)
        for _ in range(40):
            st = await self.page.evaluate(PAGE_STATE_JS)
            if st and st.get("completed"):
                await self._click_continue()
                return Outcome(True, "survey completed (recovery)")
            if await self.page_completed():
                return Outcome(True, "survey completed (recovery)")
            # Re-acquire the live widget each iteration
            frame, state = await self._survey_target()
            if not state or (not state.get("choices")
                             and not state.get("hasTextarea")
                             and not state.get("selects")
                             and not state.get("hasInput")):
                await self._click_continue()
                if await self.page_completed():
                    return Outcome(True, "survey completed (recovery)")
                # PARTIAL PROGRESS: the widget vanished before the counter
                # reached the total -> the survey is NOT complete.
                if expected_total and last_done < expected_total:
                    self.log(f"Survey recovery: widget cleared at "
                             f"{last_done}/{expected_total} - incomplete")
                    return Outcome(False,
                                   f"survey recovery stopped at "
                                   f"{last_done}/{expected_total}")
                return Outcome(True, "survey widget cleared (recovery)")
            qc = state.get("question") or {}
            if qc.get("total"):
                expected_total = int(qc.get("total") or 0)
            if qc.get("done"):
                last_done = max(last_done, int(qc.get("done") or 0))
            if state.get("selects"):
                await self._answer_select(frame, state["selects"])
            elif state.get("hasTextarea") or state.get("hasInput"):
                skipped = await frame.evaluate("""() => {
                    const b = Array.from(document.querySelectorAll(
                        'button, a')).find(x => /skip/i.test(
                        x.innerText || ''));
                    if (b && !b.disabled) { b.click(); return true; }
                    return false; }""")
                if not skipped:
                    value = self._text_answer(state.get("text", ""), answers)
                    await frame.evaluate(FILL_FIELD_JS, [value])
            else:
                choices = state.get("choices") or []
                hit = self._survey_choice(choices,
                                          state.get("text", ""), answers)
                choice = hit or (choices[0] if choices else None)
                if choice is None:
                    break
                try:
                    await frame.evaluate("""(idx) => {
                        const el = document.querySelectorAll(
                            '[role="radio"]')[idx];
                        if (el) { el.click(); return true; }
                        return false; }""", choice["idx"])
                except Exception:
                    break
            await asyncio.sleep(300/1000)
            await self._confirm(frame, prefer_skip=True)
            await asyncio.sleep(300/1000)
            walked += 1
            # After each question, check if survey is actually complete on platform
            if await self.page_completed():
                return Outcome(True, "survey completed (recovery)")
        # Final verification: ensure survey is actually complete on platform
        if await self.page_completed():
            return Outcome(True, "survey completed (recovery)")
        # The platform may have registered the survey and navigated away:
        # reload the survey URL once - if it now redirects to ANY other
        # item, the survey is complete on the platform (goto() detects the
        # redirect and returns the final URL).
        try:
            final_url = await self.goto(item.url)
            if "/surveys/" not in (final_url or ""):
                return Outcome(True, "survey complete (recovery) - platform "
                               "redirected to the next item")
        except Exception:
            pass
        if await self.page_completed():
            return Outcome(True, "survey completed (recovery)")
        # If widget cleared but page says complete, accept it
        final = await self.page.evaluate(SURVEY_STATE_JS)
        fq = (final or {}).get("question") or {}
        if fq.get("total"):
            expected_total = int(fq.get("total") or 0)
        if fq.get("done"):
            last_done = max(last_done, int(fq.get("done") or 0))
        cleared = (not final or (not final.get("choices")
                                 and not final.get("hasTextarea")
                                 and not final.get("selects")
                                 and not final.get("hasInput")))
        if cleared:
            if expected_total and last_done < expected_total:
                self.log(f"Survey recovery: cleared at {last_done}/"
                         f"{expected_total} - incomplete")
                return Outcome(False,
                               f"survey recovery stopped at "
                               f"{last_done}/{expected_total}")
            return Outcome(True, "survey widget cleared (recovery)")
        # PARTIAL PROGRESS: still showing questions but the counter says
        # fewer than the total were answered -> not complete.
        if expected_total and last_done < expected_total:
            return Outcome(False,
                           f"survey recovery incomplete "
                           f"({last_done}/{expected_total} answered)")
        return Outcome(True, f"survey walked ({walked} questions, recovery)")

    async def _click_continue(self) -> bool:
        """Press CONTINUE once, without clicking quiz NEXT by accident.

        The course player lives in an iframe: a completion-screen
        CONTINUE that only exists inside the frame must still be found,
        otherwise a survey "completes" but the player never leaves the
        survey page - the survey<->module ping-pong loop.
        """
        frames = [self.page.main_frame]
        frames += [f for f in self.page.frames
                   if f is not self.page.main_frame]
        for fr in frames:
            try:
                clicked = await fr.evaluate("""() => {
                    const root = document.querySelector(
                        '.course-player__content')
                                  || document.querySelector('main')
                                  || document;
                    const btns = Array.from(root.querySelectorAll(
                        'button, a[role="button"], a'));
                    const b = btns.find(x => /continue|complete & continue/i.test(
                        (x.innerText || x.textContent || '')));
                    if (!b) return false;
                    b.click();
                    return true;
                }""")
            except Exception:
                continue
            if clicked:
                return True
        return False

    async def advance(self) -> bool:
        """Advance once and wait for Ember to serve the next item.

        The wait is generous: a completion-screen CONTINUE can take a
        few seconds to re-render the player, and judging it "not
        advanced" too early is what made the chain bounce between a
        finished survey and the next module.
        """
        old_url = self.page.url or ""
        clicked = await self._click_continue()
        if clicked:
            try:
                await self.page.wait_for_function(
                    "(old) => location.href !== old", arg=old_url,
                    timeout=4000)
            except PWTimeout:
                pass
        return (self.page.url or "") != old_url

    # -- video ----------------------------------------------------------
    async def _video_frame(self):
        """Return the frame that actually owns a <video> element.

        Course-player iframes are replaced during Ember navigation. An
        API-URL match alone can therefore select a stale, empty frame;
        checking the element first avoids waiting on that frame forever.
        """
        for frame in list(self.page.frames):
            if frame == self.page.main_frame:
                continue
            try:
                if await frame.evaluate(
                        "() => !!document.querySelector('video')"):
                    return frame
            except Exception:
                continue
        for frame in list(self.page.frames):
            if "/api/course_player/v2/contents/" in (frame.url or ""):
                return frame
        return self.page.main_frame

    async def _complete_video(self, item: LessonItem) -> Outcome:
        state: dict = {}
        frame = self.page.main_frame
        for attempt in range(2):
            deadline = time.time() + (20 if attempt == 0 else 15)
            while time.time() < deadline:
                # Refresh the frame on every poll: Ember replaces it when
                # moving between lessons.
                frame = await self._video_frame()
                try:
                    state = await frame.evaluate(VIDEO_STATE_JS)
                except Exception:
                    state = {}
                if state.get("ok") and state.get("duration"):
                    break
                # duration stays 0 until play() triggers the load
                try:
                    await frame.evaluate("""() => {
                        const v = document.querySelector('video');
                        if (v) { v.muted = true;
                          const p = v.play();
                          if (p && p.catch) p.catch(() => {}); } }""")
                except Exception:
                    pass
                await asyncio.sleep(0.2)
            if state.get("ok") and state.get("duration"):
                break
            if attempt == 0:
                await self.goto(item.url)
                await self.wait_content(timeout=5000)
        if not (state.get("ok") and state.get("duration")):
            return Outcome(False, "video metadata unavailable",
                           {"state": state})
        try:
            seeked = await frame.evaluate(VIDEO_SEEK_JS, 1)
            if not seeked.get("ok"):
                return Outcome(False,
                               f"seek failed: {seeked.get('why', 'unknown')}")
        except Exception as exc:
            return Outcome(False, f"seek failed: {exc}")
        if await self._await_completion(15000):
            return Outcome(True, "video completed",
                           {"duration": state.get("duration")})
        try:
            await frame.evaluate("""() => {
              const v = document.querySelector('video');
              if (!v) return;
              try { v.currentTime = v.duration; } catch (e) {}
              try { v.dispatchEvent(new Event('ended')); } catch (e) {}
            }""")
        except Exception:
            pass
        if await self._await_completion(8000):
            return Outcome(True, "video completed (ended event)",
                           {"duration": state.get("duration")})
        return Outcome(False, "video did not report completion",
                       {"duration": state.get("duration")})

    async def _await_completion(self, timeout: int) -> bool:
        deadline = time.time() + timeout / 1000
        while time.time() < deadline:
            if await self.is_completed():
                return True
            await asyncio.sleep(0.15)
        return False

    # -- plain (text / pdf) --------------------------------------------
    async def _complete_plain(self, item: LessonItem,
                              passthrough: bool = False) -> Outcome:
        # EARLY EXIT: if already complete on platform or course 100%
        if getattr(item, "platform_completed", False):
            return Outcome(True, "item already complete on platform")
        st = await self.page.evaluate(PAGE_STATE_JS)
        if st and st.get("course_done"):
            return Outcome(True, "item already complete (course 100%)")
        if "/completion" in (self.page.url or ""):
            return Outcome(True, "item already complete (on completion page)")
        try:
            label = await self.page.evaluate(MARK_COMPLETE_JS) or ""
        except Exception:
            label = ""
        if label:
            btn = self.page.locator(
                "button, a[role='button'], input[type='submit']").filter(
                has_text=re.compile(re.escape(label), re.I)).first
            try:
                await btn.click(timeout=10000)
            except Exception:
                pass
            if await self._await_completion(12000):
                return Outcome(True, f"marked complete via '{label}'")
        if await self.is_completed():
            return Outcome(True, "already complete")
        if passthrough:
            return Outcome(True, "viewed; pass-through (no control needed)",
                           {"buttons": await self._buttons()})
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
        """Answer each quiz question in-page and advance exactly once.

        Flow observed in the recorded human run: select radio -> CONFIRM
        -> NEXT (more questions) -> ... -> CONTINUE (registers the quiz).
        Answers are matched against the learned-answer memory by the real
        question prompt; a wrong answer reveals the correct choice, which
        is stored for every later loop.
        """
        # EARLY EXIT: if the quiz is already completed on the platform,
        # or we're on the completion page (course 100% done), don't try
        # to render the quiz - it will timeout.
        if getattr(item, "platform_completed", False):
            return Outcome(True, "quiz already complete on platform")
        st = await self.page.evaluate(PAGE_STATE_JS)
        if st and st.get("course_done"):
            return Outcome(True, "quiz already complete (course 100%)")
        if "/completion" in (self.page.url or ""):
            return Outcome(True, "quiz already complete (on completion page)")

        # FAST PRE-CHECK: before the wait, see if we're already on a
        # quiz results/completion screen (no radios, has CONTINUE or "completed").
        # This avoids the full timeout for quizzes that are already done.
        quick = await self.page.evaluate("""() => {
            const root = document.querySelector('.course-player__quiz')
                          || document.querySelector('.course-player__content')
                          || document.body;
            const bodyText = (document.body.innerText || '').toLowerCase();
            return {
                hasRadio: !!root.querySelector('[role="radio"]'),
                hasPrompt: !!document.querySelector('.course-player__quiz__prompt'),
                hasContinue: !!Array.from(root.querySelectorAll('button, a'))
                    .find(b => /continue|complete & continue/i.test(b.innerText || '')),
                completed: /quiz completed|quiz finished|results|your results/i.test(bodyText),
                url: location.href
            };
        }""")
        if quick and not quick["hasRadio"] and not quick["hasPrompt"] \
                and (quick["hasContinue"] or quick["completed"]):
            self.log(f"quiz {item.ident}: already on results screen, continuing")
            await self._click_continue()
            await asyncio.sleep(1)
            return Outcome(True, "quiz already complete (results screen)")

        last_prompt = ""
        repeats = 0
        picked = "none"
        # 16 iterations max (matches successful checkpoint 115c122)
        for _ in range(16):
            # wait for the question to render - Ember mounts the radios
            # asynchronously after navigation; reading too early sees none.
            # (Do NOT match 'certificate' in body text: the sidebar nav
            # contains it and would satisfy the wait before radios exist.)
            # Increased timeout to 15s for slow connections
            try:
                await self.page.wait_for_function(
                    """() => document.querySelectorAll(
                        '.course-player__quiz [role="radio"]').length > 0
                        || document.querySelector(
                            '.course-player__quiz__prompt')""",
                    timeout=15000)
            except PWTimeout:
                pass
            q = await self.page.evaluate("""() => {
                const prompt = document.querySelector(
                    '.course-player__quiz__prompt');
                const counter = document.querySelector(
                    '.course-player__proctor-progress');
                return {
                    prompt: prompt ? (prompt.innerText || '').trim()
                                      .replace(/\\s+/g, ' ').slice(0, 160) : '',
                    counter: counter ? (counter.innerText || '').trim() : '',
                    choices: Array.from(document.querySelectorAll(
                        '[role="radio"]')).map((el, i) => ({
                            idx: i,
                            letter: ((el.querySelector(
                                '[class*="choice-letter"]') || {}).innerText
                                || '').trim().toUpperCase(),
                            text: (el.innerText || '').trim()
                                  .replace(/\\s+/g, ' ').slice(0, 160),
                            checked: el.getAttribute('aria-checked') === 'true',
                        })),
                };
            }""")
            if q is None or not q["choices"]:
                # results screen: no radios left. If a CONTINUE button is
                # present, the quiz is done - press it once; the platform
                # registers completion on that click, not before.
                st_now = await self.page.evaluate(PAGE_STATE_JS)
                if st_now and (st_now.get("completed")
                               or st_now.get("has_continue")):
                    self.log(f"quiz {item.ident}: results screen; "
                             f"continuing")
                    await self._click_continue()
                    return Outcome(True, "quiz finished (results screen)")
                self.log(f"quiz {item.ident}: no choices; counter="
                         f"{q.get('counter') if q else '?'} url={self.page.url}")
                # Wait and retry - could be a transitional state
                await asyncio.sleep(1)
                continue
            prompt = q["prompt"] or q["counter"]
            choices = q["choices"]
            self.log(f"quiz {item.ident} Q[{q['counter']}] prompt="
                     f"{prompt[:60]!r} choices={len(choices)}")

            # learned answer wins: match memory key to this prompt
            target = None
            mem_answer = None
            for question, answer in self.memory.items():
                qn = question.lower()
                pn = prompt.lower()
                if prompt and (qn[:60] in pn or pn[:60] in qn):
                    mem_answer = answer
                    break
            if mem_answer:
                for c in choices:
                    if mem_answer.lower() in c["text"].lower():
                        target = c
                        break
            if target is None:
                target = self._quiz_choice(choices,
                                           self._default_quiz_option())
            if target is not None:
                picked = target["text"][:40]
                # DOM click + verification: Playwright actionability was
                # the source of multi-second stalls here
                await self.page.evaluate("""(idx) => {
                    const el = document.querySelectorAll('[role="radio"]')[idx];
                    if (el) el.click();
                }""", target["idx"])
                await asyncio.sleep(0.15)
                checked = await self.page.evaluate("""(idx) => {
                    const el = document.querySelectorAll('[role="radio"]')[idx];
                    return !!(el && el.getAttribute('aria-checked') === 'true');
                }""", target["idx"])
                if not checked:
                    await self.page.evaluate("""(idx) => {
                        const el = document.querySelectorAll(
                            '[role="radio"]')[idx];
                        if (el) el.dispatchEvent(new MouseEvent(
                            'click', {bubbles: true}));
                    }""", target["idx"])
                    await asyncio.sleep(0.15)

            # DEDUPLICATION: Ember re-render shows same prompt twice.
            # If prompt is identical to last processed prompt, learn the
            # already-checked choice and STILL CONFIRM (do not skip).
            repeats = repeats + 1 if prompt == last_prompt else 0
            last_prompt = prompt
            if repeats and prompt:
                # stuck: the checked choice is the platform's answer
                for c in choices:
                    if c.get("checked"):
                        self.memory[prompt] = c["text"]
                        if self.db is not None:
                            try:
                                self.db.remember_answer(prompt, c["text"])
                            except Exception:
                                pass
                        break

            # LEARN FROM PLATFORM FEEDBACK: After CONFIRM, if the answer was wrong,
            # the platform highlights the correct one. Capture it for next time.
            # This runs after CONFIRM but before advancing to next question.

            confirmed = await self._confirm()
            self.log(f"quiz {item.ident} Q[{q['counter']}] picked="
                     f"{picked!r} confirm={'ok' if confirmed else 'FAIL'}")
            if not confirmed:
                # If confirm failed, try to advance anyway and continue
                self.log(f"quiz {item.ident}: CONFIRM failed, attempting to advance...")
                await self._advance_quiz()
                await asyncio.sleep(0.5)
                # Don't break - continue to next question
                continue
            await asyncio.sleep(0.2)
            
            # LEARN FROM PLATFORM FEEDBACK: After CONFIRM, check if answer was wrong
            # and platform revealed the correct one. Capture for next attempts.
            try:
                correct_from_feedback = await self.page.evaluate("""() => {
                    // Look for platform feedback showing correct answer
                    const feedback = document.querySelector(
                        '[class*="correct"], [class*="right-answer"], [class*="answer-reveal"]');
                    if (feedback) {
                        const text = (feedback.innerText || '').trim();
                        // Also check for radio that's now marked as correct
                        const correctRadio = document.querySelector(
                            '[role="radio"][aria-checked="true"][class*="correct"], ' +
                            '[role="radio"][class*="correct"], ' +
                            '[role="radio"][data-correct="true"]');
                        return text || (correctRadio ? (correctRadio.innerText || '').trim() : '');
                    }
                    // Check for "Incorrect" / "Wrong" feedback with correct answer shown
                    const bodyText = (document.body.innerText || '').toLowerCase();
                    if (/incorrect|wrong answer|try again/i.test(bodyText)) {
                        const correctEl = document.querySelector(
                            '[class*="correct-answer"], [class*="right-answer"], ' +
                            '[class*="correct-choice"], .quiz-feedback--correct');
                        if (correctEl) return (correctEl.innerText || '').trim();
                    }
                    return '';
                }""")
                if correct_from_feedback and prompt:
                    # Store the correct answer for future attempts
                    self.memory[prompt] = correct_from_feedback
                    if self.db is not None:
                        try:
                            self.db.remember_answer(prompt, correct_from_feedback)
                        except Exception:
                            pass
                    self.log(f"quiz {item.ident}: LEARNED correct answer from feedback: "
                             f"{correct_from_feedback[:60]!r}")
            except Exception:
                pass
            
            # Check if quiz completed on platform
            if await self.page_completed():
                self.log(f"quiz {item.ident}: completed after confirm")
                return Outcome(True, f"quiz answered ({picked})",
                               {"choice": picked})
            # CONFIRM served the next question or showed NEXT/CONTINUE
            await self._advance_quiz()
            # NO extra sleep here - the wait_for_function at loop top
            # handles waiting for the next question to render
        # Tail: press CONTINUE to register completion (matches checkpoint 115c122)
        await self._click_continue()
        self.log(f"quiz {item.ident}: tail continue pressed")
        return Outcome(True, f"quiz answered ({picked})",
                       {"choice": picked})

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
    async def _survey_target(self):
        """Locate the rendered survey widget.

        The Ember survey renders asynchronously and - on some pages -
        inside a nested frame. Poll the main document and every frame
        for up to ~30 s and return (frame, state).
        """
        state: dict = {}
        # Increase attempts and add delays to handle slow-loading surveys
        for _ in range(12):
            # MutationObserver wait: the widget resolves the moment it
            # appears - no fixed-interval polling
            try:
                await self.page.evaluate(MUTATION_WAIT_JS)
            except Exception:
                pass
            state = await self.page.evaluate(SURVEY_STATE_JS)
            if state and (state.get("choices") or state.get("hasTextarea")
                         or state.get("selects") or state.get("hasInput")):
                return self.page.main_frame, state
            for frame in self.page.frames:
                if frame == self.page.main_frame:
                    continue
                try:
                    await frame.evaluate(MUTATION_WAIT_JS)
                    st = await frame.evaluate(SURVEY_STATE_JS)
                except Exception:
                    continue
                if st and (st.get("choices") or st.get("hasTextarea")
                           or st.get("selects") or st.get("hasInput")):
                    return frame, st
            await asyncio.sleep(2)  # Wait longer between attempts
        # If still not found, try a full page reload
        self.log("Survey target not found, reloading page...")
        await self.goto(self.page.url)
        await asyncio.sleep(3)
        # Try one more time after reload
        state = await self.page.evaluate(SURVEY_STATE_JS)
        if state and (state.get("choices") or state.get("hasTextarea")
                      or state.get("selects") or state.get("hasInput")):
            return self.page.main_frame, state
        for frame in self.page.frames:
            if frame == self.page.main_frame:
                continue
            try:
                st = await frame.evaluate(SURVEY_STATE_JS)
            except Exception:
                continue
            if st and (st.get("choices") or st.get("hasTextarea")
                       or st.get("selects") or st.get("hasInput")):
                return frame, st
        return self.page.main_frame, state

    async def _complete_survey(self, item: LessonItem,
                               participant: dict) -> Outcome:
        answers = self._answers(participant)
        self._last_confirm_err = ""
        # completion screen first: "Survey completed" + CONTINUE, no widget
        st0 = await self.page.evaluate(PAGE_STATE_JS)
        if st0 and st0.get("completed"):
            await self._click_continue()
            return Outcome(True, "survey completion screen; continued")
        if await self.page_completed():
            return Outcome(True, "survey already complete")
        frame, state = await self._survey_target()
        if not state or (not state.get("choices")
                         and not state.get("hasTextarea")
                         and not state.get("selects")
                         and not state.get("hasInput")):
            # half-rendered or completion screen: wait longer for survey to load
            await self.goto(item.url)
            await asyncio.sleep(2)  # reduced from 5s to 2s
            st1 = await self.page.evaluate(PAGE_STATE_JS)
            if st1 and st1.get("completed"):
                await self._click_continue()
                return Outcome(True, "survey completion screen; continued")
            frame, state = await self._survey_target()
        if not state or (not state.get("choices")
                         and not state.get("hasTextarea")
                         and not state.get("selects")
                         and not state.get("hasInput")):
            return Outcome(False, "survey widget never rendered")
        # Wait a bit more for the widget to fully stabilize before answering
        await asyncio.sleep(1)  # reduced from 2s to 1s
        answered = 0
        steps: list[str] = []
        last_prompt = ""
        repeats = 0
        question_number = 0
        # PARTIAL PROGRESS: the platform's own "Question X of Y" counter
        # tells us how many questions the survey really has. Without it a
        # survey answered 6 of 7 looks identical to a finished one.
        expected_total = 0
        last_done = 0
        qc = state.get("question") if state else None
        if qc and qc.get("total"):
            expected_total = int(qc.get("total") or 0)
            last_done = int(qc.get("done") or 0)
        # the final "Let's hear from you" survey: input-field questions
        # are SKIPPED (the survey offers a skip option) instead of being
        # filled with the stored phone number
        final_survey = ("hear from you" in (item.title or "").lower()
                        or "hear-from-you" in (item.url or ""))
        for _ in range(40):
            prompt = state.get("text", "")
            skip_input = final_survey and (state.get("hasTextarea")
                                           or state.get("hasInput"))
            # Track question number for final survey
            if not skip_input and (state.get("choices") or state.get("hasTextarea") or state.get("hasInput") or state.get("selects")):
                question_number += 1
            self.db.log(
                f"survey [{item.ident}] prompt={prompt[:70]!r} "
                f"sel={bool(state.get('selects'))} "
                f"ta={bool(state.get('hasTextarea'))} "
                f"inp={bool(state.get('hasInput'))} "
                f"choices={len(state.get('choices') or [])} "
                f"final={final_survey} skip_input={skip_input} qnum={question_number}")
            if state.get("selects"):
                # location/state dropdowns: any Nigerian state answers
                await self._answer_select(frame, state["selects"])
            elif skip_input:
                pass  # input-field question on the final survey: SKIP it
            elif state.get("hasTextarea") or state.get("hasInput"):
                value = self._text_answer(prompt, answers)
                # DOM-level fill: locator actionability kept missing the
                # field, so set the value in-page and fire the events
                filled = await frame.evaluate(FILL_FIELD_JS, [value])
                if not filled:
                    return Outcome(False,
                                   "no fillable field on survey page",
                                   {"answered": answered})
                await asyncio.sleep(250/1000)
            else:
                choices = state.get("choices") or []
                choice = self._survey_choice(choices, prompt, answers)
                if choice is None:
                    # unknown question: answer cyclically - a wrong
                    # answer sticks and reveals the right one on retry
                    choice = (choices[repeats % len(choices)]
                              if choices else None)
                    if choice is None:
                        break
                # a wrong answer sticks on the same question and the
                # survey reveals the right one - adapt and re-answer
                if repeats:
                    checked = [c for c in choices if c.get("checked")]
                    choice = (checked[0] if checked
                              else choices[(choice["idx"] + repeats)
                                          % len(choices)])
                try:
                    clicked = await frame.evaluate("""(idx) => {
                        const el = document.querySelectorAll(
                            '[role="radio"]')[idx];
                        if (el) { el.click(); return true; }
                        return false;
                    }""", choice["idx"])
                    if not clicked:
                        await frame.locator('[role="radio"]').nth(
                            choice["idx"]).click(timeout=2000)
                except Exception:
                    break
            # Skip questions we have no fixed answer for (the platform
            # reveals the right one on retry); fixed/text/select answers
            # always CONFIRM. SKIP still counts as an answer and lets the
            # survey advance - a survey is only "skipped" when it never
            # renders at all.
            fixed = self._survey_choice(state.get("choices") or [],
                                        prompt, answers) is not None \
                or state.get("hasTextarea") or state.get("hasInput") \
                or state.get("selects")
            confirmed = await self._confirm(frame,
                                            prefer_skip=(not fixed)
                                            or skip_input)
            if not confirmed and skip_input:
                # last resort for input-field questions: click the
                # survey's own SKIP control directly
                confirmed = await frame.evaluate("""() => {
                    const b = Array.from(document.querySelectorAll(
                        'button, a')).find(x => /skip/i.test(
                        x.innerText || ''));
                    if (b && !b.disabled) { b.click(); return true; }
                    return false; }""")
            kind = ("sel" if state.get("selects")
                    else "ta" if state.get("hasTextarea") else "radio")
            steps.append(kind + f"#confirm={'ok' if confirmed else 'fail'}")
            self.db.log(
                f"survey [{item.ident}] step kind={kind} "
                f"confirmed={confirmed} prompt={prompt[:60]!r}")
            if not confirmed:
                # CONFIRM failed - retry the SAME question (don't skip)
                self.log(f"CONFIRM failed for '{prompt[:50]}', retrying...")
                await asyncio.sleep(0.5)
                continue
            answered += 1
            await asyncio.sleep(200/1000)
            if await self.page_completed():
                return Outcome(True, f"survey answered ({answered} questions)",
                               data={"answered": answered,
                                     "required": expected_total,
                                     "counter_done": max(last_done, answered),
                                     "counter_total": expected_total})
            
            # BOUNCE CHECK DURING SURVEY: after each CONFIRM, check if we got
            # redirected away from the survey (e.g., "get to know you" bouncing)
            current_kind, current_ident = parse_kind(self.page.url or "")
            fully_answered = bool(expected_total) and (
                answered >= expected_total or last_done >= expected_total)
            if current_kind == "survey" and current_ident == item.ident:
                # Still on the same survey - good, continue
                pass
            elif current_kind == "survey" and current_ident != item.ident:
                if fully_answered:
                    # every question answered and the platform moved us to
                    # ANOTHER survey: this one is registered complete
                    return Outcome(
                        True,
                        f"survey answered ({answered} questions), platform "
                        f"moved on to survey {current_ident}",
                        data={"answered": answered,
                              "required": expected_total,
                              "counter_done": max(last_done, answered),
                              "counter_total": expected_total})
                # Redirected to a DIFFERENT survey - bounce detected!
                self.log(f"Survey bounce detected: redirected from "
                         f"{item.ident} to {current_ident} - re-navigating")
                await self.goto(item.url)
                await asyncio.sleep(1)
                frame, state = await self._survey_target()
                if not state or (not state.get("choices")
                                 and not state.get("hasTextarea")
                                 and not state.get("selects")
                                 and not state.get("hasInput")):
                    self.log(f"Survey {item.ident} widget not found after bounce recovery")
                    break
                continue
            else:
                # Redirected away from survey entirely (module page, etc.)
                if fully_answered:
                    # every question answered and the platform advanced:
                    # the redirect IS the completion signal - do NOT bounce
                    # back to the survey (that was the ping-pong loop)
                    return Outcome(
                        True,
                        f"survey answered ({answered} questions), platform "
                        f"advanced to the next item",
                        data={"answered": answered,
                              "required": expected_total,
                              "counter_done": max(last_done, answered),
                              "counter_total": expected_total})
                self.log(f"Survey {item.ident} bounced away from survey "
                         f"page - re-navigating")
                await self.goto(item.url)
                await asyncio.sleep(1)
                frame, state = await self._survey_target()
                if not state or (not state.get("choices")
                                 and not state.get("hasTextarea")
                                 and not state.get("selects")
                                 and not state.get("hasInput")):
                    self.log(f"Survey {item.ident} widget not found after bounce recovery")
                    break
                continue
            
            # re-acquire the LIVE widget: after an Ember re-render the
            # old frame stays detached and keeps serving the stale page
            frame, state = await self._survey_target()
            if not state or (not state.get("choices")
                             and not state.get("hasTextarea")
                             and not state.get("selects")
                             and not state.get("hasInput")):
                break
            # refresh the expected question total whenever the platform
            # exposes one ("Question 6 of 7")
            qc = state.get("question") or {}
            if qc.get("total"):
                new_total = int(qc.get("total") or 0)
                if new_total != expected_total:
                    self.log(f"survey [{item.ident}] expects "
                             f"{new_total} questions "
                             f"(was {expected_total})")
                    expected_total = new_total
            if qc.get("done"):
                last_done = max(last_done, int(qc.get("done") or 0))
            next_prompt = state.get("text", "")
            repeats = repeats + 1 if next_prompt == last_prompt else 0
            last_prompt = next_prompt
            if repeats:
                # stuck question: the platform reveals the right answer -
                # remember it for every future loop
                revealed = await frame.evaluate(
                    "() => { const el = document.querySelector("
                    + "'[role=\"radio\"][aria-checked=\"true\"]');"
                    + " return el ? (el.innerText || '').trim()"
                    + ".slice(0, 120) : ''; }")
                if revealed:
                    self.memory[next_prompt] = revealed
                    if self.db is not None:
                        try:
                            self.db.remember_answer(next_prompt, revealed)
                        except Exception:
                            pass
        if await self.page_completed():
            return Outcome(True, f"survey answered ({answered} questions)",
                           data={"answered": answered,
                                 "required": expected_total,
                                 "counter_done": max(last_done, answered),
                                 "counter_total": expected_total})
        # PARTIAL PROGRESS: if the platform told us how many questions
        # there are and we answered fewer, the survey is NOT complete.
        required = expected_total or 0
        # The survey widget may simply vanish once finished (no explicit
        # "Mark Incomplete" marker) - treat a vanished, answered survey as
        # complete ONLY when every expected question was answered.
        final = await self.page.evaluate(SURVEY_STATE_JS)
        fq = (final or {}).get("question") or {}
        if fq.get("total"):
            required = int(fq.get("total") or 0)
        if fq.get("done"):
            last_done = max(last_done, int(fq.get("done") or 0))
        # the platform counter is the ground truth: "Question 6 of 7"
        # means question 7 is still unanswered
        counter_short = bool(required) and last_done < required
        if required and answered < required:
            self.log(f"survey [{item.ident}] only answered {answered}/{required} "
                     f"questions - incomplete")
        if counter_short:
            self.log(f"survey [{item.ident}] platform counter stopped at "
                     f"{last_done}/{required} - incomplete")
        widget_cleared = (not final or (not final.get("choices")
                                        and not final.get("hasTextarea")
                                        and not final.get("selects")
                                        and not final.get("hasInput")))
        if answered and widget_cleared:
            if counter_short or (required and answered < required):
                self.log(f"survey [{item.ident}] widget cleared but only "
                         f"{answered}/{required} questions answered "
                         f"(counter {last_done}/{required}) - NOT complete")
            else:
                # BOUNCE CHECK: verify the survey widget doesn't reappear
                await asyncio.sleep(0.5)
                check = await self.page.evaluate(SURVEY_STATE_JS)
                if check and (check.get("choices") or check.get("hasTextarea")
                              or check.get("selects") or check.get("hasInput")):
                    self.log(f"Survey {item.ident} widget reappeared after clearing - bounce detected")
                    # Don't return success; fall through to retry logic
                else:
                    return Outcome(True,
                                   f"survey answered ({answered} questions), "
                                   f"widget cleared",
                                   data={"answered": answered,
                                         "required": required,
                                         "counter_done": max(last_done, answered),
                                         "counter_total": required})
        # questions answered but a trailing page blocked the loop:
        # press CONTINUE and re-check before declaring a stall
        if answered:
            await self._click_continue()
            if await self.page_completed():
                if counter_short or (required and answered < required):
                    self.log(f"survey [{item.ident}] only {answered}/{required} "
                             f"questions after continue - NOT complete")
                else:
                    # BOUNCE CHECK: verify the survey widget doesn't reappear
                    await asyncio.sleep(0.5)
                    check = await self.page.evaluate(SURVEY_STATE_JS)
                    if check and (check.get("choices") or check.get("hasTextarea")
                                  or check.get("selects") or check.get("hasInput")):
                        self.log(f"Survey {item.ident} widget reappeared after continue - bounce detected")
                        # Don't return success; fall through to retry logic
                    else:
                        return Outcome(True,
                                       f"survey answered ({answered} questions), "
                                       f"continued past the trailing page",
                                       data={"answered": answered,
                                             "required": required,
                                             "counter_done": max(last_done, answered),
                                             "counter_total": required})
        btns: list[str] = []
        try:
            btns = await frame.evaluate(
                "() => Array.from(document.querySelectorAll('button'))"
                ".map(b => (b.innerText || '').trim()).slice(0, 8)")
        except Exception:
            pass
        return Outcome(False,
                       f"survey stalled after {answered} questions "
                       f"({self._last_confirm_err or 'no progress'}) "
                       f"steps={steps[:6]} buttons={btns} "
                       f"url={(frame.url or '')[:90]}",
                       {"answered": answered, "steps": steps})

    def _default_quiz_option(self) -> str:
        """Default answer when nothing is learned yet: B ~75% of the
        time, A/C split the remaining 25%. Learned answers (memory)
        always win over this guess."""
        r = random.random()
        if r < 0.75:
            return "B"
        return "A" if random.random() < 0.5 else "C"

    def _quiz_choice(self, choices: list, option: str):
        """Pick the option letter from the rendered choices."""
        for c in choices:
            if c.get("letter") == option.upper():
                return c
        for c in choices:
            if c["text"].strip().upper().startswith(option.upper()):
                return c
        idx = ord(option.upper()) - ord("A")
        if 0 <= idx < len(choices):
            return choices[idx]
        return choices[0] if choices else None

    async def _advance_quiz(self) -> None:
        """After CONFIRM, press NEXT if more questions remain; the final
        question exposes CONTINUE, which the caller presses once."""
        try:
            await self.page.evaluate("""() => {
                const btns = Array.from(document.querySelectorAll('button, a[role="button"], input[type="submit"]'));
                // Look for NEXT button (not Continue, not Confirm)
                const next = btns.find(b => {
                    const t = (b.innerText || b.value || '').trim().toLowerCase();
                    // Match "Next", "Next Question", "Next >" but NOT "Continue", "Confirm", "Submit"
                    return /^next/.test(t) && !/continue|confirm|submit|finish/.test(t) && !b.disabled;
                });
                if (next) { next.click(); return; }
            }""")
        except Exception:
            pass

    async def _answer_select(self, frame, selects: list) -> str:
        """Answer location/state dropdowns with any Nigerian state."""
        chosen = ""
        for sel in selects:
            loc = frame.locator("select").nth(sel.get("idx", 0))
            for name in NIGERIAN_STATES:
                try:
                    await loc.select_option(label=name)
                    chosen = name
                    break
                except Exception:
                    continue
            if not chosen:
                try:
                    await loc.select_option(index=0)
                    opts = sel.get("options") or []
                    chosen = opts[0] if opts else ""
                except Exception:
                    pass
        return chosen

    async def _confirm(self, frame=None, prefer_skip: bool = False) -> bool:
        """DOM-level confirm: find the button by label in one evaluate and
        click it in-page - no actionability waits, no per-label locator
        round-trips. When `prefer_skip` is set, SKIP wins over CONFIRM.

        IMPORTANT: This should ONLY click CONFIRM/SUBMIT type buttons,
        NOT navigation buttons like "next" or "continue". Those are
        handled by _advance_quiz() to avoid double-advancing."""
        page = frame or self.page
        labels = (['skip question', 'skip'] if prefer_skip else []) + [
            'confirm', 'submit', 'save']
        if prefer_skip:
            labels += ['skip question', 'skip']
        for attempt in range(2):
            try:
                clicked = await page.evaluate("""(labels) => {
                    const btns = Array.from(
                        document.querySelectorAll('button, a'));
                    for (const label of labels) {
                        const b = btns.find(x => (x.innerText || '')
                            .toLowerCase().includes(label));
                        if (b && !b.disabled) { b.click(); return true; }
                    }
                    for (const label of labels) {
                        const b = btns.find(x => (x.innerText || '')
                            .toLowerCase().includes(label));
                        if (b) { b.click(); return true; }
                    }
                    return false;
                }""", labels)
                if clicked:
                    return True
            except Exception:
                pass
            await asyncio.sleep(200/1000)
        self._last_confirm_err = "Confirm: not found or dead"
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
        # operator-provided answers win: the 6 "Let's hear from you"
        # questions (and any revealed answer) are stored in answers_memory
        for key, val in (self.memory or {}).items():
            if val and key and key[:40].lower() in p:
                return val
        if ("state" in p or "location" in p or "live" in p
                or "region" in p):
            # any Nigerian state, drawn at random each time
            return random.choice(NIGERIAN_STATES)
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

        # a previously revealed correct answer wins over every guess
        mem = self.memory.get(prompt)
        if mem:
            for c in choices:
                if mem.lower() in c.get("text", "").lower():
                    return c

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

        # "how you heard about us / who referred you" - always option Z
        # "Adebayo John", on every entry
        if "hear" in p or "referr" in p or "referral" in p:
            hit = by_text(r"adebayo\s+john")
            if hit:
                return hit
        if "age" in p:
            hit = by_text(r"\b22\s*[-ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Â¦ÃƒÂ¢Ã¢â€šÂ¬Ã…â€œ]\s*35\b")
            if hit:
                return hit
            # the options may bracket our range (17-24 / 25-35 / Above
            # 35): answer with the choice that overlaps 22-35 most
            best = None
            for c in choices:
                nums = re.findall(r"\d+", c.get("text", ""))
                if len(nums) >= 2:
                    overlap = min(int(nums[1]), 35) - max(int(nums[0]), 22)
                    if overlap > 0 and (best is None or overlap > best[0]):
                        best = (overlap, c)
            if best is not None:
                return best[1]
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
        if "rate" in p or "rating" in p or "star" in p:
            # 5-star rating: answer the highest number (5 - Excellent)
            nums = [c for c in choices
                    if re.match(r"^\s*\d+\s*$", c.get("text", ""))]
            if nums:
                return max(nums, key=lambda c: int(
                    re.search(r"\d+", c["text"]).group()))
        if any(w in p for w in ("recommend", "relevant", "useful",
                                "enjoy", "benefit", "recommend this course")):
            hit = by_text(r"^\s*yes\s*$", exact=True)
            if hit:
                return hit
        if choices:
            return choices[0]
        return None

    # ------------------------------------------------------------------
    # certificate
    # ------------------------------------------------------------------
    async def capture_certificate(self, recipient: str = "") -> Outcome:
        """Click GET YOUR CERTIFICATE and snapshot the rendered certificate.

        The CTA sits in the LEFT PANEL at the top of the player, above the
        course modules; it is not always an <a>/<button>, so the search
        widens to any element whose text or href says certificate.
        """
        from .certificate import is_issuer_record
        # Ensure assets are UNBLOCKED for certificate capture (images needed for artwork)
        await self._ensure_assets_unblocked()
        if "/courses/take/" not in (self.page.url or ""):
            await self.goto(PLAYER)
            await self.wait_content(timeout=25000)
        # Congratulations page: press COMPLETE & CONTINUE first - the
        # left panel only reveals GET YOUR CERTIFICATE at 100% complete,
        # so poll for the CTA instead of a fixed wait
        cta = None
        try:
            # CTA FIRST: at 100% the button is already on screen - click
            # it and snip immediately instead of pausing around on the
            # congratulations screen or polling the completion page.
            cta = await self.page.evaluate(CERT_CTA_JS)
            if cta:
                self.log(f"Certificate CTA visible - going for it now: "
                        f"{(cta.get('text') or '')[:50]!r}")
            else:
                st = await self.page.evaluate(PAGE_STATE_JS)
                if st and st.get("course_done") and st.get("has_continue"):
                    self.log("Congratulations page: pressing COMPLETE & CONTINUE")
                    await self._click_continue()
                    # Wait much longer for completion page to load and CTA to appear
                    for _ in range(30):
                        await asyncio.sleep(2000/1000)
                        cta = await self.page.evaluate(CERT_CTA_JS)
                        if cta:
                            self.log(f"Found certificate CTA: {cta.get('text', '')[:50]}")
                            break
                    if not cta:
                        self.log("CTA not found after polling, trying completion page...")
        except Exception:
            try:
                cta = await self.page.evaluate(CERT_CTA_JS)
            except Exception:
                cta = None
        if not cta and not self._completion_tried:
            # the button also lives on the course completion page
            self._completion_tried = True
            self.log("Trying completion page for certificate CTA...")
            await self.goto(COMPLETION)
            await asyncio.sleep(5000/1000)
            cta = await self.page.evaluate(CERT_CTA_JS)
        if not cta:
            body = await self.body_text()
            self.log(f"GET YOUR CERTIFICATE not found. Body head: {body[:500]}")
            await self._ensure_assets_blocked()
            return Outcome(False, "GET YOUR CERTIFICATE not found",
                           {"body_head": body[:500]})
        before = len(self.page.context.pages)
        href = (cta or {}).get("href") or ""
        kind = (cta or {}).get("kind") or "certificate"
        if kind == "completion":
            # "VISIT COMPLETION PAGE" - the GET YOUR CERTIFICATE control
            # lives on /completion, so follow the link and look again
            self.log(f"CTA is '{cta.get('text', '')[:40]}' - following to "
                     "completion page")
            try:
                if href:
                    if not href.startswith("http"):
                        origin = await self.page.evaluate(
                            "() => location.origin")
                        if not href.startswith("/"):
                            href = "/" + href
                        href = origin + href
                    await self.page.goto(href,
                                         wait_until="domcontentloaded",
                                         timeout=25000)
                else:
                    await self.goto(COMPLETION)
                await asyncio.sleep(2000/1000)
                cta2 = await self.page.evaluate(CERT_CTA_JS)
                if cta2 and cta2.get("kind") == "certificate":
                    cta = cta2
                    href = cta2.get("href") or ""
                    kind = "certificate"
            except Exception as exc:
                self.log(f"completion-page follow failed: {exc}")
        if not href or kind != "certificate":
            # the visible CTA may be a div/span; look for the anchor that
            # actually links to the certificate record
            try:
                anchor_href = await self.page.evaluate("""() => {
                    const a = document.querySelector(
                        'a[href*="certificate" i]');
                    return a ? a.href : '';
                }""")
                if anchor_href:
                    href = anchor_href
                    kind = "certificate"
            except Exception:
                pass
        # DOM-level click: no actionability wait; match ANY element whose
        # text is the CTA (the left-panel entry is not always a link)
        try:
            clicked = await self.page.evaluate("""() => {
                const els = Array.from(document.querySelectorAll(
                    'a, button, [role="button"], div, span, li, p'));
                const b = els.find(x => /get\\s*your\\s*certificate/i.test(
                    (x.innerText || x.textContent || '')));
                if (b) { b.click(); return true; }
                const c = els.find(x => /certificate/i.test(
                    x.getAttribute('href') || ''));
                if (c) { c.click(); return true; }
                return false;
            }""")
            if not clicked:
                link = self.page.locator(
                    "a, button, [role='button']").filter(
                    has_text=re.compile(
                        r"get\s*your\s*certificate|visit\s*completion",
                        re.I)).first
                await link.click(timeout=5000)
        except Exception as exc:
            await self._ensure_assets_blocked()
            return Outcome(False, f"certificate button click failed: {exc}")
        await asyncio.sleep(1200/1000)
        pages = self.page.context.pages
        # the certificate opens in its OWN tab; prefer any tab whose URL
        # says certificate over blindly taking the newest tab (which may
        # still be the video lesson)
        target = None
        for p in pages:
            if "certificate" in (p.url or "").lower():
                target = p
                break
        if target is None and len(pages) > before:
            target = pages[-1]
        if target is None:
            target = self.page
        if target is self.page and "certificate" not in (
                target.url or "").lower():
            # same-tab Ember navigation did not happen: navigate straight
            # to the certificate record the CTA points at (deterministic);
            # when the CTA has no href, re-click with a real pointer event
            try:
                if href and "certificate" in href.lower():
                    if not href.startswith("http"):
                        origin = await self.page.evaluate(
                            "() => location.origin")
                        if not href.startswith("/"):
                            href = "/" + href
                        href = origin + href
                    await self.page.goto(href,
                                         wait_until="domcontentloaded",
                                         timeout=25000)
                    await asyncio.sleep(1200/1000)
                else:
                    link = self.page.locator(
                        "a, button, [role='button']").filter(
                        has_text=re.compile(r"get\s*your\s*certificate",
                                            re.I)).first
                    await link.click(timeout=4000, force=True)
                    await asyncio.sleep(1200/1000)
                for p in self.page.context.pages:
                    if "certificate" in (p.url or "").lower():
                        target = p
                        break
            except Exception:
                pass
        if target is self.page and not is_issuer_record(
                target.url or "", PLATFORM):
            # The CTA div may not navigate: the completion page lists the
            # account's certificate record link (/certificates/<id>);
            # open the latest one directly (bare /certificates is a 404)
            try:
                await self.page.goto(COMPLETION,
                                     wait_until="domcontentloaded",
                                     timeout=25000)
                await asyncio.sleep(1200/1000)
                rec = await self.page.evaluate("""() => {
                    const as = Array.from(document.querySelectorAll(
                        'a[href*="/certificates/"]'));
                    return as.length ? as[as.length - 1].href : '';
                }""")
                if rec:
                    await self.page.goto(rec,
                                         wait_until="domcontentloaded",
                                         timeout=25000)
                    await asyncio.sleep(1500/1000)
                for p in self.page.context.pages:
                    if is_issuer_record(p.url or "", PLATFORM):
                        target = p
                        break
            except Exception:
                pass
        try:
            await target.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass
        await asyncio.sleep(600/1000)
        # DETECTION LAYER: nothing is saved until a page is recognised as
        # the REAL certificate - "Certificate of ..." plus "presented to"
        # or a Certificate ID, on the /certificates/<id> record page. A
        # 404, the Edit Profile page, the congratulations lesson page and
        # the sign-in page never pass this layer.
        REAL_CERT_JS = """() => {
            const body = (document.body.innerText || '').toLowerCase();
            const art = document.querySelector(
              'img[src*="certificate" i], canvas,'
              + ' [class*="certificate"] img, iframe[src*="pdf" i],'
              + ' object[data], embed');
            const real = /certificate of/.test(body)
              && (/presented to/.test(body) || /certificate id/.test(body));
            return {real: real, art: !!art,
                    url: /\\/certificates\\/[a-z0-9]+/i
                         .test(location.pathname)};
        }"""
        chosen = None
        for _ in range(6):
            # first pass: any issuer record page (/certificates/<id>) wins
            for p in list(self.page.context.pages):
                try:
                    d = await p.evaluate(REAL_CERT_JS)
                except Exception:
                    continue
                if d.get("url"):
                    chosen = p
                    break
            if chosen:
                break
            # second pass: real certificate text + artwork on any page
            for p in list(self.page.context.pages):
                try:
                    d = await p.evaluate(REAL_CERT_JS)
                except Exception:
                    continue
                if d.get("real") and d.get("art"):
                    chosen = p
                    break
            if chosen:
                break
            await asyncio.sleep(500/1000)
        if chosen is None:
            await self._ensure_assets_blocked()
            return Outcome(False, "certificate never rendered on any page",
                           {"url": target.url})
        target = chosen
        # ACCURATE SNIP: on the issuer /certificates/<id> record page,
        # screenshot ONLY the artwork element (the exact snip the
        # BATCH-20261211-132114 capture used) - never the whole page
        from .certificate import VERIFIED_ARTWORK, is_issuer_record
        if is_issuer_record(target.url or "", PLATFORM):
            for attempt in range(6):
                try:
                    handle = await target.evaluate_handle(
                        VERIFIED_ARTWORK,
                        {"issuer": PLATFORM, "recipient": recipient or ""})
                    element = handle.as_element()
                    if element is not None:
                        box = await element.bounding_box()
                        if box:
                            shot = await element.screenshot(timeout=5000)
                            await handle.dispose()
                            await self._ensure_assets_blocked()
                            return Outcome(
                                True, "Verified issuer certificate captured",
                                {"_image": shot,
                                 "width": round(box["width"]),
                                 "height": round(box["height"]),
                                 "selector": "issuer_artwork",
                                 "verification": "issuer_record",
                                 "url": target.url})
                    await handle.dispose()
                except Exception:
                    pass
                # the artwork canvas/image renders a beat after the page:
                # wait and retry before falling back to a whole-page shot
                await asyncio.sleep(1500 / 1000)
        try:
            shot, details = await self._best_certificate(target)
            if shot is None:
                # identified by text/URL but no artwork element: shoot the
                # viewport of the identified certificate page only
                shot = await target.screenshot(full_page=False)
                details = {"selector": "page-viewport",
                           "width": target.viewport_size.get("width", 1366)
                           if target.viewport_size else 1366,
                           "height": target.viewport_size.get("height", 900)
                           if target.viewport_size else 900}
        except Exception as exc:
            return Outcome(False, f"page screenshot failed: {exc}")
        vw, vh = 1366, 900
        try:
            vw = int(details.get("width") or vw)
            vh = int(details.get("height") or vh)
        except Exception:
            pass
        finally:
            # Re-block assets for subsequent course navigation
            await self._ensure_assets_blocked()
        return Outcome(True, "certificate page captured",
                       {"_image": shot, "width": vw, "height": vh,
                        "selector": details.get("selector", "page-viewport"),
                        "url": target.url})

    async def _best_certificate(self, page: Page):
        """Pick a genuinely large, certificate-shaped element and shoot it."""
        candidates = []
        for selector in ("[class*='certificate']", "[id*='certificate']",
                          "img", "canvas", "iframe"):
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
                    if selector == "iframe":
                        src = ((await loc.get_attribute("src")) or "").lower()
                        if any(t in src for t in ("wistia", "youtube", "vimeo", "video", "player")):
                            continue  # lesson video, not the cert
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
