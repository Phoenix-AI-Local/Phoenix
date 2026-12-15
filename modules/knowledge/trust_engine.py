# modules/knowledge/trust_engine.py
"""
Phoenix Trust Engine 2.0 (v0.02-alpha)
Multi-Dimensionales Vertrauensmodell mit domänenspezifischen Profilen:
- source_reliability
- version_compatibility
- execution_validation
- historical_success
- self_confidence (Metakognition)

Wichtig: Trust ist ein reines BEWERTUNGSSYSTEM und gewährt NIEMALS automatisch Systemrechte!
Event-Bus Integration: Publiziert `trust.updated` und `trust.demoted` Traces.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from modules.core import event_bus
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


SOURCE_BASE_RELIABILITY = {
    "official_doc": 0.95,
    "user_directive": 0.95,
    "local_test_verified": 0.90,
    "community_qna": 0.70,
    "unverified_llm_draft": 0.40,
}

DOMAIN_TRUST_PROFILES = {
    "code": {
        "execution_validation": 0.45,
        "version_compatibility": 0.25,
        "historical_success": 0.20,
        "source_reliability": 0.10,
    },
    "knowledge": {
        "source_reliability": 0.45,
        "version_compatibility": 0.35,
        "execution_validation": 0.20,
    },
    "decision": {
        "historical_success": 0.40,
        "self_confidence": 0.30,
        "execution_validation": 0.30,
    },
}


def ensure_trust_schema(db_path: str | None = None) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS trust_scores_v2 (
                source_id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT 'general',
                domain TEXT NOT NULL DEFAULT 'code',
                source_reliability REAL NOT NULL DEFAULT 0.5,
                version_compatibility REAL NOT NULL DEFAULT 0.8,
                execution_validation REAL NOT NULL DEFAULT 0.5,
                historical_success REAL NOT NULL DEFAULT 0.5,
                self_confidence REAL NOT NULL DEFAULT 0.7,
                final_confidence REAL NOT NULL DEFAULT 0.5,
                success_count INTEGER NOT NULL DEFAULT 0,
                failure_count INTEGER NOT NULL DEFAULT 0,
                rollback_penalty REAL NOT NULL DEFAULT 0.0,
                updated_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_trust_domain ON trust_scores_v2(domain);")
        con.commit()
    finally:
        con.close()


def calculate_multidimensional_trust(
    *,
    domain: str = "code",
    source_type: str = "unverified_llm_draft",
    version_compatibility: float = 0.8,
    execution_validation: float = 0.5,
    success_count: int = 0,
    failure_count: int = 0,
    self_confidence: float = 0.7,
    rollback_penalty: float = 0.0,
) -> Dict[str, float]:
    dom = str(domain or "code").strip().lower()
    stype = str(source_type or "unverified_llm_draft").strip().lower()
    weights = DOMAIN_TRUST_PROFILES.get(dom, DOMAIN_TRUST_PROFILES["code"])

    rel = SOURCE_BASE_RELIABILITY.get(stype, 0.5)
    ver = max(0.0, min(1.0, float(version_compatibility)))
    exe = max(0.0, min(1.0, float(execution_validation)))
    conf = max(0.0, min(1.0, float(self_confidence)))

    total = success_count + failure_count
    if total > 0:
        hist = success_count / total
    else:
        hist = 0.5

    # Compute weighted sum
    score = 0.0
    for factor, weight in weights.items():
        if factor == "source_reliability":
            score += rel * weight
        elif factor == "version_compatibility":
            score += ver * weight
        elif factor == "execution_validation":
            score += exe * weight
        elif factor == "historical_success":
            score += hist * weight
        elif factor == "self_confidence":
            score += conf * weight

    # Deduct rollback penalty
    final_conf = max(0.0, min(1.0, score - float(rollback_penalty)))

    return {
        "source_reliability": round(rel, 2),
        "version_compatibility": round(ver, 2),
        "execution_validation": round(exe, 2),
        "historical_success": round(hist, 2),
        "self_confidence": round(conf, 2),
        "final_confidence": round(final_conf, 2),
    }


def calculate_trust_score(
    source_type: str = "unverified_llm_draft",
    success_count: int = 0,
    failure_count: int = 0,
    domain: str = "knowledge",
    version_compatibility: float = 1.0,
    execution_validation: float | None = None,
) -> float:
    if execution_validation is None:
        execution_validation = 0.9 if success_count > failure_count else 0.2
    scores = calculate_multidimensional_trust(
        domain=domain,
        source_type=source_type,
        version_compatibility=version_compatibility,
        execution_validation=execution_validation,
        success_count=success_count,
        failure_count=failure_count,
    )
    return scores.get("final_confidence", 0.5)


def evaluate_and_record_trust(
    *,
    source_id: str,
    source_type: str,
    domain: str = "code",
    topic: str = "general",
    passed: bool,
    version_compat: float = 0.9,
    correlation_id: str | None = None,
    source_agent: str = "trust_manager",
    db_path: str | None = None,
) -> Dict[str, Any]:
    ensure_trust_schema(db_path)
    sid = str(source_id or "").strip()
    stype = str(source_type or "unverified_llm_draft").strip().lower()
    dom = str(domain or "code").strip().lower()
    cid = str(correlation_id or f"corr_trust_{int(time.time())}")

    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    now = _utc_now()
    try:
        row = con.execute("SELECT * FROM trust_scores_v2 WHERE source_id = ? LIMIT 1;", (sid,)).fetchone()
        if row:
            succ = row["success_count"] + (1 if passed else 0)
            fail = row["failure_count"] + (0 if passed else 1)
            penalty = row["rollback_penalty"] + (0.0 if passed else 0.10)
        else:
            succ = 1 if passed else 0
            fail = 0 if passed else 1
            penalty = 0.0 if passed else 0.10

        exe_val = 0.95 if passed else 0.10
        scores = calculate_multidimensional_trust(
            domain=dom,
            source_type=stype,
            version_compatibility=version_compat,
            execution_validation=exe_val,
            success_count=succ,
            failure_count=fail,
            rollback_penalty=penalty,
        )

        con.execute(
            """
            INSERT INTO trust_scores_v2 (
                source_id, source_type, topic, domain, source_reliability, version_compatibility,
                execution_validation, historical_success, self_confidence, final_confidence,
                success_count, failure_count, rollback_penalty, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
                source_reliability = excluded.source_reliability,
                version_compatibility = excluded.version_compatibility,
                execution_validation = excluded.execution_validation,
                historical_success = excluded.historical_success,
                self_confidence = excluded.self_confidence,
                final_confidence = excluded.final_confidence,
                success_count = excluded.success_count,
                failure_count = excluded.failure_count,
                rollback_penalty = excluded.rollback_penalty,
                updated_at = excluded.updated_at;
            """,
            (
                sid,
                stype,
                topic,
                dom,
                scores["source_reliability"],
                scores["version_compatibility"],
                scores["execution_validation"],
                scores["historical_success"],
                scores["self_confidence"],
                scores["final_confidence"],
                succ,
                fail,
                penalty,
                now,
            ),
        )
        con.commit()
    finally:
        con.close()

    # Publish Event Bus Trace
    event_type = "trust.updated" if passed else "trust.demoted"
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": source_agent,
            "event_type": event_type,
            "correlation_id": cid,
            "payload": {
                "source_id": sid,
                "domain": dom,
                "passed": passed,
                "final_confidence": scores["final_confidence"],
            },
            "trust_context": scores,
        },
        db_path=db_path,
    )

    logger.info("[trust_engine] Trust evaluated | id=%s domain=%s final=%.2f passed=%s", sid, dom, scores["final_confidence"], passed)
    return {"ok": True, "source_id": sid, "domain": dom, "scores": scores, "passed": passed}


def get_trust_profile(source_id: str, db_path: str | None = None) -> Dict[str, Any]:
    ensure_trust_schema(db_path)
    sid = str(source_id or "").strip()
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM trust_scores_v2 WHERE source_id = ? LIMIT 1;", (sid,)).fetchone()
        if not row:
            # Return baseline calculation
            scores = calculate_multidimensional_trust()
            return {"ok": True, "source_id": sid, "scores": scores, "is_default": True}
        it = dict(row)
        return {"ok": True, "source_id": sid, "profile": it, "final_confidence": it["final_confidence"]}
    finally:
        con.close()
