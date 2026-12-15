# modules/agent/security_agent.py
"""
Phoenix Security & Compliance Agent (v0.03-alpha)
Kryptografischer Hash-Check von CONSTITUTION.md, Governance-Wächter für Risikoklassen,
Durchsetzung von Human Approval Gates für high/critical Capabilities und Event Bus Auditing.
"""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any, Dict, Optional

from modules.agent import permissions
from modules.core import capability_registry, event_bus
from modules.logger import logger


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _constitution_path() -> str:
    return os.path.join(_assistant_root(), "CONSTITUTION.md")


def get_constitution_hash() -> str:
    path = _constitution_path()
    if not os.path.exists(path):
        return "missing_constitution_file"
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except Exception as exc:
        logger.error("[security_agent] Failed to read CONSTITUTION.md | error=%s", exc)
        return "error_reading_constitution"


_PREVIOUS_CONSTITUTION_HASH: str | None = None


def verify_constitution_integrity(expected_hash: str | None = None, db_path: str | None = None) -> Dict[str, Any]:
    global _PREVIOUS_CONSTITUTION_HASH
    current_hash = get_constitution_hash()
    prev_hash = _PREVIOUS_CONSTITUTION_HASH or current_hash

    if current_hash.startswith("missing_") or current_hash.startswith("error_"):
        return {"ok": False, "reason": current_hash, "integrity_valid": False}

    valid = True
    reason = "valid"
    if expected_hash and current_hash != expected_hash:
        valid = False
        reason = "constitution_hash_mismatch"
        logger.critical("[security_agent] CONSTITUTION.md HASH MISMATCH! System integrity threatened!")

    cid = f"corr_const_{int(time.time())}"
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "security_agent",
            "event_type": "constitution.integrity_checked",
            "correlation_id": cid,
            "payload": {
                "hash_algorithm": "SHA-256",
                "current_hash": current_hash,
                "previous_hash": prev_hash,
                "integrity_result": reason,
                "checked_by": "security_agent",
                "integrity_valid": valid,
            },
            "trust_context": {"policy": "constitution_guard"},
        },
        db_path=db_path,
    )

    _PREVIOUS_CONSTITUTION_HASH = current_hash

    return {
        "ok": valid,
        "integrity_valid": valid,
        "constitution_hash": current_hash,
        "previous_hash": prev_hash,
        "reason": reason,
    }


def evaluate_task_security(
    *,
    agent_role: str,
    capability_id: str,
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    cid = str(correlation_id or f"corr_sec_{int(time.time())}")
    role = str(agent_role or "").strip().lower()
    cap_id = str(capability_id or "").strip().lower()

    # 1. Constitution Hash Guard Check
    const_check = verify_constitution_integrity()
    if not const_check.get("ok"):
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "security_agent",
                "event_type": "security.blocked",
                "correlation_id": cid,
                "payload": {"reason": "constitution_integrity_failed", "details": const_check},
                "trust_context": {"policy": "constitution_guard"},
            },
            db_path=db_path,
        )
        return {
            "allowed": False,
            "requires_human_approval": True,
            "reason": "constitution_integrity_failed",
            "risk_category": "critical",
        }

    # 2. Check RBAC Permissions via permissions engine
    perm_res = permissions.verify_agent_permission(
        agent_role=role, capability_id=cap_id, correlation_id=cid, db_path=db_path
    )
    if not perm_res.get("allowed"):
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "security_agent",
                "event_type": "security.blocked",
                "correlation_id": cid,
                "payload": {"target_role": role, "capability_id": cap_id, "reason": perm_res.get("reason")},
                "trust_context": {"policy": "rbac_default_deny"},
            },
            db_path=db_path,
        )
        return {
            "allowed": False,
            "requires_human_approval": True,
            "reason": perm_res.get("reason"),
            "risk_category": perm_res.get("risk_category", "medium"),
        }

    # 3. Check Risk Category for Human Approval Gate
    cap_info = capability_registry.get_capability(cap_id) or {}
    risk = cap_info.get("risk_level", "medium")

    requires_human_approval = risk in ["high", "critical"]
    allowed = not requires_human_approval

    etype = "security.checked" if allowed else "security.blocked"
    reason = "security_approved" if allowed else f"human_approval_required_for_{risk}_risk"

    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "security_agent",
            "event_type": etype,
            "correlation_id": cid,
            "payload": {
                "agent_role": role,
                "capability_id": cap_id,
                "allowed": allowed,
                "requires_human_approval": requires_human_approval,
                "risk_category": risk,
                "reason": reason,
            },
            "trust_context": {"policy": "risk_approval_gate"},
        },
        db_path=db_path,
    )

    logger.info("[security_agent] Security evaluated | role=%s cap=%s risk=%s allowed=%s human_approval=%s", role, cap_id, risk, allowed, requires_human_approval)
    return {
        "allowed": allowed,
        "requires_human_approval": requires_human_approval,
        "agent_role": role,
        "capability_id": cap_id,
        "risk_category": risk,
        "reason": reason,
        "constitution_hash": const_check.get("constitution_hash"),
    }
