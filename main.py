"""CertIFIED — local browser automation & course workflow application.

Entry point. Runs a Flask server on localhost serving the dashboard and a
JSON API, and drives the Playwright/Chromium automation engine.

Usage:  python main.py     (or start.bat)
"""
from __future__ import annotations

import json
import os

from flask import Flask, jsonify, request, send_from_directory

from automation.engine import Engine
from data.database import Database, BASE_DIR
from data import exports

CONFIG_PATH = os.path.join(BASE_DIR, "config", "config.json")
DASHBOARD_DIR = os.path.join(BASE_DIR, "dashboard")


def load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2)


def merge_config(current: dict, patch: dict) -> dict:
    """Deep-merge a JSON patch into the current config."""
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(current.get(key), dict):
            merge_config(current[key], value)
        else:
            current[key] = value
    return current


def bounded_int(value, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(parsed, maximum))


def create_app() -> Flask:
    config = load_config()
    db = Database(config.get("database", {}).get("path"))
    # Seed the no-repeat name registry from existing participants so
    # uniqueness survives restarts across the 15k-certificate target.
    from data.generator import seed_used_names
    seed_used_names([r["full_name"]
                     for r in db.query("SELECT full_name FROM participants")])
    engine = Engine(config, db)
    app = Flask(__name__, static_folder=None)
    app.config["JSON_SORT_KEYS"] = False

    # ------------------------------------------------------------------
    # dashboard
    # ------------------------------------------------------------------
    @app.get("/")
    def index():
        return send_from_directory(DASHBOARD_DIR, "index.html")

    @app.get("/dashboard/<path:filename>")
    def dashboard_files(filename):
        return send_from_directory(DASHBOARD_DIR, filename)

    # ------------------------------------------------------------------
    # engine controls
    # ------------------------------------------------------------------
    @app.get("/api/status")
    def api_status():
        return jsonify(engine.status())

    @app.post("/api/start")
    def api_start():
        body = request.get_json(silent=True) or {}
        if body.get("parallel") is not None:
            config.setdefault("batch", {})["parallel"] = max(
                1, min(10, int(body["parallel"])))
            save_config(config)
        result = engine.start(
            sessions=body.get("sessions"),
            interval=body.get("interval_seconds"),
            scenario=body.get("scenario"),
            scenarios=body.get("scenarios"),
        )
        return jsonify(result)

    @app.post("/api/pause")
    def api_pause():
        return jsonify(engine.pause())

    @app.post("/api/resume")
    def api_resume():
        return jsonify(engine.resume())

    @app.post("/api/stop")
    def api_stop():
        return jsonify(engine.stop())

    @app.post("/api/retry")
    def api_retry():
        body = request.get_json(silent=True) or {}
        return jsonify(engine.retry_failed(body.get("batch_id")))

    # ------------------------------------------------------------------
    # manual resume: participant signs in by hand, certificate is verified
    # and attached to the original session
    # ------------------------------------------------------------------
    @app.get("/api/sessions/resumable")
    def api_resumable_sessions():
        return jsonify(db.resumable_sessions(
            limit=bounded_int(request.args.get("limit"), 200, 1, 5000)))

    @app.post("/api/resume-session")
    def api_resume_session():
        body = request.get_json(silent=True) or {}
        session_id = str(body.get("session_id") or "")
        if not session_id:
            return jsonify({"ok": False, "message": "session_id required"}), 400
        result = engine.resume_session(session_id)
        return jsonify(result), (200 if result.get("ok") else 409)

    # ------------------------------------------------------------------
    # data reads
    # ------------------------------------------------------------------
    @app.get("/api/sessions")
    def api_sessions():
        batch = request.args.get("batch_id") or None
        status = request.args.get("status") or None
        limit = bounded_int(request.args.get("limit"), 200, 1, 5000)
        return jsonify(db.list_sessions(batch_id=batch, status=status,
                                        limit=limit))

    @app.get("/api/logs")
    def api_logs():
        limit = bounded_int(request.args.get("limit"), 100, 1, 5000)
        return jsonify(db.recent_logs(limit))

    @app.get("/api/errors")
    def api_errors():
        limit = bounded_int(request.args.get("limit"), 50, 1, 5000)
        return jsonify(db.recent_errors(limit))

    @app.post("/api/cleanup")
    def api_cleanup():
        """Dashboard cleanup: failed loops are requeued (credentials are
        never wasted - they retry), errors are cleared, and the session
        list is filtered to successful + active work."""
        requeued = engine.retry_failed(None)
        db.execute("DELETE FROM errors")
        db.log("Dashboard cleanup: failed sessions requeued, errors cleared")
        return jsonify({"ok": True, "requeued": requeued})

    @app.get("/api/certificates")
    def api_certificates():
        certs = engine.evidence.browse()
        root = os.path.join(BASE_DIR, "certificates")
        for cert in certs:
            try:
                rel = os.path.relpath(cert["image_path"], root)
                cert["url"] = "/certificates/" + rel.replace(os.sep, "/")
            except ValueError:
                cert["url"] = None
        return jsonify(certs)

    @app.get("/api/baseline")
    def api_baseline():
        from workflows import analyzer
        baseline = db.load_baseline("course") or analyzer.load_baseline_file()
        return jsonify(baseline or {"stages": [], "notes": ""})

    @app.post("/api/brain")
    def api_brain():
        """Ask the local LLM brain anything about the workflow."""
        body = request.get_json(silent=True) or {}
        question = str(body.get("question") or "")
        if not question:
            return jsonify({"ok": False, "answer": "no question given"})
        latest = db.query(
            "SELECT session_id, stage_trace FROM sessions "
            "ORDER BY rowid DESC LIMIT 1")
        context = json.dumps(latest, default=str)[:2000] if latest else "{}"
        try:
            from automation import brain
            route = brain.resolve(config.get("brain"))
            if not route:
                return jsonify({"ok": False,
                                "answer": "no brain route: set NVIDIA_API_KEY "
                                          "or start Ollama"})
            answer = brain.ask(f"{question}\n\nLatest session context:\n"
                              f"{context}",
                              url=route["url"], model=route["model"],
                              api_key=route["api_key"],
                              openai_style=route["openai_style"])
            return jsonify({"ok": True, "answer": answer})
        except Exception as exc:  # noqa: BLE001
            return jsonify({"ok": False,
                           "answer": f"brain unavailable: {exc}"})

    @app.get("/api/config")
    def api_get_config():
        return jsonify(config)

    @app.put("/api/config")
    def api_put_config():
        patch = request.get_json(silent=True) or {}
        if not isinstance(patch, dict):
            return jsonify({"ok": False, "message": "configuration must be a JSON object"}), 400
        for section in ("server", "course", "batch", "surveys",
                        "assessments", "brain", "evidence", "database"):
            if section in patch and not isinstance(patch[section], dict):
                return jsonify({"ok": False,
                                "message": f"{section} must be a JSON object"}), 400
        if "batch" in patch:
            batch_patch = patch["batch"]
            for key in ("sessions_per_batch", "max_retries_per_session"):
                if key in batch_patch:
                    batch_patch[key] = bounded_int(batch_patch[key], 1, 1, 100)
            if "interval_seconds" in batch_patch:
                batch_patch["interval_seconds"] = bounded_int(
                    batch_patch["interval_seconds"], 0, 0, 3600)
        merge_config(config, patch)
        save_config(config)
        db.log("Configuration updated")
        return jsonify({"ok": True, "config": config})

    # ------------------------------------------------------------------
    # exports & evidence
    # ------------------------------------------------------------------
    @app.get("/api/export/sessions.csv")
    def exp_sessions_csv():
        return app.response_class(
            exports.export_sessions_csv(db), mimetype="text/csv")

    @app.get("/api/export/sessions.json")
    def exp_sessions_json():
        return app.response_class(
            exports.export_sessions_json(db), mimetype="application/json")

    @app.get("/api/export/certificates.csv")
    def exp_certs_csv():
        return app.response_class(
            exports.export_certificates_csv(db), mimetype="text/csv")

    @app.get("/api/export/certificates.json")
    def exp_certs_json():
        return app.response_class(
            exports.export_certificates_json(db), mimetype="application/json")

    @app.get("/api/export/logs.csv")
    def exp_logs_csv():
        return app.response_class(
            exports.export_logs_csv(db), mimetype="text/csv")

    @app.get("/api/export/report.json")
    def exp_report():
        content = exports.export_full_report(db)
        path = engine.evidence.save_report("session_report", content)
        db.log(f"Report exported: {path}")
        return app.response_class(content, mimetype="application/json")

    @app.get("/certificates/<path:relpath>")
    def serve_certificate(relpath):
        return send_from_directory(os.path.join(BASE_DIR, "certificates"),
                                   relpath)

    @app.get("/screenshots/<path:relpath>")
    def serve_screenshot(relpath):
        for year_dir in sorted(os.listdir(os.path.join(BASE_DIR, "QA"))
                               if os.path.isdir(
                                   os.path.join(BASE_DIR, "QA")) else [],
                               reverse=True):
            candidate = os.path.join(BASE_DIR, "QA", year_dir,
                                    os.path.basename(os.path.dirname(relpath)),
                                    "screenshots",
                                    os.path.basename(relpath))
            if os.path.exists(candidate):
                return send_from_directory(os.path.dirname(candidate),
                                           os.path.basename(candidate))
        return jsonify({"error": "not found"}), 404

    @app.post("/api/certificate/open")
    def open_certificate():
        body = request.get_json(silent=True) or {}
        path = body.get("path", "")
        if isinstance(path, str) and path.startswith("/certificates/"):
            path = os.path.join("certificates",
                                path[len("/certificates/"):].replace("/", os.sep))
        full = path if os.path.isabs(path) else os.path.join(BASE_DIR, path)
        try:
            full = os.path.realpath(full)
            allowed = os.path.realpath(os.path.join(BASE_DIR, "certificates"))
            if os.path.commonpath([allowed, full]) != allowed:
                return jsonify({"ok": False, "message": "path outside certificate folder"}), 400
        except (OSError, ValueError):
            return jsonify({"ok": False, "message": "invalid certificate path"}), 400
        from automation.evidence import EvidenceManager
        return jsonify({"ok": EvidenceManager.open_image(full)})

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "app": "CertIFIED",
                        "database": db.path})

    return app


def main() -> None:
    app = create_app()
    cfg = load_config()
    host = cfg.get("server", {}).get("host", "127.0.0.1")
    port = int(cfg.get("server", {}).get("port", 8765))
    print(f"CertIFIED running at http://{host}:{port}")
    app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    main()