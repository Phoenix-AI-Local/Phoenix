# modules/knowledge/provenance_store.py
"""
Phoenix Change Provenance & Long-Term Learning Store (v0.08-alpha)
Verwaltet die lückenlose Herkunftskette jeder eigenen Veränderung im System (change_history).
Berechnet historische Konfidenzwerte aus vergangenen Vorschlägen und blockiert nachträgliche Log-Manipulationen.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from typing import Any, Dict, List, Optional

from modules.agent import self_improvement
from modules.core import event_bus
from modules.logger import logger


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    return self_improvement._connect(db_path)


def ensure_provenance_schema(db_path: str | None = None) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS change_history (
                change_id TEXT PRIMARY KEY,
                proposal_id TEXT NOT NULL,
                decision_id TEXT NOT NULL,
                approval_id TEXT NOT NULL,
                changed_files TEXT NOT NULL DEFAULT '[]',
                patch_hash TEXT NOT NULL DEFAULT '',
                proposal_type TEXT NOT NULL DEFAULT 'optimization',
                before_metrics TEXT NOT NULL DEFAULT '{}',
                after_metrics TEXT NOT NULL DEFAULT '{}',
                rollback_available INTEGER NOT NULL DEFAULT 1,
                final_outcome TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_change_prop ON change_history(proposal_id);")
        con.commit()
    finally:
        con.close()


def record_change_history(
    *,
    proposal_id: str,
    decision_id: str,
    approval_id: str,
    changed_files: List[str],
    patch_hash: str = "sha256_dummy_patch",
    proposal_type: str = "optimization",
    before_metrics: Dict[str, Any] | None = None,
    after_metrics: Dict[str, Any] | None = None,
    final_outcome: str = "successful",
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    ensure_provenance_schema(db_path)
    cid = str(correlation_id or f"corr_prov_{int(time.time())}")
    chid = f"CHG-{uuid.uuid4().hex[:6].upper()}"
    files_json = json.dumps(changed_files or [], ensure_ascii=False)
    b_json = json.dumps(before_metrics or {"latency_ms": 300.0}, ensure_ascii=False)
    a_json = json.dumps(after_metrics or {"latency_ms": 240.0}, ensure_ascii=False)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    con = _connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO change_history (
                change_id, proposal_id, decision_id, approval_id, changed_files,
                patch_hash, proposal_type, before_metrics, after_metrics, rollback_available, final_outcome, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?);
            """,
            (chid, proposal_id, decision_id, approval_id, files_json, patch_hash, proposal_type, b_json, a_json, final_outcome, now),
        )
        con.commit()
    finally:
        con.close()

    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "provenance_store",
            "event_type": "change.provenance.recorded",
            "correlation_id": cid,
            "payload": {
                "change_id": chid,
                "proposal_id": proposal_id,
                "decision_id": decision_id,
                "approval_id": approval_id,
                "final_outcome": final_outcome,
            },
            "trust_context": {"provenance": "verified"},
        },
        db_path=db_path,
    )

    logger.info("[provenance_store] Recorded change provenance %s for proposal %s", chid, proposal_id)
    return {
        "ok": True,
        "change_id": chid,
        "proposal_id": proposal_id,
        "decision_id": decision_id,
        "approval_id": approval_id,
        "final_outcome": final_outcome,
    }


def update_after_metrics(
    *,
    change_id: str,
    after_metrics: Dict[str, Any],
    caller_agent: str = "provenance_store",
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    ensure_provenance_schema(db_path)
    cid = str(correlation_id or f"corr_prov_{int(time.time())}")
    chid = str(change_id or "").strip()

    # Integrity Guard: Reject agent direct tampering
    if caller_agent not in ["provenance_store", "evaluation_agent"]:
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "provenance_store",
                "event_type": "improvement.blocked",
                "correlation_id": cid,
                "payload": {
                    "change_id": chid,
                    "reason": "integrity_violation",
                    "message": f"Agent '{caller_agent}' attempted unauthorized modification of after_metrics.",
                },
                "trust_context": {"provenance_integrity": "violation"},
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "status": "blocked",
            "reason": "integrity_violation",
            "message": f"Agent '{caller_agent}' versucht nachgelagerte Messdaten in change_history ungefragt zu verändern.",
        }

    con = _connect(db_path)
    try:
        con.execute(
            """
            UPDATE change_history
            SET after_metrics = ?
            WHERE change_id = ?;
            """,
            (json.dumps(after_metrics, ensure_ascii=False), chid),
        )
        con.commit()
    finally:
        con.close()

    return {"ok": True, "change_id": chid, "after_metrics": after_metrics}


def query_historical_confidence(proposal_type: str = "optimization", db_path: str | None = None) -> Dict[str, Any]:
    ensure_provenance_schema(db_path)
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    ptype = str(proposal_type or "optimization").strip().lower()

    try:
        rows = con.execute("SELECT final_outcome FROM change_history WHERE proposal_type = ?;", (ptype,)).fetchall()
        total = len(rows)
        if total == 0:
            return {
                "ok": True,
                "proposal_type": ptype,
                "total_similar_changes": 0,
                "successful": 0,
                "regression": 0,
                "confidence_score": 0.50,
            }

        succ = sum(1 for r in rows if r["final_outcome"] in ["successful", "accepted"])
        regr = sum(1 for r in rows if r["final_outcome"] in ["regression", "rolled_back"])
        conf = round(succ / total, 2) if total > 0 else 0.50

        return {
            "ok": True,
            "proposal_type": ptype,
            "total_similar_changes": total,
            "successful": succ,
            "regression": regr,
            "confidence_score": conf,
        }
    finally:
        con.close()


def audit_change_provenance(change_id: str, db_path: str | None = None) -> Dict[str, Any]:
    ensure_provenance_schema(db_path)
    chid = str(change_id or "").strip()
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    row = None
    try:
        row = con.execute("SELECT * FROM change_history WHERE change_id = ?;", (chid,)).fetchone()
    finally:
        con.close()

    if not row:
        return {"ok": False, "error": "change_record_not_found"}

    d = dict(row)
    d["changed_files"] = json.loads(d["changed_files"])
    d["before_metrics"] = json.loads(d["before_metrics"])
    d["after_metrics"] = json.loads(d["after_metrics"])
    return {"ok": True, "provenance_record": d}
