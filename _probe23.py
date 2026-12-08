"""Diagnostic probe 23: radio markup, non-video lesson completion, ordering."""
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
    last = None
    for attempt in range(4):
        try:
            page.goto(HOME + "users/sign_up", wait_until="domcontentloaded", timeout=60000)
            break
        except Exception as e:
            last = e
            print(f"  signup nav retry {attempt+1}: {str(e)[:120]}")
            page.wait_for_timeout(3000)
    else:
        raise last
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


def seek_video_end(page):
    """Seek the player iframe video to the end -> lesson auto-completes."""
    try:
        page.wait_for_function("""() => {
            const f=document.querySelector('main iframe');
            try { return !!(f && f.contentDocument && f.contentDocument.querySelector('video')); } catch(e){ return false; }
        }""", timeout=20000)
    except Exception:
        pass
    r = page.evaluate("""() => {
        const f=document.querySelector('main iframe');
        if(!f) return 'no-iframe';
        try {
            const v=f.contentDocument.querySelector('video');
            if(!v) return 'no-video';
            v.muted=true;
            if(v.duration && v.currentTime < v.duration-1.5) v.currentTime=v.duration-1.0;
            v.play();
            return {dur:v.duration, ct:v.currentTime, ended:v.ended};
        } catch(e){ return String(e); }
    }""")
    page.wait_for_timeout(3500)
    return r


def goto_retry(page, url, tries=3, wait="domcontentloaded"):
    last = None
    for i in range(tries):
        try:
            page.goto(url, wait_until=wait, timeout=60000)
            return True
        except Exception as e:
            last = e
            print(f"  nav retry {i+1} {url[:70]}: {str(e)[:100]}")
            page.wait_for_timeout(2500)
    raise last


def enrol(page):
    for attempt in range(3):
        goto_retry(page, PUBLIC)
        page.wait_for_timeout(1500)
        btn = page.locator("a:has-text('Enrol Now')").first
        if btn.count():
            btn.click(timeout=12000)
            page.wait_for_timeout(6000)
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
        sign_up(page, p)
        enrol(page)
        urls = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/courses/take/YEP/"]'))
            .map(a=>a.getAttribute('href'))""")
        dump("URLS", f"{len(urls)}")
        print(json.dumps(urls, indent=1))
        if not urls:
            dump("PAGE", page.url + "\n" + page.inner_text("body")[:1200])
            page.screenshot(path=os.path.join(BASE, "_p23_fail.png"), full_page=True)
            return

        # ---------- 1. welcome video: seek to end ----------
        t = time.time()
        goto_retry(page, "https://course.msmehub.org" + urls[0])
        page.wait_for_timeout(2500)
        r = seek_video_end(page)
        dump("VIDEO SEEK", f"{r} ({time.time()-t:.1f}s)")
        st = page.evaluate("""() => ({
            pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0],
            btns:Array.from(document.querySelector('main')?.querySelectorAll('button')||[])
                .map(x=>(x.innerText||'').trim()).filter(Boolean).slice(0,10),
            ch:Array.from(document.querySelectorAll('[class*=chapter-item__header]'))
                .map(h=>(h.innerText||'').replace(/\\s+/g,' ').trim().slice(0,34)).slice(0,3)
        })""")
        dump("AFTER VIDEO", json.dumps(st, indent=2)[:2000])

        # ---------- 2. survey: dump Q2 radio markup, answer by clicking visible label ----------
        sur = next(u for u in urls if "/surveys/72130357" in u)
        goto_retry(page, "https://course.msmehub.org" + sur)
        page.wait_for_timeout(6000)
        # Q1 phone
        page.locator(".course-player__survey textarea").first.fill("08012345678")
        page.wait_for_timeout(400)
        page.locator(".course-player__survey button").first.click(timeout=8000, force=True)
        page.wait_for_timeout(2000)
        q2 = page.evaluate("""() => {
            const q=document.querySelector('.course-player__survey');
            return {html:(q?.innerHTML||'').slice(0,2500),
                    text:(q?.innerText||'').slice(0,800),
                    radios:Array.from(q?.querySelectorAll('input[type=radio]')||[]).map(r=>({
                        id:r.id,name:r.name,value:r.value,cls:r.className,
                        parent:r.parentElement?.outerHTML.slice(0,300)}))};
        }""")
        dump("Q2 MARKUP", json.dumps(q2, indent=2)[:6000])

        # try clicking a visible label/choice
        clicked = page.evaluate("""() => {
            const q=document.querySelector('.course-player__survey');
            const opts=Array.from(q.querySelectorAll('label, [class*=survey__choice], li, .form-control'));
            const t=opts.find(o=>/male|female/i.test(o.innerText||''));
            if(t){ t.click(); return {tag:t.tagName, txt:(t.innerText||'').trim().slice(0,40)}; }
            return null;
        }""")
        dump("CLICK TRY", json.dumps(clicked))
        page.wait_for_timeout(1500)
        after = page.evaluate("""() => ({
            prog:document.querySelector('.course-player__proctor-progress')?.innerText?.trim(),
            checked:Array.from(document.querySelectorAll('.course-player__survey input[type=radio]')).map(r=>r.checked),
            btn:Array.from(document.querySelectorAll('.course-player__survey button')).map(b=>({t:(b.innerText||'').trim(),d:b.disabled}))
        })""")
        dump("AFTER CLICK", json.dumps(after, indent=2)[:1500])
        page.screenshot(path=os.path.join(BASE, "_p23_q2.png"), full_page=True)

        # ---------- 3. non-video lesson types ----------
        for kind, url in [("TEXT", next((u for u in urls if "/texts/" in u), urls[1])),
                          ("QUIZ", next((u for u in urls if "/quizzes/" in u), urls[1])),
                          ("PDF", next((u for u in urls if "/pdfs/" in u), urls[1]))]:
            t = time.time()
            goto_retry(page, "https://course.msmehub.org" + url)
            page.wait_for_timeout(5000)
            info = page.evaluate("""() => {
                const m=document.querySelector('main');
                return {text:(m?.innerText||'').slice(0,700),
                        btns:Array.from(m?.querySelectorAll('button,a')||[]).map(b=>({
                            tag:b.tagName, cls:String(b.className).slice(0,70),
                            txt:(b.innerText||'').trim().replace(/\\s+/g,' ').slice(0,45),
                            dis:b.disabled, vis:b.offsetParent!==null})).filter(x=>x.txt).slice(0,18),
                        inputs:Array.from(m?.querySelectorAll('input,textarea')||[]).length};
            }""")
            dump(f"{kind} {url} ({time.time()-t:.1f}s)", json.dumps(info, indent=2)[:3500])
            page.screenshot(path=os.path.join(BASE, f"_p23_{kind.lower()}.png"), full_page=True)
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
