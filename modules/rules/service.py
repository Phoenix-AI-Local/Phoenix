import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from modules.jobs import service as jobs_service
from modules.notifications import service as notifications_service
from modules.scheduler import service as scheduler_service

SUPPORTED_CONDITIONS = {
    "job_failed": "Trigger, wenn mindestens N fehlgeschlagene Jobs existieren.",
    "job_failed_by_module": "Trigger, wenn mindestens N fehlgeschlagene Jobs eines bestimmten Moduls existieren.",
    "job_failed_by_type": "Trigger, wenn mindestens N fehlgeschlagene Jobs eines bestimmten job_type existieren.",
    "job_backlog_gt": "Trigger, wenn mehr als N Jobs in queued stehen.",
    "notification_open_gt": "Trigger, wenn mehr als N offene Notifications existieren.",
    "scheduler_stopped": "Trigger, wenn der Scheduler-Loop nicht läuft.",
    "scheduler_backpressure": "Trigger, wenn Scheduler-Backpressure aktiv ist.",
}

SUPPORTED_ACTIONS = {
    "create_notification": "Erzeugt eine Notification mit Dedupe und Cooldown-Unterstützung.",
}


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _json_text(value: Any, fallback: str = "{}") -> str:
    try:
        return json.dumps(value if value is not None else json.loads(fallback), ensure_ascii=False)
    except Exception:
        return fallback


def init_db() -> None:
    os.makedirs(os.path.join(_assistant_root(), "data"), exist_ok=True)
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS rules (
                rule_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                condition_type TEXT NOT NULL,
                condition_config TEXT NOT NULL DEFAULT '{}',
                action_type TEXT NOT NULL,
                action_config TEXT NOT NULL DEFAULT '{}',
                last_triggered_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        con.commit()
    finally:
        con.close()


def health() -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    try:
        count = int((con.execute("SELECT COUNT(*) FROM rules;").fetchone() or [0])[0] or 0)
        return {
            "ok": True,
            "rows": count,
            "supported_conditions": SUPPORTED_CONDITIONS,
            "supported_actions": SUPPORTED_ACTIONS,
        }
    finally:
        con.close()


def create_rule(*, name: str, condition_type: str, action_type: str, condition_config: Optional[Dict[str, Any]] = None, action_config: Optional[Dict[str, Any]] = None, enabled: bool = True) -> Dict[str, Any]:
    init_db()
    rule_id = str(uuid.uuid4())
    now = _utc_now()
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            INSERT INTO rules(rule_id, name, enabled, condition_type, condition_config, action_type, action_config, last_triggered_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?);
            """,
            (rule_id, str(name or "").strip(), 1 if enabled else 0, str(condition_type or "").strip(), _json_text(condition_config or {}, "{}"), str(action_type or "").strip(), _json_text(action_config or {}, "{}"), now, now),
        )
        con.commit()
    finally:
        con.close()
    return get_rule(rule_id)


def get_rule(rule_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM rules WHERE rule_id = ? LIMIT 1;", (str(rule_id or "").strip(),)).fetchone()
        if not row:
            return {"ok": False, "error": "rule not found"}
        item = dict(row)
        for key in ("condition_config", "action_config"):
            try:
                item[key] = json.loads(item.get(key) or "{}")
            except Exception:
                item[key] = {}
        item["enabled"] = bool(item.get("enabled"))
        return {"ok": True, "rule": item}
    finally:
        con.close()


def list_rules(limit: int = 100) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 100), 500))
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM rules ORDER BY created_at DESC LIMIT ?;", (lim,)).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            for key in ("condition_config", "action_config"):
                try:
                    item[key] = json.loads(item.get(key) or "{}")
                except Exception:
                    item[key] = {}
            item["enabled"] = bool(item.get("enabled"))
            items.append(item)
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def set_rule_enabled(rule_id: str, enabled: bool) -> Dict[str, Any]:
    init_db()
    rid = str(rule_id or "").strip()
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute(
            "UPDATE rules SET enabled = ?, updated_at = ? WHERE rule_id = ?;",
            (1 if enabled else 0, _utc_now(), rid),
        )
        con.commit()
        if not (cur.rowcount or 0):
            return {"ok": False, "error": "rule not found"}
    finally:
        con.close()
    return get_rule(rid)


def delete_rule(rule_id: str) -> Dict[str, Any]:
    init_db()
    rid = str(rule_id or "").strip()
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute("DELETE FROM rules WHERE rule_id = ?;", (rid,))
        con.commit()
        return {"ok": bool(cur.rowcount or 0), "deleted": int(cur.rowcount or 0), "rule_id": rid}
    finally:
        con.close()


def describe_capabilities() -> Dict[str, Any]:
    return {
        "ok": True,
        "supported_conditions": SUPPORTED_CONDITIONS,
        "supported_actions": SUPPORTED_ACTIONS,
    }


def _jobs_count(*, status: Optional[str] = None, module: str = "", job_type: str = "", limit: int = 500) -> int:
    res = jobs_service.list_jobs(
        status=status,
        module=(module or None),
        job_type=(job_type or None),
        limit=max(1, min(int(limit or 500), 2000)),
    )
    return int(res.get("count") or 0)


def _condition_matches(rule: Dict[str, Any]) -> tuple[bool, Dict[str, Any]]:
    ctype = str(rule.get("condition_type") or "").strip().lower()
    cfg = rule.get("condition_config") if isinstance(rule.get("condition_config"), dict) else {}
    if ctype == "job_failed":
        threshold = int(cfg.get("min_failed_jobs") or 1)
        count = _jobs_count(status="failed", limit=threshold + 50)
        return (count >= threshold, {"failed_jobs": count, "threshold": threshold})
    if ctype == "job_failed_by_module":
        threshold = int(cfg.get("min_failed_jobs") or 1)
        module_name = str(cfg.get("module") or "").strip().lower()
        if not module_name:
            return (False, {"error": "module is required in condition_config"})
        count = _jobs_count(status="failed", module=module_name, limit=threshold + 50)
        return (count >= threshold, {"failed_jobs": count, "threshold": threshold, "module": module_name})
    if ctype == "job_failed_by_type":
        threshold = int(cfg.get("min_failed_jobs") or 1)
        job_type = str(cfg.get("job_type") or "").strip().lower()
        if not job_type:
            return (False, {"error": "job_type is required in condition_config"})
        count = _jobs_count(status="failed", job_type=job_type, limit=threshold + 50)
        return (count >= threshold, {"failed_jobs": count, "threshold": threshold, "job_type": job_type})
    if ctype == "job_backlog_gt":
        threshold = int(cfg.get("queued_gt") or 0)
        count = _jobs_count(status="queued", limit=threshold + 100)
        return (count > threshold, {"queued_jobs": count, "threshold": threshold})
    if ctype == "notification_open_gt":
        threshold = int(cfg.get("open_gt") or 0)
        level = str(cfg.get("level") or "").strip().lower()
        notifications = notifications_service.list_notifications(status="open", limit=500)
        items = notifications.get("items") or []
        if level:
            items = [item for item in items if str(item.get("level") or "").strip().lower() == level]
        count = len(items)
        return (count > threshold, {"open_notifications": count, "threshold": threshold, "level": level or None})
    if ctype == "scheduler_stopped":
        loop = scheduler_service.loop_status()
        return (not bool(loop.get("running")), {"scheduler_running": bool(loop.get("running"))})
    if ctype == "scheduler_backpressure":
        scheduler_health = scheduler_service.health()
        backpressure = ((scheduler_health.get("backpressure") or {}) if isinstance(scheduler_health.get("backpressure"), dict) else {})
        blocked = bool(backpressure.get("blocked"))
        return (
            blocked,
            {
                "scheduler_backpressure": blocked,
                "queued_jobs": int(backpressure.get("queued_jobs") or 0),
                "running_schedule_jobs": int(backpressure.get("running_schedule_jobs") or 0),
                "max_global_queued_jobs": int(backpressure.get("max_global_queued_jobs") or 0),
                "max_active_schedule_jobs": int(backpressure.get("max_active_schedule_jobs") or 0),
            },
        )
    return (False, {"error": f"unsupported condition_type: {ctype}"})


def _cooldown_ok(rule: Dict[str, Any]) -> tuple[bool, Dict[str, Any]]:
    cfg = rule.get("condition_config") if isinstance(rule.get("condition_config"), dict) else {}
    cooldown_seconds = int(cfg.get("cooldown_seconds") or 0)
    if cooldown_seconds <= 0:
        return (True, {"cooldown_seconds": 0})
    last_triggered_at = str(rule.get("last_triggered_at") or "").strip()
    if not last_triggered_at:
        return (True, {"cooldown_seconds": cooldown_seconds})
    try:
        raw = last_triggered_at[:-1] + "+00:00" if last_triggered_at.endswith("Z") else last_triggered_at
        last_dt = datetime.fromisoformat(raw)
        delta = (datetime.utcnow() - last_dt.replace(tzinfo=None)).total_seconds()
        return (delta >= cooldown_seconds, {"cooldown_seconds": cooldown_seconds, "seconds_since_last_trigger": int(delta)})
    except Exception:
        return (True, {"cooldown_seconds": cooldown_seconds, "cooldown_parse_failed": True})


def _run_action(rule: Dict[str, Any], evidence: Dict[str, Any]) -> Dict[str, Any]:
    atype = str(rule.get("action_type") or "").strip().lower()
    cfg = rule.get("action_config") if isinstance(rule.get("action_config"), dict) else {}
    if atype == "create_notification":
        title = str(cfg.get("title") or rule.get("name") or "Phoenix Rule Trigger").strip()
        message = str(cfg.get("message") or f"Regel {rule.get('name')} wurde ausgelöst.").strip()
        dedupe_key = f"rule:{str(rule.get('rule_id') or '').strip()}:{str(rule.get('condition_type') or '').strip()}"
        return notifications_service.create_notification(
            title=title,
            message=message,
            level=str(cfg.get("level") or "warning").strip(),
            source="rules",
            payload={"rule_id": rule.get("rule_id"), "evidence": evidence},
            dedupe_key=dedupe_key,
            suppress_if_open=True,
            dedupe_recent_seconds=int(cfg.get("dedupe_recent_seconds") or 300),
        )
    elif atype == "run_sqlite_maintenance":
        from modules.storage.sqlite_store import run_sqlite_maintenance
        return run_sqlite_maintenance()
    elif atype == "create_snapshot_backup":
        from modules.coder.workspace import create_snapshot_backup
        return create_snapshot_backup("auto_healing")
    return {"ok": False, "error": f"unsupported action_type: {atype}"}


def evaluate_rules(limit: int = 100) -> Dict[str, Any]:
    init_db()
    items = (list_rules(limit=limit).get("items") or [])
    triggered = []
    for rule in items:
        if not bool(rule.get("enabled")):
            continue
        matched, evidence = _condition_matches(rule)
        if not matched:
            continue
        cooldown_ok, cooldown_meta = _cooldown_ok(rule)
        evidence = {**evidence, **cooldown_meta}
        if not cooldown_ok:
            continue
        action_res = _run_action(rule, evidence)
        if action_res.get("ok"):
            con = sqlite3.connect(_db_path())
            try:
                con.execute(
                    "UPDATE rules SET last_triggered_at = ?, updated_at = ? WHERE rule_id = ?;",
                    (_utc_now(), _utc_now(), str(rule.get("rule_id") or "").strip()),
                )
                con.commit()
            finally:
                con.close()
            triggered.append({"rule_id": rule.get("rule_id"), "name": rule.get("name"), "evidence": evidence, "action": action_res})
    return {"ok": True, "triggered": triggered, "count": len(triggered)}
