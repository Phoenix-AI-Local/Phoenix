"""

Ziel:
- Filescanner schreibt in eine *Scan-DB* (standard: data/filescanner/filescanner.db)
- Storage/Haupt-DB bleibt getrennt (standard: data/phoenix.db)
- Dieses Modul merged die Scan-DB in die Haupt-DB:
    - Upsert (Insert + Update) per path (keine Duplikate)
    - Unveränderte Einträge bleiben unangetastet
    - Optional: Dateien, die nicht mehr existieren, werden nur als "missing" markiert (nicht gelöscht)

Hinweis:
- Das ist bewusst defensiv, damit du dir nicht aus Versehen irgendwas zerschießt.
"""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Dict, Iterable, Optional, Set, Tuple

try:
    from modules.logger import logger
except Exception:
    import logging

    logger = logging.getLogger("storage_sync")

DEFAULT_SCAN_DB = os.path.join("data", "filescanner", "filescanner.db")
DEFAULT_STORAGE_DB = os.path.join("data", "phoenix.db")


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------

def _ensure_dir(path: str) -> None:
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)


def _table_columns(con: sqlite3.Connection, table: str, schema: str = "main") -> Set[str]:
    cur = con.execute(f"PRAGMA {schema}.table_info({table});")
    return {row[1] for row in cur.fetchall()}  # name


def _ensure_storage_schema(con: sqlite3.Connection) -> None:
    # Eigener Tabellennamen, damit wir nicht mit alten Schemas kollidieren.
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS scan_file_index (
            path          TEXT PRIMARY KEY,
            name          TEXT,
            ext           TEXT,
            size          INTEGER,
            mtime         REAL,
            ctime         REAL,
            hash          TEXT,
            last_seen     REAL,
            present       INTEGER NOT NULL DEFAULT 1,
            missing_since REAL
        );

        CREATE INDEX IF NOT EXISTS idx_sfi_name ON scan_file_index(name);
        CREATE INDEX IF NOT EXISTS idx_sfi_ext ON scan_file_index(ext);
        CREATE INDEX IF NOT EXISTS idx_sfi_present ON scan_file_index(present);
        """
    )


def _best_source_columns(src_cols: Set[str]) -> Dict[str, str]:
    """Mappe Source-Spalten -> unsere Zielspalten. Fehlendes wird später als NULL gesetzt."""
    col = {}

    # Pflicht: path
    if "path" not in src_cols:
        raise RuntimeError("Scan-DB: file_index hat keine Spalte 'path'")

    # Name / ext
    col["name"] = "name" if "name" in src_cols else "NULL"
    col["ext"] = "ext" if "ext" in src_cols else "NULL"

    # Größe
    col["size"] = "size" if "size" in src_cols else "NULL"

    # Zeiten
    col["mtime"] = "mtime" if "mtime" in src_cols else ("modified" if "modified" in src_cols else "NULL")
    col["ctime"] = "ctime" if "ctime" in src_cols else ("created" if "created" in src_cols else col["mtime"])

    # Hash optional
    col["hash"] = "hash" if "hash" in src_cols else ("sha256" if "sha256" in src_cols else "NULL")

    # last_seen: wenn Source das hat, nutzen wir es, sonst setzen wir es auf Scan-Timestamp
    if "last_seen" in src_cols:
        col["last_seen"] = "last_seen"
    elif "scanned_at" in src_cols:
        col["last_seen"] = "scanned_at"
    else:
        col["last_seen"] = "?"  # bind param (scan_ts)

    return col


# ---------------------------------------------------------
# Public API
# ---------------------------------------------------------

def sync_filescanner_to_storage(
    *,
    scan_db_path: str = DEFAULT_SCAN_DB,
    storage_db_path: str = DEFAULT_STORAGE_DB,
    mark_missing: bool = True,
    full_scan: bool = False,
    root_path: Optional[str] = None,
    scan_ts: Optional[float] = None,
) -> Dict:
    """Merge scan_db_path -> storage_db_path.

    - scan_ts: Timestamp der als last_seen genutzt wird, wenn die Scan-DB keine eigene last_seen/scanned_at Spalte hat.
    """

    scan_ts = float(scan_ts or time.time())

    if not os.path.exists(scan_db_path):
        return {"ok": False, "error": f"Scan-DB nicht gefunden: {scan_db_path}"}

    _ensure_dir(storage_db_path)

    t0 = time.time()
    con = sqlite3.connect(storage_db_path)
    try:
        con.execute("PRAGMA journal_mode=WAL;")
        con.execute("PRAGMA synchronous=NORMAL;")
        con.execute("PRAGMA temp_store=MEMORY;")

        _ensure_storage_schema(con)

        # attach scan db
        con.execute("ATTACH DATABASE ? AS fs;", (scan_db_path,))

        # Source schema check
        src_cols = _table_columns(con, "file_index", schema="fs")
        mapping = _best_source_columns(src_cols)

        # Build SELECT with fallbacks.
        # last_seen kann entweder echte Spalte sein oder bind-param.
        last_seen_expr = mapping["last_seen"]

        # Wenn last_seen_expr ein bind param ist, müssen wir scan_ts in den Bindings mitgeben.
        need_last_seen_param = last_seen_expr == "?"

        where_clause = ""
        where_params = []
        if root_path:
            root_abs = os.path.normcase(os.path.abspath(root_path))
            root_prefix = root_abs if root_abs.endswith(os.sep) else (root_abs + os.sep)
            where_clause = " WHERE LOWER(path) LIKE ? "
            where_params.append(root_prefix.lower() + "%")

        select_sql = (
            "SELECT "
            "  path, "
            f"  {mapping['name']} AS name, "
            f"  {mapping['ext']}  AS ext, "
            f"  {mapping['size']} AS size, "
            f"  {mapping['mtime']} AS mtime, "
            f"  {mapping['ctime']} AS ctime, "
            f"  {mapping['hash']} AS hash, "
            f"  {last_seen_expr} AS last_seen "
            "FROM fs.file_index"
            f"{where_clause}"
        )

        # Kompatibles Upsert (auch auf älteren SQLite-Versionen):
        # REPLACE überschreibt den Datensatz mit gleichem PRIMARY KEY.
        upsert_sql = (
            "INSERT OR REPLACE INTO scan_file_index(path, name, ext, size, mtime, ctime, hash, last_seen, present, missing_since) "
            "SELECT path, name, ext, size, mtime, ctime, hash, last_seen, 1, NULL "
            f"FROM ({select_sql}) "
        )

        upsert_params = []
        if need_last_seen_param:
            upsert_params.append(scan_ts)
        upsert_params.extend(where_params)

        before_changes = con.total_changes
        if upsert_params:
            con.execute("BEGIN;")
            con.execute(upsert_sql, tuple(upsert_params))
            con.execute("COMMIT;")
        else:
            con.execute("BEGIN;")
            con.execute(upsert_sql)
            con.execute("COMMIT;")
        upserted = con.total_changes - before_changes

        missing_marked = 0
        if mark_missing and full_scan:
            # Dateien, die im Storage noch als present=1 stehen, aber im aktuellen Scan fehlen -> present=0
            # Wir löschen NICHT, markieren nur.
            missing_where = ""
            missing_params = [scan_ts]
            if root_path:
                root_abs = os.path.normcase(os.path.abspath(root_path))
                root_prefix = root_abs if root_abs.endswith(os.sep) else (root_abs + os.sep)
                missing_where = " AND LOWER(scan_file_index.path) LIKE ? "
                missing_params.append(root_prefix.lower() + "%")

            con.execute("BEGIN;")
            before_missing = con.total_changes
            con.execute(
                f"""
                UPDATE scan_file_index
                SET present=0,
                    missing_since=COALESCE(missing_since, ?)
                WHERE present=1
                  {missing_where}
                  AND NOT EXISTS (
                    SELECT 1 FROM fs.file_index f WHERE f.path = scan_file_index.path
                  );
                """,
                tuple(missing_params),
            )
            missing_marked = con.total_changes - before_missing
            con.execute("COMMIT;")

        # housekeeping
        con.execute("DETACH DATABASE fs;")
        con.execute("PRAGMA optimize;")

        dt = time.time() - t0
        return {
            "ok": True,
            "scan_db": scan_db_path,
            "storage_db": storage_db_path,
            "root_path": root_path,
            "full_scan": bool(full_scan),
            "upserted": upserted,
            "missing_marked": missing_marked,
            "duration_s": dt,
        }

    except Exception as e:
        logger.error(f"[storage-sync] sync error: {e}", exc_info=True)
        try:
            con.execute("ROLLBACK;")
        except Exception as rollback_exc:
            logger.warning("[storage-sync] rollback failed after sync error: %s", rollback_exc)
        return {"ok": False, "error": str(e)}
    finally:
        con.close()

_last_optimize_at = 0.0


def maybe_optimize_sqlite(db_path: str, min_interval_s: int = 600) -> Dict:
    """Leichtes DB-Cleanup ohne Daten zu löschen.

    Läuft maximal alle min_interval_s Sekunden (pro Prozess).
    Sinnvoll nach größeren Writes (z.B. Scan fertig, Memory-Write, Knowledge-Import).
    """
    global _last_optimize_at
    now = time.time()
    if (now - _last_optimize_at) < float(min_interval_s):
        return {"ok": True, "skipped": True}

    if not os.path.exists(db_path):
        return {"ok": False, "error": f"DB nicht gefunden: {db_path}"}

    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA optimize;")
        _last_optimize_at = now
        return {"ok": True, "skipped": False}
    except Exception as e:
        logger.warning("[storage-sync] optimize failed | db=%s error=%s", db_path, e)
        return {"ok": False, "error": str(e)}
    finally:
        con.close()
