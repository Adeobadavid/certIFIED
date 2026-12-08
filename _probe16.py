"""Diagnostic probe 16: course-player internals.
 - all lesson hrefs in /courses/take/YEP
 - COMPLETE & CONTINUE mechanics + network calls
 - survey lesson ('Let's hear from you')
 - certificate route
"""
import os, sys, json, time, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession
from data.generator import generate_profile

HOME = "https://course.msmehub.org/"
TAKE = "https://course.msmehub.org/courses/take/YEP"
T0 = time.time()


def ts():
    return f"[{time.time()-T0:6.1f}s]"


def dump(label, text):
    print(f"\n{'='*70}\n{label} {ts()}\n{'='*70}")
    print(str(text)[:7000])


def sign_up(page, p):
    page.goto(HOME + "users/sign_up", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1500)
    page.fill("#user\\[first_name\\]", p["first_name"])
    page.fill("#user\\[last_name\\]", p["last_name"])
    page.fill("#user\\[email\\]", p["email"])
    page.fill("#user\\[password\\]", p["password"])
    cb = page.locator("#user\\[terms\\]").first
    if cb.count() and not cb.is_checked():
        cb.check(timeout=4000)
    page.locator("button.g-recaptcha").first.click(timeout=8000)
    page.wait_for_timeout(4000)
    return page.url


def main():
    p = generate_profile(scenario="default")
    print("participant:", p["full_name"], p["email"])
    b = BrowserSession(headless=True, timeout_ms=60000)
    b.start()
    page = b.page
    try:
        url = sign_up(page, p)
        dump("SIGNED UP", url)

        # ---- enter the course player ----
        page.goto(TAKE, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        dump("PLAYER", f"url={page.url}\ntext={page.inner_text('body')[:1200]}")
        page.screenshot(path=os.path.join(BASE, "_p16_player.png"), full_page=False)

        # expand every chapter in the player
        for _ in range(3):
            n = page.locator(
                "button.course-curriculum__chapter-header[aria-expanded='false']").count()
            if not n:
                break
            for i in range(n):
                try:
                    page.locator(
                        "button.course-curriculum__chapter-header"
                        "[aria-expanded='false']").nth(i).click(timeout=3000)
                except Exception:
                    pass
            page.wait_for_timeout(250)

        links = page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('a[href*="/courses/take/"]').forEach(a => {
                const li = a.closest('li');
                out.push({href: a.getAttribute('href'),
                          txt: (a.textContent||'').trim().slice(0,60),
                          cls: a.className,
                          li_cls: li ? li.className : ''});
            });
            return out;
        }""")
        dump("PLAYER LESSON LINKS", json.dumps(links, indent=2)[:7000])

        # generic anchor dump (all)
        allA = page.evaluate("""() => Array.from(document.querySelectorAll('a[href]'))
            .map(a=>({href:a.getAttribute('href'), txt:(a.textContent||'').trim().slice(0,50), cls:a.className}))
            .filter(x=>x.href && x.href.includes('take')).slice(0,80)""")
        dump("TAKE ANCHORS", json.dumps(allA, indent=2)[:6000])

        # COMPLETE & CONTINUE button details
        cc = page.evaluate("""() => {
            const els = Array.from(document.querySelectorAll('button,a'));
            const hits = els.filter(e=>/COMPLETE|CONTINUE/i.test(e.textContent||''));
            return hits.map(e=>({tag:e.tagName, cls:e.className, id:e.id,
                txt:(e.textContent||'').trim().slice(0,40),
                data:Object.fromEntries(Array.from(e.attributes).filter(a=>a.name.startsWith('data-')).map(a=>[a.name,a.value]))}));
        }""")
        dump("COMPLETE/CONTINUE BUTTONS", json.dumps(cc, indent=2)[:4000])

        # ---- click COMPLETE & CONTINUE and watch network ----
        calls = []
        page.on("request", lambda r: calls.append((r.method, r.url, (r.post_data or "")[:250]))
                if r.resource_type in ("xhr", "fetch") else None)
        try:
            btn = page.locator("button:has-text('COMPLETE & CONTINUE')").first
            if btn.count():
                btn.click(timeout=10000)
                page.wait_for_timeout(6000)
        except Exception:
            dump("CC ERR", traceback.format_exc()[-500:])
        dump("AFTER COMPLETE&CONTINUE", f"url={page.url}\ntext={page.inner_text('body')[:1200]}")
        dump("NETWORK", json.dumps(calls[-30:], indent=2)[:6000])
        page.screenshot(path=os.path.join(BASE, "_p16_after_cc.png"))

        prog = page.evaluate("""() => ({
            pct: (document.body.innerText.match(/([0-9]+)% complete/)||[])[0],
            chapters: Array.from(document.querySelectorAll('.course-curriculum__chapter')).map(c=>({
                title:(c.querySelector('.course-curriculum__chapter-title')?.textContent||'').trim().slice(0,40),
                lessons: Array.from(c.querySelectorAll('span.course-curriculum__chapter-lesson')).map(s=>({
                    txt:(s.textContent||'').trim().slice(0,45),
                    cls:s.className,
                    parent_cls:s.parentElement?.className||'',
                    a:s.querySelector('a')?.getAttribute('href')||null,
                    svg: !!s.querySelector('svg')}))})) 
        })""")
        dump("PROGRESS + LESSON STATE", json.dumps(prog, indent=2)[:7000])
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
