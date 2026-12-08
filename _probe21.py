"""Diagnostic probe 21: capture progress/completion XHR + real survey input element."""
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
        try:
            page.wait_for_function("""() => document.querySelectorAll('a[href*="/courses/take/YEP/"]').length > 20""",
                                   timeout=30000)
        except Exception:
            dump("URL WAIT", "timeout waiting for curriculum links")
        urls = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/courses/take/YEP/"]'))
            .map(a=>a.getAttribute('href'))""")
        dump("URLS", f"{len(urls)}")
        print(json.dumps(urls[:8], indent=1))

        # ---------- capture network during a lesson page ----------
        reqs = []
        page.on("request", lambda r: reqs.append((r.method, r.resource_type, r.url[:220], (r.post_data or "")[:250])))
        vid = next((u for u in urls if "/lessons/" in u), urls[0])
        page.goto("https://course.msmehub.org" + vid, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(12000)
        dump("VIDEO NET", json.dumps([r for r in reqs if r[1] in ("xhr", "fetch", "websocket")], indent=2)[:7000])
        dump("ALL RES TYPES", json.dumps(sorted(set(r[1] for r in reqs))))
        dump("POSTS", json.dumps([r for r in reqs if r[0] == "POST"], indent=2)[:4000])

        # iframe internals: look for wistia player + video element
        fr = page.evaluate("""() => {
            const f = document.querySelector('main iframe');
            if(!f) return {err:'no iframe'};
            try {
                const d = f.contentDocument;
                return {
                    title: d.title,
                    videos: Array.from(d.querySelectorAll('video')).map(v=>({src:(v.currentSrc||v.src||'').slice(0,150),dur:v.duration,ct:v.currentTime,paused:v.paused})),
                    wistia: !!d.querySelector('.wistia_player'),
                    scripts: Array.from(d.querySelectorAll('script[src]')).map(s=>s.src).slice(0,10),
                    body_head: (d.body?.innerText||'').slice(0,300)
                };
            } catch(e) { return {err:String(e), src:f.src}; }
        }""")
        dump("IFRAME", json.dumps(fr, indent=2)[:4000])

        # try seeking to the end inside the iframe
        seek = page.evaluate("""() => {
            const f = document.querySelector('main iframe');
            if(!f) return 'no iframe';
            try {
                const d = f.contentDocument;
                const v = d.querySelector('video');
                if(!v) return 'no video';
                v.muted = true;
                v.currentTime = Math.max(0, (v.duration||60) - 1);
                v.play();
                return {dur:v.duration, ct:v.currentTime, src:(v.currentSrc||'').slice(0,150)};
            } catch(e) { return String(e); }
        }""")
        dump("SEEK", json.dumps(seek)[:800])
        page.wait_for_timeout(6000)
        after = page.evaluate("""() => {
            const m = document.querySelector('main');
            return {
                buttons: Array.from(m?.querySelectorAll('button,a')||[])
                    .map(b=>({tag:b.tagName,cls:String(b.className).slice(0,90),
                              txt:(b.textContent||'').trim().replace(/\\s+/g,' ').slice(0,60),vis:b.offsetParent!==null}))
                    .filter(x=>x.txt).slice(0,30),
                pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0]
            };
        }""")
        dump("AFTER SEEK", json.dumps(after, indent=2)[:4000])
        page.screenshot(path=os.path.join(BASE, "_p21_seek.png"))

        # ---------- survey real inputs ----------
        sur = next((u for u in urls if "/surveys/" in u), urls[0])
        page.goto("https://course.msmehub.org" + sur, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)
        sf = page.evaluate("""() => {
            const m = document.querySelector('main');
            return {
                main_html: (m?.innerHTML||'').slice(0,4000),
                all_inputs: Array.from(document.querySelectorAll('input,select,textarea')).map(i=>({
                    tag:i.tagName,name:i.name,id:i.id,type:i.type,ph:i.placeholder,
                    in_main: !!(m && m.contains(i)),
                    in_iframe: false
                })).slice(0,30),
                iframes: Array.from(m?.querySelectorAll('iframe')||[]).map(f=>({src:f.src, id:f.id, cls:f.className})),
                inputs_outside_main: Array.from(document.querySelectorAll('input')).length,
                m_inputs: m?.querySelectorAll('input,select,textarea').length
            };
        }""")
        dump("SURVEY HTML", json.dumps(sf, indent=2)[:7000])
        page.screenshot(path=os.path.join(BASE, "_p21_survey.png"), full_page=True)
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
