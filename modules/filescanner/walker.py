from __future__ import annotations

import hashlib
import os
from typing import Set


def norm_path(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


def file_sha256(path: str, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def default_excludes_for_windows() -> Set[str]:
    sysdrive = os.environ.get("SystemDrive", "C:") + "\\"
    userprofile = os.environ.get("USERPROFILE", "")

    excludes = {
        norm_path(os.path.join(sysdrive, "Windows")),
        norm_path(os.path.join(sysdrive, "Windows", "System32")),
        norm_path(os.path.join(sysdrive, "Program Files")),
        norm_path(os.path.join(sysdrive, "Program Files (x86)")),
        norm_path(os.path.join(sysdrive, "ProgramData")),
        norm_path(os.path.join(sysdrive, "$Recycle.Bin")),
        norm_path(os.path.join(sysdrive, "System Volume Information")),
        norm_path(os.path.join(sysdrive, "Recovery")),
        norm_path(os.path.join(sysdrive, "PerfLogs")),
    }

    # Users komplett sperren (Downloads wird später allowlisted)
    if userprofile:
        users_root = norm_path(os.path.dirname(userprofile))
        excludes.add(users_root)

    return excludes


def is_excluded(path: str, excludes: Set[str]) -> bool:
    p = norm_path(path)
    for ex in excludes:
        if p == ex or p.startswith(ex + os.sep):
            return True
    return False


def allowlist_downloads(path: str) -> bool:
    userprofile = os.environ.get("USERPROFILE", "")
    if not userprofile:
        return False
    downloads = norm_path(os.path.join(userprofile, "Downloads"))
    p = norm_path(path)
    return p == downloads or p.startswith(downloads + os.sep)
