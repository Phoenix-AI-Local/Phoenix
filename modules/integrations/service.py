import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

import requests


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
            CREATE TABLE IF NOT EXISTS integrations (
                integration_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                type TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                config TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        con.commit()
    finally:
        con.close()


def health() -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    try:
        count = int((con.execute("SELECT COUNT(*) FROM integrations;").fetchone() or [0])[0] or 0)
        return {"ok": True, "rows": count}
    finally:
        con.close()


def create_integration(*, name: str, type_: str, config: Optional[Dict[str, Any]] = None, enabled: bool = True) -> Dict[str, Any]:
    init_db()
    iid = str(uuid.uuid4())
    now = _utc_now()
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            "INSERT INTO integrations(integration_id, name, type, enabled, config, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?);",
            (iid, str(name or "").strip(), str(type_ or "").strip().lower(), 1 if enabled else 0, _json_text(config or {}, "{}"), now, now),
        )
        con.commit()
    finally:
        con.close()
    return list_integrations(limit=1 if iid else 100)


def list_integrations(limit: int = 100) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 100), 500))
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM integrations ORDER BY created_at DESC LIMIT ?;", (lim,)).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            try:
                item["config"] = json.loads(item.get("config") or "{}")
            except Exception:
                item["config"] = {}
            item["enabled"] = bool(item.get("enabled"))
            items.append(item)
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def test_integration(integration_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM integrations WHERE integration_id = ? LIMIT 1;", (str(integration_id or "").strip(),)).fetchone()
    finally:
        con.close()
    if not row:
        return {"ok": False, "error": "integration not found"}
    item = dict(row)
    try:
        config = json.loads(item.get("config") or "{}")
    except Exception:
        config = {}
    if str(item.get("type") or "").strip().lower() != "webhook":
        return {"ok": False, "error": "only webhook test is supported right now"}
    url = str(config.get("url") or "").strip()
    if not url:
        return {"ok": False, "error": "integration webhook url missing"}
    res = requests.post(url, json={"ok": True, "source": "phoenix", "test": True}, timeout=10)
    return {"ok": res.ok, "status_code": res.status_code, "url": url}


def set_integration_enabled(integration_id: str, enabled: bool) -> Dict[str, Any]:
    init_db()
    iid = str(integration_id or "").strip()
    if not iid:
        return {"ok": False, "error": "integration_id is required"}
    now = _utc_now()
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute(
            "UPDATE integrations SET enabled = ?, updated_at = ? WHERE integration_id = ?;",
            (1 if enabled else 0, now, iid),
        )
        con.commit()
        if not (cur.rowcount or 0):
            return {"ok": False, "error": "integration not found"}
    finally:
        con.close()
    return list_integrations(limit=100)


def delete_integration(integration_id: str) -> Dict[str, Any]:
    init_db()
    iid = str(integration_id or "").strip()
    if not iid:
        return {"ok": False, "error": "integration_id is required"}
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute("DELETE FROM integrations WHERE integration_id = ?;", (iid,))
        con.commit()
        if not (cur.rowcount or 0):
            return {"ok": False, "error": "integration not found"}
        return {"ok": True, "deleted": 1, "integration_id": iid}
    finally:
        con.close()
