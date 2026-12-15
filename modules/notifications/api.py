from flask import jsonify, request


def register_notifications_api(app, *, notifications_service):
    def _api_result(result: dict, success_code: int = 200, error_code: int = 400):
        return jsonify(result), (success_code if result.get("ok") else error_code)

    @app.route("/api/notifications/health", methods=["GET"])
    def api_notifications_health():
        return _api_result(notifications_service.health())

    @app.route("/api/notifications", methods=["GET"])
    def api_notifications_list():
        return _api_result(notifications_service.list_notifications(status=(request.args.get("status") or "").strip() or None, limit=int(request.args.get("limit") or 100)))

    @app.route("/api/notifications", methods=["POST"])
    def api_notifications_create():
        data = request.get_json(force=True) or {}
        return _api_result(
            notifications_service.create_notification(
                title=(data.get("title") or "").strip(),
                message=(data.get("message") or "").strip(),
                level=(data.get("level") or "info").strip(),
                source=(data.get("source") or "").strip(),
                payload=data.get("payload") if isinstance(data.get("payload"), dict) else {},
            ),
            success_code=201,
        )

    @app.route("/api/notifications/<notification_id>/read", methods=["POST"])
    def api_notifications_read(notification_id):
        return _api_result(notifications_service.mark_read(notification_id), error_code=404)

    @app.route("/api/notifications/read_all", methods=["POST"])
    def api_notifications_read_all():
        data = request.get_json(silent=True) or {}
        return _api_result(
            notifications_service.mark_all_read(
                status=(data.get("status") or "open").strip(),
                limit=int(data.get("limit") or 500),
            )
        )
