from flask import jsonify, request

from modules.logger import logger


def register_jobs_api(app, *, jobs_service):
    def _ctx_str(data: dict | None) -> str:
        if not data:
            return ""
        parts = []
        for k, v in data.items():
            try:
                parts.append(f"{k}={v!r}")
            except Exception:
                parts.append(f"{k}=<unrepr>")
        return " ".join(parts)

    def _api_bad_request(route: str, error: str, **ctx):
        logger.warning("[jobs-api] bad request | route=%s error=%s %s", route, error, _ctx_str(ctx))
        return jsonify({"ok": False, "error": error}), 400

    def _api_result(route: str, result: dict, success_code: int = 200, error_code: int = 400):
        ok = bool((result or {}).get("ok"))
        if not ok:
            logger.warning("[jobs-api] request failed | route=%s error=%s", route, (result or {}).get("error"))
        return jsonify(result), (success_code if ok else error_code)

    @app.route("/api/jobs/health", methods=["GET"])
    def api_jobs_health():
        return _api_result("/api/jobs/health", jobs_service.health())

    @app.route("/api/jobs/worker", methods=["GET"])
    def api_jobs_worker_status():
        return _api_result("/api/jobs/worker", {"ok": True, "worker": jobs_service.worker_status()})

    @app.route("/api/jobs/worker/start", methods=["POST"])
    def api_jobs_worker_start():
        data = request.get_json(silent=True) or {}
        actor = (data.get("actor") or "jobs-ui").strip() or "jobs-ui"
        return _api_result("/api/jobs/worker/start", jobs_service.start_worker(actor=actor))

    @app.route("/api/jobs/worker/pause", methods=["POST"])
    def api_jobs_worker_pause():
        data = request.get_json(silent=True) or {}
        actor = (data.get("actor") or "jobs-ui").strip() or "jobs-ui"
        return _api_result("/api/jobs/worker/pause", jobs_service.pause_worker(actor=actor))

    @app.route("/api/jobs/worker/resume", methods=["POST"])
    def api_jobs_worker_resume():
        data = request.get_json(silent=True) or {}
        actor = (data.get("actor") or "jobs-ui").strip() or "jobs-ui"
        return _api_result("/api/jobs/worker/resume", jobs_service.resume_worker(actor=actor))

    @app.route("/api/jobs/worker/stop", methods=["POST"])
    def api_jobs_worker_stop():
        data = request.get_json(silent=True) or {}
        actor = (data.get("actor") or "jobs-ui").strip() or "jobs-ui"
        return _api_result("/api/jobs/worker/stop", jobs_service.stop_worker(actor=actor))

    @app.route("/api/jobs", methods=["GET"])
    def api_jobs_list():
        status = (request.args.get("status") or "").strip() or None
        module = (request.args.get("module") or "").strip() or None
        job_type = (request.args.get("job_type") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return _api_bad_request("/api/jobs", "limit must be an integer", limit=request.args.get("limit"))
        return _api_result("/api/jobs", jobs_service.list_jobs(status=status, module=module, job_type=job_type, limit=limit))

    @app.route("/api/jobs", methods=["POST"])
    def api_jobs_create():
        data = request.get_json(force=True) or {}
        job_type = (data.get("job_type") or "").strip()
        module = (data.get("module") or "").strip()
        payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
        try:
            priority = int(data.get("priority") or 50)
        except (TypeError, ValueError):
            return _api_bad_request("/api/jobs", "priority must be an integer", priority=data.get("priority"))
        try:
            max_retries = int(data.get("max_retries") or 0)
        except (TypeError, ValueError):
            return _api_bad_request("/api/jobs", "max_retries must be an integer", max_retries=data.get("max_retries"))
        return _api_result(
            "/api/jobs",
            jobs_service.create_job(
                job_type=job_type,
                module=module,
                payload=payload,
                priority=priority,
                max_retries=max_retries,
            ),
            success_code=201,
        )

    @app.route("/api/jobs/purge", methods=["POST"])
    def api_jobs_purge():
        data = request.get_json(silent=True) or {}
        statuses_raw = data.get("statuses")
        statuses = statuses_raw if isinstance(statuses_raw, list) else None
        try:
            raw_hours = data.get("older_than_hours")
            older_than_hours = 24.0 if raw_hours in {None, ""} else float(raw_hours)
        except (TypeError, ValueError):
            return _api_bad_request("/api/jobs/purge", "older_than_hours must be numeric", older_than_hours=data.get("older_than_hours"))
        try:
            raw_limit = data.get("limit")
            limit = 500 if raw_limit in {None, ""} else int(raw_limit)
        except (TypeError, ValueError):
            return _api_bad_request("/api/jobs/purge", "limit must be an integer", limit=data.get("limit"))
        return _api_result(
            "/api/jobs/purge",
            jobs_service.purge_jobs(statuses=statuses, older_than_hours=older_than_hours, limit=limit),
        )

    @app.route("/api/jobs/claim_next", methods=["POST"])
    def api_jobs_claim_next():
        return _api_result("/api/jobs/claim_next", jobs_service.claim_next_job())

    @app.route("/api/jobs/<job_id>", methods=["GET"])
    def api_jobs_get(job_id):
        return _api_result("/api/jobs/<job_id>", jobs_service.get_job(job_id), success_code=200, error_code=404)

    @app.route("/api/jobs/<job_id>/events", methods=["GET"])
    def api_jobs_events(job_id):
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return _api_bad_request("/api/jobs/<job_id>/events", "limit must be an integer", limit=request.args.get("limit"))
        return _api_result("/api/jobs/<job_id>/events", jobs_service.list_job_events(job_id, limit=limit))

    @app.route("/api/jobs/<job_id>/status", methods=["POST"])
    def api_jobs_set_status(job_id):
        data = request.get_json(force=True) or {}
        status = (data.get("status") or "").strip()
        if not status:
            return _api_bad_request("/api/jobs/<job_id>/status", "status is required")
        progress = data.get("progress")
        if progress not in {None, ""}:
            try:
                progress = float(progress)
            except (TypeError, ValueError):
                return _api_bad_request("/api/jobs/<job_id>/status", "progress must be numeric", progress=data.get("progress"))
        else:
            progress = None
        result_payload = data.get("result") if isinstance(data.get("result"), dict) else None
        last_error = (data.get("last_error") or "").strip() or None
        return _api_result(
            "/api/jobs/<job_id>/status",
            jobs_service.set_job_status(
                job_id=job_id,
                status=status,
                progress=progress,
                result=result_payload,
                last_error=last_error,
            ),
        )

    @app.route("/api/jobs/<job_id>/progress", methods=["POST"])
    def api_jobs_progress(job_id):
        data = request.get_json(force=True) or {}
        try:
            progress = float(data.get("progress"))
        except (TypeError, ValueError):
            return _api_bad_request("/api/jobs/<job_id>/progress", "progress must be numeric", progress=data.get("progress"))
        result_payload = data.get("result") if isinstance(data.get("result"), dict) else None
        return _api_result("/api/jobs/<job_id>/progress", jobs_service.update_job_progress(job_id=job_id, progress=progress, result=result_payload))

    @app.route("/api/jobs/<job_id>/cancel", methods=["POST"])
    def api_jobs_cancel(job_id):
        return _api_result("/api/jobs/<job_id>/cancel", jobs_service.cancel_job(job_id))

    @app.route("/api/jobs/<job_id>/retry", methods=["POST"])
    def api_jobs_retry(job_id):
        return _api_result("/api/jobs/<job_id>/retry", jobs_service.retry_job(job_id))
