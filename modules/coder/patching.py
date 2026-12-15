import difflib
import os
from typing import Dict, Optional

from .workspace import read_text, resolve_target


def propose_patch(file_path: str, find_text: str, replace_text: str, expected_count: Optional[int] = None) -> Dict:
    if not find_text:
        return {"ok": False, "error": "find_text is required"}

    resolved = resolve_target(file_path, for_write=True)
    if not resolved["ok"]:
        return resolved

    abs_path = resolved["abs_path"]
    root = resolved["root"]
    rel_file = os.path.relpath(abs_path, root)

    read = read_text(abs_path)
    if not read["ok"]:
        return read

    before = read["text"]
    found_count = before.count(find_text)

    if found_count == 0:
        return {"ok": False, "error": "find_text not found in target file"}
    if expected_count is not None and found_count != expected_count:
        return {"ok": False, "error": f"expected_count mismatch: found {found_count}"}

    after = before.replace(find_text, replace_text)

    diff_lines = list(
        difflib.unified_diff(
            before.splitlines(),
            after.splitlines(),
            fromfile=f"a/{rel_file}",
            tofile=f"b/{rel_file}",
            lineterm="",
        )
    )

    return {
        "ok": True,
        "file": rel_file,
        "replacements": found_count,
        "diff": "\n".join(diff_lines),
    }


def apply_patch(file_path: str, find_text: str, replace_text: str, expected_count: Optional[int] = None) -> Dict:
    proposal = propose_patch(
        file_path=file_path,
        find_text=find_text,
        replace_text=replace_text,
        expected_count=expected_count,
    )
    if not proposal.get("ok"):
        return proposal

    resolved = resolve_target(file_path, for_write=True)
    abs_path = resolved["abs_path"]

    read = read_text(abs_path)
    if not read["ok"]:
        return read

    new_text = read["text"].replace(find_text, replace_text)
    with open(abs_path, "w", encoding="utf-8", newline="") as f:
        f.write(new_text)

    return {
        "ok": True,
        "file": proposal["file"],
        "replacements": proposal["replacements"],
        "diff": proposal["diff"],
    }
