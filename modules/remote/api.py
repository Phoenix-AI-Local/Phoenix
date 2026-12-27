"""Flask API routes for Remote / SSH / RDP management (/api/remote/*)."""

from __future__ import annotations

from flask import request

from modules.remote import service as remote_service


def register_remote_api(app, api_result, api_bad_request):
    @app.route("/api/remote/tools", methods=["GET"])
    def api_remote_tools():
        return api_result("/api/remote/tools", remote_service.tools_status())

    @app.route("/api/remote/local_ssh/status", methods=["GET"])
    def api_remote_local_ssh_status():
        return api_result("/api/remote/local_ssh/status", remote_service.local_ssh_status())

    @app.route("/api/remote/local_ssh/setup", methods=["POST"])
    def api_remote_local_ssh_setup():
        data = request.get_json(silent=True) or {}
        actor = (data.get("actor") or "remote-ui").strip() or "remote-ui"
        return api_result("/api/remote/local_ssh/setup", remote_service.local_ssh_setup(actor=actor))

    @app.route("/api/remote/profiles", methods=["GET"])
    def api_remote_profiles():
        return api_result("/api/remote/profiles", remote_service.list_profiles())

    @app.route("/api/remote/profiles/upsert", methods=["POST"])
    def api_remote_profiles_upsert():
        data = request.get_json(force=True) or {}
        profile_type = (data.get("type") or "").strip().lower()
        name = (data.get("name") or "").strip()
        host = (data.get("host") or "").strip()
        username = (data.get("username") or "").strip() or None
        key_path = (data.get("key_path") or "").strip() or None
        profile_id = (data.get("id") or "").strip() or None
        tags = data.get("tags") or []
        if tags is not None and not isinstance(tags, list):
            return api_bad_request("/api/remote/profiles/upsert", "tags must be a list")
        port = data.get("port")
        if port not in {None, ""}:
            try:
                port = int(port)
            except (TypeError, ValueError):
                return api_bad_request("/api/remote/profiles/upsert", "port must be an integer", port=data.get("port"))
        else:
            port = None
        res = remote_service.upsert_profile(
            profile_type=profile_type,
            name=name,
            host=host,
            port=port,
            username=username,
            key_path=key_path,
            tags=tags,
            profile_id=profile_id,
        )
        return api_result("/api/remote/profiles/upsert", res)

    @app.route("/api/remote/profiles/delete", methods=["POST"])
    def api_remote_profiles_delete():
        data = request.get_json(force=True) or {}
        profile_id = (data.get("id") or "").strip()
        if not profile_id:
            return api_bad_request("/api/remote/profiles/delete", "id is required")
        res = remote_service.delete_profile(profile_id=profile_id)
        return api_result("/api/remote/profiles/delete", res)

    @app.route("/api/remote/ssh/test", methods=["POST"])
    def api_remote_ssh_test():
        data = request.get_json(force=True) or {}
        host = (data.get("host") or "").strip()
        if not host:
            return api_bad_request("/api/remote/ssh/test", "host is required")
        try:
            port = int(data.get("port") or 22)
        except (TypeError, ValueError):
            return api_bad_request("/api/remote/ssh/test", "port must be an integer", port=data.get("port"))
        try:
            timeout_s = int(data.get("timeout_s") or 5)
        except (TypeError, ValueError):
            return api_bad_request("/api/remote/ssh/test", "timeout_s must be an integer", timeout_s=data.get("timeout_s"))
        username = (data.get("username") or "").strip() or None
        key_path = (data.get("key_path") or "").strip() or None
        res = remote_service.ssh_test(
            host=host,
            port=port,
            timeout_s=timeout_s,
            username=username,
            key_path=key_path,
        )
        return api_result("/api/remote/ssh/test", res)

    @app.route("/api/remote/ssh/exec", methods=["POST"])
    def api_remote_ssh_exec():
        data = request.get_json(force=True) or {}
        host = (data.get("host") or "").strip()
        command = (data.get("command") or "").strip()
        if not host:
            return api_bad_request("/api/remote/ssh/exec", "host is required")
        if not command:
            return api_bad_request("/api/remote/ssh/exec", "command is required")
        try:
            port = int(data.get("port") or 22)
        except (TypeError, ValueError):
            return api_bad_request("/api/remote/ssh/exec", "port must be an integer", port=data.get("port"))
        try:
            timeout_s = int(data.get("timeout_s") or 12)
        except (TypeError, ValueError):
            return api_bad_request("/api/remote/ssh/exec", "timeout_s must be an integer", timeout_s=data.get("timeout_s"))
        username = (data.get("username") or "").strip() or None
        key_path = (data.get("key_path") or "").strip() or None
        actor = (data.get("actor") or "ui").strip() or "ui"
        res = remote_service.ssh_exec(
            host=host,
            command=command,
            port=port,
            timeout_s=timeout_s,
            username=username,
            key_path=key_path,
            actor=actor,
        )
        return api_result("/api/remote/ssh/exec", res)

    @app.route("/api/remote/allowlist", methods=["GET"])
    def api_remote_allowlist_get():
        return api_result("/api/remote/allowlist", remote_service.get_allowlist())

    @app.route("/api/remote/allowlist", methods=["POST"])
    def api_remote_allowlist_set():
        data = request.get_json(force=True) or {}
        enabled = data.get("enabled")
        entries = data.get("entries")
        if entries is not None and not isinstance(entries, list):
            return api_bad_request("/api/remote/allowlist", "entries must be a list")
        res = remote_service.set_allowlist(enabled=enabled, entries=entries)
        return api_result("/api/remote/allowlist", res)

    @app.route("/api/remote/rdp/launch", methods=["POST"])
    def api_remote_rdp_launch():
        data = request.get_json(force=True) or {}
        host = (data.get("host") or "").strip()
        if not host:
            return api_bad_request("/api/remote/rdp/launch", "host is required")
        try:
            port = int(data.get("port") or 3389)
        except (TypeError, ValueError):
            return api_bad_request("/api/remote/rdp/launch", "port must be an integer", port=data.get("port"))
        username = (data.get("username") or "").strip() or None
        res = remote_service.rdp_launch(host=host, port=port, username=username)
        return api_result("/api/remote/rdp/launch", res)

    @app.route("/api/remote/audit", methods=["GET"])
    def api_remote_audit():
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return api_bad_request("/api/remote/audit", "limit must be an integer", limit=request.args.get("limit"))
        return api_result("/api/remote/audit", remote_service.list_audit(limit=limit))
