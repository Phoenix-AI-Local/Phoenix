from flask import jsonify, request

from modules.logger import logger


def register_agent_api(app, *, agent_service, get_current_model, ollama_url: str):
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
        logger.warning("[agent-api] bad request | route=%s error=%s %s", route, error, _ctx_str(ctx))
        return jsonify({"ok": False, "error": error}), 400

    def _api_result(route: str, result: dict, success_code: int = 200, error_code: int = 400):
        ok = bool((result or {}).get("ok"))
        if not ok:
            logger.warning(
                "[agent-api] request failed | route=%s error=%s %s",
                route,
                (result or {}).get("error"),
                _ctx_str({"status": (result or {}).get("status")}),
            )
        return jsonify(result), (success_code if ok else error_code)

    @app.route("/api/agent/tasks", methods=["POST"])
    def api_agent_create_task():
        data = request.get_json(force=True) or {}
        goal = (data.get("goal") or "").strip()
        file_path = (data.get("file_path") or "").strip()
        find_text = data.get("find_text")
        replace_text = data.get("replace_text")
        expected_count = data.get("expected_count")
        note = data.get("note") or ""
        verify_root = (data.get("verify_root") or ".").strip() or "."
        created_by = (data.get("created_by") or "api").strip()

        if not file_path:
            return _api_bad_request("/api/agent/tasks", "file_path is required")
        if find_text is None or replace_text is None:
            return _api_bad_request("/api/agent/tasks", "find_text and replace_text are required")
        if expected_count is not None:
            try:
                expected_count = int(expected_count)
            except (TypeError, ValueError):
                return _api_bad_request("/api/agent/tasks", "expected_count must be an integer", expected_count=data.get("expected_count"))

        simulation_command = (data.get("simulation_command") or "").strip()
        auto_fix_limit = int(data.get("auto_fix_limit") or 3)

        result = agent_service.create_task(
            goal=goal,
            file_path=file_path,
            find_text=str(find_text),
            replace_text=str(replace_text),
            expected_count=expected_count,
            note=str(note),
            verify_root=verify_root,
            created_by=created_by,
            simulation_command=simulation_command,
            auto_fix_limit=auto_fix_limit,
        )
        return _api_result("/api/agent/tasks", result)

    @app.route("/api/agent/tasks", methods=["GET"])
    def api_agent_list_tasks():
        status = (request.args.get("status") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/tasks", "limit must be an integer", limit=request.args.get("limit"))
        result = agent_service.list_tasks(status=status, limit=limit)
        return _api_result("/api/agent/tasks", result)

    @app.route("/api/agent/plan_goal", methods=["POST"])
    def api_agent_plan_goal():
        data = request.get_json(force=True) or {}
        goal = (data.get("goal") or "").strip()
        try:
            limit = int(data.get("limit") or 8)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/plan_goal", "limit must be an integer", limit=data.get("limit"))

        if not goal:
            return _api_bad_request("/api/agent/plan_goal", "goal is required")

        result = agent_service.plan_goal(goal=goal, limit=limit)
        return _api_result("/api/agent/plan_goal", result)

    @app.route("/api/agent/tasks/from_goal_plan", methods=["POST"])
    def api_agent_tasks_from_goal_plan():
        data = request.get_json(force=True) or {}
        goal = (data.get("goal") or "").strip()
        created_by = (data.get("created_by") or "api").strip()
        try:
            limit = int(data.get("limit") or 3)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/tasks/from_goal_plan", "limit must be an integer", limit=data.get("limit"))

        if not goal:
            return _api_bad_request("/api/agent/tasks/from_goal_plan", "goal is required")

        result = agent_service.create_tasks_from_goal_plan(
            goal=goal,
            limit=limit,
            created_by=created_by,
        )
        return _api_result("/api/agent/tasks/from_goal_plan", result)

    @app.route("/api/agent/tasks/from_proposal", methods=["POST"])
    def api_agent_create_task_from_proposal():
        data = request.get_json(force=True) or {}
        proposal_id = (data.get("proposal_id") or "").strip()
        created_by = (data.get("created_by") or "api").strip()
        verify_root = (data.get("verify_root") or ".").strip() or "."
        approval_token = (data.get("approval_token") or "").strip() or None

        if not proposal_id:
            return _api_bad_request("/api/agent/tasks/from_proposal", "proposal_id is required")

        result = agent_service.create_task_from_proposal(
            proposal_id=proposal_id,
            created_by=created_by,
            verify_root=verify_root,
            approval_token=approval_token,
        )
        return _api_result("/api/agent/tasks/from_proposal", result)

    @app.route("/api/agent/tasks/<task_id>", methods=["GET"])
    def api_agent_get_task(task_id):
        result = agent_service.get_task(task_id=task_id)
        return _api_result("/api/agent/tasks/<task_id>", result, success_code=200, error_code=404)

    @app.route("/api/agent/tasks/<task_id>/approve", methods=["POST"])
    def api_agent_approve_task(task_id):
        data = request.get_json(force=True) or {}
        approved_by = (data.get("approved_by") or "user").strip()
        result = agent_service.approve_task(task_id=task_id, approved_by=approved_by)
        return _api_result("/api/agent/tasks/<task_id>/approve", result)

    @app.route("/api/agent/tasks/<task_id>/apply", methods=["POST"])
    def api_agent_apply_task(task_id):
        data = request.get_json(force=True) or {}
        applied_by = (data.get("applied_by") or "system").strip()
        result = agent_service.apply_task(task_id=task_id, applied_by=applied_by)
        return _api_result("/api/agent/tasks/<task_id>/apply", result)

    @app.route("/api/agent/tasks/<task_id>/verify_root", methods=["POST"])
    def api_agent_update_verify_root(task_id):
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        verify_root = (data.get("verify_root") or "").strip()
        if not verify_root:
            return _api_bad_request("/api/agent/tasks/<task_id>/verify_root", "verify_root is required")
        result = agent_service.set_task_verify_root(task_id=task_id, verify_root=verify_root, actor=actor)
        return _api_result("/api/agent/tasks/<task_id>/verify_root", result)

    @app.route("/api/agent/tasks/<task_id>/autodraft", methods=["POST"])
    def api_agent_autodraft_task(task_id):
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip()
        model = (data.get("model") or "").strip()
        run_async = bool(data.get("async", True))
        try:
            if run_async:
                result = agent_service.start_autodraft_task_async(
                    task_id=task_id,
                    model=model,
                    ollama_url=ollama_url,
                    actor=actor,
                )
            else:
                result = agent_service.autodraft_task(
                    task_id=task_id,
                    model=model,
                    ollama_url=ollama_url,
                    actor=actor,
                )
        except Exception as exc:
            logger.error(
                "[agent-api] autodraft exception | task_id=%s actor=%s model=%s async=%s error=%s",
                task_id,
                actor,
                model,
                run_async,
                exc,
                exc_info=True,
            )
            return jsonify({"ok": False, "error": f"autodraft exception: {exc}"}), 500

        if not result.get("ok"):
            logger.warning(
                "[agent-api] autodraft failed | task_id=%s actor=%s model=%s async=%s error=%s",
                task_id,
                actor,
                model,
                run_async,
                result.get("error"),
            )
        return _api_result("/api/agent/tasks/<task_id>/autodraft", result)

    @app.route("/api/agent/tasks/<task_id>/events", methods=["GET"])
    def api_agent_task_events(task_id):
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/tasks/<task_id>/events", "limit must be an integer", limit=request.args.get("limit"))
        result = agent_service.list_events(task_id=task_id, limit=limit)
        return _api_result("/api/agent/tasks/<task_id>/events", result)

    @app.route("/api/agent/backups", methods=["GET"])
    def api_agent_backups():
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/backups", "limit must be an integer", limit=request.args.get("limit"))
        result = agent_service.list_project_backups(limit=limit)
        return _api_result("/api/agent/backups", result)

    @app.route("/api/agent/backup_restore/incidents", methods=["GET"])
    def api_agent_backup_restore_incidents():
        try:
            limit = int(request.args.get("limit") or 20)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/backup_restore/incidents", "limit must be an integer", limit=request.args.get("limit"))
        result = agent_service.list_backup_restore_incidents(limit=limit)
        return _api_result("/api/agent/backup_restore/incidents", result)

    @app.route("/api/agent/backup_restore/incidents/<int:incident_id>/status", methods=["POST"])
    def api_agent_backup_restore_incident_status(incident_id: int):
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        status = (data.get("status") or "").strip().lower()
        if not status:
            return _api_bad_request(
                "/api/agent/backup_restore/incidents/<incident_id>/status",
                "status is required",
            )
        result = agent_service.set_backup_restore_incident_status(
            incident_id,
            status=status,
            actor=actor,
        )
        return _api_result("/api/agent/backup_restore/incidents/<incident_id>/status", result)

    @app.route("/api/agent/backup_restore/report", methods=["POST"])
    def api_agent_backup_restore_report():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        backup_path = (data.get("backup_path") or "").strip()
        reason = (data.get("reason") or "").strip()
        notes = (data.get("notes") or "").strip()
        auto_enqueue = bool(data.get("auto_enqueue", True))
        model = (data.get("model") or "").strip()
        if not backup_path:
            return _api_bad_request("/api/agent/backup_restore/report", "backup_path is required")
        if not reason:
            return _api_bad_request("/api/agent/backup_restore/report", "reason is required")
        result = agent_service.report_backup_restored(
            backup_path=backup_path,
            reason=reason,
            actor=actor,
            notes=notes,
            auto_enqueue=auto_enqueue,
            model=model,
            ollama_url=ollama_url,
        )
        return _api_result("/api/agent/backup_restore/report", result)

    @app.route("/api/agent/backup_restore/execute", methods=["POST"])
    def api_agent_backup_restore_execute():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        backup_path = (data.get("backup_path") or "").strip()
        reason = (data.get("reason") or "").strip()
        notes = (data.get("notes") or "").strip()
        auto_enqueue = bool(data.get("auto_enqueue", True))
        model = (data.get("model") or "").strip()
        if not backup_path:
            return _api_bad_request("/api/agent/backup_restore/execute", "backup_path is required")
        if not reason:
            return _api_bad_request("/api/agent/backup_restore/execute", "reason is required")
        result = agent_service.execute_backup_restore(
            backup_path=backup_path,
            reason=reason,
            actor=actor,
            notes=notes,
            auto_enqueue=auto_enqueue,
            model=model,
            ollama_url=ollama_url,
        )
        return _api_result("/api/agent/backup_restore/execute", result)

    @app.route("/api/agent/pipeline/run", methods=["POST"])
    def api_agent_pipeline_run():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        phase = (data.get("phase") or "ship").strip().lower() or "ship"
        model = (data.get("model") or "").strip()
        task_id = (data.get("task_id") or "").strip()
        goal = (data.get("goal") or "").strip()

        if phase not in {"draft", "ship"}:
            return _api_bad_request("/api/agent/pipeline/run", "phase must be 'draft' or 'ship'", phase=phase)

        if task_id:
            result = agent_service.run_task_pipeline(
                task_id=task_id,
                model=model,
                ollama_url=ollama_url,
                actor=actor,
                phase=phase,
            )
            return _api_result("/api/agent/pipeline/run", result)

        if goal:
            result = agent_service.run_goal_pipeline(
                goal=goal,
                model=model,
                ollama_url=ollama_url,
                actor=actor,
                phase=phase,
            )
            return _api_result("/api/agent/pipeline/run", result)

        return _api_bad_request("/api/agent/pipeline/run", "task_id or goal is required")

    @app.route("/api/agent/queue/enqueue", methods=["POST"])
    def api_agent_queue_enqueue():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        phase = (data.get("phase") or "ship").strip().lower() or "ship"
        try:
            max_attempts = int(data.get("max_attempts") or 2)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/queue/enqueue", "max_attempts must be an integer", max_attempts=data.get("max_attempts"))

        goals = data.get("goals")
        if isinstance(goals, str):
            goals = [goals]
        if not isinstance(goals, list):
            return _api_bad_request("/api/agent/queue/enqueue", "goals must be a list or string")

        result = agent_service.enqueue_goal_queue(
            goals=[str(x or "").strip() for x in goals],
            phase=phase,
            max_attempts=max_attempts,
            created_by=actor,
        )
        return _api_result("/api/agent/queue/enqueue", result)

    @app.route("/api/agent/queue/items", methods=["GET"])
    def api_agent_queue_items():
        status = (request.args.get("status") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/queue/items", "limit must be an integer", limit=request.args.get("limit"))
        result = agent_service.list_goal_queue(status=status, limit=limit)
        return _api_result("/api/agent/queue/items", result)

    @app.route("/api/agent/queue/status", methods=["GET"])
    def api_agent_queue_status():
        result = agent_service.get_goal_queue_status()
        return _api_result("/api/agent/queue/status", result)

    @app.route("/api/agent/queue/start", methods=["POST"])
    def api_agent_queue_start():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        model = (data.get("model") or "").strip()
        result = agent_service.start_goal_queue(
            model=model,
            ollama_url=ollama_url,
            actor=actor,
        )
        return _api_result("/api/agent/queue/start", result)

    @app.route("/api/agent/queue/stop", methods=["POST"])
    def api_agent_queue_stop():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        result = agent_service.stop_goal_queue(actor=actor)
        return _api_result("/api/agent/queue/stop", result)

    @app.route("/api/agent/queue/retry/<queue_id>", methods=["POST"])
    def api_agent_queue_retry(queue_id):
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        result = agent_service.retry_goal_queue_item(queue_id=queue_id, actor=actor)
        return _api_result("/api/agent/queue/retry/<queue_id>", result)

    @app.route("/api/agent/queue/clear", methods=["POST"])
    def api_agent_queue_clear():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        result = agent_service.clear_goal_queue(actor=actor)
        return _api_result("/api/agent/queue/clear", result)

    @app.route("/api/agent/queue/purge", methods=["POST"])
    def api_agent_queue_purge():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        include_queued = bool(data.get("include_queued"))
        purge_all = bool(data.get("purge_all"))
        result = agent_service.purge_goal_queue(actor=actor, include_queued=include_queued, purge_all=purge_all)
        return _api_result("/api/agent/queue/purge", result)

    @app.route("/api/agent/tasks/purge_stale", methods=["POST"])
    def api_agent_tasks_purge_stale():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        statuses = data.get("statuses") or ["planned", "waiting_approval", "failed"]
        if isinstance(statuses, str):
            statuses = [x.strip() for x in statuses.split(",") if x.strip()]
        prefixes = data.get("created_by_prefixes") or ["dashboard", "dashboard-simple", "codex"]
        if isinstance(prefixes, str):
            prefixes = [x.strip() for x in prefixes.split(",") if x.strip()]
        try:
            raw_hours = data.get("older_than_hours")
            older_than_hours = int(1 if raw_hours is None else raw_hours)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/tasks/purge_stale", "older_than_hours must be an integer")
        result = agent_service.purge_stale_tasks(
            actor=actor,
            statuses=statuses,
            created_by_prefixes=prefixes,
            older_than_hours=older_than_hours,
        )
        return _api_result("/api/agent/tasks/purge_stale", result)

    @app.route("/api/agent/queue/recover", methods=["POST"])
    def api_agent_queue_recover():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        result = agent_service.recover_goal_queue_stale_running(actor=actor)
        return _api_result("/api/agent/queue/recover", result)

    @app.route("/api/agent/self_improve/suggestions", methods=["GET"])
    def api_agent_self_improve_suggestions():
        try:
            limit = int(request.args.get("limit") or 8)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/self_improve/suggestions", "limit must be an integer", limit=request.args.get("limit"))
        try:
            min_priority = float(request.args.get("min_priority") or 0)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/self_improve/suggestions", "min_priority must be numeric", min_priority=request.args.get("min_priority"))
        kinds_raw = (request.args.get("kinds") or "").strip()
        kinds = [x.strip() for x in kinds_raw.split(",") if x.strip()]
        result = agent_service.get_self_improvement_suggestions(limit=limit, kinds=kinds, min_priority=min_priority)
        return _api_result("/api/agent/self_improve/suggestions", result)

    @app.route("/api/agent/self_improve/regression_summary", methods=["GET"])
    def api_agent_self_improve_regression_summary():
        try:
            limit = int(request.args.get("limit") or 120)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/self_improve/regression_summary", "limit must be an integer", limit=request.args.get("limit"))
        result = agent_service.get_self_improvement_regression_summary(limit=limit)
        return _api_result("/api/agent/self_improve/regression_summary", result)

    @app.route("/api/agent/self_improve/enqueue", methods=["POST"])
    def api_agent_self_improve_enqueue():
        data = request.get_json(force=True) or {}
        actor = (data.get("actor") or "dashboard").strip() or "dashboard"
        try:
            limit = int(data.get("limit") or 3)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/self_improve/enqueue", "limit must be an integer", limit=data.get("limit"))
        try:
            min_priority = float(data.get("min_priority") or 85)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/self_improve/enqueue", "min_priority must be numeric", min_priority=data.get("min_priority"))
        try:
            min_confidence = float(data.get("min_confidence") or 0.75)
        except (TypeError, ValueError):
            return _api_bad_request("/api/agent/self_improve/enqueue", "min_confidence must be numeric", min_confidence=data.get("min_confidence"))
        start_queue = bool(data.get("start_queue"))
        manual_confirm = bool(data.get("manual_confirm"))
        model = (data.get("model") or "").strip()
        kinds = data.get("kinds") or []
        if isinstance(kinds, str):
            kinds = [x.strip() for x in kinds.split(",") if x.strip()]
        result = agent_service.enqueue_self_improvement_suggestions(
            limit=limit,
            actor=actor,
            start_queue=start_queue,
            manual_confirm=manual_confirm,
            model=model,
            ollama_url=ollama_url,
            kinds=kinds,
            min_priority=min_priority,
            min_confidence=min_confidence,
        )
        return _api_result("/api/agent/self_improve/enqueue", result)

    @app.route("/api/agent/dispatch", methods=["POST"])
    def api_agent_dispatch():
        data = request.get_json(force=True) or {}
        prompt = (data.get("prompt") or "").strip()
        if not prompt:
            return _api_bad_request("/api/agent/dispatch", "prompt is required")
        context = data.get("context") or {}
        import importlib
        import modules.agent.decision_engine as de
        de = importlib.reload(de)
        res = de.dispatch_request(prompt, context=context)
        return _api_result("/api/agent/dispatch", res)

    @app.route("/api/agent/roles", methods=["GET"])
    def api_agent_roles():
        import importlib
        import modules.agent.decision_engine as de
        de = importlib.reload(de)
        return _api_result("/api/agent/roles", {"ok": True, "roles": de.AGENT_ROLES, "count": len(de.AGENT_ROLES)})

    @app.route("/api/agent/factory/create", methods=["POST"])
    def api_agent_factory_create():
        data = request.get_json(force=True) or {}
        name = (data.get("name") or "").strip()
        role = (data.get("role") or "").strip()
        system_prompt = (data.get("system_prompt") or "").strip()
        if not name or not role or not system_prompt:
            return _api_bad_request("/api/agent/factory/create", "name, role, and system_prompt are required")
        capabilities = data.get("capabilities") or []
        allowed_tools = data.get("allowed_tools") or []
        from . import agent_factory
        res = agent_factory.create_agent_definition(
            name=name,
            role=role,
            system_prompt=system_prompt,
            capabilities=capabilities,
            allowed_tools=allowed_tools,
        )
        return _api_result("/api/agent/factory/create", res)

    @app.route("/api/agent/factory/list", methods=["GET"])
    def api_agent_factory_list():
        status = request.args.get("status")
        from . import agent_factory
        res = agent_factory.list_dynamic_agents(status=status)
        return _api_result("/api/agent/factory/list", res)

    @app.route("/api/agent/factory/evaluate", methods=["POST"])
    def api_agent_factory_evaluate():
        data = request.get_json(force=True) or {}
        agent_id = (data.get("agent_id") or "").strip()
        if not agent_id:
            return _api_bad_request("/api/agent/factory/evaluate", "agent_id is required")
        from . import sandbox_testbed
        res = sandbox_testbed.evaluate_agent_in_sandbox(agent_id=agent_id)
        return _api_result("/api/agent/factory/evaluate", res)

    @app.route("/api/agent/plan_dag", methods=["POST"])
    def api_agent_plan_dag():
        data = request.get_json(force=True) or {}
        goal = (data.get("goal") or "").strip()
        correlation_id = data.get("correlation_id")
        if not goal:
            return _api_bad_request("/api/agent/plan_dag", "goal is required")
        from . import planning
        res = planning.generate_dag_task_graph(goal=goal, correlation_id=correlation_id)
        return _api_result("/api/agent/plan_dag", res)

    @app.route("/api/agent/security_check", methods=["POST"])
    def api_agent_security_check():
        data = request.get_json(force=True) or {}
        role = (data.get("agent_role") or "coding_agent").strip()
        capability_id = (data.get("capability_id") or "").strip()
        correlation_id = data.get("correlation_id")
        if not capability_id:
            return _api_bad_request("/api/agent/security_check", "capability_id is required")
        from . import security_agent
        res = security_agent.evaluate_task_security(agent_role=role, capability_id=capability_id, correlation_id=correlation_id)
        return _api_result("/api/agent/security_check", res)

    @app.route("/api/agent/observer_check", methods=["GET"])
    def api_agent_observer_check():
        from . import observer_agent
        res = observer_agent.inspect_system_telemetry()
        return _api_result("/api/agent/observer_check", res)

    @app.route("/api/agent/evaluate_impact", methods=["POST"])
    def api_agent_evaluate_impact():
        data = request.get_json(force=True) or {}
        did = (data.get("decision_id") or "").strip()
        pre = data.get("pre_duration_ms")
        post = data.get("post_duration_ms")
        correlation_id = data.get("correlation_id")
        if not did or pre is None or post is None:
            return _api_bad_request("/api/agent/evaluate_impact", "decision_id, pre_duration_ms, and post_duration_ms are required")
        from . import evaluation_agent
        res = evaluation_agent.evaluate_decision_impact(
            decision_id=did,
            pre_duration_ms=pre,
            post_duration_ms=post,
            correlation_id=correlation_id
        )
        return _api_result("/api/agent/evaluate_impact", res)

    @app.route("/api/agent/orchestrate", methods=["POST"])
    def api_agent_orchestrate():
        data = request.get_json(force=True) or {}
        prompt = (data.get("prompt") or "").strip()
        capability_id = (data.get("capability_id") or "python_refactoring").strip()
        correlation_id = data.get("correlation_id")
        if not prompt:
            return _api_bad_request("/api/agent/orchestrate", "prompt is required")
        from . import orchestrator
        res = orchestrator.run_collective_orchestration(
            prompt=prompt,
            target_capability=capability_id,
            correlation_id=correlation_id
        )
        return _api_result("/api/agent/orchestrate", res)

    @app.route("/api/agent/improvement/propose", methods=["POST"])
    def api_agent_improvement_propose():
        data = request.get_json(force=True) or {}
        target = (data.get("target_module") or "").strip()
        text = (data.get("proposal_text") or "").strip()
        code = data.get("proposal_code") or ""
        source = (data.get("source_agent") or "observer_agent").strip()
        if not target or not text:
            return _api_bad_request("/api/agent/improvement/propose", "target_module and proposal_text are required")
        from . import self_improvement
        res = self_improvement.create_improvement_proposal(
            source_agent=source,
            target_module=target,
            proposal_text=text,
            proposal_code=code,
            correlation_id=data.get("correlation_id")
        )
        return _api_result("/api/agent/improvement/propose", res)

    @app.route("/api/agent/improvement/list", methods=["GET"])
    def api_agent_improvement_list():
        from . import self_improvement
        res = self_improvement.list_proposals()
        return _api_result("/api/agent/improvement/list", res)

    @app.route("/api/agent/improvement/simulate", methods=["POST"])
    def api_agent_improvement_simulate():
        data = request.get_json(force=True) or {}
        pid = (data.get("proposal_id") or "").strip()
        if not pid:
            return _api_bad_request("/api/agent/improvement/simulate", "proposal_id is required")
        from . import self_improvement
        res = self_improvement.simulate_and_evaluate_proposal(proposal_id=pid)
        return _api_result("/api/agent/improvement/simulate", res)

    @app.route("/api/agent/critic/review", methods=["POST"])
    def api_agent_critic_review():
        data = request.get_json(force=True) or {}
        pid = (data.get("proposal_id") or "").strip()
        target = (data.get("target_module") or "").strip()
        text = (data.get("proposal_text") or "").strip()
        code = data.get("proposal_code") or ""
        if not target or not text:
            return _api_bad_request("/api/agent/critic/review", "target_module and proposal_text are required")
        from . import critic_agent
        res = critic_agent.evaluate_proposal_quality(
            proposal_id=pid,
            target_module=target,
            proposal_text=text,
            proposal_code=code,
            correlation_id=data.get("correlation_id")
        )
        return _api_result("/api/agent/critic/review", res)

    @app.route("/api/agent/approval/submit", methods=["POST"])
    def api_agent_approval_submit():
        data = request.get_json(force=True) or {}
        pid = (data.get("proposal_id") or "").strip()
        if not pid:
            return _api_bad_request("/api/agent/approval/submit", "proposal_id is required")
        from . import approval_controller
        res = approval_controller.submit_for_approval(proposal_id=pid, correlation_id=data.get("correlation_id"))
        return _api_result("/api/agent/approval/submit", res)

    @app.route("/api/agent/approval/authorize", methods=["POST"])
    def api_agent_approval_authorize():
        data = request.get_json(force=True) or {}
        pid = (data.get("proposal_id") or "").strip()
        approved_by_human = bool(data.get("approved_by_human"))
        caller = (data.get("caller_agent") or "coder_agent").strip()
        if not pid:
            return _api_bad_request("/api/agent/approval/authorize", "proposal_id is required")
        from . import approval_controller
        res = approval_controller.authorize_change_apply(
            proposal_id=pid,
            approved_by_human=approved_by_human,
            caller_agent=caller,
            correlation_id=data.get("correlation_id")
        )
        return _api_result("/api/agent/approval/authorize", res)

    @app.route("/api/agent/virtual_apply/execute", methods=["POST"])
    def api_agent_virtual_apply_execute():
        data = request.get_json(force=True) or {}
        pid = (data.get("proposal_id") or "").strip()
        approved_targets = data.get("approved_targets") or []
        actual_targets = data.get("actual_targets") or []
        appr_ts = data.get("approval_timestamp")
        sim_fail = bool(data.get("simulate_failure"))
        if not pid or not approved_targets or not actual_targets:
            return _api_bad_request("/api/agent/virtual_apply/execute", "proposal_id, approved_targets, and actual_targets are required")
        from . import virtual_apply
        res = virtual_apply.execute_virtual_apply(
            proposal_id=pid,
            approved_targets=approved_targets,
            actual_targets=actual_targets,
            approval_timestamp=appr_ts,
            simulate_failure=sim_fail,
            correlation_id=data.get("correlation_id")
        )
        return _api_result("/api/agent/virtual_apply/execute", res)








