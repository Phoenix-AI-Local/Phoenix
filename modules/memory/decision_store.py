# modules/memory/decision_store.py
"""
Phoenix Decision Memory Store (v0.02-alpha)
Revisionssichere, Append-Only Speicherung von System- und Agentenentscheidungen.
Verknüpft Entscheidungen mit dem Event Bus, Correlation IDs und Trust-Snapshots.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from modules.core import event_bus
from modules.logger import logger

ALLOWED_DECISION_PHASES = {"proposed", "reviewed", "rejected", "executed", "outcome_evaluated"}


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


def ensure_decision_schema(db_path: str | None = None) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS decisions (
                record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                decision_id TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                correlation_id TEXT NOT NULL,
                source_agent TEXT NOT NULL,
                topic TEXT NOT NULL,
                problem TEXT NOT NULL,
                chosen_option TEXT NOT NULL,
                alternatives TEXT NOT NULL DEFAULT '[]',
                capability_used TEXT,
                risk_score REAL NOT NULL DEFAULT 0.0,
                trust_snapshot TEXT NOT NULL DEFAULT '{}',
                phase TEXT NOT NULL DEFAULT 'proposed',
                outcome_status TEXT,
                outcome_metrics TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                UNIQUE(decision_id, version)
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_decisions_id ON decisions(decision_id);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_decisions_correlation ON decisions(correlation_id);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_decisions_phase ON decisions(phase, created_at DESC);")
        con.commit()
    finally:
        con.close()


def record_decision(
    *,
    decision_id: str | None = None,
    correlation_id: str,
    source_agent: str,
    topic: str,
    problem: str,
    chosen_option: str,
    alternatives: List[Dict[str, Any]] | None = None,
    capability_used: str | None = None,
    risk_score: float = 0.0,
    trust_snapshot: Dict[str, Any] | None = None,
    phase: str = "proposed",
    outcome_status: str | None = None,
    outcome_metrics: Dict[str, Any] | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    ensure_decision_schema(db_path)
    did = str(decision_id or f"dec_{uuid.uuid4().hex[:12]}").strip()
    cid = str(correlation_id or "").strip()
    agent = str(source_agent or "").strip()
    ph = str(phase or "proposed").strip().lower()

    if not cid:
        return {"ok": False, "error": "correlation_id is required"}
    if not agent:
        return {"ok": False, "error": "source_agent is required"}
    if ph not in ALLOWED_DECISION_PHASES:
        return {"ok": False, "error": f"invalid phase: {ph} (allowed: {ALLOWED_DECISION_PHASES})"}

    con = _connect(db_path)
    now = _utc_now()
    try:
        # Determine next version number for this decision_id
        row = con.execute("SELECT MAX(version) FROM decisions WHERE decision_id = ?;", (did,)).fetchone()
        current_version = int((row or [0])[0] or 0)
        next_version = current_version + 1

        alts_json = json.dumps(alternatives or [], ensure_ascii=False)
        trust_json = json.dumps(trust_snapshot or {}, ensure_ascii=False)
        metrics_json = json.dumps(outcome_metrics or {}, ensure_ascii=False)

        con.execute(
            """
            INSERT INTO decisions (
                decision_id, version, correlation_id, source_agent, topic, problem, chosen_option,
                alternatives, capability_used, risk_score, trust_snapshot, phase, outcome_status,
                outcome_metrics, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                did,
                next_version,
                cid,
                agent,
                str(topic or "").strip(),
                str(problem or "").strip(),
                str(chosen_option or "").strip(),
                alts_json,
                str(capability_used).strip() if capability_used else None,
                float(risk_score or 0.0),
                trust_json,
                ph,
                str(outcome_status).strip() if outcome_status else None,
                metrics_json,
                now,
            ),
        )
        con.commit()
    except Exception as exc:
        logger.error("[decision_store] Failed to record decision | did=%s error=%s", did, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        con.close()

    # Automatically publish Event Bus trace
    event_payload = {
        "schema_version": "v1",
        "source_agent": agent,
        "event_type": f"decision.{ph}",
        "correlation_id": cid,
        "payload": {
            "decision_id": did,
            "version": next_version,
            "topic": topic,
            "problem": problem,
            "chosen_option": chosen_option,
            "phase": ph,
            "outcome_status": outcome_status,
        },
        "trust_context": trust_snapshot or {},
    }
    event_bus.publish_event(event_payload, db_path=db_path)

    return {
        "ok": True,
        "decision_id": did,
        "version": next_version,
        "phase": ph,
        "correlation_id": cid,
        "recorded_at": now,
    }


def get_decision_history(decision_id: str, db_path: str | None = None) -> Dict[str, Any]:
    ensure_decision_schema(db_path)
    did = str(decision_id or "").strip()
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT * FROM decisions WHERE decision_id = ? ORDER BY version ASC;", (did,)
        ).fetchall()
        items = []
        for r in rows:
            it = dict(r)
            it["alternatives"] = json.loads(it.get("alternatives") or "[]")
            it["trust_snapshot"] = json.loads(it.get("trust_snapshot") or "{}")
            it["outcome_metrics"] = json.loads(it.get("outcome_metrics") or "{}")
            items.append(it)
        return {"ok": True, "decision_id": did, "versions": items, "count": len(items)}
    finally:
        con.close()


def list_decisions_by_correlation(correlation_id: str, db_path: str | None = None) -> Dict[str, Any]:
    ensure_decision_schema(db_path)
    cid = str(correlation_id or "").strip()
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT * FROM decisions WHERE correlation_id = ? ORDER BY record_id ASC;", (cid,)
        ).fetchall()
        items = []
        for r in rows:
            it = dict(r)
            it["alternatives"] = json.loads(it.get("alternatives") or "[]")
            it["trust_snapshot"] = json.loads(it.get("trust_snapshot") or "{}")
            it["outcome_metrics"] = json.loads(it.get("outcome_metrics") or "{}")
            items.append(it)
        return {"ok": True, "correlation_id": cid, "items": items, "count": len(items)}
    finally:
        con.close()
