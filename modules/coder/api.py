"""Flask API routes for Phoenix Coder & Sandbox Runner (/api/coder/*)."""

from __future__ import annotations

from flask import jsonify, request

from modules.coder import service as coder_service
from modules.coder.runner import run_python_code


def register_coder_api(app, api_result, api_bad_request):
    @app.route("/api/coder/run_snippet", methods=["POST"])
    def api_coder_run_snippet():
        """Führt ein Python-Code-Snippet direkt in der venv-Laufzeitumgebung aus."""
        data = request.get_json(silent=True) or request.form or {}
        code = (data.get("code") or "").strip()
        if not code:
            return jsonify({"ok": False, "error": "Kein Code zur Ausführung übergeben."}), 400

        timeout = 15
        try:
            if "timeout" in data:
                timeout = int(data["timeout"])
        except Exception:
            pass

        res = run_python_code(code, timeout_s=timeout)
        return jsonify(res)

    @app.route("/api/coder/analyze", methods=["POST"])
    def api_coder_analyze():
        data = request.get_json(force=True) or {}
        query = data.get("query") or ""
        root_path = data.get("root_path") or "."
        try:
            limit = int(data.get("limit") or 200)
        except (TypeError, ValueError):
            return api_bad_request("/api/coder/analyze", "limit must be an integer", limit=data.get("limit"))
        limit = max(1, min(limit, 20000))

        result = coder_service.analyze_workspace(query=query, root_path=root_path, limit=limit)
        return api_result("/api/coder/analyze", result)

    @app.route("/api/coder/files", methods=["GET"])
    def api_coder_files():
        root_path = (request.args.get("root_path") or ".").strip()
        query = (request.args.get("q") or "").strip()
        suffix = (request.args.get("suffix") or "").strip()
        try:
            limit = int(request.args.get("limit") or 2000)
        except (TypeError, ValueError):
            return api_bad_request("/api/coder/files", "limit must be an integer", limit=request.args.get("limit"))

        result = coder_service.list_workspace_files(
            root_path=root_path,
            limit=limit,
            query=query,
            suffix=suffix,
        )
        return api_result("/api/coder/files", result)

    @app.route("/api/coder/propose_patch", methods=["POST"])
    def api_coder_propose_patch():
        data = request.get_json(force=True) or {}
        file_path = (data.get("file_path") or "").strip()
        find_text = data.get("find_text")
        replace_text = data.get("replace_text")
        expected_count = data.get("expected_count")
        if expected_count is not None:
            try:
                expected_count = int(expected_count)
            except (TypeError, ValueError):
                return api_bad_request("/api/coder/propose_patch", "expected_count must be an integer", expected_count=data.get("expected_count"))

        if find_text is None or replace_text is None:
            return api_bad_request("/api/coder/propose_patch", "find_text and replace_text are required")

        result = coder_service.propose_patch(
            file_path=file_path,
            find_text=str(find_text),
            replace_text=str(replace_text),
            expected_count=expected_count,
        )
        return api_result("/api/coder/propose_patch", result)

    @app.route("/api/coder/create_proposal", methods=["POST"])
    def api_coder_create_proposal():
        data = request.get_json(force=True) or {}
        file_path = (data.get("file_path") or "").strip()
        find_text = data.get("find_text")
        replace_text = data.get("replace_text")
        expected_count = data.get("expected_count")
        created_by = (data.get("created_by") or "system").strip()
        note = data.get("note") or ""

        if expected_count is not None:
            try:
                expected_count = int(expected_count)
            except (TypeError, ValueError):
                return api_bad_request("/api/coder/create_proposal", "expected_count must be an integer", expected_count=data.get("expected_count"))

        if find_text is None or replace_text is None:
            return api_bad_request("/api/coder/create_proposal", "find_text and replace_text are required")

        result = coder_service.create_proposal(
            file_path=file_path,
            find_text=str(find_text),
            replace_text=str(replace_text),
            expected_count=expected_count,
            created_by=created_by,
            note=str(note),
        )
        return api_result("/api/coder/create_proposal", result)

    @app.route("/api/coder/approve_proposal", methods=["POST"])
    def api_coder_approve_proposal():
        data = request.get_json(force=True) or {}
        proposal_id = (data.get("proposal_id") or "").strip()
        approval_token = (data.get("approval_token") or "").strip()
        approved_by = (data.get("approved_by") or "user").strip()

        if not proposal_id:
            return api_bad_request("/api/coder/approve_proposal", "proposal_id is required")

        result = coder_service.approve_proposal(
            proposal_id=proposal_id,
            approval_token=approval_token,
            approved_by=approved_by,
        )
        return api_result("/api/coder/approve_proposal", result)

    @app.route("/api/coder/apply_proposal", methods=["POST"])
    def api_coder_apply_proposal():
        data = request.get_json(force=True) or {}
        proposal_id = (data.get("proposal_id") or "").strip()
        applied_by = (data.get("applied_by") or "system").strip()
        verify_root = (data.get("verify_root") or ".").strip()

        if not proposal_id:
            return api_bad_request("/api/coder/apply_proposal", "proposal_id is required")

        result = coder_service.apply_proposal(
            proposal_id=proposal_id,
            applied_by=applied_by,
            verify_root=verify_root,
        )
        return api_result("/api/coder/apply_proposal", result)

    @app.route("/api/coder/proposal/<proposal_id>", methods=["GET"])
    def api_coder_get_proposal(proposal_id):
        result = coder_service.get_proposal(proposal_id=proposal_id)
        code = 200 if result.get("ok") else 404
        return jsonify(result), code

    @app.route("/api/coder/proposals", methods=["GET"])
    def api_coder_list_proposals():
        status = (request.args.get("status") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return api_bad_request("/api/coder/proposals", "limit must be an integer", limit=request.args.get("limit"))
        result = coder_service.list_proposals(status=status, limit=limit)
        return api_result("/api/coder/proposals", result)

    @app.route("/api/coder/audit", methods=["GET"])
    def api_coder_audit():
        proposal_id = (request.args.get("proposal_id") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return api_bad_request("/api/coder/audit", "limit must be an integer", limit=request.args.get("limit"))
        result = coder_service.get_audit_events(proposal_id=proposal_id, limit=limit)
        return api_result("/api/coder/audit", result)

    @app.route("/api/coder/apply_patch", methods=["POST"])
    def api_coder_apply_patch():
        data = request.get_json(force=True) or {}
        file_path = (data.get("file_path") or "").strip()
        find_text = data.get("find_text")
        replace_text = data.get("replace_text")
        expected_count = data.get("expected_count")
        if expected_count is not None:
            try:
                expected_count = int(expected_count)
            except (TypeError, ValueError):
                return api_bad_request("/api/coder/apply_patch", "expected_count must be an integer", expected_count=data.get("expected_count"))

        if find_text is None or replace_text is None:
            return api_bad_request("/api/coder/apply_patch", "find_text and replace_text are required")

        result = coder_service.apply_patch(
            file_path=file_path,
            find_text=str(find_text),
            replace_text=str(replace_text),
            expected_count=expected_count,
        )
        return api_result("/api/coder/apply_patch", result)

    @app.route("/api/coder/run_checks", methods=["POST"])
    def api_coder_run_checks():
        data = request.get_json(force=True) or {}
        root_path = data.get("root_path") or "."
        try:
            limit = int(data.get("limit") or 2000)
        except (TypeError, ValueError):
            return api_bad_request("/api/coder/run_checks", "limit must be an integer", limit=data.get("limit"))
        limit = max(1, min(limit, 50000))

        result = coder_service.run_checks(root_path=root_path, limit=limit)
        return api_result("/api/coder/run_checks", result)
