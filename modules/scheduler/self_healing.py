import time
from typing import Any, Dict

from modules.jobs import service as jobs_service
from modules.knowledge import trust_engine
from modules.logger import logger
from modules.observability import service as observability_service
from modules.rules import service as rules_service


def run_system_self_healing_routine() -> Dict[str, Any]:
    logger.info("[self_healing] Starting automated background self-healing routine...")
    start_ts = time.time()
    
    # 1. Recover stranded/orphaned jobs
    job_recovery = jobs_service.recover_orphaned_jobs()
    
    # 2. Evaluate operational rules
    rules_eval = rules_service.evaluate_rules(limit=50)
    
    # 3. Check system health summary
    health_summary = observability_service.summary()
    
    # 4. Verify knowledge trust schema integrity
    trust_engine.ensure_trust_schema()
    
    duration_ms = round((time.time() - start_ts) * 1000, 2)
    logger.info("[self_healing] Self-healing routine finished | ms=%.2f", duration_ms)
    
    return {
        "ok": True,
        "job_recovery": job_recovery,
        "rules_evaluation": rules_eval,
        "health_summary": health_summary,
        "duration_ms": duration_ms,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
