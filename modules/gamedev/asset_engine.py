"""
Local Vulkan Texture/Sprite Generator & Vision Self-Check Engine for Phoenix Game Studio.
- Generates textures, skyboxes & 2D sprites locally via stable-diffusion.cpp (sd-cli)
- Runs Vision inspection on Blender 3D previews or live in-game canvas screenshots
  via the active local llama-server (e.g. Gemma 4 Vision).
"""

from __future__ import annotations

import base64
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from typing import Any, Dict, List, Optional

from modules.llm import native_engine
from modules.gamedev import project_store

_BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_SD_LOCK = threading.Lock()


def find_sd_binary() -> Optional[str]:
    env_bin = os.environ.get("PHOENIX_SD_BIN", "").strip()
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    exe = "sd-cli.exe" if sys.platform == "win32" else "sd-cli"
    candidates = [
        os.path.join(_BASE_DIR, "modules", "gamedev", "bin_sd", exe),
        os.path.join(_BASE_DIR, "modules", "characters", "bin_sd", exe),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return shutil.which("sd-cli")


def _image_models_dir() -> str:
    return os.environ.get("PHOENIX_IMAGE_MODELS_DIR", r"C:\LLM Modelle\_images").strip() or r"C:\LLM Modelle\_images"


def list_sd_models() -> List[Dict[str, Any]]:
    mdir = _image_models_dir()
    if not os.path.isdir(mdir):
        return []
    out: List[Dict[str, Any]] = []
    for fn in sorted(os.listdir(mdir)):
        low = fn.lower()
        if low.endswith(".part"):
            continue
        if low.endswith((".safetensors", ".ckpt", ".gguf")):
            p = os.path.join(mdir, fn)
            out.append({"name": fn, "path": p})
    out.sort(key=lambda m: (0 if "chroma" in m["name"].lower() else 1, m["name"].lower()))
    return out


def _safe_tex_name(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (name or "").strip().lower()).strip("_")
    return (clean[:48] or f"tex_{int(time.time())}")


def generate_texture(
    slug: str,
    asset_name: str,
    prompt: str,
    *,
    style: str = "texture",
    width: int = 512,
    height: int = 512,
    steps: int = 16,
    seed: int = -1,
    model_name: str = "",
) -> Dict[str, Any]:
    sd_bin = find_sd_binary()
    if not sd_bin:
        return {"ok": False, "error": "Lokales sd-cli wurde nicht gefunden (setze PHOENIX_SD_BIN)."}
    models = list_sd_models()
    if not models:
        return {"ok": False, "error": f"Keine Bildmodelle in {_image_models_dir()} gefunden."}

    chosen = next((m for m in models if m["name"] == model_name), models[0])
    w = max(256, min(1024, (int(width) // 64) * 64))
    h = max(256, min(1024, (int(height) // 64) * 64))
    st = max(8, min(32, int(steps)))
    eff_seed = int(seed) if int(seed) >= 0 else random.randint(1, 2_000_000_000)

    prefix = ""
    if style == "texture":
        prefix = "seamless tileable game texture, flat top-down orthographic view, even lighting, no perspective distortion, PBR albedo, "
    elif style == "sprite":
        prefix = "clean 2D game sprite, centered single object, sharp silhouette, solid dark neutral background, game art asset, "
    full_prompt = prefix + (prompt or "").strip()
    neg = "blurry, watermark, signature, text, logo, frame, border, low quality, jpeg artifacts"

    safe_name = _safe_tex_name(asset_name)
    rel_path = f"assets/textures/{safe_name}.png"
    abs_path = project_store.resolve_project_path(slug, rel_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)

    with _SD_LOCK:
        # Unload LLM temporarily so 16GB/8GB Vulkan GPU has full VRAM for SD
        try:
            native_engine.unload_model()
            time.sleep(0.5)
        except Exception:
            pass

        mdir = _image_models_dir()
        chroma_dir = os.path.join(mdir, "_chroma_support")
        is_chroma = "chroma" in chosen["name"].lower()
        if is_chroma:
            vae_path = os.path.join(chroma_dir, "ae.safetensors")
            t5_candidates = [
                os.path.join(chroma_dir, fn)
                for fn in (os.listdir(chroma_dir) if os.path.isdir(chroma_dir) else [])
                if fn.lower().startswith("t5") and fn.lower().endswith((".gguf", ".safetensors"))
            ]
            if not os.path.isfile(vae_path) or not t5_candidates:
                return {"ok": False, "error": "Chroma Support-Dateien fehlen in _chroma_support."}
            cmd = [
                sd_bin,
                "--diffusion-model", chosen["path"],
                "--vae", vae_path,
                "--t5xxl", t5_candidates[0],
                "-p", full_prompt,
                "-n", neg,
                "-W", str(w),
                "-H", str(h),
                "--steps", str(st),
                "--cfg-scale", "4.0",
                "--sampling-method", "euler",
                "--vae-tiling",
                "-s", str(eff_seed),
                "-o", abs_path,
            ]
        else:
            cmd = [
                sd_bin,
                "-m", chosen["path"],
                "-p", full_prompt,
                "-n", neg,
                "-W", str(w),
                "-H", str(h),
                "--steps", str(st),
                "--cfg-scale", "6.5",
                "--sampling-method", "euler_a",
                "--vae-tiling",
                "-s", str(eff_seed),
                "-o", abs_path,
            ]

        creationflags = 0x08000000 if sys.platform == "win32" else 0
        t0 = time.time()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=360,
                creationflags=creationflags,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Textur-Generierung Timeout nach 360s."}
        dur = round(time.time() - t0, 1)

        if proc.returncode != 0 or not os.path.isfile(abs_path):
            tail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[-600:]
            return {"ok": False, "error": f"sd-cli Fehler (Code {proc.returncode}): {tail}"}

    project_store.touch_project(slug)
    return {
        "ok": True,
        "name": safe_name,
        "path": rel_path,
        "url": f"/gamedev_play/{project_store._safe_slug(slug)}/{rel_path}",
        "width": w,
        "height": h,
        "model": chosen["name"],
        "duration_s": dur,
    }


def save_canvas_screenshot(slug: str, data_url: str, label: str = "live") -> Dict[str, Any]:
    if not data_url or "," not in data_url:
        return {"ok": False, "error": "Ungültige Screenshot Data-URL."}
    header, b64 = data_url.split(",", 1)
    ext = "png" if "png" in header.lower() else "jpg"
    safe = _safe_tex_name(label)
    rel_path = f"assets/previews/screen_{safe}_{int(time.time())}.{ext}"
    abs_path = project_store.resolve_project_path(slug, rel_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with open(abs_path, "wb") as fp:
        fp.write(base64.b64decode(b64))
    project_store.touch_project(slug)
    return {
        "ok": True,
        "path": rel_path,
        "abs_path": abs_path,
        "url": f"/gamedev_play/{project_store._safe_slug(slug)}/{rel_path}",
    }


def find_vision_model_path() -> Optional[str]:
    """Finds a local GGUF model with a matching mmproj Vision projector."""
    try:
        st = native_engine.get_native_engine_status()
        cur = st.get("current_model") or ""
        if cur and os.path.isfile(cur) and native_engine.find_mmproj_for_model(cur):
            return cur
    except Exception:
        pass
    for m in native_engine.list_local_gguf_models():
        p = m.get("path") or ""
        if p and native_engine.find_mmproj_for_model(p):
            return p
    return None


def _resolve_active_model_path() -> Optional[str]:
    vis_p = find_vision_model_path()
    if vis_p:
        return vis_p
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
    return models[0].get("path") if models else None


def inspect_image_with_vision(
    image_abs_path: str,
    question: str = "Bewerte dieses 3D-Modell oder Spiel-Bild kritisch: Stimmen Proportionen, Beleuchtung, Kamera, Textur und Sichtbarkeit? Nenne konkrete Verbesserungen falls nötig.",
) -> Dict[str, Any]:
    if not os.path.isfile(image_abs_path):
        return {"ok": False, "error": f"Bild nicht gefunden: {image_abs_path}"}

    model_path = _resolve_active_model_path()
    if not model_path or not native_engine.ensure_native_server_running(model_path):
        return {"ok": False, "error": "Lokaler LLM-Server konnte nicht gestartet werden."}

    native_engine.touch_activity()
    with open(image_abs_path, "rb") as fp:
        b64 = base64.b64encode(fp.read()).decode("ascii")
    ext = "png" if image_abs_path.lower().endswith(".png") else "jpeg"
    data_uri = f"data:image/{ext};base64,{b64}"

    payload: Dict[str, Any] = {
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": question},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            }
        ],
        "max_tokens": 500,
        "temperature": 0.25,
        "stream": False,
    }
    if any(t in os.path.basename(model_path).lower() for t in ("qwen3", "qwen4", "gemma4", "gemma-4")):
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    url = f"http://127.0.0.1:{native_engine._SERVER_PORT}/v1/chat/completions"
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as res:
            resp = json.loads(res.read().decode("utf-8"))
        txt = (((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        txt = re.sub(r"<think>[\s\S]*?</think>", "", txt).strip()
        return {"ok": True, "vision_feedback": txt, "model": os.path.basename(model_path)}
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Vision-Check fehlgeschlagen (ist ein Vision-Modell wie Gemma 4 aktiv?): {exc}",
        }
