"""Flask API routes for FileScanner (/api/filescan/*)."""

from __future__ import annotations

import os
import uuid
from flask import jsonify, request


def register_filescan_api(
    app,
    *,
    api_result,
    api_bad_request,
    jobs_service,
    default_scan_root,
    list_scan_roots,
    start_filescan,
    stop_filescan,
    filescan_lock,
    filescan_state,
):
    @app.route("/api/filescan/start", methods=["POST"])
    def api_filescan_start():
        data = request.get_json(force=True) or {}
        root = (data.get("root_path") or default_scan_root()).strip()
        try:
            limit = int(data.get("limit") or 2000)
        except (TypeError, ValueError):
            return api_bad_request("/api/filescan/start", "limit must be an integer", limit=data.get("limit"))
        if limit < 0:
            return api_bad_request("/api/filescan/start", "limit must be >= 0", limit=limit)
        if root and not os.path.exists(root):
            return api_bad_request("/api/filescan/start", f"root_path not found: {root}", root_path=root)
        with_hash = bool(data.get("with_hash") or False)
        job_res = jobs_service.create_job(
            job_type="filescan_run",
            module="filescanner",
            priority=65,
            max_retries=0,
            initial_status="blocked",
            ref_type="filescan",
            ref_id=str(uuid.uuid4()),
            payload={"root_path": root, "limit": limit, "with_hash": bool(with_hash), "source": "api/filescan/start"},
        )
        if not job_res.get("ok"):
            return api_result("/api/filescan/start", job_res)
        job_id = str((((job_res.get("job") or {}).get("job_id")) or "")).strip() or None
        res = start_filescan(root_path=root, limit=limit, with_hash=with_hash, job_id=job_id)
        if job_id:
            res["job_id"] = job_id
        return api_result("/api/filescan/start", res)

    @app.route("/api/filescan/roots", methods=["GET"])
    def api_filescan_roots():
        roots = list_scan_roots()
        return jsonify({"ok": True, "roots": roots, "default_root": default_scan_root()})

    @app.route("/api/filescan/status", methods=["GET"])
    def api_filescan_status():
        with filescan_lock:
            return jsonify({"ok": True, "state": dict(filescan_state)})

    @app.route("/api/filescan/stop", methods=["POST"])
    def api_filescan_stop():
        res = stop_filescan()
        return api_result("/api/filescan/stop", res)
