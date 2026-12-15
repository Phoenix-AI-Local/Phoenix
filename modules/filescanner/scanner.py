"""
Phoenix Filescanner
- Scannt Dateisysteme und schreibt Metadaten in SQLite (phoenix.db)
- Unterstützt Excludes (Windows/System32/User) und einen Abbruch-Event
- Optionaler Progress-Callback für Live-Updates (UI/Chat)
"""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple
from .db import build_upsert_sql, ensure_db, get_columns, upsert_rows
from .walker import (
    allowlist_downloads,
    default_excludes_for_windows,
    file_sha256,
    is_excluded,
    norm_path,
)

try:
    from modules.logger import logger
except Exception:
    import logging
    logger = logging.getLogger("filescanner")

# -------------------------
# Module active flag (für core_bootstrap / __init__.py)
# -------------------------
_ACTIVE = True

def set_active(state: bool = True) -> None:
    global _ACTIVE
    _ACTIVE = bool(state)

def is_active() -> bool:
    return bool(_ACTIVE)

ProgressCallback = Callable[[Dict], None]

def scan(
    root_path: str | None = None,
    limit: int | None = 2000,
    db_path: str = os.path.join("data", "filescanner", "filescanner.db"),
    *,
    with_hash: bool = False,
    excludes: Optional[Iterable[str]] = None,
    stop_event=None,
    progress_callback: Optional[ProgressCallback] = None,
    progress_every: int = 200,
) -> Dict:

    started = time.time()
    if not root_path:
        root_path = "C:\\" if os.name == "nt" else "/"

    # limit: None/0/<0 => unbegrenzt
    try:
        limit_n = None if limit is None else int(limit)
    except Exception:
        limit_n = 2000
    if limit_n is not None and limit_n <= 0:
        limit_n = None

    exset = set(default_excludes_for_windows())
    if excludes:
        for e in excludes:
            if e:
                exset.add(norm_path(str(e)))

    # Root-Schutz
    if is_excluded(root_path, exset) and not allowlist_downloads(root_path):
        return {"ok": False, "error": f"root_path ist ausgeschlossen: {root_path}"}

    ensure_db(db_path)

    files_seen = 0
    dirs_seen = 0
    rows_upserted = 0
    skipped = 0
    errors = 0
    last_path = ""

    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA journal_mode=WAL;")
        con.execute("PRAGMA synchronous=NORMAL;")
        con.execute("PRAGMA temp_store=MEMORY;")

        cols = get_columns(con)

        # Wir passen uns der DB an:
        used_cols = ["path", "name", "ext", "size", "mtime", "ctime"]
        if "hash" in cols:
            used_cols.append("hash")
        if "last_seen" in cols:
            used_cols.append("last_seen")
        if "scanned_at" in cols:
            used_cols.append("scanned_at")

        upsert_sql = build_upsert_sql(used_cols)

        batch: List[Tuple] = []

        for current_root, dirs, files in os.walk(root_path, topdown=True):
            if stop_event is not None and getattr(stop_event, "is_set", lambda: False)():
                break

            # prune excluded dirs
            for d in list(dirs):
                full = os.path.join(current_root, d)
                if is_excluded(full, exset) and not allowlist_downloads(full):
                    dirs.remove(d)

            dirs_seen += 1
            last_path = current_root

            for fn in files:
                if limit_n is not None and files_seen >= limit_n:
                    break
                if stop_event is not None and getattr(stop_event, "is_set", lambda: False)():
                    break

                full = os.path.join(current_root, fn)

                if is_excluded(full, exset) and not allowlist_downloads(full):
                    skipped += 1
                    continue

                try:
                    st = os.stat(full)
                    name = fn
                    _, ext = os.path.splitext(fn)
                    ext = (ext or "").lower()

                    now = time.time()
                    fhash = None
                    if with_hash and ("hash" in cols):
                        fhash = file_sha256(full)

                    row = [full, name, ext, int(st.st_size), float(st.st_mtime), float(getattr(st, "st_ctime", st.st_mtime))]
                    if "hash" in cols:
                        row.append(fhash)
                    if "last_seen" in cols:
                        row.append(now)
                    if "scanned_at" in cols:
                        row.append(now)

                    batch.append(tuple(row))
                    files_seen += 1

                except Exception:
                    errors += 1

                if len(batch) >= 500:
                    rows_upserted += upsert_rows(con, upsert_sql, batch)
                    con.commit()
                    batch.clear()

                if progress_callback and (files_seen % progress_every == 0):
                    progress_callback({
                        "running": True,
                        "root_path": root_path,
                        "current_path": last_path,
                        "files_seen": files_seen,
                        "dirs_seen": dirs_seen,
                        "rows_upserted": rows_upserted,
                        "skipped": skipped,
                        "errors": errors,
                        "limit": limit_n,
                        "elapsed_s": time.time() - started,
                    })

            if limit_n is not None and files_seen >= limit_n:
                break

        if batch:
            rows_upserted += upsert_rows(con, upsert_sql, batch)
            con.commit()
            batch.clear()

    finally:
        con.close()

    ended = time.time()

    result = {
        "ok": True,
        "stats": {
            "started_at": started,
            "ended_at": ended,
            "duration_s": ended - started,
            "files_seen": files_seen,
            "dirs_seen": dirs_seen,
            "rows_upserted": rows_upserted,
            "skipped": skipped,
            "errors": errors,
            "limit": limit_n,
            "last_path": last_path,
        },
        "db_path": db_path,
        "stopped": bool(stop_event is not None and getattr(stop_event, "is_set", lambda: False)()),
    }

    # DB-Bereinigung nur bei vollständigem, nicht abgebrochenem Scan:
    # entfernt Einträge unter root_path, die in diesem Lauf nicht mehr gesehen wurden.
    cleanup_deleted = 0
    if limit_n is None and not result["stopped"]:
        try:
            root_abs = norm_path(root_path)
            root_prefix = root_abs if root_abs.endswith(os.sep) else (root_abs + os.sep)
            like_pattern = root_prefix.lower() + "%"
            con2 = sqlite3.connect(db_path)
            try:
                cur = con2.cursor()
                cur.execute(
                    """
                    DELETE FROM file_index
                    WHERE LOWER(path) LIKE ?
                      AND COALESCE(last_seen, 0) < ?
                    """,
                    (like_pattern, started),
                )
                cleanup_deleted = cur.rowcount if cur.rowcount != -1 else 0
                con2.commit()
            finally:
                con2.close()
        except Exception:
            # Cleanup ist best-effort; Scan-Ergebnis bleibt gültig.
            cleanup_deleted = 0

    result["stats"]["cleanup_deleted"] = cleanup_deleted

    if progress_callback:
        progress_callback({"running": False, "done": True, "result": result})

    return result
