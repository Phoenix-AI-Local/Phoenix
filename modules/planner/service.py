from typing import Any, Dict, List

from modules.jobs import service as jobs_service
from modules.observability import service as observability_service


def health() -> Dict[str, Any]:
    return {"ok": True}


def plan_system_goal(goal: str) -> Dict[str, Any]:
    text = str(goal or "").strip().lower()
    actions: List[Dict[str, Any]] = []
    if "health" in text or "bericht" in text:
        actions.append({"type": "report", "target": "observability.summary", "reason": "health/report keyword matched"})
    if "scan" in text or "filescan" in text:
        actions.append({"type": "job", "job_type": "filescan_run", "module": "filescanner", "reason": "filescan keyword matched"})
    if "jobs" in text or "queue" in text:
        actions.append({"type": "inspect", "target": "jobs.list", "reason": "jobs/queue keyword matched"})
    if "wartung" in text or "maintenance" in text:
        actions.append({"type": "report", "target": "observability.summary", "reason": "maintenance keyword matched"})
    if not actions:
        actions.append({"type": "inspect", "target": "observability.summary", "reason": "fallback summary inspection"})
    return {
        "ok": True,
        "goal": goal,
        "actions": actions,
        "job_health": jobs_service.health(),
        "observability": observability_service.summary(),
    }
