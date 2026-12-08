"""Diagnostic probe 13: sign in as a real participant, enrol, then inspect
what a *completed* lesson page looks like (URL shape, complete button,
network calls, progress %)."""
import os, sys, json, sqlite3, time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession
from automation.workflow import CourseWorkflow

DB = os.path.join(BASE, "data", "Cert_remote.sqlite3")
URL = "https://course.msmehub.org/courses/YEP"
LANDING = "https://msmehub.org/youthempoweredng/"


def dump(label, text):
    print(f"\n{'='*70}\n{label}\n{'='*70}")
    print(str(text)[:7000])


def latest_participant():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT * FROM participants ORDER BY id DESC LIMIT 3").fetchall()
    con.close()
    return [dict(r) for r in rows]


def main():
    print("participants:", json.dumps(latest_participant(), indent=2)[:2000])
    p = latest_participant()[0]

    b = BrowserSession(headless=True, timeout_ms=60000)
    b.start()
    page = b.page
    try:
        # ---- sign in via the landing page ----
        page.goto(LANDING, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        print("landing url:", page.url)
        links = page.evaluate("""() => Array.from(document.querySelectorAll('a,button'))
            .map(e=>({tag:e.tagName, cls:e.className, txt:(e.textContent||'').trim().slice(0,40), href:e.getAttribute('href')}))
            .filter(x=>x.txt).slice(0,60)""")
        dump("LANDING LINKS", json.dumps(links, indent=2)[:6000])

        # click sign in
        signin = page.locator("a:has-text('SIGN IN'), a:has-text('Sign In'), a:has-text('Log in')").first
        if signin.count():
            signin.click(timeout=8000)
            page.wait_for_timeout(3500)
        print("after signin click url:", page.url)
        page.screenshot(path=os.path.join(BASE, "_probe13_signin.png"))

        forms = page.evaluate("""() => ({
            url: location.href,
            inputs: Array.from(document.querySelectorAll('input')).map(i=>({name:i.name,id:i.id,type:i.type,ph:i.placeholder})),
            buttons: Array.from(document.querySelectorAll('button,input[type=submit]')).map(b=>({tag:b.tagName, cls:b.className, txt:(b.textContent||b.value||'').trim().slice(0,40)})),
            text: document.body.innerText.slice(0,1200)
        })""")
        dump("SIGNIN FORM", json.dumps(forms, indent=2)[:6000])

        # fill and submit
        try:
            page.fill("input[type=email]", p["email"])
            page.fill("input[type=password]", p["password"])
        except Exception as e:
            dump("FILL ERR", e)
        page.locator("button[type=submit], input[type=submit]").first.click(timeout=8000)
        page.wait_for_timeout(6000)
        dump("AFTER SIGNIN SUBMIT", f"url={page.url}\ntext={page.inner_text('body')[:1200]}")
        page.screenshot(path=os.path.join(BASE, "_probe13_after_signin.png"))

        # ---- go to course, enrol ----
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        enrol = page.locator("a:has-text('Enrol Now'), a:has-text('Enroll Now'), a:has-text('Enrol')").first
        if enrol.count():
            enrol.click(timeout=10000)
            page.wait_for_timeout(5000)
        print("after enrol url:", page.url)
        order = page.evaluate("""() => ({
            url: location.href,
            inputs: Array.from(document.querySelectorAll('input')).map(i=>({name:i.name,id:i.id,type:i.type,ph:i.placeholder})),
            buttons: Array.from(document.querySelectorAll('button,input[type=submit],a.button')).map(b=>({tag:b.tagName,cls:b.className,txt:(b.textContent||b.value||'').trim().slice(0,50)})),
            text: document.body.innerText.slice(0,1500)
        })""")
        dump("ORDER PAGE", json.dumps(order, indent=2)[:8000])
        page.screenshot(path=os.path.join(BASE, "_probe13_order.png"), full_page=True)

        # fill order form
        for sel, val in [("input[name*='email' i]", p["email"]),
                         ("input[name*='first' i]", p["first_name"]),
                         ("input[name*='last' i]", p["last_name"])]:
            try:
                loc = page.locator(sel).first
                if loc.count():
                    loc.fill(val)
            except Exception:
                pass
        try:
            cb = page.locator("input[type=checkbox]").first
            if cb.count() and not cb.is_checked():
                cb.check(timeout=4000)
        except Exception:
            pass
        sub = page.locator("button[type=submit], input[type=submit]").first
        if sub.count():
            sub.click(timeout=10000)
            page.wait_for_timeout(6000)
        dump("AFTER ORDER SUBMIT", f"url={page.url}\ntext={page.inner_text('body')[:1200]}")

        # ---- course page, expand, click lesson ----
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        try:
            more = page.locator("button:has-text('Show more')").first
            if more.count():
                more.click(timeout=5000)
                page.wait_for_timeout(800)
        except Exception:
            pass
        for _ in range(3):
            n = page.locator("button.course-curriculum__chapter-header[aria-expanded='false']").count()
            if not n:
                break
            for i in range(n):
                try:
                    page.locator("button.course-curriculum__chapter-header[aria-expanded='false']").nth(i).click(timeout=3000)
                except Exception:
                    pass
            page.wait_for_timeout(300)
        st = page.evaluate("""() => ({lessons:document.querySelectorAll('span.course-curriculum__chapter-lesson').length,
            visible:Array.from(document.querySelectorAll('span.course-curriculum__chapter-lesson')).filter(e=>e.offsetParent!==null).length,
            links:Array.from(document.querySelectorAll('span.course-curriculum__chapter-lesson a')).map(a=>a.getAttribute('href')).slice(0,5)})""")
        dump("CURRICULUM STATE", json.dumps(st, indent=2))

        calls = []
        page.on("request", lambda r: calls.append((r.method, r.url, (r.post_data or "")[:200]))
                if r.resource_type in ("xhr", "fetch") else None)

        ls = page.locator("span.course-curriculum__chapter-lesson").first
        ls.click(timeout=8000)
        page.wait_for_timeout(7000)
        dump("LESSON 1 PAGE", f"url={page.url}\ntext={page.inner_text('body')[:2500]}")
        dump("NETWORK", json.dumps(calls[-30:], indent=2)[:5000])

        detail = page.evaluate("""() => ({
            completeish: Array.from(document.querySelectorAll('button,a,input')).filter(e=>/complete|mark|finish|continue/i.test((e.textContent||e.value||''))).map(e=>({tag:e.tagName,cls:e.className,id:e.id,txt:(e.textContent||e.value||'').trim().slice(0,50)})).slice(0,20),
            lesson_active: Array.from(document.querySelectorAll('.course-curriculum__chapter-lesson')).map((e,i)=>({i,active:e.className.includes('active')||e.getAttribute('aria-current'), txt:(e.textContent||'').trim().slice(0,40)})).filter(x=>x.active).slice(0,5),
            progress: (document.body.innerText.match(/(\d+)\s*%/g)||[]).slice(0,10),
            videos: document.querySelectorAll('video').length,
            iframes: Array.from(document.querySelectorAll('iframe')).map(f=>f.src).slice(0,8),
            has_wistia: !!document.querySelector('.wistia_player')
        })""")
        dump("LESSON DETAIL", json.dumps(detail, indent=2)[:6000])
        page.screenshot(path=os.path.join(BASE, "_probe13_lesson.png"), full_page=False)
    finally:
        b.stop()


if __name__ == "__main__":
    main()
