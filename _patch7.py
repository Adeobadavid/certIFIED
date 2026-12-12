lines = open("automation/thinkific.py", encoding="utf-8", newline="").readlines()
# replace lines index 1733..1767 (0-based: 1733 = line 1734) with the
# identification-script block
new_block = '''        await asyncio.sleep(600/1000)
        # IDENTIFICATION SCRIPT: nothing is saved until a page is
        # recognised as the certificate - a video lesson page, the sign-in
        # page or the dashboard never are. Every open tab is checked; the
        # first tab showing certificate artwork/text wins.
        IDENT_JS = """() => {
            const body = (document.body.innerText || '').toLowerCase();
            const art = document.querySelector(
              'img[src*="certificate" i], canvas, [class*="certificate"]'
              + ' img, iframe[src*="pdf" i], object[data], embed');
            const text = /certificate of (participation|completion|achievement)/.test(body)
              || (/you.{0,3}ve completed the course/i.test(body)
                  && /certificate/i.test(body));
            return {art: !!art, text: text,
                    url: /certificate/i.test(location.pathname)};
        }"""
        chosen = None
        for _ in range(6):
            for p in list(self.page.context.pages):
                try:
                    d = await p.evaluate(IDENT_JS)
                except Exception:
                    continue
                if d.get("art") or d.get("text") or d.get("url"):
                    chosen = p
                    break
            if chosen:
                break
            await asyncio.sleep(500/1000)
        if chosen is None:
            return Outcome(False, "certificate never rendered on any page",
                           {"url": target.url})
        target = chosen
        try:
            shot, details = await self._best_certificate(target)
            if shot is None:
                # identified by text/URL but no artwork element: shoot the
                # viewport of the identified certificate page only
                shot = await target.screenshot(full_page=False)
                details = {"selector": "page-viewport",
                           "width": target.viewport_size.get("width", 1366)
                           if target.viewport_size else 1366,
                           "height": target.viewport_size.get("height", 900)
                           if target.viewport_size else 900}
        except Exception as exc:
            return Outcome(False, f"page screenshot failed: {exc}")
'''
start = None
end = None
for i, ln in enumerate(lines):
    if start is None and ln.strip() == "await asyncio.sleep(600/1000)":
        start = i
    if start is not None and ln.strip() == 'return Outcome(False, f"page screenshot failed: {exc}")':
        end = i
        break
print("start", start, "end", end)
if start is not None and end is not None:
    lines[start:end + 1] = [new_block]
    open("automation/thinkific.py", "w", encoding="utf-8", newline="").write(
        "".join(lines))
    print("PATCHED")
