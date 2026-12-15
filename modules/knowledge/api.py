from flask import jsonify, request

from modules.logger import logger


def register_knowledge_api(app, *, knowledge_service):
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
        logger.warning("[knowledge-api] bad request | route=%s error=%s %s", route, error, _ctx_str(ctx))
        return jsonify({"ok": False, "error": error}), 400

    def _api_result(route: str, result: dict, success_code: int = 200, error_code: int = 400):
        ok = bool((result or {}).get("ok"))
        if not ok:
            logger.warning("[knowledge-api] request failed | route=%s error=%s", route, (result or {}).get("error"))
        return jsonify(result), (success_code if ok else error_code)

    @app.route("/api/knowledge/items", methods=["GET"])
    def api_knowledge_list_items():
        category = (request.args.get("category") or "").strip() or None
        language = (request.args.get("language") or "").strip() or None
        search = (request.args.get("search") or request.args.get("q") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            limit = 50
        result = knowledge_service.list_items(category=category, language=language, search=search, limit=limit)
        return _api_result("/api/knowledge/items", result)

    @app.route("/api/knowledge/items", methods=["POST"])
    def api_knowledge_save_item():
        data = request.get_json(force=True) or {}
        title = (data.get("title") or "").strip()
        content = (data.get("content") or "").strip()
        category = (data.get("category") or "external_doc").strip().lower()
        language = (data.get("language") or "python").strip().lower()
        topic = (data.get("topic") or "programming").strip()
        tags = (data.get("tags") or "").strip() or None
        source = (data.get("source") or "manual").strip()
        source_url = (data.get("source_url") or "").strip() or None
        verified_pass = 1 if bool(data.get("verified_pass")) else 0

        if not title or not content:
            return _api_bad_request("/api/knowledge/items", "title and content are required")

        result = knowledge_service.save_item(
            title=title,
            content=content,
            category=category,
            language=language,
            topic=topic,
            tags=tags,
            source=source,
            source_url=source_url,
            verified_pass=verified_pass,
        )
        return _api_result("/api/knowledge/items", result)

    @app.route("/api/knowledge/items/<int:item_id>", methods=["DELETE"])
    def api_knowledge_delete_item(item_id: int):
        result = knowledge_service.delete_item(item_id=item_id)
        return _api_result(f"/api/knowledge/items/{item_id}", result)

    @app.route("/api/knowledge/programming/add", methods=["POST"])
    def api_knowledge_programming_add():
        data = request.get_json(force=True) or {}
        topic = (data.get("topic") or "programming").strip() or "programming"
        title = (data.get("title") or "").strip()
        content = (data.get("content") or "").strip()
        tags = (data.get("tags") or "").strip() or None
        source = (data.get("source") or "manual").strip() or "manual"
        source_url = (data.get("source_url") or "").strip() or None
        quality = data.get("quality", 0.5)

        result = knowledge_service.add_programming_knowledge(
            topic=topic,
            title=title,
            content=content,
            tags=tags,
            source=source,
            source_url=source_url,
            quality=quality,
        )
        return _api_result("/api/knowledge/programming/add", result)

    @app.route("/api/knowledge/programming/search", methods=["GET"])
    def api_knowledge_programming_search():
        q = (request.args.get("q") or "").strip()
        topic = (request.args.get("topic") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/search", "limit must be an integer", limit=request.args.get("limit"))

        result = knowledge_service.search_programming_knowledge(query=q, topic=topic, limit=limit)
        return _api_result("/api/knowledge/programming/search", result)

    @app.route("/api/knowledge/programming/ingest_websearch", methods=["POST"])
    def api_knowledge_programming_ingest_websearch():
        data = request.get_json(force=True) or {}
        query = (data.get("query") or "").strip()
        topic = (data.get("topic") or "programming").strip() or "programming"
        try:
            limit = int(data.get("limit") or 5)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/ingest_websearch", "limit must be an integer", limit=data.get("limit"))

        if not query:
            return _api_bad_request("/api/knowledge/programming/ingest_websearch", "query is required")

        result = knowledge_service.ingest_programming_knowledge_from_websearch(
            query=query,
            topic=topic,
            limit=limit,
        )
        return _api_result("/api/knowledge/programming/ingest_websearch", result)

    @app.route("/api/knowledge/programming/bootstrap_run", methods=["POST"])
    def api_knowledge_programming_bootstrap_run():
        data = request.get_json(force=True) or {}
        topic = (data.get("topic") or "programming").strip() or "programming"
        language = (data.get("language") or "python").strip() or "python"
        docs_only = bool(data.get("docs_only") or False)
        include_community = bool(data.get("include_community") or False)
        queries = data.get("queries")
        if queries is not None and not isinstance(queries, list):
            return _api_bad_request("/api/knowledge/programming/bootstrap_run", "queries must be a list of strings")
        try:
            per_query_limit = int(data.get("per_query_limit") or 5)
            max_items = int(data.get("max_items") or 30)
            refresh_after_days = int(data.get("refresh_after_days") or 30)
        except (TypeError, ValueError):
            return _api_bad_request(
                "/api/knowledge/programming/bootstrap_run",
                "per_query_limit, max_items and refresh_after_days must be integers",
            )

        result = knowledge_service.bootstrap_programming_knowledge(
            topic=topic,
            language=language,
            docs_only=docs_only,
            include_community=include_community,
            queries=queries,
            per_query_limit=per_query_limit,
            max_items=max_items,
            refresh_after_days=refresh_after_days,
        )
        if not result.get("ok"):
            logger.warning(
                "[knowledge-api] bootstrap failed | topic=%s language=%s docs_only=%s include_community=%s error=%s",
                topic,
                language,
                docs_only,
                include_community,
                result.get("error"),
            )
        elif (result.get("errors") or []):
            logger.warning(
                "[knowledge-api] bootstrap completed with query errors | topic=%s language=%s docs_only=%s include_community=%s query_errors=%s",
                topic,
                language,
                docs_only,
                include_community,
                len(result.get("errors") or []),
            )
        return _api_result("/api/knowledge/programming/bootstrap_run", result)

    @app.route("/api/knowledge/programming/recent", methods=["GET"])
    def api_knowledge_programming_recent():
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/recent", "limit must be an integer", limit=request.args.get("limit"))
        result = knowledge_service.list_recent_programming_knowledge(limit=limit)
        return _api_result("/api/knowledge/programming/recent", result)

    @app.route("/api/knowledge/programming/mark_used", methods=["POST"])
    def api_knowledge_programming_mark_used():
        data = request.get_json(force=True) or {}
        try:
            item_id = int(data.get("id"))
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/mark_used", "id must be an integer", id=data.get("id"))
        result = knowledge_service.mark_programming_knowledge_used(item_id=item_id)
        return _api_result("/api/knowledge/programming/mark_used", result)

    @app.route("/api/knowledge/programming/normalize_urls", methods=["POST"])
    def api_knowledge_programming_normalize_urls():
        data = request.get_json(force=True) or {}
        try:
            limit = int(data.get("limit") or 2000)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/normalize_urls", "limit must be an integer", limit=data.get("limit"))
        result = knowledge_service.normalize_programming_source_urls(limit=limit)
        return _api_result("/api/knowledge/programming/normalize_urls", result)

    @app.route("/api/knowledge/programming/insights", methods=["GET"])
    def api_knowledge_programming_insights():
        try:
            limit = int(request.args.get("limit") or 5)
            event_limit = int(request.args.get("event_limit") or 200)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/insights", "limit and event_limit must be integers")
        result = knowledge_service.get_programming_learning_insights(limit=limit, event_limit=event_limit)
        return _api_result("/api/knowledge/programming/insights", result)

    @app.route("/api/knowledge/programming/init_all_docs", methods=["POST"])
    def api_knowledge_programming_init_all_docs():
        data = request.get_json(force=True) or {}
        try:
            refresh_after_days = int(data.get("refresh_after_days") or 365)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/init_all_docs", "refresh_after_days must be an integer", refresh_after_days=data.get("refresh_after_days"))
        force = bool(data.get("force") or False)
        include_community = bool(data.get("include_community") or False)
        result = knowledge_service.initialize_all_doc_sources(
            refresh_after_days=refresh_after_days,
            force=force,
            include_community=include_community,
        )
        return _api_result("/api/knowledge/programming/init_all_docs", result)

    @app.route("/api/knowledge/programming/sandbox_run", methods=["POST"])
    def api_knowledge_programming_sandbox_run():
        data = request.get_json(force=True) or {}
        language = (data.get("language") or "python").strip().lower() or "python"
        try:
            timeout_s = int(data.get("timeout_s") or 8)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox_run", "timeout_s must be an integer", timeout_s=data.get("timeout_s"))
        runner_mode = (data.get("runner_mode") or "native").strip().lower() or "native"
        try:
            cpu_limit_s = int(data.get("cpu_limit_s") or 6)
            memory_limit_mb = int(data.get("memory_limit_mb") or 512)
        except (TypeError, ValueError):
            return _api_bad_request(
                "/api/knowledge/programming/sandbox_run",
                "cpu_limit_s and memory_limit_mb must be integers",
            )
        result = knowledge_service.run_language_sandbox_eval(
            language=language,
            timeout_s=timeout_s,
            runner_mode=runner_mode,
            cpu_limit_s=cpu_limit_s,
            memory_limit_mb=memory_limit_mb,
        )
        return _api_result("/api/knowledge/programming/sandbox_run", result)

    @app.route("/api/knowledge/programming/sandbox_evaluate_sources", methods=["POST"])
    def api_knowledge_programming_sandbox_evaluate_sources():
        data = request.get_json(force=True) or {}
        language = (data.get("language") or "python").strip().lower() or "python"
        topic = (data.get("topic") or "").strip() or None
        try:
            limit = int(data.get("limit") or 100)
            timeout_s = int(data.get("timeout_s") or 8)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox_evaluate_sources", "limit and timeout_s must be integers")
        runner_mode = (data.get("runner_mode") or "native").strip().lower() or "native"
        try:
            cpu_limit_s = int(data.get("cpu_limit_s") or 6)
            memory_limit_mb = int(data.get("memory_limit_mb") or 512)
        except (TypeError, ValueError):
            return _api_bad_request(
                "/api/knowledge/programming/sandbox_evaluate_sources",
                "cpu_limit_s and memory_limit_mb must be integers",
            )
        dry_run = bool(data.get("dry_run") or False)
        result = knowledge_service.evaluate_programming_sources_with_sandbox(
            language=language,
            topic=topic,
            limit=limit,
            dry_run=dry_run,
            timeout_s=timeout_s,
            runner_mode=runner_mode,
            cpu_limit_s=cpu_limit_s,
            memory_limit_mb=memory_limit_mb,
        )
        if not result.get("ok"):
            logger.warning(
                "[knowledge-api] sandbox source eval failed | language=%s topic=%s error=%s",
                language,
                topic or language,
                result.get("error"),
            )
        return _api_result("/api/knowledge/programming/sandbox_evaluate_sources", result)

    @app.route("/api/knowledge/programming/sandbox_evaluate_all", methods=["POST"])
    def api_knowledge_programming_sandbox_evaluate_all():
        data = request.get_json(force=True) or {}
        topic_mode = (data.get("topic_mode") or "language").strip().lower() or "language"
        dry_run = bool(data.get("dry_run") or False)
        try:
            limit_per_language = int(data.get("limit_per_language") or 100)
            timeout_s = int(data.get("timeout_s") or 8)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox_evaluate_all", "limit_per_language and timeout_s must be integers")
        runner_mode = (data.get("runner_mode") or "native").strip().lower() or "native"
        try:
            cpu_limit_s = int(data.get("cpu_limit_s") or 6)
            memory_limit_mb = int(data.get("memory_limit_mb") or 512)
        except (TypeError, ValueError):
            return _api_bad_request(
                "/api/knowledge/programming/sandbox_evaluate_all",
                "cpu_limit_s and memory_limit_mb must be integers",
            )
        result = knowledge_service.evaluate_all_programming_sources_with_sandbox(
            topic_mode=topic_mode,
            limit_per_language=limit_per_language,
            dry_run=dry_run,
            timeout_s=timeout_s,
            runner_mode=runner_mode,
            cpu_limit_s=cpu_limit_s,
            memory_limit_mb=memory_limit_mb,
        )
        return _api_result("/api/knowledge/programming/sandbox_evaluate_all", result)

    @app.route("/api/knowledge/programming/sandbox/runs", methods=["GET"])
    def api_knowledge_programming_sandbox_runs():
        language = (request.args.get("language") or "").strip().lower() or None
        item_id_raw = (request.args.get("item_id") or "").strip()
        item_id = None
        if item_id_raw:
            try:
                item_id = int(item_id_raw)
            except (TypeError, ValueError):
                return _api_bad_request("/api/knowledge/programming/sandbox/runs", "item_id must be an integer", item_id=item_id_raw)
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox/runs", "limit must be an integer", limit=request.args.get("limit"))
        result = knowledge_service.list_programming_sandbox_runs(
            language=language,
            item_id=item_id,
            limit=limit,
        )
        return _api_result("/api/knowledge/programming/sandbox/runs", result)

    @app.route("/api/knowledge/programming/sandbox/summary", methods=["GET"])
    def api_knowledge_programming_sandbox_summary():
        try:
            limit = int(request.args.get("limit") or 20)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox/summary", "limit must be an integer", limit=request.args.get("limit"))
        result = knowledge_service.get_programming_sandbox_summary(limit=limit)
        return _api_result("/api/knowledge/programming/sandbox/summary", result)

    @app.route("/api/knowledge/programming/sandbox/trust_history", methods=["GET"])
    def api_knowledge_programming_sandbox_trust_history():
        item_id_raw = (request.args.get("item_id") or "").strip()
        item_id = None
        if item_id_raw:
            try:
                item_id = int(item_id_raw)
            except (TypeError, ValueError):
                return _api_bad_request("/api/knowledge/programming/sandbox/trust_history", "item_id must be an integer", item_id=item_id_raw)
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox/trust_history", "limit must be an integer", limit=request.args.get("limit"))
        result = knowledge_service.list_programming_trust_history(item_id=item_id, limit=limit)
        return _api_result("/api/knowledge/programming/sandbox/trust_history", result)

    @app.route("/api/knowledge/programming/sandbox/supported_languages", methods=["GET"])
    def api_knowledge_programming_sandbox_supported_languages():
        result = knowledge_service.list_programming_sandbox_supported_languages()
        return _api_result("/api/knowledge/programming/sandbox/supported_languages", result)

    @app.route("/api/knowledge/programming/sandbox/tooling_status", methods=["POST"])
    def api_knowledge_programming_sandbox_tooling_status():
        data = request.get_json(force=True) or {}
        raw_langs = data.get("languages")
        languages = None
        if raw_langs is not None:
            if not isinstance(raw_langs, list):
                return _api_bad_request("/api/knowledge/programming/sandbox/tooling_status", "languages must be a list of strings")
            languages = [str(v or "").strip().lower() for v in raw_langs]
        result = knowledge_service.get_programming_sandbox_tooling_status(languages=languages)
        return _api_result("/api/knowledge/programming/sandbox/tooling_status", result)

    @app.route("/api/knowledge/programming/sandbox/runner_readiness", methods=["POST"])
    def api_knowledge_programming_sandbox_runner_readiness():
        data = request.get_json(force=True) or {}
        raw_langs = data.get("languages")
        languages = None
        if raw_langs is not None:
            if not isinstance(raw_langs, list):
                return _api_bad_request("/api/knowledge/programming/sandbox/runner_readiness", "languages must be a list of strings")
            languages = [str(v or "").strip().lower() for v in raw_langs]
        result = knowledge_service.get_programming_sandbox_runner_readiness(languages=languages)
        return _api_result("/api/knowledge/programming/sandbox/runner_readiness", result)

    @app.route("/api/knowledge/programming/sandbox/wsl_install_plan", methods=["POST"])
    def api_knowledge_programming_sandbox_wsl_install_plan():
        data = request.get_json(force=True) or {}
        raw_langs = data.get("languages")
        languages = None
        if raw_langs is not None:
            if not isinstance(raw_langs, list):
                return _api_bad_request("/api/knowledge/programming/sandbox/wsl_install_plan", "languages must be a list of strings")
            languages = [str(v or "").strip().lower() for v in raw_langs]
        result = knowledge_service.get_programming_sandbox_wsl_install_plan(languages=languages)
        return _api_result("/api/knowledge/programming/sandbox/wsl_install_plan", result)

    @app.route("/api/knowledge/programming/sandbox/install_plan", methods=["POST"])
    def api_knowledge_programming_sandbox_install_plan():
        data = request.get_json(force=True) or {}
        raw_langs = data.get("languages")
        languages = None
        if raw_langs is not None:
            if not isinstance(raw_langs, list):
                return _api_bad_request("/api/knowledge/programming/sandbox/install_plan", "languages must be a list of strings")
            languages = [str(v or "").strip().lower() for v in raw_langs]
        platform_target = (data.get("platform_target") or "").strip().lower() or None
        if platform_target not in {None, "windows", "linux"}:
            return _api_bad_request(
                "/api/knowledge/programming/sandbox/install_plan",
                "platform_target must be 'windows' or 'linux'",
            )
        result = knowledge_service.get_programming_sandbox_cross_platform_install_plan(
            languages=languages,
            platform_target=platform_target,
        )
        return _api_result("/api/knowledge/programming/sandbox/install_plan", result)

    @app.route("/api/knowledge/programming/sandbox/tooling_install_start", methods=["POST"])
    def api_knowledge_programming_sandbox_tooling_install_start():
        data = request.get_json(force=True) or {}
        raw_langs = data.get("languages")
        languages = None
        if raw_langs is not None:
            if not isinstance(raw_langs, list):
                return _api_bad_request("/api/knowledge/programming/sandbox/tooling_install_start", "languages must be a list of strings")
            languages = [str(v or "").strip().lower() for v in raw_langs]
        try:
            timeout_s = int(data.get("timeout_s") or 1800)
        except (TypeError, ValueError):
            return _api_bad_request(
                "/api/knowledge/programming/sandbox/tooling_install_start",
                "timeout_s must be an integer",
                timeout_s=data.get("timeout_s"),
            )
        result = knowledge_service.start_programming_sandbox_tool_install_job(
            languages=languages,
            timeout_s=timeout_s,
        )
        return _api_result("/api/knowledge/programming/sandbox/tooling_install_start", result)

    @app.route("/api/knowledge/programming/sandbox/tooling_install_status", methods=["GET"])
    def api_knowledge_programming_sandbox_tooling_install_status():
        job_id = (request.args.get("job_id") or "").strip()
        result = knowledge_service.get_programming_sandbox_tool_install_job(job_id=job_id)
        return _api_result(
            "/api/knowledge/programming/sandbox/tooling_install_status",
            result,
            success_code=200,
            error_code=404,
        )

    @app.route("/api/knowledge/programming/sandbox_evaluate_all_async_start", methods=["POST"])
    def api_knowledge_programming_sandbox_evaluate_all_async_start():
        data = request.get_json(force=True) or {}
        topic_mode = (data.get("topic_mode") or "language").strip().lower() or "language"
        dry_run = bool(data.get("dry_run") or False)
        try:
            limit_per_language = int(data.get("limit_per_language") or 100)
            timeout_s = int(data.get("timeout_s") or 8)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox_evaluate_all_async_start", "limit_per_language and timeout_s must be integers")
        runner_mode = (data.get("runner_mode") or "native").strip().lower() or "native"
        try:
            cpu_limit_s = int(data.get("cpu_limit_s") or 6)
            memory_limit_mb = int(data.get("memory_limit_mb") or 512)
        except (TypeError, ValueError):
            return _api_bad_request(
                "/api/knowledge/programming/sandbox_evaluate_all_async_start",
                "cpu_limit_s and memory_limit_mb must be integers",
            )

        result = knowledge_service.start_programming_sandbox_evaluate_all_job(
            topic_mode=topic_mode,
            limit_per_language=limit_per_language,
            dry_run=dry_run,
            timeout_s=timeout_s,
            runner_mode=runner_mode,
            cpu_limit_s=cpu_limit_s,
            memory_limit_mb=memory_limit_mb,
        )
        return _api_result("/api/knowledge/programming/sandbox_evaluate_all_async_start", result)

    @app.route("/api/knowledge/programming/sandbox_evaluate_all_async_status", methods=["GET"])
    def api_knowledge_programming_sandbox_evaluate_all_async_status():
        job_id = (request.args.get("job_id") or "").strip()
        result = knowledge_service.get_programming_sandbox_evaluate_all_job(job_id=job_id)
        return _api_result("/api/knowledge/programming/sandbox_evaluate_all_async_status", result, success_code=200, error_code=404)

    @app.route("/api/knowledge/programming/sandbox_evaluate_all_async_jobs", methods=["GET"])
    def api_knowledge_programming_sandbox_evaluate_all_async_jobs():
        try:
            limit = int(request.args.get("limit") or 20)
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox_evaluate_all_async_jobs", "limit must be an integer", limit=request.args.get("limit"))
        result = knowledge_service.list_programming_sandbox_evaluate_all_jobs(limit=limit)
        return _api_result("/api/knowledge/programming/sandbox_evaluate_all_async_jobs", result)

    @app.route("/api/knowledge/programming/sandbox/reset_language", methods=["POST"])
    def api_knowledge_programming_sandbox_reset_language():
        data = request.get_json(force=True) or {}
        language = (data.get("language") or "").strip().lower()
        if not language:
            return _api_bad_request("/api/knowledge/programming/sandbox/reset_language", "language is required")
        try:
            floor = float(data.get("floor", 0.5))
        except (TypeError, ValueError):
            return _api_bad_request("/api/knowledge/programming/sandbox/reset_language", "floor must be a number", floor=data.get("floor"))
        clear_eval_runs = bool(data.get("clear_eval_runs") or False)
        result = knowledge_service.reset_programming_language_trust(
            language=language,
            floor=floor,
            clear_eval_runs=clear_eval_runs,
        )
        return _api_result("/api/knowledge/programming/sandbox/reset_language", result)
