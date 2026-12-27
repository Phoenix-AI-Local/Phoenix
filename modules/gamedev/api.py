"""
Flask API Blueprint & live game preview server for Phoenix Game Studio (/gamedev).
"""

from __future__ import annotations

import mimetypes
import os
from flask import Blueprint, jsonify, make_response, render_template, request, send_file

from modules.llm import native_engine
from modules.gamedev import project_store, blender_engine, asset_engine, agent_loop

gamedev_bp = Blueprint("gamedev", __name__)


@gamedev_bp.route("/gamedev")
def gamedev_page():
    return render_template("gamedev.html")


@gamedev_bp.route("/gamedev_play/<slug>/")
@gamedev_bp.route("/gamedev_play/<slug>/<path:rel_path>")
def gamedev_play_file(slug: str, rel_path: str = "index.html"):
    if not project_store.get_project(slug):
        return "Projekt nicht gefunden.", 404
    try:
        abs_path = project_store.resolve_project_path(slug, rel_path or "index.html")
    except ValueError:
        return "Ungültiger Pfad.", 400
    if not os.path.isfile(abs_path):
        return f"Datei nicht gefunden: {rel_path}", 404

    mime, _ = mimetypes.guess_type(abs_path)
    low = abs_path.lower()
    if low.endswith(".glb"):
        mime = "model/gltf-binary"
    elif low.endswith(".gltf"):
        mime = "model/gltf+json"
    elif low.endswith(".js"):
        mime = "application/javascript"

    resp = make_response(send_file(abs_path, mimetype=mime))
    # Allow embedding inside Phoenix's own /gamedev live preview iframe (same-origin only)
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp


@gamedev_bp.route("/api/gamedev/status", methods=["GET"])
def api_gamedev_status():
    blender_bin = blender_engine.find_blender_binary()
    sd_bin = asset_engine.find_sd_binary()
    sd_models = asset_engine.list_sd_models()
    try:
        st = native_engine.get_native_engine_status()
        active_llm = st.get("current_model") or native_engine.get_preferred_model_path() or ""
    except Exception:
        active_llm = ""
    gguf_models = native_engine.list_local_gguf_models()
    vision_model = asset_engine.find_vision_model_path() or ""
    return jsonify({
        "ok": True,
        "blender_ready": bool(blender_bin),
        "blender_path": blender_bin or "",
        "sd_ready": bool(sd_bin and sd_models),
        "sd_models_count": len(sd_models),
        "active_model": os.path.basename(active_llm) if active_llm else "",
        "active_model_path": active_llm,
        "vision_ready": bool(vision_model),
        "vision_model": os.path.basename(vision_model) if vision_model else "",
        "models": [
            {
                "name": m.get("name"),
                "path": m.get("path"),
                "size_gb": m.get("size_gb"),
                "vision_capable": bool(m.get("vision_capable")),
            }
            for m in gguf_models
        ],
        "projects_count": len(project_store.list_projects()),
    })


@gamedev_bp.route("/api/gamedev/telemetry", methods=["GET"])
def api_gamedev_telemetry():
    llm_tel = {}
    try:
        llm_tel = native_engine.get_live_inference_telemetry() or {}
    except Exception:
        pass
    gpu_info = {}
    try:
        from modules.stats.system_monitor import get_system_stats
        st = get_system_stats() or {}
        gpu_info = {
            "gpu_temp": st.get("gpu_temp"),
            "gpu_load": st.get("gpu_load"),
            "ram_percent": st.get("ram"),
            "cpu_percent": st.get("cpu"),
        }
    except Exception:
        pass
    return jsonify({
        "ok": True,
        "agent": agent_loop.get_live_state(),
        "llm": llm_tel,
        "gpu": gpu_info,
    })


@gamedev_bp.route("/api/gamedev/projects", methods=["GET", "POST"])
def api_gamedev_projects():
    if request.method == "GET":
        return jsonify({"ok": True, "projects": project_store.list_projects()})
    data = request.get_json(force=True) or {}
    title = str(data.get("title") or "").strip() or "Neues Spiel"
    template = str(data.get("template") or "web_3d").strip()
    description = str(data.get("description") or "").strip()
    proj = project_store.create_project(title=title, template=template, description=description)
    return jsonify({
        "ok": True,
        "project": proj,
        "files": project_store.list_project_files(proj["slug"]),
        "assets": project_store.list_project_assets(proj["slug"]),
        "chat": [],
    })


@gamedev_bp.route("/api/gamedev/projects/<slug>", methods=["GET", "DELETE"])
def api_gamedev_project_detail(slug: str):
    if request.method == "DELETE":
        ok = project_store.delete_project(slug)
        return jsonify({"ok": ok})
    proj = project_store.get_project(slug)
    if not proj:
        return jsonify({"ok": False, "error": "Projekt nicht gefunden."}), 404
    return jsonify({
        "ok": True,
        "project": proj,
        "files": project_store.list_project_files(slug),
        "assets": project_store.list_project_assets(slug),
        "chat": project_store.load_chat_history(slug),
    })


@gamedev_bp.route("/api/gamedev/projects/<slug>/file", methods=["GET", "POST"])
def api_gamedev_project_file(slug: str):
    if not project_store.get_project(slug):
        return jsonify({"ok": False, "error": "Projekt nicht gefunden."}), 404
    if request.method == "GET":
        rel = request.args.get("path", "").strip()
        return jsonify(project_store.read_project_file(slug, rel))
    data = request.get_json(force=True) or {}
    rel = str(data.get("path") or "").strip()
    content = str(data.get("content") or "")
    res = project_store.write_project_file(slug, rel, content)
    return jsonify(res), (200 if res.get("ok") else 400)


@gamedev_bp.route("/api/gamedev/projects/<slug>/chat", methods=["POST"])
def api_gamedev_chat(slug: str):
    try:
        data = request.get_json(force=True) or {}
        msg = str(data.get("message") or "").strip()
        screenshot = str(data.get("screenshot_data_url") or "").strip()
        console_errors = data.get("console_errors") or []
        if not msg and not screenshot and not console_errors:
            return jsonify({"ok": False, "error": "Leere Anfrage."}), 400
        res = agent_loop.run_gamedev_turn(
            slug,
            msg,
            screenshot_data_url=screenshot,
            console_errors=console_errors if isinstance(console_errors, list) else [],
            model_path=str(data.get("model_path") or "").strip(),
            plan_only=bool(data.get("plan_only", False)),
        )
        return jsonify(res), (200 if res.get("ok") else 500)
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Server-Fehler: {exc}"}), 500


@gamedev_bp.route("/api/gamedev/projects/<slug>/asset_3d", methods=["POST"])
def api_gamedev_asset_3d(slug: str):
    if not project_store.get_project(slug):
        return jsonify({"ok": False, "error": "Projekt nicht gefunden."}), 404
    data = request.get_json(force=True) or {}
    name = str(data.get("name") or "model").strip()
    bpy_code = str(data.get("bpy_code") or "").strip()
    res = blender_engine.build_3d_asset(slug, name, bpy_code)
    return jsonify(res), (200 if res.get("ok") else 400)


@gamedev_bp.route("/api/gamedev/projects/<slug>/texture", methods=["POST"])
def api_gamedev_texture(slug: str):
    if not project_store.get_project(slug):
        return jsonify({"ok": False, "error": "Projekt nicht gefunden."}), 404
    data = request.get_json(force=True) or {}
    res = asset_engine.generate_texture(
        slug,
        str(data.get("name") or "tex").strip(),
        str(data.get("prompt") or "").strip(),
        style=str(data.get("style") or "texture").strip(),
        width=int(data.get("width") or 512),
        height=int(data.get("height") or 512),
    )
    return jsonify(res), (200 if res.get("ok") else 400)


def register_gamedev_api(app) -> None:
    app.register_blueprint(gamedev_bp)
