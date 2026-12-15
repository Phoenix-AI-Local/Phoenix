from flask import jsonify, request


def register_planner_api(app, *, planner_service):
    @app.route("/api/planner/health", methods=["GET"])
    def api_planner_health():
        return jsonify(planner_service.health())

    @app.route("/api/planner/plan", methods=["POST"])
    def api_planner_plan():
        data = request.get_json(force=True) or {}
        return jsonify(planner_service.plan_system_goal((data.get("goal") or "").strip()))

    @app.route("/api/planner/dag", methods=["POST"])
    def api_planner_dag():
        data = request.get_json(force=True) or {}
        goal = (data.get("goal") or "Default Goal").strip()
        tasks = data.get("tasks") or []
        from .graph import generate_plan_dag
        return jsonify(generate_plan_dag(goal=goal, tasks=tasks))
