from flask import jsonify, request


def register_integrations_api(app, *, integrations_service):
    def _api_result(result: dict, success_code: int = 200, error_code: int = 400):
        return jsonify(result), (success_code if result.get("ok") else error_code)

    @app.route("/api/integrations/health", methods=["GET"])
    def api_integrations_health():
        return _api_result(integrations_service.health())

    @app.route("/api/integrations", methods=["GET"])
    def api_integrations_list():
        return _api_result(integrations_service.list_integrations(limit=int(request.args.get("limit") or 100)))

    @app.route("/api/integrations", methods=["POST"])
    def api_integrations_create():
        data = request.get_json(force=True) or {}
        return _api_result(
            integrations_service.create_integration(
                name=(data.get("name") or "").strip(),
                type_=(data.get("type") or "").strip(),
                config=data.get("config") if isinstance(data.get("config"), dict) else {},
                enabled=bool(data.get("enabled", True)),
            ),
            success_code=201,
        )

    @app.route("/api/integrations/<integration_id>/test", methods=["POST"])
    def api_integrations_test(integration_id):
        return _api_result(integrations_service.test_integration(integration_id))

    @app.route("/api/integrations/<integration_id>/enabled", methods=["POST"])
    def api_integrations_enabled(integration_id):
        data = request.get_json(force=True) or {}
        return _api_result(integrations_service.set_integration_enabled(integration_id, bool(data.get("enabled"))), error_code=404)

    @app.route("/api/integrations/<integration_id>", methods=["DELETE"])
    def api_integrations_delete(integration_id):
        return _api_result(integrations_service.delete_integration(integration_id), error_code=404)
