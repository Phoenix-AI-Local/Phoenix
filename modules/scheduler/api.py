from flask import jsonify, request

from modules.logger import logger


def register_scheduler_api(app, *, scheduler_service):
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
        logger.warning("[scheduler-api] bad request | route=%s error=%s %s", route, error, _ctx_str(ctx))
        return jsonify({"ok": False, "error": error}), 400

    def _api_result(route: str, result: dict, success_code: int = 200, error_code: int = 400):
        ok = bool((result or {}).get("ok"))
        if not ok:
            logger.warning("[scheduler-api] request failed | route=%s error=%s", route, (result or {}).get("error"))
        return jsonify(result), (success_code if ok else error_code)

    @app.route("/api/scheduler/health", methods=["GET"])
    def api_scheduler_health():
        return _api_result("/api/scheduler/health", scheduler_service.health())

    @app.route("/api/scheduler/loop", methods=["GET"])
    def api_scheduler_loop():
        return _api_result("/api/scheduler/loop", {"ok": True, "loop": scheduler_service.loop_status()})

    @app.route("/api/scheduler/loop/start", methods=["POST"])
    def api_scheduler_loop_start():
        data = request.get_json(silent=True) or {}
        actor = (data.get("actor") or "scheduler-ui").strip() or "scheduler-ui"
        return _api_result("/api/scheduler/loop/start", scheduler_service.start_loop(actor=actor))

    @app.route("/api/scheduler/loop/stop", methods=["POST"])
    def api_scheduler_loop_stop():
        data = request.get_json(silent=True) or {}
        actor = (data.get("actor") or "scheduler-ui").strip() or "scheduler-ui"
        return _api_result("/api/scheduler/loop/stop", scheduler_service.stop_loop(actor=actor))

    @app.route("/api/scheduler/schedules", methods=["GET"])
    def api_scheduler_list():
        enabled_raw = (request.args.get("enabled") or "").strip().lower()
        enabled = None
        if enabled_raw in {"true", "1", "yes"}:
            enabled = True
        elif enabled_raw in {"false", "0", "no"}:
            enabled = False
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return _api_bad_request("/api/scheduler/schedules", "limit must be an integer", limit=request.args.get("limit"))
        return _api_result("/api/scheduler/schedules", scheduler_service.list_schedules(enabled=enabled, limit=limit))

    @app.route("/api/scheduler/schedules", methods=["POST"])
    def api_scheduler_create():
        data = request.get_json(force=True) or {}
        return _api_result(
            "/api/scheduler/schedules",
            scheduler_service.create_schedule(
                name=(data.get("name") or "").strip(),
                job_type=(data.get("job_type") or "").strip(),
                module=(data.get("module") or "").strip(),
                cron_or_interval=(data.get("cron_or_interval") or "").strip(),
                payload=data.get("payload") if isinstance(data.get("payload"), dict) else {},
                priority=int(data.get("priority") or 50),
                max_retries=int(data.get("max_retries") or 0),
                enabled=bool(data.get("enabled", True)),
            ),
            success_code=201,
        )

    @app.route("/api/scheduler/schedules/<schedule_id>", methods=["GET"])
    def api_scheduler_get(schedule_id):
        return _api_result("/api/scheduler/schedules/<schedule_id>", scheduler_service.get_schedule(schedule_id), error_code=404)

    @app.route("/api/scheduler/schedules/<schedule_id>/enabled", methods=["POST"])
    def api_scheduler_set_enabled(schedule_id):
        data = request.get_json(force=True) or {}
        enabled = bool(data.get("enabled"))
        return _api_result("/api/scheduler/schedules/<schedule_id>/enabled", scheduler_service.set_schedule_enabled(schedule_id, enabled))

    @app.route("/api/scheduler/schedules/<schedule_id>", methods=["DELETE"])
    def api_scheduler_delete(schedule_id):
        return _api_result("/api/scheduler/schedules/<schedule_id>", scheduler_service.delete_schedule(schedule_id), success_code=200, error_code=404)
