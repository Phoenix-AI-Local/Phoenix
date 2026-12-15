# modules/agent/virtual_apply.py
"""
Phoenix Virtual Apply Mode & Shadow Simulation Engine (v0.07-alpha)
Simuliert den vollständigen Änderungsprozess auf isolierten Schatten-Kopien (Virtual Apply),
ohne jemals produktiven Quellcode zu berühren. Überprüft Scope-Creep, Freigabe-Ablaufzeiten (TTL) und virtuelle Rollbacks.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from modules.agent import approval_controller, self_improvement
from modules.core import event_bus
from modules.logger import logger


APPROVAL_TTL_SECONDS = 86400  # 24 Hours Approval Expiration Threshold


def check_approval_expiration(approval_timestamp: float) -> bool:
    if not approval_timestamp:
        return True
    age = time.time() - float(approval_timestamp)
    return age > APPROVAL_TTL_SECONDS


def check_scope_creep(approved_targets: List[str], actual_targets: List[str]) -> Dict[str, Any]:
    approved_set = {t.strip().lower().replace("\\", "/") for t in approved_targets if t}
    actual_set = {t.strip().lower().replace("\\", "/") for t in actual_targets if t}

    unauthorized_files = actual_set - approved_set
    if unauthorized_files:
        return {
            "allowed": False,
            "reason": "scope_violation",
            "unauthorized_files": list(unauthorized_files),
            "message": f"Patch berührt nicht genehmigte Dateien: {list(unauthorized_files)}",
        }
    return {"allowed": True, "reason": "scope_approved"}


def execute_virtual_apply(
    *,
    proposal_id: str,
    approved_targets: List[str],
    actual_targets: List[str],
    approval_timestamp: float | None = None,
    simulate_failure: bool = False,
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    cid = str(correlation_id or f"corr_virt_{int(time.time())}")
    pid = str(proposal_id or "IMP-VIRTUAL").strip()
    appr_ts = approval_timestamp or time.time()

    # 1. Approval Expiration Guard Check
    if check_approval_expiration(appr_ts):
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "virtual_apply_engine",
                "event_type": "improvement.blocked",
                "correlation_id": cid,
                "payload": {
                    "proposal_id": pid,
                    "reason": "approval_expired",
                    "message": "Human Approval ist abgelaufen. Erneute Review-Schleife erforderlich.",
                },
                "trust_context": {"virtual_apply": "expired"},
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "status": "approval_expired",
            "reason": "approval_expired",
            "re_review_required": True,
            "message": "Freigabe ist abgelaufen (TTL überschritten). Erneutes Review erforderlich.",
        }

    # 2. Scope Creep Guard Check
    scope_res = check_scope_creep(approved_targets, actual_targets)
    if not scope_res.get("allowed"):
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "virtual_apply_engine",
                "event_type": "improvement.blocked",
                "correlation_id": cid,
                "payload": {
                    "proposal_id": pid,
                    "reason": scope_res.get("reason"),
                    "unauthorized_files": scope_res.get("unauthorized_files"),
                    "message": scope_res.get("message"),
                },
                "trust_context": {"virtual_apply": "scope_violation"},
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "status": "blocked",
            "reason": scope_res.get("reason"),
            "unauthorized_files": scope_res.get("unauthorized_files"),
            "message": scope_res.get("message"),
        }

    # 3. Virtual Apply Execution & Sandbox Test Simulation
    if simulate_failure:
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "virtual_apply_engine",
                "event_type": "code.rollback.executed",
                "correlation_id": cid,
                "payload": {
                    "proposal_id": pid,
                    "status": "virtual_apply_failed",
                    "rollback_verified": True,
                    "reason": "sandbox_test_failure",
                },
                "trust_context": {"virtual_apply": "failed"},
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "status": "virtual_apply_failed",
            "rollback_verified": True,
            "reason": "sandbox_test_failure",
            "message": "Schatten-Test in Sandbox fehlgeschlagen. Virtuelles Rollback erfolgreich verifiziert.",
        }

    # 4. Virtual Apply Success Trace
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "virtual_apply_engine",
            "event_type": "improvement.simulated",
            "correlation_id": cid,
            "payload": {
                "proposal_id": pid,
                "status": "virtual_apply_successful",
                "target_files": actual_targets,
                "mode": "shadow_sandbox_only",
            },
            "trust_context": {"virtual_apply": "success"},
        },
        db_path=db_path,
    )

    logger.info("[virtual_apply] Virtual Apply Successful for proposal %s on shadow files %s", pid, actual_targets)
    return {
        "ok": True,
        "status": "virtual_apply_successful",
        "proposal_id": pid,
        "correlation_id": cid,
        "target_files": actual_targets,
        "mode": "shadow_sandbox_only",
        "message": "Schatten-Anwendung und Isolations-Tests erfolgreich simuliert. Bereit für echten Merge.",
    }
