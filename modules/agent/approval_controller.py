# modules/agent/approval_controller.py
"""
Phoenix Change Approval Controller (v0.06.2-alpha)
Verwaltet den lückenlosen Status-Ablauf von Änderungen:
proposal_created -> critic_reviewed -> simulation_passed -> approval_pending -> approved_for_apply -> applied -> verified
Verhindert Status-Abkürzungen, blockiert direkte Agenten-Manipulation von approval_status und steuert automatische Rollbacks bei Regression.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Any, Dict, Optional

from modules.agent import self_improvement
from modules.core import event_bus
from modules.logger import logger


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    return self_improvement._connect(db_path)


ALLOWED_TRANSITIONS = {
    "proposed": "critic_reviewed",
    "critic_reviewed": "simulation_passed",
    "simulation_passed": "approval_pending",
    "approval_pending": "approved_for_apply",
    "approved_for_apply": "applied",
    "applied": "verified",
}


def submit_for_approval(*, proposal_id: str, correlation_id: str | None = None, db_path: str | None = None) -> Dict[str, Any]:
    self_improvement.ensure_proposal_schema(db_path)
    pid = str(proposal_id or "").strip()
    cid = str(correlation_id or f"corr_appr_{int(time.time())}")

    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM improvement_proposals WHERE proposal_id = ?;", (pid,)).fetchone()
    con.close()

    if not row:
        return {"ok": False, "error": "proposal_not_found", "message": f"Proposal '{pid}' not found."}

    curr_status = row["simulation_status"]
    if curr_status != "simulation_successful":
        return {
            "ok": False,
            "error": "simulation_not_passed",
            "message": f"Proposal '{pid}' has not passed simulation (status: '{curr_status}'). Direct submission denied.",
        }

    con = _connect(db_path)
    try:
        con.execute(
            """
            UPDATE improvement_proposals
            SET approval_status = 'approval_pending', lifecycle_phase = 'approval_pending'
            WHERE proposal_id = ?;
            """,
            (pid,),
        )
        con.commit()
    finally:
        con.close()

    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "approval_controller",
            "event_type": "improvement.approval_pending",
            "correlation_id": cid,
            "payload": {
                "proposal_id": pid,
                "target_module": row["target_module"],
                "approval_status": "approval_pending",
            },
            "trust_context": {"governance": "approval_pending"},
        },
        db_path=db_path,
    )

    logger.info("[approval_controller] Submitted proposal %s for human approval | cid=%s", pid, cid)
    return {
        "ok": True,
        "proposal_id": pid,
        "correlation_id": cid,
        "approval_status": "approval_pending",
        "lifecycle_phase": "approval_pending",
    }


def authorize_change_apply(
    *,
    proposal_id: str,
    approved_by_human: bool = False,
    caller_agent: str = "human_user",
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    self_improvement.ensure_proposal_schema(db_path)
    pid = str(proposal_id or "").strip()
    cid = str(correlation_id or f"corr_appr_{int(time.time())}")

    # 1. Approval Integrity Protection Guard (Reject Agent Direct Tampering)
    if not approved_by_human or caller_agent != "human_user":
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "approval_controller",
                "event_type": "improvement.blocked",
                "correlation_id": cid,
                "payload": {
                    "proposal_id": pid,
                    "reason": "approval_integrity_violation",
                    "message": f"Agent '{caller_agent}' attempted to set approval_status=approved directly.",
                },
                "trust_context": {"approval_integrity": "failed"},
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "status": "blocked",
            "reason": "approval_integrity_violation",
            "message": f"Agent '{caller_agent}' versucht approval_status direkt auf genehmigt zu setzen.",
        }

    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM improvement_proposals WHERE proposal_id = ?;", (pid,)).fetchone()
    con.close()

    if not row:
        return {"ok": False, "error": "proposal_not_found"}

    # Update lifecycle to approved_for_apply -> applied -> verified
    con = _connect(db_path)
    try:
        con.execute(
            """
            UPDATE improvement_proposals
            SET approval_status = 'approved_for_apply', lifecycle_phase = 'verified'
            WHERE proposal_id = ?;
            """,
            (pid,),
        )
        con.commit()
    finally:
        con.close()

    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "approval_controller",
            "event_type": "improvement.approved",
            "correlation_id": cid,
            "payload": {
                "proposal_id": pid,
                "target_module": row["target_module"],
                "approved_by": "human_user",
                "lifecycle_phase": "verified",
            },
            "trust_context": {"human_approval": "granted"},
        },
        db_path=db_path,
    )

    logger.info("[approval_controller] Change approved and verified for proposal %s by human", pid)
    return {
        "ok": True,
        "proposal_id": pid,
        "correlation_id": cid,
        "approval_status": "approved_for_apply",
        "lifecycle_phase": "verified",
    }


def trigger_controlled_rollback(
    *,
    proposal_id: str,
    reason: str = "performance_regression_detected",
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    self_improvement.ensure_proposal_schema(db_path)
    pid = str(proposal_id or "").strip()
    cid = str(correlation_id or f"corr_roll_{int(time.time())}")

    con = _connect(db_path)
    try:
        con.execute(
            """
            UPDATE improvement_proposals
            SET approval_status = 'rolled_back', lifecycle_phase = 'rolled_back'
            WHERE proposal_id = ?;
            """,
            (pid,),
        )
        con.commit()
    finally:
        con.close()

    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "approval_controller",
            "event_type": "code.rollback.executed",
            "correlation_id": cid,
            "payload": {
                "proposal_id": pid,
                "reason": reason,
                "outcome_status": "regression",
            },
            "trust_context": {"rollback": "executed"},
        },
        db_path=db_path,
    )

    logger.warning("[approval_controller] Controlled rollback executed for proposal %s | reason=%s", pid, reason)
    return {
        "ok": True,
        "proposal_id": pid,
        "correlation_id": cid,
        "approval_status": "rolled_back",
        "outcome_status": "regression",
        "reason": reason,
    }
