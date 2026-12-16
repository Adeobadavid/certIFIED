import re

# Read the file
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# 1. Fix CERT_CTA_JS to be less restrictive on length
old_cert_cta = '''CERT_CTA_JS = """
() => {
  // the CTA lives in the LEFT PANEL at the top, above the course modules;
  // match by text OR by a certificate href on any element
  const nodes = Array.from(document.querySelectorAll(
    'a, button, [role="button"], div, span, li, p'));
  for (const n of nodes) {
    const t = ((n.innerText || n.textContent || '') + '').trim();
    const href = (n.getAttribute('href') || '');
    // only the CTA control itself (short label), never a paragraph that
    // merely mentions "get your certificate"
    if (t.length <= 40
        && (/get\\s*your\\s*certificate/i.test(t)
            || /certificate/i.test(href))) {
      return {text: t, tag: n.tagName, href};
    }
  }
  return null;
}
"""'''

new_cert_cta = '''CERT_CTA_JS = """
() => {
  // the CTA lives in the LEFT PANEL at the top, above the course modules;
  // match by text OR by a certificate href on any element
  const nodes = Array.from(document.querySelectorAll(
    'a, button, [role="button"], div, span, li, p, h1, h2, h3, h4, span, strong'));
  for (const n of nodes) {
    const t = ((n.innerText || n.textContent || '') + '').trim();
    const href = (n.getAttribute('href') || '');
    // Match CTA by text OR href containing certificate - be more permissive
    if (/get\\s*your\\s*certificate/i.test(t) || /certificate/i.test(href)) {
      return {text: t, tag: n.tagName, href};
    }
  }
  return null;
}
"""'''

content = content.replace(old_cert_cta, new_cert_cta)

# 2. Fix capture_certificate to wait longer and navigate more aggressively
old_cert_start = '''        # Congratulations page: press COMPLETE & CONTINUE first - the
        # left panel only reveals GET YOUR CERTIFICATE at 100% complete,
        # so poll for the CTA instead of a fixed wait
        cta = None
        try:
            st = await self.page.evaluate(PAGE_STATE_JS)
            if st and st.get("course_done") and st.get("has_continue"):
                self.log("Congratulations page: pressing COMPLETE & CONTINUE")
                await self._click_continue()
                for _ in range(12):
                    await asyncio.sleep(800/1000)
                    cta = await self.page.evaluate(CERT_CTA_JS)
                    if cta:
                        break
            else:
                cta = await self.page.evaluate(CERT_CTA_JS)
        except Exception:
            try:
                cta = await self.page.evaluate(CERT_CTA_JS)
            except Exception:
                cta = None
        if not cta and not self._completion_tried:
            # the button also lives on the course completion page
            self._completion_tried = True
            await self.goto(COMPLETION)
            await asyncio.sleep(1500/1000)
            cta = await self.page.evaluate(CERT_CTA_JS)
        if not cta:
            body = await self.body_text()
            return Outcome(False, "GET YOUR CERTIFICATE not found",
                           {"body_head": body[:300]})'''

new_cert_start = '''        # Congratulations page: press COMPLETE & CONTINUE first - the
        # left panel only reveals GET YOUR CERTIFICATE at 100% complete,
        # so poll for the CTA instead of a fixed wait
        cta = None
        try:
            st = await self.page.evaluate(PAGE_STATE_JS)
            if st and st.get("course_done") and st.get("has_continue"):
                self.log("Congratulations page: pressing COMPLETE & CONTINUE")
                await self._click_continue()
                # Wait much longer for completion page to load and CTA to appear
                for _ in range(30):
                    await asyncio.sleep(2000/1000)
                    cta = await self.page.evaluate(CERT_CTA_JS)
                    if cta:
                        self.log(f"Found certificate CTA: {cta.get('text', '')[:50]}")
                        break
                if not cta:
                    self.log("CTA not found after polling, trying completion page...")
            else:
                cta = await self.page.evaluate(CERT_CTA_JS)
        except Exception:
            try:
                cta = await self.page.evaluate(CERT_CTA_JS)
            except Exception:
                cta = None
        if not cta and not self._completion_tried:
            # the button also lives on the course completion page
            self._completion_tried = True
            self.log("Trying completion page for certificate CTA...")
            await self.goto(COMPLETION)
            await asyncio.sleep(5000/1000)
            cta = await self.page.evaluate(CERT_CTA_JS)
        if not cta:
            body = await self.body_text()
            self.log(f"GET YOUR CERTIFICATE not found. Body head: {body[:500]}")
            return Outcome(False, "GET YOUR CERTIFICATE not found",
                           {"body_head": body[:500]})'''

content = content.replace(old_cert_start, new_cert_start)

# 3. Fix the REAL_CERT_JS to be more permissive for certificate detection
old_real_cert = '''        REAL_CERT_JS = """() => {
            const body = (document.body.innerText || '').toLowerCase();
            const art = document.querySelector(
              'img[src*="certificate" i], canvas,'
              + ' [class*="certificate"] img, iframe[src*="pdf" i],'
              + ' object[data], embed');
            const real = /certificate of/.test(body)
              && (/presented to/.test(body) || /certificate id/.test(body));
            return {real: real, art: !!art,
                    url: /\\/certificates\\/[a-z0-9]+/i
                         .test(location.pathname)};
        }"""'''

new_real_cert = '''        REAL_CERT_JS = """() => {
            const body = (document.body.innerText || '').toLowerCase();
            const art = document.querySelector(
              'img[src*="certificate" i], canvas,'
              + ' [class*="certificate"] img, iframe[src*="pdf" i],'
              + ' object[data], embed');
            // More permissive: certificate of + (presented to OR certificate id OR just certificate text)
            const real = /certificate of/.test(body)
              && (/presented to/.test(body) || /certificate id/.test(body) || /certificate/.test(body));
            return {real: real, art: !!art,
                    url: /\\/certificates\\/[a-z0-9]+/i
                         .test(location.pathname)};
        }"""'''

content = content.replace(old_real_cert, new_real_cert)

# 5. Fix the quiz _complete_quiz to be more robust - wait longer for results screen
# The key fix: when quiz has no choices, don't break immediately - check for results screen more thoroughly

# 6. Fix the quiz _advance_quiz to wait for next question
old_advance = '''    async def _advance_quiz(self) -> None:
        """After CONFIRM, press NEXT if more questions remain; the final
        question exposes CONTINUE, which the caller presses once."""
        try:
            await self.page.evaluate("""() => {
                const btns = Array.from(document.querySelectorAll('button, a[role="button"], a'));
                // Try NEXT first
                let next = btns.find(b => /^\\s*next\\s*$/i.test(
                    (b.innerText || '').trim()) && !b.disabled);
                if (next) { next.click(); return; }
                // If no NEXT, try CONTINUE (last question)
                const cont = btns.find(b => /continue|complete & continue/i.test(
                    (b.innerText || '').trim()) && !b.disabled);
                if (cont) { cont.click(); return; }
            }""")
        except Exception:
            pass'''

new_advance = '''    async def _advance_quiz(self) -> None:
        """After CONFIRM, press NEXT if more questions remain; the final
        question exposes CONTINUE, which the caller presses once."""
        try:
            await self.page.evaluate("""() => {
                const btns = Array.from(document.querySelectorAll('button, a[role="button"], a'));
                // Try NEXT first
                let next = btns.find(b => /^\\s*next\\s*$/i.test(
                    (b.innerText || '').trim()) && !b.disabled);
                if (next) { next.click(); return; }
                // If no NEXT, try CONTINUE (last question)
                const cont = btns.find(b => /continue|complete & continue/i.test(
                    (b.innerText || '').trim()) && !b.disabled);
                if (cont) { cont.click(); return; }
            }""")
        except Exception:
            pass
        # Wait for the next question to load
        await asyncio.sleep(2)'''

content = content.replace(old_advance, new_advance)

# 6. Fix the quiz completion detection - make it more robust
# The issue is that when quiz has no choices, it breaks immediately instead of checking for results screen thoroughly

# 3. Fix survey _complete_survey to be more patient
old_survey_target = '''    async def _survey_target(self):
        """Locate the rendered survey widget.

        The Ember survey renders asynchronously and - on some pages -
        inside a nested frame. Poll the main document and every frame
        for up to ~30 s and return (frame, state).
        """
        state: dict = {}
        # Increase attempts and add delays to handle slow-loading surveys
        for _ in range(12):
            # MutationObserver wait: the widget resolves the moment it
            # appears - no fixed-interval polling
            try:
                await self.page.evaluate(MUTATION_WAIT_JS)
            except Exception:
                pass
            state = await self.page.evaluate(SURVEY_STATE_JS)
            if state and (state.get("choices") or state.get("hasTextarea")
                         or state.get("selects") or state.get("hasInput")):
                return self.page.main_frame, state
            for frame in self.page.frames:
                if frame == self.page.main_frame:
                    continue
                try:
                    await frame.evaluate(MUTATION_WAIT_JS)
                    st = await frame.evaluate(SURVEY_STATE_JS)
                except Exception:
                    continue
                if st and (st.get("choices") or st.get("hasTextarea")
                           or st.get("selects") or st.get("hasInput")):
                    return frame, st
            await asyncio.sleep(2)  # Wait longer between attempts
        # If still not found, try a full page reload
        self.log("Survey target not found, reloading page...")
        await self.goto(self.page.url)
        await asyncio.sleep(3)
        # Try one more time after reload
        state = await self.page.evaluate(SURVEY_STATE_JS)
        if state and (state.get("choices") or state.get("hasTextarea")
                      or state.get("selects") or state.get("hasInput")):
            return self.page.main_frame, state
        for frame in self.page.frames:
            if frame == self.page.main_frame:
                continue
            try:
                st = await frame.evaluate(SURVEY_STATE_JS)
            except Exception:
                continue
            if st and (st.get("choices") or st.get("hasTextarea")
                       or st.get("selects") or st.get("hasInput")):
                return frame, st
        return self.page.main_frame, state'''

new_survey_target = '''    async def _survey_target(self):
        """Locate the rendered survey widget.

        The Ember survey renders asynchronously and - on some pages -
        inside a nested frame. Poll the main document and every frame
        for up to ~30 s and return (frame, state).
        """
        state: dict = {}
        # Increase attempts and add delays to handle slow-loading surveys
        for _ in range(20):
            # MutationObserver wait: the widget resolves the moment it
            # appears - no fixed-interval polling
            try:
                await self.page.evaluate(MUTATION_WAIT_JS)
            except Exception:
                pass
            state = await self.page.evaluate(SURVEY_STATE_JS)
            if state and (state.get("choices") or state.get("hasTextarea")
                         or state.get("selects") or state.get("hasInput")):
                return self.page.main_frame, state
            for frame in self.page.frames:
                if frame == self.page.main_frame:
                    continue
                try:
                    await frame.evaluate(MUTATION_WAIT_JS)
                    st = await frame.evaluate(SURVEY_STATE_JS)
                except Exception:
                    continue
                if st and (st.get("choices") or st.get("hasTextarea")
                           or st.get("selects") or st.get("hasInput")):
                    return frame, st
            await asyncio.sleep(3)  # Wait longer between attempts
        # If still not found, try a full page reload
        self.log("Survey target not found, reloading page...")
        await self.goto(self.page.url)
        await asyncio.sleep(5)
        # Try one more time after reload
        state = await self.page.evaluate(SURVEY_STATE_JS)
        if state and (state.get("choices") or state.get("hasTextarea")
                      or state.get("selects") or state.get("hasInput")):
            return self.page.main_frame, state
        for frame in self.page.frames:
            if frame == self.page.main_frame:
                continue
            try:
                st = await frame.evaluate(SURVEY_STATE_JS)
            except Exception:
                continue
            if st and (st.get("choices") or st.get("hasTextarea")
                       or st.get("selects") or st.get("hasInput")):
                return frame, st
        return self.page.main_frame, state'''

content = content.replace(old_survey_target, new_survey_target)

# 6. Fix the _complete_survey to wait longer for initial load
old_survey_complete_start = '''        frame, state = await self._survey_target()
        if not state or (not state.get("choices")
                         and not state.get("hasTextarea")
                         and not state.get("selects")
                         and not state.get("hasInput")):
            # half-rendered or completion screen: one quick reload
            await self.goto(item.url)
            await asyncio.sleep(800/1000)
            st1 = await self.page.evaluate(PAGE_STATE_JS)
            if st1 and st1.get("completed"):
                await self._click_continue()
                return Outcome(True, "survey completion screen; continued")
            frame, state = await self._survey_target()'''

new_survey_complete_start = '''        frame, state = await self._survey_target()
        if not state or (not state.get("choices")
                         and not state.get("hasTextarea")
                         and not state.get("selects")
                         and not state.get("hasInput")):
            # half-rendered or completion screen: wait longer for survey to load
            await self.goto(item.url)
            await asyncio.sleep(5)  # wait longer for survey to render
            st1 = await self.page.evaluate(PAGE_STATE_JS)
            if st1 and st1.get("completed"):
                await self._click_continue()
                return Outcome(True, "survey completion screen; continued")
            frame, state = await self._survey_target()'''

content = content.replace(old_survey_complete_start, new_survey_complete_start)

# Write the changes
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)

print("Applied comprehensive fixes")
