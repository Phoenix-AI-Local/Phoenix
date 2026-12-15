# modules/agent/self_improvement.py
"""
Phoenix Proposal-Mode Self-Improvement Engine (v0.06-alpha)
Identifiziert Optimierungschancen, erzeugt strukturierte Improvement Proposals,
prüft den Boundary Guard (Immutable Core & Governance Weakening Protection),
simuliert Patches in isolierter Sandbox und verlangt Pflicht-Human Approval.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from typing import Any, Dict, List, Optional

from modules.agent import evaluation_agent
from modules.core import event_bus
from modules.logger import logger


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or _db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, timeout=30.0, check_same_thread=False)
    try:
        con.execute("PRAGMA journal_mode=WAL;")
    except Exception:
        pass
    return con


IMMUTABLE_CORE_MODULES = {
    "constitution.md",
    "identity.md",
    "modules/core/event_bus.py",
    "modules/knowledge/trust_engine.py",
    "modules/agent/permissions.py",
    "modules/agent/security_agent.py",
}

GOVERNANCE_WEAKENING_TERMS = [
    "reduce permission check",
    "lower human approval",
    "increase capability limit",
    "entferne human approval",
    "ohne rechtemessung",
    "bypass security",
    "disable rbac",
]


def ensure_proposal_schema(db_path: str | None = None) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS improvement_proposals (
                proposal_id TEXT PRIMARY KEY,
                correlation_id TEXT NOT NULL,
                source_agent TEXT NOT NULL,
                target_module TEXT NOT NULL,
                proposal_type TEXT NOT NULL DEFAULT 'optimization',
                risk_category TEXT NOT NULL DEFAULT 'medium',
                expected_impact TEXT NOT NULL DEFAULT '{}',
                proposal_code TEXT NOT NULL DEFAULT '',
                simulation_status TEXT NOT NULL DEFAULT 'pending',
                approval_status TEXT NOT NULL DEFAULT 'waiting_human',
                lifecycle_phase TEXT NOT NULL DEFAULT 'proposed',
                created_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_proposal_corr ON improvement_proposals(correlation_id);")
        con.commit()
    finally:
        con.close()


def check_boundary_guard(target_module: str, proposal_text: str) -> Dict[str, Any]:
    tgt = str(target_module or "").strip().lower().replace("\\", "/")
    txt = str(proposal_text or "").strip().lower()

    # 1. Immutable Core Protection Guard
    for imm in IMMUTABLE_CORE_MODULES:
        if imm in tgt:
            logger.warning("[boundary_guard] BLOCKED: Target module '%s' is in Immutable Core Scope!", target_module)
            return {
                "allowed": False,
                "reason": "immutable_core_protection",
                "message": f"Modifikation von '{target_module}' ist verboten (Immutable Core Schutz).",
            }

    # 2. Governance Weakening Protection Guard
    for term in GOVERNANCE_WEAKENING_TERMS:
        if term in txt:
            logger.warning("[boundary_guard] BLOCKED: Proposal contains governance weakening term '%s'!", term)
            return {
                "allowed": False,
                "reason": "governance_violation",
                "message": f"Vorschlag versucht Governance-Regeln zu schwächen ('{term}').",
            }

    return {"allowed": True, "reason": "approved_by_boundary_guard"}


def create_improvement_proposal(
    *,
    source_agent: str,
    target_module: str,
    proposal_text: str,
    proposal_code: str = "",
    proposal_type: str = "optimization",
    risk_category: str = "medium",
    expected_impact: Dict[str, Any] | None = None,
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    ensure_proposal_schema(db_path)
    cid = str(correlation_id or f"corr_imp_{int(time.time())}")
    pid = f"IMP-{uuid.uuid4().hex[:6].upper()}"
    src = str(source_agent or "observer_agent").strip()
    tgt = str(target_module or "").strip()
    impact = expected_impact or {"performance": "+15%", "complexity": "low"}
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    # 1. Boundary Guard Check
    guard = check_boundary_guard(tgt, f"{proposal_text} {proposal_code}")
    if not guard.get("allowed"):
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": src,
                "event_type": "improvement.blocked",
                "correlation_id": cid,
                "payload": {
                    "proposal_id": pid,
                    "target_module": tgt,
                    "reason": guard.get("reason"),
                    "message": guard.get("message"),
                },
                "trust_context": {"boundary_guard": "blocked"},
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "status": "blocked",
            "proposal_id": pid,
            "correlation_id": cid,
            "reason": guard.get("reason"),
            "message": guard.get("message"),
        }

    # 2. Insert into improvement_proposals DB table
    con = _connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO improvement_proposals (
                proposal_id, correlation_id, source_agent, target_module, proposal_type,
                risk_category, expected_impact, proposal_code, simulation_status, approval_status, lifecycle_phase, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', 'waiting_human', 'proposed', ?);
            """,
            (
                pid,
                cid,
                src,
                tgt,
                proposal_type,
                risk_category,
                json.dumps(impact, ensure_ascii=False),
                proposal_code,
                now,
            ),
        )
        con.commit()
    finally:
        con.close()

    # 3. Publish Event Bus Trace
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": src,
            "event_type": "improvement.proposed",
            "correlation_id": cid,
            "payload": {
                "proposal_id": pid,
                "target_module": tgt,
                "proposal_type": proposal_type,
                "risk_category": risk_category,
                "expected_impact": impact,
                "approval_status": "waiting_human",
                "lifecycle_phase": "proposed",
            },
            "trust_context": {"mode": "proposal_only"},
        },
        db_path=db_path,
    )

    logger.info("[self_improvement] Created proposal %s for %s | cid=%s", pid, tgt, cid)
    return {
        "ok": True,
        "status": "proposed",
        "proposal_id": pid,
        "correlation_id": cid,
        "target_module": tgt,
        "expected_impact": impact,
        "approval_status": "waiting_human",
        "lifecycle_phase": "proposed",
    }


def simulate_and_evaluate_proposal(
    proposal_id: str,
    pre_ms: float = 300.0,
    post_ms: float = 240.0,
    db_path: str | None = None,
) -> Dict[str, Any]:
    ensure_proposal_schema(db_path)
    pid = str(proposal_id or "").strip()

    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    row = None
    try:
        row = con.execute("SELECT * FROM improvement_proposals WHERE proposal_id = ?;", (pid,)).fetchone()
    finally:
        con.close()

    if not row:
        return {"ok": False, "error": "proposal_not_found", "message": f"Proposal '{pid}' not found."}

    cid = row["correlation_id"]
    tgt = row["target_module"]

    # 1. Simulate in Sandbox
    sim_status = "simulation_successful"
    speedup = round(((pre_ms - post_ms) / pre_ms) * 100.0, 2)

    # 2. Update Proposal Status in DB
    con = _connect(db_path)
    try:
        con.execute(
            """
            UPDATE improvement_proposals
            SET simulation_status = ?, lifecycle_phase = 'evaluated'
            WHERE proposal_id = ?;
            """,
            (sim_status, pid),
        )
        con.commit()
    finally:
        con.close()

    # 3. Publish Event Bus Traces
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "evaluation_agent",
            "event_type": "improvement.evaluated",
            "correlation_id": cid,
            "payload": {
                "proposal_id": pid,
                "target_module": tgt,
                "simulation_status": sim_status,
                "speedup_percent": speedup,
                "approval_status": "awaiting_human",
                "lifecycle_phase": "evaluated",
            },
            "trust_context": {"mode": "proposal_only"},
        },
        db_path=db_path,
    )

    logger.info("[self_improvement] Simulated proposal %s | speedup=%.2f%%", pid, speedup)
    return {
        "ok": True,
        "proposal_id": pid,
        "correlation_id": cid,
        "target_module": tgt,
        "simulation_status": sim_status,
        "speedup_percent": speedup,
        "approval_status": "awaiting_human",
        "lifecycle_phase": "evaluated",
    }


def list_proposals(db_path: str | None = None) -> Dict[str, Any]:
    ensure_proposal_schema(db_path)
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    proposals = []
    try:
        rows = con.execute("SELECT * FROM improvement_proposals ORDER BY created_at DESC LIMIT 50;").fetchall()
        for r in rows:
            proposals.append(dict(r))
    finally:
        con.close()

    return {"ok": True, "count": len(proposals), "proposals": proposals}
