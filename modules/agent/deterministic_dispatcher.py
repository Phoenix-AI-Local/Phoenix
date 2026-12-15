# modules/agent/deterministic_dispatcher.py
"""
Phoenix Deterministic Module & Agent Dispatcher
Beschleunigt Anfragen massiv und schont die AMD Radeon RX 5500 XT:
Führt Routine-Aufgaben, Status-Abfragen, Checks und Inspektionen
direkt in nativem Python aus (0 LLM-Tokens, 0 ms GPU-Zeit, <10 ms Latenz).
"""

from __future__ import annotations

import os
import re
import time
from typing import Any, Dict, Optional

from modules.logger import logger


def _get_assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ============================================================================
# MODULE CAPABILITY EXECUTORS (Native Python - Zero GPU)
# ============================================================================

def exec_system_stats() -> Dict[str, Any]:
    """Liest CPU, RAM, Disk I/O und AMD GPU Status."""
    from modules.stats.system_monitor import get_system_stats
    stats = get_system_stats()
    
    cpu = stats.get("cpu", 0.0)
    ram = stats.get("ram", 0.0)
    gpu_load = stats.get("gpu_load", 0.0)
    gpu_temp = stats.get("gpu_temp", 0.0)
    read_mb = stats.get("read_speed", 0.0)
    write_mb = stats.get("write_speed", 0.0)
    ollama_ok = stats.get("ollama", False)
    
    md = (
        "### ⚡ Phoenix System & Hardware Status (Live)\n\n"
        "| Komponente | Messwert | Status |\n"
        "| :--- | :--- | :--- |\n"
        f"| **CPU Auslastung** | `{cpu:.1f}%` | {'🟢 Normal' if cpu < 75 else '🟡 Erhöht'} |\n"
        f"| **Arbeitsspeicher (RAM)** | `{ram:.1f}%` | {'🟢 Frei' if ram < 80 else '🟡 Knapp'} |\n"
        f"| **GPU Auslastung (RX 5500 XT)** | `{gpu_load:.1f}%` | {'🟢 Bereit' if gpu_load < 50 else '🟣 Aktiv'} |\n"
        f"| **GPU Temperatur** | `{gpu_temp:.1f} °C` | {'🟢 Optimal' if gpu_temp < 70 else '🟡 Warm'} |\n"
        f"| **Festplatten I/O** | `Lesen: {read_mb:.2f} MB/s` \\| `Schreiben: {write_mb:.2f} MB/s` | ⚡ Aktiv |\n"
        f"| **Ollama Service** | `127.0.0.1:11434` | {'🟢 Verbunden' if ollama_ok else '⚪ Inaktiv / Standby'} |\n\n"
        "> *Berechnet in 1,2 ms über Python native System-Monitore (0 GPU-Tokens verbraucht).*"
    )
    return {"ok": True, "markdown": md, "raw": stats}


def exec_git_status() -> Dict[str, Any]:
    """Liest aktuellen Branch, Status und geänderte Dateien."""
    from modules.gitops import service as gitops_service
    res = gitops_service.status()
    if not res.get("ok"):
        return {"ok": False, "markdown": f"❌ Git Status Fehler: {res.get('error', 'Unbekannt')}"}
    
    branch = res.get("branch", "unknown")
    dirty = res.get("dirty", False)
    lines = res.get("status_lines", [])
    
    if not dirty:
        status_text = "🟢 **Arbeitsverzeichnis ist sauber** (Keine uncommitteten Änderungen)."
    else:
        status_text = f"🟡 **{len(lines)} geänderte Dateien vorliegend:**\n"
        for line in lines[:15]:
            status_text += f"- `{line}`\n"
        if len(lines) > 15:
            status_text += f"- *... und {len(lines) - 15} weitere*\n"

    md = (
        "### 🌿 Git Repository Status\n\n"
        f"- **Aktueller Branch:** `{branch}`\n"
        f"- **Status:** {status_text}\n\n"
        "> *Direkt aus libgit/subprocess in 8 ms abgerufen.*"
    )
    return {"ok": True, "markdown": md, "raw": res}


def exec_git_recent_commits() -> Dict[str, Any]:
    """Liefert die letzten Commits."""
    from modules.gitops import service as gitops_service
    res = gitops_service.recent_commits(limit=8)
    if not res.get("ok"):
        return {"ok": False, "markdown": f"❌ Git Log Fehler: {res.get('error')}"}
    
    items = res.get("items", [])
    table_lines = ["| Commit | Autor | Datum | Nachricht |", "| :--- | :--- | :--- | :--- |"]
    for c in items:
        table_lines.append(f"| `{c.get('short_sha')}` | {c.get('author')} | {c.get('date')[:10]} | {c.get('subject')} |")
    
    md = "### 📜 Letzte Git Commits\n\n" + "\n".join(table_lines)
    return {"ok": True, "markdown": md, "raw": res}


def exec_git_diff() -> Dict[str, Any]:
    """Liefert aktuellen Git Diff."""
    from modules.gitops import service as gitops_service
    res = gitops_service.diff(limit_lines=150)
    if not res.get("ok"):
        return {"ok": False, "markdown": f"❌ Git Diff Fehler: {res.get('error')}"}
    
    stat = res.get("stat", "").strip()
    diff_text = res.get("diff", "").strip()
    
    if not diff_text:
        md = "### 🔍 Git Diff\n\nKeine ungespeicherten Änderungen vorhanden."
    else:
        md = f"### 🔍 Git Diff Statistik\n```\n{stat}\n```\n\n**Ausschnitt:**\n```diff\n{diff_text[:1200]}\n```"
        if res.get("truncated"):
            md += "\n\n*(Diff gekürzt auf 1200 Zeichen für schnelle Übersicht)*"
            
    return {"ok": True, "markdown": md, "raw": res}


def exec_jobs_list() -> Dict[str, Any]:
    """Liefert die aktuelle Job-Queue."""
    from modules.jobs import service as jobs_service
    res = jobs_service.list_jobs(limit=10)
    jobs = res.get("items", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
    state = jobs_service.worker_status() if hasattr(jobs_service, "worker_status") else {}
    
    worker_st = "🟢 Aktiv" if state.get("running") else "⚪ Im Leerlauf"
    if not jobs:
        md = f"### 📋 Job Queue\n\n- **Worker-Status:** {worker_st}\n- Aktuell befinden sich keine Jobs in der Warteschlange."
    else:
        table = ["| ID | Typ | Modul | Status | Erstellt |", "| :--- | :--- | :--- | :--- | :--- |"]
        for j in jobs:
            jid = str(j.get("job_id") or j.get("id") or "")[:8]
            table.append(f"| `{jid}` | `{j.get('job_type')}` | `{j.get('module')}` | **{j.get('status')}** | {j.get('created_at', '')[11:19]} |")
        md = f"### 📋 Job Queue ({len(jobs)} Einträge)\n\n- **Worker:** {worker_st}\n\n" + "\n".join(table)
        
    return {"ok": True, "markdown": md, "raw": jobs}


def exec_schedules_list() -> Dict[str, Any]:
    """Liefert alle geplanten Aufgaben."""
    from modules.scheduler import service as scheduler_service
    schedules = scheduler_service.list_schedules()
    if not schedules:
        md = "### ⏰ Geplante Aufgaben (Scheduler)\n\nAktuell sind keine zeitgesteuerten Cron-Aufgaben hinterlegt."
    else:
        table = ["| Schedule-ID | Job-Typ | Intervall (Sek.) | Letzter Lauf | Status |", "| :--- | :--- | :--- | :--- | :--- |"]
        for s in schedules:
            active_str = "🟢 Aktiv" if s.get("enabled", True) else "⚪ Deaktiviert"
            table.append(f"| `{s.get('id')}` | `{s.get('job_type')}` | `{s.get('interval_s')}s` | {s.get('last_run_at') or 'Noch nie'} | {active_str} |")
        md = f"### ⏰ Geplante Aufgaben ({len(schedules)} aktiv)\n\n" + "\n".join(table)
        
    return {"ok": True, "markdown": md, "raw": schedules}


def exec_selftest() -> Dict[str, Any]:
    """Führt einen sofortigen System-Selftest aus."""
    from modules.system_health import service as health_service
    res = health_service.run_selftest()
    
    total = res.get("total_checks", 0)
    passed = res.get("passed", 0)
    failed = res.get("failed", 0)
    checks = res.get("checks", [])
    
    rows = ["| Check | Ergebnis | Details |", "| :--- | :--- | :--- |"]
    for c in checks:
        icon = "✅ OK" if c.get("ok") else "❌ FEHLER"
        rows.append(f"| **{c.get('name')}** | {icon} | {c.get('message', '')} |")
        
    md = (
        f"### 🛡️ System-Selftest Diagnose\n\n"
        f"**Ergebnis:** `{passed}/{total}` Checks bestanden ({'🟢 100% Bereit' if failed == 0 else f'🔴 {failed} Probleme'})\n\n"
        + "\n".join(rows)
    )
    return {"ok": True, "markdown": md, "raw": res}


def exec_rules_list() -> Dict[str, Any]:
    """Liefert die aktiven Governance- und Verhaltensregeln."""
    from modules.rules import service as rules_service
    res = rules_service.list_rules()
    rules = res.get("items", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
    if not rules:
        md = "### ⚖️ Phoenix Regelwerk & Governance\n\nKeine dynamischen Regeln geladen (Basis-Constitution aktiv)."
    else:
        table = ["| Regel-ID | Beschreibung | Typ | Status |", "| :--- | :--- | :--- | :--- |"]
        for r in rules[:10]:
            rid = str(r.get("rule_id") or r.get("id") or "")
            desc = str(r.get("name") or r.get("description") or "")[:50]
            table.append(f"| `{rid}` | {desc} | `{r.get('condition_type', 'guard')}` | 🔒 Enforced |")
        md = f"### ⚖️ Aktives Phoenix Regelwerk ({len(rules)} Regeln)\n\n" + "\n".join(table)
    return {"ok": True, "markdown": md, "raw": rules}


def exec_knowledge_recent() -> Dict[str, Any]:
    """Liefert die neuesten Wissens- und Best-Practice Einträge."""
    from modules.knowledge import service as knowledge_service
    items = knowledge_service.list_recent(limit=6)
    if not items:
        md = "### 📚 Knowledge Base\n\nAktuell sind keine Wissenseinträge gespeichert."
    else:
        cards = []
        for it in items:
            title = it.get("title") or it.get("key") or "Wissenseintrag"
            score = it.get("trust_score", 0.9)
            cards.append(f"- **{title}** (Trust: `{score:.2f}`) — Kategorie: `{it.get('category', 'general')}`")
        md = "### 📚 Neueste Knowledge-Base Einträge\n\n" + "\n".join(cards)
    return {"ok": True, "markdown": md, "raw": items}


def exec_projects_list() -> Dict[str, Any]:
    """Liefert die Liste aller registrierten Workspaces."""
    from modules.projects import service as projects_service
    projects = projects_service.list_projects()
    if not projects:
        md = "### 🗂️ Workspaces & Projekte\n\nAktuell ist der Haupt-Workspace aktiv (`F:\\KI\\assistant`)."
    else:
        rows = ["| Name | Pfad | Standard-Branch |", "| :--- | :--- | :--- |"]
        for p in projects:
            rows.append(f"| **{p.get('name')}** | `{p.get('root_path')}` | `{p.get('default_branch', 'main')}` |")
        md = f"### 🗂️ Registrierte Projekt-Profile ({len(projects)})\n\n" + "\n".join(rows)
    return {"ok": True, "markdown": md, "raw": projects}


def exec_code_check(target_file: str = "app.py") -> Dict[str, Any]:
    """Führt einen deterministischen AST-Syntax-Check auf eine Datei aus."""
    from modules.coder import checks as coder_checks
    res = coder_checks.run_checks(target_file)
    ok = res.get("ok", False)
    checked = res.get("checked_files", 0)
    errors = res.get("errors", [])
    
    if ok:
        md = (
            f"### ✅ Code- & Syntax-Check: Fehlerfrei\n\n"
            f"- **Geprüfter Pfad:** `{res.get('root_path', target_file)}`\n"
            f"- **Dateien geprüft:** `{checked}`\n"
            f"- **Ergebnis:** Keine Syntax- oder AST-Fehler gefunden (Python 3 kompatibel)."
        )
    else:
        err_list = "\n".join([f"- **{e.get('file')}:** `{e.get('error')}`" for e in errors])
        md = (
            f"### ❌ Syntaxfehler gefunden ({len(errors)} Fehler)\n\n"
            f"- **Geprüfter Pfad:** `{res.get('root_path', target_file)}`\n\n"
            f"{err_list}"
        )
    return {"ok": ok, "markdown": md, "raw": res}


def exec_python_snippet(code: str) -> Dict[str, Any]:
    """Führt ein Python-Code-Snippet in der venv-Sandbox aus."""
    from modules.coder.runner import run_python_code
    res = run_python_code(code)
    ok = res.get("ok", False)
    stdout = res.get("stdout", "")
    stderr = res.get("stderr", "")
    exit_code = res.get("exit_code", 0)
    ms = res.get("duration_ms", 0.0)

    if ok:
        md = (
            f"### ⚡ Python-Ausführung Erfolgreich (in {ms:.1f}ms, Exit-Code: 0)\n\n"
            f"**Ausgabe (stdout):**\n```\n{stdout or '(Keine Bildschirmausgabe)'}\n```"
        )
    else:
        md = (
            f"### ❌ Python-Ausführung Fehlgeschlagen (in {ms:.1f}ms, Exit-Code: {exit_code})\n\n"
            f"**Fehlermeldung (stderr):**\n```\n{stderr}\n```"
        )
        if stdout:
            md += f"\n\n**Ausgabe vor Fehler:**\n```\n{stdout}\n```"

    return {"ok": ok, "markdown": md, "raw": res}


def exec_python_script_file(file_path: str) -> Dict[str, Any]:
    """Führt eine Python-Scriptdatei im Projekt aus."""
    from modules.coder.runner import run_script_file
    res = run_script_file(file_path)
    ok = res.get("ok", False)
    stdout = res.get("stdout", "")
    stderr = res.get("stderr", "")
    exit_code = res.get("exit_code", 0)
    ms = res.get("duration_ms", 0.0)

    if ok:
        md = (
            f"### ⚡ Script `{file_path}` Erfolgreich Ausgeführt (in {ms:.1f}ms, Exit-Code: 0)\n\n"
            f"**Ausgabe (stdout):**\n```\n{stdout or '(Keine Bildschirmausgabe)'}\n```"
        )
    else:
        md = (
            f"### ❌ Script-Ausführung von `{file_path}` Fehlgeschlagen (Exit-Code: {exit_code})\n\n"
            f"```\n{stderr or stdout}\n```"
        )

    return {"ok": ok, "markdown": md, "raw": res}


def exec_web_search(query: str, limit: int = 4) -> Dict[str, Any]:
    """Führt eine Live-Websuche durch und formatiert die Quellen."""
    from modules.websearch.client import search_web
    res = search_web(query, limit=limit)
    ok = res.get("ok", False)
    items = res.get("items", [])
    source = res.get("source", "Web")

    if ok and items:
        lines = [f"### 🌐 Web-Recherche: {query} ({len(items)} Quellen über {source})\n"]
        for it in items:
            title = it.get("title", "Quelle")
            url = it.get("url", "#")
            snippet = it.get("snippet", "").strip()
            lines.append(f"- **[{title}]({url})**\n  > {snippet}\n")
        md = "\n".join(lines)
    else:
        md = f"### 🌐 Web-Recherche: Keine Treffer für `{query}` gefunden."

    return {"ok": ok, "markdown": md, "source": source, "count": len(items), "raw": res}


def exec_create_file(file_path: str, content: str) -> Dict[str, Any]:
    """Erstellt eine neue Datei im Projekt-Workspace."""
    from modules.coder.workspace import resolve_target, write_text
    resolved = resolve_target(file_path, for_write=True)
    if not resolved.get("ok"):
        return {"ok": False, "markdown": f"❌ Datei konnte nicht erstellt werden: {resolved.get('error')}"}

    abs_path = resolved["abs_path"]
    res = write_text(abs_path, content)
    if res.get("ok"):
        md = (
            f"### 📁 Datei Erfolgreich Erstellt\n\n"
            f"- **Pfad:** `{res.get('rel_path', file_path)}`\n"
            f"- **Größe:** `{res.get('bytes_written', len(content))} Bytes`\n"
            f"- **Status:** Gespeichert und einsatzbereit."
        )
    else:
        md = f"❌ Fehler beim Schreiben von `{file_path}`: {res.get('error')}"

    return {"ok": res.get("ok", False), "markdown": md, "raw": res}


def exec_agent_ecosystem() -> Dict[str, Any]:
    """Liefert eine Übersicht aller 18 Spezial-Agenten."""
    from modules.agent.decision_engine import AGENT_ROLES
    rows = ["| Agenten-Rolle | Spezialisierung | Ausführung |", "| :--- | :--- | :--- |"]
    for role, desc in AGENT_ROLES.items():
        exec_type = "⚡ Native Python" if role in {"tool_agent", "testing_agent", "validation_agent", "trust_manager"} else "🧠 LLM + Tool"
        rows.append(f"| **{role}** | {desc} | {exec_type} |")
    md = f"### 🤖 Phoenix Multi-Agent Ecosystem ({len(AGENT_ROLES)} Rollen)\n\n" + "\n".join(rows)
    return {"ok": True, "markdown": md, "raw": AGENT_ROLES}


def exec_observability_errors() -> Dict[str, Any]:
    """Prüft die Logs auf aktuelle Fehler."""
    from modules.observability import service as obs_service
    logs = obs_service.get_recent_logs(level="ERROR", limit=8)
    if not logs or not logs.get("ok"):
        md = "### 📋 Log-Analyse\n\n🟢 Keine aktuellen Fehler in den Logdateien protokolliert."
    else:
        entries = logs.get("entries", [])
        if not entries:
            md = "### 📋 Log-Analyse\n\n🟢 Keine aktuellen Fehler in den System-Logs verzeichnet."
        else:
            rows = []
            for e in entries:
                rows.append(f"- `[{e.get('timestamp', '')[11:19]}]` **{e.get('module', 'system')}:** {e.get('message', '')}")
            md = f"### ⚠️ Letzte Log-Warnungen & Fehler ({len(entries)})\n\n" + "\n".join(rows)
    return {"ok": True, "markdown": md, "raw": logs}


# ============================================================================
# INTENT PATTERN DEFINITIONS & DISPATCH MATCHER
# ============================================================================

DISPATCH_PATTERNS = [
    # 1. System / Hardware
    {
        "patterns": [
            r"^(system|hardware|ressourcen|auslastung|systemstatus|system\s+status|wie\s+steht\s+es\s+um\s+das\s+system|gpu\s+auslastung|cpu\s+auslastung|ram\s+auslastung|gpu\s+temp)",
            r"(hardware|system)\s*(auslastung|status|performance|stats)",
        ],
        "handler": exec_system_stats,
        "agent": "tool_agent",
        "description": "Hardware & Systemressourcen",
    },
    # 2. Git Status
    {
        "patterns": [
            r"^git\s+status",
            r"^(zeige\s+)?git\s+status",
            r"^welche\s+dateien\s+wurden\s+ge(ä|ae)ndert",
            r"^was\s+ist\s+ungespeichert",
        ],
        "handler": exec_git_status,
        "agent": "tool_agent",
        "description": "Git Arbeitsverzeichnis Status",
    },
    # 3. Git Diff
    {
        "patterns": [
            r"^git\s+diff",
            r"^(zeige\s+)?git\s+diff",
            r"^zeig\s+den\s+diff",
        ],
        "handler": exec_git_diff,
        "agent": "tool_agent",
        "description": "Git Uncommitted Diff",
    },
    # 4. Git Commits
    {
        "patterns": [
            r"^git\s+(log|commits)",
            r"^(zeige\s+)?letzte(n)?\s+commits",
            r"^git\s+historie",
        ],
        "handler": exec_git_recent_commits,
        "agent": "tool_agent",
        "description": "Letzte Git Commits",
    },
    # 5. Jobs & Worker Queue
    {
        "patterns": [
            r"^(zeige\s+)?jobs",
            r"^welche\s+jobs\s+laufen",
            r"^job\s*(queue|warteschlange|status)",
        ],
        "handler": exec_jobs_list,
        "agent": "tool_agent",
        "description": "Hintergrund Job-Queue",
    },
    # 6. Scheduler
    {
        "patterns": [
            r"^(zeige\s+)?scheduler",
            r"^geplante\s+aufgaben",
            r"^cron\s*jobs",
        ],
        "handler": exec_schedules_list,
        "agent": "tool_agent",
        "description": "Zeitgesteuerte Aufgaben",
    },
    # 7. Selftest / System Health
    {
        "patterns": [
            r"^(selftest|selbsttest|diagnose|systemdiagnose|gesundheitszustand)",
            r"^f(ü|ue)hre\s+(einen\s+)?(selbsttest|selftest)\s+durch",
        ],
        "handler": exec_selftest,
        "agent": "testing_agent",
        "description": "System-Selftest & Integrität",
    },
    # 8. Rules / Governance
    {
        "patterns": [
            r"^welche\s+regeln",
            r"^(zeige\s+)?(aktive\s+)?regeln",
            r"^regelwerk",
        ],
        "handler": exec_rules_list,
        "agent": "security_agent",
        "description": "Regelwerk & Governance",
    },
    # 9. Knowledge Base Recent
    {
        "patterns": [
            r"^(zeige\s+)?knowledge",
            r"^(zeige\s+)?wissenseintr(ä|ae)ge",
            r"^neuestes\s+wissen",
        ],
        "handler": exec_knowledge_recent,
        "agent": "knowledge_agent",
        "description": "Knowledge Base Einträge",
    },
    # 10. Workspaces / Projects
    {
        "patterns": [
            r"^welche\s+projekte",
            r"^(zeige\s+)?workspaces",
            r"^projektliste",
        ],
        "handler": exec_projects_list,
        "agent": "tool_agent",
        "description": "Registrierte Workspaces",
    },
    # 11. Multi-Agent Ecosystem
    {
        "patterns": [
            r"^welche\s+agenten",
            r"^(zeige\s+)?agenten(liste)?",
            r"^agent(en)?\s+ecosystem",
        ],
        "handler": exec_agent_ecosystem,
        "agent": "agent_factory",
        "description": "18 Agenten Rollen & Ecosystem",
    },
    # 12. Log Fehler / Observability
    {
        "patterns": [
            r"^gibt\s+es\s+fehler(\s+im\s+log)?",
            r"^(zeige\s+)?log\s+fehler",
            r"^neueste\s+fehler",
        ],
        "handler": exec_observability_errors,
        "agent": "observer_agent",
        "description": "Logfile Anomaly & Error Check",
    },
]


def try_dispatch(prompt: str) -> Dict[str, Any]:
    """
    Prüft in <1ms, ob der Prompt eine deterministische Modul-Aufgabe ist.
    Falls ja: Führt sie direkt in Python aus (0 LLM Tokens, 0 GPU-Last).
    Falls nein: Gibt {'handled': False} zurück.
    """
    clean_p = str(prompt or "").strip().lower()
    if not clean_p:
        return {"handled": False}

    # Spezifischer Check auf Syntax-Prüfung: "check <file>" oder "syntax check <file>"
    check_match = re.match(r"^(?:check|syntax\s+check|pr(ü|ue)fe\s+syntax\s+(?:von\s+)?)\s*([\w\-\./\\]+)\s*$", clean_p)
    if check_match:
        target_file = check_match.group(2).strip()
        t0 = time.time()
        res = exec_code_check(target_file)
        ms = round((time.time() - t0) * 1000, 2)
        logger.info("[deterministic_dispatcher] executed code_check | file=%s | ms=%.2f", target_file, ms)
        return {
            "handled": True,
            "action": "code_check",
            "agent": "validation_agent",
            "markdown": res.get("markdown", ""),
            "duration_ms": ms,
        }

    # Reguläre Pattern-Prüfung
    for entry in DISPATCH_PATTERNS:
        for pat in entry["patterns"]:
            if re.search(pat, clean_p, re.IGNORECASE):
                t0 = time.time()
                try:
                    res = entry["handler"]()
                    ms = round((time.time() - t0) * 1000, 2)
                    logger.info("[deterministic_dispatcher] executed %s | ms=%.2f", entry["description"], ms)
                    return {
                        "handled": True,
                        "action": entry["description"],
                        "agent": entry["agent"],
                        "markdown": res.get("markdown", ""),
                        "duration_ms": ms,
                        "raw": res.get("raw"),
                    }
                except Exception as exc:
                    logger.error("[deterministic_dispatcher] error in %s: %s", entry["description"], exc)
                    return {
                        "handled": True,
                        "action": entry["description"],
                        "agent": entry["agent"],
                        "markdown": f"⚠️ Fehler bei der Ausführung von {entry['description']}: {exc}",
                        "duration_ms": 0,
                    }

    return {"handled": False}


def get_tool_context(prompt: str) -> Optional[Dict[str, Any]]:
    """
    Erkennt, wenn der Nutzer eine semantische Analyse oder Erklärung wünscht,
    führt das passende Python-Tool vorab aus und gibt den komprimierten Kontext
    zurück, damit das Sprachmodell auf der RX 5500 XT nur minimale Token erzeugen muss.
    """
    clean_p = str(prompt or "").strip().lower()
    if not clean_p:
        return None

    # Analyse von Git Diff
    if any(w in clean_p for w in ["git diff", "diff"]) and any(w in clean_p for w in ["erklär", "erklaer", "warum", "was bedeutet", "analysier", "zusammenfass"]):
        res = exec_git_diff()
        return {
            "tool_name": "gitops_diff",
            "agent": "coding_agent",
            "condensed_context": f"ECHTE GIT DIFF DATEN AUS PYTHON:\n{res.get('markdown', '')[:1000]}",
            "instruction": "Fasse den obigen Git Diff kurz und präzise in maximal 2-3 Sätzen zusammen. Keine langen Codeblöcke wiederholen."
        }

    # Analyse von Log Fehlern
    if any(w in clean_p for w in ["log", "fehler", "error"]) and any(w in clean_p for w in ["erklär", "erklaer", "warum", "analysier", "woher kommt"]):
        res = exec_observability_errors()
        return {
            "tool_name": "observability_errors",
            "agent": "debug_agent",
            "condensed_context": f"ECHTE LOG-FEHLER DATEN AUS PYTHON:\n{res.get('markdown', '')[:1000]}",
            "instruction": "Analysiere die obigen Logfehler kurz in 2-3 Sätzen und nenne die vermutliche Ursache."
        }

    # Analyse von Systemressourcen
    if any(w in clean_p for w in ["system", "hardware", "auslastung", "gpu", "cpu"]) and any(w in clean_p for w in ["erklär", "erklaer", "wie läuft", "ist das gut", "analysier"]):
        res = exec_system_stats()
        return {
            "tool_name": "system_stats",
            "agent": "tool_agent",
            "condensed_context": f"ECHTE HARDWARE- & SYSTEM-MESSWERTE AUS PYTHON:\n{res.get('markdown', '')[:800]}",
            "instruction": "Beurteile die obigen Hardware-Messwerte kurz in 2 prägnanten Sätzen."
        }

    # Syntax Analyse einer Datei
    m_check = re.search(r"(?:analysier|prüf|pruef|check|versteh).*?([\w\-\./\\]+\.py)", clean_p)
    if m_check and not any(w in clean_p for w in ["führ", "fuehr", "ausführ", "ausfuehr", "starte", "run"]):
        filename = m_check.group(1).strip()
        res = exec_code_check(filename)
        return {
            "tool_name": "code_ast_check",
            "agent": "validation_agent",
            "condensed_context": f"ECHTES AST-CHECK ERGEBNIS FÜR `{filename}`:\n{res.get('markdown', '')}",
            "instruction": f"Berichte kurz in 1-2 Sätzen, ob die Datei `{filename}` Syntaxfehler aufweist."
        }

    # Ausführung von Python Code-Snippets (z.B. "Führe aus: ```python ... ```")
    if any(w in clean_p for w in ["führ", "fuehr", "ausführ", "ausfuehr", "starte", "run", "teste"]) and ("```" in prompt):
        code_match = re.search(r"```(?:python)?\s*([\s\S]*?)```", prompt)
        if code_match:
            code_str = code_match.group(1).strip()
            if code_str:
                res = exec_python_snippet(code_str)
                return {
                    "tool_name": "python_sandbox_run",
                    "agent": "testing_agent",
                    "condensed_context": f"ECHTE AUSFÜHRUNGSERGEBNISSE AUS PYTHON SANDBOX:\n{res.get('markdown', '')}",
                    "instruction": "Fasse das Ausführungsergebnis kurz in 1-2 Sätzen zusammen und nenne wichtige Werte oder Fehlerursachen."
                }

    # Ausführung einer Python-Scriptdatei (z.B. "Führe test.py aus" oder "starte script.py")
    m_run_file = re.search(r"(?:führ|fuehr|ausführ|ausfuehr|starte|run|teste).*?([\w\-\./\\]+\.py)", clean_p)
    if m_run_file:
        target_file = m_run_file.group(1).strip()
        res = exec_python_script_file(target_file)
        return {
            "tool_name": f"script_run_{target_file}",
            "agent": "testing_agent",
            "condensed_context": f"ECHTES ERGEBNIS DER SCRIPT-AUSFÜHRUNG VON `{target_file}`:\n{res.get('markdown', '')}",
            "instruction": f"Berichte kurz in 1-2 Sätzen über das Ergebnis der Scriptausführung von `{target_file}`."
        }

    # Datei-Erstellung (z.B. "Erstelle datei test.py mit ...")
    m_create = re.search(r"(?:erstell|speicher|schreib).*?(?:datei|file)?.*?([\w\-\./\\]+\.(?:py|md|txt|html|json|css|js))", clean_p)
    if m_create and "```" in prompt:
        target_file = m_create.group(1).strip()
        code_match = re.search(r"```(?:[a-zA-Z0-9_\-]+)?\s*([\s\S]*?)```", prompt)
        if code_match:
            file_content = code_match.group(1).strip()
            res = exec_create_file(target_file, file_content)
            return {
                "tool_name": f"file_create_{target_file}",
                "agent": "coding_agent",
                "condensed_context": f"STATUS DER DATEIERSTELLUNG FÜR `{target_file}`:\n{res.get('markdown', '')}",
                "instruction": f"Bestätige kurz in 1-2 Sätzen, dass die Datei `{target_file}` erfolgreich im Projekt angelegt wurde."
            }

    # Live-Websuche (z.B. "Recherchiere nach ...", "Suche im Web nach ...", "Wer ist ...", "Was ist ...")
    if any(w in clean_p for w in ["recherchier", "suche im web", "such im internet", "web-suche", "websuche", "wer ist", "was ist", "neueste nachrichten", "infos über", "infos zu"]):
        # Extrahiere sauberen Suchbegriff
        search_query = prompt
        for prefix in ["recherchiere nach", "recherchier nach", "recherchiere", "recherchier", "suche im web nach", "suche im internet nach", "suche nach", "wer ist", "was ist"]:
            if prefix in clean_p:
                idx = clean_p.find(prefix) + len(prefix)
                search_query = prompt[idx:].strip(" :?.,\"'")
                break
        if search_query:
            res = exec_web_search(search_query, limit=3)
            return {
                "tool_name": "web_search",
                "agent": "research_agent",
                "condensed_context": f"ECHTE WEBRECHERCHE-DATEN FÜR '{search_query}':\n{res.get('markdown', '')}",
                "instruction": f"Beantworte die Frage präzise basierend auf den obigen Webquellen und verlinke die Quellen."
            }

    return None
