import json
import sqlite3
from typing import Dict, Optional

try:
    from modules.logger import logger
except Exception:
    import logging
    logger = logging.getLogger("coder_audit")


def audit_event(
    *,
    db_path: str,
    utc_now: str,
    event_type: str,
    proposal_id: Optional[str],
    actor: str,
    payload: Optional[Dict] = None,
) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO coder_audit_events(ts, proposal_id, event_type, actor, payload)
            VALUES (?, ?, ?, ?, ?);
            """,
            (
                utc_now,
                proposal_id,
                event_type,
                actor,
                json.dumps(payload or {}, ensure_ascii=False),
            ),
        )
        con.commit()
    finally:
        con.close()


def decode_audit_payloads(items):
    for item in items:
        try:
            item["payload"] = json.loads(item.get("payload") or "{}")
        except Exception as exc:
            logger.warning(
                "[coder-audit] payload parse failed | event_id=%s error=%s",
                item.get("id"),
                exc,
            )
            item["payload"] = {}
    return items
