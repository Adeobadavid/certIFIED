"""Diagnostic probe 17: enrolled player -> extract all 66 lesson URLs,
test direct lesson navigation + COMPLETE & CONTINUE, find survey + certificate.
"""
import os, sys, json, time, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession
from data.generator import generate_profile

HOME = "https://course.msmehub.org/"
PUBLIC = "https://course.msmehub.org/courses/YEP"
T0 = time.time()


def ts():
    return f"[{time.time()-T0:6.1f}s]"


def dump(label, text):
    print(f"\n{'='*70}\n{label} {ts()}\n{'='*70}")
    print(str(text)[:7000])


def sign_up(page, p):
    page.goto(HOME + "users/sign_up", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1200)
    page.fill("#user\\[first_name\\]", p["first_name"])
    page.fill("#user\\[last_name\\]", p["last_name"])
    page.fill("#user\\[email\\]", p["email"])
    page.fill("#user\\[password\\]", p["password"])
    cb = page.locator("#user\\[terms\\]").first
    if cb.count() and not cb.is_checked():
        cb.check(timeout=4000)
    page.locator("button.g-recaptcha").first.click(timeout=8000)
    page.wait_for_timeout(3500)


def main():
    p = generate_profile(scenario="default")
    print("participant:", p["full_name"], p["email"])
    b = BrowserSession(headless=True, timeout_ms=60000)
    b.start()
    page = b.page
    try:
        sign_up(page, p)
        dump("SIGNED UP", page.url)

        # ---- public page -> click Enrol Now -> player ----
        t = time.time()
        page.goto(PUBLIC, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        enrol = page.locator("a:has-text('Enrol Now')").first
        enrol.click(timeout=10000)
        page.wait_for_timeout(4000)
        dump("PLAYER ENTRY", f"url={page.url}\n(enrol took {time.time()-t:.1f}s)")
        page.screenshot(path=os.path.join(BASE, "_p17_player.png"))

        # ---- expand chapters in player ----
        t = time.time()
        for _ in range(4):
            n = page.locator(
                "button.course-curriculum__chapter-header[aria-expanded='false']").count()
            if not n:
                break
            for i in range(n):
                try:
                    page.locator(
                        "button.course-curriculum__chapter-header"
                        "[aria-expanded='false']").nth(i).click(timeout=2500)
                except Exception:
                    pass
            page.wait_for_timeout(200)
        dump("EXPANDED", f"{page.locator('button.course-curriculum__chapter-header[aria-expanded=\"true\"]').count()} chapters open "
                          f"({time.time()-t:.1f}s)")

        # ---- extract lesson links (multiple strategies) ----
        links = page.evaluate("""() => {
            const out = {};
            out.take_anchors = Array.from(document.querySelectorAll('a[href*="/courses/take/"]'))
                .map(a=>({href:a.getAttribute('href'), txt:(a.textContent||'').trim().slice(0,60)}));
            out.lesson_els = Array.from(document.querySelectorAll('.course-curriculum__chapter-lesson'))
                .slice(0,6).map(s=>({
                    html:s.outerHTML.slice(0,700),
                    attrs:Object.fromEntries(Array.from(s.attributes).map(a=>[a.name,a.value])),
                    parent:s.parentElement?.outerHTML.slice(0,300)}));
            out.all_take_urls = (document.documentElement.innerHTML.match(/\\/courses\\/take\\/YEP\\/lessons\\/[a-z0-9\\-]+/gi)||[]).slice(0,10);
            out.data_attrs = Array.from(document.querySelectorAll('[data-lesson-id],[data-chapter-id],[data-url],[data-href]'))
                .slice(0,10).map(e=>({tag:e.tagName, attrs:Object.fromEntries(Array.from(e.attributes).filter(a=>a.name.startsWith('data-')).map(a=>[a.name,a.value]))}));
            return out;
        }""")
        dump("LESSON LINK DISCOVERY", json.dumps(links, indent=2)[:7000])

        # ---- player DOM classes ----
        struct = page.evaluate("""() => ({
            curriculum_html: (document.querySelector('.course-curriculum')||{}).outerHTML?.slice(0,1500),
            player_buttons: Array.from(document.querySelectorAll('button,a'))
                .map(e=>({tag:e.tagName,cls:e.className.slice(0,80),txt:(e.textContent||'').trim().slice(0,40)}))
                .filter(x=>/complete|continue|finish|certificate/i.test(x.txt)||/complete|continue/i.test(x.cls)).slice(0,25),
            pct: (document.body.innerText.match(/([0-9]+% complete)/)||[])[0],
            chapter_counts: Array.from(document.querySelectorAll('.course-curriculum__chapter')).map(c=>({
                t:(c.querySelector('.course-curriculum__chapter-title')?.textContent||'').trim().slice(0,35),
                n:c.querySelectorAll('.course-curriculum__chapter-lesson').length}))
        })""")
        dump("PLAYER STRUCT", json.dumps(struct, indent=2)[:6000])

        # ---- test direct lesson navigation + complete ----
        calls = []
        page.on("request", lambda r: calls.append((r.method, r.url, (r.post_data or "")[:250]))
                if r.resource_type in ("xhr", "fetch") else None)
        t = time.time()
        btn = page.locator("button:has-text('COMPLETE & CONTINUE')").first
        if btn.count():
            dump("CC BUTTON", btn.evaluate("e=>({cls:e.className, txt:e.textContent.trim(), data:Object.fromEntries(Array.from(e.attributes).filter(a=>a.name.startsWith('data-')).map(a=>[a.name,a.value]))})"))
            btn.click(timeout=12000)
            page.wait_for_timeout(5000)
        else:
            dump("CC BUTTON", "NOT FOUND")
        dump("AFTER CC", f"url={page.url}\n({time.time()-t:.1f}s)\n" + page.inner_text("body")[:900])
        dump("NETWORK", json.dumps(calls[-30:], indent=2)[:6000])
        page.screenshot(path=os.path.join(BASE, "_p17_after_cc.png"))

        prog = page.evaluate("""() => ({
            pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0],
            done: Array.from(document.querySelectorAll('.course-curriculum__chapter-lesson'))
                .map((s,i)=>({i,txt:(s.textContent||'').trim().slice(0,35),cls:s.className, pcls:s.parentElement?.className||''}))
                .filter(x=>/complete|done|checkmark/i.test(x.cls+x.pcls)).slice(0,8)
        })""")
        dump("PROGRESS", json.dumps(prog, indent=2)[:3000])
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
