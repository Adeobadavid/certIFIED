"""Diagnostic probe 19: wait for async content, dump rendered survey + video lesson."""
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


def wait_content(page, timeout=25000):
    """Wait until the player content panel has real content (not 'Loading...')."""
    try:
        page.wait_for_function("""() => {
            const els = Array.from(document.querySelectorAll(
              '[class*=course-player__content], [class*=lesson-content], main'));
            return els.some(e => (e.innerText||'').trim().length > 120 &&
                                 !/^\\s*Enable fullscreen\\s*Loading/i.test((e.innerText||'').trim()));
        }""", timeout=timeout)
        return True
    except Exception:
        return False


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
        urls = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/courses/take/YEP/"]'))
            .map(a=>a.getAttribute('href'))""")
        dump("URLS", f"{len(urls)}")
        print(json.dumps(urls, indent=1))

        # container classnames
        cont = page.evaluate("""() => Array.from(document.querySelectorAll('div,section,main'))
            .map(e=>({cls:e.className, tag:e.tagName, len:(e.innerText||'').length}))
            .filter(x=>typeof x.cls==='string' && /course-player|lesson|content/i.test(x.cls) && x.len>50)
            .slice(0,25)""")
        dump("CONTAINERS", json.dumps(cont, indent=2)[:4000])

        # ---------- SURVEY ----------
        sur = next(u for u in urls if "/surveys/72130357" in u)
        t = time.time()
        page.goto("https://course.msmehub.org" + sur, wait_until="domcontentloaded", timeout=60000)
        ok = wait_content(page)
        dump("SURVEY READY", f"waited={ok} ({time.time()-t:.1f}s)")
        sf = page.evaluate("""() => {
            const panel = document.querySelector('.course-player__content') ||
                          document.querySelector('[class*=course-player__content]') || document.body;
            return {
                panel_cls: panel.className,
                text: (panel.innerText||'').slice(0,2500),
                selects: Array.from(panel.querySelectorAll('select')).map(s=>({name:s.name,id:s.id,opts:Array.from(s.options).map(o=>o.textContent.trim()).slice(0,20)})),
                radios: Array.from(panel.querySelectorAll("input[type=radio]")).map(r=>({name:r.name,value:r.value,label:(r.closest('label')?.textContent||r.parentElement?.textContent||'').trim().slice(0,100)})).slice(0,40),
                checkboxes: Array.from(panel.querySelectorAll("input[type=checkbox]")).map(c=>({name:c.name,id:c.id,label:(c.closest('label')?.textContent||'').trim().slice(0,100)})).slice(0,30),
                textinputs: Array.from(panel.querySelectorAll("input[type=text],input:not([type])")).map(i=>({name:i.name,id:i.id,ph:i.placeholder})).slice(0,20),
                buttons: Array.from(panel.querySelectorAll('button,input[type=submit],a.button,a[class*=submit]')).map(b=>({tag:b.tagName,cls:String(b.className).slice(0,70),txt:(b.textContent||b.value||'').trim().slice(0,50)})).filter(x=>x.txt).slice(0,25),
                html_head: panel.innerHTML.slice(0,1200)
            };
        }""")
        dump("SURVEY RENDERED", json.dumps(sf, indent=2)[:7000])
        page.screenshot(path=os.path.join(BASE, "_p19_survey.png"), full_page=True)

        # ---------- VIDEO ----------
        vid = next(u for u in urls if "/lessons/74933590" in u)
        t = time.time()
        page.goto("https://course.msmehub.org" + vid, wait_until="domcontentloaded", timeout=60000)
        ok = wait_content(page)
        page.wait_for_timeout(3000)
        dump("VIDEO READY", f"waited={ok} ({time.time()-t:.1f}s)")
        vb = page.evaluate("""() => {
            const panel = document.querySelector('.course-player__content') ||
                          document.querySelector('[class*=course-player__content]') || document.body;
            return {
                panel_cls: panel.className,
                text: (panel.innerText||'').slice(0,2000),
                buttons: Array.from(panel.querySelectorAll('button,input[type=submit],a.button,a[class*=complete],a[class*=submit]'))
                    .map(b=>({tag:b.tagName,cls:String(b.className).slice(0,90),txt:(b.textContent||b.value||'').trim().slice(0,60),vis:b.offsetParent!==null})).filter(x=>x.txt).slice(0,30),
                iframes: Array.from(panel.querySelectorAll('iframe')).map(f=>f.src).slice(0,8),
                videos: panel.querySelectorAll('video').length,
                html_tail: panel.innerHTML.slice(-2500)
            };
        }""")
        dump("VIDEO RENDERED", json.dumps(vb, indent=2)[:7000])
        page.screenshot(path=os.path.join(BASE, "_p19_video.png"), full_page=True)
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
