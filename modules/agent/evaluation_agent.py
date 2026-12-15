# modules/agent/evaluation_agent.py
"""
Phoenix Evaluation Agent (v0.04-alpha)
Führt Vorher/Nachher Benchmarking aus, berechnet Leistungsänderungen (+X% Speedup / Latenz-Delta),
erkennt Regressions-Risiken, aktualisiert Decision Memory und publiziert Evaluation-Events über den Event Bus.
"""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

from modules.core import event_bus
from modules.memory import decision_store
from modules.logger import logger


def evaluate_decision_impact(
    *,
    decision_id: str,
    pre_duration_ms: float,
    post_duration_ms: float,
    error_rate_before: float = 0.0,
    error_rate_after: float = 0.0,
    correlation_id: str | None = None,
    source_agent: str = "evaluation_agent",
    db_path: str | None = None,
) -> Dict[str, Any]:
    did = str(decision_id or "").strip()
    cid = str(correlation_id or f"corr_eval_{int(time.time())}")
    pre = max(0.1, float(pre_duration_ms or 0.1))
    post = max(0.1, float(post_duration_ms or 0.1))

    # Calculate Improvement ratio
    speedup_percent = round(((pre - post) / pre) * 100.0, 2)
    has_regression = (post > (pre * 1.25)) or (error_rate_after > error_rate_before)
    outcome_status = "regression" if has_regression else "accepted"

    metrics = {
        "pre_duration_ms": pre,
        "post_duration_ms": post,
        "latency_delta_ms": round(post - pre, 2),
        "speedup_percent": speedup_percent,
        "error_rate_before": float(error_rate_before),
        "error_rate_after": float(error_rate_after),
        "has_regression": has_regression,
    }

    # Retrieve decision history to preserve details
    hist = decision_store.get_decision_history(did, db_path=db_path)
    latest = (hist.get("versions") or [{}])[-1]

    # Record outcome in Decision Memory
    rec_res = decision_store.record_decision(
        decision_id=did,
        correlation_id=cid,
        source_agent=source_agent,
        topic=latest.get("topic") or "System Modification",
        problem=latest.get("problem") or "Performance Evaluation",
        chosen_option=latest.get("chosen_option") or "Evaluated Patch",
        capability_used=latest.get("capability_used"),
        risk_score=latest.get("risk_score", 0.0),
        trust_snapshot=latest.get("trust_snapshot", {}),
        phase="outcome_evaluated",
        outcome_status=outcome_status,
        outcome_metrics=metrics,
        db_path=db_path,
    )

    # Publish Event Bus Trace
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": source_agent,
            "event_type": "evaluation.completed",
            "correlation_id": cid,
            "payload": {
                "decision_id": did,
                "outcome_status": outcome_status,
                "speedup_percent": speedup_percent,
                "metrics": metrics,
            },
            "trust_context": {"outcome_status": outcome_status},
        },
        db_path=db_path,
    )

    logger.info("[evaluation_agent] Impact evaluated | did=%s status=%s speedup=%.2f%%", did, outcome_status, speedup_percent)
    return {
        "ok": True,
        "decision_id": did,
        "correlation_id": cid,
        "outcome_status": outcome_status,
        "speedup_percent": speedup_percent,
        "metrics": metrics,
        "record_result": rec_res,
    }
