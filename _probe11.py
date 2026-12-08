"""Diagnostic probe: dump the real course curriculum DOM + certificate flow."""
import os, sys, json, re

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from automation.browser import BrowserSession

URL = "https://course.msmehub.org/courses/YEP"
PROFILE = os.path.join(BASE, "data", "browser-profile")


def dump(label, text):
    print(f"\n{'='*70}\n{label}\n{'='*70}")
    print(text[:6000])


def main():
    b = BrowserSession(headless=True, timeout_ms=60000, user_data_dir=PROFILE)
    b.start()
    page = b.page
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        dump("URL / TITLE", f"{page.url}\n{page.title()}")

        # 1) What does the curriculum look like?
        info = page.evaluate("""() => {
            const out = {};
            const spans = document.querySelectorAll("span[class*='chapter-lesson']");
            out.span_chapter_lesson = spans.length;
            out.span_samples = Array.from(spans).slice(0,3).map(s => ({
                cls: s.className, txt: (s.textContent||'').trim().slice(0,80),
                parent: s.parentElement ? s.parentElement.tagName + '.' + s.parentElement.className : '',
                parentAttrs: s.parentElement ? Object.fromEntries(Array.from(s.parentElement.attributes).map(a=>[a.name,a.value])) : {},
                outer: s.outerHTML.slice(0, 400)
            }));
            const links = Array.from(document.querySelectorAll("a[href]"));
            out.total_links = links.length;
            out.course_links = links.filter(a => (a.getAttribute('href')||'').includes('/courses/'))
                .slice(0, 30).map(a => ({href: a.getAttribute('href'), txt: (a.textContent||'').trim().slice(0,60), cls: a.className}));
            const heads = Array.from(document.querySelectorAll("button, h2, h3, .curriculum"));
            out.headers = heads.filter(e => /chapter|curriculum|module|section/i.test(e.className + ' ' + (e.textContent||'').slice(0,40)))
                .slice(0, 25).map(e => ({tag: e.tagName, cls: e.className, attrs: Object.fromEntries(Array.from(e.attributes).map(a=>[a.name,a.value])), txt:(e.textContent||'').trim().slice(0,60)}));
            out.body_len = document.body.innerText.length;
            out.body_head = document.body.innerText.slice(0, 1500);
            return out;
        }""")
        dump("CURRICULUM DOM", json.dumps(info, indent=2)[:14000])

        # 2) Certificate-related elements anywhere
        certinfo = page.evaluate("""() => {
            const all = Array.from(document.querySelectorAll("*"));
            const hits = all.filter(e => /certificate/i.test((e.className||'') + ' ' + (e.id||'') + ' ' + (e.getAttribute('alt')||'')))
                .slice(0, 20)
                .map(e => ({tag:e.tagName, cls: e.className, id:e.id, w:e.offsetWidth, h:e.offsetHeight,
                            txt:(e.textContent||'').trim().slice(0,60)}));
            const btns = Array.from(document.querySelectorAll("a,button"))
                .filter(e => /certificate/i.test(e.textContent||''))
                .map(e => ({tag:e.tagName, cls:e.className, href:e.getAttribute('href'), txt:(e.textContent||'').trim().slice(0,80)}));
            return {hits, btns};
        }""")
        dump("CERTIFICATE ELEMENTS", json.dumps(certinfo, indent=2)[:8000])

        # 3) API endpoints / JSON blobs the page uses
        api = page.evaluate("""() => {
            const out = {globals: [], scripts: []};
            for (const k of Object.keys(window)) {
                if (/course|lesson|chapter|thinkific|enroll|certificate|user/i.test(k)) out.globals.push(k);
            }
            out.script_srcs = Array.from(document.querySelectorAll("script[src]")).map(s=>s.src).slice(0,20);
            const inline = Array.from(document.querySelectorAll("script:not([src])")).map(s=>s.textContent||'');
            out.inline_matches = inline.filter(t => /course_id|lesson|chapter|enroll/i.test(t)).map(t=>t.slice(0,1500)).slice(0,5);
            return out;
        }""")
        dump("PAGE GLOBALS / SCRIPTS", json.dumps(api, indent=2)[:10000])

        # 4) Try the Thinkific API from inside the authenticated page
        api2 = page.evaluate("""async () => {
            const tries = [
              '/api/courses/YEP',
              '/api/courses/YEP/chapters',
              '/api/v1/courses/YEP',
              '/api/courses',
              '/api/user/courses',
              '/api/courses/YEP/curriculum'
            ];
            const out = [];
            for (const u of tries) {
                try {
                    const r = await fetch(u, {headers: {'Accept':'application/json'}});
                    const t = await r.text();
                    out.push({u, status:r.status, body:t.slice(0,600)});
                } catch (e) { out.push({u, err:String(e)}); }
            }
            return out;
        }""")
        dump("FETCH API PROBES", json.dumps(api2, indent=2)[:10000])

        page.screenshot(path=os.path.join(BASE, "_probe11_course.png"), full_page=False)
        print("\nsaved _probe11_course.png")
    finally:
        b.stop()


if __name__ == "__main__":
    main()
