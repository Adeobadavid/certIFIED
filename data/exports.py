"""CSV / JSON export helpers for reports and evidence indexes."""
from __future__ import annotations

import csv
import io
import json
import os

from .database import Database


def rows_to_csv(rows: list[dict]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def export_sessions_csv(db: Database, batch_id: str | None = None) -> str:
    return rows_to_csv(db.list_sessions(batch_id=batch_id, limit=5000))


def export_sessions_json(db: Database, batch_id: str | None = None) -> str:
    return json.dumps(db.list_sessions(batch_id=batch_id, limit=5000), indent=2)


def export_certificates_csv(db: Database) -> str:
    return rows_to_csv(db.list_certificates(limit=5000))


def export_certificates_json(db: Database) -> str:
    return json.dumps(db.list_certificates(limit=5000), indent=2)


def export_logs_csv(db: Database, limit: int = 5000) -> str:
    return rows_to_csv(db.recent_logs(limit))


def export_full_report(db: Database, batch_id: str | None = None) -> str:
    """One JSON document with stats, sessions, certificates, errors, logs."""
    report = {
        "generated_at": Database.now(),
        "stats": db.stats(),
        "batch_id": batch_id or db.current_batch(),
        "sessions": db.list_sessions(batch_id=batch_id, limit=5000),
        "certificates": db.list_certificates(limit=5000),
        "errors": db.recent_errors(limit=500),
        "logs": db.recent_logs(limit=1000),
        "baseline": db.load_baseline("course"),
    }
    return json.dumps(report, indent=2)


def write_export(path: str, content: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(content)
    return path


if __name__ == "__main__":
    db = Database()
    print(export_full_report(db)[:400])