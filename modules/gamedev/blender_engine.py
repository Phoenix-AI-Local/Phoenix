"""
Headless Blender 3D Asset & Turnaround Preview Engine for Phoenix Game Studio.
Runs Blender (e.g. Blender 5.3) in --background mode to execute AI-authored bpy
scripts, export clean .glb models into the game project, and automatically render
a high-contrast 3/4 preview PNG so the Vision LLM can inspect its own 3D work!
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, Optional

from modules.gamedev import project_store


def find_blender_binary() -> Optional[str]:
    env_bin = os.environ.get("PHOENIX_BLENDER_BIN", "").strip()
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    in_path = shutil.which("blender")
    if in_path:
        return in_path
    if sys.platform == "win32":
        candidates = sorted(
            glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"),
            reverse=True,
        )
        for c in candidates:
            if os.path.isfile(c):
                return c
    return None


def _safe_asset_name(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (name or "").strip().lower()).strip("_")
    return (clean[:48] or f"model_{int(time.time())}")


_BLENDER_WRAPPER_TEMPLATE = r'''
import bpy
import bmesh
import math
import json
import os
import sys
from mathutils import Vector

# 1. Clean empty scene
bpy.ops.wm.read_factory_settings(use_empty=True)

# 2. Execute AI-generated bpy modeling code
USER_CODE = {user_code_repr}
exec_globals = {{"bpy": bpy, "bmesh": bmesh, "math": math, "Vector": Vector}}
exec(USER_CODE, exec_globals)

# 3. Collect all created mesh objects & compute bounding box
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
stats = {{"mesh_count": len(meshes), "verts": 0, "polys": 0}}
if not meshes:
    with open({meta_out_repr}, "w", encoding="utf-8") as fp:
        json.dump({{"ok": False, "error": "Skript hat kein Mesh-Objekt erstellt."}}, fp)
    sys.exit(0)

bpy.context.view_layer.update()
min_v = Vector((1e9, 1e9, 1e9))
max_v = Vector((-1e9, -1e9, -1e9))
for obj in meshes:
    stats["verts"] += len(obj.data.vertices)
    stats["polys"] += len(obj.data.polygons)
    for corner in obj.bound_box:
        wc = obj.matrix_world @ Vector(corner)
        min_v.x = min(min_v.x, wc.x)
        min_v.y = min(min_v.y, wc.y)
        min_v.z = min(min_v.z, wc.z)
        max_v.x = max(max_v.x, wc.x)
        max_v.y = max(max_v.y, wc.y)
        max_v.z = max(max_v.z, wc.z)

center = (min_v + max_v) * 0.5
size = max_v - min_v
radius = max(size.length * 0.5, 0.5)

# 4. Export GLB (only scene meshes/armatures/materials)
os.makedirs(os.path.dirname({glb_out_repr}), exist_ok=True)
bpy.ops.export_scene.gltf(
    filepath={glb_out_repr},
    export_format="GLB",
    export_apply=True,
)

# 5. Auto-setup 3-point lighting & camera for Vision self-check screenshot
scene = bpy.context.scene
# Choose fastest available engine across Blender 4.x / 5.x
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES"):
    try:
        scene.render.engine = eng
        break
    except Exception:
        continue

scene.render.resolution_x = 768
scene.render.resolution_y = 768
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"

if not scene.world:
    scene.world = bpy.data.worlds.new("PreviewWorld")
scene.world.use_nodes = True
bg = scene.world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.07, 0.10, 0.16, 1.0)
    bg.inputs[1].default_value = 0.7

# Key, Fill, Rim lights
def add_light(name, ltype, energy, loc):
    ldata = bpy.data.lights.new(name=name, type=ltype)
    ldata.energy = energy
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    scene.collection.objects.link(lobj)
    lobj.location = loc
    direction = center - Vector(loc)
    lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

dist = radius * 2.8
add_light("KeyLight", "AREA", max(120.0, dist * dist * 18.0), (center.x + dist, center.y - dist, center.z + dist * 0.9))
add_light("FillLight", "AREA", max(50.0, dist * dist * 7.0), (center.x - dist, center.y - dist * 0.6, center.z + dist * 0.4))
add_light("RimLight", "AREA", max(80.0, dist * dist * 10.0), (center.x, center.y + dist, center.z + dist * 0.8))

# Camera framing 3/4 view
cam_data = bpy.data.cameras.new("PreviewCam")
cam_data.lens = 42
cam_obj = bpy.data.objects.new("PreviewCam", cam_data)
scene.collection.objects.link(cam_obj)
cam_loc = Vector((center.x + dist * 0.85, center.y - dist * 1.15, center.z + dist * 0.55))
cam_obj.location = cam_loc
cam_obj.rotation_euler = (center - cam_loc).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam_obj

os.makedirs(os.path.dirname({preview_out_repr}), exist_ok=True)
scene.render.filepath = {preview_out_repr}
bpy.ops.render.render(write_still=True)

stats["ok"] = True
stats["size"] = [round(size.x, 3), round(size.y, 3), round(size.z, 3)]
with open({meta_out_repr}, "w", encoding="utf-8") as fp:
    json.dump(stats, fp)
'''


def build_3d_asset(slug: str, asset_name: str, bpy_code: str, timeout: int = 120) -> Dict[str, Any]:
    blender_bin = find_blender_binary()
    if not blender_bin:
        return {"ok": False, "error": "Blender wurde nicht gefunden (installiere Blender oder setze PHOENIX_BLENDER_BIN)."}

    safe_name = _safe_asset_name(asset_name)
    glb_rel = f"assets/models/{safe_name}.glb"
    preview_rel = f"assets/previews/{safe_name}_preview.png"
    glb_abs = project_store.resolve_project_path(slug, glb_rel)
    preview_abs = project_store.resolve_project_path(slug, preview_rel)

    with tempfile.TemporaryDirectory(prefix="phoenix_blender_") as tmpdir:
        script_path = os.path.join(tmpdir, "build_asset.py")
        meta_out = os.path.join(tmpdir, "result.json")
        wrapper = _BLENDER_WRAPPER_TEMPLATE.format(
            user_code_repr=repr(bpy_code or ""),
            glb_out_repr=repr(glb_abs),
            preview_out_repr=repr(preview_abs),
            meta_out_repr=repr(meta_out),
        )
        with open(script_path, "w", encoding="utf-8") as fp:
            fp.write(wrapper)

        creationflags = 0x08000000 if sys.platform == "win32" else 0
        t0 = time.time()
        try:
            proc = subprocess.run(
                [blender_bin, "--background", "--python-exit-code", "1", "--python", script_path],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=timeout,
                creationflags=creationflags,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Blender-Build Timeout nach {timeout}s."}
        dur = round(time.time() - t0, 2)

        meta: Dict[str, Any] = {}
        if os.path.isfile(meta_out):
            try:
                with open(meta_out, "r", encoding="utf-8") as fp:
                    meta = json.load(fp)
            except Exception:
                pass

        if proc.returncode != 0 or not meta.get("ok") or not os.path.isfile(glb_abs):
            tail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[-900:]
            return {
                "ok": False,
                "error": meta.get("error") or f"Blender-Fehler (Code {proc.returncode}): {tail}",
                "duration_s": dur,
            }

        project_store.touch_project(slug)
        return {
            "ok": True,
            "name": safe_name,
            "glb_path": glb_rel,
            "glb_url": f"/gamedev_play/{project_store._safe_slug(slug)}/{glb_rel}",
            "preview_path": preview_rel if os.path.isfile(preview_abs) else "",
            "preview_url": f"/gamedev_play/{project_store._safe_slug(slug)}/{preview_rel}" if os.path.isfile(preview_abs) else "",
            "verts": meta.get("verts", 0),
            "polys": meta.get("polys", 0),
            "mesh_count": meta.get("mesh_count", 0),
            "size": meta.get("size", []),
            "duration_s": dur,
        }
