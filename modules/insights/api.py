from flask import jsonify, request


def register_insights_api(app, *, insights_service):
    @app.route("/api/insights/health", methods=["GET"])
    def api_insights_health():
        return jsonify(insights_service.health())

    @app.route("/api/insights/recommendations", methods=["GET"])
    def api_insights_recommendations():
        return jsonify(insights_service.get_recommendations(limit=int(request.args.get("limit") or 12)))
