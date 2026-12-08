"""Diagnostic probe 12: expand curriculum correctly, map lesson links,
capture network calls for lesson completion + certificate flow."""
import os, sys, json, time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession

URL = "https://course.msmehub.org/courses/YEP"
PROFILE = os.path.join(BASE, "data", "browser-profile")


def dump(label, text):
    print(f"\n{'='*70}\n{label}\n{'='*70}")
    print(str(text)[:7000])


def main():
    b = BrowserSession(headless=True, timeout_ms=60000, user_data_dir=PROFILE)
    b.start()
    page = b.page
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)

        # --- 1) show more chapters ---
        more = page.locator(".course-curriculum__chapter-toggle button")
        if more.count():
            print("show-more button:", more.first.inner_text())
            more.first.click()
            page.wait_for_timeout(800)

        # --- 2) expand every collapsed chapter exactly once ---
        for _ in range(3):
            n = page.locator(
                "button.course-curriculum__chapter-header[aria-expanded='false']").count()
            if n == 0:
                break
            for i in range(n):
                try:
                    page.locator(
                        "button.course-curriculum__chapter-header"
                        "[aria-expanded='false']").nth(i).click(timeout=3000)
                except Exception:
                    pass
            page.wait_for_timeout(400)
        dump("EXPANDED STATE", page.evaluate("""() => ({
            chapters: document.querySelectorAll('.course-curriculum__chapter').length,
            hidden_chapters: document.querySelectorAll('.course-curriculum__chapter.hidden').length,
            expanded: document.querySelectorAll("button.course-curriculum__chapter-header[aria-expanded='true']").length,
            lessons: document.querySelectorAll('span.course-curriculum__chapter-lesson').length,
            visible_lessons: Array.from(document.querySelectorAll('span.course-curriculum__chapter-lesson')).filter(e=>e.offsetParent!==null).length
        })"""))

        # --- 3) full LI markup for a few lessons ---
        lis = page.evaluate("""() => {
            const out=[];
            document.querySelectorAll('span.course-curriculum__chapter-lesson').forEach((s,i)=>{
                if (out.length>=4) return;
                const li=s.closest('li');
                out.push({i, li_html: li ? li.outerHTML.slice(0,1200) : null});
            });
            return out;
        }""")
        dump("LESSON LI MARKUP", json.dumps(lis, indent=2)[:7000])

        # --- 4) click the first lesson, capture network + resulting URL ---
        calls = []
        def on_req(req):
            if req.resource_type in ("xhr", "fetch"):
                calls.append((req.method, req.url, (req.post_data or "")[:300]))
        page.on("request", on_req)

        target = page.locator("span.course-curriculum__chapter-lesson").first
        target.click(timeout=8000)
        page.wait_for_timeout(6000)
        dump("AFTER LESSON CLICK", f"url={page.url}\ntitle={page.title()}")
        dump("NETWORK CALLS", json.dumps(calls[-40:], indent=2)[:6000])

        body = page.evaluate("""() => ({
            text: document.body.innerText.slice(0,2000),
            forms: Array.from(document.querySelectorAll('form')).map(f=>({action:f.action, method:f.method, id:f.id, cls:f.className})),
            buttons: Array.from(document.querySelectorAll('button,a.btn,input[type=submit]')).map(b=>({tag:b.tagName, cls:b.className, txt:(b.textContent||b.value||'').trim().slice(0,60)})).slice(0,40),
            selects: Array.from(document.querySelectorAll('select')).map(s=>({name:s.name, id:s.id, opts:Array.from(s.options).map(o=>o.textContent.trim()).slice(0,12)})),
            radios: Array.from(document.querySelectorAll("input[type=radio]")).map(r=>({name:r.name, value:r.value, label:(r.closest('label')?.textContent||'').trim().slice(0,60)})).slice(0,30),
            checkboxes: Array.from(document.querySelectorAll("input[type=checkbox]")).map(c=>({name:c.name, id:c.id})).slice(0,20),
            texts: Array.from(document.querySelectorAll("input[type=text],input[type=email],input:not([type])")).map(i=>({name:i.name, id:i.id, ph:i.placeholder})).slice(0,20),
            videos: document.querySelectorAll('video').length,
            iframes: Array.from(document.querySelectorAll('iframe')).map(f=>f.src).slice(0,10),
            completion: Array.from(document.querySelectorAll('*')).filter(e=>/complete/i.test(e.textContent||'') && e.children.length<3).slice(0,10).map(e=>({tag:e.tagName, cls:e.className, txt:(e.textContent||'').trim().slice(0,80)}))
        })""")
        dump("LESSON PAGE STRUCTURE", json.dumps(body, indent=2)[:9000])
        page.screenshot(path=os.path.join(BASE, "_probe12_lesson.png"), full_page=False)

        # --- 5) survey lesson: find "How did you hear about us" ---
        survey_span = page.locator("span.course-curriculum__chapter-lesson").nth(1)
        try:
            survey_span.click(timeout=8000)
            page.wait_for_timeout(5000)
            sv = page.evaluate("""() => ({
                url: location.href,
                text: document.body.innerText.slice(0,1500),
                selects: Array.from(document.querySelectorAll('select')).map(s=>({name:s.name, id:s.id, opts:Array.from(s.options).map(o=>o.textContent.trim())})),
                radios: Array.from(document.querySelectorAll("input[type=radio]")).map(r=>({name:r.name, value:r.value, label:(r.closest('label')?.textContent||'').trim().slice(0,80)})).slice(0,40),
                checkboxes: Array.from(document.querySelectorAll("input[type=checkbox]")).map(c=>({name:c.name, id:c.id, label:(c.closest('label')?.textContent||'').trim().slice(0,80)})).slice(0,30),
                buttons: Array.from(document.querySelectorAll('button,a,input[type=submit]')).map(b=>({tag:b.tagName, cls:b.className, txt:(b.textContent||b.value||'').trim().slice(0,50)})).filter(x=>x.txt).slice(0,30)
            })""")
            dump("SURVEY LESSON", json.dumps(sv, indent=2)[:8000])
            page.screenshot(path=os.path.join(BASE, "_probe12_survey.png"), full_page=False)
        except Exception as e:
            dump("SURVEY ERR", e)
    finally:
        b.stop()


if __name__ == "__main__":
    main()
