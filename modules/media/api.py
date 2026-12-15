"""Flask API endpoints for Phoenix Multimedia (`modules/media`)."""

from __future__ import annotations

import os
from flask import jsonify, request, send_from_directory

from . import audio_engine


def register_media_api(app) -> None:
    @app.route("/api/media/status", methods=["GET"])
    def api_media_status():
        return jsonify(audio_engine.get_media_status())

    @app.route("/api/media/tts", methods=["POST"])
    def api_media_tts():
        data = request.get_json(silent=True) or {}
        text = str(data.get("text") or "").strip()
        voice = str(data.get("voice") or audio_engine.DEFAULT_VOICE).strip()
        prefer_offline = bool(data.get("offline", False))
        if not text:
            return jsonify({"ok": False, "error": "Parameter 'text' fehlt."}), 400
        res = audio_engine.synthesize_speech(text, voice=voice, prefer_offline=prefer_offline)
        return jsonify(res), (200 if res.get("ok") else 500)

    @app.route("/api/media/audio/<path:filename>", methods=["GET"])
    def api_media_audio_file(filename: str):
        safe_name = os.path.basename(filename)
        if not safe_name.endswith((".mp3", ".wav")) or safe_name != filename:
            return jsonify({"ok": False, "error": "Ungültiger Audio-Dateiname."}), 400
        os.makedirs(audio_engine.AUDIO_OUT_DIR, exist_ok=True)
        return send_from_directory(audio_engine.AUDIO_OUT_DIR, safe_name)
