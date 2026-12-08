"""Diagnostic probe 20: completion mechanics + survey form.
 - video lesson: find COMPLETE & CONTINUE in <main>, click, capture ALL requests
 - fetch the course_player play API JSON
 - survey: wait for real inputs inside <main>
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
        urls = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/courses/take/YEP/"]'))
            .map(a=>a.getAttribute('href'))""")

        # ---------- VIDEO lesson ----------
        vid = next(u for u in urls if "/lessons/74933590" in u)
        page.goto("https://course.msmehub.org" + vid, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_function("""() => {
                const m = document.querySelector('main');
                if (!m) return false;
                const b = Array.from(m.querySelectorAll('button,a'));
                return b.some(x => /COMPLETE|CONTINUE/i.test(x.textContent||''));
            }""", timeout=30000)
            dump("VIDEO MAIN READY", "complete-button found")
        except Exception:
            dump("VIDEO MAIN READY", "no complete button within 30s")
        m = page.evaluate("""() => {
            const mm = document.querySelector('main');
            return {
                main_text: (mm?.innerText||'').slice(-1800),
                buttons: Array.from(mm?.querySelectorAll('button,a')||[])
                    .map(b=>({tag:b.tagName,cls:String(b.className).slice(0,90),
                              txt:(b.textContent||'').trim().replace(/\\s+/g,' ').slice(0,60),
                              href:b.getAttribute('href'),vis:b.offsetParent!==null}))
                    .filter(x=>x.txt).slice(0,40),
                footer_html: (mm?.querySelector('footer')?.outerHTML||'').slice(0,1500),
                iframe: Array.from(mm?.querySelectorAll('iframe')||[]).map(f=>f.src)
            };
        }""")
        dump("VIDEO MAIN", json.dumps(m, indent=2)[:7000])

        # play API JSON
        api = page.evaluate("""async () => {
            const f = document.querySelector('main iframe');
            if(!f) return {err:'no iframe'};
            try {
                const r = await fetch(f.src, {credentials:'include'});
                const t = await r.text();
                return {status:r.status, ct:r.headers.get('content-type'), body:t.slice(0,1200)};
            } catch(e) { return {err:String(e)}; }
        }""")
        dump("PLAY API", json.dumps(api, indent=2)[:2500])

        # ---------- click COMPLETE & CONTINUE, capture ALL requests ----------
        reqs = []
        page.on("request", lambda r: reqs.append((r.method, r.resource_type, r.url[:180], (r.post_data or "")[:200])))
        t = time.time()
        cc = page.locator("main button:has-text('COMPLETE'), main a:has-text('COMPLETE')").first
        if cc.count():
            dump("CC INFO", cc.evaluate("e=>({tag:e.tagName,cls:e.className,html:e.outerHTML.slice(0,500)})"))
            cc.click(timeout=12000)
            page.wait_for_timeout(6000)
            dump("AFTER CC", f"url={page.url} ({time.time()-t:.1f}s)")
        else:
            dump("CC INFO", "NOT FOUND")
        dump("REQUESTS", json.dumps(reqs[-40:], indent=2)[:7000])
        prog = page.evaluate("""() => ({
            pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0],
            counts: Array.from(document.querySelectorAll('[class*=chapter-item__header]'))
                .map(h=>(h.innerText||'').replace(/\\s+/g,' ').trim().slice(0,50)).slice(0,15)
        })""")
        dump("PROGRESS", json.dumps(prog, indent=2)[:2500])

        # ---------- SURVEY ----------
        sur = next(u for u in urls if "/surveys/72130357" in u)
        page.goto("https://course.msmehub.org" + sur, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_function("""() => {
                const m = document.querySelector('main');
                return m && (m.querySelectorAll('input,select,textarea').length > 0);
            }""", timeout=30000)
            dump("SURVEY READY", "inputs found")
        except Exception:
            dump("SURVEY READY", "no inputs in 30s")
        sf = page.evaluate("""() => {
            const m = document.querySelector('main');
            return {
                text:(m?.innerText||'').slice(0,2200),
                inputs: Array.from(m?.querySelectorAll('input')||[]).map(i=>({name:i.name,id:i.id,type:i.type,value:i.value,
                    lbl:(i.closest('label')?.textContent||i.parentElement?.textContent||'').trim().replace(/\\s+/g,' ').slice(0,120)})).slice(0,40),
                selects: Array.from(m?.querySelectorAll('select')||[]).map(s=>({name:s.name,id:s.id,opts:Array.from(s.options).map(o=>o.textContent.trim()).slice(0,25)})),
                buttons: Array.from(m?.querySelectorAll('button,input[type=submit],a')||[])
                    .map(b=>({tag:b.tagName,cls:String(b.className).slice(0,80),txt:(b.textContent||b.value||'').trim().replace(/\\s+/g,' ').slice(0,50)})).filter(x=>x.txt).slice(0,30)
            };
        }""")
        dump("SURVEY FORM", json.dumps(sf, indent=2)[:7000])
        page.screenshot(path=os.path.join(BASE, "_p20_survey.png"), full_page=True)
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
