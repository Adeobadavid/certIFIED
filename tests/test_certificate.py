"""Offline coverage for issuance checks before a certificate screenshot."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import quote

from playwright.async_api import ElementHandle, async_playwright

from automation.engine import Engine
from automation.thinkific import PLATFORM, LessonItem, ThinkificDriver
from automation.workflow import CourseWorkflow, StageResult
from data.database import Database


class TestCertificateCapture(unittest.IsolatedAsyncioTestCase):
    async def test_partial_module_blocks_forward_navigation(self):
        workflow = CourseWorkflow.__new__(CourseWorkflow)
        workflow._wait_if_paused = AsyncMock()
        workflow._logf = Mock()
        workflow.driver = Mock()
        workflow.driver.page.evaluate = AsyncMock(return_value=[
            {"title": "Welcome", "done": 2, "total": 3, "contains_current": False},
            {"title": "Next", "done": 0, "total": 11, "contains_current": True},
        ])
        result = await workflow.stage_complete_lessons()
        self.assertEqual(result.status, "skipped")
        self.assertIn("Welcome: 2/3", result.detail)
        workflow.driver.complete_item.assert_not_called()
        workflow.driver.page.goto.assert_not_called()

    async def test_only_verified_issuer_artwork_is_captured(self):
        recipient = "Test Participant"
        record_url = f"{PLATFORM}/certificates/test-id"
        recipient_record = """
            <p>Student: Test Participant &nbsp; School: Test School</p>
            <p>Course: The Youth Empowered Program</p>
            <p>Certificate ID: test-id &nbsp; Issued: 2026-12-10</p>
        """
        artwork = """
            <section style="width: 550px; height: 390px">
                <h1>Certificate of Participation</h1>
                <p>This certificate is presented to Test Participant</p>
                <p>The Youth Empowered Program</p>
            </section>
        """
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="550" height="390">'
            '<rect width="550" height="390" fill="ivory"/></svg>')
        image = f'<img alt="Certificate" src="data:image/svg+xml,{quote(svg)}">'
        linked_image = f'<img src="{PLATFORM}/artwork/test-id.svg">'
        async with async_playwright() as playwright:
            if not Path(playwright.chromium.executable_path).is_file():
                self.skipTest("Playwright Chromium is not installed")
            browser = await playwright.chromium.launch(headless=True)
            try:
                context = await browser.new_context()
                page = await context.new_page()

                async def load_fixture(url, content):
                    async def fulfill(route):
                        if route.request.resource_type == "image":
                            await route.fulfill(content_type="image/svg+xml", body=svg)
                        else:
                            await route.fulfill(content_type="text/html",
                                                body=f"<main>{content}</main>")

                    await context.unroute_all()
                    await context.route("**/*", fulfill)
                    await page.goto(url)

                driver = ThinkificDriver(page)
                progress_page = await context.new_page()
                await progress_page.route("**/*", lambda route: route.fulfill(
                    content_type="text/html",
                    body='<span class="course-progress__percent-complete">99% complete</span>'))
                await progress_page.goto(f"{PLATFORM}/courses/take/YEP/lessons/1")
                await load_fixture(record_url, artwork + recipient_record)
                with patch.object(ElementHandle, "screenshot", autospec=True) as screenshot:
                    self.assertFalse((await driver.capture_certificate(recipient)).ok)
                    await progress_page.locator("span").evaluate("el => el.textContent = '100% complete'")
                    await progress_page.evaluate("""() => {
                        const li = document.createElement('li');
                        li.className = 'content-item__progress--incomplete';
                        document.body.append(li);
                    }""")
                    self.assertFalse((await driver.capture_certificate(recipient)).ok)
                    screenshot.assert_not_called()
                await progress_page.locator("li").evaluate("el => el.remove()")
                for content in (artwork, image, linked_image):
                    with self.subTest(content=content[:30]):
                        await load_fixture(record_url, content + recipient_record)
                        result = await driver.capture_certificate(recipient)
                        self.assertTrue(result.ok, result.detail)
                        self.assertEqual(result.data["verification"], "issuer_record")
                        self.assertTrue(result.data["_image"].startswith(b"\x89PNG\r\n\x1a\n"))
                        self.assertEqual(result.data["width"], 550)

                rejected = [
                    (f"{PLATFORM}/courses/take/YEP", artwork + recipient_record),
                    ("https://example.test/certificates/test-id", artwork + recipient_record),
                    (record_url, artwork + recipient_record.replace(recipient, "Other Student")),
                    (record_url, artwork + recipient_record.replace("test-id", "unrelated-id")),
                    (record_url, recipient_record + "<p>Get your certificate</p>"),
                    (record_url, recipient_record + image.replace('alt="Certificate"', 'alt="Banner"')),
                ]
                with patch.object(ElementHandle, "screenshot", autospec=True) as screenshot:
                    for url, content in rejected:
                        with self.subTest(url=url, content=content[-60:]):
                            await load_fixture(url, content)
                            result = await driver.capture_certificate(recipient)
                            self.assertFalse(result.ok)
                    screenshot.assert_not_called()
            finally:
                await browser.close()

    async def test_manual_finish_keeps_the_course_tab_and_captures_the_popup(self):
        player = f"{PLATFORM}/courses/take/YEP/surveys/123"
        certificate = f"{PLATFORM}/certificates/test-id"
        course_page = f"""
            <main class="course-player__content">
                <h1>Let’s hear from you</h1>
                <label>Feedback <textarea></textarea></label>
                <button onclick="this.disabled = true">Skip</button>
                <span class="course-progress__percent-complete">95% complete</span>
                <button onclick="document.querySelector('aside').hidden = false;
                    document.querySelector('span').textContent = '100% complete'">
                    Complete &amp; Continue
                </button>
                <p>Get your certificate after completion.</p>
            </main>
            <aside hidden><a target="_blank" href="{certificate}">Get your certificate</a></aside>
        """
        issuer_page = """
            <main>
                <section style="width: 550px; height: 390px">
                    <h1>Certificate of Participation</h1>
                    <p>Presented to Test Participant</p>
                    <p>The Youth Empowered Program</p>
                </section>
                <p>Student: Test Participant &nbsp; Course: The Youth Empowered Program</p>
                <p>Certificate ID: test-id &nbsp; Issued: 2026-12-10</p>
            </main>
        """
        async with async_playwright() as playwright:
            if not Path(playwright.chromium.executable_path).is_file():
                self.skipTest("Playwright Chromium is not installed")
            browser = await playwright.chromium.launch(headless=True)
            try:
                context = await browser.new_context()
                navigations = []

                async def serve(route):
                    url = route.request.url
                    if route.request.is_navigation_request():
                        navigations.append(url)
                    await route.fulfill(content_type="text/html",
                                        body=issuer_page if url == certificate else course_page)

                await context.route("**/*", serve)
                page = await context.new_page()
                await page.goto(player)
                workflow = CourseWorkflow({}, Mock(), Mock())
                workflow._swap_identity = AsyncMock()
                workflow._reset_page = AsyncMock()
                workflow.stage_register_or_login = AsyncMock(
                    return_value=StageResult("register_or_login", "ok"))
                workflow.evidence.save_certificate.return_value = {"image_path": "certificate.png"}

                async def enter_course():
                    workflow.items = [LessonItem(player, "survey", "123", "Let's hear from you")]
                    return StageResult("enter_course", "ok")

                workflow.stage_enter_course = enter_course
                waiting = asyncio.Event()

                def observe_stage(_session_id, **fields):
                    if fields.get("current_stage") == "awaiting_certificate":
                        waiting.set()

                workflow.db.update_session.side_effect = observe_stage
                capture = asyncio.create_task(workflow.run(
                    {"session_id": "test-session"}, {"full_name": "Test Participant"},
                    browser=SimpleNamespace(page=page, headless=False, solve_captcha=None)))
                try:
                    await asyncio.wait_for(waiting.wait(), timeout=5)
                    self.assertEqual(workflow.trace[-1].name, "awaiting_certificate")
                    self.assertFalse(capture.done())
                    self.assertEqual(await page.get_by_role("textbox").input_value(), "")
                    button = page.get_by_role("link", name="Get your certificate", exact=True)
                    self.assertFalse(await button.is_visible())

                    await page.get_by_role("textbox").fill("Test feedback")
                    await page.get_by_role("button", name="Skip").click()
                    await page.get_by_role("button", name="Complete & Continue").click()
                    await button.click()
                    trace = await asyncio.wait_for(capture, timeout=15)
                    stages = {stage["name"]: stage["status"] for stage in trace}
                    self.assertEqual(stages["complete_lessons"], "skipped")
                    self.assertNotIn("surveys", stages)
                    self.assertEqual(stages["certificate"], "ok")
                    self.assertEqual(stages["finalize"], "ok")
                    workflow.evidence.save_certificate.assert_called_once()
                    self.assertEqual(navigations, [player, certificate])
                    self.assertEqual(page.url, player)
                finally:
                    if not capture.done():
                        capture.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await capture
            finally:
                await browser.close()

    async def test_finalize_requires_verification_and_uses_the_last_attempt(self):
        evidence = Mock()
        evidence.save_certificate.return_value = {"image_path": "certificate.png"}
        workflow = CourseWorkflow({}, Mock(), evidence)
        workflow.trace = [
            StageResult("certificate", "failed"),
            StageResult("certificate", "ok", observations={"_image": b"unverified"}),
        ]
        self.assertEqual((await workflow.stage_finalize()).status, "skipped")
        evidence.save_certificate.assert_not_called()

        workflow.trace.append(StageResult("certificate", "ok", observations={
            "_image": b"verified",
            "verification": "issuer_record",
            "course_progress_percent": 100,
        }))
        self.assertEqual((await workflow.stage_finalize()).status, "ok")
        self.assertEqual(evidence.save_certificate.call_args.args[2], b"verified")

    async def test_abandoned_handoff_is_not_requeued(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Database(str(Path(temp) / "queue.sqlite3"))
            db.insert_session("test-session", "test-batch")
            engine = Engine({"brain": {"enabled": False}}, db)
            engine._browser = Mock()
            attempts, retry_times = {}, {}
            finished = [
                StageResult("awaiting_certificate", "waiting").to_dict(),
                StageResult("certificate", "failed", "Course browser closed").to_dict(),
            ]
            workflow = Mock(course={}, run=AsyncMock(return_value=finished))
            with patch("automation.engine.CourseWorkflow", return_value=workflow):
                await engine._run_one("test-session", "test-batch", retry_times, attempts)
            self.assertEqual(db.get_session("test-session")["status"], "failed")
            self.assertEqual(retry_times, {})
            self.assertEqual(attempts, {})
