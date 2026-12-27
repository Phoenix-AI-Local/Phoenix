"""Pure HTML UI page routes for Phoenix web dashboards."""

from __future__ import annotations

from flask import jsonify, render_template, request, send_from_directory
import os
from modules.core import i18n as _i18n


def register_core_pages(app, *, chat_manager):
    @app.context_processor
    def _inject_i18n():
        lang = _i18n.get_language()
        return {
            "lang": lang,
            "t": lambda key, **kw: _i18n.t(key, lang=lang, **kw),
            "i18n_translations": _i18n.get_translations(lang),
        }

    @app.route("/api/i18n", methods=["GET", "POST"])
    def api_i18n():
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            new_lang = _i18n.set_language(str(data.get("lang") or "de"))
            return jsonify({"ok": True, "lang": new_lang, "supported": list(_i18n.SUPPORTED_LANGS)})
        cur = _i18n.get_language()
        return jsonify({"ok": True, "lang": cur, "supported": list(_i18n.SUPPORTED_LANGS)})

    @app.route("/module_status")
    @app.route("/module_status_view")
    def module_status_page():
        return render_template("module_status.html")

    @app.route("/logs")
    @app.route("/logs_view")
    def logs_view_page():
        return render_template("logs.html")

    @app.route("/memory")
    @app.route("/memory_view")
    def memory_view_page():
        return render_template("memory.html")

    @app.route("/knowledge")
    @app.route("/knowledge_view")
    def knowledge_view_page():
        return render_template("knowledge.html")

    @app.route("/sandbox")
    @app.route("/sandbox_view")
    def sandbox_view_page():
        return render_template("sandbox.html")

    @app.route("/agents")
    @app.route("/agent_factory")
    @app.route("/agents_view")
    def agents_view_page():
        return render_template("agents.html")

    @app.route("/agent")
    @app.route("/agent_view")
    def agent_view_page():
        return render_template("agent.html")

    @app.route("/coder")
    @app.route("/coder_view")
    def coder_view_page():
        return render_template("coder.html")

    @app.route("/jobs")
    @app.route("/jobs_view")
    def jobs_view_page():
        return render_template("jobs.html")

    @app.route("/scheduler")
    @app.route("/scheduler_view")
    def scheduler_view_page():
        return render_template("scheduler.html")

    @app.route("/git")
    @app.route("/git_view")
    def git_view_page():
        return render_template("git.html")

    @app.route("/projects")
    @app.route("/projects_view")
    def projects_view_page():
        return render_template("projects.html")

    @app.route("/operations")
    @app.route("/operations_view")
    def operations_view_page():
        return render_template("operations.html")

    @app.route("/secrets")
    @app.route("/secrets_view")
    def secrets_view_page():
        return render_template("secrets.html")

    @app.route("/integrations")
    @app.route("/integrations_view")
    def integrations_view_page():
        return render_template("integrations.html")

    @app.route("/backups")
    @app.route("/backup")
    @app.route("/backup_view")
    def backup_view_page():
        return render_template("backups.html")

    @app.route("/remote")
    @app.route("/remote_view")
    def remote_view_page():
        return render_template("remote.html")

    @app.route("/governance", methods=["GET"])
    def governance_view():
        return render_template("governance.html")

    @app.route("/hud", methods=["GET"])
    def hud_view():
        chat_history = chat_manager.load_chat() or []
        return render_template("hud.html", chat_history=chat_history)

    @app.route("/brain", methods=["GET"])
    def brain_view():
        return render_template("brain.html")

    @app.route("/manifest.json", methods=["GET"])
    def pwa_manifest():
        static_dir = os.path.join(app.root_path, "static")
        return send_from_directory(static_dir, "manifest.json", mimetype="application/manifest+json")

    @app.route("/sw.js", methods=["GET"])
    def pwa_service_worker():
        static_dir = os.path.join(app.root_path, "static")
        resp = send_from_directory(static_dir, "sw.js", mimetype="application/javascript")
        resp.headers["Service-Worker-Allowed"] = "/"
        return resp
