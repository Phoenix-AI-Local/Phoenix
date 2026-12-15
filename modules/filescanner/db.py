from __future__ import annotations

import os
import sqlite3
from typing import List, Set, Tuple


def ensure_db(db_path: str) -> None:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    con = sqlite3.connect(db_path)
    try:
        cur = con.cursor()

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS file_index (
                path TEXT PRIMARY KEY,
                name TEXT,
                ext TEXT,
                size INTEGER,
                mtime REAL,
                ctime REAL
            );
            """
        )

        cols = {row[1] for row in cur.execute("PRAGMA table_info(file_index);").fetchall()}

        if "hash" not in cols:
            cur.execute("ALTER TABLE file_index ADD COLUMN hash TEXT;")
            cols.add("hash")

        if "last_seen" not in cols:
            cur.execute("ALTER TABLE file_index ADD COLUMN last_seen REAL;")
            cols.add("last_seen")

        if "scanned_at" not in cols:
            cur.execute("ALTER TABLE file_index ADD COLUMN scanned_at REAL DEFAULT (strftime('%s','now'));")
            cols.add("scanned_at")

        cur.execute("CREATE INDEX IF NOT EXISTS idx_file_index_name ON file_index(name);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_file_index_ext ON file_index(ext);")

        con.commit()
    finally:
        con.close()


def get_columns(con: sqlite3.Connection) -> Set[str]:
    cur = con.cursor()
    return {row[1] for row in cur.execute("PRAGMA table_info(file_index);").fetchall()}


def build_upsert_sql(columns: List[str]) -> str:
    col_list = ", ".join(columns)
    placeholders = ", ".join(["?"] * len(columns))

    updates = []
    for c in columns:
        if c == "path":
            continue
        updates.append(f"{c}=excluded.{c}")
    update_sql = ",\n            ".join(updates)

    return f"""
        INSERT INTO file_index({col_list})
        VALUES({placeholders})
        ON CONFLICT(path) DO UPDATE SET
            {update_sql}
    """


def upsert_rows(con: sqlite3.Connection, sql: str, rows: List[Tuple]) -> int:
    if not rows:
        return 0
    cur = con.cursor()
    cur.executemany(sql, rows)
    return cur.rowcount if cur.rowcount != -1 else len(rows)
