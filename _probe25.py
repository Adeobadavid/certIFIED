"""Diagnostic probe 25: robust enrolment. Inspect the /order page and find the path to the player."""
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
    print(str(text)[:6000])


def goto_retry(page, url, tries=3):
    last = None
    for i in range(tries):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            return True
        except Exception as e:
            last = e
            print(f"  nav retry {i+1}: {str(e)[:100]}")
            page.wait_for_timeout(2500)
    raise last


def sign_up(page, p):
    for attempt in range(4):
        try:
            page.goto(HOME + "users/sign_up", wait_until="domcontentloaded", timeout=60000)
            break
        except Exception as e:
            print(f"  signup nav retry {attempt+1}: {str(e)[:100]}")
            page.wait_for_timeout(3000)
    page.wait_for_timeout(1500)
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
        t0 = time.time()
        sign_up(page, p)
        dump("SIGNUP DONE", f"{time.time()-t0:.1f}s url={page.url}")

        # ---------- public page: what CTAs exist ----------
        goto_retry(page, PUBLIC)
        page.wait_for_timeout(2500)
        ctas = page.evaluate("""() => ({
            url:location.href,
            links:Array.from(document.querySelectorAll('a,button')).map(a=>({
                tag:a.tagName, cls:String(a.className).slice(0,60),
                txt:(a.innerText||'').trim().replace(/\\s+/g,' ').slice(0,45),
                href:(a.getAttribute('href')||'').slice(0,90),
                vis:a.offsetParent!==null})).filter(x=>x.txt).slice(0,30),
            enrolled: /You are not enrolled/i.test(document.body.innerText)
        })""")
        dump("PUBLIC CTAS", json.dumps(ctas, indent=2)[:4000])

        # ---------- click Enrol Now, watch where it goes ----------
        reqs = []
        page.on("request", lambda r: reqs.append((r.method, r.url[:180], (r.post_data or "")[:200]))
                if "course.msmehub.org" in r.url else None)
        t = time.time()
        page.locator("a:has-text('Enrol Now')").first.click(timeout=15000)
        page.wait_for_timeout(8000)
        dump("AFTER ENROL CLICK", f"url={page.url} ({time.time()-t:.1f}s)")
        dump("ENROL REQS", json.dumps(reqs[-25:], indent=2)[:4000])

        if "/order" in page.url:
            page.wait_for_timeout(8000)
            dump("ORDER PAGE", page.url + "\n" + page.inner_text("body")[:1500])
            dump("ORDER HTML", page.evaluate("""() => ({
                buttons:Array.from(document.querySelectorAll('button,a,input')).map(b=>({
                    tag:b.tagName, cls:String(b.className).slice(0,60),
                    txt:(b.innerText||b.value||'').trim().slice(0,40),
                    href:(b.getAttribute('href')||'').slice(0,80), vis:b.offsetParent!==null})).slice(0,25),
                body_len:document.body.innerHTML.length
            })"""))
            page.screenshot(path=os.path.join(BASE, "_p25_order.png"), full_page=True)

        # ---------- try direct player ----------
        t = time.time()
        goto_retry(page, "https://course.msmehub.org/courses/take/YEP")
        page.wait_for_timeout(5000)
        n = page.evaluate("""() => document.querySelectorAll('a[href*="/courses/take/YEP/"]').length""")
        dump("DIRECT PLAYER", f"url={page.url} links={n} ({time.time()-t:.1f}s)")

        # ---------- if still not enrolled, click Enrol Now again from player/public ----------
        if n == 0:
            goto_retry(page, PUBLIC)
            page.wait_for_timeout(3000)
            btn = page.locator("a:has-text('Enrol Now')").first
            if btn.count():
                t = time.time()
                btn.click(timeout=15000)
                page.wait_for_timeout(8000)
                n = page.evaluate("""() => document.querySelectorAll('a[href*="/courses/take/YEP/"]').length""")
                dump("SECOND ENROL", f"url={page.url} links={n} ({time.time()-t:.1f}s)")

        # ---------- enrollment API ----------
        api = page.evaluate("""async () => {
            const out={};
            for (const u of ['/api/course_player/v2/enrollments?course_slug=YEP',
                             '/api/course_player/v2/courses/YEP']) {
              try { const r=await fetch(u,{credentials:'include'}); const t=await r.text(); out[u]={s:r.status, b:t.slice(0,700)}; }
              catch(e){ out[u]=String(e); }
            }
            return out;
        }""")
        dump("ENROLL API", json.dumps(api, indent=2)[:3500])
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
