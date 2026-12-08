"""Diagnostic probe 22: walk both surveys question-by-question, dump prompts/choices,
auto-answer (prefer 'Z - Adebayo John' for 'hear about us'), and find the certificate CTA."""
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


def survey_state(page):
    return page.evaluate("""() => {
        const m = document.querySelector('main');
        const q = m?.querySelector('.course-player__survey');
        if (!q) return {none:true, text:(m?.innerText||'').slice(0,600)};
        const prompt = q.querySelector('[class*=survey__prompt]')?.innerText?.trim() || '';
        const progress = q.querySelector('[class*=proctor-progress]')?.innerText?.trim() || '';
        const radios = Array.from(q.querySelectorAll('input[type=radio]')).map(r=>({
            id:r.id,name:r.name,value:r.value,checked:r.checked,
            label:(r.closest('label')?.innerText||r.parentElement?.innerText||'').trim().replace(/\\s+/g,' ').slice(0,110)}));
        const checks = Array.from(q.querySelectorAll('input[type=checkbox]')).map(r=>({
            id:r.id,name:r.name,value:r.value,
            label:(r.closest('label')?.innerText||r.parentElement?.innerText||'').trim().replace(/\\s+/g,' ').slice(0,110)}));
        const tas = Array.from(q.querySelectorAll('textarea')).map(t=>({id:t.id,ph:t.placeholder}));
        const texts = Array.from(q.querySelectorAll('input[type=text]')).map(t=>({id:t.id,name:t.name,ph:t.placeholder}));
        const sels = Array.from(q.querySelectorAll('select')).map(s=>({id:s.id,name:s.name,opts:Array.from(s.options).map(o=>o.textContent.trim()).slice(0,30)}));
        const btns = Array.from(q.querySelectorAll('button')).map(b=>({txt:(b.innerText||'').trim(),disabled:b.disabled})).filter(x=>x.txt);
        const html = q.innerHTML.slice(0, 900);
        return {prompt, progress, radios, checks, tas, texts, sels, btns, html,
                main_text:(m.innerText||'').slice(0,900)};
    }""")


def answer_one(page, prefer_z):
    st = survey_state(page)
    if st.get("none"):
        return st, "no-survey"
    if st.get("tas"):
        page.locator(".course-player__survey textarea").first.fill("08012345678")
    elif st.get("texts"):
        page.locator(".course-player__survey input[type=text]").first.fill("Test User")
    elif st.get("radios"):
        target = None
        if prefer_z:
            for r in st["radios"]:
                if "z - adebayo john" in (r["label"] or "").lower() or (r["label"] or "").strip().lower().startswith("z "):
                    target = r
                    break
        if not target:
            target = st["radios"][0]
        page.locator(f"#{target['id']}").first.check(timeout=5000, force=True)
    elif st.get("checks"):
        page.locator(f"#{st['checks'][0]['id']}").first.check(timeout=5000, force=True)
    elif st.get("sels"):
        page.locator(".course-player__survey select").first.select_option(index=1)
    page.wait_for_timeout(500)
    btn = page.locator(".course-player__survey button:has-text('Confirm'), button:has-text('Submit'), button:has-text('Next')").first
    if btn.count():
        btn.click(timeout=8000, force=True)
    else:
        dump("NO CONFIRM BUTTON", json.dumps(st.get("btns")))
    page.wait_for_timeout(1800)
    return st, "answered"


def run_survey(page, url, prefer_z, label):
    page.goto("https://course.msmehub.org" + url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(6000)
    dump(f"{label} Q1", json.dumps(survey_state(page), indent=2)[:4000])
    for i in range(12):
        try:
            st, action = answer_one(page, prefer_z)
        except Exception:
            dump(f"{label} ERR", traceback.format_exc()[-1200:])
            break
        if action == "no-survey":
            break
        print(f"  {label} answered Q{i+1}: {st.get('progress')} | {st.get('prompt')[:70]}")
        time.sleep(0.5)
        done = page.evaluate("""() => {
            const m=document.querySelector('main');
            const t=(m?.innerText||'');
            return {has_survey: !!m?.querySelector('.course-player__survey'),
                    txt:t.slice(0,500), pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0]};
        }""")
        if not done["has_survey"]:
            dump(f"{label} SURVEY DONE", json.dumps(done, indent=2)[:2000])
            break
    page.screenshot(path=os.path.join(BASE, f"_p22_{label}.png"), full_page=True)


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
            page.wait_for_function("""() => document.querySelectorAll('a[href*="/courses/take/YEP/"]').length > 20""", timeout=30000)
        except Exception:
            pass
        urls = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/courses/take/YEP/"]'))
            .map(a=>a.getAttribute('href'))""")
        dump("URLS", f"{len(urls)}")
        print(json.dumps(urls, indent=1))

        sur1 = next((u for u in urls if "/surveys/72130357" in u), None)
        sur2 = next((u for u in urls if "/surveys/72020029" in u), None)
        if sur1:
            run_survey(page, sur1, True, "gettoknow")
        if sur2:
            run_survey(page, sur2, True, "hearfrmyou")

        # certificate CTA hunt on the player page
        page.goto("https://course.msmehub.org/courses/take/YEP", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        cta = page.evaluate("""() => ({
            texts: Array.from(document.querySelectorAll('a,button,div,span'))
                .map(e=>(e.textContent||'').trim())
                .filter(t=>/certificate/i.test(t) && t.length<80).slice(0,20),
            links: Array.from(document.querySelectorAll('a[href*="certificate"],a[href*="Certificate"]'))
                .map(a=>({href:a.href,txt:(a.innerText||'').trim()}))
        })""")
        dump("CERT CTA", json.dumps(cta, indent=2)[:3000])
        dump("PROGRESS NOW", page.evaluate("""() => ({
            pct:(document.body.innerText.match(/([0-9]+% complete)/)||[])[0],
            counts: Array.from(document.querySelectorAll('[class*=chapter-item__header]'))
                .map(h=>(h.innerText||'').replace(/\\s+/g,' ').trim().slice(0,40)).slice(0,15)
        })"""))
    except Exception:
        dump("FATAL", traceback.format_exc()[-2500:])
    finally:
        b.stop()


if __name__ == "__main__":
    main()
