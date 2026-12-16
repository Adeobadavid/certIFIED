import re

# Read the file
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Find the start and end of _complete_quiz function
start = content.find("    # -- quiz -----------------------------------------------------------")
if start == -1:
    print("Quiz section not found")
    exit(1)

# Find the end of _complete_quiz (before _pick_choice)
end = content.find("\n    async def _pick_choice", start)
if end == -1:
    print("_pick_choice not found")
    exit(1)

print(f"Found _complete_quiz at {start}, ends at {end}")
print(f"Function length: {end - start} chars")

new_quiz = '''    # -- quiz -----------------------------------------------------------
    async def _complete_quiz(self, item: LessonItem) -> Outcome:
        """Answer each quiz question in-page and advance exactly once.

        Flow observed in the recorded human run: select radio -> CONFIRM
        -> NEXT (more questions) -> ... -> CONTINUE (registers the quiz).
        Answers are matched against the learned-answer memory by the real
        question prompt; a wrong answer reveals the correct choice, which
        is stored for every later loop.
        """
        questions_answered = 0
        max_questions = 20  # Support up to 20 questions per quiz
        last_prompt = ""
        repeats = 0
        for attempt in range(max_questions):
            # wait for the question to render - Ember mounts the radios
            # asynchronously after navigation; reading too early sees none.
            # (Do NOT match 'certificate' in body text: the sidebar nav
            # contains it and would satisfy the wait before radios exist.)
            try:
                await self.page.wait_for_function(
                    """() => document.querySelectorAll(
                        '.course-player__quiz [role="radio"]').length > 0
                        || document.querySelector(
                            '.course-player__quiz__prompt')""",
                    timeout=15000)
            except PWTimeout:
                self.log(f"quiz {item.ident}: timeout waiting for quiz to render")
                pass
            q = await self.page.evaluate("""() => {
                const prompt = document.querySelector(
                    '.course-player__quiz__prompt');
                const counter = document.querySelector(
                    '.course-player__proctor-progress');
                return {
                    prompt: prompt ? (prompt.innerText || '').trim()
                                      .replace(/\\s+/g, ' ').slice(0, 160) : '',
                    counter: counter ? (counter.innerText || '').trim() : '',
                    choices: Array.from(document.querySelectorAll(
                        '[role="radio"]')).map((el, i) => ({
                            idx: i,
                            letter: ((el.querySelector(
                                '[class*="choice-letter"]') || {}).innerText
                                || '').trim().toUpperCase(),
                            text: (el.innerText || '').trim()
                                  .replace(/\\s+/g, ' ').slice(0, 160),
                            checked: el.getAttribute('aria-checked') === 'true',
                        })),
                };
            }""")
            if q is None or not q["choices"]:
                # results screen: no radios left. If a CONTINUE button is
                # present, the quiz is done - press it once; the platform
                # registers completion on that click, not before.
                st_now = await self.page.evaluate(PAGE_STATE_JS)
                body_text = (await self.body_text()).lower()
                is_results = (
                    st_now.get("completed")
                    or st_now.get("has_continue")
                    or "quiz completed" in body_text
                    or "quiz finished" in body_text
                    or "results" in body_text
                )
                if is_results:
                    self.log(f"quiz {item.ident}: results screen detected; continuing")
                    await self._click_continue()
                    # Wait for navigation to next item
                    await asyncio.sleep(3)
                    self.log(f"quiz {item.ident}: finished after {questions_answered} questions")
                    return Outcome(True, f"quiz finished (results screen) after {questions_answered} questions")
                self.log(f"quiz {item.ident}: no choices; counter="
                         f"{q.get('counter') if q else '?'} url={self.page.url}")
                # Don't break - wait and retry
                await asyncio.sleep(2)
                continue
            prompt = q["prompt"] or q["counter"]
            choices = q["choices"]
            self.log(f"quiz {item.ident} Q[{q['counter']}] prompt="
                     f"{prompt[:60]!r} choices={len(choices)}")

            # learned answer wins: match memory key to this prompt
            target = None
            mem_answer = None
            for question, answer in self.memory.items():
                qn = question.lower()
                pn = prompt.lower()
                if prompt and (qn[:60] in pn or pn[:60] in qn):
                    mem_answer = answer
                    break
            if mem_answer:
                for c in choices:
                    if mem_answer.lower() in c["text"].lower():
                        target = c
                        break
            if target is None:
                target = self._quiz_choice(choices, self.assessment_option)
            if target is not None:
                picked = target["text"][:40]
                # DOM click + verification: Playwright actionability was
                # the source of multi-second stalls here
                await self.page.evaluate("""(idx) => {
                    const el = document.querySelectorAll('[role="radio"]')[idx];
                    if (el) el.click();
                }""", target["idx"])
                await asyncio.sleep(0.15)
                checked = await self.page.evaluate("""(idx) => {
                    const el = document.querySelectorAll('[role="radio"]')[idx];
                    return !!(el && el.getAttribute('aria-checked') === 'true');
                }""", target["idx"])
                if not checked:
                    await self.page.evaluate("""(idx) => {
                        const el = document.querySelectorAll(
                            '[role="radio"]')[idx];
                        if (el) el.dispatchEvent(new MouseEvent(
                            'click', {bubbles: true}));
                    }""", target["idx"])
                    await asyncio.sleep(0.15)

            last_prompt = prompt
            repeats = 0  # Reset repeats since we track per-prompt in the loop

            confirmed = await self._confirm()
            self.log(f"quiz {item.ident} Q[{q['counter']}] picked="
                     f"{picked!r} confirm={'ok' if confirmed else 'FAIL'}")
            if not confirmed:
                # If confirm failed, don't break - retry this question
                self.log(f"CONFIRM failed for quiz {item.ident}, retrying...")
                await asyncio.sleep(1)
                continue
            await asyncio.sleep(0.2)
            questions_answered += 1
            if await self.page_completed():
                self.log(f"quiz {item.ident}: completed after confirm")
                return Outcome(True, f"quiz answered ({picked})",
                               {"choice": picked})
            # CONFIRM served the next question or showed NEXT/CONTINUE
            await self._advance_quiz()
            # Wait for next question to load
            await asyncio.sleep(2)
        # If we've exhausted attempts, check if we're at results screen
        st_now = await self.page.evaluate(PAGE_STATE_JS)
        body_text = (await self.body_text()).lower()
        is_results = (
            st_now.get("completed")
            or st_now.get("has_continue")
            or "quiz completed" in body_text
            or "quiz finished" in body_text
            or "results" in body_text
        )
        if is_results:
            self.log(f"quiz {item.ident}: results screen detected at end; continuing")
            await self._click_continue()
            await asyncio.sleep(3)
            self.log(f"quiz {item.ident}: finished after {questions_answered} questions")
            return Outcome(True, f"quiz finished (results screen) after {questions_answered} questions")
        # If we got here, the quiz didn't complete properly
        self.log(f"quiz {item.ident}: max attempts reached, {questions_answered} questions answered")
        return Outcome(False, f"quiz did not complete after {questions_answered} questions", {"questions_answered": questions_answered})

    async def _pick_choice(self, option: str) -> str:'''

# Read file
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Find the start of _complete_quiz
start = content.find("    # -- quiz -----------------------------------------------------------")
if start == -1:
    print("Quiz section not found")
    exit(1)

# Find the end of _complete_quiz (before _pick_choice)
end = content.find("\n    async def _pick_choice", start)
if end == -1:
    print("_pick_choice not found")
    exit(1)

print(f"Found _complete_quiz at {start}, ends at {end}")
print(f"Function length: {end - start} chars")

new_quiz = '''    # -- quiz -----------------------------------------------------------
    async def _complete_quiz(self, item: LessonItem) -> Outcome:
        """Answer each quiz question in-page and advance exactly once.

        Flow observed in the recorded human run: select radio -> CONFIRM
        -> NEXT (more questions) -> ... -> CONTINUE (registers the quiz).
        Answers are matched against the learned-answer memory by the real
        question prompt; a wrong answer reveals the correct choice, which
        is stored for every later loop.
        """
        questions_answered = 0
        max_questions = 20  # Support up to 20 questions per quiz
        last_prompt = ""
        repeats = 0
        for attempt in range(max_questions):
            # wait for the question to render - Ember mounts the radios
            # asynchronously after navigation; reading too early sees none.
            # (Do NOT match 'certificate' in body text: the sidebar nav
            # contains it and would satisfy the wait before radios exist.)
            try:
                await self.page.wait_for_function(
                    """() => document.querySelectorAll(
                        '.course-player__quiz [role="radio"]').length > 0
                        || document.querySelector(
                            '.course-player__quiz__prompt')""",
                    timeout=15000)
            except PWTimeout:
                self.log(f"quiz {item.ident}: timeout waiting for quiz to render")
                pass
            q = await self.page.evaluate("""() => {
                const prompt = document.querySelector(
                    '.course-player__quiz__prompt');
                const counter = document.querySelector(
                    '.course-player__proctor-progress');
                return {
                    prompt: prompt ? (prompt.innerText || '').trim()
                                      .replace(/\\s+/g, ' ').slice(0, 160) : '',
                    counter: counter ? (counter.innerText || '').trim() : '',
                    choices: Array.from(document.querySelectorAll(
                        '[role="radio"]')).map((el, i) => ({
                            idx: i,
                            letter: ((el.querySelector(
                                '[class*="choice-letter"]') || {}).innerText
                                || '').trim().toUpperCase(),
                            text: (el.innerText || '').trim()
                                  .replace(/\\s+/g, ' ').slice(0, 160),
                            checked: el.getAttribute('aria-checked') === 'true',
                        })),
                };
            }""")
            if q is None or not q["choices"]:
                # results screen: no radios left. If a CONTINUE button is
                # present, the quiz is done - press it once; the platform
                # registers completion on that click, not before.
                st_now = await self.page.evaluate(PAGE_STATE_JS)
                body_text = (await self.body_text()).lower()
                is_results = (
                    st_now.get("completed")
                    or st_now.get("has_continue")
                    or "quiz completed" in body_text
                    or "quiz finished" in body_text
                    or "results" in body_text
                )
                if is_results:
                    self.log(f"quiz {item.ident}: results screen detected; continuing")
                    await self._click_continue()
                    # Wait for navigation to next item
                    await asyncio.sleep(3)
                    self.log(f"quiz {item.ident}: finished after {questions_answered} questions")
                    return Outcome(True, f"quiz finished (results screen) after {questions_answered} questions")
                self.log(f"quiz {item.ident}: no choices; counter="
                         f"{q.get('counter') if q else '?'} url={self.page.url}")
                # Don't break - wait and retry
                await asyncio.sleep(2)
                continue
            prompt = q["prompt"] or q["counter"]
            choices = q["choices"]
            self.log(f"quiz {item.ident} Q[{q['counter']}] prompt="
                     f"{prompt[:60]!r} choices={len(choices)}")

            # learned answer wins: match memory key to this prompt
            target = None
            mem_answer = None
            for question, answer in self.memory.items():
                qn = question.lower()
                pn = prompt.lower()
                if prompt and (qn[:60] in pn or pn[:60] in qn):
                    mem_answer = answer
                    break
            if mem_answer:
                for c in choices:
                    if mem_answer.lower() in c["text"].lower():
                        target = c
                        break
            if target is None:
                target = self._quiz_choice(choices, self.assessment_option)
            if target is not None:
                picked = target["text"][:40]
                # DOM click + verification: Playwright actionability was
                # the source of multi-second stalls here
                await self.page.evaluate("""(idx) => {
                    const el = document.querySelectorAll('[role="radio"]')[idx];
                    if (el) el.click();
                }""", target["idx"])
                await asyncio.sleep(0.15)
                checked = await self.page.evaluate("""(idx) => {
                    const el = document.querySelectorAll('[role="radio"]')[idx];
                    return !!(el && el.getAttribute('aria-checked') === 'true');
                }""", target["idx"])
                if not checked:
                    await self.page.evaluate("""(idx) => {
                        const el = document.querySelectorAll(
                            '[role="radio"]')[idx];
                        if (el) el.dispatchEvent(new MouseEvent(
                            'click', {bubbles: true}));
                    }""", target["idx"])
                    await asyncio.sleep(0.15)

            last_prompt = prompt
            repeats = 0  # Reset repeats since we track per-prompt in the loop

            confirmed = await self._confirm()
            self.log(f"quiz {item.ident} Q[{q['counter']}] picked="
                     f"{picked!r} confirm={'ok' if confirmed else 'FAIL'}")
            if not confirmed:
                # If confirm failed, don't break - retry this question
                self.log(f"CONFIRM failed for quiz {item.ident}, retrying...")
                await asyncio.sleep(1)
                continue
            await asyncio.sleep(0.2)
            questions_answered += 1
            if await self.page_completed():
                self.log(f"quiz {item.ident}: completed after confirm")
                return Outcome(True, f"quiz answered ({picked})",
                               {"choice": picked})
            # CONFIRM served the next question or showed NEXT/CONTINUE
            await self._advance_quiz()
            # Wait for next question to load
            await asyncio.sleep(2)
        # If we've exhausted attempts, check if we're at results screen
        st_now = await self.page.evaluate(PAGE_STATE_JS)
        body_text = (await self.body_text()).lower()
        is_results = (
            st_now.get("completed")
            or st_now.get("has_continue")
            or "quiz completed" in body_text
            or "quiz finished" in body_text
            or "results" in body_text
        )
        if is_results:
            self.log(f"quiz {item.ident}: results screen detected at end; continuing")
            await self._click_continue()
            await asyncio.sleep(3)
            self.log(f"quiz {item.ident}: finished after {questions_answered} questions")
            return Outcome(True, f"quiz finished (results screen) after {questions_answered} questions")
        # If we got here, the quiz didn't complete properly
        self.log(f"quiz {item.ident}: max attempts reached, {questions_answered} questions answered")
        return Outcome(False, f"quiz did not complete after {questions_answered} questions", {"questions_answered": questions_answered})

    async def _pick_choice(self, option: str) -> str:'''

# Read file
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Find the start of _complete_quiz
start = content.find("    # -- quiz -----------------------------------------------------------")
if start == -1:
    print("Quiz section not found")
    exit(1)

# Find the end of _complete_quiz (before _pick_choice)
end = content.find("\n    async def _pick_choice", start)
if end == -1:
    print("_pick_choice not found")
    exit(1)

print(f"Found _complete_quiz at {start}, ends at {end}")
print(f"Function length: {end - start} chars")

# Replace
content = content[:start] + new_quiz + content[end:]

# Write back
with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)

print("Replaced successfully")
