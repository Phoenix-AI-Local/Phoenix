# modules/observability/api.py
from flask import jsonify, request


def register_observability_api(app, *, observability_service):
    @app.route("/api/observability/health", methods=["GET"])
    def api_observability_health():
        return jsonify(observability_service.health())

    @app.route("/api/observability/summary", methods=["GET"])
    def api_observability_summary():
        return jsonify(observability_service.summary())

    @app.route("/api/observability/timeline", methods=["GET"])
    def api_observability_timeline():
        limit = request.args.get("limit", 50, type=int)
        return jsonify(observability_service.get_event_timeline(limit=limit))

    @app.route("/api/observability/decisions", methods=["GET"])
    def api_observability_decisions():
        limit = request.args.get("limit", 50, type=int)
        return jsonify(observability_service.get_decision_viewer(limit=limit))

    @app.route("/api/observability/trust_history", methods=["GET"])
    def api_observability_trust_history():
        limit = request.args.get("limit", 50, type=int)
        return jsonify(observability_service.get_trust_history(limit=limit))

    @app.route("/api/observability/capability_audits", methods=["GET"])
    def api_observability_capability_audits():
        limit = request.args.get("limit", 50, type=int)
        return jsonify(observability_service.get_capability_audits(limit=limit))
