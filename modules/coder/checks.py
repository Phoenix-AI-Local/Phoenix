import ast
import json
import os
from typing import Dict

from .workspace import iter_files, resolve_target


def run_checks(root_path: str = ".", limit: int = 2000) -> Dict:
    resolved = resolve_target(root_path)
    if not resolved["ok"]:
        return resolved

    abs_root = resolved["abs_path"]
    workspace_root = resolved["root"]
    lim = max(1, min(int(limit or 2000), 10000))

    target_files = []
    if os.path.isfile(abs_root):
        target_files.append(abs_root)
    else:
        for path in iter_files(abs_root):
            ext = os.path.splitext(path)[1].lower()
            if ext in {".py", ".json", ".md", ".html", ".css", ".js"}:
                target_files.append(path)
            if len(target_files) >= lim:
                break

    errors = []
    checked = 0
    for path in target_files:
        checked += 1
        ext = os.path.splitext(path)[1].lower()
        rel_path = os.path.relpath(path, workspace_root)
        try:
            with open(path, "r", encoding="utf-8") as f:
                source = f.read()

            if ext == ".py":
                ast.parse(source, filename=path)
            elif ext == ".json":
                json.loads(source)
        except Exception as exc:
            errors.append({"file": rel_path, "error": str(exc)})

    return {
        "ok": len(errors) == 0,
        "root_path": os.path.relpath(abs_root, workspace_root),
        "checked_files": checked,
        "errors": errors,
    }
