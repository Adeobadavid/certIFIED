"""Diagnostic probe 26: why does registration sometimes fail?"""
import os, sys, json, time, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession
from data.generator import generate_profile

HOME = "https://course.msmehub.org/"
T0 = time.time()


def ts():
    return f"[{time.time()-T0:6.1f}s]"


def dump(label, text):
    print(f"\n{'='*70}\n{label} {ts()}\n{'='*70}")
    print(str(text)[:6000])


def main():
    p = generate_profile(scenario="default")
    print("participant:", p["full_name"], p["email"], "pw:", p["password"])
    b = BrowserSession(headless=True, timeout_ms=60000)
    b.start()
    page = b.page
    try:
        for attempt in range(3):
            posts = []
            page.on("response", lambda r: posts.append((r.status, r.url[:120])) if "/users" in r.url else None)
            t = time.time()
            page.goto(HOME + "users/sign_up", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1500)
            # wait for recaptcha to be ready
            rc = page.evaluate("""() => ({
                grecaptcha: typeof grecaptcha !== 'undefined',
                ready: typeof grecaptcha !== 'undefined' && !!(grecaptcha.execute||grecaptcha.ready),
                script: !!document.querySelector('script[src*="recaptcha"]')
            })""")
            dump(f"ATTEMPT {attempt+1} RECAPTCHA", json.dumps(rc))
            dump("FORM FIELDS", json.dumps(page.evaluate("""() => Array.from(document.querySelectorAll('input,select,textarea')).map(i=>({
                tag:i.tagName, type:i.type, id:i.id, name:i.name, ph:i.placeholder,
                val:(i.value||'').slice(0,40), required:i.required, vis:i.offsetParent!==null}))"""), indent=2)[:2500])

            page.fill("#user\\[first_name\\]", p["first_name"])
            page.fill("#user\\[last_name\\]", p["last_name"])
            page.fill("#user\\[email\\]", p["email"])
            page.fill("#user\\[password\\]", p["password"])
            cb = page.locator("#user\\[terms\\]").first
            if cb.count() and not cb.is_checked():
                cb.check(timeout=4000)
            hp = page.locator("#confirm-email").first
            if hp.count():
                hp.fill("")   # honeypot must stay empty
            page.wait_for_timeout(1200)
            btn = page.locator("button.g-recaptcha").first
            dump("SUBMIT BTN", json.dumps(btn.evaluate("e=>({cls:e.className,html:e.outerHTML.slice(0,300),disabled:e.disabled})")))
            btn.click(timeout=10000)
            page.wait_for_timeout(8000)
            state = page.evaluate("""() => ({
                url:location.href,
                err:Array.from(document.querySelectorAll('[class*=error],[class*=flash],[role=alert],.alert'))
                    .map(e=>(e.innerText||'').trim().replace(/\\s+/g,' ')).filter(Boolean).slice(0,8),
                bodyHead:document.body.innerText.slice(0,700),
                hasDashboard:/MY DASHBOARD/i.test(document.body.innerText),
                signedIn:/SIGN IN/i.test(document.body.innerText)
            })""")
            dump(f"ATTEMPT {attempt+1} RESULT", json.dumps(state, indent=2)[:2500])
            dump("POSTS", json.dumps(posts[-10:], indent=2))
            page.screenshot(path=os.path.join(BASE, f"_p26_signup_{attempt}.png"), full_page=True)
            if state.get("hasDashboard") or "/collections" in state.get("url", ""):
                dump("REGISTERED", f"attempt {attempt+1} in {time.time()-t:.1f}s")
                break
            # change email for the retry (account may already exist)
            p["email"] = f"{p['first_name'].lower()}.{p['last_name'].lower()}.{int(time.time())}@gmail.com"
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
