"""Unit tests for CertIFIED (run: python -m unittest discover -s tests)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database          # noqa: E402
from data.generator import (SCENARIOS, generate_batch, generate_profile,
                           new_batch_id, pool_stats,
                           reset_used_names)   # noqa: E402
from data import exports                    # noqa: E402
from workflows import analyzer               # noqa: E402
from automation.evidence import EvidenceManager, sha256_bytes, week_folder


class TestGenerator(unittest.TestCase):
    def test_profile_shapes(self):
        for i in range(25):
            p = generate_profile()
            self.assertTrue(p["first_name"] and p["last_name"])
            self.assertIn("@", p["email"])
            self.assertTrue(p["email"].endswith(
                tuple((".com", ".ng", ".org"))))
            digits = p["phone"].replace("-", "")
            # Nigerian mobile format: 0803-456-7890 (11 digits incl. trunk 0)
            self.assertEqual(len(digits), 11, p["phone"])
            self.assertTrue(digits.startswith("0"))
            self.assertGreaterEqual(len(p["password"]), 8)

    def test_unique_emails(self):
        batch = generate_batch(20, scenarios=["default", "varied"])
        emails = [p["email"] for p in batch]
        self.assertEqual(len(emails), len(set(emails)))
        ids = [p["session_id"] for p in batch]
        self.assertEqual(len(ids), len(set(ids)))

    def test_scenarios(self):
        self.assertEqual(SCENARIOS["default"]["assessment_option"], "B")
        self.assertEqual(SCENARIOS["scenario_a"]["assessment_option"], "A")
        self.assertEqual(SCENARIOS["varied"]["assessment_option"], "cycle")
        self.assertEqual(
            SCENARIOS["default"]["survey"]["how_did_you_hear_about_us"],
            "Adebayo John")
        self.assertEqual(SCENARIOS["default"]["survey"]["age_range"], "22-35")
        self.assertEqual(SCENARIOS["default"]["survey"]["student_status"], "No")
        self.assertEqual(SCENARIOS["default"]["survey"]["school_name"], "N/A")

    def test_pool_size(self):
        stats = pool_stats()
        self.assertGreaterEqual(stats["total_names"], 2700,
                                f"pool too small: {stats}")
        self.assertGreaterEqual(stats["unique_full_name_capacity"], 15_000)
        self.assertGreaterEqual(stats["schools"], 30)

    def test_fifteen_thousand_unique_full_names(self):
        reset_used_names()
        names = set()
        for _ in range(15_000):
            names.add(generate_profile()["full_name"])
        self.assertEqual(len(names), 15_000,
                         f"{15_000 - len(names)} repeated full names")

    def test_school_response_rate_about_35_percent(self):
        reset_used_names()
        school = sum(1 for _ in range(2000)
                     if generate_profile()["survey"]["student_status"] == "Yes")
        rate = school / 2000
        self.assertGreater(rate, 0.28)
        self.assertLess(rate, 0.42)
        # A school answer always carries a real school name.
        with_school = [generate_profile() for _ in range(50)]
        for p in with_school:
            if p["survey"]["student_status"] == "Yes":
                self.assertNotEqual(p["survey"]["school_name"], "N/A")

    def test_batch_ids(self):
        self.assertTrue(new_batch_id().startswith("BATCH-"))


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.tmp.name, "test.sqlite3"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_session_lifecycle(self):
        p = generate_profile()
        pid = self.db.insert_participant(p, session_id="S1")
        self.db.insert_session("S1", "B1", participant_id=pid)
        self.assertEqual(self.db.get_session("S1")["status"], "pending")
        self.db.update_session("S1", status="running", current_stage="navigate")
        self.assertEqual(self.db.get_session("S1")["status"], "running")
        self.db.update_session("S1", status="completed",
                              completed_at=self.db.now(),
                              duration_seconds=12.5)
        self.assertEqual(self.db.count_sessions(status="completed"), 1)
        self.assertEqual(self.db.current_batch(), "B1")

    def test_error_and_log(self):
        self.db.record_error("boom", session_id="S1", batch_id="B1",
                             stage="navigate")
        self.assertEqual(len(self.db.recent_errors()), 1)
        self.assertEqual(len(self.db.recent_logs()), 1)

    def test_certificate_dedupe(self):
        cert = {"session_id": "S1", "participant_name": "Test User",
                "batch_id": "B1", "year": "2026", "week": "WEEK_01",
                "image_path": "x.png", "metadata_path": "x.json",
                "sha256": sha256_bytes(b"abc"), "captured_at": self.db.now()}
        self.db.insert_certificate(cert)
        self.assertTrue(self.db.certificate_exists(sha256_bytes(b"abc")))
        self.assertFalse(self.db.certificate_exists(sha256_bytes(b"other")))

    def test_baseline_roundtrip(self):
        self.db.save_baseline("course", [{"name": "navigate", "status": "ok"}])
        loaded = self.db.load_baseline("course")
        self.assertEqual(loaded["stages"][0]["name"], "navigate")

    def test_stats(self):
        stats = self.db.stats()
        for key in ("total_sessions", "successful_sessions",
                    "failed_sessions", "pending_sessions",
                    "certificates_captured", "batch_progress_pct"):
            self.assertIn(key, stats)


class TestAnalyzer(unittest.TestCase):
    def test_network_failure_is_reported_only_while_unresolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(os.path.join(tmp, "history.sqlite3"))
            trace = [{"name": "lesson", "status": "failed",
                      "detail": "Navigation failed with net::ERR_NETWORK_CHANGED"}]
            note = analyzer.learn_from_trace(trace, db, "handover")
            self.assertIn("ERR_NETWORK_CHANGED during lesson", note)
            trace.append({"name": "lesson", "status": "ok"})
            self.assertEqual(analyzer.learn_from_trace(trace, db, "handover"), "")

    def test_diagnose_uses_stages_from_file_baseline(self):
        trace = [{"name": "certificate", "status": "failed"}]
        stages = [{"name": "certificate"}, {"name": "finalize", "status": "ok"}]
        with patch.object(analyzer, "load_baseline_file", return_value={"stages": stages}):
            report = analyzer.diagnose(trace, None)
        self.assertEqual(report["missing"], ["finalize"])

    def test_learns_terminal_stage_outcomes_by_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "history.sqlite3")
            db = Database(path)
            failed = {"name": "certificate", "status": "failed"}
            passed = {"name": "certificate", "status": "ok"}

            self.assertEqual(analyzer.learn_from_trace([failed], db, "automatic"), "")
            self.assertEqual(analyzer.learn_from_trace([failed], db, "handover"), "")
            reopened = Database(path)
            note = analyzer.learn_from_trace([failed], reopened, "automatic")
            self.assertIn("2 of 2", note)
            self.assertIn("failure streak is 2", note)

            self.assertEqual(
                analyzer.learn_from_trace([failed, passed], reopened, "automatic"), "")
            note = analyzer.learn_from_trace([failed], reopened, "automatic")
            self.assertIn("3 of 4", note)
            self.assertIn("failure streak is 1", note)

    def test_compare_flags_missing_and_failed(self):
        trace = [
            {"name": "navigate", "status": "ok", "url": "https://a/"},
            {"name": "enter_course", "status": "ok", "url": "https://b/"},
            {"name": "assessments", "status": "failed", "url": "https://b/"},
        ]
        baseline = [{"name": s} for s in analyzer.CANONICAL_STAGES]
        report = analyzer.compare(trace, baseline)
        self.assertIn("register_or_login", report["missing"])
        self.assertIn("assessments", report["failed"])
        self.assertTrue(report["url_changes"])
        self.assertTrue(report["suggestions"])

    def test_ai_assist(self):
        text = analyzer.ai_assist({"failed": ["x"], "missing": [],
                                   "unexpected": [], "url_changes": []})
        self.assertIn("x", text)


class TestEvidence(unittest.TestCase):
    def test_week_folder(self):
        from datetime import datetime
        year, week = week_folder(datetime(2026, 1, 6))
        self.assertEqual(year, "2026")
        self.assertTrue(week.startswith("WEEK_"))

    def test_save_certificate_and_dedupe(self):
        tmp = tempfile.TemporaryDirectory()
        db = Database(os.path.join(tmp.name, "t.sqlite3"))
        db.insert_session("S1", "B1")
        em = EvidenceManager(db, drive_folder="", dedupe=True)
        img = b"\x89PNG fake bytes"
        rec1 = em.save_certificate(db.get_session("S1"),
                                   {"full_name": "Adebayo John",
                                    "email": "a@b.com"},
                                   img, 800, 600)
        rec2 = em.save_certificate(db.get_session("S1"),
                                   {"full_name": "Adebayo John",
                                    "email": "a@b.com"},
                                   img, 800, 600)
        self.assertFalse(rec1["duplicate"])
        self.assertTrue(rec2["duplicate"])
        self.assertEqual(db.count_certificates(), 1)
        self.assertTrue(os.path.exists(rec1["image_path"]))
        self.assertTrue(os.path.exists(rec1["metadata_path"]))
        tmp.cleanup()


class TestExports(unittest.TestCase):
    def test_exports(self):
        tmp = tempfile.TemporaryDirectory()
        db = Database(os.path.join(tmp.name, "t.sqlite3"))
        p = generate_profile()
        pid = db.insert_participant(p, session_id="S1")
        db.insert_session("S1", "B1", participant_id=pid)
        self.assertIn("session_id", exports.export_sessions_csv(db))
        self.assertIn("S1", exports.export_sessions_json(db))
        report = exports.export_full_report(db)
        self.assertIn("stats", report)
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main(verbosity=2)
