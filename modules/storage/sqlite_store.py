import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Optional, List, Dict, Any


def _assistant_dir() -> str:
    # .../assistant/modules/storage/sqlite_store.py -> .../assistant (3x hoch)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_db_path() -> str:
    data_dir = os.path.join(_assistant_dir(), "data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "phoenix.db")


@contextmanager
def get_conn():
    path = get_db_path()
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        cur = conn.cursor()

        cur.execute("""
        CREATE TABLE IF NOT EXISTS memory_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            tags TEXT,
            source TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(namespace, key)
        );
        """)

        cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_memory_namespace_key
        ON memory_items(namespace, key);
        """)

        cur.execute("""
        CREATE TABLE IF NOT EXISTS knowledge_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            content TEXT NOT NULL,
            tags TEXT,
            source TEXT,
            created_at TEXT NOT NULL
        );
        """)


def upsert_memory(namespace: str, key: str, value: str,
                  tags: Optional[str] = None, source: str = "manual") -> None:
    from datetime import timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    with get_conn() as conn:
        conn.execute("""
        INSERT INTO memory_items(namespace, key, value, tags, source, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(namespace, key) DO UPDATE SET
            value=excluded.value,
            tags=excluded.tags,
            source=excluded.source,
            updated_at=excluded.updated_at;
        """, (namespace, key, value, tags, source, now, now))


def get_memory(namespace: str, key: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("""
        SELECT * FROM memory_items WHERE namespace = ? AND key = ? LIMIT 1;
        """, (namespace, key)).fetchone()
        return dict(row) if row else None


def delete_memory(namespace: str, key: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("""
        DELETE FROM memory_items WHERE namespace = ? AND key = ?;
        """, (namespace, key))
        return cur.rowcount > 0


def list_memory(namespace: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if namespace:
            rows = conn.execute("""
            SELECT * FROM memory_items
            WHERE namespace = ?
            ORDER BY updated_at DESC
            LIMIT ?;
            """, (namespace, limit)).fetchall()
        else:
            rows = conn.execute("""
            SELECT * FROM memory_items
            ORDER BY updated_at DESC
            LIMIT ?;
            """, (limit,)).fetchall()
        return [dict(r) for r in rows]


def search_memory(query: str, namespace: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    like = f"%{query}%"
    with get_conn() as conn:
        if namespace:
            rows = conn.execute("""
            SELECT * FROM memory_items
            WHERE namespace = ?
              AND (key LIKE ? OR value LIKE ? OR tags LIKE ?)
            ORDER BY updated_at DESC
            LIMIT ?;
            """, (namespace, like, like, like, limit)).fetchall()
        else:
            rows = conn.execute("""
            SELECT * FROM memory_items
            WHERE (namespace LIKE ? OR key LIKE ? OR value LIKE ? OR tags LIKE ?)
            ORDER BY updated_at DESC
            LIMIT ?;
            """, (like, like, like, like, limit)).fetchall()
        return [dict(r) for r in rows]


def run_sqlite_maintenance() -> Dict[str, Any]:
    data_dir = os.path.join(_assistant_dir(), "data")
    if not os.path.exists(data_dir):
        return {"ok": False, "error": "data directory not found"}

    results = []
    total_freed_bytes = 0

    for fname in os.listdir(data_dir):
        if not fname.endswith(".db"):
            continue
        db_file = os.path.join(data_dir, fname)
        size_before = os.path.getsize(db_file)
        try:
            conn = sqlite3.connect(db_file, timeout=10)
            conn.execute("PRAGMA optimize;")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            conn.execute("VACUUM;")
            conn.close()
            size_after = os.path.getsize(db_file)
            freed = max(0, size_before - size_after)
            total_freed_bytes += freed
            results.append({
                "database": fname,
                "ok": True,
                "size_before_kb": round(size_before / 1024, 2),
                "size_after_kb": round(size_after / 1024, 2),
                "freed_kb": round(freed / 1024, 2),
            })
        except Exception as exc:
            results.append({
                "database": fname,
                "ok": False,
                "error": str(exc),
            })

    return {
        "ok": True,
        "total_databases": len(results),
        "total_freed_kb": round(total_freed_bytes / 1024, 2),
        "details": results,
    }
