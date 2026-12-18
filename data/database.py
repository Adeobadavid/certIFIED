"""SQLite database layer for CertIFIED.

Single source of truth for sessions, participants, certificates, errors,
logs and the learned workflow baseline. Thread-safe: every helper opens a
short-lived connection, so the Flask server and the automation engine can
share it without locking problems.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id       TEXT PRIMARY KEY,
    batch_id         TEXT NOT NULL,
    participant_id   INTEGER,
    status           TEXT NOT NULL DEFAULT 'pending',
    current_stage    TEXT,
    stage_trace      TEXT,
    started_at       TEXT,
    completed_at     TEXT,
    duration_seconds REAL,
    retry_count      INTEGER NOT NULL DEFAULT 0,
    last_error       TEXT,
    certificate_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_batch  ON sessions(batch_id);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status);

CREATE TABLE IF NOT EXISTS participants (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name  TEXT NOT NULL,
    last_name   TEXT NOT NULL,
    full_name   TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    phone       TEXT NOT NULL,
    password    TEXT NOT NULL,
    scenario    TEXT,
    survey_json TEXT,
    session_id  TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_participants_session ON participants(session_id);

CREATE TABLE IF NOT EXISTS certificates (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       TEXT NOT NULL,
    participant_name TEXT,
    batch_id         TEXT,
    year             TEXT,
    week             TEXT,
    image_path       TEXT NOT NULL,
    metadata_path    TEXT,
    sha256           TEXT UNIQUE,
    image_width      INTEGER,
    image_height     INTEGER,
    captured_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_certs_session ON certificates(session_id);

CREATE TABLE IF NOT EXISTS errors (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    batch_id   TEXT,
    stage      TEXT,
    message    TEXT NOT NULL,
    context    TEXT,
    screenshot TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_errors_session ON errors(session_id);

CREATE TABLE IF NOT EXISTS logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    level      TEXT NOT NULL DEFAULT 'INFO',
    message    TEXT NOT NULL,
    session_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_created ON logs(created_at);

CREATE TABLE IF NOT EXISTS workflow_baseline (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE,
    stages    TEXT NOT NULL,
    notes     TEXT,
    saved_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_stage_history (
    flow                 TEXT NOT NULL,
    stage                TEXT NOT NULL,
    runs                 INTEGER NOT NULL,
    failures             INTEGER NOT NULL,
    consecutive_failures INTEGER NOT NULL,
    PRIMARY KEY (flow, stage)
);

CREATE TABLE IF NOT EXISTS answers_memory (
    question    TEXT PRIMARY KEY,
    answer      TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS page_cache (
    url        TEXT PRIMARY KEY,
    html       TEXT NOT NULL,
    saved_at   TEXT NOT NULL
);

-- diagnostics & learning layer -------------------------------------------
CREATE TABLE IF NOT EXISTS run_attempts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    TEXT NOT NULL,
    trace_hash    TEXT NOT NULL,
    mode          TEXT NOT NULL DEFAULT 'automatic',
    status        TEXT,
    end_state     TEXT,
    last_stage    TEXT,
    fail_stage    TEXT,
    fail_category TEXT,
    error_codes   TEXT,
    recovered     INTEGER NOT NULL DEFAULT 0,
    evidence_json TEXT NOT NULL,
    recorded_at   TEXT NOT NULL,
    UNIQUE(session_id, trace_hash)
);
CREATE INDEX IF NOT EXISTS idx_attempts_sess ON run_attempts(session_id);
CREATE INDEX IF NOT EXISTS idx_attempts_cat ON run_attempts(mode, fail_category);

CREATE TABLE IF NOT EXISTS diagnosis_cache (
    session_id  TEXT NOT NULL,
    trace_hash  TEXT NOT NULL,
    provider    TEXT NOT NULL,
    report_json TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (session_id, trace_hash)
);
"""


class Database:
    """Thin SQLite wrapper used by the whole application."""

    def __init__(self, path: str | None = None):
        if path is None:
            path = os.path.join(BASE_DIR, "data", "Cert_remote.sqlite3")
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            # Lightweight migration: add survey_json to older databases.
            cols = {r["name"] for r in
                    conn.execute("PRAGMA table_info(participants)")}
            if cols and "survey_json" not in cols:
                conn.execute(
                    "ALTER TABLE participants ADD COLUMN survey_json TEXT")
            if cols and "cf_cookies" not in cols:
                conn.execute(
                    "ALTER TABLE participants ADD COLUMN cf_cookies TEXT")
            # Lightweight migration: mark sessions that re-use an existing
            # account (the reuse-first queueing path needs this flag).
            cols = {r["name"] for r in
                    conn.execute("PRAGMA table_info(sessions)")}
            if cols and "reused" not in cols:
                conn.execute(
                    "ALTER TABLE sessions ADD COLUMN reused INTEGER NOT NULL DEFAULT 0")
            # Sessions whose certificate was captured count as successful
            # even when a trailing stage reported failure after the snip.
            conn.execute(
                "UPDATE sessions SET status = 'completed' "
                "WHERE certificate_path IS NOT NULL AND status <> 'completed'")

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # generic helpers
    # ------------------------------------------------------------------
    @staticmethod
    def now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self.connect() as conn:
            cur = conn.execute(sql, params)
            return cur.lastrowid if cur.lastrowid is not None else cur.rowcount

    def executemany(self, sql: str, seq: list[tuple]) -> None:
        with self.connect() as conn:
            conn.executemany(sql, seq)

    # ------------------------------------------------------------------
    # logs
    # ------------------------------------------------------------------
    def log(self, message: str, level: str = "INFO", session_id: str | None = None):
        self.execute(
            "INSERT INTO logs(level, message, session_id, created_at) VALUES (?,?,?,?)",
            (level, message, session_id, self.now()),
        )

    # -- learned answers & page memory ---------------------------------
    def learned_answer(self, question: str) -> str:
        rows = self.query(
            "SELECT answer FROM answers_memory WHERE question = ? "
            "ORDER BY updated_at DESC LIMIT 1", (question,))
        return rows[0]["answer"] if rows else ""

    def remember_answer(self, question: str, answer: str) -> None:
        self.execute(
            "INSERT INTO answers_memory(question, answer, updated_at) "
            "VALUES (?,?,?) "
            "ON CONFLICT(question) DO UPDATE SET answer=excluded.answer, "
            "updated_at=excluded.updated_at",
            (question, answer, self.now()))

    def all_learned(self) -> dict:
        return {r["question"]: r["answer"] for r in self.query(
            "SELECT question, answer FROM answers_memory")}

    def get_page_html(self, url: str) -> str:
        rows = self.query("SELECT html FROM page_cache WHERE url = ?",
                         (url,))
        return rows[0]["html"] if rows else ""

    def save_page_html(self, url: str, html: str) -> None:
        self.execute(
            "INSERT INTO page_cache(url, html, saved_at) VALUES (?,?,?) "
            "ON CONFLICT(url) DO UPDATE SET html=excluded.html, "
            "saved_at=excluded.saved_at", (url, html, self.now()))

    def recent_logs(self, limit: int = 100) -> list[dict]:
        return self.query(
            "SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------------
    # errors
    # ------------------------------------------------------------------
    def record_error(self, message: str, session_id: str | None = None,
                     batch_id: str | None = None, stage: str | None = None,
                     context: dict | None = None, screenshot: str | None = None):
        self.execute(
            "INSERT INTO errors(session_id, batch_id, stage, message, context,"
            " screenshot, created_at) VALUES (?,?,?,?,?,?,?)",
            (session_id, batch_id, stage, message,
             json.dumps(context) if context else None,
             screenshot, self.now()),
        )
        self.log(f"[{stage or 'engine'}] {message}", level="ERROR",
                 session_id=session_id)

    def recent_errors(self, limit: int = 50) -> list[dict]:
        return self.query("SELECT * FROM errors ORDER BY id DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------------
    # participants
    # ------------------------------------------------------------------
    def insert_participant(self, profile: dict, session_id: str | None = None) -> int:
        return self.execute(
            "INSERT INTO participants(first_name, last_name, full_name, email,"
            " phone, password, scenario, survey_json, session_id, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (profile["first_name"], profile["last_name"], profile["full_name"],
             profile["email"], profile["phone"], profile["password"],
             profile.get("scenario"),
             json.dumps(profile.get("survey")) if profile.get("survey") else None,
             session_id, self.now()),
        )

    def get_participant(self, participant_id: int) -> dict | None:
        rows = self.query("SELECT * FROM participants WHERE id = ?", (participant_id,))
        return rows[0] if rows else None

    def save_cf_cookies(self, participant_id: int, value: str) -> None:
        """Store the Cloudflare clearance cookies of one participant so
        the next loop of the same account replays them and often skips
        the interstitial entirely."""
        self.execute("UPDATE participants SET cf_cookies = ? WHERE id = ?",
                     (value, participant_id))

    def get_cf_cookies(self, participant_id: int) -> str | None:
        rows = self.query("SELECT cf_cookies FROM participants WHERE id = ?",
                          (participant_id,))
        return rows[0]["cf_cookies"] if rows else None

    # ------------------------------------------------------------------
    # sessions
    # ------------------------------------------------------------------
    def insert_session(self, session_id: str, batch_id: str,
                       participant_id: int | None = None,
                       reused: bool = False):
        self.execute(
            "INSERT OR REPLACE INTO sessions(session_id, batch_id, participant_id,"
            " status, retry_count, reused) VALUES (?,?,?,'pending',0,?)",
            (session_id, batch_id, participant_id, 1 if reused else 0),
        )

    def update_session(self, session_id: str, **fields):
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        vals = list(fields.values()) + [session_id]
        self.execute(f"UPDATE sessions SET {cols} WHERE session_id = ?", tuple(vals))

    def get_session(self, session_id: str) -> dict | None:
        rows = self.query("SELECT * FROM sessions WHERE session_id = ?", (session_id,))
        return rows[0] if rows else None

    def list_sessions(self, batch_id: str | None = None,
                      status: str | None = None, limit: int = 200) -> list[dict]:
        sql = ("SELECT s.*, p.full_name AS participant_name, p.email,"
               " p.phone FROM sessions s"
               " LEFT JOIN participants p ON p.id = s.participant_id")
        where, params = [], []
        if batch_id:
            where.append("s.batch_id = ?")
            params.append(batch_id)
        if status:
            where.append("s.status = ?")
            params.append(status)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY s.rowid DESC LIMIT ?"
        params.append(limit)
        rows = self.query(sql, tuple(params))
        for r in rows:
            ok, _ = self.session_resumable(r["session_id"])
            r["resumable"] = ok
        return rows

    # ------------------------------------------------------------------
    # resume-session eligibility
    # ------------------------------------------------------------------
    def session_resumable(self, session_id: str) -> tuple[bool, str]:
        """A session can be resumed (manual sign-in + certificate watch)
        only when its saved trace records a successful register_or_login
        or enter_course AND no certificate was ever attached to it."""
        s = self.get_session(session_id)
        if not s:
            return False, "unknown session"
        if s.get("certificate_path"):
            return False, "session already has a certificate"
        if self.query("SELECT id FROM certificates WHERE session_id = ?",
                      (session_id,)):
            return False, "certificate row already exists for this session"
        try:
            trace = json.loads(s.get("stage_trace") or "[]")
        except (ValueError, TypeError):
            trace = []
        ok_stages = {t.get("name") for t in trace
                     if isinstance(t, dict) and t.get("status") == "ok"}
        if ok_stages & {"register_or_login", "enter_course"}:
            return True, "signed in / enrolled, certificate missing"
        return False, "no successful register_or_login or enter_course in trace"

    def resumable_sessions(self, limit: int = 200) -> list[dict]:
        rows = self.list_sessions(limit=limit)
        return [r for r in rows if r.get("resumable")]

    def count_sessions(self, status: str | None = None,
                      batch_id: str | None = None) -> int:
        sql = "SELECT COUNT(*) AS n FROM sessions"
        where, params = [], []
        if status:
            where.append("status = ?")
            params.append(status)
        if batch_id:
            where.append("batch_id = ?")
            params.append(batch_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        return self.query(sql, tuple(params))[0]["n"]

    def current_batch(self) -> str | None:
        rows = self.query(
            "SELECT batch_id FROM sessions ORDER BY rowid DESC LIMIT 1")
        return rows[0]["batch_id"] if rows else None

    def failed_session_ids(self, batch_id: str | None = None) -> list[str]:
        sql = "SELECT session_id FROM sessions WHERE status = 'failed'"
        params: list = []
        if batch_id:
            sql += " AND batch_id = ?"
            params.append(batch_id)
        return [r["session_id"] for r in self.query(sql, tuple(params))]

    def pending_session_ids(self, batch_id: str) -> list[str]:
        rows = self.query(
            "SELECT session_id FROM sessions WHERE batch_id = ?"
            " AND status = 'pending' ORDER BY rowid", (batch_id,))
        return [r["session_id"] for r in rows]

    # ------------------------------------------------------------------
    # certificates
    # ------------------------------------------------------------------
    def insert_certificate(self, cert: dict) -> int:
        return self.execute(
            "INSERT OR REPLACE INTO certificates(session_id, participant_name,"
            " batch_id, year, week, image_path, metadata_path, sha256,"
            " image_width, image_height, captured_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (cert["session_id"], cert.get("participant_name"),
             cert.get("batch_id"), cert.get("year"), cert.get("week"),
             cert["image_path"], cert.get("metadata_path"), cert.get("sha256"),
             cert.get("image_width"), cert.get("image_height"),
             cert.get("captured_at", self.now())),
        )

    def certificate_exists(self, sha256: str) -> bool:
        rows = self.query("SELECT id FROM certificates WHERE sha256 = ?", (sha256,))
        return bool(rows)

    def get_certificate_by_sha(self, sha256: str) -> dict | None:
        rows = self.query(
            "SELECT * FROM certificates WHERE sha256 = ? LIMIT 1", (sha256,))
        return rows[0] if rows else None

    def list_certificates(self, limit: int = 200) -> list[dict]:
        return self.query("SELECT * FROM certificates ORDER BY id DESC LIMIT ?",
                         (limit,))

    def count_certificates(self) -> int:
        return self.query("SELECT COUNT(*) AS n FROM certificates")[0]["n"]

    # ------------------------------------------------------------------
    # workflow baseline
    # ------------------------------------------------------------------
    def save_baseline(self, name: str, stages: list[dict], notes: str = ""):
        self.execute(
            "INSERT OR REPLACE INTO workflow_baseline(name, stages, notes, saved_at)"
            " VALUES (?,?,?,?)",
            (name, json.dumps(stages, default=str), notes, self.now()),
        )

    def load_baseline(self, name: str = "course") -> dict | None:
        rows = self.query(
            "SELECT * FROM workflow_baseline WHERE name = ? ORDER BY id DESC LIMIT 1",
            (name,))
        if not rows:
            return None
        row = rows[0]
        row["stages"] = json.loads(row["stages"])
        return row

    def record_workflow_outcomes(self, flow: str, outcomes: dict[str, str]) -> list[dict]:
        """Update stage history with one terminal outcome per stage."""
        with self.connect() as conn:
            conn.executemany(
                """INSERT INTO workflow_stage_history
                       (flow, stage, runs, failures, consecutive_failures)
                   VALUES (?, ?, 1, ?, ?)
                   ON CONFLICT(flow, stage) DO UPDATE SET
                       runs = runs + 1,
                       failures = failures + excluded.failures,
                       consecutive_failures = CASE WHEN excluded.failures = 1
                           THEN consecutive_failures + 1 ELSE 0 END""",
                [(flow, stage, int(status == "failed"), int(status == "failed"))
                 for stage, status in outcomes.items() if status in {"ok", "failed"}],
            )
            rows = conn.execute(
                "SELECT * FROM workflow_stage_history WHERE flow = ?", (flow,)
            ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # diagnostics & learning
    # ------------------------------------------------------------------
    def record_attempt(self, ev: dict) -> bool:
        """Record one finished attempt exactly once per (session, trace).

        Repeated diagnosis requests or dashboard refreshes must not
        double-count, so the (session_id, trace_hash) pair is unique.
        """
        cur = self.execute(
            "INSERT OR IGNORE INTO run_attempts("
            " session_id, trace_hash, mode, status, end_state, last_stage,"
            " fail_stage, fail_category, error_codes, recovered,"
            " evidence_json, recorded_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (ev["session_id"], ev["trace_hash"], ev.get("mode", "automatic"),
             ev.get("status"), ev.get("end_state"), ev.get("last_confirmed_stage"),
             ev.get("first_unresolved_failure"), ev.get("failure_category"),
             json.dumps(ev.get("error_codes") or []),
             int(bool(ev.get("retry_recovered"))),
             json.dumps(ev.get("evidence") or []),
             self.now()))
        return bool(cur)

    def comparable_attempt_stats(self, mode: str, stage: str | None,
                                 category: str | None) -> dict:
        """Counts with denominators across comparable finished attempts.

        Comparability: same workflow mode; same failing stage or category
        when known. Manual and automatic runs are kept distinguishable.
        """
        rows = self.query(
            "SELECT fail_stage, fail_category, status, recovered, COUNT(*) AS n"
            " FROM run_attempts WHERE mode = ? GROUP BY fail_stage,"
            " fail_category, status, recovered ORDER BY n DESC",
            (mode or "automatic",))
        total = sum(r["n"] for r in rows)
        by_cat = {}
        for r in rows:
            key = r["fail_category"] or "none"
            by_cat.setdefault(key, {"attempts": 0, "recovered": 0})
            by_cat[key]["attempts"] += r["n"]
            by_cat[key]["recovered"] += r["n"] if r["recovered"] else 0
        match = [r for r in rows if (stage and r["fail_stage"] == stage)
                 or (category and r["fail_category"] == category)]
        return {
            "mode": mode,
            "total_attempts": total,
            "matching": {
                "stage": stage, "category": category,
                "attempts": sum(r["n"] for r in match),
                "recovered": sum(r["n"] for r in match if r["recovered"]),
            },
            "by_category": by_cat,
        }

    def cache_diagnosis(self, session_id: str, trace_hash: str,
                        provider: str, report: dict) -> None:
        self.execute(
            "INSERT OR REPLACE INTO diagnosis_cache("
            " session_id, trace_hash, provider, report_json, created_at)"
            " VALUES (?,?,?,?,?)",
            (session_id, trace_hash, provider,
             json.dumps(report, default=str), self.now()))

    def get_cached_diagnosis(self, session_id: str, trace_hash: str) -> dict | None:
        rows = self.query(
            "SELECT * FROM diagnosis_cache WHERE session_id = ?"
            " AND trace_hash = ? ORDER BY created_at DESC LIMIT 1",
            (session_id, trace_hash))
        if not rows:
            return None
        row = rows[0]
        try:
            row["report"] = json.loads(row["report_json"])
        except (ValueError, TypeError):
            row["report"] = None
        return row

    # ------------------------------------------------------------------
    # stats
    # ------------------------------------------------------------------
    def stats(self) -> dict:
        total = self.count_sessions()
        completed = self.count_sessions(status="completed")
        failed = self.count_sessions(status="failed")
        pending = self.count_sessions(status="pending")
        running = self.count_sessions(status="running")
        paused = self.count_sessions(status="paused")
        batch = self.current_batch()
        batch_total = self.count_sessions(batch_id=batch) if batch else 0
        batch_done = self.count_sessions(status="completed", batch_id=batch) if batch else 0
        return {
            "total_sessions": total,
            "successful_sessions": completed,
            "failed_sessions": failed,
            "pending_sessions": pending,
            "running_sessions": running,
            "paused_sessions": paused,
            "certificates_captured": self.count_certificates(),
            "current_batch": batch,
            "batch_total": batch_total,
            "batch_completed": batch_done,
            "batch_progress_pct": round(100.0 * batch_done / batch_total, 1)
            if batch_total else 0.0,
        }


if __name__ == "__main__":
    db = Database()
    print("Database ready at", db.path)
    print(json.dumps(db.stats(), indent=2))
