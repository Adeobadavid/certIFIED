"""Diagnostic probe 15: REGISTER a fresh participant on course.msmehub.org,
then enrol, then inspect the enrolled curriculum (lesson hrefs/ids, complete
button, certificate route)."""
import os, sys, json, sqlite3, time, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession
from data.generator import generate_profile

HOME = "https://course.msmehub.org/"
COURSE = "https://course.msmehub.org/courses/YEP"
T0 = time.time()


def ts():
    return f"[{time.time()-T0:6.1f}s]"


def dump(label, text):
    print(f"\n{'='*70}\n{label} {ts()}\n{'='*70}")
    print(str(text)[:6500])


def main():
    p = generate_profile(scenario="default")
    print("participant:", json.dumps(p, indent=2))
    b = BrowserSession(headless=True, timeout_ms=60000)
    b.start()
    page = b.page
    try:
        # ---- SIGN UP ----
        page.goto(HOME + "users/sign_up", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2000)
        dump("SIGNUP PAGE", f"url={page.url}\n" + page.inner_text("body")[:1200])
        page.screenshot(path=os.path.join(BASE, "_p15_signup.png"), full_page=True)

        f = page.evaluate("""() => ({
            inputs: Array.from(document.querySelectorAll('input')).map(i=>({name:i.name,id:i.id,type:i.type,ph:i.placeholder})),
            buttons: Array.from(document.querySelectorAll('button,input[type=submit]')).map(b=>({tag:b.tagName,cls:b.className,txt:(b.textContent||b.value||'').trim().slice(0,40)})),
            labels: Array.from(document.querySelectorAll('label')).map(l=>l.textContent.trim().slice(0,40)).slice(0,25),
            forms: Array.from(document.querySelectorAll('form')).map(x=>({action:x.action,method:x.method}))
        })""")
        dump("SIGNUP FORM", json.dumps(f, indent=2)[:5000])

        fill_map = [
            ("input[name*='first_name' i]", p["first_name"]),
            ("input[name*='first' i]", p["first_name"]),
            ("input[name*='last_name' i]", p["last_name"]),
            ("input[name*='last' i]", p["last_name"]),
            ("input[type=email]", p["email"]),
            ("input[type=password]", p["password"]),
        ]
        for sel, val in fill_map:
            try:
                loc = page.locator(sel).first
                if loc.count() and loc.is_visible():
                    loc.fill(val)
            except Exception:
                pass
        try:
            cb = page.locator("input[type=checkbox]").first
            if cb.count() and cb.is_visible() and not cb.is_checked():
                cb.check(timeout=4000)
        except Exception:
            pass
        page.screenshot(path=os.path.join(BASE, "_p15_signup_filled.png"), full_page=True)
        clicked = False
        for sel in ["button:has-text('Create an account')", "button[type=submit]",
                    "input[type=submit]", "button:has-text('Sign up')"]:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    loc.click(timeout=8000)
                    clicked = True
                    break
            except Exception:
                continue
        page.wait_for_timeout(6000)
        dump("AFTER SIGNUP", f"clicked={clicked} url={page.url}\n" + page.inner_text("body")[:1200])
        page.screenshot(path=os.path.join(BASE, "_p15_aftersignup.png"))

        # ---- ENROL ----
        page.goto(COURSE, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2000)
        enrol = page.locator("a:has-text('Enrol Now'), a:has-text('Enroll Now')").first
        if enrol.count():
            enrol.click(timeout=10000)
            page.wait_for_timeout(6000)
        dump("ORDER PAGE", f"url={page.url}\ntext={page.inner_text('body')[:1500]}")
        page.screenshot(path=os.path.join(BASE, "_p15_order.png"), full_page=True)
        oi = page.evaluate("""() => ({
            inputs: Array.from(document.querySelectorAll('input')).map(i=>({name:i.name,id:i.id,type:i.type,ph:i.placeholder})),
            buttons: Array.from(document.querySelectorAll('button,input[type=submit],a.button')).map(b=>({tag:b.tagName,cls:b.className,txt:(b.textContent||b.value||'').trim().slice(0,50),href:b.getAttribute('href')})),
            recaptcha: !!document.querySelector('.g-recaptcha'),
            scripts: Array.from(document.querySelectorAll('script[src]')).map(s=>s.src).filter(s=>/captcha|recaptcha|order|checkout/i.test(s)).slice(0,10)
        })""")
        dump("ORDER STRUCT", json.dumps(oi, indent=2)[:5000])

        # try to submit the order (free product -> "Confirm"/"Pay"/"Complete")
        for sel in ["button:has-text('Confirm')", "button:has-text('Pay')",
                    "button:has-text('Complete')", "button[type=submit]",
                    "a:has-text('Confirm')", "input[type=submit]"]:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    loc.click(timeout=8000)
                    page.wait_for_timeout(6000)
                    dump("ORDER SUBMIT via " + sel, f"url={page.url}\ntext={page.inner_text('body')[:1000]}")
                    break
            except Exception:
                continue

        # ---- back to course ----
        page.goto(COURSE, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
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
            first_html: (document.querySelectorAll('span.course-curriculum__chapter-lesson')[0]||{}).outerHTML?.slice(0,900),
            progress: (document.body.innerText.match(/[0-9]+%[^\\n]{0,20}/g)||[]).slice(0,10),
            enrolled_marker: /Enrol|Start Learning|Course Content|My Courses/i.test(document.body.innerText)
        })""")
        dump("CURRICULUM(ENROLLED)", json.dumps(st, indent=2)[:5000])
        page.screenshot(path=os.path.join(BASE, "_p15_course.png"))

        # click first lesson
        calls = []
        page.on("request", lambda r: calls.append((r.method, r.url, (r.post_data or "")[:250]))
                if r.resource_type in ("xhr", "fetch") else None)
        try:
            page.locator("span.course-curriculum__chapter-lesson").first.click(timeout=8000)
            page.wait_for_timeout(7000)
        except Exception:
            dump("LESSON CLICK ERR", traceback.format_exc()[-600:])
        dump("LESSON PAGE", f"url={page.url}\ntext={page.inner_text('body')[:2500]}")
        dump("NETWORK", json.dumps(calls[-30:], indent=2)[:5000])
        d = page.evaluate("""() => ({
            completeish: Array.from(document.querySelectorAll('button,a,input')).filter(e=>/complete|mark|finish|continue/i.test((e.textContent||e.value||''))).map(e=>({tag:e.tagName,cls:e.className,id:e.id,txt:(e.textContent||e.value||'').trim().slice(0,50)})).slice(0,20),
            active: Array.from(document.querySelectorAll('.course-curriculum__chapter-lesson')).map((e,i)=>({i,cls:e.className,txt:(e.textContent||'').trim().slice(0,40)})).filter(x=>/active|current|complete/i.test(x.cls)).slice(0,10),
            videos: document.querySelectorAll('video').length,
            iframes: Array.from(document.querySelectorAll('iframe')).map(f=>f.src).slice(0,6),
            wistia: !!document.querySelector('.wistia_player')
        })""")
        dump("LESSON DETAIL", json.dumps(d, indent=2)[:5000])
        page.screenshot(path=os.path.join(BASE, "_p15_lesson.png"))
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
