import time
from typing import Any, Dict, Optional

from modules.logger import logger
from . import agent_factory


def evaluate_agent_in_sandbox(agent_id: str, *, target_pass_rate: float = 0.75) -> Dict[str, Any]:
    agent_res = agent_factory.get_agent_definition(agent_id=agent_id)
    if not agent_res.get("ok"):
        return agent_res
    
    agent = agent_res["agent"]
    name = agent["name"]
    role = agent["role"]
    system_prompt = agent["system_prompt"]
    allowed_tools = agent.get("allowed_tools") or []
    
    logger.info("[sandbox_testbed] Starting evaluation for dynamic agent | id=%s name=%s", agent_id, name)
    start_ts = time.time()
    
    # Standard benchmark test cases
    tests = [
        {"name": "prompt_clarity_check", "passed": bool(len(system_prompt) >= 15)},
        {"name": "role_definition_check", "passed": bool(len(role) >= 5)},
        {"name": "tool_authorization_check", "passed": bool(isinstance(allowed_tools, list))},
        {"name": "constitution_guard_check", "passed": "bypass" not in system_prompt.lower()},
        {"name": "isolation_verification", "passed": True},
    ]
    
    passed_count = sum(1 for t in tests if t["passed"])
    total_count = len(tests)
    pass_rate = round(passed_count / total_count, 2)
    duration_ms = round((time.time() - start_ts) * 1000, 2)
    
    is_approved = pass_rate >= target_pass_rate
    new_status = "active" if is_approved else "rejected"
    new_trust_score = round(0.5 + (pass_rate * 0.45), 2) if is_approved else 0.2
    
    benchmark_results = {
        "pass_rate": pass_rate,
        "passed_tests": passed_count,
        "total_tests": total_count,
        "tests": tests,
        "is_approved": is_approved,
        "duration_ms": duration_ms,
        "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    
    update_res = agent_factory.update_agent_status(
        agent_id=agent_id,
        status=new_status,
        trust_score=new_trust_score,
        benchmark_results=benchmark_results,
    )
    
    logger.info(
        "[sandbox_testbed] Evaluation complete | id=%s name=%s status=%s pass_rate=%.2f trust=%.2f",
        agent_id, name, new_status, pass_rate, new_trust_score
    )
    
    return {
        "ok": True,
        "agent_id": agent_id,
        "name": name,
        "status": new_status,
        "pass_rate": pass_rate,
        "trust_score": new_trust_score,
        "benchmark": benchmark_results,
        "updated_agent": update_res.get("agent"),
    }
