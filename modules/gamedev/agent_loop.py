"""
Autonomous Game-Dev Agent Loop for Phoenix Game Studio.
Supports structured tool execution for:
- Reading, writing & patching HTML/CSS/JS/Three.js game files
- Building real 3D .glb assets via Blender 5.3 + automatic Vision self-check
- Generating local Vulkan textures & 2D sprites via sd-cli
- Inspecting live game screenshots & fixing console errors automatically.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from typing import Any, Dict, List, Optional

from modules.llm import native_engine
from modules.gamedev import project_store, blender_engine, asset_engine

_LIVE_STATE: Dict[str, Any] = {
    "running": False,
    "phase": "idle",
    "step": 0,
    "model": "",
    "gen_tps": 0.0,
    "prompt_tps": 0.0,
    "tokens": 0,
    "started_at": 0.0,
}


def get_live_state() -> Dict[str, Any]:
    st = dict(_LIVE_STATE)
    if st.get("running") and st.get("started_at"):
        st["elapsed_s"] = round(time.time() - float(st["started_at"]), 1)
    else:
        st["elapsed_s"] = 0.0
    return st

_TOOL_CALL_JSON_RE = re.compile(r"<tool_call>\s*(\{[\s\S]*?\})\s*</tool_call>", re.IGNORECASE)
_TOOL_CALL_XML_RE = re.compile(r"<function=([a-zA-Z0-9_\-]+)>([\s\S]*?)</function>", re.IGNORECASE)
_XML_PARAM_RE = re.compile(r"<parameter=([a-zA-Z0-9_\-]+)>([\s\S]*?)</parameter>", re.IGNORECASE)
_TOOL_TAG_CLEAN_RE = re.compile(r"<tool_call>[\s\S]*?</tool_call>|<function=[\s\S]*?</function>", re.IGNORECASE)


def _extract_tool_calls(raw_out: str) -> List[Dict[str, Any]]:
    """Extracts tool calls from both JSON <tool_call>{...}</tool_call> and Qwen3/4 XML <function=...> formats."""
    calls: List[Dict[str, Any]] = []
    # 1) Try JSON <tool_call>{...}</tool_call>
    for m in _TOOL_CALL_JSON_RE.finditer(raw_out or ""):
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict) and obj.get("tool"):
                calls.append(obj)
        except Exception as exc:
            calls.append({"tool": "parse_error", "error": f"Ungültiges Tool-JSON: {exc}"})
    if calls:
        return calls
    # 2) Fallback: Qwen3/4 native XML <function=name><parameter=k>v</parameter></function>
    for m in _TOOL_CALL_XML_RE.finditer(raw_out or ""):
        fname = m.group(1).strip()
        body = m.group(2)
        obj: Dict[str, Any] = {"tool": fname}
        for pm in _XML_PARAM_RE.finditer(body):
            pk = pm.group(1).strip()
            pv = pm.group(2).strip()
            if pv.lower() in ("true", "false"):
                obj[pk] = (pv.lower() == "true")
            elif re.fullmatch(r"-?\d+", pv):
                obj[pk] = int(pv)
            else:
                obj[pk] = pv
        calls.append(obj)
    return calls

_SYSTEM_PROMPT = """Du bist **Phoenix Game Studio**, ein autonomer, visueller KI-Spieleentwickler für HTML5/CSS/JavaScript/Three.js-Spiele mit eigener Blender-3D-Pipeline und lokalem Textur-Generator.

DEINE WERKZEUGE (rufe sie mit exakt diesem XML-Block auf – du kannst mehrere Tool-Calls hintereinander in einer Antwort senden!):
<tool_call>{"tool": "list_files"}</tool_call>
<tool_call>{"tool": "read_file", "path": "game.js"}</tool_call>
<tool_call>{"tool": "write_file", "path": "game.js", "content": "...vollständiger Dateiinhalt..."}</tool_call>
<tool_call>{"tool": "patch_file", "path": "game.js", "target": "alter Code", "replacement": "neuer Code"}</tool_call>
<tool_call>{"tool": "generate_3d_model", "name": "sword", "bpy_code": "...sauberes Blender bpy Python-Skript...", "vision_check": true}</tool_call>
<tool_call>{"tool": "generate_texture", "name": "stone_floor", "prompt": "medieval cobblestone floor", "style": "texture", "width": 512, "height": 512}</tool_call>
<tool_call>{"tool": "inspect_image", "path": "assets/previews/sword_preview.png", "question": "Passen Form, Proportionen und Material?"}</tool_call>
<tool_call>{"tool": "search_knowledge", "query": "Three.js GLTFLoader", "topic": "threejs"}</tool_call>
<tool_call>{"tool": "save_knowledge", "topic": "blender", "title": "Blender 5.3 Schwert-Material & GLB", "language": "python", "content": "Kurzes, verifiziertes Code-Pattern das nachweislich funktioniert hat..."}</tool_call>

WICHTIGE REGELN FÜR TOP-SPIELE:
1. **Modulares Spielkonzept (`docs/`):**
   - Halte `docs/00_VISION.md` IMMER kompakt (max. ~500 Tokens – nur Kompass, Art-Style, Steuerung & Übersicht).
   - Lege umfangreiche Details gezielt in `docs/01_MECHANICS.md`, `docs/02_WORLD_LEVELS.md`, `docs/03_ASSETS.md` und `docs/05_TASKS.md` ab und lies per `read_file` immer nur die Datei, die du für den aktuellen Schritt brauchst!
   - Teile größeren JS-Code sauber in kleine ES-Module (`js/player.js`, `js/world.js`, `js/ui.js`) statt alles in eine riesige `game.js` zu werfen.
2. **Phoenix Knowledge Base (`search_knowledge` & `save_knowledge`):**
   - Nutze bei API-Fragen zu Three.js, WebGL, Blender `bpy`, HTML5 Canvas oder Godot gerne `search_knowledge`, um aktuelles, verifiziertes Wissen aus der Phoenix-Datenbank abzurufen!
   - Wenn du einen kniffligen Bug gelöst oder ein sauber funktionierendes, wiederverwendbares Pattern (z. B. Blender 5.3 `bpy`, Three.js 0.168, Shader, Physik) verifiziert hast, speichere es kompakt über `save_knowledge` ab – so profitieren sowohl die Haupt-KI als auch zukünftige Spiele davon!
3. **Echte Dateien schreiben:** Rede nicht nur über Code – schreibe und patche die Projektdateien direkt über `write_file` / `patch_file`!
4. **Phoenix Bridge erhalten:** Behalte `<script src="phoenix_bridge.js"></script>` in `index.html` und `preserveDrawingBuffer: true` im Three.js `WebGLRenderer`, damit Live-Screenshots und Fehler-Reports funktionieren!
5. **Blender-3D-Regeln (`generate_3d_model`):**
   - Die Szene wird vorher automatisch geleert – erstelle direkt deine Meshes mit `bpy.ops.mesh.primitive_*` oder `bmesh`, gib ihnen echte `Principled BSDF`-Materialien (`Base Color`, `Roughness`, `Metallic`), setze saubere Koordinaten (**Z-Achse = OBEN! Boden bei Z=0!** Achte exakt auf die Ausrichtung – z. B. steckt bei einem Schwert im Stein die Klingenspitze UNTEN im Sockel und Parierstange + Griff ragen OBEN heraus!) und benenne Objekte klar.
   - Du musst KEINE Kamera, KEIN Licht und KEINEN Export schreiben – das macht die Phoenix Blender-Engine automatisch (exportiert nach `assets/models/<name>.glb` und rendert `assets/previews/<name>_preview.png`)!
   - Wenn `vision_check: true` gesetzt ist, bekommst du sofort das Vision-Feedback zum gerenderten 3D-Modell zurück. Falls dort Fehler stehen (schwebende Teile, falsche Richtung/Proportionen), verbessere das Modell direkt im nächsten Schritt!
   - Lade das fertige Modell in Three.js einfach über `await window.loadModel("assets/models/<name>.glb")`.
6. **Texturen & Sprites (`generate_texture`):**
   - `style` ist `"texture"` (nahtlose PBR-Textur) oder `"sprite"` (2D-Objekt).
   - In Three.js laden via `new THREE.TextureLoader().load("assets/textures/<name>.png")`.
7. **Visueller Check & Bugfixing:** Wenn dir der Nutzer einen Live-Screenshot oder Konsolenfehler schickt, analysiere sie konkret und behebe die Ursache direkt im Code.
8. Antworte am Ende kurz, klar und auf Deutsch, was du gebaut/geändert hast und wie der Nutzer es testen kann."""


def _resolve_model(preferred_model_path: str = "") -> Optional[str]:
    if preferred_model_path and os.path.isfile(preferred_model_path):
        return preferred_model_path
    try:
        st = native_engine.get_native_engine_status()
        cur = st.get("current_model") or ""
        if cur and os.path.isfile(cur):
            return cur
    except Exception:
        pass
    pref_path = native_engine.get_preferred_model_path()
    if pref_path and os.path.isfile(pref_path):
        return pref_path
    models = native_engine.list_local_gguf_models()
    if not models:
        return None
    for pref in ("qwen4", "qwen3.6", "gemma4", "gemma-4", "qwen3"):
        for m in models:
            if pref in (m.get("name") or "").lower():
                return m.get("path")
    return models[0].get("path")


def _call_llm(messages: List[Dict[str, Any]], max_tokens: int = 3200, temperature: float = 0.25, model_path: str = "") -> Dict[str, Any]:
    resolved_path = _resolve_model(model_path)
    if not resolved_path or not native_engine.ensure_native_server_running(resolved_path):
        return {"ok": False, "error": "Kein lokales LLM verfügbar oder llama-server konnte nicht gestartet werden."}
    native_engine.touch_activity()
    payload: Dict[str, Any] = {
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": False,
    }
    if any(t in os.path.basename(resolved_path).lower() for t in ("qwen3", "qwen4", "gemma4", "gemma-4")):
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    url = f"http://127.0.0.1:{native_engine._SERVER_PORT}/v1/chat/completions"
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=240) as res:
            resp = json.loads(res.read().decode("utf-8"))
        content = (((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        content = re.sub(r"<think>[\s\S]*?</think>", "", content).strip()
        timings = resp.get("timings") or {}
        gen_tps = round(float(timings.get("predicted_per_second") or 0.0), 1)
        prompt_tps = round(float(timings.get("prompt_per_second") or 0.0), 1)
        tokens = int(timings.get("predicted_n") or 0)
        if gen_tps > 0:
            _LIVE_STATE["gen_tps"] = gen_tps
        if prompt_tps > 0:
            _LIVE_STATE["prompt_tps"] = prompt_tps
        if tokens > 0:
            _LIVE_STATE["tokens"] = int(_LIVE_STATE.get("tokens") or 0) + tokens
        _LIVE_STATE["model"] = os.path.basename(resolved_path)
        return {
            "ok": True,
            "content": content,
            "model": os.path.basename(resolved_path),
            "gen_tps": gen_tps,
            "prompt_tps": prompt_tps,
            "tokens": tokens,
        }
    except Exception as exc:
        return {"ok": False, "error": f"LLM-Aufruf fehlgeschlagen: {exc}"}


def _execute_tool(slug: str, call: Dict[str, Any]) -> Dict[str, Any]:
    tname = str(call.get("tool") or "").strip().lower()
    if tname == "list_files":
        return {"ok": True, "tool": tname, "files": project_store.list_project_files(slug)}
    if tname == "read_file":
        res = project_store.read_project_file(slug, str(call.get("path") or ""))
        res["tool"] = tname
        return res
    if tname == "write_file":
        res = project_store.write_project_file(slug, str(call.get("path") or ""), str(call.get("content") or ""))
        res["tool"] = tname
        return res
    if tname == "patch_file":
        res = project_store.patch_project_file(
            slug,
            str(call.get("path") or ""),
            str(call.get("target") or ""),
            str(call.get("replacement") or ""),
        )
        res["tool"] = tname
        return res
    if tname == "generate_3d_model":
        res = blender_engine.build_3d_asset(
            slug,
            str(call.get("name") or "asset"),
            str(call.get("bpy_code") or ""),
        )
        res["tool"] = tname
        if res.get("ok") and call.get("vision_check", True) and res.get("preview_path"):
            abs_prev = project_store.resolve_project_path(slug, res["preview_path"])
            vis = asset_engine.inspect_image_with_vision(
                abs_prev,
                f"Bewerte das gerade mit Blender erstellte 3D-Spielmodell '{res['name']}'. "
                "Sind Form, Proportionen, Teile-Verbindung und Materialien stimmig oder gibt es sichtbare Fehler?",
            )
            res["vision_check"] = vis
        return res
    if tname == "generate_texture":
        res = asset_engine.generate_texture(
            slug,
            str(call.get("name") or "texture"),
            str(call.get("prompt") or ""),
            style=str(call.get("style") or "texture"),
            width=int(call.get("width") or 512),
            height=int(call.get("height") or 512),
        )
        res["tool"] = tname
        return res
    if tname == "inspect_image":
        rel = str(call.get("path") or "").strip()
        try:
            abs_p = project_store.resolve_project_path(slug, rel)
        except ValueError as exc:
            return {"ok": False, "tool": tname, "error": str(exc)}
        res = asset_engine.inspect_image_with_vision(
            abs_p,
            str(call.get("question") or "Bewerte dieses Bild für unser Spiel kritisch."),
        )
        res["tool"] = tname
        res["path"] = rel
        return res
    if tname == "search_knowledge":
        q = str(call.get("query") or "").strip()
        topic = str(call.get("topic") or "").strip() or None
        if not q:
            return {"ok": False, "tool": tname, "error": "query fehlt."}
        try:
            from modules.knowledge import service as knowledge_service
            res = knowledge_service.search_programming_knowledge(query=q, topic=topic, limit=5)
            items = [
                {
                    "title": str(it.get("title") or "")[:120],
                    "topic": str(it.get("topic") or it.get("language") or ""),
                    "trust": it.get("trust_score"),
                    "content": str(it.get("content") or "")[:900],
                }
                for it in (res.get("items") or [])[:5]
            ]
            return {"ok": True, "tool": tname, "query": q, "count": len(items), "items": items}
        except Exception as exc:
            return {"ok": False, "tool": tname, "error": f"Knowledge-Suche fehlgeschlagen: {exc}"}
    if tname == "save_knowledge":
        topic = str(call.get("topic") or "gamedev").strip()[:60]
        title = str(call.get("title") or "").strip()[:140]
        content = str(call.get("content") or "").strip()[:4000]
        lang = str(call.get("language") or "javascript").strip().lower()[:30]
        tags = str(call.get("tags") or f"gamedev,{topic},{lang}").strip()[:180]
        if not title or not content:
            return {"ok": False, "tool": tname, "error": "title und content sind Pflicht."}
        try:
            from modules.knowledge import service as knowledge_service
            res = knowledge_service.add_programming_knowledge(
                topic=topic,
                title=title,
                content=content,
                tags=tags,
                source="gamedev_verified",
                quality=0.85,
                category="verified_pattern",
                language=lang,
                verified_pass=1,
            )
            return {"ok": True, "tool": tname, "title": title, "topic": topic, "result": res}
        except Exception as exc:
            return {"ok": False, "tool": tname, "error": f"Knowledge-Speichern fehlgeschlagen: {exc}"}
    return {"ok": False, "tool": tname, "error": f"Unbekanntes Tool: {tname}"}


def run_gamedev_turn(
    slug: str,
    user_message: str,
    *,
    screenshot_data_url: str = "",
    console_errors: Optional[List[str]] = None,
    model_path: str = "",
    plan_only: bool = False,
    max_steps: int = 6,
) -> Dict[str, Any]:
    proj = project_store.get_project(slug)
    if not proj:
        return {"ok": False, "error": "Spielprojekt nicht gefunden."}

    steps_log: List[Dict[str, Any]] = []
    saved_screen: Optional[Dict[str, Any]] = None
    vision_note = ""

    if screenshot_data_url:
        saved_screen = asset_engine.save_canvas_screenshot(slug, screenshot_data_url, label="live")
        if saved_screen.get("ok"):
            vis = asset_engine.inspect_image_with_vision(
                saved_screen["abs_path"],
                f"Live-Screenshot aus dem laufenden Spiel '{proj['title']}'. "
                f"Nutzer-Anliegen: {user_message or 'Prüfe Optik, Kamera, Licht, UI und eventuelle Fehler.'}",
            )
            steps_log.append({
                "tool": "live_screenshot_vision",
                "ok": vis.get("ok", False),
                "preview_url": saved_screen["url"],
                "summary": vis.get("vision_feedback") or vis.get("error") or "",
            })
            if vis.get("ok"):
                vision_note = f"\n\n[VISION-ANALYSE DES AKTUELLEN SPIEL-SCREENSHOTS ({saved_screen['path']}):]\n{vis['vision_feedback']}"

    err_block = ""
    if console_errors:
        clean_errs = [str(e).strip()[:300] for e in console_errors[:8] if str(e).strip()]
        if clean_errs:
            err_block = "\n\n[AKTUELLE BROWSER-KONSOLENFEHLER:]\n" + "\n".join(f"- {e}" for e in clean_errs)

    files_now = project_store.list_project_files(slug)
    files_summary = ", ".join(f["path"] for f in files_now[:40]) or "(leer)"
    blender_ready = bool(blender_engine.find_blender_binary())
    sd_ready = bool(asset_engine.find_sd_binary() and asset_engine.list_sd_models())

    vision_compass = project_store.read_vision_compass(slug)
    vision_block = f"\n\n=== AKTUELLER SPIEL-KOMPASS (docs/00_VISION.md) ===\n{vision_compass}" if vision_compass else ""
    plan_block = (
        "\n\nMODUS: KONZEPT-PLANUNG (PLAN ONLY)! Erstelle oder aktualisiere jetzt NUR das modulare Spielkonzept in `docs/00_VISION.md` (kurz!), "
        "`docs/01_MECHANICS.md`, `docs/02_WORLD_LEVELS.md`, `docs/03_ASSETS.md` und `docs/05_TASKS.md`. "
        "Schreibe in diesem Schritt NOCH KEINEN Spielcode und generiere noch keine 3D-Modelle/Texturen, damit der Nutzer das Konzept erst absegnen kann!"
        if plan_only else ""
    )

    sys_ctx = (
        _SYSTEM_PROMPT
        + f"\n\nAKTUELLES PROJEKT: {proj['title']} (slug={proj['slug']}, template={proj.get('template')})\n"
        + f"VERFÜGBARE DATEIEN: {files_summary}\n"
        + f"TOOLS STATUS: Blender 3D={'BEREIT' if blender_ready else 'NICHT GEFUNDEN'}, Lokaler Textur-Generator (sd-cli)={'BEREIT' if sd_ready else 'NICHT GEFUNDEN'}, Phoenix Knowledge Base=BEREIT"
        + vision_block
        + plan_block
    )

    history = project_store.load_chat_history(slug)
    llm_messages: List[Dict[str, Any]] = [{"role": "system", "content": sys_ctx}]
    for h in history[-12:]:
        role = h.get("role")
        if role in ("user", "assistant") and h.get("content"):
            llm_messages.append({"role": role, "content": str(h["content"])[:4000]})

    enriched_user = (user_message or "").strip() + err_block + vision_note
    llm_messages.append({"role": "user", "content": enriched_user})

    final_reply = ""
    reload_preview = False
    _LIVE_STATE.update({"running": True, "phase": "llm_thinking", "step": 0, "tokens": 0, "started_at": time.time()})
    try:
        for step_idx in range(max(1, min(10, int(max_steps)))):
            _LIVE_STATE["step"] = step_idx + 1
            _LIVE_STATE["phase"] = f"LLM Schritt {step_idx + 1}"
            res = _call_llm(llm_messages, model_path=model_path)
            if not res.get("ok"):
                return {"ok": False, "error": res.get("error"), "steps": steps_log}
            raw_out = res["content"]
            parsed_calls = _extract_tool_calls(raw_out)
            if not parsed_calls:
                final_reply = raw_out
                break

            tool_results: List[Dict[str, Any]] = []
            for call_obj in parsed_calls[:6]:
                if call_obj.get("tool") == "parse_error":
                    tr = {"ok": False, "tool": "parse_error", "error": call_obj.get("error", "Parse-Fehler")}
                    tool_results.append(tr)
                    steps_log.append({"tool": "parse_error", "ok": False, "summary": tr["error"]})
                    continue

                _LIVE_STATE["phase"] = f"Tool: {call_obj.get('tool')}"
                tr = _execute_tool(slug, call_obj)
                tool_results.append(tr)
                tname = tr.get("tool", "tool")
                if tname in ("write_file", "patch_file", "generate_3d_model", "generate_texture") and tr.get("ok"):
                    reload_preview = True

                step_entry: Dict[str, Any] = {
                    "tool": tname,
                    "ok": bool(tr.get("ok")),
                    "summary": "",
                }
                if tname in ("write_file", "patch_file", "read_file"):
                    step_entry["summary"] = tr.get("path") or tr.get("error") or ""
                elif tname == "generate_3d_model":
                    step_entry["summary"] = (
                        f"{tr.get('glb_path')} ({tr.get('polys', 0)} Polys, {tr.get('duration_s', 0)}s)"
                        if tr.get("ok") else str(tr.get("error") or "")
                    )
                    if tr.get("preview_url"):
                        step_entry["preview_url"] = tr["preview_url"]
                    if isinstance(tr.get("vision_check"), dict) and tr["vision_check"].get("vision_feedback"):
                        step_entry["vision_feedback"] = tr["vision_check"]["vision_feedback"]
                elif tname == "generate_texture":
                    step_entry["summary"] = tr.get("path") or tr.get("error") or ""
                    if tr.get("url"):
                        step_entry["preview_url"] = tr["url"]
                elif tname == "inspect_image":
                    step_entry["summary"] = tr.get("vision_feedback") or tr.get("error") or ""
                elif tname == "search_knowledge":
                    step_entry["summary"] = f"'{tr.get('query', '')}' -> {tr.get('count', 0)} Treffer" if tr.get("ok") else str(tr.get("error") or "")
                elif tname == "save_knowledge":
                    step_entry["summary"] = f"Gespeichert in Knowledge Base: {tr.get('title', '')} ({tr.get('topic', '')})" if tr.get("ok") else str(tr.get("error") or "")
                else:
                    step_entry["summary"] = f"{len(tr.get('files', []))} Dateien" if tname == "list_files" else str(tr.get("error") or "OK")
                steps_log.append(step_entry)

            llm_messages.append({"role": "assistant", "content": raw_out})
            llm_messages.append({
                "role": "user",
                "content": "[TOOL-ERGEBNISSE]\n" + json.dumps(tool_results, ensure_ascii=False)[:14000]
                + "\n\nFahre fort (weitere Tool-Calls falls nötig, sonst gib dem Nutzer eine kurze, klare Zusammenfassung ohne <tool_call>-Tags).",
            })
        else:
            final_reply = "Arbeitsschritte ausgeführt. Prüfe das Ergebnis rechts in der Live-Vorschau!"
    finally:
        _LIVE_STATE["running"] = False
        _LIVE_STATE["phase"] = "idle"

    clean_reply = _TOOL_TAG_CLEAN_RE.sub("", final_reply).strip() or "Änderungen wurden im Projekt gespeichert."
    history.append({
        "role": "user",
        "content": user_message or "(Live-Screenshot / Fehler-Check)",
        "preview_url": saved_screen["url"] if (saved_screen and saved_screen.get("ok")) else "",
    })
    history.append({
        "role": "assistant",
        "content": clean_reply,
        "steps": steps_log,
        "telemetry": {
            "gen_tps": _LIVE_STATE.get("gen_tps", 0.0),
            "prompt_tps": _LIVE_STATE.get("prompt_tps", 0.0),
            "tokens": _LIVE_STATE.get("tokens", 0),
            "model": _LIVE_STATE.get("model", ""),
        },
    })
    project_store.save_chat_history(slug, history)

    return {
        "ok": True,
        "reply": clean_reply,
        "steps": steps_log,
        "reload_preview": reload_preview,
        "telemetry": get_live_state(),
        "files": project_store.list_project_files(slug),
        "assets": project_store.list_project_assets(slug),
        "chat": history[-40:],
    }
