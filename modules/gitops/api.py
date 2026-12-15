from flask import jsonify, request


def register_gitops_api(app, *, gitops_service):
    def _api_result(result: dict, success_code: int = 200, error_code: int = 400):
        return jsonify(result), (success_code if result.get("ok") else error_code)

    @app.route("/api/git/health", methods=["GET"])
    def api_git_health():
        return _api_result(gitops_service.health(request.args.get("root_path")))

    @app.route("/api/git/status", methods=["GET"])
    def api_git_status():
        return _api_result(gitops_service.status(request.args.get("root_path")))

    @app.route("/api/git/diff", methods=["GET"])
    def api_git_diff():
        staged = str(request.args.get("staged") or "").strip().lower() in {"1", "true", "yes"}
        return _api_result(gitops_service.diff(request.args.get("root_path"), staged=staged, limit_lines=int(request.args.get("limit_lines") or 400)))

    @app.route("/api/git/commits", methods=["GET"])
    def api_git_commits():
        return _api_result(gitops_service.recent_commits(request.args.get("root_path"), limit=int(request.args.get("limit") or 10)))

    @app.route("/api/git/init", methods=["POST"])
    def api_git_init():
        data = request.get_json(force=True) or {}
        return _api_result(gitops_service.init_repo(data.get("root_path")), success_code=201)

    @app.route("/api/git/branch", methods=["POST"])
    def api_git_branch():
        data = request.get_json(force=True) or {}
        return _api_result(gitops_service.create_branch(data.get("root_path"), branch_name=(data.get("branch_name") or "").strip()))

    @app.route("/api/git/commit", methods=["POST"])
    def api_git_commit():
        data = request.get_json(force=True) or {}
        return _api_result(gitops_service.commit_all(data.get("root_path"), message=(data.get("message") or "").strip()))
