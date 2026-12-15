# modules/agent/permissions.py
"""
Phoenix Agent Permission & RBAC Engine (v0.02-alpha)
Striktes Default Deny Prinzip, Capability-basierte Rechtekontrolle,
Risikoklassifizierung (none, low, medium, high, critical) und Event-Bus Audit-Logging.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from modules.core import capability_registry, event_bus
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


# Baseline Default Deny Permission Policy per Agent Role
DEFAULT_ROLE_CAPABILITIES: Dict[str, List[str]] = {
    "coding_agent": ["python_refactoring", "sandbox_code_execution"],
    "testing_agent": ["sandbox_code_execution"],
    "self_improvement_agent": ["sqlite_database_maintenance", "sandbox_code_execution"],
    "security_agent": ["encrypted_secrets_management"],
    "critic_agent": ["adversarial_criticism"],
    "tool_agent": ["sandbox_code_execution"],
    "conversation_agent": [],
}


def ensure_permission_schema(db_path: str | None = None) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_capability_grants (
                grant_id TEXT PRIMARY KEY,
                agent_role TEXT NOT NULL,
                capability_id TEXT NOT NULL,
                granted_by TEXT NOT NULL DEFAULT 'system_policy',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE(agent_role, capability_id)
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_grants_role ON agent_capability_grants(agent_role);")

        # Seed baseline policies
        now = _utc_now()
        for role, caps in DEFAULT_ROLE_CAPABILITIES.items():
            for cap_id in caps:
                gid = f"grant_{role}_{cap_id}"
                con.execute(
                    """
                    INSERT INTO agent_capability_grants (grant_id, agent_role, capability_id, granted_by, is_active, created_at)
                    VALUES (?, ?, ?, 'default_policy', 1, ?)
                    ON CONFLICT(agent_role, capability_id) DO NOTHING;
                    """,
                    (gid, role, cap_id, now),
                )
        con.commit()
    finally:
        con.close()


def verify_agent_permission(
    *,
    agent_role: str,
    capability_id: str,
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    ensure_permission_schema(db_path)
    role = str(agent_role or "").strip().lower()
    cap_id = str(capability_id or "").strip().lower()
    cid = str(correlation_id or f"corr_perm_{int(time.time())}")

    cap_info = capability_registry.get_capability(cap_id)
    if not cap_info:
        # Unknown capability -> Strict Default Deny
        reason = f"unknown_capability: '{cap_id}' is not registered in System Capability Registry"
        _audit_permission_event(role, cap_id, allowed=False, risk="unknown", reason=reason, correlation_id=cid, db_path=db_path)
        return {"allowed": False, "reason": reason, "risk_category": "critical"}

    risk_category = cap_info.get("risk_level", "medium")

    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            """
            SELECT is_active FROM agent_capability_grants
            WHERE agent_role = ? AND capability_id = ? AND is_active = 1
            LIMIT 1;
            """,
            (role, cap_id),
        ).fetchone()

        if row:
            allowed = True
            reason = "permission_granted"
        else:
            # Default Deny principle
            allowed = False
            reason = f"default_deny: agent_role '{role}' is not granted capability '{cap_id}'"

        _audit_permission_event(role, cap_id, allowed=allowed, risk=risk_category, reason=reason, correlation_id=cid, db_path=db_path)
        return {
            "allowed": allowed,
            "agent_role": role,
            "capability_id": cap_id,
            "risk_category": risk_category,
            "reason": reason,
            "prerequisites": cap_info.get("prerequisites", []),
        }
    finally:
        con.close()


def _audit_permission_event(
    agent_role: str,
    capability_id: str,
    allowed: bool,
    risk: str,
    reason: str,
    correlation_id: str,
    db_path: str | None = None,
) -> None:
    etype = "capability.checked" if allowed else "capability.denied"
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "permission_engine",
            "event_type": etype,
            "correlation_id": correlation_id,
            "payload": {
                "target_agent_role": agent_role,
                "capability_id": capability_id,
                "allowed": allowed,
                "risk_category": risk,
                "reason": reason,
            },
            "trust_context": {"policy": "default_deny"},
        },
        db_path=db_path,
    )
    logger.info("[permissions] Capability checked | role=%s cap=%s allowed=%s risk=%s", agent_role, capability_id, allowed, risk)


def list_agent_grants(agent_role: str, db_path: str | None = None) -> Dict[str, Any]:
    ensure_permission_schema(db_path)
    role = str(agent_role or "").strip().lower()
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT * FROM agent_capability_grants WHERE agent_role = ? AND is_active = 1;", (role,)
        ).fetchall()
        return {"ok": True, "agent_role": role, "grants": [dict(r) for r in rows], "count": len(rows)}
    finally:
        con.close()
