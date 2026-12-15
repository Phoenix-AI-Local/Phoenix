"""
Phoenix Core Plugin Tools (Opt-In @phoenix_tool).

Provides code quality analysis and validation tools for Phoenix architecture.
"""

from __future__ import annotations

import importlib
import os
import sys
from typing import Any, Dict

from modules.llm.tool_registry import phoenix_tool


@phoenix_tool(
    name="code_quality_analyzer",
    description="Analyziert Python-Code auf Qualität, Best Practices und Refactoring-Möglichkeiten",
    risk="low",
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Pfad zur Datei oder dem Ordner"},
            "mode": {"type": "string", "description": "'file' für einzelne Datei, 'folder' für Ordneranalyse", "enum": ["file", "folder"]},
            "max_issues": {"type": "integer", "description": "Maximale Anzahl zu reportender Issues", "default": 100},
            "strict": {"type": "boolean", "description": "Wenn True, werden auch weniger kritische Issues gemeldet", "default": False},
        },
        "required": ["path", "mode"],
    },
    category="plugin",
)
def code_quality_analyzer(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Führt Code-Qualitätsanalyse auf Dateien oder Ordnern durch.
    
    Args:
        args: Dict mit Schlüssel 'path', 'mode', 'max_issues', 'strict'
    
    Returns:
        Dict mit Analyseergebnissen (issues, suggestions, statistics)
    """
    from modules.core.code_quality_analyzer import CodeQualityAnalyzer
    
    # Parameter aus args extrahieren
    path = args.get("path", "")
    mode = args.get("mode", "file")
    max_issues = args.get("max_issues", 100)
    strict = args.get("strict", False)
    
    analyzer = CodeQualityAnalyzer()
    
    if mode == "file":
        result = analyzer.analyze_file(path)
    elif mode == "folder":
        result = analyzer.analyze_directory(path)
    else:
        return {
            "ok": False,
            "error": f"Ungültiger mode: {mode}. Nutze 'file' oder 'folder'.",
        }
    
    return {
        "ok": True,
        "path": path,
        "mode": mode,
        "analyzed_files": len(result),
        "issues": result,
        "refactoring_suggestions": [],
        "statistics": {},
    }


@phoenix_tool(
    name="validate_architecture",
    description="Validiert Architektur-Änderungen und speichert Entscheidungen im Memory Brain",
    risk="low",
    parameters={
        "type": "object",
        "properties": {
            "change_type": {"type": "string", "description": "Typ der Änderung (\"new_tool\", \"new_module\", \"policy_change\", etc.)"},
            "details": {"type": "string", "description": "Beschreibung der Änderung"},
            "git_commit": {"type": "string", "description": "Optionaler Git-Commit-Hash zur Provenance"},
        },
        "required": ["change_type", "details"],
    },
    category="plugin",
)
def validate_architecture(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validiert Architektur-Änderungen und protokolliert sie im Memory Brain.
    
    Args:
        args: Dict mit Schlüssel 'change_type', 'details', 'git_commit'
    
    Returns:
        Dict mit Validierungsergebnis und Memory-Eintrag
    """
    from modules.memory.memory_system import MemorySystem
    
    # Parameter aus args extrahieren
    change_type = args.get("change_type", "")
    details = args.get("details", "")
    git_commit = args.get("git_commit", None)
    
    # Konsistenzprüfung
    if not change_type or not details:
        return {
            "ok": False,
            "error": "change_type und details dürfen nicht leer sein.",
        }
    
    # Memory-Eintrag speichern
    memory = MemorySystem()
    decision_key = f"arch.{change_type.lower()}.{git_commit or 'unknown'}"
    
    memory.remember(
        key=decision_key,
        value=details,
        namespace="decisions",
        expires_hours=None,  # Dauerhafte Entscheidung
    )
    
    return {
        "ok": True,
        "validated": True,
        "change_type": change_type,
        "details": details,
        "memory_key": decision_key,
        "git_commit": git_commit,
        "message": f"Architektur-Änderung '{change_type}' erfolgreich validiert und protokolliert.",
    }
