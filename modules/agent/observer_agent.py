# modules/agent/observer_agent.py
"""
Phoenix Observer Agent (v0.04-alpha)
Überwacht System-Telemetrie (RAM/CPU/VRAM), SQLite DB-Größenwachstum,
Rollback-Frequenzen und publiziert Telemetrie- & Anomaly-Events über den Event Bus.
"""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Any, Dict, List, Optional

import psutil
from modules.core import event_bus
from modules.logger import logger


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _data_dir() -> str:
    return os.path.join(_assistant_root(), "data")


def inspect_system_telemetry(db_path: str | None = None) -> Dict[str, Any]:
    # 1. System RAM & CPU
    cpu_percent = psutil.cpu_percent(interval=None)
    ram = psutil.virtual_memory()
    ram_percent = ram.percent
    ram_used_mb = round(ram.used / (1024 * 1024), 2)

    # 2. SQLite DB Files Telemetry
    data_folder = _data_dir()
    db_sizes = {}
    total_db_bytes = 0
    if os.path.exists(data_folder):
        for fname in os.listdir(data_folder):
            if fname.endswith(".db"):
                fpath = os.path.join(data_folder, fname)
                try:
                    sz = os.path.getsize(fpath)
                    db_sizes[fname] = round(sz / (1024 * 1024), 2)
                    total_db_bytes += sz
                except Exception:
                    pass

    total_db_mb = round(total_db_bytes / (1024 * 1024), 2)

    # 3. Rollback Count from Event Bus
    event_bus.ensure_event_schema(db_path)
    con = event_bus._connect(db_path)
    con.row_factory = sqlite3.Row
    rollback_count = 0
    try:
        row = con.execute(
            "SELECT COUNT(*) as cnt FROM system_events WHERE event_type LIKE '%rollback%';"
        ).fetchone()
        if row:
            rollback_count = int(row["cnt"] or 0)
    except Exception as exc:
        logger.warning("[observer_agent] Failed to count rollbacks | error=%s", exc)
    finally:
        con.close()

    # 4. Anomaly Detection
    anomalies = []
    if ram_percent > 90.0:
        anomalies.append("critical_ram_usage_above_90_percent")
    if total_db_mb > 500.0:
        anomalies.append("database_growth_above_500_mb")
    if rollback_count >= 5:
        anomalies.append("high_rollback_frequency_detected")

    cid = f"corr_obs_{int(time.time())}"
    etype = "observer.anomaly_detected" if anomalies else "observer.telemetry_checked"

    event_bus.publish_event(
        {
            "schema_version": "v1",
            "source_agent": "observer_agent",
            "event_type": etype,
            "correlation_id": cid,
            "payload": {
                "cpu_percent": cpu_percent,
                "ram_percent": ram_percent,
                "ram_used_mb": ram_used_mb,
                "total_db_mb": total_db_mb,
                "db_sizes_mb": db_sizes,
                "rollback_count": rollback_count,
                "anomalies_detected": anomalies,
            },
            "trust_context": {"health_status": "warning" if anomalies else "healthy"},
        },
        db_path=db_path,
    )

    logger.info("[observer_agent] Telemetry inspected | CPU=%.1f%% RAM=%.1f%% DB_MB=%.2f anomalies=%d", cpu_percent, ram_percent, total_db_mb, len(anomalies))
    return {
        "ok": True,
        "correlation_id": cid,
        "telemetry": {
            "cpu_percent": cpu_percent,
            "ram_percent": ram_percent,
            "ram_used_mb": ram_used_mb,
            "total_db_mb": total_db_mb,
            "db_sizes_mb": db_sizes,
            "rollback_count": rollback_count,
        },
        "anomalies": anomalies,
        "has_anomalies": bool(anomalies),
    }
