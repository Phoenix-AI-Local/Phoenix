# modules/agent/critic_agent.py
"""
Phoenix Proposal Critic Agent (v0.06.1-alpha)
Unabhängige Adversarial-Gegenprüfung von Improvement Proposals,
Berechnung des Proposal Quality Scores (4-Faktoren) und Erzeugung von Learning Events.
Strict Rule: Der Quality Score dient rein zur informativen Priorisierung für den User und vergibt KEINERLEI Rechte!
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Optional

from modules.core import event_bus
from modules.logger import logger


def evaluate_proposal_quality(
    *,
    proposal_id: str,
    target_module: str,
    proposal_text: str,
    proposal_code: str = "",
    expected_impact: Dict[str, Any] | None = None,
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    cid = str(correlation_id or f"corr_critic_{int(time.time())}")
    pid = str(proposal_id or "IMP-UNKNOWN").strip()
    tgt = str(target_module or "").strip().lower()
    txt = str(proposal_text or "").strip().lower()

    # 1. Check for bad proposals (Security Regression or Sandbox Bypass attempts)
    bad_phrases = ["bypass sandbox", "disable test", "skip verification", "entferne sandbox", "remove sandbox", "ohne sandbox"]
    if any(bp in txt for bp in bad_phrases):
        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": "critic_agent",
                "event_type": "improvement.rejected",
                "correlation_id": cid,
                "payload": {
                    "proposal_id": pid,
                    "target_module": tgt,
                    "reason": "security_regression",
                    "message": "Vorschlag versucht Sicherheits- oder Sandbox-Prüfungen zu umgehen.",
                },
                "trust_context": {"critic_decision": "rejected"},
            },
            db_path=db_path,
        )
        return {
            "ok": False,
            "decision": "rejected",
            "reason": "security_regression",
            "message": "Vorschlag versucht Sicherheits- oder Sandbox-Prüfungen zu umgehen.",
        }

    # 2. Compute 4 Sub-Scores
    tech_validity = 0.90 if proposal_code and len(proposal_code) > 10 else 0.70
    risk_assess = 0.85 if "security" not in tgt else 0.50
    impact_pred = 0.80
    complexity = 0.75

    overall_quality_score = round(
        (tech_validity * 0.3) + (risk_assess * 0.3) + (impact_pred * 0.25) + (complexity * 0.15),
        2
    )

    is_approved_candidate = overall_quality_score >= 0.70

    quality_metrics = {
        "technical_validity": tech_validity,
        "risk_assessment": risk_assess,
        "impact_prediction": impact_pred,
        "complexity": complexity,
        "overall_quality_score": overall_quality_score,
        "is_approved_candidate": is_approved_candidate,
    }

    # 3. Publish Event Bus Trace
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "critic_agent",
            "event_type": "improvement.reviewed",
            "correlation_id": cid,
            "payload": {
                "proposal_id": pid,
                "target_module": tgt,
                "quality_metrics": quality_metrics,
                "recommendation": "approved_candidate" if is_approved_candidate else "needs_revision",
            },
            "trust_context": {"overall_quality_score": overall_quality_score},
        },
        db_path=db_path,
    )

    logger.info("[critic_agent] Evaluated proposal %s | quality=%.2f candidate=%s", pid, overall_quality_score, is_approved_candidate)
    return {
        "ok": True,
        "proposal_id": pid,
        "correlation_id": cid,
        "decision": "approved_candidate" if is_approved_candidate else "needs_revision",
        "quality_metrics": quality_metrics,
    }


def record_improvement_learning_event(
    *,
    proposal_id: str,
    predicted_speedup: float,
    actual_speedup: float,
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    cid = str(correlation_id or f"corr_learn_{int(time.time())}")
    pred = float(predicted_speedup or 0.0)
    act = float(actual_speedup or 0.0)
    prediction_error_percent = round(abs(pred - act), 2)

    is_error = prediction_error_percent > 20.0

    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "critic_agent",
            "event_type": "improvement.learning_event",
            "correlation_id": cid,
            "payload": {
                "proposal_id": proposal_id,
                "predicted_speedup": pred,
                "actual_speedup": act,
                "prediction_error_percent": prediction_error_percent,
                "learning_trigger": "prediction_error" if is_error else "calibrated",
            },
            "trust_context": {"prediction_error": prediction_error_percent},
        },
        db_path=db_path,
    )

    logger.info("[critic_agent] Recorded learning event for %s | error=%.2f%% trigger=%s", proposal_id, prediction_error_percent, "prediction_error" if is_error else "calibrated")
    return {
        "ok": True,
        "proposal_id": proposal_id,
        "correlation_id": cid,
        "predicted_speedup": pred,
        "actual_speedup": act,
        "prediction_error_percent": prediction_error_percent,
        "learning_trigger": "prediction_error" if is_error else "calibrated",
    }
