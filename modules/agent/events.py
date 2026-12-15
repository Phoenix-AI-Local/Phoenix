import json
import sqlite3
from typing import Dict, Optional

try:
    from modules.logger import logger
except Exception:
    import logging
    logger = logging.getLogger("agent_events")


def record_event(
    *,
    db_path: str,
    task_id: str,
    ts: str,
    event_type: str,
    actor: str,
    payload: Optional[Dict] = None,
) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO agent_events(task_id, ts, event_type, actor, payload)
            VALUES (?, ?, ?, ?, ?);
            """,
            (task_id, ts, event_type, actor, json.dumps(payload or {}, ensure_ascii=False)),
        )
        con.commit()
    finally:
        con.close()


def list_events(*, db_path: str, task_id: str, limit: int) -> Dict:
    lim = max(1, min(int(limit or 100), 1000))
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT id, task_id, ts, event_type, actor, payload
            FROM agent_events
            WHERE task_id = ?
            ORDER BY id DESC
            LIMIT ?;
            """,
            (task_id, lim),
        ).fetchall()
        items = [dict(r) for r in rows]
        for it in items:
            try:
                it["payload"] = json.loads(it.get("payload") or "{}")
            except Exception as exc:
                logger.warning(
                    "[agent-events] payload parse failed | task_id=%s event_id=%s error=%s",
                    task_id,
                    it.get("id"),
                    exc,
                )
                it["payload"] = {}
        return {"ok": True, "items": items}
    finally:
        con.close()
