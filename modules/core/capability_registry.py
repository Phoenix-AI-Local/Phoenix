# modules/core/capability_registry.py
"""
Phoenix System Capability Registry
Katalogisiert System- und Agentenfähigkeiten mit Voraussetzungen, Eignung und Risiko-Stufen.
"""

from typing import Any, Dict, List, Optional

SYSTEM_CAPABILITIES: Dict[str, Dict[str, Any]] = {
    "python_refactoring": {
        "name": "Python Code Refactoring & Patching",
        "owner_agent": "coding_agent",
        "prerequisites": ["ast_check", "sandbox_eval"],
        "risk_level": "medium",
        "permissions_required": ["filesystem_write", "git_commit"],
    },
    "sandbox_code_execution": {
        "name": "Isolated Subprocess Code Evaluation",
        "owner_agent": "testing_agent",
        "prerequisites": ["temp_dir_isolation", "execution_timeout"],
        "risk_level": "low",
        "permissions_required": ["subprocess_exec"],
    },
    "sqlite_database_maintenance": {
        "name": "SQLite Maintenance (VACUUM, PRAGMA optimize, WAL)",
        "owner_agent": "self_improvement_agent",
        "prerequisites": ["db_lock_check"],
        "risk_level": "low",
        "permissions_required": ["database_write"],
    },
    "encrypted_secrets_management": {
        "name": "Encrypted Secrets Storage & Master-Key Rotation",
        "owner_agent": "security_agent",
        "prerequisites": ["vault_master_key"],
        "risk_level": "high",
        "permissions_required": ["secrets_write"],
    },
    "adversarial_criticism": {
        "name": "Adversarial Risk & Proposal Criticism",
        "owner_agent": "critic_agent",
        "prerequisites": ["proposal_diff"],
        "risk_level": "none",
        "permissions_required": ["read_only"],
    },
    "self_improvement.propose": {
        "name": "Self-Improvement Proposal Generation & Sandbox Simulation",
        "owner_agent": "self_improvement_agent",
        "prerequisites": ["boundary_guard_check", "sandbox_eval"],
        "risk_level": "medium",
        "permissions_required": ["proposal_write"],
    },
    "self_improvement.virtual_apply": {
        "name": "Virtual Apply Mode Shadow Patch Simulation",
        "owner_agent": "self_improvement_agent",
        "prerequisites": ["scope_creep_check", "approval_expiration_check"],
        "risk_level": "medium",
        "permissions_required": ["virtual_apply_exec"],
    },
}


def list_capabilities() -> Dict[str, Any]:
    return {"ok": True, "capabilities": SYSTEM_CAPABILITIES, "count": len(SYSTEM_CAPABILITIES)}


def get_capability(cap_id: str) -> Optional[Dict[str, Any]]:
    return SYSTEM_CAPABILITIES.get(str(cap_id).strip().lower())
