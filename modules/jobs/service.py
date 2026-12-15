import json
import os
import sqlite3
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Optional

from modules.logger import logger

from . import repository

ALLOWED_STATUSES = {"queued", "running", "done", "failed", "canceled", "blocked"}
JOB_HANDLERS: dict[str, Callable[[dict], dict]] = {}

_worker_lock = threading.Lock()
_worker_thread: Optional[threading.Thread] = None
_worker_stop = threading.Event()
_worker_pause = threading.Event()
_worker_state = {
    "running": False,
    "paused": False,
    "current_job_id": None,
    "current_job_type": None,
    "current_module": None,
    "current_detail": None,
    "started_at": None,
    "last_tick_at": None,
    "last_error": None,
    "processed": 0,
    "success": 0,
    "failed": 0,
}


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _normalize_row(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict):
        return None
    out = dict(row)
    for key in ("payload", "result"):
        raw = out.get(key)
        if isinstance(raw, str):
            try:
                out[key] = json.loads(raw or "{}")
            except Exception:
                out[key] = {}
        elif raw is None:
            out[key] = {}
    return out


def _set_worker_state(**updates) -> None:
    with _worker_lock:
        _worker_state.update(updates)
        _worker_state["last_tick_at"] = _utc_now()


def init_db() -> None:
    repository.ensure_schema(db_path=_db_path())


def health() -> Dict[str, Any]:
    path = _db_path()
    jobs_ok = repository.table_exists(db_path=path, table_name="jobs")
    events_ok = repository.table_exists(db_path=path, table_name="job_events")
    return {
        "ok": bool(jobs_ok and events_ok),
        "db_path": path,
        "table": "jobs",
        "rows": repository.count_rows(db_path=path, table_name="jobs") if jobs_ok else 0,
        "events_rows": repository.count_rows(db_path=path, table_name="job_events") if events_ok else 0,
        "worker": worker_status(),
        "handlers": sorted(JOB_HANDLERS.keys()),
    }


def count_jobs(*, status: Optional[str] = None, module: Optional[str] = None, job_type: Optional[str] = None, ref_type: Optional[str] = None) -> Dict[str, Any]:
    init_db()
    return {
        "ok": True,
        "count": repository.count_jobs(
            db_path=_db_path(),
            status=status,
            module=module,
            job_type=job_type,
            ref_type=ref_type,
        ),
        "filters": {
            "status": status,
            "module": module,
            "job_type": job_type,
            "ref_type": ref_type,
        },
    }


def register_job_handler(job_type: str, handler: Callable[[dict], dict]) -> None:
    jt = str(job_type or "").strip().lower()
    if not jt:
        raise ValueError("job_type is required")
    JOB_HANDLERS[jt] = handler


def _handle_db_maintenance(payload: dict) -> dict:
    from modules.storage.sqlite_store import run_sqlite_maintenance
    return run_sqlite_maintenance()


register_job_handler("db_maintenance", _handle_db_maintenance)


def create_job(
    *,
    job_type: str,
    module: str,
    payload: Optional[Dict[str, Any]] = None,
    priority: int = 50,
    max_retries: int = 0,
    ref_type: Optional[str] = None,
    ref_id: Optional[str] = None,
    dedupe_active_ref: bool = False,
    initial_status: str = "queued",
) -> Dict[str, Any]:
    init_db()
    jt = str(job_type or "").strip().lower()
    mod = str(module or "").strip().lower()
    if not jt:
        return {"ok": False, "error": "job_type is required"}
    if not mod:
        return {"ok": False, "error": "module is required"}
    status_norm = str(initial_status or "queued").strip().lower()
    if status_norm not in ALLOWED_STATUSES:
        return {"ok": False, "error": f"invalid initial_status: {initial_status}"}
    ref_type_norm = (str(ref_type).strip() if ref_type else None)
    ref_id_norm = (str(ref_id).strip() if ref_id else None)
    if dedupe_active_ref and ref_type_norm and ref_id_norm:
        if repository.has_active_job_for_ref(db_path=_db_path(), ref_type=ref_type_norm, ref_id=ref_id_norm):
            existing = _normalize_row(repository.get_job_by_ref(db_path=_db_path(), ref_type=ref_type_norm, ref_id=ref_id_norm))
            return {"ok": True, "job": existing, "deduped": True}
    now = _utc_now()
    job_id = str(uuid.uuid4())
    repository.insert_job(
        db_path=_db_path(),
        job_id=job_id,
        job_type=jt,
        module=mod,
        ref_type=ref_type_norm,
        ref_id=ref_id_norm,
        status=status_norm,
        priority=max(0, min(int(priority), 100)),
        payload=payload or {},
        result={},
        progress=0.0,
        created_at=now,
        started_at=None,
        finished_at=None,
        last_error=None,
        retry_count=0,
        max_retries=max(0, int(max_retries or 0)),
    )
    append_job_event(job_id=job_id, level="info", message="job created", payload={"job_type": jt, "module": mod, "initial_status": status_norm})
    row = _normalize_row(repository.get_job(db_path=_db_path(), job_id=job_id))
    return {"ok": True, "job": row}


def get_job(job_id: str) -> Dict[str, Any]:
    init_db()
    row = _normalize_row(repository.get_job(db_path=_db_path(), job_id=str(job_id or "").strip()))
    if not row:
        return {"ok": False, "error": "job not found"}
    return {"ok": True, "job": row}


def get_job_by_ref(*, ref_type: str, ref_id: str) -> Dict[str, Any]:
    init_db()
    row = _normalize_row(repository.get_job_by_ref(db_path=_db_path(), ref_type=ref_type, ref_id=ref_id))
    if not row:
        return {"ok": False, "error": "job not found"}
    return {"ok": True, "job": row}


def list_jobs(*, status: Optional[str] = None, module: Optional[str] = None, job_type: Optional[str] = None, limit: int = 50) -> Dict[str, Any]:
    init_db()
    items = [_normalize_row(row) for row in repository.list_jobs(db_path=_db_path(), status=status, module=module, job_type=job_type, limit=limit)]
    return {"ok": True, "items": [it for it in items if it], "count": len(items)}


def purge_jobs(*, statuses: list[str] | None = None, older_than_hours: float = 24.0, limit: int = 500) -> Dict[str, Any]:
    init_db()
    wanted = [str(x or "").strip().lower() for x in (statuses or ["done", "failed", "canceled", "blocked"]) if str(x or "").strip()]
    wanted = [x for x in wanted if x in ALLOWED_STATUSES and x != "running" and x != "queued"]
    if not wanted:
        return {"ok": False, "error": "no purgeable statuses provided"}
    threshold_dt = datetime.utcnow() - timedelta(hours=max(0.0, float(older_than_hours or 0.0)))
    threshold = threshold_dt.replace(microsecond=0).isoformat() + "Z"
    lim = max(1, min(int(limit or 500), 5000))
    con = sqlite3.connect(_db_path())
    try:
        placeholders = ",".join("?" for _ in wanted)
        rows = con.execute(
            f"""
            SELECT job_id
            FROM jobs
            WHERE status IN ({placeholders})
              AND COALESCE(finished_at, created_at) <= ?
            ORDER BY COALESCE(finished_at, created_at) ASC
            LIMIT ?;
            """,
            tuple(wanted + [threshold, lim]),
        ).fetchall()
        job_ids = [str((row or [None])[0] or "").strip() for row in rows if str((row or [None])[0] or "").strip()]
        if not job_ids:
            return {"ok": True, "deleted": 0, "threshold": threshold, "statuses": wanted}
        placeholders_ids = ",".join("?" for _ in job_ids)
        con.execute(f"DELETE FROM job_events WHERE job_id IN ({placeholders_ids});", tuple(job_ids))
        cur = con.execute(f"DELETE FROM jobs WHERE job_id IN ({placeholders_ids});", tuple(job_ids))
        con.commit()
        return {"ok": True, "deleted": int(cur.rowcount or 0), "threshold": threshold, "statuses": wanted}
    finally:
        con.close()


def append_job_event(*, job_id: str, level: str, message: str, payload: Optional[Dict[str, Any]] = None) -> None:
    init_db()
    repository.append_job_event(
        db_path=_db_path(),
        job_id=str(job_id or "").strip(),
        ts=_utc_now(),
        level=level,
        message=message,
        payload=payload or {},
    )


def list_job_events(job_id: str, limit: int = 100) -> Dict[str, Any]:
    init_db()
    items = []
    for row in repository.list_job_events(db_path=_db_path(), job_id=str(job_id or "").strip(), limit=limit):
        normalized = dict(row)
        raw_payload = normalized.get("payload")
        if isinstance(raw_payload, str):
            try:
                normalized["payload"] = json.loads(raw_payload or "{}")
            except Exception:
                normalized["payload"] = {}
        items.append(normalized)
    return {"ok": True, "items": items, "count": len(items)}


def set_job_status(
    *,
    job_id: str,
    status: str,
    progress: Optional[float] = None,
    result: Optional[Dict[str, Any]] = None,
    last_error: Optional[str] = None,
) -> Dict[str, Any]:
    init_db()
    normalized_status = str(status or "").strip().lower()
    if normalized_status not in ALLOWED_STATUSES:
        return {"ok": False, "error": f"invalid status: {status}"}
    row = _normalize_row(repository.get_job(db_path=_db_path(), job_id=str(job_id or "").strip()))
    if not row:
        return {"ok": False, "error": "job not found"}
    now = _utc_now()
    started_at = None
    finished_at = None
    if normalized_status == "running" and not row.get("started_at"):
        started_at = now
    if normalized_status in {"done", "failed", "canceled", "blocked"}:
        finished_at = now
    updated = repository.update_job_state(
        db_path=_db_path(),
        job_id=str(job_id or "").strip(),
        status=normalized_status,
        progress=progress,
        result=result,
        started_at=started_at,
        finished_at=finished_at,
        last_error=last_error,
    )
    if not updated:
        return {"ok": False, "error": "job update failed"}
    event_level = "error" if normalized_status in {"failed", "blocked"} else "info"
    append_job_event(
        job_id=str(job_id or "").strip(),
        level=event_level,
        message=f"job status changed to {normalized_status}",
        payload={"progress": progress, "last_error": last_error, "result": result or {}},
    )
    return get_job(str(job_id or "").strip())


def update_job_progress(*, job_id: str, progress: float, result: Optional[Dict[str, Any]] = None, detail: str = "") -> Dict[str, Any]:
    init_db()
    value = max(0.0, min(float(progress or 0.0), 100.0))
    updated = repository.update_job_state(
        db_path=_db_path(),
        job_id=str(job_id or "").strip(),
        progress=value,
        result=result,
    )
    if not updated:
        return {"ok": False, "error": "job progress update failed"}
    append_job_event(
        job_id=str(job_id or "").strip(),
        level="info",
        message=detail or "job progress updated",
        payload={"progress": value, "result": result or {}},
    )
    return get_job(str(job_id or "").strip())


def cancel_job(job_id: str) -> Dict[str, Any]:
    return set_job_status(job_id=job_id, status="canceled", last_error="canceled by user")


def retry_job(job_id: str) -> Dict[str, Any]:
    init_db()
    row = _normalize_row(repository.get_job(db_path=_db_path(), job_id=str(job_id or "").strip()))
    if not row:
        return {"ok": False, "error": "job not found"}
    retry_count = int(row.get("retry_count") or 0)
    max_retries = int(row.get("max_retries") or 0)
    if retry_count >= max_retries:
        return {"ok": False, "error": "max retries reached", "job": row}
    updated = repository.reset_job_for_retry(
        db_path=_db_path(),
        job_id=str(job_id or "").strip(),
        retry_count=retry_count + 1,
    )
    if not updated:
        return {"ok": False, "error": "job retry failed"}
    append_job_event(job_id=str(job_id or "").strip(), level="warning", message="job queued for retry", payload={"retry_count": retry_count + 1})
    return get_job(str(job_id or "").strip())


def claim_next_job() -> Dict[str, Any]:
    init_db()
    row = _normalize_row(repository.claim_next_queued_job(db_path=_db_path(), now=_utc_now()))
    if not row:
        return {"ok": True, "job": None}
    append_job_event(job_id=str(row.get("job_id") or ""), level="info", message="job claimed by worker", payload={})
    return {"ok": True, "job": row}


def recover_orphaned_jobs() -> Dict[str, Any]:
    init_db()
    running_jobs = repository.list_jobs(db_path=_db_path(), status="running", module=None, job_type=None, limit=500)
    recovered = 0
    failed = 0
    for job in running_jobs:
        job_id = str(job.get("job_id") or "").strip()
        if not job_id:
            continue
        retry_count = int(job.get("retry_count") or 0)
        max_retries = int(job.get("max_retries") or 0)
        if retry_count < max_retries:
            repository.reset_job_for_retry(db_path=_db_path(), job_id=job_id, retry_count=retry_count + 1)
            append_job_event(
                job_id=job_id,
                level="warning",
                message="orphaned running job recovered after server restart and queued for retry",
                payload={"retry_count": retry_count + 1, "max_retries": max_retries},
            )
            recovered += 1
        else:
            set_job_status(
                job_id=job_id,
                status="failed",
                last_error="server restarted while job was in running state",
            )
            append_job_event(
                job_id=job_id,
                level="error",
                message="orphaned running job marked failed after server restart",
                payload={"last_error": "server restarted while job was in running state"},
            )
            failed += 1
    if recovered > 0 or failed > 0:
        logger.info("[jobs] recover_orphaned_jobs completed | recovered=%d | failed=%d", recovered, failed)
    return {"ok": True, "recovered_count": recovered, "failed_count": failed, "total": len(running_jobs)}


def worker_status() -> Dict[str, Any]:
    with _worker_lock:
        return dict(_worker_state)


def start_worker(actor: str = "system") -> Dict[str, Any]:
    init_db()
    recover_orphaned_jobs()
    with _worker_lock:
        global _worker_thread
        if _worker_thread and _worker_thread.is_alive():
            return {"ok": True, "status": "already_running", "worker": dict(_worker_state)}
        _worker_stop.clear()
        _worker_pause.clear()
        _worker_state.update(
            {
                "running": True,
                "paused": False,
                "current_job_id": None,
                "current_job_type": None,
                "current_module": None,
                "current_detail": f"worker started by {actor}",
                "started_at": _utc_now(),
                "last_tick_at": _utc_now(),
                "last_error": None,
            }
        )
        _worker_thread = threading.Thread(target=_worker_loop, name="jobs-worker", daemon=True)
        _worker_thread.start()
    logger.info("[jobs] worker started | actor=%s", actor)
    return {"ok": True, "status": "started", "worker": worker_status()}


def pause_worker(actor: str = "system") -> Dict[str, Any]:
    _worker_pause.set()
    _set_worker_state(paused=True, current_detail=f"worker paused by {actor}")
    return {"ok": True, "worker": worker_status()}


def resume_worker(actor: str = "system") -> Dict[str, Any]:
    _worker_pause.clear()
    _set_worker_state(paused=False, current_detail=f"worker resumed by {actor}")
    return {"ok": True, "worker": worker_status()}


def stop_worker(actor: str = "system") -> Dict[str, Any]:
    _worker_stop.set()
    _set_worker_state(running=False, paused=False, current_detail=f"worker stop requested by {actor}")
    logger.info("[jobs] worker stop requested | actor=%s", actor)
    return {"ok": True, "worker": worker_status()}


def _mark_job_running(job_id: str) -> None:
    set_job_status(job_id=job_id, status="running", progress=0)


def _mark_job_done(job_id: str, result: dict | None = None) -> None:
    set_job_status(job_id=job_id, status="done", progress=100, result=result or {})


def _mark_job_failed(job_id: str, error: str, result: dict | None = None) -> None:
    set_job_status(job_id=job_id, status="failed", result=result or {}, last_error=error)


def _worker_loop() -> None:
    while not _worker_stop.is_set():
        if _worker_pause.is_set():
            _set_worker_state(paused=True, current_detail="worker paused")
            time.sleep(0.5)
            continue

        claimed = claim_next_job()
        job = claimed.get("job")
        if not job:
            _set_worker_state(paused=False, current_job_id=None, current_job_type=None, current_module=None, current_detail="idle")
            time.sleep(1.0)
            continue

        job_id = str(job.get("job_id") or "").strip()
        job_type = str(job.get("job_type") or "").strip().lower()
        handler = JOB_HANDLERS.get(job_type)
        if not handler:
            _mark_job_failed(job_id, f"no handler registered for job_type '{job_type}'")
            _set_worker_state(current_job_id=job_id, current_job_type=job_type, current_module=job.get("module"), current_detail="no handler registered", failed=int(_worker_state.get("failed") or 0) + 1, last_error=f"no handler for {job_type}")
            continue

        _mark_job_running(job_id)
        _set_worker_state(
            paused=False,
            current_job_id=job_id,
            current_job_type=job_type,
            current_module=job.get("module"),
            current_detail=f"running {job_type}",
        )
        try:
            result = handler(job) or {}
            if not isinstance(result, dict):
                result = {"result": result}
            final_status = str(result.get("final_status") or "").strip().lower()
            if final_status in {"canceled", "blocked"}:
                set_job_status(job_id=job_id, status=final_status, progress=result.get("progress"), result=result, last_error=str(result.get("error") or "").strip() or None)
                _set_worker_state(
                    current_job_id=job_id,
                    current_job_type=job_type,
                    current_module=job.get("module"),
                    current_detail=f"job completed with {final_status}",
                    processed=int(_worker_state.get("processed") or 0) + 1,
                    success=int(_worker_state.get("success") or 0) + 1,
                )
            elif result.get("ok") is False:
                error = str(result.get("error") or "job handler failed").strip()
                _mark_job_failed(job_id, error, result=result)
                _set_worker_state(
                    current_job_id=job_id,
                    current_job_type=job_type,
                    current_module=job.get("module"),
                    current_detail=error,
                    last_error=error,
                    processed=int(_worker_state.get("processed") or 0) + 1,
                    failed=int(_worker_state.get("failed") or 0) + 1,
                )
            else:
                _mark_job_done(job_id, result=result)
                _set_worker_state(
                    current_job_id=job_id,
                    current_job_type=job_type,
                    current_module=job.get("module"),
                    current_detail="job completed",
                    processed=int(_worker_state.get("processed") or 0) + 1,
                    success=int(_worker_state.get("success") or 0) + 1,
                )
        except Exception as exc:
            error = str(exc).strip() or "unhandled worker exception"
            tb = traceback.format_exc(limit=8)
            append_job_event(job_id=job_id, level="error", message="job handler exception", payload={"error": error, "traceback": tb})
            _mark_job_failed(job_id, error, result={"traceback": tb})
            _set_worker_state(
                current_job_id=job_id,
                current_job_type=job_type,
                current_module=job.get("module"),
                current_detail=error,
                last_error=error,
                processed=int(_worker_state.get("processed") or 0) + 1,
                failed=int(_worker_state.get("failed") or 0) + 1,
            )

    _set_worker_state(
        running=False,
        paused=False,
        current_job_id=None,
        current_job_type=None,
        current_module=None,
        current_detail="worker stopped",
    )


def register_builtin_handlers() -> None:
    def _test_job_handler(job: dict) -> dict:
        payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
        time.sleep(0.1)
        return {"ok": True, "echo": payload, "message": "test job processed"}

    register_job_handler("test_job", _test_job_handler)
