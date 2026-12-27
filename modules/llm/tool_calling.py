"""
Phoenix Native Tool-Calling Registry & Policy-Enforced Executor.

Defines OpenAI-compatible JSON schemas for Qwen 3.5 / llama-server native tool_calls
and executes them deterministically with explicit security boundaries and clear
error diagnostics (so the model never hallucinates missing permissions or files).
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from modules.logger import logger

# Sensitive path fragments blocked by default deterministic security policy
_BLOCKED_PATH_FRAGMENTS = (
    "\\.ssh\\",
    "/.ssh/",
    "\\appdata\\roaming\\microsoft\\credentials",
    "\\appdata\\local\\microsoft\\credentials",
    "\\windows\\system32\\config",
    ".protected_archive",
)

_BLOCKED_FILENAMES = (
    ".env",
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
)


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _check_path_policy(raw_path: str) -> Tuple[bool, str, str]:
    """
    Deterministic security policy check for filesystem reads/listings.
    Returns (allowed, normalized_abs_path, error_reason).
    """
    p = (raw_path or "").strip()
    if not p:
        return False, "", "Kein Pfad angegeben."

    # Block Windows drive-letter / UNC absolute paths on non-Windows hosts so they are never treated as relative
    if os.name != "nt" and (re.match(r"^[a-zA-Z]:[\\/]", p) or p.startswith("\\\\")):
        return (
            False,
            p,
            f"Security-Policy blockiert externen Windows-Pfad außerhalb des Workspace: {p}",
        )

    # Resolve relative paths against Phoenix workspace root
    if not os.path.isabs(p):
        p = os.path.join(_assistant_root(), p)
    abs_p = os.path.abspath(p)
    low = abs_p.lower().replace("\\", "/")

    for frag in _BLOCKED_PATH_FRAGMENTS:
        if frag.replace("\\", "/") in low:
            return (
                False,
                abs_p,
                f"Security-Policy blockiert Zugriff auf sensiblen System-/Credential-Pfad: {abs_p}",
            )

    base = os.path.basename(abs_p).lower()
    if base in _BLOCKED_FILENAMES or base.endswith(".pem") or base.endswith(".key"):
        return (
            False,
            abs_p,
            f"Security-Policy blockiert Lesen potenzieller Secret-/Schlüsseldatei: {base}",
        )

    return True, abs_p, ""


def get_phoenix_tool_schemas(allowed_names: Optional[Any] = None) -> List[Dict[str, Any]]:
    """Returns OpenAI-compatible tool definitions for llama-server / Qwen 3.5 (core + opt-in @phoenix_tool plugins)."""
    core_schemas = [
        {
            "type": "function",
            "function": {
                "name": "list_directory",
                "description": "Listet Dateien und Unterordner in einem lokalen Verzeichnis auf (inkl. Dateigröße).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Absoluter Pfad (z. B. 'F:\\KI\\models') oder relativer Pfad im Phoenix-Workspace (z. B. 'modules/llm').",
                        }
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Liest den Inhalt einer lokalen Text- oder Quellcode-Datei (read-only).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Dateipfad (relativ zum Workspace wie 'modules/llm/native_engine.py' oder absolut).",
                        },
                        "start_line": {
                            "type": "integer",
                            "description": "Startzeile (1-basiert, Standard: 1).",
                        },
                        "max_lines": {
                            "type": "integer",
                            "description": "Maximale Anzahl Zeilen (Standard: 120, Maximum: 250).",
                        },
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_local_models",
                "description": "Zeigt das aktuell im VRAM geladene GGUF-Modell und alle lokal verfügbaren .gguf-Modelle inkl. Pfad und Größe.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_system_stats",
                "description": "Liest aktuelle Live-Systemwerte: CPU, RAM, AMD GPU Auslastung & Temperatur sowie Festplatten-I/O.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "git_status",
                "description": "Zeigt den aktuellen Git-Branch und alle uncommitteten Änderungen im Phoenix-Repository.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "git_diff",
                "description": "Zeigt die aktuellen Code-Änderungen (Git Diff) im Phoenix-Repository.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_recent_logs",
                "description": "Liest die jüngsten System-Fehler und Observability-Einträge von Phoenix.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "web_search",
                "description": "Führt eine Live-Websuche durch, um aktuelle Informationen oder Dokumentation zu recherchieren.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Suchanfrage für die Websuche.",
                        }
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "check_tools_status",
                "description": "Prüft live alle registrierten Phoenix-Tools, Berechtigungen, Security-Policies und den Engine/MTP-Status.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_knowledge_base",
                "description": "Durchsucht die lokale Phoenix Knowledge Base (gespeichertes Programmier- & Systemwissen inkl. Sprache, Trust-Score, Quelle und Datum). Ohne Suchbegriff werden die neuesten Einträge und vorhandenen Sprachen aufgelistet.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Optionaler Suchbegriff (z. B. 'python', 'javascript', 'bash', 'sqlite').",
                        },
                        "language": {
                            "type": "string",
                            "description": "Optionaler Sprachfilter (z. B. 'python', 'javascript', 'powershell').",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximale Anzahl Einträge (Standard: 10, Maximum: 25).",
                        },
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_in_file",
                "description": "Sucht nach einem Begriff/Funktionsnamen in einer Datei ODER rekursiv in einem Ordner (z. B. 'modules/core') und liefert sofort Dateipfad, Zeilennummern und Kontextzeilen.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Datei- oder Ordnerpfad (z. B. 'modules/agent/deterministic_dispatcher.py' oder 'modules/core').",
                        },
                        "query": {
                            "type": "string",
                            "description": "Suchbegriff (Groß-/Kleinschreibung wird ignoriert), z. B. 'get_recent_logs'.",
                        },
                        "context_lines": {
                            "type": "integer",
                            "description": "Kontextzeilen vor und nach jedem Treffer (Standard: 4).",
                        },
                    },
                    "required": ["path", "query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "edit_workspace_file",
                "description": "Bearbeitet eine Datei im Phoenix-Workspace (F:\\KI\\assistant) sicher per gezieltem Suchen-und-Ersetzen. Erstellt automatisch ein Backup vor der Änderung und führt bei .py-Dateien einen automatischen Syntax-Check mit Rollback bei Fehlern durch.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Dateipfad innerhalb von F:\\KI\\assistant (z. B. 'modules/observability/service.py').",
                        },
                        "target": {
                            "type": "string",
                            "description": "Exakter bestehender Textblock in der Datei, der ersetzt werden soll.",
                        },
                        "replacement": {
                            "type": "string",
                            "description": "Der neue Textblock, der den target-Block ersetzt.",
                        },
                    },
                    "required": ["path", "target", "replacement"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_governance_overview",
                "description": "Liest Live-Daten aus dem Phoenix Governance- & Observability-System: Capability Audit-Log, Entscheidungs-Historie (Decisions), Trust-Scores und registrierte System-Capabilities.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "integer",
                            "description": "Maximale Anzahl Audit-/Decision-Einträge (Standard: 10, Maximum: 30).",
                        }
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_ops_status",
                "description": "Liest den Live-Status der Phoenix Operations-Module: Job-Queue & Worker, geplante Scheduler-Aufgaben sowie System-Health-Report.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "section": {
                            "type": "string",
                            "description": "Welcher Bereich abgefragt werden soll: 'all' (Standard), 'jobs', 'scheduler' oder 'health'.",
                        }
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "manage_memory",
                "description": (
                    "Greift auf das Phoenix Langzeitgedächtnis (Memory Brain) mit Provenance & Ablaufregeln zu. "
                    "Unterscheidet 3 Klassen (namespace): 'facts' (dauerhafte Projektfakten), 'session' (temporärer Kontext, läuft nach expires_hours ab) "
                    "und 'decisions' (Entscheidungen mit Git-Commit-Provenance, Status und Revalidierungs-Regel)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "description": "Aktion: 'search', 'list', 'remember' oder 'supersede' (markiert alte Entscheidung als abgelöst).",
                        },
                        "query": {
                            "type": "string",
                            "description": "Suchbegriff für action='search'.",
                        },
                        "namespace": {
                            "type": "string",
                            "description": "Memory-Klasse: 'facts' (Standard), 'session', 'decisions' oder 'all' (nur bei search/list).",
                        },
                        "key": {
                            "type": "string",
                            "description": "Kurzer eindeutiger Schlüssel für action='remember' oder 'supersede'.",
                        },
                        "value": {
                            "type": "string",
                            "description": "Zu merkender Inhalt für action='remember'.",
                        },
                        "revalidate_when": {
                            "type": "string",
                            "description": "Optional (besonders für 'decisions'): Bedingung, wann dieser Eintrag neu geprüft werden muss (z. B. 'bei Modellwechsel').",
                        },
                        "expires_hours": {
                            "type": "integer",
                            "description": "Optional: Ablaufzeit in Stunden (Standard bei 'session': 24, bei 'facts'/'decisions': kein Ablauf).",
                        },
                        "supersedes": {
                            "type": "string",
                            "description": "Optional: Schlüssel einer älteren Entscheidung, die hierdurch abgelöst wird.",
                        },
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "create_workspace_file",
                "description": "Erstellt eine neue Datei (oder überschreibt mit Backup) sicher innerhalb von F:\\KI\\assistant inkl. automatischem Python-Syntax-Check.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Relativer oder absoluter Dateipfad innerhalb von F:\\KI\\assistant.",
                        },
                        "content": {
                            "type": "string",
                            "description": "Vollständiger Dateiinhalt.",
                        },
                    },
                    "required": ["path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "run_code_sandbox",
                "description": "Führt Python-Snippets, Workspace-Skripte oder statische Code-Checks sicher über den Phoenix Coder Runner aus.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "description": "Modus: 'snippet' (Python-Code ausführen), 'file' (Python-Datei ausführen) oder 'checks' (statische Checks im Workspace).",
                        },
                        "code": {
                            "type": "string",
                            "description": "Python-Quellcode für mode='snippet'.",
                        },
                        "file_path": {
                            "type": "string",
                            "description": "Dateipfad für mode='file' (z. B. 'tests/test_coder_runner.py').",
                        },
                        "timeout_s": {
                            "type": "integer",
                            "description": "Timeout in Sekunden (Standard: 30, Maximum: 180 — z. B. 120 für DB-VACUUM oder große Test-Suites).",
                        },
                    },
                    "required": ["mode"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "manage_backups",
                "description": "Listet vorhandene Backups in backups/tool_edits auf ('list') oder stellt ein bestimmtes Backup wieder her ('restore').",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "description": "Aktion: 'list' oder 'restore'.",
                        },
                        "backup_name": {
                            "type": "string",
                            "description": "Dateiname des Backups für action='restore'.",
                        },
                        "target_path": {
                            "type": "string",
                            "description": "Zielpfad innerhalb von F:\\KI\\assistant für action='restore'.",
                        },
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "git_history_and_ops",
                "description": "GitOps-Aktionen im Phoenix-Repository: 'commits' (letzte Commits), 'branch' (Branch wechseln/erstellen) oder 'commit' (Änderungen lokal committen).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "description": "Aktion: 'commits', 'branch' oder 'commit'.",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Anzahl Commits für action='commits' (Standard: 10).",
                        },
                        "branch_name": {
                            "type": "string",
                            "description": "Branch-Name für action='branch'.",
                        },
                        "message": {
                            "type": "string",
                            "description": "Commit-Nachricht für action='commit'.",
                        },
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "plan_goal",
                "description": "Erstellt über den Phoenix System-Planner einen strukturierten Ausführungsplan für ein Ziel.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "goal": {
                            "type": "string",
                            "description": "Beschreibung des Ziels oder der Aufgabe.",
                        }
                    },
                    "required": ["goal"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "manage_projects",
                "description": "Verwaltet Phoenix-Projekte: 'list' (alle Projekte auflisten) oder 'context' (Details & Kontext zu einer project_id laden).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "description": "Aktion: 'list' oder 'context'.",
                        },
                        "project_id": {
                            "type": "string",
                            "description": "Projekt-ID für action='context'.",
                        },
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "manage_rules_and_insights",
                "description": "Liest Automations-Regeln ('rules'), System-Empfehlungen ('insights') oder offene Benachrichtigungen ('notifications').",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "description": "Aktion: 'rules', 'insights' oder 'notifications'.",
                        }
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "scan_filesystem",
                "description": "Scannt ein Verzeichnis bis zur gewünschten Tiefe und liefert eine Übersicht über Dateianzahl, Dateitypen und größte Dateien.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Verzeichnispfad (z. B. 'F:\\KI\\assistant\\modules' oder 'F:\\KI\\models').",
                        },
                        "max_depth": {
                            "type": "integer",
                            "description": "Maximale Scantiefe (Standard: 2, Maximum: 4).",
                        },
                    },
                    "required": ["path"],
                },
            },
        },
    ]

    from modules.llm.tool_registry import get_plugin_tools

    seen_names = {s["function"]["name"] for s in core_schemas}
    plugin_schemas = [
        entry["schema"]
        for name, entry in get_plugin_tools().items()
        if name not in seen_names
    ]
    all_schemas = core_schemas + plugin_schemas
    if allowed_names is not None:
        allowed_set = {str(n).strip() for n in allowed_names}
        return [s for s in all_schemas if s.get("function", {}).get("name") in allowed_set]
    return all_schemas


def _exec_list_directory(args: Dict[str, Any]) -> Dict[str, Any]:
    raw_path = str(args.get("path") or "").strip()
    allowed, abs_p, reason = _check_path_policy(raw_path)
    if not allowed:
        return {"ok": False, "policy_blocked": True, "error": reason}

    if not os.path.exists(abs_p):
        return {"ok": False, "error": f"Verzeichnis existiert nicht: {abs_p}"}
    if not os.path.isdir(abs_p):
        return {"ok": False, "error": f"Pfad ist kein Verzeichnis, sondern eine Datei: {abs_p}"}

    entries: List[Dict[str, Any]] = []
    try:
        for name in sorted(os.listdir(abs_p))[:100]:
            full = os.path.join(abs_p, name)
            is_dir = os.path.isdir(full)
            size_mb = None
            if not is_dir:
                try:
                    size_mb = round(os.path.getsize(full) / (1024 * 1024), 2)
                except OSError:
                    size_mb = None
            entries.append({
                "name": name,
                "type": "dir" if is_dir else "file",
                "size_mb": size_mb,
            })
        return {
            "ok": True,
            "path": abs_p,
            "total_shown": len(entries),
            "entries": entries,
        }
    except PermissionError as exc:
        return {"ok": False, "policy_blocked": True, "error": f"Betriebssystem verweigert Zugriff: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Fehler beim Lesen des Verzeichnisses: {exc}"}


def _exec_read_file(args: Dict[str, Any]) -> Dict[str, Any]:
    raw_path = str(args.get("path") or "").strip()
    allowed, abs_p, reason = _check_path_policy(raw_path)
    if not allowed:
        return {"ok": False, "policy_blocked": True, "error": reason}

    if not os.path.exists(abs_p):
        return {"ok": False, "error": f"Datei nicht gefunden: {abs_p}"}
    if not os.path.isfile(abs_p):
        return {"ok": False, "error": f"Pfad ist keine Datei: {abs_p}"}

    start_line = max(1, int(args.get("start_line") or 1))
    max_lines = min(250, max(1, int(args.get("max_lines") or 120)))

    try:
        with open(abs_p, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
        total = len(all_lines)
        chunk = all_lines[start_line - 1 : start_line - 1 + max_lines]
        text = "".join(chunk)
        if len(text) > 6000:
            text = text[:6000] + "\n... [gekürzt]"
        return {
            "ok": True,
            "path": abs_p,
            "start_line": start_line,
            "end_line": min(total, start_line - 1 + len(chunk)),
            "total_lines": total,
            "content": text,
        }
    except PermissionError as exc:
        return {"ok": False, "policy_blocked": True, "error": f"Betriebssystem verweigert Dateizugriff: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Fehler beim Lesen der Datei: {exc}"}


def _exec_list_local_models(_args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.llm.native_engine import get_native_engine_status

    st = get_native_engine_status()
    return {
        "ok": True,
        "loaded_model_path": st.get("loaded_model_path"),
        "server_online": st.get("server_online"),
        "models": st.get("available_models", []),
    }


def _exec_system_stats(_args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.agent.deterministic_dispatcher import exec_system_stats

    res = exec_system_stats()
    return {"ok": bool(res.get("ok")), "summary": res.get("markdown", ""), "raw": res.get("raw")}


def _exec_git_status(_args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.agent.deterministic_dispatcher import exec_git_status

    res = exec_git_status()
    return {"ok": bool(res.get("ok")), "summary": res.get("markdown", "")}


def _exec_git_diff(_args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.agent.deterministic_dispatcher import exec_git_diff

    res = exec_git_diff()
    return {"ok": bool(res.get("ok")), "summary": res.get("markdown", "")[:3500]}


def _exec_recent_logs(_args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.agent.deterministic_dispatcher import exec_observability_errors

    res = exec_observability_errors()
    return {"ok": bool(res.get("ok")), "summary": res.get("markdown", "")[:3000]}


def _exec_web_search(args: Dict[str, Any]) -> Dict[str, Any]:
    query = str(args.get("query") or "").strip()
    if not query:
        return {"ok": False, "error": "Suchanfrage 'query' darf nicht leer sein."}
    from modules.agent.deterministic_dispatcher import exec_web_search

    res = exec_web_search(query, limit=3)
    return {"ok": bool(res.get("ok")), "query": query, "summary": res.get("markdown", "")[:3500]}


def _exec_search_knowledge_base(args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.knowledge import service as kb_service

    query = str(args.get("query") or "").strip()
    language = str(args.get("language") or "").strip() or None
    limit = min(25, max(1, int(args.get("limit") or 10)))

    kb_service.init_db()
    if query:
        res = kb_service.search_programming_knowledge(query=query, limit=limit)
    elif language:
        res = kb_service.list_items(language=language, limit=limit)
    else:
        res = kb_service.list_recent_programming_knowledge(limit=limit)

    raw_items = res.get("items") or res.get("results") or []
    compact_items = []
    languages_seen = set()
    for it in raw_items[:limit]:
        lang = it.get("language") or it.get("topic") or "general"
        languages_seen.add(str(lang))
        content = str(it.get("content") or "").strip()
        if len(content) > 400:
            content = content[:400] + "..."
        compact_items.append({
            "id": it.get("id"),
            "title": it.get("title"),
            "language": lang,
            "category": it.get("category"),
            "trust_score": it.get("trust_score"),
            "status": it.get("status"),
            "source": it.get("source"),
            "source_url": it.get("source_url"),
            "updated_at": it.get("updated_at") or it.get("created_at"),
            "snippet": content,
        })

    return {
        "ok": True,
        "query": query or None,
        "language_filter": language,
        "count": len(compact_items),
        "languages_found": sorted(languages_seen),
        "items": compact_items,
    }


def _exec_search_in_file(args: Dict[str, Any]) -> Dict[str, Any]:
    raw_path = str(args.get("path") or "").strip()
    query = str(args.get("query") or "").strip()
    context_lines = min(15, max(0, int(args.get("context_lines") or 4)))

    allowed, abs_p, reason = _check_path_policy(raw_path)
    if not allowed:
        return {"ok": False, "policy_blocked": True, "error": reason}
    if not os.path.exists(abs_p):
        return {"ok": False, "error": f"Pfad nicht gefunden: {abs_p}"}
    if not query:
        return {"ok": False, "error": "Suchbegriff 'query' darf nicht leer sein."}

    q_low = query.lower()
    matches = []

    def _scan_one_file(fpath: str, rel_label: str) -> None:
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except Exception:
            return
        for idx, line in enumerate(lines):
            if q_low in line.lower():
                start = max(0, idx - context_lines)
                end = min(len(lines), idx + context_lines + 1)
                snippet = "".join(f"{ln + 1}: {lines[ln]}" for ln in range(start, end))
                matches.append({
                    "file": rel_label,
                    "line": idx + 1,
                    "snippet": snippet,
                })
                if len(matches) >= 12:
                    return

    try:
        if os.path.isfile(abs_p):
            _scan_one_file(abs_p, os.path.basename(abs_p))
        elif os.path.isdir(abs_p):
            text_exts = (".py", ".md", ".txt", ".json", ".html", ".js", ".css", ".yaml", ".yml")
            for cur_root, dirs, files in os.walk(abs_p):
                dirs[:] = [d for d in dirs if d not in {"__pycache__", ".git", "venv", "node_modules", "bin", "bin_vulkan"}]
                for fname in sorted(files):
                    if not fname.lower().endswith(text_exts):
                        continue
                    full_f = os.path.join(cur_root, fname)
                    ok_f, _, _ = _check_path_policy(full_f)
                    if not ok_f:
                        continue
                    _scan_one_file(full_f, os.path.relpath(full_f, abs_p))
                    if len(matches) >= 12:
                        break
                if len(matches) >= 12:
                    break
        return {
            "ok": True,
            "path": abs_p,
            "query": query,
            "matches_count": len(matches),
            "matches": matches,
        }
    except Exception as exc:
        return {"ok": False, "error": f"Fehler beim Durchsuchen: {exc}"}


def _exec_edit_workspace_file(args: Dict[str, Any]) -> Dict[str, Any]:
    import shutil
    import time

    raw_path = str(args.get("path") or "").strip()
    target = str(args.get("target") or "")
    replacement = str(args.get("replacement") or "")

    allowed, abs_p, reason = _check_path_policy(raw_path)
    if not allowed:
        return {"ok": False, "policy_blocked": True, "error": reason}

    root = os.path.abspath(_assistant_root())
    try:
        in_workspace = os.path.commonpath([root, abs_p]) == root
    except ValueError:
        in_workspace = False

    if not in_workspace:
        return {
            "ok": False,
            "policy_blocked": True,
            "error": f"Security-Policy: Schreibzugriff ist nur innerhalb des Phoenix-Workspace ({root}) erlaubt.",
        }

    if "\\.git\\" in abs_p.lower() or "/.git/" in abs_p.lower():
        return {"ok": False, "policy_blocked": True, "error": "Security-Policy: .git-Verzeichnis darf nicht direkt bearbeitet werden."}

    if not os.path.isfile(abs_p):
        return {"ok": False, "error": f"Datei nicht gefunden: {abs_p}"}
    if not target:
        return {"ok": False, "error": "Parameter 'target' darf nicht leer sein."}

    with open(abs_p, "r", encoding="utf-8", errors="replace") as f:
        original = f.read()

    if target not in original:
        return {
            "ok": False,
            "error": "Der angegebene 'target'-Textblock wurde in der Datei nicht exakt gefunden. Lies die Datei zuerst mit read_file.",
        }

    updated = original.replace(target, replacement, 1)

    # Syntax check BEFORE writing for Python files
    if abs_p.lower().endswith(".py"):
        try:
            compile(updated, abs_p, "exec")
        except SyntaxError as exc:
            return {
                "ok": False,
                "error": f"Syntax-Check fehlgeschlagen (Änderung abgebrochen, Datei unverändert): {exc}",
            }

    # Backup before mutation
    backup_dir = os.path.join(root, "backups", "tool_edits")
    os.makedirs(backup_dir, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(backup_dir, f"{os.path.basename(abs_p)}.{ts}.bak")
    shutil.copy2(abs_p, backup_path)

    try:
        with open(abs_p, "w", encoding="utf-8") as f:
            f.write(updated)
    except Exception as exc:
        shutil.copy2(backup_path, abs_p)
        return {"ok": False, "error": f"Schreibfehler (Backup wiederhergestellt): {exc}"}

    reloaded_module = None
    if abs_p.lower().endswith(".py"):
        try:
            import importlib
            import sys
            rel_mod = os.path.relpath(abs_p, root)
            if rel_mod.startswith("modules" + os.sep) or rel_mod.startswith("modules/"):
                mod_name = os.path.splitext(rel_mod)[0].replace("\\", ".").replace("/", ".")
                if mod_name in sys.modules:
                    importlib.reload(sys.modules[mod_name])
                    reloaded_module = mod_name
        except Exception as exc:
            logger.warning(f"[tool_calling] Hot-reload skipped for {abs_p}: {exc}")

    return {
        "ok": True,
        "path": abs_p,
        "backup_path": backup_path,
        "syntax_checked": abs_p.lower().endswith(".py"),
        "reloaded_module": reloaded_module,
        "message": f"Datei erfolgreich aktualisiert (Backup unter {os.path.relpath(backup_path, root)}).",
    }


def _exec_check_tools_status(_args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.llm.native_engine import get_native_engine_status
    from modules.llm.tool_registry import get_plugin_tools, get_tool_metrics

    st = get_native_engine_status()
    plugins = get_plugin_tools()
    workspace_ok = os.path.isdir(_assistant_root())
    models_dir_ok = os.path.isdir(r"F:\KI\models") or os.path.isdir(os.path.join(_assistant_root(), "models"))
    all_tools = sorted(set(list(_TOOL_HANDLERS.keys()) + list(plugins.keys())))
    return {
        "ok": True,
        "registered_tools_count": len(all_tools),
        "registered_tools": all_tools,
        "discovered_plugin_tools": sorted(plugins.keys()),
        "tool_metrics": get_tool_metrics(),
        "workspace_readable": workspace_ok,
        "models_dir_readable": models_dir_ok,
        "security_policy": {
            "mode": "opt_in_registry_with_workspace_backup_guard",
            "blocked_filenames": list(_BLOCKED_FILENAMES),
            "blocked_path_fragments": list(_BLOCKED_PATH_FRAGMENTS),
        },
        "engine_online": bool(st.get("server_online")),
        "loaded_model": os.path.basename(st.get("loaded_model_path") or "") or None,
        "mtp": st.get("mtp"),
    }


def _exec_get_governance_overview(args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.observability import service as obs_service
    from modules.core import capability_registry

    limit = min(30, max(1, int(args.get("limit") or 10)))
    audits = obs_service.get_capability_audits(limit=limit)
    decisions = obs_service.get_decision_viewer(limit=min(limit, 10))
    summary = obs_service.summary()
    caps = capability_registry.list_capabilities()

    compact_audits = []
    for a in (audits.get("audits") or [])[:limit]:
        p = a.get("payload") if isinstance(a.get("payload"), dict) else {}
        compact_audits.append({
            "created_at": a.get("created_at"),
            "event_type": a.get("event_type"),
            "agent": p.get("target_agent_role") or a.get("source_agent"),
            "capability": p.get("capability_id"),
            "risk": p.get("risk_category"),
            "allowed": p.get("allowed"),
            "reason": p.get("reason"),
        })

    return {
        "ok": True,
        "observability_summary": summary,
        "registered_capabilities": list((caps.get("capabilities") or {}).keys()),
        "recent_audits_count": len(compact_audits),
        "recent_audits": compact_audits,
        "recent_decisions_count": len(decisions.get("decisions") or []),
    }


def _exec_get_ops_status(args: Dict[str, Any]) -> Dict[str, Any]:
    section = str(args.get("section") or "all").strip().lower()
    out: Dict[str, Any] = {"ok": True, "section": section}

    if section in {"all", "jobs"}:
        try:
            from modules.jobs import service as jobs_service
            jobs_res = jobs_service.list_jobs(limit=10)
            jobs_list = jobs_res.get("items", []) if isinstance(jobs_res, dict) else (jobs_res if isinstance(jobs_res, list) else [])
            worker = jobs_service.worker_status() if hasattr(jobs_service, "worker_status") else {}
            out["jobs"] = {"worker": worker, "count": len(jobs_list), "recent": jobs_list[:10]}
        except Exception as exc:
            out["jobs"] = {"ok": False, "error": str(exc)}

    if section in {"all", "scheduler"}:
        try:
            from modules.scheduler import service as scheduler_service
            scheds = scheduler_service.list_schedules()
            out["scheduler"] = {"count": len(scheds), "schedules": scheds[:15]}
        except Exception as exc:
            out["scheduler"] = {"ok": False, "error": str(exc)}

    if section in {"all", "health"}:
        try:
            from modules.system_health import service as health_service
            out["health"] = health_service.get_system_health_report()
        except Exception as exc:
            out["health"] = {"ok": False, "error": str(exc)}

    return out


def _get_current_git_sha() -> str:
    try:
        import subprocess
        r = subprocess.run(
            ["git", "-C", _assistant_root(), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        if r.returncode == 0:
            return r.stdout.strip()
    except Exception:
        pass
    return "unknown"


def _annotate_memory_freshness(items: List[Dict[str, Any]], current_sha: str) -> List[Dict[str, Any]]:
    from datetime import datetime, timezone

    now_utc = datetime.now(timezone.utc)
    annotated: List[Dict[str, Any]] = []
    for it in items:
        tags = it.get("tags_parsed") if isinstance(it.get("tags_parsed"), dict) else {}
        ns = str(it.get("namespace") or "facts")
        status = str(tags.get("status") or "active")
        recorded_sha = tags.get("git_commit")
        expires_at = tags.get("expires_at")

        freshness = status
        is_expired = False
        if expires_at:
            try:
                exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if now_utc > exp_dt:
                    is_expired = True
                    freshness = "expired"
            except Exception:
                pass

        repo_changed = bool(recorded_sha and current_sha != "unknown" and recorded_sha != current_sha)
        if not is_expired and status == "active" and ns == "decisions" and repo_changed:
            freshness = "needs_revalidation"

        annotated.append({
            "namespace": ns,
            "key": it.get("key"),
            "value": it.get("value_parsed") if it.get("value_parsed") is not None else it.get("value"),
            "source": it.get("source"),
            "freshness": freshness,
            "provenance": {
                "git_commit": recorded_sha,
                "repo_changed_since_recorded": repo_changed,
                "recorded_at": tags.get("recorded_at") or it.get("updated_at"),
                "expires_at": expires_at,
                "revalidate_when": tags.get("revalidate_when"),
                "supersedes": tags.get("supersedes"),
                "superseded_by": tags.get("superseded_by"),
            },
        })
    return annotated


def _exec_manage_memory(args: Dict[str, Any]) -> Dict[str, Any]:
    import re
    from datetime import datetime, timedelta, timezone
    from modules.memory import memory_system

    action = str(args.get("action") or "search").strip().lower()
    raw_ns_arg = str(args.get("namespace") or "").strip().lower()
    valid_write_ns = {"facts", "session", "decisions"}
    current_sha = _get_current_git_sha()

    if action == "search":
        query = str(args.get("query") or "").strip()
        if not query:
            return {"ok": False, "error": "Für action='search' wird 'query' benötigt."}
        ns_filter = None if (not raw_ns_arg or raw_ns_arg == "all") else raw_ns_arg
        all_items = memory_system.list_items(namespace=ns_filter, limit=250) or []

        words = [w for w in dict.fromkeys(re.findall(r"[a-zA-ZäöüÄÖÜß0-9_.\-]{2,}", query.lower())) if len(w) >= 2]
        scored = []
        for it in all_items:
            ns_l = str(it.get("namespace") or "").lower()
            key_l = str(it.get("key") or "").lower()
            val_l = str(it.get("value") or "").lower()
            score = 0
            if query.lower() in key_l or query.lower() in val_l:
                score += 5
            for w in words:
                if w in key_l:
                    score += 3
                elif w == ns_l:
                    score += 2
                elif w in val_l:
                    score += 1
            if score > 0:
                scored.append((score, it))

        scored.sort(key=lambda x: x[0], reverse=True)
        matched = [it for _s, it in scored[:15]]
        annotated = _annotate_memory_freshness(matched, current_sha)
        return {
            "ok": True,
            "action": "search",
            "query": query,
            "namespace": ns_filter or "all",
            "current_git_commit": current_sha,
            "count": len(annotated),
            "items": annotated,
        }

    if action == "list":
        ns_filter = None if (not raw_ns_arg or raw_ns_arg == "all") else raw_ns_arg
        items = memory_system.list_items(namespace=ns_filter, limit=30)
        annotated = _annotate_memory_freshness(items, current_sha)
        return {
            "ok": True,
            "action": "list",
            "namespace": ns_filter or "all",
            "current_git_commit": current_sha,
            "count": len(annotated),
            "items": annotated,
        }

    if action == "remember":
        ns = raw_ns_arg if raw_ns_arg in valid_write_ns else "facts"
        key = str(args.get("key") or "").strip()
        value = str(args.get("value") or "").strip()
        if not key or not value:
            return {"ok": False, "error": "Für action='remember' werden 'key' und 'value' benötigt."}

        now_utc = datetime.now(timezone.utc)
        expires_hours = args.get("expires_hours")
        if expires_hours is None and ns == "session":
            expires_hours = 24
        expires_at = None
        if expires_hours is not None:
            try:
                hrs = max(1, int(expires_hours))
                expires_at = (now_utc + timedelta(hours=hrs)).isoformat()
            except Exception:
                expires_at = None

        tags = {
            "via": "llm_tool",
            "memory_class": ns,
            "status": "active",
            "git_commit": current_sha,
            "recorded_at": now_utc.isoformat(),
            "expires_at": expires_at,
            "revalidate_when": str(args.get("revalidate_when") or "").strip() or None,
            "supersedes": str(args.get("supersedes") or "").strip() or None,
        }
        memory_system.remember(namespace=ns, key=key, value=value, tags=tags, source="phoenix_llm_agent")
        return {
            "ok": True,
            "action": "remember",
            "namespace": ns,
            "key": key,
            "stored": value,
            "provenance": tags,
        }

    if action == "supersede":
        ns = raw_ns_arg if raw_ns_arg in valid_write_ns else "decisions"
        key = str(args.get("key") or "").strip()
        superseded_by = str(args.get("supersedes") or args.get("value") or "").strip()
        if not key:
            return {"ok": False, "error": "Für action='supersede' wird der 'key' des alten Eintrags benötigt."}
        existing = memory_system.recall(ns, key)
        if not existing:
            return {"ok": False, "error": f"Kein Eintrag '{key}' im Namespace '{ns}' gefunden."}
        old_tags = existing.get("tags_parsed") if isinstance(existing.get("tags_parsed"), dict) else {}
        old_tags["status"] = "superseded"
        old_tags["superseded_at"] = datetime.now(timezone.utc).isoformat()
        old_tags["superseded_at_commit"] = current_sha
        if superseded_by:
            old_tags["superseded_by"] = superseded_by
        memory_system.remember(
            namespace=ns,
            key=key,
            value=existing.get("value"),
            tags=old_tags,
            source=str(existing.get("source") or "phoenix_llm_agent"),
        )
        return {"ok": True, "action": "supersede", "namespace": ns, "key": key, "status": "superseded", "superseded_by": superseded_by or None}

    return {"ok": False, "error": f"Unbekannte Memory-Aktion '{action}'. Erlaubt: search, list, remember, supersede."}


def _exec_create_workspace_file(args: Dict[str, Any]) -> Dict[str, Any]:
    import shutil
    import time

    raw_path = str(args.get("path") or "").strip()
    content = str(args.get("content") or "")

    allowed, abs_p, reason = _check_path_policy(raw_path)
    if not allowed:
        return {"ok": False, "policy_blocked": True, "error": reason}

    root = os.path.abspath(_assistant_root())
    try:
        in_workspace = os.path.commonpath([root, abs_p]) == root
    except ValueError:
        in_workspace = False

    if not in_workspace:
        return {"ok": False, "policy_blocked": True, "error": f"Security-Policy: Erstellen nur innerhalb von {root} erlaubt."}
    if "\\.git\\" in abs_p.lower() or "/.git/" in abs_p.lower():
        return {"ok": False, "policy_blocked": True, "error": "Security-Policy: .git darf nicht bearbeitet werden."}

    if abs_p.lower().endswith(".py"):
        try:
            compile(content, abs_p, "exec")
        except SyntaxError as exc:
            return {"ok": False, "error": f"Syntax-Check fehlgeschlagen (Datei nicht erstellt): {exc}"}

    backup_path = None
    if os.path.isfile(abs_p):
        backup_dir = os.path.join(root, "backups", "tool_edits")
        os.makedirs(backup_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(backup_dir, f"{os.path.basename(abs_p)}.{ts}.bak")
        shutil.copy2(abs_p, backup_path)

    os.makedirs(os.path.dirname(abs_p), exist_ok=True)
    with open(abs_p, "w", encoding="utf-8") as f:
        f.write(content)

    return {
        "ok": True,
        "path": abs_p,
        "bytes_written": len(content.encode("utf-8")),
        "backup_path": backup_path,
        "syntax_checked": abs_p.lower().endswith(".py"),
    }


def _exec_run_code_sandbox(args: Dict[str, Any]) -> Dict[str, Any]:
    mode = str(args.get("mode") or "snippet").strip().lower()
    timeout_s = min(180, max(1, int(args.get("timeout_s") or 30)))

    if mode == "snippet":
        code = str(args.get("code") or "").strip()
        if not code:
            return {"ok": False, "error": "Für mode='snippet' wird 'code' benötigt."}
        from modules.coder.runner import run_python_code
        res = run_python_code(code, timeout_s=timeout_s)
        return {
            "ok": bool(res.get("ok")),
            "mode": "snippet",
            "returncode": res.get("returncode"),
            "stdout": str(res.get("stdout") or "")[:2500],
            "stderr": str(res.get("stderr") or "")[:1500],
            "duration_ms": res.get("duration_ms"),
        }

    if mode == "file":
        raw_path = str(args.get("file_path") or "").strip()
        allowed, abs_p, reason = _check_path_policy(raw_path)
        if not allowed:
            return {"ok": False, "policy_blocked": True, "error": reason}
        if not os.path.isfile(abs_p):
            return {"ok": False, "error": f"Skriptdatei nicht gefunden: {abs_p}"}
        from modules.coder.runner import run_script_file
        res = run_script_file(abs_p, timeout_s=timeout_s)
        return {
            "ok": bool(res.get("ok")),
            "mode": "file",
            "path": abs_p,
            "returncode": res.get("returncode"),
            "stdout": str(res.get("stdout") or "")[:2500],
            "stderr": str(res.get("stderr") or "")[:1500],
            "duration_ms": res.get("duration_ms"),
        }

    if mode == "checks":
        from modules.coder.checks import run_checks
        res = run_checks(root_path=_assistant_root(), limit=200)
        return {"ok": bool(res.get("ok", True)), "mode": "checks", "result": res}

    return {"ok": False, "error": f"Unbekannter mode '{mode}'. Erlaubt: snippet, file, checks."}


def _exec_manage_backups(args: Dict[str, Any]) -> Dict[str, Any]:
    import shutil

    action = str(args.get("action") or "list").strip().lower()
    root = os.path.abspath(_assistant_root())
    backup_dir = os.path.join(root, "backups", "tool_edits")
    os.makedirs(backup_dir, exist_ok=True)

    if action == "list":
        items = []
        for name in sorted(os.listdir(backup_dir), reverse=True)[:30]:
            fp = os.path.join(backup_dir, name)
            if os.path.isfile(fp):
                items.append({
                    "name": name,
                    "size_bytes": os.path.getsize(fp),
                })
        return {"ok": True, "action": "list", "backup_dir": backup_dir, "count": len(items), "backups": items}

    if action == "restore":
        backup_name = os.path.basename(str(args.get("backup_name") or "").strip())
        target_raw = str(args.get("target_path") or "").strip()
        if not backup_name or not target_raw:
            return {"ok": False, "error": "Für action='restore' werden 'backup_name' und 'target_path' benötigt."}
        src = os.path.join(backup_dir, backup_name)
        if not os.path.isfile(src):
            return {"ok": False, "error": f"Backup nicht gefunden: {backup_name}"}
        allowed, abs_target, reason = _check_path_policy(target_raw)
        if not allowed:
            return {"ok": False, "policy_blocked": True, "error": reason}
        try:
            in_ws = os.path.commonpath([root, abs_target]) == root
        except ValueError:
            in_ws = False
        if not in_ws:
            return {"ok": False, "policy_blocked": True, "error": "Security-Policy: Restore nur innerhalb des Workspace erlaubt."}
        shutil.copy2(src, abs_target)
        return {"ok": True, "action": "restore", "restored_from": backup_name, "target": abs_target}

    return {"ok": False, "error": f"Unbekannte Backup-Aktion '{action}'. Erlaubt: list, restore."}


def _exec_git_history_and_ops(args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.gitops import service as gitops_service

    action = str(args.get("action") or "commits").strip().lower()
    if action == "commits":
        limit = min(25, max(1, int(args.get("limit") or 10)))
        res = gitops_service.recent_commits(limit=limit)
        return {"ok": bool(res.get("ok")), "action": "commits", "items": res.get("items", [])}
    if action == "branch":
        branch_name = str(args.get("branch_name") or "").strip()
        if not branch_name:
            return {"ok": False, "error": "Für action='branch' wird 'branch_name' benötigt."}
        res = gitops_service.checkout_or_create_branch(branch_name=branch_name)
        return {"ok": bool(res.get("ok")), "action": "branch", "result": res}
    if action == "commit":
        message = str(args.get("message") or "").strip()
        if not message:
            return {"ok": False, "error": "Für action='commit' wird 'message' benötigt."}
        res = gitops_service.commit_all(message=message)
        return {"ok": bool(res.get("ok")), "action": "commit", "result": res}
    return {"ok": False, "error": f"Unbekannte GitOps-Aktion '{action}'. Erlaubt: commits, branch, commit."}


def _exec_plan_goal(args: Dict[str, Any]) -> Dict[str, Any]:
    goal = str(args.get("goal") or "").strip()
    if not goal:
        return {"ok": False, "error": "Parameter 'goal' darf nicht leer sein."}
    from modules.planner import service as planner_service

    return planner_service.plan_system_goal(goal)


def _exec_manage_projects(args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.projects import service as projects_service

    projects_service.init_db()
    action = str(args.get("action") or "list").strip().lower()
    if action == "list":
        res = projects_service.list_projects(limit=25)
        return {"ok": bool(res.get("ok", True)), "action": "list", "projects": res.get("items") or res.get("projects") or res}
    if action == "context":
        pid = str(args.get("project_id") or "").strip()
        if not pid:
            return {"ok": False, "error": "Für action='context' wird 'project_id' benötigt."}
        return projects_service.project_context(pid)
    return {"ok": False, "error": f"Unbekannte Projekt-Aktion '{action}'. Erlaubt: list, context."}


def _exec_manage_rules_and_insights(args: Dict[str, Any]) -> Dict[str, Any]:
    action = str(args.get("action") or "insights").strip().lower()
    if action == "rules":
        from modules.rules import service as rules_service
        rules_service.init_db()
        res = rules_service.list_rules(limit=30)
        return {"ok": bool(res.get("ok", True)), "action": "rules", "data": res}
    if action == "insights":
        from modules.insights import service as insights_service
        res = insights_service.get_recommendations(limit=12)
        return {"ok": bool(res.get("ok", True)), "action": "insights", "data": res}
    if action == "notifications":
        from modules.notifications import service as notif_service
        notif_service.init_db()
        res = notif_service.list_notifications(limit=20)
        return {"ok": bool(res.get("ok", True)), "action": "notifications", "data": res}
    return {"ok": False, "error": f"Unbekannte Aktion '{action}'. Erlaubt: rules, insights, notifications."}


def _exec_scan_filesystem(args: Dict[str, Any]) -> Dict[str, Any]:
    raw_path = str(args.get("path") or "").strip()
    max_depth = min(4, max(1, int(args.get("max_depth") or 2)))
    allowed, abs_p, reason = _check_path_policy(raw_path)
    if not allowed:
        return {"ok": False, "policy_blocked": True, "error": reason}
    if not os.path.isdir(abs_p):
        return {"ok": False, "error": f"Verzeichnis nicht gefunden: {abs_p}"}

    ext_counts: Dict[str, int] = {}
    largest: List[Dict[str, Any]] = []
    total_files = 0
    total_dirs = 0
    base_depth = abs_p.rstrip("\\/").count(os.sep)

    for cur_root, dirs, files in os.walk(abs_p):
        cur_depth = cur_root.rstrip("\\/").count(os.sep) - base_depth
        dirs[:] = [d for d in dirs if d not in {"__pycache__", ".git", "venv", "node_modules"}]
        if cur_depth >= max_depth:
            dirs[:] = []
        total_dirs += len(dirs)
        for fname in files:
            total_files += 1
            ext = os.path.splitext(fname)[1].lower() or "(none)"
            ext_counts[ext] = ext_counts.get(ext, 0) + 1
            fp = os.path.join(cur_root, fname)
            try:
                sz = os.path.getsize(fp)
                largest.append({"path": os.path.relpath(fp, abs_p), "size_mb": round(sz / (1024 * 1024), 2)})
            except OSError:
                pass
            if total_files >= 2000:
                break
        if total_files >= 2000:
            break

    largest.sort(key=lambda x: x["size_mb"], reverse=True)
    top_exts = sorted(ext_counts.items(), key=lambda kv: kv[1], reverse=True)[:12]
    return {
        "ok": True,
        "path": abs_p,
        "max_depth": max_depth,
        "total_files_scanned": total_files,
        "total_dirs": total_dirs,
        "top_extensions": dict(top_exts),
        "largest_files": largest[:10],
    }


_TOOL_RISK_LEVELS: Dict[str, str] = {
    "list_directory": "low",
    "read_file": "low",
    "search_in_file": "low",
    "list_local_models": "low",
    "get_system_stats": "low",
    "git_status": "low",
    "git_diff": "low",
    "get_recent_logs": "low",
    "web_search": "low",
    "check_tools_status": "low",
    "search_knowledge_base": "low",
    "get_governance_overview": "low",
    "get_ops_status": "low",
    "plan_goal": "low",
    "manage_projects": "low",
    "manage_rules_and_insights": "low",
    "scan_filesystem": "low",
    "manage_memory": "medium",
    "edit_workspace_file": "medium",
    "create_workspace_file": "medium",
    "run_code_sandbox": "medium",
    "manage_backups": "medium",
    "git_history_and_ops": "medium",
}


def _emit_governance_audit(
    tool_name: str,
    result: Dict[str, Any],
    parsed_args: Dict[str, Any],
    *,
    duration_ms: float = 0.0,
    explicit_risk: Optional[str] = None,
    agent_role: str = "phoenix_llm_agent",
) -> None:
    """Publishes every LLM tool call (with duration_ms) to the Phoenix Governance Event-Bus Audit Log."""
    try:
        import uuid
        from modules.agent.permissions import _audit_permission_event

        blocked = bool(result.get("policy_blocked"))
        allowed = not blocked
        risk = "high" if blocked else (explicit_risk or _TOOL_RISK_LEVELS.get(tool_name, "medium"))
        ms_tag = f" ({round(duration_ms, 1)} ms)" if duration_ms >= 0 else ""
        if blocked:
            reason = f"{str(result.get('error') or 'policy_blocked')}{ms_tag}"
        elif result.get("ok"):
            target_hint = parsed_args.get("path") or parsed_args.get("role") or parsed_args.get("query") or parsed_args.get("action") or parsed_args.get("section") or ""
            reason = f"tool_ok{': ' + str(target_hint)[:70] if target_hint else ''}{ms_tag}"
        else:
            reason = f"tool_error: {str(result.get('error') or '')[:90]}{ms_tag}"

        _audit_permission_event(
            agent_role=str(agent_role or "phoenix_llm_agent"),
            capability_id=f"tool:{tool_name}",
            allowed=allowed,
            risk=risk,
            reason=reason,
            correlation_id=f"llm-{uuid.uuid4().hex[:10]}",
        )
    except Exception as exc:
        logger.warning(f"[tool_calling] Governance audit emit failed: {exc}")


_TOOL_HANDLERS = {
    "list_directory": _exec_list_directory,
    "read_file": _exec_read_file,
    "list_local_models": _exec_list_local_models,
    "get_system_stats": _exec_system_stats,
    "git_status": _exec_git_status,
    "git_diff": _exec_git_diff,
    "get_recent_logs": _exec_recent_logs,
    "web_search": _exec_web_search,
    "check_tools_status": _exec_check_tools_status,
    "search_knowledge_base": _exec_search_knowledge_base,
    "search_in_file": _exec_search_in_file,
    "edit_workspace_file": _exec_edit_workspace_file,
    "get_governance_overview": _exec_get_governance_overview,
    "get_ops_status": _exec_get_ops_status,
    "manage_memory": _exec_manage_memory,
    "create_workspace_file": _exec_create_workspace_file,
    "run_code_sandbox": _exec_run_code_sandbox,
    "manage_backups": _exec_manage_backups,
    "git_history_and_ops": _exec_git_history_and_ops,
    "plan_goal": _exec_plan_goal,
    "manage_projects": _exec_manage_projects,
    "manage_rules_and_insights": _exec_manage_rules_and_insights,
    "scan_filesystem": _exec_scan_filesystem,
}


def execute_phoenix_tool(
    name: str,
    raw_arguments: Any,
    *,
    agent_role: str = "phoenix_llm_agent",
) -> Dict[str, Any]:
    """
    Executes a registered Phoenix tool (core or opt-in @phoenix_tool plugin) by name with JSON arguments.
    Tracks duration_ms metrics and logs an audit event to the Governance Event-Bus.
    """
    import time
    from modules.llm.tool_registry import get_plugin_tools, record_tool_metric, discover_module_tools

    t0 = time.perf_counter()
    tool_name = str(name or "").strip()
    handler = _TOOL_HANDLERS.get(tool_name)
    explicit_risk: Optional[str] = None

    if not handler:
        plugin_entry = get_plugin_tools().get(tool_name)
        if plugin_entry:
            handler = plugin_entry["handler"]
            explicit_risk = plugin_entry.get("risk", "medium")

    if not handler:
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        res = {
            "ok": False,
            "policy_blocked": True,
            "tool": tool_name,
            "duration_ms": dur_ms,
            "error": f"Tool '{tool_name}' ist nicht in der Phoenix Tool-Allowlist oder @phoenix_tool-Registry registriert.",
        }
        record_tool_metric(tool_name, ok=False, blocked=True, duration_ms=dur_ms)
        _emit_governance_audit(tool_name, res, {}, duration_ms=dur_ms, agent_role=agent_role)
        return res

    if isinstance(raw_arguments, str):
        try:
            parsed_args = json.loads(raw_arguments) if raw_arguments.strip() else {}
        except Exception as exc:
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            res = {
                "ok": False,
                "tool": tool_name,
                "duration_ms": dur_ms,
                "error": f"Ungültiges JSON in Tool-Argumenten: {exc}",
            }
            record_tool_metric(tool_name, ok=False, blocked=False, duration_ms=dur_ms)
            _emit_governance_audit(tool_name, res, {}, duration_ms=dur_ms, explicit_risk=explicit_risk, agent_role=agent_role)
            return res
    elif isinstance(raw_arguments, dict):
        parsed_args = raw_arguments
    else:
        parsed_args = {}

    try:
        logger.info(f"[tool_calling] Executing tool={tool_name} role={agent_role} args={parsed_args}")
        result = handler(parsed_args)
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        result["tool"] = tool_name
        result["duration_ms"] = dur_ms

        # Auto-reload opt-in plugin registry when a modules/*/tools.py file is created or edited
        if tool_name in {"create_workspace_file", "edit_workspace_file"} and result.get("ok"):
            written_path = str(result.get("path") or "").replace("\\", "/").lower()
            if "/modules/" in written_path and written_path.endswith("/tools.py"):
                reload_info = discover_module_tools(force_reload=True)
                result["plugin_registry_reloaded"] = reload_info.get("discovered", [])

        record_tool_metric(
            tool_name,
            ok=bool(result.get("ok")),
            blocked=bool(result.get("policy_blocked")),
            duration_ms=dur_ms,
        )
        _emit_governance_audit(tool_name, result, parsed_args, duration_ms=dur_ms, explicit_risk=explicit_risk, agent_role=agent_role)
        return result
    except Exception as exc:
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        logger.error(f"[tool_calling] Tool {tool_name} failed: {exc}")
        res = {
            "ok": False,
            "tool": tool_name,
            "duration_ms": dur_ms,
            "error": f"Unerwarteter Fehler bei Tool-Ausführung: {exc}",
        }
        record_tool_metric(tool_name, ok=False, blocked=False, duration_ms=dur_ms)
        _emit_governance_audit(tool_name, res, parsed_args, duration_ms=dur_ms, explicit_risk=explicit_risk, agent_role=agent_role)
        return res
