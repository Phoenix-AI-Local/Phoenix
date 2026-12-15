# modules/agent/planning.py
"""
Phoenix Planner Agent Engine (v0.03-alpha)
Zerlegt Ziele in strukturierte Task-Graphen (DAG) mit Risiko-Profilen,
erforderlichen Capabilities und Event Bus / Decision Memory Anbindung.
Strikte Regel: Der Planner analysiert und plant nur, führt aber NIEMALS autonom kritische Aktionen aus!
"""

import re
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from modules.core import event_bus
from modules.memory import decision_store
from modules.logger import logger


def _normalize(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def _score_path_for_goal(path: str, goal_norm: str) -> int:
    p = (path or "").lower().replace("\\", "/")
    score = 0

    if "log" in goal_norm:
        if "logs" in p:
            score += 10
        if p.endswith("app.py"):
            score += 4
    if "memory" in goal_norm or "storage" in goal_norm:
        if "/memory/" in p or "/storage/" in p or "memory." in p:
            score += 10
        if "filescanner" in p:
            score += 5
    if "scan" in goal_norm or "filescanner" in goal_norm or "festplatte" in goal_norm:
        if "filescanner" in p:
            score += 10
        if "/storage/" in p:
            score += 6
    if "agent" in goal_norm:
        if "/agent/" in p:
            score += 10
    if "coder" in goal_norm:
        if "/coder/" in p:
            score += 10
    if "ui" in goal_norm or "dashboard" in goal_norm or "frontend" in goal_norm:
        if p.startswith("templates/") or p.startswith("static/"):
            score += 10
    if "api" in goal_norm or "backend" in goal_norm:
        if p.endswith(".py"):
            score += 6
        if p.endswith("app.py"):
            score += 10

    return score


def _score_path_for_context(path: str, goal_context: Dict | None) -> int:
    if not isinstance(goal_context, dict):
        return 0
    p = (path or "").lower().replace("\\", "/")
    score = 0
    ref_files = goal_context.get("open_files") or []
    for rf in ref_files:
        rf_clean = (rf or "").lower().replace("\\", "/")
        if rf_clean and rf_clean in p:
            score += 8
    return score


def _verify_root_for_path(path: str) -> str:
    p = (path or "").lower().replace("\\", "/")
    if p.startswith("templates/") or p.startswith("static/"):
        return "frontend"
    if p.startswith("modules/"):
        return "module"
    return "core"


def plan_changes(
    goal: str,
    all_files: List[str],
    limit: int = 5,
    goal_context: Dict | None = None,
) -> Dict[str, Any]:
    goal_raw = str(goal or "").strip()
    goal_norm = _normalize(goal_raw)
    lim = max(1, min(limit, 20))

    if not goal_norm:
        return {
            "ok": False,
            "error": "empty_goal",
            "message": "Bitte gib ein konkretes Ziel für die Planung an.",
        }

    candidates = []
    for fp in all_files:
        low = (fp or "").lower()
        if any(low.startswith(prefix) for prefix in ("venv/", ".git/", "__pycache__/")):
            continue
        if not (
            low.endswith(".py")
            or low.endswith(".html")
            or low.endswith(".css")
            or low.endswith(".js")
        ):
            continue
        score = _score_path_for_goal(fp, goal_norm) + _score_path_for_context(fp, goal_context)
        if score > 0:
            candidates.append((score, fp))

    candidates.sort(key=lambda x: (-x[0], x[1]))
    top_files = [fp for _, fp in candidates[:lim]]

    suggestions = []
    for idx, fp in enumerate(top_files, start=1):
        verify_root = _verify_root_for_path(fp)
        suggestions.append(
            {
                "rank": idx,
                "title": f"Analyse und Patch vorbereiten: {fp}",
                "file_path": fp,
                "verify_root": verify_root,
                "query_hint": goal_raw,
                "why": "Datei passt thematisch zum Ziel und ist fuer eine erste, sichere Aenderung geeignet.",
            }
        )

    next_steps = [
        "1) Vorschlag auswaehlen und Dateiinhalt pruefen.",
        "2) Konkreten Find/Replace daraus ableiten.",
        "3) Agent Task erstellen -> approve -> apply -> verify.",
    ]

    return {
        "ok": True,
        "goal": goal_raw,
        "limit": lim,
        "suggestions": suggestions,
        "goal_context": goal_context or {},
        "next_steps": next_steps,
        "safety": {
            "mode": "plan_only",
            "note": "Dieser Schritt erzeugt nur Vorschlaege und fuehrt keine Codeaenderung automatisch aus.",
        },
    }


plan_goal = plan_changes


def generate_dag_task_graph(
    goal: str,
    correlation_id: str | None = None,
    db_path: str | None = None,
) -> Dict[str, Any]:
    cid = str(correlation_id or f"corr_dag_{int(time.time())}")
    goal_raw = str(goal or "").strip()
    goal_norm = _normalize(goal_raw)

    # 1. Analyze prompt & construct DAG Task Nodes
    nodes = []
    
    # Task 1: Goal Inspection & Context Analysis
    t1_id = f"task_{uuid.uuid4().hex[:6]}"
    nodes.append({
        "task_id": t1_id,
        "step_number": 1,
        "title": "System- & Kontext-Inspektion",
        "target_capability": "sandbox_code_execution",
        "risk_level": "low",
        "dependencies": [],
        "description": f"Analysiere Projekt-Kontext und Voraussetzungen für: {goal_raw}",
    })

    # Task 2: Refactoring or Patch Generation
    t2_id = f"task_{uuid.uuid4().hex[:6]}"
    nodes.append({
        "task_id": t2_id,
        "step_number": 2,
        "title": "Code Refactoring / Modul-Patch",
        "target_capability": "python_refactoring",
        "risk_level": "medium",
        "dependencies": [t1_id],
        "description": f"Erzeuge Safe-Apply Diffs für Ziel: {goal_raw}",
    })

    # Task 3: Sandbox Verification & Regression Check
    t3_id = f"task_{uuid.uuid4().hex[:6]}"
    nodes.append({
        "task_id": t3_id,
        "step_number": 3,
        "title": "Sandbox-Verifikation & Test-Ausführung",
        "target_capability": "sandbox_code_execution",
        "risk_level": "low",
        "dependencies": [t2_id],
        "description": "Prüfe Code-Syntax (Python AST/JSON) in isolierter Sandbox.",
    })

    # 2. Record Proposal in Decision Memory
    did = f"dec_plan_{uuid.uuid4().hex[:8]}"
    decision_store.record_decision(
        decision_id=did,
        correlation_id=cid,
        source_agent="planner_agent",
        topic="Task Graph Plan",
        problem=goal_raw,
        chosen_option=f"DAG Plan mit {len(nodes)} Schritten",
        alternatives=[{"option": "Direkte Ausführung ohne Plan", "reason": "Verletzt Governance-Regeln"}],
        capability_used="python_refactoring",
        risk_score=0.20,
        trust_snapshot={"planner_trust": 0.90},
        phase="proposed",
        db_path=db_path,
    )

    # 3. Publish Event Bus Trace
    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "planner_agent",
            "event_type": "planning.graph_created",
            "correlation_id": cid,
            "payload": {
                "goal": goal_raw,
                "decision_id": did,
                "tasks_count": len(nodes),
                "nodes": nodes,
            },
            "trust_context": {"mode": "plan_only"},
        },
        db_path=db_path,
    )

    logger.info("[planning] Generated DAG Task Graph | cid=%s tasks=%d did=%s", cid, len(nodes), did)
    return {
        "ok": True,
        "goal": goal_raw,
        "correlation_id": cid,
        "decision_id": did,
        "tasks_count": len(nodes),
        "dag_nodes": nodes,
        "safety": {
            "mode": "plan_only",
            "note": "Planner-Modus: Erzeugt Task-Graph und Decision Proposal. Keine direkte Codeausführung.",
        },
    }
