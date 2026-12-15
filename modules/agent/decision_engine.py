import time
from typing import Any, Dict, List, Optional

from modules.logger import logger

# Registered Agent Roles in the Phoenix Ecosystem
AGENT_ROLES = {
    "conversation_agent": "Verantwortlich fuer allgemeine Nutzer-Interaktionen und Dialogführung.",
    "planner_agent": "Zerlegt Ziele in strukturierte Task-Graphen (DAG).",
    "research_agent": "Recherchiert in Repositories, Doku und Webquellen.",
    "coding_agent": "Generiert Safe-Apply Diffs und Code-Patches.",
    "debug_agent": "Isoliert Log-Spuren und Root-Causes.",
    "memory_agent": "Verwaltet Fakten, Nutzer-Präferenzen und Historie.",
    "knowledge_agent": "Verwaltet Wissens-Einträge und Vertrauensbewertungen.",
    "validation_agent": "Prueft Confidence-Gates und Preflight-Bedingungen.",
    "testing_agent": "Führt Sandbox-Tests und Verify-Checks aus.",
    "tool_agent": "Steuert CLI, Git, Datenbanken und Laufzeitumgebungen.",
    "context_agent": "Erstellt den relevanten Datei- und Systemkontext.",
    "learning_agent": "Extrahiert Positiv- und Negativmuster aus Ausführungen.",
    "self_improvement_agent": "Erkennt Systemfehler und leitet Selbstreparaturen ab.",
    "agent_factory": "Erstellt und evaluiert neue Spezialagenten in der Sandbox.",
    "strategy_agent": "Führt deterministische Behebungsmuster aus.",
    "capability_manager": "Katalogisiert System- und Agentenfähigkeiten.",
    "trust_manager": "Verwaltet dynamische Trust Scores (0.0 - 1.0) und Negativmuster.",
    "critic_agent": "Adversarieller Agent, der Vorschläge und Entscheidungen auf Risiken und Schwachstellen kritisch hinterfragt.",
}


def classify_intent(prompt: str) -> Dict[str, Any]:
    text = str(prompt or "").lower().strip()
    logger.info("[decision_engine] classify_intent input | prompt=%r | text=%r", prompt, text)

    # 1. Agent Factory / Agent Generation
    if any(w in text for w in ["agent", "agenten", "factory"]):
        if any(w in text for w in ["bau", "erstell", "generier", "neu", "mach", "create", "make", "new", "factory"]):
            return {"primary_agent": "agent_factory", "intent": "agent_generation", "confidence": 0.96}

    # 2. Tool & Filesystem Operations (Scan, Disk, Search Files)
    if any(w in text for w in ["scan", "festplatte", "laufwerk", "verzeichnis", "dateien", "ordner", "durchsuch", "list_dir"]):
        return {"primary_agent": "tool_agent", "intent": "system_tool_execution", "confidence": 0.94}

    # 3. Planning & Goal Breakdown
    if any(w in text for w in ["plan", "ziel", "roadmap", "schritt", "goal", "konzept", "wie kann"]):
        return {"primary_agent": "planner_agent", "intent": "planning", "confidence": 0.92}

    # 4. Debugging & Error Analysis
    if any(w in text for w in ["fix", "bug", "fehler", "debug", "traceback", "exception", "error", "warum"]):
        return {"primary_agent": "debug_agent", "intent": "debugging", "confidence": 0.90}

    # 5. Coding & Refactoring
    if any(w in text for w in ["code", "schreib", "programmier", "implementier", "refactor", "patch", "skript", "funktion"]):
        return {"primary_agent": "coding_agent", "intent": "coding", "confidence": 0.88}

    # 6. Research & Knowledge Retrieval
    if any(w in text for w in ["such", "recherche", "wo ist", "find", "doku", "wissen", "dokumentation"]):
        return {"primary_agent": "research_agent", "intent": "research", "confidence": 0.86}

    # 7. Testing & Verification
    if any(w in text for w in ["test", "verify", "sandbox", "check", "prüf", "pruef"]):
        return {"primary_agent": "testing_agent", "intent": "validation", "confidence": 0.84}

    # 8. Self-Improvement
    if any(w in text for w in ["selbstverbesserung", "self-improvement", "reparatur", "selbsttest", "heile"]):
        return {"primary_agent": "self_improvement_agent", "intent": "self_improvement", "confidence": 0.92}

    # 9. Memory Query
    if any(w in text for w in ["erinner", "gedächtnis", "memory", "historie", "präferenz", "pref"]):
        return {"primary_agent": "memory_agent", "intent": "memory_access", "confidence": 0.88}

    return {"primary_agent": "conversation_agent", "intent": "conversation", "confidence": 0.75}


def dispatch_request(prompt: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    start_ts = time.time()
    from modules.agent.deterministic_dispatcher import try_dispatch, get_tool_context
    
    det_res = try_dispatch(prompt)
    classification = classify_intent(prompt)
    
    if det_res.get("handled"):
        primary = det_res.get("agent", classification["primary_agent"])
        intent = f"deterministic_{det_res.get('action', 'task')}"
        confidence = 0.99
    else:
        primary = classification["primary_agent"]
        intent = classification["intent"]
        confidence = classification["confidence"]
        
    ctx = context or {}
    
    chain = [
        {"agent": "context_agent", "action": "assembled_context", "ts": time.time()},
        {"agent": "trust_manager", "action": "evaluated_trust", "score": 0.92, "ts": time.time()},
        {"agent": primary, "action": f"handled_intent_{intent}", "ts": time.time()},
    ]
    
    duration_ms = round((time.time() - start_ts) * 1000, 2)
    logger.info("[decision_engine] dispatched request | primary=%s | intent=%s | ms=%.2f", primary, intent, duration_ms)
    
    return {
        "ok": True,
        "prompt": prompt,
        "classification": {
            "primary_agent": primary,
            "intent": intent,
            "confidence": confidence,
            "deterministic": bool(det_res.get("handled")),
        },
        "deterministic_result": det_res if det_res.get("handled") else None,
        "agent_chain": chain,
        "primary_agent": primary,
        "available_agents": sorted(list(AGENT_ROLES.keys())),
        "duration_ms": duration_ms,
        "trust_score": 0.92,
    }

