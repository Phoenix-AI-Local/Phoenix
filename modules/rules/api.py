from flask import jsonify, request


def register_rules_api(app, *, rules_service):
    def _api_result(result: dict, success_code: int = 200, error_code: int = 400):
        return jsonify(result), (success_code if result.get("ok") else error_code)

    @app.route("/api/rules/health", methods=["GET"])
    def api_rules_health():
        return _api_result(rules_service.health())

    @app.route("/api/rules/capabilities", methods=["GET"])
    def api_rules_capabilities():
        return _api_result(rules_service.describe_capabilities())

    @app.route("/api/rules", methods=["GET"])
    def api_rules_list():
        return _api_result(rules_service.list_rules(limit=int(request.args.get("limit") or 100)))

    @app.route("/api/rules", methods=["POST"])
    def api_rules_create():
        data = request.get_json(force=True) or {}
        return _api_result(
            rules_service.create_rule(
                name=(data.get("name") or "").strip(),
                condition_type=(data.get("condition_type") or "").strip(),
                action_type=(data.get("action_type") or "").strip(),
                condition_config=data.get("condition_config") if isinstance(data.get("condition_config"), dict) else {},
                action_config=data.get("action_config") if isinstance(data.get("action_config"), dict) else {},
                enabled=bool(data.get("enabled", True)),
            ),
            success_code=201,
        )

    @app.route("/api/rules/<rule_id>/enabled", methods=["POST"])
    def api_rules_set_enabled(rule_id):
        data = request.get_json(force=True) or {}
        return _api_result(rules_service.set_rule_enabled(rule_id, bool(data.get("enabled"))), error_code=404)

    @app.route("/api/rules/<rule_id>", methods=["DELETE"])
    def api_rules_delete(rule_id):
        return _api_result(rules_service.delete_rule(rule_id), error_code=404)

    @app.route("/api/rules/evaluate", methods=["POST"])
    def api_rules_evaluate():
        return _api_result(rules_service.evaluate_rules(limit=int((request.get_json(silent=True) or {}).get("limit") or 100)))
