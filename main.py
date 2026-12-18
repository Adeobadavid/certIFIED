"""CertIFIED — local browser automation & course workflow application.

Entry point. Runs a Flask server on localhost serving the dashboard and a
JSON API, and drives the Playwright/Chromium automation engine.

Usage:  python main.py     (or start.bat)
"""
from __future__ import annotations

import json
import os
import threading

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


_ML_PIPELINE = None
_ML_TRIED = False


def get_ml_pipeline():
    """Lazily load the trained ML pipeline (models/cert_ml_pipeline.pkl).

    The pipeline is OPTIONAL everywhere: when the model file is missing
    the automation keeps running on its rules + learned-answer memory.
    """
    global _ML_PIPELINE, _ML_TRIED
    if not _ML_TRIED:
        _ML_TRIED = True
        try:
            from automation.ml_pipeline import CertMLPipeline
            pipeline = CertMLPipeline()
            if pipeline.load_models():
                _ML_PIPELINE = pipeline
            else:
                _ML_PIPELINE = None
        except Exception:
            _ML_PIPELINE = None
    return _ML_PIPELINE


def create_app() -> Flask:
    config = load_config()
    db = Database(config.get("database", {}).get("path"))
    # Seed the no-repeat name registry from existing participants so
    # uniqueness survives restarts across the 15k-certificate target.
    from data.generator import seed_used_names
    seed_used_names([r["full_name"]
                     for r in db.query("SELECT full_name FROM participants")])
    engine = Engine(config, db)

    # Self-healing: invalid participant emails (spaces/apostrophes from
    # names like "Ibn Umar") are rebuilt name-derived at every boot.
    try:
        from data.generator import email_is_valid, repair_invalid_emails
        if any(not email_is_valid(r["email"])
               for r in db.query("SELECT email FROM participants")):
            fixed = repair_invalid_emails(db)
            if fixed:
                db.log(f"Repaired {fixed} invalid participant emails")
    except Exception:
        pass

    # Free-proxy pool: when empty at boot, scrape + health-check the
    # public lists in the background so parallel workers get distinct
    # egress IPs without anyone editing config by hand.
    if not engine.vpn.proxy_pool:
        def _auto_refresh_proxies() -> None:
            try:
                from automation.proxies import refresh_pool
                rows = refresh_pool(want=15)
                if rows:
                    engine.vpn.proxy_pool = [r["proxy"] for r in rows]
                    cfg = load_config()
                    cfg.setdefault("vpn", {})["proxy_pool"] = \
                        engine.vpn.proxy_pool
                    save_config(cfg)
            except Exception:
                pass
        threading.Thread(target=_auto_refresh_proxies,
                         daemon=True).start()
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
                1, min(20, int(body["parallel"])))
            save_config(config)
        result = engine.start(
            sessions=body.get("sessions"),
            interval=body.get("interval_seconds"),
            scenario=body.get("scenario"),
            scenarios=body.get("scenarios"),
            batch_override=body.get("batch_id"),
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
        for cert in certs:
            image_path = cert.get("image_path", "")
            year = cert.get("year")
            week = cert.get("week")
            
            # Extract filename from path (handles both local and Drive paths with mixed slashes)
            if image_path:
                # Normalize path separators and get basename
                normalized = image_path.replace("\\", "/")
                image_file = normalized.split("/")[-1]
            else:
                image_file = cert.get("image_file", "")
            
            if year and week and image_file:
                cert["url"] = f"/certificates/{year}/{week}/{image_file}"
            else:
                cert["url"] = None
        return jsonify(certs)

    @app.get("/api/ml")
    def api_ml():
        """ML model status: is the trained pipeline loaded, and how
        well does it predict (scores stored at training time)."""
        pipeline = get_ml_pipeline()
        if pipeline is None or pipeline.success_predictor is None:
            return jsonify({"loaded": False,
                            "hint": "run python train_ml.py to train"})
        return jsonify({
            "loaded": True,
            "model_file": "models/cert_ml_pipeline.pkl",
            "scores": getattr(pipeline, "scores", {}) or {},
        })

    @app.get("/api/vpn")
    def api_vpn():
        """Cloudflare-wave relief status: available VPN profiles, the
        active one, and the last egress-IP switch."""
        return jsonify(engine.vpn.status())

    @app.post("/api/vpn/switch")
    def api_vpn_switch():
        return jsonify(engine.vpn.switch())

    @app.post("/api/vpn/refresh_proxies")
    def api_vpn_refresh_proxies():
        """Re-scrape the free proxy lists, health-check every entry and
        make the live, distinct-IP survivors the new pool."""
        from automation.proxies import refresh_pool
        want = int(request.args.get("want", 15))
        rows = refresh_pool(want=want)
        engine.vpn.proxy_pool = [r["proxy"] for r in rows]
        cfg = load_config()
        cfg.setdefault("vpn", {})["proxy_pool"] = engine.vpn.proxy_pool
        save_config(cfg)
        return jsonify(rows)

    @app.post("/api/reload")
    def api_reload():
        """Hot-reload the generator so the NEXT batch picks up new
        name/email rules without cancelling the running batch; also
        re-repairs any invalid emails created meanwhile."""
        import importlib
        from data import generator as gen
        importlib.reload(gen)
        fixed = gen.repair_invalid_emails(db)
        return jsonify({"reloaded": True, "emails_fixed": fixed})

    @app.get("/api/credentials")
    def api_credentials():
        """The credential label sheet: every account with a label.

        captured = the history shows a certificate (table row, stored
        path, or a certificate/finalize stage that went ok) - those
        credentials are NEVER reused first; only never-captured
        credentials are re-used.
        """
        rows = engine.db.query("""
            SELECT p.id, p.full_name, p.email, p.created_at,
                   (SELECT COUNT(*) FROM sessions s
                     WHERE s.participant_id = p.id) AS sessions,
                   (SELECT COUNT(*) FROM certificates c
                     JOIN sessions s2 ON s2.session_id = c.session_id
                     WHERE s2.participant_id = p.id) AS cert_rows,
                   (SELECT MAX(CASE
                       WHEN s.certificate_path IS NOT NULL
                        AND s.certificate_path <> '' THEN 1
                       WHEN s.stage_trace LIKE
                            '%"name": "certificate", "status": "ok"%'
                            THEN 1
                       WHEN s.stage_trace LIKE
                            '%"name": "finalize", "status": "ok"%'
                            THEN 1
                       ELSE 0 END)
                     FROM sessions s
                     WHERE s.participant_id = p.id) AS captured_hist,
                   (SELECT s2.stage_trace FROM sessions s2
                     WHERE s2.participant_id = p.id
                       AND s2.rowid = (SELECT MAX(rowid) FROM sessions s3
                                       WHERE s3.participant_id = p.id)
                   ) AS last_trace
            FROM participants p
            WHERE p.email IS NOT NULL AND p.email <> ''
            ORDER BY captured_hist ASC, sessions DESC, p.id ASC
        """)
        out = []
        for r in rows:
            captured = bool(r["cert_rows"]) or bool(r["captured_hist"])
            if captured:
                label = "captured"
            elif r["sessions"]:
                label = "in progress"
            else:
                label = "unused"
            out.append({
                "id": r["id"],
                "full_name": r["full_name"],
                "email": r["email"],
                "created_at": r["created_at"],
                "sessions": r["sessions"],
                "certificates": r["cert_rows"],
                "captured": captured,
                "label": label,
                "reuse": not captured,
                "ml_success": None,
                "ml_confidence": None,
            })
        pipeline = get_ml_pipeline()
        if pipeline is not None:
            for r, o in zip(rows, out):
                trace = r["last_trace"]
                if not trace:
                    continue
                try:
                    stages = json.loads(trace)
                except Exception:
                    continue
                if not stages:
                    continue
                last = stages[-1]
                feats = pipeline._extract_stage_features(
                    last, last.get("name", ""))
                try:
                    ok, conf = pipeline.predict_success(feats)
                    o["ml_success"] = bool(ok)
                    o["ml_confidence"] = round(conf, 2)
                except Exception:
                    pass
        return jsonify(out)

    # ------------------------------------------------------------------
    # session diagnostics & learning
    # ------------------------------------------------------------------
    @app.get("/api/sessions/<sid>/diagnosis")
    def api_diagnosis(sid):
        """Local evidence + report for one session, plus cached provider
        explanation (keyed by trace version). Never calls hosted APIs."""
        from automation import diagnostics
        session = db.get_session(sid)
        if not session:
            return jsonify({"ok": False, "message": "unknown session"}), 404
        logs = db.query("SELECT message, session_id FROM logs"
                        " WHERE session_id = ? ORDER BY rowid DESC LIMIT 400",
                        (sid,))
        errs = db.query("SELECT message, session_id FROM errors"
                        " WHERE session_id = ? ORDER BY rowid DESC LIMIT 50",
                        (sid,))
        ev = diagnostics.build_evidence(session, logs, errs)
        stats = diagnostics.comparable_stats(db, ev)
        local = diagnostics.local_report(ev, stats)
        cached = db.get_cached_diagnosis(sid, ev["trace_hash"])
        return jsonify({
            "ok": True,
            "evidence": ev,
            "local": local,
            "stats": stats,
            "cached_explanation": (cached or {}).get("report"),
            "explanation_provider": (cached or {}).get("provider"),
        })

    @app.post("/api/sessions/<sid>/diagnosis/explain")
    def api_diagnosis_explain(sid):
        """Optional NVIDIA explanation. Bounded time/length, cached against
        the trace version, validated server-side, local fallback on any
        provider failure. Never blocks Start/Stop/cleanup."""
        from automation import brain, diagnostics
        session = db.get_session(sid)
        if not session:
            return jsonify({"ok": False, "message": "unknown session"}), 404
        logs = db.query("SELECT message, session_id FROM logs"
                        " WHERE session_id = ? ORDER BY rowid DESC LIMIT 400",
                        (sid,))
        errs = db.query("SELECT message, session_id FROM errors"
                        " WHERE session_id = ? ORDER BY rowid DESC LIMIT 50",
                        (sid,))
        ev = diagnostics.build_evidence(session, logs, errs)
        stats = diagnostics.comparable_stats(db, ev)
        cached = db.get_cached_diagnosis(sid, ev["trace_hash"])
        if cached and cached.get("report"):
            return jsonify({"ok": True, "provider": cached["provider"],
                            "report": cached["report"], "cached": True})
        local = diagnostics.local_report(ev, stats)
        brain_cfg = dict(config.get("brain") or {})
        brain_cfg.pop("api_key", None)  # key comes from env only
        if not brain_cfg.get("enabled", True):
            return jsonify({"ok": True, "provider": "local",
                            "report": local,
                            "provider_status": "hosted inference disabled"})
        summary = brain.allowlist_summary(ev, stats)
        text, status = brain.ask_nvidia(
            [{"role": "system", "content": brain.DIAG_SYSTEM},
             {"role": "user",
              "content": "Observations:\n" + json.dumps(summary)[:4000]}],
            cfg=brain_cfg, timeout=int(brain_cfg.get("timeout_seconds", 20)))
        if status == "ok":
            valid_refs = [e["ref"] for e in ev["evidence"]]
            report = brain.validate_diag_response(text, valid_refs)
            if report is None:
                status = "bad_response"
            else:
                report["comparable"] = stats
                db.cache_diagnosis(sid, ev["trace_hash"], "nvidia", report)
                return jsonify({"ok": True, "provider": "nvidia",
                                "report": report, "cached": False})
        provider_status = {
            "rate_limited": "NVIDIA rate limited (Retry-After honored by "
                            "retrying later); showing local report",
            "invalid_key": "NVIDIA key missing/invalid in server env; "
                           "showing local report",
            "unavailable": "NVIDIA endpoint unavailable; local report",
            "timeout": "NVIDIA request timed out; local report",
            "bad_response": "NVIDIA response failed validation; local report",
        }.get(status, f"provider status: {status}; local report")
        return jsonify({"ok": True, "provider": "local", "report": local,
                        "provider_status": provider_status})

    @app.get("/api/survey-answers")
    def api_survey_answers():
        """Stored operator answers for survey questions (e.g. the six
        "Let's hear from you" questions), reused by every future loop."""
        rows = db.query("SELECT question, answer FROM answers_memory"
                        " ORDER BY updated_at DESC")
        return jsonify(rows)

    @app.post("/api/survey-answers")
    def api_save_survey_answers():
        body = request.get_json(silent=True) or {}
        items = body.get("answers") or []
        saved = 0
        for it in items:
            q = str((it or {}).get("question") or "").strip()
            a = str((it or {}).get("answer") or "").strip()
            if q and a:
                db.remember_answer(q, a)
                saved += 1
        db.log(f"Stored {saved} survey answer(s) for future loops")
        return jsonify({"ok": True, "saved": saved})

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
        try:
            from automation import brain, diagnostics
            latest = db.query(
                "SELECT * FROM sessions ORDER BY rowid DESC LIMIT 1")
            if latest:
                sid = latest[0]["session_id"]
                logs = db.query("SELECT message, session_id FROM logs"
                                " WHERE session_id = ? ORDER BY rowid DESC"
                                " LIMIT 400", (sid,))
                errs = db.query("SELECT message, session_id FROM errors"
                                " WHERE session_id = ? ORDER BY rowid DESC"
                                " LIMIT 50", (sid,))
                ev = diagnostics.build_evidence(latest[0], logs, errs)
                # allowlisted summary only: stage names, outcomes, durations,
                # error codes, aggregate counts - no names, emails, keys,
                # cookies, screenshots, raw HTML, or full URLs
                context = json.dumps(
                    brain.allowlist_summary(ev), default=str)[:2000]
            else:
                context = "{}"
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
        # never expose secrets (API keys) to the browser
        safe = json.loads(json.dumps(config))
        brain_cfg = safe.get("brain")
        if isinstance(brain_cfg, dict):
            brain_cfg.pop("api_key", None)
        return jsonify(safe)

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

    @app.get("/certificates/<year>/<week>/<filename>")
    def serve_certificate(year, week, filename):
        # Try local first
        local_path = os.path.join(BASE_DIR, "certificates", year, week, filename)
        if os.path.exists(local_path):
            return send_from_directory(os.path.join(BASE_DIR, "certificates", year, week),
                                       filename)
        # Try Google Drive
        drive_folder = config.get("evidence", {}).get("drive_folder", "")
        if drive_folder and os.path.isdir(drive_folder):
            drive_path = os.path.join(drive_folder, "cerTIFIED", "certificates", year, week, filename)
            if os.path.exists(drive_path):
                return send_from_directory(os.path.join(drive_folder, "cerTIFIED", "certificates", year, week),
                                           filename)
        return jsonify({"error": "not found"}), 404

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