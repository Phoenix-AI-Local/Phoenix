"""
Phoenix Opt-In Tool Registry & Live Telemetry Metrics.

Provides the `@phoenix_tool` decorator and safe opt-in discovery of `modules/*/tools.py`.
Default-Deny: only functions explicitly decorated with `@phoenix_tool(...)` are exposed to the LLM.
"""

from __future__ import annotations

import importlib
import os
import sys
import threading
from typing import Any, Callable, Dict, List, Optional

from modules.logger import logger

_VALID_RISKS = {"low", "medium", "high"}
_BLOCKED_TOOL_MODULES = {"secrets"}

_REGISTRY_LOCK = threading.Lock()
_PLUGIN_TOOLS: Dict[str, Dict[str, Any]] = {}
_TOOL_METRICS: Dict[str, Dict[str, Any]] = {}
_DISCOVERED_ONCE = False


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def phoenix_tool(
    *,
    name: str,
    description: str,
    parameters: Optional[Dict[str, Any]] = None,
    risk: str = "low",
    category: str = "plugin",
) -> Callable[[Callable[[Dict[str, Any]], Dict[str, Any]]], Callable[[Dict[str, Any]], Dict[str, Any]]]:
    """
    Opt-in decorator to register a function as an LLM-callable Phoenix tool.

    Example in `modules/<my_module>/tools.py`:
        from modules.llm.tool_registry import phoenix_tool

        @phoenix_tool(
            name="my_helper",
            description="Beschreibt kurz, was das Tool tut.",
            risk="low",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string", "description": "Eingabe"}},
                "required": ["text"],
            },
        )
        def my_helper(args: dict) -> dict:
            return {"ok": True, "echo": args.get("text", "")}
    """
    clean_name = str(name or "").strip()
    clean_risk = str(risk or "low").strip().lower()
    if not clean_name:
        raise ValueError("@phoenix_tool requires a non-empty 'name'.")
    if clean_risk not in _VALID_RISKS:
        raise ValueError(f"@phoenix_tool '{clean_name}' has invalid risk '{clean_risk}'. Allowed: {_VALID_RISKS}")

    schema_params = parameters if isinstance(parameters, dict) else {"type": "object", "properties": {}}

    def decorator(func: Callable[[Dict[str, Any]], Dict[str, Any]]):
        schema = {
            "type": "function",
            "function": {
                "name": clean_name,
                "description": str(description or "").strip(),
                "parameters": schema_params,
            },
        }
        with _REGISTRY_LOCK:
            _PLUGIN_TOOLS[clean_name] = {
                "name": clean_name,
                "handler": func,
                "schema": schema,
                "risk": clean_risk,
                "category": str(category or "plugin").strip(),
                "module": getattr(func, "__module__", "unknown"),
            }
        setattr(func, "_is_phoenix_tool", True)
        setattr(func, "_phoenix_tool_name", clean_name)
        return func

    return decorator


def discover_module_tools(force_reload: bool = False) -> Dict[str, Any]:
    """
    Safely scans `modules/*/tools.py` for opt-in `@phoenix_tool` registrations.
    Never imports blocked security-sensitive modules (e.g. `modules/secrets`).
    """
    global _DISCOVERED_ONCE
    with _REGISTRY_LOCK:
        if _DISCOVERED_ONCE and not force_reload:
            return {"ok": True, "discovered": sorted(_PLUGIN_TOOLS.keys()), "reloaded": False}

    modules_dir = os.path.join(_assistant_root(), "modules")
    loaded_modules: List[str] = []
    errors: List[Dict[str, str]] = []

    if os.path.isdir(modules_dir):
        for entry in sorted(os.listdir(modules_dir)):
            if entry.startswith("_") or entry.lower() in _BLOCKED_TOOL_MODULES:
                continue
            tools_py = os.path.join(modules_dir, entry, "tools.py")
            if not os.path.isfile(tools_py):
                continue
            mod_name = f"modules.{entry}.tools"
            try:
                if mod_name in sys.modules:
                    if force_reload:
                        importlib.reload(sys.modules[mod_name])
                else:
                    importlib.import_module(mod_name)
                loaded_modules.append(mod_name)
            except Exception as exc:
                logger.error(f"[tool_registry] Failed to load {mod_name}: {exc}")
                errors.append({"module": mod_name, "error": str(exc)})

    with _REGISTRY_LOCK:
        _DISCOVERED_ONCE = True
        discovered_names = sorted(_PLUGIN_TOOLS.keys())

    return {
        "ok": True,
        "loaded_modules": loaded_modules,
        "discovered": discovered_names,
        "errors": errors,
        "reloaded": force_reload,
    }


def get_plugin_tools() -> Dict[str, Dict[str, Any]]:
    discover_module_tools(force_reload=False)
    with _REGISTRY_LOCK:
        return dict(_PLUGIN_TOOLS)


def record_tool_metric(tool_name: str, *, ok: bool, blocked: bool, duration_ms: float) -> None:
    """Records per-tool execution latency and success/block counts."""
    with _REGISTRY_LOCK:
        m = _TOOL_METRICS.setdefault(
            tool_name,
            {
                "calls": 0,
                "ok_count": 0,
                "error_count": 0,
                "blocked_count": 0,
                "total_duration_ms": 0.0,
                "avg_duration_ms": 0.0,
                "last_duration_ms": 0.0,
            },
        )
        m["calls"] += 1
        if blocked:
            m["blocked_count"] += 1
        elif ok:
            m["ok_count"] += 1
        else:
            m["error_count"] += 1
        dur = round(float(duration_ms), 2)
        m["total_duration_ms"] = round(m["total_duration_ms"] + dur, 2)
        m["last_duration_ms"] = dur
        m["avg_duration_ms"] = round(m["total_duration_ms"] / m["calls"], 2)


def get_tool_metrics() -> Dict[str, Dict[str, Any]]:
    with _REGISTRY_LOCK:
        return {k: dict(v) for k, v in _TOOL_METRICS.items()}
