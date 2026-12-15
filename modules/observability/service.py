# modules/observability/service.py
"""
Phoenix Observability & Governance Service (v0.02.1-alpha)
Stellt aggregierte Telemetriedaten für Event-Timelines, Decision Viewer,
Trust History und Capability Audits bereit.
"""

import sqlite3
from typing import Any, Dict, List, Optional

from modules.core import event_bus
from modules.agent import permissions, service as agent_service
from modules.jobs import service as jobs_service
from modules.knowledge import trust_engine
from modules.memory import decision_store
from modules.notifications import service as notifications_service
from modules.scheduler import service as scheduler_service


def health() -> Dict[str, Any]:
    return {"ok": True}


def summary() -> Dict[str, Any]:
    job_health = jobs_service.health()
    queued = jobs_service.list_jobs(status="queued", limit=500)
    failed = jobs_service.list_jobs(status="failed", limit=500)
    done = jobs_service.list_jobs(status="done", limit=500)
    notifications = notifications_service.health()
    reg = agent_service.get_self_improvement_regression_summary(limit=120)
    return {
        "ok": True,
        "jobs": {
            "health": job_health,
            "queued_count": queued.get("count"),
            "failed_count": failed.get("count"),
            "done_count": done.get("count"),
        },
        "notifications": notifications,
        "self_improvement": reg,
    }


def get_event_timeline(limit: int = 50) -> Dict[str, Any]:
    # Query system_events and group by correlation_id
    event_bus.ensure_event_schema()
    con = event_bus._connect()
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT * FROM system_events
            ORDER BY created_at DESC LIMIT ?;
            """,
            (max(1, min(limit, 500)),),
        ).fetchall()
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            it = dict(r)
            cid = it.get("correlation_id") or "uncategorized"
            if cid not in grouped:
                grouped[cid] = []
            grouped[cid].append(it)
        
        timeline = []
        for cid, events in grouped.items():
            timeline.append({
                "correlation_id": cid,
                "events_count": len(events),
                "latest_event_type": events[0].get("event_type"),
                "latest_timestamp": events[0].get("timestamp"),
                "events": list(reversed(events)),
            })
        return {"ok": True, "timeline": timeline, "count": len(timeline)}
    finally:
        con.close()


def get_decision_viewer(limit: int = 50) -> Dict[str, Any]:
    decision_store.ensure_decision_schema()
    con = decision_store._connect()
    con.row_factory = sqlite3.Row
    try:
        # Get unique decision_ids
        did_rows = con.execute(
            "SELECT DISTINCT decision_id FROM decisions ORDER BY record_id DESC LIMIT ?;",
            (max(1, min(limit, 200)),),
        ).fetchall()
        
        decisions = []
        for r in did_rows:
            did = r["decision_id"]
            hist = decision_store.get_decision_history(did)
            if hist.get("ok") and hist.get("versions"):
                versions = hist["versions"]
                latest = versions[-1]
                decisions.append({
                    "decision_id": did,
                    "topic": latest.get("topic"),
                    "problem": latest.get("problem"),
                    "chosen_option": latest.get("chosen_option"),
                    "latest_phase": latest.get("phase"),
                    "latest_version": latest.get("version"),
                    "capability_used": latest.get("capability_used"),
                    "risk_score": latest.get("risk_score"),
                    "trust_snapshot": latest.get("trust_snapshot"),
                    "created_at": latest.get("created_at"),
                    "history": versions,
                })
        return {"ok": True, "decisions": decisions, "count": len(decisions)}
    finally:
        con.close()


def get_trust_history(limit: int = 50) -> Dict[str, Any]:
    trust_engine.ensure_trust_schema()
    con = trust_engine._connect()
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT * FROM trust_scores_v2 ORDER BY updated_at DESC LIMIT ?;",
            (max(1, min(limit, 200)),),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows], "count": len(rows)}
    finally:
        con.close()


def get_recent_logs(level: str | None = "ERROR", limit: int = 8) -> Dict[str, Any]:
    """
    Liest die jüngsten Log-Einträge aus dem Phoenix logs/-Verzeichnis.
    Gibt sowohl 'entries' (für deterministic_dispatcher) als auch 'logs' zurück.
    """
    import os
    import re
    from pathlib import Path

    root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    logs_dir = os.path.join(root_dir, "logs")
    max_items = max(1, min(int(limit or 8), 100))
    level_filter = str(level).strip().upper() if level else None

    if not os.path.isdir(logs_dir):
        return {"ok": True, "entries": [], "logs": [], "count": 0, "source": logs_dir}

    log_files = sorted(
        (Path(logs_dir) / f for f in os.listdir(logs_dir) if f.lower().endswith(".log")),
        key=lambda p: p.stat().st_mtime if p.exists() else 0,
        reverse=True,
    )

    ts_pattern = re.compile(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})")
    lvl_pattern = re.compile(r"\b(CRITICAL|ERROR|WARNING|WARN|INFO|DEBUG)\b", re.IGNORECASE)

    entries: list[dict[str, Any]] = []
    scanned_files = 0
    for fp in log_files[:6]:
        scanned_files += 1
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()[-400:]
        except Exception:
            continue

        for raw in reversed(lines):
            line = raw.strip()
            if not line:
                continue
            m_lvl = lvl_pattern.search(line)
            detected_level = m_lvl.group(1).upper() if m_lvl else ""
            if detected_level == "WARN":
                detected_level = "WARNING"

            if level_filter and detected_level != level_filter:
                continue

            m_ts = ts_pattern.search(line)
            ts_str = m_ts.group(1) if m_ts else ""
            entries.append({
                "timestamp": ts_str,
                "level": detected_level or "INFO",
                "module": fp.stem,
                "message": line[:300],
                "source_file": fp.name,
            })
            if len(entries) >= max_items:
                break
        if len(entries) >= max_items:
            break

    return {
        "ok": True,
        "entries": entries,
        "logs": entries,
        "count": len(entries),
        "source": f"{scanned_files} log files in {logs_dir}",
    }


def get_capability_audits(limit: int = 50) -> Dict[str, Any]:
    event_bus.ensure_event_schema()
    con = event_bus._connect()
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT * FROM system_events
            WHERE event_type IN ('capability.checked', 'capability.denied')
            ORDER BY created_at DESC LIMIT ?;
            """,
            (max(1, min(limit, 200)),),
        ).fetchall()
        items = []
        for r in rows:
            it = dict(r)
            if isinstance(it.get("payload"), str):
                try:
                    it["payload"] = json.loads(it["payload"])
                except Exception:
                    pass
            items.append(it)
        return {"ok": True, "audits": items, "count": len(items)}
    finally:
        con.close()
