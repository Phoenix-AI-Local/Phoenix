# modules/core/event_bus.py
"""
Phoenix System Event Bus Backbone (v0.02-alpha)
Striktes v1 Event Envelope Validation, Persistierung in phoenix.db,
Dead Letter Queue Handling und Pub/Sub Dispatcher.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from modules.logger import logger


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or _db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, timeout=30.0, check_same_thread=False)
    try:
        con.execute("PRAGMA journal_mode=WAL;")
    except Exception:
        pass
    return con


ALLOWED_EVENT_NAMESPACES = {
    "memory",
    "code",
    "trust",
    "job",
    "rule",
    "system",
    "agent",
    "decision",
    "capability",
    "security",
    "planning",
    "observer",
    "evaluation",
    "orchestrator",
    "improvement",
}

_PROCESSED_EVENT_IDS = set()
_SUBSCRIBERS_LOCK = threading.Lock()
_SUBSCRIBERS: Dict[str, List[Callable[[Dict[str, Any]], None]]] = {}
_ALL_SUBSCRIBERS: List[Callable[[Dict[str, Any]], None]] = []


def ensure_event_schema(db_path: str | None = None) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS system_events (
                event_id TEXT PRIMARY KEY,
                schema_version TEXT NOT NULL DEFAULT 'v1',
                timestamp TEXT NOT NULL,
                source_agent TEXT NOT NULL,
                event_type TEXT NOT NULL,
                correlation_id TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                trust_context TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'published',
                created_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_events_correlation ON system_events(correlation_id);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_events_type_created ON system_events(event_type, created_at DESC);")

        con.execute(
            """
            CREATE TABLE IF NOT EXISTS dead_letter_events (
                dlq_id TEXT PRIMARY KEY,
                raw_event TEXT NOT NULL,
                rejection_reason TEXT NOT NULL,
                rejected_at TEXT NOT NULL
            );
            """
        )
        con.commit()
    finally:
        con.close()


def validate_event_envelope(event: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(event, dict):
        return {"ok": False, "reason": "event must be a dictionary"}

    schema_version = str(event.get("schema_version") or "v1").strip()
    if schema_version != "v1":
        return {"ok": False, "reason": f"unsupported schema_version: {schema_version}"}

    source_agent = str(event.get("source_agent") or "").strip()
    if not source_agent:
        return {"ok": False, "reason": "missing_source_origin: source_agent is required"}

    event_type = str(event.get("event_type") or "").strip().lower()
    if not event_type or "." not in event_type:
        return {"ok": False, "reason": f"invalid_event_type: format must be 'namespace.action' (got {event_type})"}

    namespace = event_type.split(".", 1)[0]
    if namespace not in ALLOWED_EVENT_NAMESPACES:
        return {"ok": False, "reason": f"invalid_event_namespace: '{namespace}' not in allowed namespaces"}

    correlation_id = str(event.get("correlation_id") or "").strip()
    if not correlation_id:
        return {"ok": False, "reason": "missing_correlation_id: correlation_id is required"}

    return {"ok": True, "event_type": event_type, "source_agent": source_agent, "correlation_id": correlation_id}


def _log_dead_letter(raw_event: Any, reason: str, db_path: str | None = None) -> None:
    dlq_id = f"dlq_{uuid.uuid4().hex[:12]}"
    now = _utc_now()
    raw_str = json.dumps(raw_event, ensure_ascii=False) if isinstance(raw_event, (dict, list)) else str(raw_event)
    con = _connect(db_path)
    try:
        con.execute(
            "INSERT INTO dead_letter_events(dlq_id, raw_event, rejection_reason, rejected_at) VALUES (?, ?, ?, ?);",
            (dlq_id, raw_str, str(reason), now),
        )
        con.commit()
        logger.warning("[event_bus] Event rejected to Dead Letter Queue | dlq_id=%s reason=%s", dlq_id, reason)
    except Exception as exc:
        logger.error("[event_bus] Failed to write Dead Letter Queue | error=%s", exc)
    finally:
        con.close()


def subscribe(event_type: str, callback: Callable[[Dict[str, Any]], None]) -> None:
    etype = str(event_type or "").strip().lower()
    with _SUBSCRIBERS_LOCK:
        if etype == "*":
            if callback not in _ALL_SUBSCRIBERS:
                _ALL_SUBSCRIBERS.append(callback)
        else:
            if etype not in _SUBSCRIBERS:
                _SUBSCRIBERS[etype] = []
            if callback not in _SUBSCRIBERS[etype]:
                _SUBSCRIBERS[etype].append(callback)


def publish_event(event: Dict[str, Any], db_path: str | None = None) -> Dict[str, Any]:
    ensure_event_schema(db_path)
    val = validate_event_envelope(event)
    if not val.get("ok"):
        reason = str(val.get("reason") or "validation failed")
        _log_dead_letter(raw_event=event, reason=reason, db_path=db_path)
        return {"ok": False, "error": "validation_failed", "reason": reason}

    eid = str(event.get("event_id") or f"evt_{uuid.uuid4().hex[:12]}").strip()
    
    # 1. Replay Protection Guard
    with _SUBSCRIBERS_LOCK:
        if eid in _PROCESSED_EVENT_IDS:
            reason = f"replay_detected: event_id '{eid}' has already been processed"
            _log_dead_letter(raw_event=event, reason=reason, db_path=db_path)
            return {"ok": False, "error": "replay_detected", "reason": reason}
        _PROCESSED_EVENT_IDS.add(eid)

    # 2. Source Identity Protection (Anti-Spoofing Guard)
    caller_agent = event.get("caller_agent")
    source_agent = str(val["source_agent"])
    if caller_agent and str(caller_agent).strip().lower() != source_agent.lower():
        reason = f"source_agent_spoofing_detected: caller '{caller_agent}' attempted to impersonate '{source_agent}'"
        _log_dead_letter(raw_event=event, reason=reason, db_path=db_path)
        return {"ok": False, "error": "spoofing_detected", "reason": reason}

    now = _utc_now()
    ts = str(event.get("timestamp") or now).strip()
    event_type = str(val["event_type"])
    correlation_id = str(val["correlation_id"])
    payload = json.dumps(event.get("payload") or {}, ensure_ascii=False)
    trust_context = json.dumps(event.get("trust_context") or {}, ensure_ascii=False)

    con = _connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO system_events (event_id, schema_version, timestamp, source_agent, event_type, correlation_id, payload, trust_context, status, created_at)
            VALUES (?, 'v1', ?, ?, ?, ?, ?, ?, 'published', ?);
            """,
            (eid, ts, source_agent, event_type, correlation_id, payload, trust_context, now),
        )
        con.commit()
    except Exception as exc:
        logger.error("[event_bus] Database insert failed | eid=%s error=%s", eid, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        con.close()

    published_envelope = {
        "event_id": eid,
        "schema_version": "v1",
        "timestamp": ts,
        "source_agent": source_agent,
        "event_type": event_type,
        "correlation_id": correlation_id,
        "payload": event.get("payload") or {},
        "trust_context": event.get("trust_context") or {},
        "created_at": now,
    }

    # Dispatch to local subscribers synchronously
    with _SUBSCRIBERS_LOCK:
        specific = list(_SUBSCRIBERS.get(event_type, []))
        all_subs = list(_ALL_SUBSCRIBERS)

    for cb in specific + all_subs:
        try:
            cb(published_envelope)
        except Exception as sub_err:
            logger.warning("[event_bus] Subscriber callback raised error | etype=%s error=%s", event_type, sub_err)

    return {"ok": True, "event_id": eid, "correlation_id": correlation_id, "event_type": event_type}


def get_event(event_id: str, db_path: str | None = None) -> Dict[str, Any]:
    ensure_event_schema(db_path)
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM system_events WHERE event_id = ? LIMIT 1;", (str(event_id).strip(),)).fetchone()
        if not row:
            return {"ok": False, "error": "event not found"}
        item = dict(row)
        item["payload"] = json.loads(item.get("payload") or "{}")
        item["trust_context"] = json.loads(item.get("trust_context") or "{}")
        return {"ok": True, "event": item}
    finally:
        con.close()


def list_events_by_correlation(correlation_id: str, db_path: str | None = None) -> Dict[str, Any]:
    ensure_event_schema(db_path)
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT * FROM system_events WHERE correlation_id = ? ORDER BY created_at ASC;",
            (str(correlation_id).strip(),),
        ).fetchall()
        items = []
        for r in rows:
            it = dict(r)
            it["payload"] = json.loads(it.get("payload") or "{}")
            it["trust_context"] = json.loads(it.get("trust_context") or "{}")
            items.append(it)
        return {"ok": True, "correlation_id": correlation_id, "items": items, "count": len(items)}
    finally:
        con.close()


def list_dead_letter_events(limit: int = 50, db_path: str | None = None) -> Dict[str, Any]:
    ensure_event_schema(db_path)
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM dead_letter_events ORDER BY rejected_at DESC LIMIT ?;", (max(1, min(limit, 500)),)).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows], "count": len(rows)}
    finally:
        con.close()
