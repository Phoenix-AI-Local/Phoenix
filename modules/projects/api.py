from flask import jsonify, request


def register_projects_api(app, *, projects_service):
    def _api_result(result: dict, success_code: int = 200, error_code: int = 400):
        return jsonify(result), (success_code if result.get("ok") else error_code)

    @app.route("/api/projects/health", methods=["GET"])
    def api_projects_health():
        return _api_result(projects_service.health())

    @app.route("/api/projects", methods=["GET"])
    def api_projects_list():
        return _api_result(projects_service.list_projects(limit=int(request.args.get("limit") or 100)))

    @app.route("/api/projects", methods=["POST"])
    def api_projects_create():
        data = request.get_json(force=True) or {}
        return _api_result(
            projects_service.create_project(
                name=(data.get("name") or "").strip(),
                root_path=(data.get("root_path") or "").strip(),
                verify_root=(data.get("verify_root") or "").strip(),
                preferred_language=(data.get("preferred_language") or "").strip(),
                model_strategy=(data.get("model_strategy") or "").strip(),
                scheduler_enabled=bool(data.get("scheduler_enabled")),
                integrations=data.get("integrations") if isinstance(data.get("integrations"), dict) else {},
                payload=data.get("payload") if isinstance(data.get("payload"), dict) else {},
            ),
            success_code=201,
        )

    @app.route("/api/projects/<project_id>", methods=["GET"])
    def api_projects_get(project_id):
        return _api_result(projects_service.get_project(project_id), error_code=404)

    @app.route("/api/projects/<project_id>", methods=["POST"])
    def api_projects_update(project_id):
        data = request.get_json(force=True) or {}
        return _api_result(
            projects_service.update_project(
                project_id,
                name=(data.get("name") or "").strip(),
                root_path=(data.get("root_path") or "").strip(),
                verify_root=(data.get("verify_root") or "").strip(),
                preferred_language=(data.get("preferred_language") or "").strip(),
                model_strategy=(data.get("model_strategy") or "").strip(),
                scheduler_enabled=bool(data.get("scheduler_enabled")),
                integrations=data.get("integrations") if isinstance(data.get("integrations"), dict) else {},
                payload=data.get("payload") if isinstance(data.get("payload"), dict) else {},
            )
        )

    @app.route("/api/projects/<project_id>/context", methods=["GET"])
    def api_projects_context(project_id):
        return _api_result(projects_service.project_context(project_id), error_code=404)

    @app.route("/api/projects/<project_id>/schedule_templates", methods=["GET"])
    def api_projects_schedule_templates(project_id):
        return _api_result(projects_service.schedule_templates(project_id), error_code=404)

    @app.route("/api/projects/<project_id>/schedules", methods=["POST"])
    def api_projects_schedule_create(project_id):
        data = request.get_json(force=True) or {}
        try:
            priority = 50 if data.get("priority") in {None, ""} else int(data.get("priority"))
        except (TypeError, ValueError):
            return _api_result({"ok": False, "error": "priority must be an integer"})
        try:
            max_retries = 0 if data.get("max_retries") in {None, ""} else int(data.get("max_retries"))
        except (TypeError, ValueError):
            return _api_result({"ok": False, "error": "max_retries must be an integer"})
        return _api_result(
            projects_service.create_project_schedule(
                project_id=project_id,
                name=(data.get("name") or "").strip(),
                cron_or_interval=(data.get("cron_or_interval") or "").strip(),
                job_type=(data.get("job_type") or "").strip(),
                module=(data.get("module") or "").strip(),
                priority=priority,
                max_retries=max_retries,
                enabled=bool(True if data.get("enabled") is None else data.get("enabled")),
                payload=data.get("payload") if isinstance(data.get("payload"), dict) else {},
            ),
            success_code=201,
        )
