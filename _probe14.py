"""Diagnostic probe 14: full enrolled flow for one participant.
Each step is isolated so one failure does not abort the probe.
Prints timing for every step (target: whole loop <= 120s)."""
import os, sys, json, sqlite3, time, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession

DB = os.path.join(BASE, "data", "Cert_remote.sqlite3")
COURSE = "https://course.msmehub.org/courses/YEP"
HOME = "https://course.msmehub.org/"

T0 = time.time()


def ts():
    return f"[{time.time()-T0:6.1f}s]"


def dump(label, text):
    print(f"\n{'='*70}\n{label} {ts()}\n{'='*70}")
    print(str(text)[:6500])


def latest_participant():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    r = con.execute("SELECT * FROM participants ORDER BY id DESC LIMIT 1").fetchone()
    con.close()
    return dict(r)


def main():
    p = latest_participant()
    print("participant:", p["full_name"], p["email"])
    b = BrowserSession(headless=True, timeout_ms=45000)
    b.start()
    page = b.page
    try:
        # ---- A. platform home: find sign in ----
        page.goto(HOME, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(1500)
        dump("HOME", page.url + "\n" + page.inner_text("body")[:800])

        nav = page.evaluate("""() => Array.from(document.querySelectorAll('a,button'))
            .map(e=>({tag:e.tagName,cls:e.className,txt:(e.textContent||'').trim().slice(0,40),href:e.getAttribute('href')}))
            .filter(x=>x.txt).slice(0,50)""")
        dump("HOME LINKS", json.dumps(nav, indent=2)[:4000])

        # ---- B. sign in ----
        ok = False
        for sel in ["a:has-text('SIGN IN')", "a:has-text('Sign In')",
                    "a[href*='sign_in']", "a[href*='login']"]:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    loc.click(timeout=6000)
                    ok = True
                    break
            except Exception:
                continue
        page.wait_for_timeout(2500)
        dump("SIGNIN PAGE", f"clicked={ok} url={page.url}\n" + page.inner_text("body")[:900])
        page.screenshot(path=os.path.join(BASE, "_p14_signin.png"))

        forms = page.evaluate("""() => ({
            inputs: Array.from(document.querySelectorAll('input')).map(i=>({name:i.name,id:i.id,type:i.type,ph:i.placeholder})),
            buttons: Array.from(document.querySelectorAll('button,input[type=submit]')).map(b=>({tag:b.tagName,cls:b.className,txt:(b.textContent||b.value||'').trim().slice(0,40)})),
            forms: Array.from(document.querySelectorAll('form')).map(f=>({action:f.action,method:f.method,cls:f.className}))
        })""")
        dump("SIGNIN INPUTS", json.dumps(forms, indent=2)[:4000])

        try:
            page.fill("input[type=email]", p["email"])
            page.fill("input[type=password]", p["password"])
        except Exception as e:
            dump("FILL ERR", e)
        for sel in ["button[type=submit]", "input[type=submit]",
                    "button:has-text('Sign in')", "button:has-text('Log in')"]:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    loc.click(timeout=6000)
                    break
            except Exception:
                continue
        page.wait_for_timeout(5000)
        dump("AFTER SIGNIN", f"url={page.url}\n" + page.inner_text("body")[:1000])
        page.screenshot(path=os.path.join(BASE, "_p14_aftersignin.png"))

        # ---- C. course page + enrol ----
        page.goto(COURSE, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(1500)
        enrolled = False
        for sel in ["a:has-text('Enrol Now')", "a:has-text('Enroll Now')",
                    "a:has-text('Enrol')", "a:has-text('Enroll')"]:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    loc.click(timeout=6000)
                    enrolled = True
                    break
            except Exception:
                continue
        page.wait_for_timeout(3500)
        dump("ENROL CLICK", f"clicked={enrolled} url={page.url}\n" + page.inner_text("body")[:1200])
        page.screenshot(path=os.path.join(BASE, "_p14_order.png"), full_page=True)

        if "/order" in (page.url or ""):
            oi = page.evaluate("""() => ({
                inputs: Array.from(document.querySelectorAll('input')).map(i=>({name:i.name,id:i.id,type:i.type,ph:i.placeholder,val:i.value})),
                buttons: Array.from(document.querySelectorAll('button,input[type=submit]')).map(b=>({tag:b.tagName,cls:b.className,txt:(b.textContent||b.value||'').trim().slice(0,50)}))
            })""")
            dump("ORDER FORM", json.dumps(oi, indent=2)[:4000])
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
            page.screenshot(path=os.path.join(BASE, "_p14_order_filled.png"), full_page=True)
            loc = page.locator("button[type=submit], input[type=submit]").first
            if loc.count():
                loc.click(timeout=8000)
            page.wait_for_timeout(5000)
            dump("AFTER ORDER", f"url={page.url}\n" + page.inner_text("body")[:1000])

        # ---- D. back to course, expand curriculum ----
        page.goto(COURSE, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(1500)
        try:
            more = page.locator("button:has-text('Show more')").first
            if more.count() and more.is_visible():
                more.click(timeout=5000)
                page.wait_for_timeout(700)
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
            page.wait_for_timeout(250)
        st = page.evaluate("""() => ({
            lessons: document.querySelectorAll('span.course-curriculum__chapter-lesson').length,
            visible: Array.from(document.querySelectorAll('span.course-curriculum__chapter-lesson')).filter(e=>e.offsetParent!==null).length,
            anchors: Array.from(document.querySelectorAll('span.course-curriculum__chapter-lesson a')).map(a=>a.getAttribute('href')).slice(0,6),
            html: (document.querySelectorAll('span.course-curriculum__chapter-lesson')[0]||{}).outerHTML?.slice(0,800),
            progress: (document.body.innerText.match(/[0-9]+% complete|[0-9]+%/g)||[]).slice(0,8)
        })""")
        dump("CURRICULUM", json.dumps(st, indent=2)[:5000])

        # ---- E. click lesson 1 ----
        calls = []
        page.on("request", lambda r: calls.append((r.method, r.url, (r.post_data or "")[:200]))
                if r.resource_type in ("xhr", "fetch") else None)
        try:
            page.locator("span.course-curriculum__chapter-lesson").first.click(timeout=8000)
            page.wait_for_timeout(6000)
        except Exception as e:
            dump("LESSON CLICK ERR", traceback.format_exc()[-800:])
        dump("LESSON PAGE", f"url={page.url}\n" + page.inner_text("body")[:2000])
        dump("NETWORK", json.dumps(calls[-25:], indent=2)[:4000])
        detail = page.evaluate("""() => ({
            completeish: Array.from(document.querySelectorAll('button,a,input')).filter(e=>/complete|mark|finish|continue/i.test((e.textContent||e.value||''))).map(e=>({tag:e.tagName,cls:e.className,id:e.id,txt:(e.textContent||e.value||'').trim().slice(0,50)})).slice(0,20),
            active: Array.from(document.querySelectorAll('.course-curriculum__chapter-lesson')).map((e,i)=>({i,cls:e.className,txt:(e.textContent||'').trim().slice(0,40)})).filter(x=>/active|current|complete/i.test(x.cls)).slice(0,8),
            videos: document.querySelectorAll('video').length,
            iframes: Array.from(document.querySelectorAll('iframe')).map(f=>f.src).slice(0,6),
            wistia: !!document.querySelector('.wistia_player')
        })""")
        dump("LESSON DETAIL", json.dumps(detail, indent=2)[:5000])
        page.screenshot(path=os.path.join(BASE, "_p14_lesson.png"))
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
