from typing import Any, Dict, List

from modules.agent import service as agent_service
from modules.jobs import service as jobs_service
from modules.observability import service as observability_service
from modules.scheduler import service as scheduler_service


def health() -> Dict[str, Any]:
    return {"ok": True}


def get_recommendations(limit: int = 12) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = []
    queued = jobs_service.list_jobs(status="queued", limit=500)
    failed = jobs_service.list_jobs(status="failed", limit=500)
    scheduler = scheduler_service.loop_status()
    regression = agent_service.get_self_improvement_regression_summary(limit=120)
    if int(queued.get("count") or 0) > 10:
        items.append({"kind": "operations", "priority": 90, "title": "Job-Backlog reduzieren", "reason": f"{queued.get('count')} queued jobs"})
    if int(failed.get("count") or 0) > 0:
        items.append({"kind": "operations", "priority": 88, "title": "Fehlgeschlagene Jobs prüfen", "reason": f"{failed.get('count')} failed jobs"})
    if not bool(scheduler.get("running")):
        items.append({"kind": "automation", "priority": 84, "title": "Scheduler starten", "reason": "scheduler loop is not running"})
    if str(regression.get("health") or "").strip().lower() != "good":
        items.append({"kind": "self_improvement", "priority": 86, "title": "Self-Improvement weiter beobachten", "reason": f"regression health={regression.get('health')}"})
    if not items:
        items.append({"kind": "status", "priority": 70, "title": "System stabil", "reason": "keine dringenden Ausbau- oder Betriebsprobleme erkannt"})
    return {"ok": True, "items": items[: max(1, min(int(limit or 12), 50))], "observability": observability_service.summary()}
