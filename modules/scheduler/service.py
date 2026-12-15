import json
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from modules.jobs import service as jobs_service
from modules.logger import logger

_LOOP_THREAD: Optional[threading.Thread] = None
_LOOP_STOP = threading.Event()
_LOOP_LOCK = threading.Lock()
_LOOP_STATE = {
    "running": False,
    "current_schedule_id": None,
    "current_detail": None,
    "started_at": None,
    "last_tick_at": None,
    "last_error": None,
    "emitted_jobs": 0,
    "backpressure": None,
}


def _max_global_queued_jobs() -> int:
    try:
        return max(1, int(os.getenv("PHOENIX_SCHEDULER_MAX_GLOBAL_QUEUED_JOBS", "25")))
    except Exception:
        return 25


def _max_schedule_jobs() -> int:
    try:
        return max(1, int(os.getenv("PHOENIX_SCHEDULER_MAX_ACTIVE_SCHEDULE_JOBS", "10")))
    except Exception:
        return 10


def _scheduler_backpressure() -> Dict[str, Any]:
    queued = int((jobs_service.count_jobs(status="queued").get("count") or 0))
    running_schedule = int((jobs_service.count_jobs(status="running", ref_type="schedule").get("count") or 0))
    blocked = queued >= _max_global_queued_jobs() or running_schedule >= _max_schedule_jobs()
    return {
        "blocked": blocked,
        "queued_jobs": queued,
        "running_schedule_jobs": running_schedule,
        "max_global_queued_jobs": _max_global_queued_jobs(),
        "max_active_schedule_jobs": _max_schedule_jobs(),
    }


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _parse_ts(value: str | None) -> Optional[datetime]:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        return datetime.fromisoformat(raw)
    except Exception:
        return None


def _json_text(value: Any, fallback: str = "{}") -> str:
    try:
        return json.dumps(value if value is not None else json.loads(fallback), ensure_ascii=False)
    except Exception:
        return fallback


def _normalize_schedule(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict):
        return None
    out = dict(row)
    raw_payload = out.get("payload")
    if isinstance(raw_payload, str):
        try:
            out["payload"] = json.loads(raw_payload or "{}")
        except Exception:
            out["payload"] = {}
    elif raw_payload is None:
        out["payload"] = {}
    out["enabled"] = bool(out.get("enabled"))
    return out


def _set_loop_state(**updates) -> None:
    with _LOOP_LOCK:
        _LOOP_STATE.update(updates)
        _LOOP_STATE["last_tick_at"] = _utc_now()


def _compute_next_run_at(schedule_expr: str, *, now: Optional[datetime] = None) -> Optional[str]:
    expr = str(schedule_expr or "").strip().lower()
    current = now or datetime.now(timezone.utc)
    seconds = None
    if expr.isdigit():
        seconds = int(expr)
    elif expr.startswith("interval:"):
        try:
            seconds = int(expr.split(":", 1)[1].strip())
        except Exception:
            seconds = None
    if seconds is None or seconds <= 0:
        return None
    return (current + timedelta(seconds=seconds)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def init_db() -> None:
    os.makedirs(os.path.join(_assistant_root(), "data"), exist_ok=True)
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS schedules (
                schedule_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                job_type TEXT NOT NULL,
                module TEXT NOT NULL,
                cron_or_interval TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                payload TEXT NOT NULL DEFAULT '{}',
                priority INTEGER NOT NULL DEFAULT 50,
                max_retries INTEGER NOT NULL DEFAULT 0,
                last_run_at TEXT,
                next_run_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_schedules_enabled_next ON schedules(enabled, next_run_at);")
        con.commit()
    finally:
        con.close()


def health() -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    try:
        row = con.execute("SELECT COUNT(*) FROM schedules;").fetchone()
        return {
            "ok": True,
            "db_path": _db_path(),
            "rows": int((row or [0])[0] or 0),
            "loop": loop_status(),
            "backpressure": _scheduler_backpressure(),
        }
    finally:
        con.close()


def create_schedule(
    *,
    name: str,
    job_type: str,
    module: str,
    cron_or_interval: str,
    payload: Optional[Dict[str, Any]] = None,
    priority: int = 50,
    max_retries: int = 0,
    enabled: bool = True,
) -> Dict[str, Any]:
    init_db()
    schedule_id = str(uuid.uuid4())
    now = _utc_now()
    next_run_at = _compute_next_run_at(cron_or_interval, now=datetime.now(timezone.utc))
    if not next_run_at:
        return {"ok": False, "error": "only interval schedules are supported right now (e.g. 'interval:300')"}
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            INSERT INTO schedules (
                schedule_id, name, job_type, module, cron_or_interval, enabled, payload,
                priority, max_retries, last_run_at, next_run_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?);
            """,
            (
                schedule_id,
                str(name or "").strip() or f"{module}:{job_type}",
                str(job_type or "").strip().lower(),
                str(module or "").strip().lower(),
                str(cron_or_interval or "").strip(),
                1 if enabled else 0,
                _json_text(payload or {}, "{}"),
                max(0, min(int(priority), 100)),
                max(0, int(max_retries or 0)),
                next_run_at,
                now,
                now,
            ),
        )
        con.commit()
    finally:
        con.close()
    return get_schedule(schedule_id)


def get_schedule(schedule_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM schedules WHERE schedule_id = ? LIMIT 1;", (str(schedule_id or "").strip(),)).fetchone()
        if not row:
            return {"ok": False, "error": "schedule not found"}
        return {"ok": True, "schedule": _normalize_schedule(dict(row))}
    finally:
        con.close()


def list_schedules(*, enabled: Optional[bool] = None, limit: int = 100) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 100), 500))
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        if enabled is None:
            rows = con.execute("SELECT * FROM schedules ORDER BY created_at DESC LIMIT ?;", (lim,)).fetchall()
        else:
            rows = con.execute("SELECT * FROM schedules WHERE enabled = ? ORDER BY created_at DESC LIMIT ?;", (1 if enabled else 0, lim)).fetchall()
        items = [_normalize_schedule(dict(r)) for r in rows]
        return {"ok": True, "items": [it for it in items if it], "count": len(items)}
    finally:
        con.close()


def set_schedule_enabled(schedule_id: str, enabled: bool) -> Dict[str, Any]:
    init_db()
    existing = get_schedule(schedule_id)
    if not existing.get("ok"):
        return existing
    schedule = existing.get("schedule") or {}
    next_run_at = _compute_next_run_at(str(schedule.get("cron_or_interval") or ""), now=datetime.now(timezone.utc)) if enabled else None
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute(
            """
            UPDATE schedules
            SET enabled = ?, next_run_at = COALESCE(?, next_run_at), updated_at = ?
            WHERE schedule_id = ?;
            """,
            (1 if enabled else 0, next_run_at, _utc_now(), str(schedule_id or "").strip()),
        )
        con.commit()
        if not (cur.rowcount or 0):
            return {"ok": False, "error": "schedule not found"}
    finally:
        con.close()
    return get_schedule(schedule_id)


def delete_schedule(schedule_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute("DELETE FROM schedules WHERE schedule_id = ?;", (str(schedule_id or "").strip(),))
        con.commit()
        return {"ok": bool(cur.rowcount or 0), "deleted": int(cur.rowcount or 0)}
    finally:
        con.close()


def loop_status() -> Dict[str, Any]:
    with _LOOP_LOCK:
        return dict(_LOOP_STATE)


def _due_schedules(limit: int = 20) -> list[Dict[str, Any]]:
    now = _utc_now()
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT * FROM schedules
            WHERE enabled = 1
              AND next_run_at IS NOT NULL
              AND next_run_at <= ?
            ORDER BY next_run_at ASC
            LIMIT ?;
            """,
            (now, max(1, min(int(limit or 20), 100))),
        ).fetchall()
        return [_normalize_schedule(dict(r)) for r in rows]
    finally:
        con.close()


def _mark_schedule_ran(schedule: Dict[str, Any]) -> None:
    now_dt = datetime.now(timezone.utc)
    now_ts = now_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    next_run_at = _compute_next_run_at(str(schedule.get("cron_or_interval") or ""), now=now_dt)
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            UPDATE schedules
            SET last_run_at = ?, next_run_at = ?, updated_at = ?
            WHERE schedule_id = ?;
            """,
            (now_ts, next_run_at, now_ts, str(schedule.get("schedule_id") or "").strip()),
        )
        con.commit()
    finally:
        con.close()


def _scheduler_loop() -> None:
    while not _LOOP_STOP.is_set():
        pressure = _scheduler_backpressure()
        if pressure.get("blocked"):
            _set_loop_state(
                current_schedule_id=None,
                current_detail=f"backpressure queued={pressure.get('queued_jobs')} running_schedule={pressure.get('running_schedule_jobs')}",
                running=True,
                backpressure=pressure,
            )
            time.sleep(2.0)
            continue
        due = _due_schedules(limit=10)
        if not due:
            _set_loop_state(current_schedule_id=None, current_detail="idle", running=True, backpressure=pressure)
            time.sleep(2.0)
            continue
        for schedule in due:
            if _LOOP_STOP.is_set():
                break
            schedule_id = str(schedule.get("schedule_id") or "").strip()
            _set_loop_state(current_schedule_id=schedule_id, current_detail=f"emitting {schedule.get('job_type')}")
            created = jobs_service.create_job(
                job_type=str(schedule.get("job_type") or "").strip(),
                module=str(schedule.get("module") or "").strip(),
                payload=dict(schedule.get("payload") or {}),
                priority=int(schedule.get("priority") or 50),
                max_retries=int(schedule.get("max_retries") or 0),
                ref_type="schedule",
                ref_id=schedule_id,
                dedupe_active_ref=True,
            )
            _mark_schedule_ran(schedule)
            _set_loop_state(
                emitted_jobs=int(_LOOP_STATE.get("emitted_jobs") or 0) + (0 if created.get("deduped") else 1),
                current_detail=("active job already exists" if created.get("deduped") else f"emitted {schedule.get('job_type')}"),
                backpressure=pressure,
            )
        time.sleep(0.5)
    _set_loop_state(running=False, current_schedule_id=None, current_detail="stopped")


def start_loop(actor: str = "system") -> Dict[str, Any]:
    init_db()
    with _LOOP_LOCK:
        global _LOOP_THREAD
        if _LOOP_THREAD and _LOOP_THREAD.is_alive():
            return {"ok": True, "status": "already_running", "loop": dict(_LOOP_STATE)}
        _LOOP_STOP.clear()
        _LOOP_STATE.update(
            {
                "running": True,
                "current_schedule_id": None,
                "current_detail": f"loop started by {actor}",
                "started_at": _utc_now(),
                "last_tick_at": _utc_now(),
                "last_error": None,
            }
        )
        _LOOP_THREAD = threading.Thread(target=_scheduler_loop, name="scheduler-loop", daemon=True)
        _LOOP_THREAD.start()
    logger.info("[scheduler] loop started | actor=%s", actor)
    return {"ok": True, "status": "started", "loop": loop_status()}


def stop_loop(actor: str = "system") -> Dict[str, Any]:
    _LOOP_STOP.set()
    _set_loop_state(running=False, current_detail=f"stop requested by {actor}")
    logger.info("[scheduler] loop stop requested | actor=%s", actor)
    return {"ok": True, "loop": loop_status()}
