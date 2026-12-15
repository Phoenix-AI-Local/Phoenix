import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, Optional


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _json_text(value: Any, fallback: str = "{}") -> str:
    try:
        return json.dumps(value if value is not None else json.loads(fallback), ensure_ascii=False)
    except Exception:
        return fallback


def init_db() -> None:
    os.makedirs(os.path.join(_assistant_root(), "data"), exist_ok=True)
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                notification_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                level TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                source TEXT,
                payload TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                read_at TEXT
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_notifications_status_created ON notifications(status, created_at DESC);")
        con.commit()
    finally:
        con.close()


def health() -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    try:
        total = int((con.execute("SELECT COUNT(*) FROM notifications;").fetchone() or [0])[0] or 0)
        open_count = int((con.execute("SELECT COUNT(*) FROM notifications WHERE status = 'open';").fetchone() or [0])[0] or 0)
        return {"ok": True, "rows": total, "open_count": open_count}
    finally:
        con.close()


def _notification_exists(*, source: str, title: str, dedupe_key: str) -> bool:
    if not dedupe_key:
        return False
    con = sqlite3.connect(_db_path())
    try:
        row = con.execute(
            """
            SELECT notification_id
            FROM notifications
            WHERE status = 'open'
              AND source = ?
              AND title = ?
              AND json_extract(payload, '$.dedupe_key') = ?
            LIMIT 1;
            """,
            (str(source or "").strip(), str(title or "").strip(), str(dedupe_key or "").strip()),
        ).fetchone()
        return bool(row)
    finally:
        con.close()


def _notification_exists_recent(*, source: str, title: str, dedupe_key: str, within_seconds: int) -> bool:
    seconds = max(0, int(within_seconds or 0))
    if not dedupe_key or seconds <= 0:
        return False
    con = sqlite3.connect(_db_path())
    try:
        row = con.execute(
            """
            SELECT notification_id
            FROM notifications
            WHERE source = ?
              AND title = ?
              AND json_extract(payload, '$.dedupe_key') = ?
              AND datetime(replace(replace(created_at, 'T', ' '), 'Z', '')) >= datetime('now', ?)
            ORDER BY created_at DESC
            LIMIT 1;
            """,
            (str(source or "").strip(), str(title or "").strip(), str(dedupe_key or "").strip(), f"-{seconds} seconds"),
        ).fetchone()
        return bool(row)
    finally:
        con.close()


def create_notification(
    *,
    title: str,
    message: str,
    level: str = "info",
    source: str = "",
    payload: Optional[Dict[str, Any]] = None,
    dedupe_key: str = "",
    suppress_if_open: bool = False,
    dedupe_recent_seconds: int = 0,
) -> Dict[str, Any]:
    init_db()
    payload_data = dict(payload or {})
    if dedupe_key:
        payload_data["dedupe_key"] = str(dedupe_key).strip()
    if suppress_if_open and _notification_exists(source=source, title=title, dedupe_key=dedupe_key):
        return {"ok": True, "deduped": True, "notification": None}
    if dedupe_recent_seconds and _notification_exists_recent(
        source=source,
        title=title,
        dedupe_key=dedupe_key,
        within_seconds=dedupe_recent_seconds,
    ):
        return {"ok": True, "deduped": True, "notification": None}
    nid = str(uuid.uuid4())
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            INSERT INTO notifications(notification_id, title, message, level, status, source, payload, created_at, read_at)
            VALUES (?, ?, ?, ?, 'open', ?, ?, ?, NULL);
            """,
            (nid, str(title or "").strip(), str(message or "").strip(), str(level or "info").strip().lower(), str(source or "").strip(), _json_text(payload_data, "{}"), _utc_now()),
        )
        con.commit()
    finally:
        con.close()
    return get_notification(nid)


def get_notification(notification_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM notifications WHERE notification_id = ? LIMIT 1;", (str(notification_id or "").strip(),)).fetchone()
        if not row:
            return {"ok": False, "error": "notification not found"}
        item = dict(row)
        try:
            item["payload"] = json.loads(item.get("payload") or "{}")
        except Exception:
            item["payload"] = {}
        return {"ok": True, "notification": item}
    finally:
        con.close()


def list_notifications(*, status: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 100), 500))
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        if status:
            rows = con.execute("SELECT * FROM notifications WHERE status = ? ORDER BY created_at DESC LIMIT ?;", (str(status).strip().lower(), lim)).fetchall()
        else:
            rows = con.execute("SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?;", (lim,)).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item.get("payload") or "{}")
            except Exception:
                item["payload"] = {}
            items.append(item)
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def mark_read(notification_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute(
            "UPDATE notifications SET status = 'read', read_at = ? WHERE notification_id = ?;",
            (_utc_now(), str(notification_id or "").strip()),
        )
        con.commit()
        if not (cur.rowcount or 0):
            return {"ok": False, "error": "notification not found"}
    finally:
        con.close()
    return get_notification(notification_id)


def mark_all_read(*, status: str = "open", limit: int = 500) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 500), 5000))
    status_norm = str(status or "open").strip().lower()
    con = sqlite3.connect(_db_path())
    try:
        rows = con.execute(
            "SELECT notification_id FROM notifications WHERE status = ? ORDER BY created_at ASC LIMIT ?;",
            (status_norm, lim),
        ).fetchall()
        ids = [str((row or [None])[0] or "").strip() for row in rows if str((row or [None])[0] or "").strip()]
        if not ids:
            return {"ok": True, "updated": 0, "status": status_norm}
        placeholders = ",".join("?" for _ in ids)
        cur = con.execute(
            f"UPDATE notifications SET status = 'read', read_at = ? WHERE notification_id IN ({placeholders});",
            tuple([_utc_now()] + ids),
        )
        con.commit()
        return {"ok": True, "updated": int(cur.rowcount or 0), "status": status_norm}
    finally:
        con.close()


def emit_notification(
    *,
    title: str,
    message: str,
    level: str = "info",
    source: str = "",
    payload: Optional[Dict[str, Any]] = None,
    dedupe_key: str = "",
    suppress_if_open: bool = False,
    dedupe_recent_seconds: int = 0,
) -> Dict[str, Any]:
    return create_notification(
        title=title,
        message=message,
        level=level,
        source=source,
        payload=payload,
        dedupe_key=dedupe_key,
        suppress_if_open=suppress_if_open,
        dedupe_recent_seconds=dedupe_recent_seconds,
    )


def dispatch_system_alert(level: str, title: str, message: str, metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return create_notification(
        title=title,
        message=message,
        level=level,
        source="system_alert",
        payload=metadata or {},
        dedupe_key=f"system_alert:{title}",
        dedupe_recent_seconds=60,
    )
