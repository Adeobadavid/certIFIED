"""Diagnostic probe 18: per-lesson mechanics.
 1) survey lesson ('Get to Know You') -> controls + submit
 2) video lesson -> locate COMPLETE & CONTINUE, ff video, complete
 3) timings + progress effect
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
        page.goto(PUBLIC, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        page.locator("a:has-text('Enrol Now')").first.click(timeout=10000)
        page.wait_for_timeout(4000)
        dump("PLAYER", page.url)

        urls = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/courses/take/YEP/"]'))
            .map(a=>({href:a.getAttribute('href'), txt:(a.textContent||'').trim().replace(/\\s+/g,' ').slice(0,60)}))""")
        dump("URL COUNT", f"{len(urls)} links")
        print(json.dumps(urls[:4], indent=2))
        print(json.dumps(urls[-6:], indent=2))

        # ---------- SURVEY lesson ----------
        sur = next((u for u in urls if "/surveys/" in u["href"]), None)
        if sur:
            t = time.time()
            page.goto("https://course.msmehub.org" + sur["href"],
                      wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            dump("SURVEY LOADED", f"{sur['href']} ({time.time()-t:.1f}s)")
            sf = page.evaluate("""() => ({
                text: document.body.innerText.slice(0,1800),
                selects: Array.from(document.querySelectorAll('select')).map(s=>({name:s.name,id:s.id,opts:Array.from(s.options).map(o=>o.textContent.trim())})),
                radios: Array.from(document.querySelectorAll("input[type=radio]")).map(r=>({name:r.name,value:r.value,label:(r.closest('label')?.textContent||r.parentElement?.textContent||'').trim().slice(0,80)})).slice(0,40),
                checkboxes: Array.from(document.querySelectorAll("input[type=checkbox]")).map(c=>({name:c.name,id:c.id,label:(c.closest('label')?.textContent||'').trim().slice(0,80)})).slice(0,30),
                texts: Array.from(document.querySelectorAll("input[type=text],input:not([type])")).map(i=>({name:i.name,id:i.id,ph:i.placeholder})).slice(0,20),
                buttons: Array.from(document.querySelectorAll('button,input[type=submit],a.button')).map(b=>({tag:b.tagName,cls:b.className.slice(0,70),txt:(b.textContent||b.value||'').trim().slice(0,50)})).filter(x=>x.txt).slice(0,25)
            })""")
            dump("SURVEY FORM", json.dumps(sf, indent=2)[:7000])
            page.screenshot(path=os.path.join(BASE, "_p18_survey.png"), full_page=True)

        # ---------- VIDEO lesson ----------
        vid = next((u for u in urls if "/lessons/" in u["href"]), None)
        if vid:
            t = time.time()
            page.goto("https://course.msmehub.org" + vid["href"],
                      wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
            dump("VIDEO LOADED", f"{vid['href']} ({time.time()-t:.1f}s)")
            vb = page.evaluate("""() => ({
                buttons: Array.from(document.querySelectorAll('button,input[type=submit],a.button,a[class*=complete]'))
                    .map(b=>({tag:b.tagName,cls:b.className.slice(0,80),txt:(b.textContent||b.value||'').trim().slice(0,50),
                              vis:b.offsetParent!==null})).filter(x=>x.txt).slice(0,30),
                iframes: Array.from(document.querySelectorAll('iframe')).map(f=>f.src).slice(0,8),
                videos: document.querySelectorAll('video').length,
                pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0]
            })""")
            dump("VIDEO PAGE", json.dumps(vb, indent=2)[:6000])
            page.screenshot(path=os.path.join(BASE, "_p18_video.png"), full_page=True)

            # scroll down to reveal completion controls
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(800)
            vb2 = page.evaluate("""() => ({
                buttons: Array.from(document.querySelectorAll('button,input[type=submit],a.button'))
                    .map(b=>({tag:b.tagName,cls:b.className.slice(0,80),txt:(b.textContent||b.value||'').trim().slice(0,60),vis:b.offsetParent!==null}))
                    .filter(x=>x.txt).slice(0,30)
            })""")
            dump("VIDEO PAGE AFTER SCROLL", json.dumps(vb2, indent=2)[:5000])

            # fast-forward video
            ff = page.evaluate("""() => {
                let n=0;
                for (const f of [document].concat(Array.from(document.querySelectorAll('iframe')))) {
                    try {
                        const d = f.contentDocument; if(!d) continue;
                        d.querySelectorAll('video').forEach(v=>{v.muted=true; v.currentTime=v.duration||0; n++;});
                    } catch(e){}
                }
                document.querySelectorAll('video').forEach(v=>{v.muted=true; v.currentTime=v.duration||0; n++;});
                return n;
            }""")
            dump("FF RESULT", f"videos touched={ff}")

            # click COMPLETE & CONTINUE
            calls=[]
            page.on("request", lambda r: calls.append((r.method,r.url,(r.post_data or '')[:200]))
                    if r.resource_type in ("xhr","fetch") else None)
            t=time.time()
            cc = page.locator("button:has-text('COMPLETE & CONTINUE')").first
            if cc.count():
                dump("CC INFO", cc.evaluate("e=>({cls:e.className,html:e.outerHTML.slice(0,400)})"))
                cc.click(timeout=12000)
                page.wait_for_timeout(5000)
                dump("AFTER CC", f"url={page.url} ({time.time()-t:.1f}s)\n" + page.inner_text("body")[:700])
            else:
                dump("CC INFO", "NOT FOUND")
            dump("NETWORK", json.dumps(calls[-20:], indent=2)[:4000])
            page.screenshot(path=os.path.join(BASE, "_p18_aftercc.png"), full_page=False)
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
