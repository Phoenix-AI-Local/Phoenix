"""
Project & file storage for Phoenix Game Studio.
Stores game projects cleanly in data/gamedev/projects/<slug>/ with strict
path-traversal protection, 2D/3D starter templates, and per-project chat history.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from typing import Any, Dict, List, Optional

_BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GAMEDEV_DATA_DIR = os.path.join(_BASE_DIR, "data", "gamedev")
PROJECTS_DIR = os.path.join(GAMEDEV_DATA_DIR, "projects")

_PHOENIX_BRIDGE_JS = """// Phoenix Game Studio Bridge: forwards console errors & supports live Vision screenshots
(function () {
    function send(type, payload) {
        try {
            if (window.parent && window.parent !== window) {
                window.parent.postMessage({ source: "phoenix-gamedev", type, payload }, "*");
            }
        } catch (e) {}
    }
    window.addEventListener("error", function (ev) {
        send("error", { message: ev.message || String(ev.error || "Unknown error"), line: ev.lineno || 0, file: ev.filename || "" });
    });
    window.addEventListener("unhandledrejection", function (ev) {
        send("error", { message: "Unhandled Promise: " + String(ev.reason || "Unknown"), line: 0, file: "" });
    });
    const origErr = console.error;
    console.error = function () {
        try {
            const msg = Array.from(arguments).map(a => typeof a === "object" ? JSON.stringify(a) : String(a)).join(" ");
            send("error", { message: msg, line: 0, file: "console.error" });
        } catch (e) {}
        return origErr.apply(console, arguments);
    };
    window.addEventListener("message", function (ev) {
        const d = ev.data || {};
        if (d.type === "phoenix_capture_screenshot") {
            try {
                const canvas = document.querySelector("canvas");
                if (!canvas) {
                    send("screenshot_error", { error: "Kein <canvas>-Element gefunden." });
                    return;
                }
                const dataUrl = canvas.toDataURL("image/png");
                send("screenshot", { dataUrl, requestId: d.requestId || "" });
            } catch (err) {
                send("screenshot_error", { error: String(err), requestId: d.requestId || "" });
            }
        }
    });
    send("ready", { title: document.title || "Phoenix Game" });
})();
"""

_TEMPLATE_3D_INDEX = """<!doctype html>
<html lang="de">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <link rel="stylesheet" href="style.css">
    <script src="phoenix_bridge.js"></script>
    <script type="importmap">
    {{
        "imports": {{
            "three": "https://cdn.jsdelivr.net/npm/three@0.168.0/build/three.module.js",
            "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.168.0/examples/jsm/"
        }}
    }}
    </script>
</head>
<body>
    <div id="hud">
        <div class="hud-title">{title}</div>
        <div id="hud-info">WASD zum Bewegen · Maus zum Umschauen</div>
    </div>
    <script type="module" src="game.js"></script>
</body>
</html>
"""

_TEMPLATE_3D_CSS = """* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 100%; height: 100%; overflow: hidden; background: #090d16; font-family: system-ui, -apple-system, sans-serif; color: #f8fafc; }
canvas { display: block; width: 100vw; height: 100vh; }
#hud {
    position: fixed; top: 14px; left: 14px; z-index: 10;
    background: rgba(15, 23, 42, 0.72); border: 1px solid rgba(56, 189, 248, 0.35);
    backdrop-filter: blur(8px); padding: 10px 14px; border-radius: 10px;
    pointer-events: none;
}
.hud-title { font-weight: 700; font-size: 0.95rem; color: #38bdf8; }
#hud-info { font-size: 0.78rem; color: #cbd5e1; margin-top: 3px; }
"""

_TEMPLATE_3D_JS = """import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0b1220);
scene.fog = new THREE.FogExp2(0x0b1220, 0.025);

const camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 200);
camera.position.set(0, 4, 8);

// preserveDrawingBuffer: true is required so Phoenix Vision can capture live screenshots!
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.shadowMap.enabled = true;
document.body.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.target.set(0, 1, 0);

// Lighting
scene.add(new THREE.HemisphereLight(0x88ccff, 0x1e293b, 0.8));
const sun = new THREE.DirectionalLight(0xfff5e4, 1.4);
sun.position.set(8, 14, 6);
sun.castShadow = true;
scene.add(sun);

// Ground + Grid
const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(60, 60),
    new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.85 })
);
ground.rotation.x = -Math.PI / 2;
ground.receiveShadow = true;
scene.add(ground);
scene.add(new THREE.GridHelper(60, 60, 0x38bdf8, 0x1e293b));

// Starter placeholder crystal
const crystal = new THREE.Mesh(
    new THREE.OctahedronGeometry(1.1, 0),
    new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.35, roughness: 0.2, emissive: 0x0ea5e9, emissiveIntensity: 0.25 })
);
crystal.position.y = 1.6;
crystal.castShadow = true;
scene.add(crystal);

// Helper for loading Blender-generated GLB models from assets/models/
const gltfLoader = new GLTFLoader();
window.loadModel = (relPath) => new Promise((resolve, reject) => {
    gltfLoader.load(relPath, (gltf) => resolve(gltf.scene), undefined, reject);
});

window.addEventListener("resize", () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
});

const clock = new THREE.Clock();
function animate() {
    requestAnimationFrame(animate);
    const dt = clock.getDelta();
    crystal.rotation.y += dt * 0.9;
    crystal.position.y = 1.6 + Math.sin(clock.elapsedTime * 2) * 0.2;
    controls.update();
    renderer.render(scene, camera);
}
animate();
"""

_TEMPLATE_2D_INDEX = """<!doctype html>
<html lang="de">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <link rel="stylesheet" href="style.css">
    <script src="phoenix_bridge.js"></script>
</head>
<body>
    <canvas id="game-canvas"></canvas>
    <div id="hud">
        <div class="hud-title">{title}</div>
        <div id="hud-info">WASD / Pfeiltasten zum Bewegen</div>
    </div>
    <script src="game.js"></script>
</body>
</html>
"""

_TEMPLATE_2D_JS = """const canvas = document.getElementById("game-canvas");
const ctx = canvas.getContext("2d");

function resize() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
}
window.addEventListener("resize", resize);
resize();

const keys = {};
window.addEventListener("keydown", (e) => { keys[e.key.toLowerCase()] = true; });
window.addEventListener("keyup", (e) => { keys[e.key.toLowerCase()] = false; });

const player = { x: canvas.width / 2, y: canvas.height / 2, r: 20, speed: 280 };
let last = performance.now();

function loop(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;

    if (keys["w"] || keys["arrowup"]) player.y -= player.speed * dt;
    if (keys["s"] || keys["arrowdown"]) player.y += player.speed * dt;
    if (keys["a"] || keys["arrowleft"]) player.x -= player.speed * dt;
    if (keys["d"] || keys["arrowright"]) player.x += player.speed * dt;

    ctx.fillStyle = "#0b1220";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    // Subtle grid
    ctx.strokeStyle = "rgba(56, 189, 248, 0.08)";
    ctx.lineWidth = 1;
    for (let x = 0; x < canvas.width; x += 48) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, canvas.height); ctx.stroke(); }
    for (let y = 0; y < canvas.height; y += 48) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(canvas.width, y); ctx.stroke(); }

    // Player
    ctx.beginPath();
    ctx.arc(player.x, player.y, player.r, 0, Math.PI * 2);
    ctx.fillStyle = "#38bdf8";
    ctx.fill();
    ctx.lineWidth = 3;
    ctx.strokeStyle = "#e0f2fe";
    ctx.stroke();

    requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
"""


_TEMPLATE_DOC_VISION = """# {title} – Vision & Kompass (Kurzfassung, max. ~500 Tokens)

- **Genre:** (z. B. 3D Action-Adventure / 2D Top-Down Roguelite)
- **Kern-Loop:** (Was macht der Spieler in 30 Sekunden? Ziel, Sieg, Niederlage)
- **Art-Style & Farbpalette:** (z. B. Low-Poly Dark Fantasy, warme Fackeln, kühler Nebel – verbindlich für Blender & Texturen!)
- **Kamera & Steuerung:** (z. B. Third-Person, WASD, Maus, Leertaste)

## Detail-Dokumente (nur bei Bedarf per read_file laden!)
- `docs/01_MECHANICS.md` – Gameplay, Physik, Werte, HUD
- `docs/02_WORLD_LEVELS.md` – Welt, Level-Aufbau, Gegner
- `docs/03_ASSETS.md` – 3D-Modelle (Blender), Texturen (SD) & Audio-Checkliste
- `docs/05_TASKS.md` – Meilensteine & nächste Arbeitspakete
"""

_TEMPLATE_DOC_MECHANICS = """# 01 – Spielmechaniken & Steuerung

- **Bewegung & Kamera:** (Noch festlegen)
- **Interaktionen / Kampf:** (Noch festlegen)
- **HUD & UI:** (Noch festlegen)
"""

_TEMPLATE_DOC_WORLD = """# 02 – Welt, Level & Gegner

- **Start-Gebiet:** (Noch festlegen)
- **Zonen / Level:** (Noch festlegen)
- **Gegner / Hindernisse:** (Noch festlegen)
"""

_TEMPLATE_DOC_ASSETS = """# 03 – Asset-Checkliste (3D, Texturen & Audio)

## 3D-Modelle (Blender -> assets/models/*.glb)
- [ ] (Noch offen)

## Texturen & Sprites (SD -> assets/textures/*.png)
- [ ] (Noch offen)

## Audio / SFX
- [ ] (Noch offen)
"""

_TEMPLATE_DOC_TASKS = """# 05 – Meilensteine & Aufgaben

- [ ] Phase 1: Spielkonzept (`docs/`) finalisieren
- [ ] Phase 2: Grundsteuerung, Kamera & Test-Arena
- [ ] Phase 3: Kern-Assets (Blender 3D + Texturen)
- [ ] Phase 4: Gameplay-Loop, Win/Lose & HUD-Polish
"""


def _safe_slug(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (name or "").strip().lower()).strip("_")
    return (slug[:48] or f"game_{int(time.time())}")


def _ensure_dirs() -> None:
    os.makedirs(PROJECTS_DIR, exist_ok=True)


def project_dir(slug: str) -> str:
    _ensure_dirs()
    safe = _safe_slug(slug)
    return os.path.join(PROJECTS_DIR, safe)


def resolve_project_path(slug: str, rel_path: str) -> str:
    root = os.path.abspath(project_dir(slug))
    clean_rel = (rel_path or "").replace("\\", "/").lstrip("/")
    target = os.path.abspath(os.path.join(root, clean_rel))
    if target != root and not target.startswith(root + os.sep):
        raise ValueError("Ungültiger Dateipfad außerhalb des Spielprojekts.")
    return target


def _meta_path(slug: str) -> str:
    return os.path.join(project_dir(slug), ".phoenix_game.json")


def _chat_path(slug: str) -> str:
    return os.path.join(project_dir(slug), ".phoenix_chat.json")


def _write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def list_projects() -> List[Dict[str, Any]]:
    _ensure_dirs()
    out: List[Dict[str, Any]] = []
    for entry in sorted(os.listdir(PROJECTS_DIR)):
        pdir = os.path.join(PROJECTS_DIR, entry)
        if not os.path.isdir(pdir):
            continue
        meta_file = os.path.join(pdir, ".phoenix_game.json")
        meta: Dict[str, Any] = {
            "slug": entry,
            "title": entry,
            "template": "web_3d",
            "created_at": os.path.getmtime(pdir),
            "updated_at": os.path.getmtime(pdir),
        }
        if os.path.isfile(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as fp:
                    loaded = json.load(fp)
                    if isinstance(loaded, dict):
                        meta.update(loaded)
            except Exception:
                pass
        meta["slug"] = entry
        out.append(meta)
    out.sort(key=lambda x: float(x.get("updated_at") or 0), reverse=True)
    return out


def get_project(slug: str) -> Optional[Dict[str, Any]]:
    pdir = project_dir(slug)
    if not os.path.isdir(pdir):
        return None
    meta_file = _meta_path(slug)
    meta: Dict[str, Any] = {"slug": _safe_slug(slug), "title": slug, "template": "web_3d"}
    if os.path.isfile(meta_file):
        try:
            with open(meta_file, "r", encoding="utf-8") as fp:
                meta.update(json.load(fp))
        except Exception:
            pass
    meta["slug"] = os.path.basename(pdir)
    return meta


def create_project(title: str, template: str = "web_3d", description: str = "") -> Dict[str, Any]:
    _ensure_dirs()
    clean_title = (title or "").strip() or "Neues Spiel"
    slug = _safe_slug(clean_title)
    pdir = project_dir(slug)
    if os.path.exists(pdir):
        slug = f"{slug}_{int(time.time()) % 10000}"
        pdir = project_dir(slug)

    os.makedirs(os.path.join(pdir, "assets", "models"), exist_ok=True)
    os.makedirs(os.path.join(pdir, "assets", "textures"), exist_ok=True)
    os.makedirs(os.path.join(pdir, "assets", "previews"), exist_ok=True)
    os.makedirs(os.path.join(pdir, "assets", "audio"), exist_ok=True)
    os.makedirs(os.path.join(pdir, "docs"), exist_ok=True)

    tmpl = "web_2d" if template == "web_2d" else "web_3d"
    now = time.time()
    meta = {
        "slug": slug,
        "title": clean_title,
        "template": tmpl,
        "description": (description or "").strip(),
        "created_at": now,
        "updated_at": now,
    }
    _write_json(_meta_path(slug), meta)

    write_project_file(slug, "phoenix_bridge.js", _PHOENIX_BRIDGE_JS)
    write_project_file(slug, "style.css", _TEMPLATE_3D_CSS)
    if tmpl == "web_2d":
        write_project_file(slug, "index.html", _TEMPLATE_2D_INDEX.format(title=clean_title))
        write_project_file(slug, "game.js", _TEMPLATE_2D_JS)
    else:
        write_project_file(slug, "index.html", _TEMPLATE_3D_INDEX.format(title=clean_title))
        write_project_file(slug, "game.js", _TEMPLATE_3D_JS)

    write_project_file(slug, "docs/00_VISION.md", _TEMPLATE_DOC_VISION.format(title=clean_title))
    write_project_file(slug, "docs/01_MECHANICS.md", _TEMPLATE_DOC_MECHANICS)
    write_project_file(slug, "docs/02_WORLD_LEVELS.md", _TEMPLATE_DOC_WORLD)
    write_project_file(slug, "docs/03_ASSETS.md", _TEMPLATE_DOC_ASSETS)
    write_project_file(slug, "docs/05_TASKS.md", _TEMPLATE_DOC_TASKS)

    save_chat_history(slug, [])
    return meta


def read_vision_compass(slug: str, max_chars: int = 2400) -> str:
    res = read_project_file(slug, "docs/00_VISION.md", max_chars=max_chars)
    if res.get("ok"):
        return str(res.get("content") or "").strip()
    return ""


def delete_project(slug: str) -> bool:
    pdir = project_dir(slug)
    if not os.path.isdir(pdir):
        return False
    shutil.rmtree(pdir, ignore_errors=True)
    return True


def touch_project(slug: str) -> None:
    meta = get_project(slug)
    if meta:
        meta["updated_at"] = time.time()
        _write_json(_meta_path(slug), meta)


def list_project_files(slug: str) -> List[Dict[str, Any]]:
    root = os.path.abspath(project_dir(slug))
    if not os.path.isdir(root):
        return []
    out: List[Dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in sorted(filenames):
            if fn.startswith(".phoenix_"):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace("\\", "/")
            try:
                sz = os.path.getsize(full)
            except Exception:
                sz = 0
            out.append({"path": rel, "size": sz})
    return out


def list_project_assets(slug: str) -> Dict[str, List[Dict[str, Any]]]:
    files = list_project_files(slug)
    models: List[Dict[str, Any]] = []
    textures: List[Dict[str, Any]] = []
    previews: List[Dict[str, Any]] = []
    audio: List[Dict[str, Any]] = []
    for f in files:
        p = f["path"]
        low = p.lower()
        item = {
            "path": p,
            "name": os.path.basename(p),
            "size": f["size"],
            "url": f"/gamedev_play/{_safe_slug(slug)}/{p}",
        }
        if low.endswith((".glb", ".gltf", ".obj")):
            models.append(item)
        elif p.startswith("assets/previews/") and low.endswith((".png", ".jpg", ".jpeg", ".webp")):
            previews.append(item)
        elif low.endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")):
            textures.append(item)
        elif low.endswith((".wav", ".mp3", ".ogg")):
            audio.append(item)
    return {"models": models, "textures": textures, "previews": previews, "audio": audio}


def read_project_file(slug: str, rel_path: str, max_chars: int = 40000) -> Dict[str, Any]:
    try:
        full = resolve_project_path(slug, rel_path)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not os.path.isfile(full):
        return {"ok": False, "error": f"Datei nicht gefunden: {rel_path}"}
    try:
        with open(full, "r", encoding="utf-8", errors="replace") as fp:
            text = fp.read()
        truncated = len(text) > max_chars
        return {"ok": True, "path": rel_path, "content": text[:max_chars], "truncated": truncated, "total_chars": len(text)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def write_project_file(slug: str, rel_path: str, content: str) -> Dict[str, Any]:
    try:
        full = resolve_project_path(slug, rel_path)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    try:
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fp:
            fp.write(content)
        touch_project(slug)
        return {"ok": True, "path": rel_path.replace("\\", "/"), "bytes": len(content.encode("utf-8"))}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def patch_project_file(slug: str, rel_path: str, target: str, replacement: str) -> Dict[str, Any]:
    rd = read_project_file(slug, rel_path, max_chars=250000)
    if not rd.get("ok"):
        return rd
    src = rd["content"]
    if not target or target not in src:
        return {"ok": False, "error": f"Target-Text in {rel_path} nicht gefunden."}
    updated = src.replace(target, replacement, 1)
    return write_project_file(slug, rel_path, updated)


def load_chat_history(slug: str) -> List[Dict[str, Any]]:
    p = _chat_path(slug)
    if not os.path.isfile(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as fp:
            data = json.load(fp)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_chat_history(slug: str, messages: List[Dict[str, Any]]) -> None:
    _write_json(_chat_path(slug), messages[-80:])
