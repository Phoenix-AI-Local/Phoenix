from flask import jsonify, request


def register_secrets_api(app, *, secrets_service):
    def _api_result(result: dict, success_code: int = 200, error_code: int = 400):
        return jsonify(result), (success_code if result.get("ok") else error_code)

    @app.route("/api/secrets/health", methods=["GET"])
    def api_secrets_health():
        return _api_result(secrets_service.health())

    @app.route("/api/secrets", methods=["GET"])
    def api_secrets_list():
        return _api_result(secrets_service.list_secret_refs(limit=int(request.args.get("limit") or 100)))

    @app.route("/api/secrets", methods=["POST"])
    def api_secrets_create():
        data = request.get_json(force=True) or {}
        return _api_result(
            secrets_service.create_secret_ref(
                name=(data.get("name") or "").strip(),
                env_var=(data.get("env_var") or "").strip(),
                description=(data.get("description") or "").strip(),
                provider=(data.get("provider") or "env").strip(),
            ),
            success_code=201,
        )

    @app.route("/api/secrets/<secret_id>", methods=["DELETE"])
    def api_secrets_delete(secret_id):
        return _api_result(secrets_service.delete_secret_ref(secret_id), error_code=404)
