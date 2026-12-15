import os
from typing import Dict, List, Set


BLOCKED_DIRS: Set[str] = {
    "__pycache__",
    ".git",
    "venv",
    "node_modules",
}


IMMUTABLE_FILES: Set[str] = {
    "CONSTITUTION.md",
    "constitution.md",
    "modules/coder/workspace.py",
    "modules/coder/patching.py",
    "modules/agent/autodraft.py",
}


def assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def is_subpath(path: str, base: str) -> bool:
    try:
        return os.path.commonpath([path, base]) == base
    except ValueError:
        return False


def is_path_immutable(abs_path: str, root: str) -> bool:
    rel = os.path.relpath(abs_path, root).replace("\\", "/").strip().lower()
    for imm in IMMUTABLE_FILES:
        if rel == imm.lower() or rel.endswith("/" + imm.lower()):
            return True
    return False


def is_path_allowed(abs_path: str, root: str, for_write: bool = False) -> bool:
    if not is_subpath(abs_path, root):
        return False

    rel = os.path.relpath(abs_path, root)
    parts = rel.split(os.sep)
    for part in parts:
        if part in BLOCKED_DIRS:
            return False

    if for_write and is_path_immutable(abs_path, root):
        return False

    return True


def resolve_target(target_path: str, for_write: bool = False) -> Dict:
    root = assistant_root()
    rel = (target_path or ".").strip()
    abs_path = os.path.abspath(os.path.join(root, rel))

    if for_write and is_path_immutable(abs_path, root):
        return {"ok": False, "error": "SECURITY VIOLATION: Target file is protected by Phoenix Constitution and cannot be modified by AI"}

    if not is_path_allowed(abs_path, root, for_write=for_write):
        return {"ok": False, "error": "path is outside allowed workspace scope or is blocked"}

    return {"ok": True, "root": root, "rel": rel, "abs_path": abs_path}


def looks_binary(data: bytes) -> bool:
    return b"\x00" in data


def read_text(abs_path: str) -> Dict:
    try:
        with open(abs_path, "rb") as f:
            raw = f.read()
        if looks_binary(raw):
            return {"ok": False, "error": "binary file is not supported"}
        return {"ok": True, "text": raw.decode("utf-8")}
    except UnicodeDecodeError:
        return {"ok": False, "error": "only utf-8 text files are supported"}
    except FileNotFoundError:
        return {"ok": False, "error": f"file not found: {abs_path}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def iter_files(base_dir: str):
    for current_root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if d not in BLOCKED_DIRS]
        for name in files:
            yield os.path.join(current_root, name)


def analyze_workspace(query: str = "", root_path: str = ".", limit: int = 200) -> Dict:
    resolved = resolve_target(root_path)
    if not resolved["ok"]:
        return resolved

    abs_root = resolved["abs_path"]
    workspace_root = resolved["root"]
    q = (query or "").strip().lower()
    lim = max(1, min(int(limit or 200), 1000))

    if not os.path.exists(abs_root):
        return {"ok": False, "error": "target root does not exist"}

    if os.path.isfile(abs_root):
        read = read_text(abs_root)
        if not read["ok"]:
            return read
        rel_file = os.path.relpath(abs_root, workspace_root)
        content = read["text"]
        return {
            "ok": True,
            "root_path": os.path.relpath(abs_root, workspace_root),
            "summary": {
                "files_scanned": 1,
                "matches_found": 1 if q and q in content.lower() else 0,
            },
            "matches": [{"file": rel_file, "line_count": content.count("\n") + 1}] if (not q or q in content.lower()) else [],
        }

    files_scanned = 0
    matches: List[Dict] = []

    for path in iter_files(abs_root):
        files_scanned += 1
        if len(matches) >= lim:
            break

        read = read_text(path)
        if not read["ok"]:
            continue

        text = read["text"]
        if q and q not in text.lower():
            continue

        rel = os.path.relpath(path, workspace_root)
        lines = text.splitlines()
        snippet = None

        if q:
            for idx, line in enumerate(lines, start=1):
                if q in line.lower():
                    snippet = {"line": idx, "text": line[:220]}
                    break

        matches.append(
            {
                "file": rel,
                "line_count": len(lines),
                "first_match": snippet,
            }
        )

    return {
        "ok": True,
        "root_path": os.path.relpath(abs_root, workspace_root),
        "summary": {
            "files_scanned": files_scanned,
            "matches_found": len(matches),
        },
        "matches": matches,
    }


def list_workspace_files(
    root_path: str = ".",
    limit: int = 2000,
    query: str = "",
    suffix: str = "",
) -> Dict:
    resolved = resolve_target(root_path)
    if not resolved["ok"]:
        return resolved

    abs_root = resolved["abs_path"]
    workspace_root = resolved["root"]
    lim = max(1, min(int(limit or 2000), 20000))
    q = (query or "").strip().lower()
    sfx = (suffix or "").strip().lower()

    if not os.path.exists(abs_root):
        return {"ok": False, "error": "target root does not exist"}

    if os.path.isfile(abs_root):
        rel = os.path.relpath(abs_root, workspace_root)
        if q and q not in rel.lower():
            return {"ok": True, "items": [], "count": 0}
        if sfx and not rel.lower().endswith(sfx):
            return {"ok": True, "items": [], "count": 0}
        return {"ok": True, "items": [rel], "count": 1}

    items: List[str] = []
    for path in iter_files(abs_root):
        rel = os.path.relpath(path, workspace_root)
        low = rel.lower()
        if q and q not in low:
            continue
        if sfx and not low.endswith(sfx):
            continue
        items.append(rel.replace("\\", "/"))
        if len(items) >= lim:
            break

    items.sort()
    return {"ok": True, "items": items, "count": len(items)}


def create_snapshot_backup(label: str = "pre_patch") -> Dict:
    import zipfile
    import time
    root = assistant_root()
    backups_dir = os.path.join(root, "backups")
    os.makedirs(backups_dir, exist_ok=True)

    ts = time.strftime("%Y%m%d_%H%M%S")
    san_label = "".join(c if c.isalnum() else "_" for c in str(label or "pre_patch"))
    zip_filename = f"snapshot_{ts}_{san_label}.zip"
    zip_path = os.path.join(backups_dir, zip_filename)

    ignored_top = {"__pycache__", ".git", "venv", ".venv", "backups", "data", "logs", "models", "dist", "installer"}
    file_count = 0

    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for current_root, dirs, files in os.walk(root):
                rel_dir = os.path.relpath(current_root, root)
                top_dir = rel_dir.split(os.sep)[0]
                if top_dir in ignored_top:
                    dirs[:] = []
                    continue
                dirs[:] = [d for d in dirs if d not in ignored_top]

                for f in files:
                    full_path = os.path.join(current_root, f)
                    arcname = os.path.relpath(full_path, root)
                    zf.write(full_path, arcname)
                    file_count += 1

        size_kb = round(os.path.getsize(zip_path) / 1024, 2)
        return {
            "ok": True,
            "backup_name": zip_filename,
            "backup_path": zip_path,
            "file_count": file_count,
            "size_kb": size_kb,
            "created_at": ts,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def restore_snapshot_backup(backup_name: str) -> Dict:
    import zipfile
    root = assistant_root()
    backups_dir = os.path.join(root, "backups")
    bname = str(backup_name or "").strip()
    if not bname.endswith(".zip"):
        bname += ".zip"
    zip_path = os.path.join(backups_dir, bname)

    if not os.path.exists(zip_path):
        return {"ok": False, "error": f"backup file not found: {bname}"}

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(root)
        return {"ok": True, "backup_name": bname, "restored_to": root}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def write_text(abs_path: str, content: str) -> Dict:
    root = assistant_root()
    if is_path_immutable(abs_path, root):
        return {"ok": False, "error": "SECURITY VIOLATION: Target file is protected by Phoenix Constitution and cannot be modified"}
    if not is_path_allowed(abs_path, root, for_write=True):
        return {"ok": False, "error": "path is outside allowed workspace scope or is blocked"}
    try:
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        with open(abs_path, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        return {
            "ok": True,
            "abs_path": abs_path,
            "rel_path": os.path.relpath(abs_path, root),
            "bytes_written": len(content.encode("utf-8")),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

