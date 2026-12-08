"""Diagnostic probe 24: capture the exact completion API call.
After the video ends, Thinkific posts progress. We record every request AFTER the seek,
including response bodies, so we can call the API directly later (no page load per lesson).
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


def enrol(page):
    for attempt in range(3):
        goto_retry(page, PUBLIC)
        page.wait_for_timeout(1500)
        btn = page.locator("a:has-text('Enrol Now')").first
        if btn.count():
            btn.click(timeout=12000)
            page.wait_for_timeout(5000)
        if "/courses/take/" in page.url:
            try:
                page.wait_for_function("""() => document.querySelectorAll('a[href*="/courses/take/YEP/"]').length > 20""",
                                       timeout=25000)
                return True
            except Exception:
                pass
        print(f"  enrol retry {attempt+1} (url={page.url})")
    return False


def main():
    p = generate_profile(scenario="default")
    print("participant:", p["full_name"], p["email"])
    b = BrowserSession(headless=True, timeout_ms=60000)
    b.start()
    page = b.page
    try:
        t0 = time.time()
        sign_up(page, p)
        enrol(page)
        dump("SETUP", f"signup+enrol = {time.time()-t0:.1f}s")
        urls = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/courses/take/YEP/"]'))
            .map(a=>a.getAttribute('href'))""")
        dump("URLS", f"{len(urls)}")
        print(json.dumps(urls[:3], indent=1))

        # ---------- record requests AFTER a marker ----------
        REC = {"on": False, "reqs": [], "resp": {}}
        def on_req(r):
            if REC["on"]:
                REC["reqs"].append((r.method, r.resource_type, r.url[:250], (r.post_data or "")[:300]))
        def on_resp(r):
            if REC["on"] and r.url.startswith("https://course.msmehub.org/api/"):
                try:
                    REC["resp"][r.url[:250]] = r.text()[:1200]
                except Exception:
                    REC["resp"][r.url[:250]] = "<no body>"
        page.on("request", on_req)
        page.on("response", on_resp)

        t = time.time()
        goto_retry(page, "https://course.msmehub.org" + urls[0])
        page.wait_for_timeout(2000)
        # wait until video metadata is ready
        try:
            page.wait_for_function("""() => {
                const f=document.querySelector('main iframe');
                try { const v=f && f.contentDocument && f.contentDocument.querySelector('video');
                      return !!(v && isFinite(v.duration) && v.duration>0); } catch(e){ return false; }
            }""", timeout=30000)
        except Exception:
            dump("VIDEO META", "timeout")
        REC["on"] = True
        seek = page.evaluate("""() => {
            const f=document.querySelector('main iframe');
            if(!f) return 'no-iframe';
            try {
                const v=f.contentDocument.querySelector('video');
                if(!v) return 'no-video';
                v.muted=true;
                v.currentTime=Math.max(0, v.duration-1.0);
                v.play();
                return {dur:v.duration, ct:v.currentTime};
            } catch(e){ return String(e); }
        }""")
        dump("SEEK", json.dumps(seek))
        page.wait_for_timeout(8000)
        REC["on"] = False
        dump("POST-SEEK REQUESTS", json.dumps([r for r in REC["reqs"]
                                               if "course.msmehub.org" in r[2]], indent=2)[:7000])
        dump("API RESPONSES", json.dumps(REC["resp"], indent=2)[:5000])

        st = page.evaluate("""() => ({
            pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0],
            btns:Array.from(document.querySelector('main')?.querySelectorAll('button')||[])
                .map(x=>(x.innerText||'').trim()).filter(Boolean).slice(0,10),
            ch:Array.from(document.querySelectorAll('[class*=chapter-item__header]'))
                .map(h=>(h.innerText||'').replace(/\\s+/g,' ').trim().slice(0,34)).slice(0,3)
        })""")
        dump("STATE", json.dumps(st, indent=2)[:2000])
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
