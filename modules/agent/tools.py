"""
Phoenix Sub-Agent Opt-In Plugin Tools (`modules/agent/tools.py`).

Exposes isolated sub-agent delegation (`delegate_to_subagent`, `list_subagents`)
to the main Phoenix chat agent via the official `@phoenix_tool` registry.
"""

from __future__ import annotations

from typing import Any, Dict

from modules.agent.subagent_runner import list_available_subagents, run_subagent
from modules.llm.tool_registry import phoenix_tool


@phoenix_tool(
    name="delegate_to_subagent",
    description=(
        "Lagert eine Teilaufgabe an einen spezialisierten Sub-Agenten mit eigenem, isoliertem Kontext "
        "auf demselben lokalen LLM aus (spart Haupt-Kontext & Tokens). "
        "Verfügbare Built-in Rollen: 'researcher' (Read-Only Codebase/Log/Git-Analyse), "
        "'coder' (fokussiertes Patchen & Testen), 'reviewer' (unabhängiges Code- & Security-Review), "
        "oder dynamische Agenten aus der Agent-Factory."
    ),
    risk="medium",
    category="agent",
    parameters={
        "type": "object",
        "properties": {
            "role": {
                "type": "string",
                "description": "Rolle des Sub-Agenten: 'researcher', 'coder', 'reviewer' oder Name eines dynamischen Agenten.",
            },
            "task": {
                "type": "string",
                "description": "Klare, präzise Aufgabenbeschreibung für den Sub-Agenten.",
            },
            "context_hint": {
                "type": "string",
                "description": "Optionaler kurzer Kontext-Hinweis (z. B. relevante Dateipfade oder Rahmenbedingungen).",
            },
            "max_rounds": {
                "type": "integer",
                "description": "Optionales Limit für Tool-Runden des Sub-Agenten (1 bis 20).",
            },
        },
        "required": ["role", "task"],
    },
)
def delegate_to_subagent_tool(args: Dict[str, Any]) -> Dict[str, Any]:
    role = str(args.get("role") or "").strip()
    task = str(args.get("task") or "").strip()
    context_hint = str(args.get("context_hint") or "").strip()
    max_rounds_raw = args.get("max_rounds")
    max_rounds = int(max_rounds_raw) if max_rounds_raw is not None else None
    return run_subagent(
        role=role,
        task=task,
        context_hint=context_hint,
        max_rounds=max_rounds,
    )


@phoenix_tool(
    name="list_subagents",
    description=(
        "Listet alle verfügbaren spezialisierten Sub-Agenten (Built-in: researcher, coder, reviewer "
        "sowie aktive dynamische Agenten) inkl. erlaubter Tools und Risikoklasse auf."
    ),
    risk="low",
    category="agent",
    parameters={
        "type": "object",
        "properties": {},
    },
)
def list_subagents_tool(args: Dict[str, Any]) -> Dict[str, Any]:
    return list_available_subagents()
