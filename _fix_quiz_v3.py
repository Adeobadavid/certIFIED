import re

# Read the file
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "r", encoding="utf-8") as f:
    lines = f.readlines()

# Find the start and end of _complete_quiz function
start_idx = -1
end_idx = -1
for i, line in enumerate(lines):
    if "    # -- quiz -----------------------------------------------------------" in line:
        start_idx = i
        break

if start_idx == -1:
    print("Quiz section not found")
    exit(1)

# Find the end - look for _pick_choice function
end_idx = -1
for i in range(start_idx + 1, len(lines)):
    if "    async def _pick_choice" in lines[i]:
        end_idx = i
        break

if end_idx == -1:
    print("_pick_choice not found")
    exit(1)

print(f"Found _complete_quiz at line {start_idx}, ends at line {end_idx}")
print(f"Function length: {end_idx - start_idx} lines")

# Build new function
new_quiz_lines = [
    "    # -- quiz -----------------------------------------------------------\n",
    "    async def _complete_quiz(self, item: LessonItem) -> Outcome:\n",
    '        """Answer each quiz question in-page and advance exactly once.\n',
    "\n",
    "        Flow observed in the recorded human run: select radio -> CONFIRM\n",
    "        -> NEXT (more questions) -> ... -> CONTINUE (registers the quiz).\n",
    "        Answers are matched against the learned-answer memory by the real\n",
    "        question prompt; a wrong answer reveals the correct choice, which\n",
    "        is stored for every later loop.\n",
    '        """\n',
    "        questions_answered = 0\n",
    "        max_questions = 20  # Support up to 20 questions per quiz\n",
    "        last_prompt = \"\"\n",
    "        repeats = 0\n",
    "        for attempt in range(max_questions):\n",
    "            # wait for the question to render - Ember mounts the radios\n",
    "            # asynchronously after navigation; reading too early sees none.\n",
    "            # (Do NOT match 'certificate' in body text: the sidebar nav\n",
    "            # contains it and would satisfy the wait before radios exist.)\n",
    "            try:\n",
    "                await self.page.wait_for_function(\n",
    "                    \"\"\"() => document.querySelectorAll(\n",
    "                        '.course-player__quiz [role=\"radio\"').length > 0\n",
    "                        || document.querySelector(\n",
    "                            '.course-player__quiz__prompt')\"\"\",\n",
    "                    timeout=15000)\n",
    "            except PWTimeout:\n",
    "                self.log(f\"quiz {item.ident}: timeout waiting for quiz to render\")\n",
    "                pass\n",
    "            q = await self.page.evaluate(\"\"\"() => {\n",
    "                const prompt = document.querySelector(\n",
    "                    '.course-player__quiz__prompt');\n",
    "                const counter = document.querySelector(\n",
    "                    '.course-player__proctor-progress');\n",
    "                return {\n",
    "                    prompt: prompt ? (prompt.innerText || '').trim()\n",
    "                                      .replace(/\\\\s+/g, ' ').slice(0, 160) : '',\n",
    "                    counter: counter ? (counter.innerText || '').trim() : '',\n",
    "                    choices: Array.from(document.querySelectorAll(\n",
    "                        '[role=\"radio\"]')).map((el, i) => ({\n",
    "                            idx: i,\n",
    "                            letter: ((el.querySelector(\n",
    "                                '[class*=\"choice-letter\"]') || {}).innerText\n",
    "                                || '').trim().toUpperCase(),\n",
    "                            text: (el.innerText || '').trim()\n",
    "                                  .replace(/\\\\s+/g, ' ').slice(0, 160),\n",
    "                            checked: el.getAttribute('aria-checked') === 'true',\n",
    "                        })),\n",
    "                };\n",
    "            }\"\"\")\n",
    "            if q is None or not q[\"choices\"]:\n",
    "                # results screen: no radios left. If a CONTINUE button is\n",
    "                # present, the quiz is done - press it once; the platform\n",
    "                # registers completion on that click, not before.\n",
    "                st_now = await self.page.evaluate(PAGE_STATE_JS)\n",
    "                body_text = (await self.body_text()).lower()\n",
    "                is_results = (\n",
    "                    st_now.get(\"completed\")\n",
    "                    or st_now.get(\"has_continue\")\n",
    "                    or \"quiz completed\" in body_text\n",
    "                    or \"quiz finished\" in body_text\n",
    "                    or \"results\" in body_text\n",
    "                )\n",
    "                if is_results:\n",
    "                    self.log(f\"quiz {item.ident}: results screen detected; continuing\")\n",
    "                    await self._click_continue()\n",
    "                    # Wait for navigation to next item\n",
    "                    await asyncio.sleep(3)\n",
    "                    self.log(f\"quiz {item.ident}: finished after {questions_answered} questions\")\n",
    "                    return Outcome(True, f\"quiz finished (results screen) after {questions_answered} questions\")\n",
    "                self.log(f\"quiz {item.ident}: no choices; counter=\"\n",
    "                         f\"{q.get('counter') if q else '?'} url={self.page.url}\")\n",
    "                # Don't break - wait and retry\n",
    "                await asyncio.sleep(2)\n",
    "                continue\n",
    "            prompt = q[\"prompt\"] or q[\"counter\"]\n",
    "            choices = q[\"choices\"]\n",
    "            self.log(f\"quiz {item.ident} Q[{q['counter']}] prompt=\"\n",
    "                     f\"{prompt[:60]!r} choices={len(choices)}\")\n",
    "\n",
    "            # learned answer wins: match memory key to this prompt\n",
    "            target = None\n",
    "            mem_answer = None\n",
    "            for question, answer in self.memory.items():\n",
    "                qn = question.lower()\n",
    "                pn = prompt.lower()\n",
    "                if prompt and (qn[:60] in pn or pn[:60] in qn):\n",
    "                    mem_answer = answer\n",
    "                    break\n",
    "            if mem_answer:\n",
    "                for c in choices:\n",
    "                    if mem_answer.lower() in c[\"text\"].lower():\n",
    "                        target = c\n",
    "                        break\n",
    "            if target is None:\n",
    "                target = self._quiz_choice(choices, self.assessment_option)\n",
    "            if target is not None:\n",
    "                picked = target[\"text\"][:40]\n",
    "                # DOM click + verification: Playwright actionability was\n",
    "                # the source of multi-second stalls here\n",
    "                await self.page.evaluate(\"\"\"(idx) => {\n",
    "                    const el = document.querySelectorAll('[role=\"radio\"]')[idx];\n",
    "                    if (el) el.click();\n",
    "                }\"\"\", target[\"idx\"])\n",
    "                await asyncio.sleep(0.15)\n",
    "                checked = await self.page.evaluate(\"\"\"(idx) => {\n",
    "                    const el = document.querySelectorAll('[role=\"radio\"]')[idx];\n",
    "                    return !!(el && el.getAttribute('aria-checked') === 'true');\n",
    "                }\"\"\", target[\"idx\"])\n",
    "                if not checked:\n",
    "                    await self.page.evaluate(\"\"\"(idx) => {\n",
    "                        const el = document.querySelectorAll(\n",
    "                            '[role=\"radio\"]')[idx];\n",
    "                        if (el) el.dispatchEvent(new MouseEvent(\n",
    "                            'click', {bubbles: true}));\n",
    "                    }\"\"\", target[\"idx\"])\n",
    "                    await asyncio.sleep(0.15)\n",
    "\n",
    "            last_prompt = prompt\n",
    "            repeats = 0  # Reset repeats since we track per-prompt in the loop\n",
    "\n",
    "            confirmed = await self._confirm()\n",
    "            self.log(f\"quiz {item.ident} Q[{q['counter']}] picked=\"\n",
    "                     f\"{picked!r} confirm={'ok' if confirmed else 'FAIL'}\")\n",
    "            if not confirmed:\n",
    "                # If confirm failed, don't break - retry this question\n",
    "                self.log(f\"CONFIRM failed for quiz {item.ident}, retrying...\")\n",
    "                await asyncio.sleep(1)\n",
    "                continue\n",
    "            await asyncio.sleep(0.2)\n",
    "            questions_answered += 1\n",
    "            if await self.page_completed():\n",
    "                self.log(f\"quiz {item.ident}: completed after confirm\")\n",
    "                return Outcome(True, f\"quiz answered ({picked})\",\n",
    "                               {\"choice\": picked})\n",
    "            # CONFIRM served the next question or showed NEXT/CONTINUE\n",
    "            await self._advance_quiz()\n",
    "            # Wait for next question to load\n",
    "            await asyncio.sleep(2)\n",
    "        # If we've exhausted attempts, check if we're at results screen\n",
    "        st_now = await self.page.evaluate(PAGE_STATE_JS)\n",
    "        body_text = (await self.body_text()).lower()\n",
    "        is_results = (\n",
    "            st_now.get(\"completed\")\n",
    "            or st_now.get(\"has_continue\")\n",
    "            or \"quiz completed\" in body_text\n",
    "            or \"quiz finished\" in body_text\n",
    "            or \"results\" in body_text\n",
    "        )\n",
    "        if is_results:\n",
    "            self.log(f\"quiz {item.ident}: results screen detected at end; continuing\")\n",
    "            await self._click_continue()\n",
    "            await asyncio.sleep(3)\n",
    "            self.log(f\"quiz {item.ident}: finished after {questions_answered} questions\")\n",
    "            return Outcome(True, f\"quiz finished (results screen) after {questions_answered} questions\")\n",
    "        # If we got here, the quiz didn't complete properly\n",
    "        self.log(f\"quiz {item.ident}: max attempts reached, {questions_answered} questions answered\")\n",
    "        return Outcome(False, f\"quiz did not complete after {questions_answered} questions\", {\"questions_answered\": questions_answered})\n",
    "\n",
    "    async def _pick_choice(self, option: str) -> str:\n"
]

# Read the file
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "r", encoding="utf-8") as f:
    lines = f.readlines()

# Find start and end
start_idx = -1
end_idx = -1
for i, line in enumerate(lines):
    if "    # -- quiz -----------------------------------------------------------" in line:
        start_idx = i
        break

if start_idx == -1:
    print("Quiz section not found")
    exit(1)

for i in range(start_idx + 1, len(lines)):
    if "    async def _pick_choice" in lines[i]:
        end_idx = i
        break

if end_idx == -1:
    print("_pick_choice not found")
    exit(1)

print(f"Found _complete_quiz at line {start_idx}, ends at line {end_idx}")
print(f"Function length: {end_idx - start_idx} lines")

# Build new lines
new_lines = lines[:start_idx] + new_quiz_lines + lines[end_idx:]

# Write back
file_path = r"C:\Users\USER\Documents\deepseek-harness\default-workspace\cerTIFIED\automation\thinkific.py"
with open(file_path, "w", encoding="utf-8") as f:
    f.writelines(new_lines)

print("Replaced successfully")