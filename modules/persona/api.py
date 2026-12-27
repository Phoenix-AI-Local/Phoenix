"""Flask API routes for OpenClaw-style Persona & Onboarding (/api/persona/*)."""

from __future__ import annotations

from flask import jsonify, request


def register_persona_api(app, *, chat_manager):
    @app.route("/api/persona", methods=["GET"])
    def api_persona_get():
        from modules.persona.persona_manager import get_persona_state
        return jsonify(get_persona_state())

    @app.route("/api/persona/update", methods=["POST"])
    def api_persona_update():
        from modules.persona.persona_manager import update_persona_file
        data = request.get_json(force=True) or {}
        return jsonify(update_persona_file(data.get("target", ""), data.get("content", "")))

    @app.route("/api/persona/start_onboarding", methods=["POST"])
    def api_persona_start_onboarding():
        from modules.persona.persona_manager import start_onboarding
        data = request.get_json(silent=True) or {}
        res = start_onboarding()
        if data.get("clear_chat", True):
            chat_manager.save_chat([])
            try:
                from modules.llm import native_engine
                native_engine.reset_live_telemetry()
            except Exception:
                pass
        return jsonify(res)

    @app.route("/api/persona/complete_onboarding", methods=["POST"])
    def api_persona_complete_onboarding():
        from modules.persona.persona_manager import complete_onboarding
        return jsonify(complete_onboarding())
