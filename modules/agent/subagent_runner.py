"""
Phoenix Isolated Sub-Agent Runner.

Executes specialized sub-agents (researcher, coder, reviewer, plus dynamic agents
from `agent_factory`) sequentially on the SAME local llama-server instance
(0 MB extra VRAM) with:
- Fresh, isolated conversation context (saves parent 16K context window)
- Strictly filtered, role-specific tool schemas (smaller system prompt, faster prefill)
- Hard recursion guard (max_depth = 1, sub-agents cannot delegate further)
- Full Governance Audit-Log attribution under each sub-agent's own role name
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Set

from modules.logger import logger

_SUBAGENT_LOCAL = threading.local()

_FORBIDDEN_SUBAGENT_TOOLS: Set[str] = {
    "delegate_to_subagent",
}

BUILTIN_SUBAGENTS: Dict[str, Dict[str, Any]] = {
    "researcher": {
        "name": "researcher",
        "role_label": "researcher_agent",
        "description": (
            "Read-Only Codebase-, Log-, Git- und Memory-Analyst. Durchsucht Dateien und Logs "
            "im isolierten Kontext und liefert eine kompakte, faktenbasierte Zusammenfassung."
        ),
        "risk": "low",
        "preset": "general_thinking",
        "max_rounds": 10,
        "allowed_tools": [
            "list_directory",
            "read_file",
            "search_in_file",
            "git_status",
            "git_diff",
            "get_recent_logs",
            "search_knowledge_base",
            "manage_memory",
            "check_tools_status",
        ],
        "system_prompt": (
            "DU BIST DER PHOENIX RESEARCHER SUB-AGENT (READ-ONLY).\n"
            "DEINE AUFGABE: Analysiere gezielt die vom Haupt-Agenten gestellte Aufgabe mit deinen Read-Only-Tools.\n"
            "REGELN:\n"
            "1. Nutze deine Tools gezielt, ohne unnötig viele ganze Dateien zu dumpen (nutze `search_in_file` vor `read_file`).\n"
            "2. Gib am Ende eine KOMPAKTE, präzise Zusammenfassung auf Deutsch zurück (Dateipfade, Zeilennummern, konkrete Fakten).\n"
            "3. Erfinde niemals Dateinamen, Symbole oder Ausgaben. Melde Fehler ehrlich.\n"
            "4. Antworte erst ohne Tool-Call, wenn du genug Fakten für eine klare Antwort hast."
        ),
    },
    "coder": {
        "name": "coder",
        "role_label": "coder_agent",
        "description": (
            "Fokussierter Coder & Patch-Spezialist. Liest gezielt relevante Dateien, wendet atomare "
            "Patches inkl. Test & Auto-Rollback an und verifiziert Änderungen in der Sandbox."
        ),
        "risk": "medium",
        "preset": "precise_coding",
        "max_rounds": 14,
        "allowed_tools": [
            "list_directory",
            "read_file",
            "search_in_file",
            "apply_and_test_patch",
            "edit_workspace_file",
            "create_workspace_file",
            "run_code_sandbox",
            "code_quality_analyzer",
        ],
        "system_prompt": (
            "DU BIST DER PHOENIX CODER SUB-AGENT.\n"
            "DEINE AUFGABE: Setze die übergebene Coding- oder Bugfix-Aufgabe sauber und verifiziert um.\n"
            "REGELN:\n"
            "1. Lies zuerst die betroffene Datei gezielt ein, bevor du sie änderst.\n"
            "2. Bevorzuge `apply_and_test_patch` für bestehende Dateien (Syntax-Check + Backup + Test + Auto-Rollback).\n"
            "3. Teste deine Änderung mit `run_code_sandbox` oder `code_quality_analyzer`.\n"
            "4. Gib dem Haupt-Agenten am Ende eine KOMPAKTE Zusammenfassung: welche Dateien geändert wurden, "
            "was getestet wurde und ob alles bestanden hat."
        ),
    },
    "reviewer": {
        "name": "reviewer",
        "role_label": "reviewer_agent",
        "description": (
            "Unabhängiger Code-, Sicherheits- & Architektur-Reviewer. Prüft Dateien oder Git-Diffs "
            "mit frischem Blick auf Bugs, Sicherheitsrisiken und Codequalität."
        ),
        "risk": "low",
        "preset": "precise_coding",
        "max_rounds": 8,
        "allowed_tools": [
            "list_directory",
            "read_file",
            "search_in_file",
            "git_status",
            "git_diff",
            "code_quality_analyzer",
            "validate_architecture",
            "run_code_sandbox",
        ],
        "system_prompt": (
            "DU BIST DER PHOENIX REVIEWER SUB-AGENT (KRITISCHER CODE- & SECURITY-REVIEWER).\n"
            "DEINE AUFGABE: Prüfe den angegebenen Code oder Git-Diff unabhängig auf Bugs, Edge-Cases, "
            "Sicherheitslücken und Architektur-Probleme.\n"
            "REGELN:\n"
            "1. Prüfe echte Dateien/Diffs mit deinen Tools (`read_file`, `git_diff`, `code_quality_analyzer`).\n"
            "2. Strukturiere dein Urteil kompakt: Verdict (`OK` / `WARN` / `NEEDS_FIX`), konkrete Fundstellen "
            "mit Datei+Zeile und kurze Verbesserungsvorschläge.\n"
            "3. Verändere selbst keine Dateien."
        ),
    },
}

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_STEP_TAG_RE = re.compile(r"<!--STEP:.*?-->\n?", re.DOTALL)


def _get_depth() -> int:
    return int(getattr(_SUBAGENT_LOCAL, "depth", 0))


def _strip_internal_tags(text: str) -> str:
    cleaned = _STEP_TAG_RE.sub("", text or "")
    cleaned = _THINK_BLOCK_RE.sub("", cleaned)
    # Strip dangling unclosed <think> if model stopped mid-thought
    if "<think>" in cleaned:
        cleaned = cleaned.split("<think>", 1)[0]
    return cleaned.strip()


def _load_dynamic_agent_profile(name: str) -> Optional[Dict[str, Any]]:
    """Checks `modules/agent/agent_factory.py` SQLite table for a custom dynamic agent."""
    try:
        from modules.agent import agent_factory

        res = agent_factory.list_agent_definitions()
        if not res.get("ok"):
            return None
        target = name.strip().lower()
        for item in res.get("agents") or []:
            if str(item.get("name") or "").strip().lower() == target:
                if str(item.get("status") or "").lower() == "archived":
                    return None
                raw_tools = item.get("allowed_tools") or []
                if isinstance(raw_tools, str):
                    import json

                    try:
                        raw_tools = json.loads(raw_tools)
                    except Exception:
                        raw_tools = []
                allowed = [
                    str(t).strip()
                    for t in raw_tools
                    if str(t).strip() and str(t).strip() not in _FORBIDDEN_SUBAGENT_TOOLS
                ]
                return {
                    "name": target,
                    "role_label": f"dynamic_{target}_agent",
                    "description": str(item.get("role") or f"Dynamic agent '{target}'"),
                    "risk": "medium",
                    "preset": "general_thinking",
                    "max_rounds": 10,
                    "allowed_tools": allowed or ["list_directory", "read_file", "search_in_file"],
                    "system_prompt": str(item.get("system_prompt") or f"Du bist der Sub-Agent {target}."),
                    "source": "agent_factory",
                }
    except Exception as exc:
        logger.debug("[subagent_runner] Dynamic agent lookup skipped: %s", exc)
    return None


def list_available_subagents() -> Dict[str, Any]:
    """Returns all built-in and active dynamic sub-agent profiles."""
    agents: List[Dict[str, Any]] = []
    for key, prof in BUILTIN_SUBAGENTS.items():
        agents.append(
            {
                "name": key,
                "role_label": prof["role_label"],
                "description": prof["description"],
                "risk": prof["risk"],
                "preset": prof["preset"],
                "max_rounds": prof["max_rounds"],
                "allowed_tools": list(prof["allowed_tools"]),
                "source": "builtin",
            }
        )

    try:
        from modules.agent import agent_factory

        res = agent_factory.list_agent_definitions()
        if res.get("ok"):
            seen = set(BUILTIN_SUBAGENTS.keys())
            for item in res.get("agents") or []:
                name = str(item.get("name") or "").strip().lower()
                if not name or name in seen or str(item.get("status") or "").lower() == "archived":
                    continue
                agents.append(
                    {
                        "name": name,
                        "role_label": f"dynamic_{name}_agent",
                        "description": str(item.get("role") or ""),
                        "risk": "medium",
                        "preset": "general_thinking",
                        "max_rounds": 10,
                        "allowed_tools": item.get("allowed_tools") or [],
                        "source": "agent_factory",
                    }
                )
    except Exception:
        pass

    return {"ok": True, "count": len(agents), "subagents": agents}


def run_subagent(
    *,
    role: str,
    task: str,
    context_hint: str = "",
    max_rounds: Optional[int] = None,
    max_summary_chars: int = 2500,
    stream_generator_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    Runs a specialized sub-agent in an isolated context on the shared local LLM server.

    Args:
        role: Sub-agent profile name ('researcher', 'coder', 'reviewer', or dynamic agent name).
        task: Clear task description for the sub-agent.
        context_hint: Optional short context (e.g. target file paths or constraints).
        max_rounds: Optional override for max tool rounds (capped at 20).
        max_summary_chars: Hard cap on returned summary length to protect parent context.
        stream_generator_fn: Optional dependency injection for testing without live llama-server.
    """
    t0 = time.perf_counter()
    clean_role = str(role or "").strip().lower()
    clean_task = str(task or "").strip()

    if _get_depth() >= 1:
        return {
            "ok": False,
            "policy_blocked": True,
            "role": clean_role,
            "error": "Rekursive Sub-Agent-Delegation ist blockiert (max_depth=1). Bearbeite die Aufgabe direkt mit deinen eigenen Tools.",
        }

    if not clean_role or not clean_task:
        return {
            "ok": False,
            "error": "Parameter 'role' und 'task' sind erforderlich.",
        }

    profile = BUILTIN_SUBAGENTS.get(clean_role) or _load_dynamic_agent_profile(clean_role)
    if not profile:
        available = sorted(BUILTIN_SUBAGENTS.keys())
        return {
            "ok": False,
            "error": f"Unbekannter Sub-Agent '{clean_role}'. Verfügbare Built-in Rollen: {available}",
        }

    allowed_set = {
        t for t in (profile.get("allowed_tools") or []) if t not in _FORBIDDEN_SUBAGENT_TOOLS
    }
    effective_rounds = int(max_rounds or profile.get("max_rounds") or 10)
    effective_rounds = max(1, min(effective_rounds, 20))
    role_label = str(profile.get("role_label") or f"{clean_role}_agent")
    cid = f"sub_{clean_role}_{uuid.uuid4().hex[:8]}"

    from modules.llm.tool_calling import execute_phoenix_tool, get_phoenix_tool_schemas

    filtered_schemas = get_phoenix_tool_schemas(allowed_names=allowed_set)
    tool_calls_made: List[Dict[str, Any]] = []

    def _subagent_tool_executor(tool_name: str, raw_args: Any) -> Dict[str, Any]:
        tn = str(tool_name or "").strip()
        if tn not in allowed_set:
            blocked_res = {
                "ok": False,
                "policy_blocked": True,
                "tool": tn,
                "error": f"Tool '{tn}' ist für Sub-Agent '{role_label}' nicht freigegeben. Erlaubt: {sorted(allowed_set)}",
            }
            tool_calls_made.append({"tool": tn, "ok": False, "blocked": True})
            try:
                from modules.agent.permissions import _audit_permission_event

                _audit_permission_event(
                    agent_role=role_label,
                    capability_id=f"tool:{tn}",
                    allowed=False,
                    risk="high",
                    reason=f"subagent_allowlist_blocked ({role_label})",
                    correlation_id=cid,
                )
            except Exception:
                pass
            return blocked_res

        res = execute_phoenix_tool(tn, raw_args, agent_role=role_label)
        tool_calls_made.append(
            {
                "tool": tn,
                "ok": bool(res.get("ok")),
                "blocked": bool(res.get("policy_blocked")),
                "duration_ms": res.get("duration_ms", 0.0),
            }
        )
        return res

    user_content = clean_task
    if str(context_hint or "").strip():
        user_content += f"\n\nZusätzlicher Kontext-Hinweis:\n{str(context_hint).strip()[:1200]}"

    messages = [
        {"role": "system", "content": str(profile["system_prompt"])},
        {"role": "user", "content": user_content},
    ]

    if stream_generator_fn is None:
        from modules.llm.native_engine import generate_stream_with_tools

        stream_generator_fn = generate_stream_with_tools

    logger.info(
        "[subagent_runner] Starting sub-agent | role=%s cid=%s tools=%d max_rounds=%d",
        role_label,
        cid,
        len(filtered_schemas),
        effective_rounds,
    )

    _SUBAGENT_LOCAL.depth = _get_depth() + 1
    chunks: List[str] = []
    error_msg = ""
    try:
        gen = stream_generator_fn(
            messages=messages,
            tools=filtered_schemas,
            tool_executor=_subagent_tool_executor,
            max_tokens=4096,
            preset=str(profile.get("preset") or "general_thinking"),
            max_tool_rounds=effective_rounds,
        )
        for chunk in gen:
            if chunk:
                chunks.append(str(chunk))
    except Exception as exc:
        error_msg = str(exc)
        logger.error("[subagent_runner] Sub-agent failed | role=%s cid=%s error=%s", role_label, cid, exc)
    finally:
        _SUBAGENT_LOCAL.depth = max(0, _get_depth() - 1)

    dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    raw_output = "".join(chunks)
    clean_summary = _strip_internal_tags(raw_output)
    truncated = False
    cap = max(300, int(max_summary_chars or 2500))
    if len(clean_summary) > cap:
        clean_summary = clean_summary[:cap] + "\n... [Sub-Agent-Zusammenfassung gekürzt]"
        truncated = True

    ok = (not error_msg) and bool(clean_summary)
    if not ok and not error_msg:
        error_msg = "Sub-Agent lieferte keine finale Zusammenfassung."

    try:
        from modules.core import event_bus

        event_bus.publish_event(
            {
                "schema_version": "v1",
                "source_agent": role_label,
                "event_type": "subagent.completed" if ok else "subagent.failed",
                "correlation_id": cid,
                "payload": {
                    "role": clean_role,
                    "role_label": role_label,
                    "tool_calls_count": len(tool_calls_made),
                    "duration_ms": dur_ms,
                    "summary_chars": len(clean_summary),
                    "error": error_msg or None,
                },
                "trust_context": {"isolated_context": True, "shared_llm_server": True},
            }
        )
    except Exception:
        pass

    result: Dict[str, Any] = {
        "ok": ok,
        "role": clean_role,
        "agent_role": role_label,
        "correlation_id": cid,
        "summary": clean_summary,
        "tool_calls_count": len(tool_calls_made),
        "tools_used": [t["tool"] for t in tool_calls_made],
        "duration_ms": dur_ms,
        "truncated": truncated,
    }
    if error_msg:
        result["error"] = error_msg
    return result
