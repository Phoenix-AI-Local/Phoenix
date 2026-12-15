import os
import re
import requests
import sqlite3
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Optional

from modules.coder import service as coder_service
from modules.jobs import service as jobs_service
from modules.logger import logger
from .autodraft import ollama_autodraft
from . import events as event_store
from . import repository as repo
from .planning import plan_goal as build_goal_plan


_QUEUE_LOCK = threading.Lock()
_QUEUE_STOP_EVENT = threading.Event()
_QUEUE_THREAD: Optional[threading.Thread] = None
_AUTODRAFT_LOCK = threading.Lock()
_AUTODRAFT_THREADS: dict[str, dict[str, Any]] = {}
_QUEUE_STATE = {
    "running": False,
    "paused": False,
    "current_queue_id": None,
    "current_goal": None,
    "current_task_id": None,
    "current_phase": None,
    "current_step": None,
    "current_detail": None,
    "current_file_path": None,
    "processed": 0,
    "succeeded": 0,
    "failed": 0,
    "consecutive_failures": 0,
    "started_at": None,
    "updated_at": None,
    "last_error": None,
}


def _goal_queue_job_status(queue_id: str) -> Optional[Dict[str, Any]]:
    try:
        res = jobs_service.get_job_by_ref(ref_type="agent_queue", ref_id=str(queue_id or "").strip())
        if res.get("ok"):
            return dict(res.get("job") or {})
    except Exception:
        logger.debug("[agent] goal queue job lookup failed", exc_info=True)
    return None


def _set_goal_queue_job_status(
    queue_id: str,
    *,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    result: Optional[Dict[str, Any]] = None,
    last_error: Optional[str] = None,
) -> None:
    job = _goal_queue_job_status(queue_id)
    if not job:
        return
    job_id = str(job.get("job_id") or "").strip()
    if not job_id:
        return
    try:
        if status:
            jobs_service.set_job_status(job_id=job_id, status=status, progress=progress, result=result, last_error=last_error)
        elif progress is not None:
            jobs_service.update_job_progress(job_id=job_id, progress=progress, result=result, detail="agent queue progress updated")
    except Exception:
        logger.debug("[agent] goal queue job status sync failed | queue_id=%s", queue_id, exc_info=True)


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    os.makedirs(os.path.join(_assistant_root(), "data"), exist_ok=True)
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _backup_root() -> str:
    path = os.path.join(_assistant_root(), "backups", "phoenix")
    os.makedirs(path, exist_ok=True)
    return path


def _backup_manifest_path(zip_path: str) -> str:
    return zip_path + ".json"


def _ollama_base_url(url: str) -> str:
    raw = str(url or "").strip() or "http://localhost:11434/api/chat"
    if "/api/" in raw:
        return raw.split("/api/", 1)[0].rstrip("/")
    if "/v1/" in raw:
        return raw.split("/v1/", 1)[0].rstrip("/")
    return raw.rstrip("/")


def _autodraft_timeout_seconds() -> int:
    raw = str(os.getenv("PHOENIX_AGENT_AUTODRAFT_TIMEOUT_S", "300")).strip()
    try:
        value = int(raw)
    except Exception:
        value = 300
    return max(10, min(value, 600))


def _autodraft_timeout_for_failure_class(failure_class: str) -> int:
    fc = _normalize_failure_class(failure_class)
    defaults = {
        "autodraft_json": 300,
        "agent_guard": 300,
        "ollama_integration": 300,
        "agent_draft_quality": 300,
    }
    raw = str(os.getenv(f"PHOENIX_AGENT_AUTODRAFT_TIMEOUT_{fc.upper()}", defaults.get(fc, _autodraft_timeout_seconds()))).strip()
    try:
        value = int(raw)
    except Exception:
        value = defaults.get(fc, _autodraft_timeout_seconds())
    return max(10, min(value, 600))


def _select_autodraft_model(requested_model: str, failure_class: str) -> str:
    explicit = str(requested_model or "").strip()
    if explicit and explicit.lower() != "auto":
        return explicit
    fc = _normalize_failure_class(failure_class)
    defaults = {
        "autodraft_json": ["llama3:8b", "llama3"],
        "agent_guard": ["llama3:8b", "llama3"],
        "ollama_integration": ["llama3", "llama3:8b"],
        "agent_draft_quality": ["llama3", "llama3:8b"],
    }
    raw = str(os.getenv(f"PHOENIX_AGENT_MODEL_PREFERENCES_{fc.upper()}", ",".join(defaults.get(fc, ["llama3:8b", "llama3"])))).strip()
    candidates = [x.strip() for x in raw.split(",") if x.strip()]
    return candidates[0] if candidates else "llama3"


def _autodraft_max_file_chars_for_failure_class(failure_class: str) -> int:
    fc = _normalize_failure_class(failure_class)
    defaults = {
        "ollama_integration": 3200,
        "autodraft_json": 4200,
        "agent_guard": 5200,
        "agent_draft_quality": 4200,
    }
    raw = str(os.getenv(f"PHOENIX_AGENT_AUTODRAFT_MAX_FILE_CHARS_{fc.upper()}", defaults.get(fc, 12000))).strip()
    try:
        value = int(raw)
    except Exception:
        value = defaults.get(fc, 12000)
    return max(1200, min(value, 12000))


def _trim_knowledge_context_for_failure_class(failure_class: str, text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    fc = _normalize_failure_class(failure_class)
    defaults = {
        "ollama_integration": 1200,
        "autodraft_json": 1800,
        "agent_guard": 2400,
        "agent_draft_quality": 1600,
    }
    raw_limit = str(os.getenv(f"PHOENIX_AGENT_KNOWLEDGE_CONTEXT_MAX_{fc.upper()}", defaults.get(fc, 4000))).strip()
    try:
        limit = int(raw_limit)
    except Exception:
        limit = defaults.get(fc, 4000)
    limit = max(400, min(limit, 8000))
    if len(raw) <= limit:
        return raw
    return raw[:limit].rstrip() + "\n... [TRIMMED CONTEXT]"


def _should_prefer_two_stage_for_failure_class(failure_class: str) -> bool:
    fc = _normalize_failure_class(failure_class)
    return fc in {"agent_guard", "autodraft_json"}


def _check_ollama_readiness(*, ollama_url: str, model: str = "", timeout: float = 2.5) -> Dict[str, Any]:
    base = _ollama_base_url(ollama_url)
    checks = [
        {"name": "tags", "method": "GET", "url": base + "/api/tags"},
        {"name": "version", "method": "GET", "url": base + "/api/version"},
    ]
    results = []
    for check in checks:
        try:
            resp = requests.get(check["url"], timeout=timeout)
            results.append({"name": check["name"], "url": check["url"], "status_code": resp.status_code, "ok": bool(resp.ok)})
            if resp.ok:
                return {"ok": True, "base_url": base, "used_check": check["name"], "checks": results, "model": model}
        except requests.RequestException as exc:
            results.append({"name": check["name"], "url": check["url"], "ok": False, "error": str(exc)})
    error = "ollama not ready"
    if results:
        last = results[-1]
        error = str(last.get("error") or f"{last.get('name')} returned not-ok")
    return {"ok": False, "error": error, "base_url": base, "checks": results, "model": model}


def _utc_now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _set_autodraft_runtime(task_id: str, **kwargs) -> None:
    tid = str(task_id or "").strip()
    if not tid:
        return
    with _AUTODRAFT_LOCK:
        current = dict(_AUTODRAFT_THREADS.get(tid) or {})
        current.update(kwargs)
        current["updated_at"] = _utc_now()
        _AUTODRAFT_THREADS[tid] = current


def _clear_autodraft_runtime(task_id: str) -> None:
    tid = str(task_id or "").strip()
    if not tid:
        return
    with _AUTODRAFT_LOCK:
        _AUTODRAFT_THREADS.pop(tid, None)


def _get_autodraft_runtime(task_id: str) -> Dict[str, Any]:
    tid = str(task_id or "").strip()
    if not tid:
        return {}
    with _AUTODRAFT_LOCK:
        return dict(_AUTODRAFT_THREADS.get(tid) or {})


def _parse_utc_timestamp(value: str) -> Optional[datetime]:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        return datetime.fromisoformat(raw)
    except Exception:
        return None


def _expire_stale_autodraft_runtime_if_needed(task_id: str) -> Dict[str, Any]:
    runtime = _get_autodraft_runtime(task_id)
    if not runtime or not runtime.get("running"):
        return runtime
    timeout_s = int(runtime.get("timeout_s") or _autodraft_timeout_seconds())
    updated_at = _parse_utc_timestamp(str(runtime.get("updated_at") or runtime.get("started_at") or ""))
    if updated_at is None:
        return runtime
    now = datetime.now(updated_at.tzinfo)
    age = (now - updated_at).total_seconds()
    allowed = max(timeout_s + 15, 30)
    if age <= allowed:
        return runtime
    error = f"autodraft runtime stale after {int(age)}s"
    logger.warning(
        "[agent] autodraft runtime expired | task_id=%s age=%ss timeout=%ss",
        task_id,
        int(age),
        timeout_s,
    )
    _set_task_status(task_id, status="planned", actor="system-watchdog", error=error)
    _event(
        task_id,
        "task_autodraft_watchdog_expired",
        "system-watchdog",
        {"age_s": int(age), "timeout_s": timeout_s, "error": error},
    )
    _clear_autodraft_runtime(task_id)
    return {}


def _backup_warning_threshold() -> int:
    raw = str(os.getenv("PHOENIX_BACKUP_WARNING_COUNT", "10")).strip()
    try:
        value = int(raw)
    except Exception:
        value = 10
    return max(1, value)


def _list_project_backups() -> list[str]:
    root = _backup_root()
    try:
        items = [
            os.path.join(root, name)
            for name in os.listdir(root)
            if name.lower().endswith(".zip") and os.path.isfile(os.path.join(root, name))
        ]
    except Exception:
        return []
    items.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return items


def _read_backup_manifest(zip_path: str) -> Dict[str, Any]:
    manifest_path = _backup_manifest_path(zip_path)
    if not os.path.isfile(manifest_path):
        return {}
    try:
        import json

        with open(manifest_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.warning("[agent-backup] read manifest failed | path=%s error=%s", manifest_path, exc)
        return {}


def _restore_project_backup_files(*, backup_path: str, actor: str) -> Dict[str, Any]:
    root = os.path.abspath(_assistant_root())
    path = os.path.abspath(str(backup_path or "").strip())
    backup_root = os.path.abspath(_backup_root())
    if not path:
        return {"ok": False, "error": "backup_path is required"}
    if not os.path.isfile(path):
        return {"ok": False, "error": "backup not found"}
    if os.path.commonpath([path, backup_root]) != backup_root:
        return {"ok": False, "error": "backup path outside backup root"}

    current_snapshot = _create_project_backup(task={"task_id": "restore", "goal": "pre restore snapshot"}, actor=f"{actor}:pre_restore")
    if not current_snapshot.get("ok"):
        return {"ok": False, "error": current_snapshot.get("error"), "pre_restore_backup": current_snapshot}

    restored_files = []
    try:
        with zipfile.ZipFile(path, "r") as archive:
            for member in archive.infolist():
                name = (member.filename or "").replace("\\", "/").strip("/")
                if not name or member.is_dir():
                    continue
                if _should_skip_backup_path(name):
                    continue
                dest = os.path.abspath(os.path.join(root, name))
                if os.path.commonpath([dest, root]) != root:
                    return {"ok": False, "error": f"unsafe archive member: {name}", "pre_restore_backup": current_snapshot}
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with archive.open(member, "r") as src, open(dest, "wb") as dst:
                    dst.write(src.read())
                restored_files.append(name)
    except Exception as exc:
        logger.error("[agent-backup] restore backup failed | path=%s actor=%s error=%s", path, actor, exc, exc_info=True)
        return {"ok": False, "error": f"restore failed: {exc}", "pre_restore_backup": current_snapshot}

    return {
        "ok": True,
        "backup_path": path,
        "restored_count": len(restored_files),
        "restored_files": restored_files[:200],
        "pre_restore_backup": current_snapshot,
        "note": "Restore überschreibt archivierte Projektdateien, löscht aber keine zusätzlichen neuen Dateien.",
    }


def _should_skip_backup_path(rel_path: str) -> bool:
    rel = (rel_path or "").replace("\\", "/").strip("./")
    if not rel:
        return False
    top = rel.split("/", 1)[0].lower()
    if top in {"backups", "data", "logs", "chats", "venv", "dist", ".git", "__pycache__"}:
        return True
    return "/__pycache__/" in f"/{rel.lower()}/"


def _create_project_backup(*, task: Dict[str, Any], actor: str) -> Dict[str, Any]:
    root = _assistant_root()
    backup_dir = _backup_root()
    stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    file_stub = f"phoenix_preapply_{stamp}_{str(task.get('task_id') or 'task')[:8]}"
    zip_path = os.path.join(backup_dir, file_stub + ".zip")
    counter = 1
    while os.path.exists(zip_path):
        zip_path = os.path.join(backup_dir, f"{file_stub}_{counter}.zip")
        counter += 1

    included = 0
    try:
        import json

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for current_root, dirs, files in os.walk(root):
                rel_root = os.path.relpath(current_root, root).replace("\\", "/")
                if rel_root == ".":
                    rel_root = ""
                dirs[:] = [
                    d for d in dirs
                    if not _should_skip_backup_path("/".join([rel_root, d]).strip("/"))
                ]
                for name in files:
                    rel_path = "/".join([rel_root, name]).strip("/")
                    if _should_skip_backup_path(rel_path):
                        continue
                    abs_path = os.path.join(current_root, name)
                    archive.write(abs_path, arcname=rel_path)
                    included += 1
        manifest = {
            "task_id": task.get("task_id"),
            "goal": task.get("goal"),
            "file_path": task.get("file_path"),
            "verify_root": task.get("verify_root"),
            "created_at": _utc_now(),
            "actor": actor,
            "zip_path": zip_path,
            "file_count": included,
        }
        with open(_backup_manifest_path(zip_path), "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=True, indent=2)
        backup_items = _list_project_backups()
        warning_threshold = _backup_warning_threshold()
        warning = ""
        if len(backup_items) >= warning_threshold:
            warning = f"{len(backup_items)} Backups vorhanden. Kein Auto-Loeschen aktiv."
            logger.warning("[agent-backup] backup threshold reached | count=%s threshold=%s", len(backup_items), warning_threshold)
        return {
            "ok": True,
            "path": zip_path,
            "file_count": included,
            "backup_count": len(backup_items),
            "warning_threshold": warning_threshold,
            "warning": warning,
            "created_at": _utc_now(),
            "actor": actor,
            "manifest": manifest,
        }
    except Exception as exc:
        logger.error("[agent-backup] create backup failed | task_id=%s actor=%s error=%s", task.get("task_id"), actor, exc, exc_info=True)
        try:
            if os.path.exists(zip_path):
                os.remove(zip_path)
            manifest_path = _backup_manifest_path(zip_path)
            if os.path.exists(manifest_path):
                os.remove(manifest_path)
        except Exception:
            pass
        return {"ok": False, "error": f"backup creation failed: {exc}"}


def _retrieve_knowledge_for_goal(goal: str, file_path: str, limit: int = 5) -> Dict:
    try:
        from modules.knowledge import service as knowledge_service
        strict_topic_filter = str(os.getenv("PHOENIX_STRICT_TOPIC_FILTER", "0")).strip().lower() in {"1", "true", "yes", "on"}

        return knowledge_service.retrieve_relevant_programming_knowledge(
            goal=goal,
            file_path=file_path,
            limit=limit,
            min_trust=0.35,
            allowed_statuses={"validated", "trusted", "raw"},
            strict_topic_filter=strict_topic_filter,
        )
    except Exception as exc:
        logger.warning(
            "[agent] knowledge retrieval failed | goal=%s file=%s error=%s",
            (goal or "")[:80],
            file_path,
            exc,
        )
        return {"ok": False, "error": f"knowledge retrieval failed: {exc}", "items": [], "context": ""}


def _retrieve_learned_patterns(goal: str, file_path: str, resolver: Dict[str, Any], limit: int = 2) -> list[Dict[str, Any]]:
    try:
        from modules.knowledge import service as knowledge_service

        query_parts = [str(goal or "").strip(), os.path.basename(str(file_path or "").strip())]
        topic_candidates = list(resolver.get("topic_hints") or []) + ["programming"]
        topic = next((str(x).strip() for x in topic_candidates if str(x or "").strip()), "programming")
        res = knowledge_service.search_programming_knowledge(
            query=" ".join([x for x in query_parts if x]).strip(),
            topic=topic,
            limit=max(limit * 8, 16),
        )
        if not res.get("ok"):
            return []
        out = []
        file_norm = str(file_path or "").strip().replace("\\", "/")
        for item in (res.get("items") or []):
            source = str(item.get("source") or "").strip().lower()
            if source not in {"agent_task", "agent_task_negative"}:
                continue
            content = str(item.get("content") or "")
            if file_norm and file_norm not in content.replace("\\", "/"):
                continue
            out.append(item)
            if len(out) >= limit:
                break
        return out
    except Exception as exc:
        logger.warning("[agent] learned pattern retrieval failed | goal=%s file=%s error=%s", (goal or "")[:80], file_path, exc)
        return []


def _resolve_goal_context(goal: str, file_path: str = "", verify_root: str = "") -> Dict[str, Any]:
    try:
        from modules.knowledge import service as knowledge_service

        return knowledge_service.resolve_programming_goal_context(
            goal=goal,
            file_path=file_path,
            verify_root=verify_root,
        )
    except Exception as exc:
        logger.warning(
            "[agent] goal context resolve failed | goal=%s file=%s verify_root=%s error=%s",
            (goal or "")[:80],
            file_path,
            verify_root,
            exc,
        )
        return {
            "ok": False,
            "error": str(exc),
            "goal": (goal or "").strip(),
            "file_path": (file_path or "").strip(),
            "verify_root": (verify_root or "").strip(),
            "language_hints": [],
            "module_hints": [],
            "topic_hints": ["programming"],
            "verify_hints": [verify_root or "."],
            "sandbox_languages": [],
            "require_verified_apply": True,
        }


def _extract_knowledge_ids_from_note(note: str) -> list[int]:
    raw = (note or "").strip()
    if not raw:
        return []
    m = re.search(r"knowledge_ids\s*=\s*([0-9,\s]+)", raw, flags=re.IGNORECASE)
    if not m:
        return []
    ids = []
    for p in (m.group(1) or "").split(","):
        p = p.strip()
        if not p:
            continue
        try:
            v = int(p)
        except Exception:
            continue
        if v > 0:
            ids.append(v)
    return sorted(set(ids))


def _extract_sandbox_languages_from_note(note: str) -> list[str]:
    raw = (note or "").strip()
    if not raw:
        return []
    m = re.search(r"sandbox_languages\s*=\s*([a-z0-9_,\-\s]+)", raw, flags=re.IGNORECASE)
    if not m:
        return []
    out = []
    for part in str(m.group(1) or "").split(","):
        val = str(part or "").strip().lower()
        if val and val not in out:
            out.append(val)
    return out


def _retrieve_sandbox_context(*, resolver: Dict[str, Any], limit_runs: int = 6) -> Dict[str, Any]:
    languages = [str(x or "").strip().lower() for x in (resolver.get("sandbox_languages") or []) if str(x or "").strip()]
    languages = [x for x in languages if x]
    if not languages:
        return {"ok": True, "languages": [], "summary": [], "runs": [], "context": ""}
    try:
        from modules.knowledge import service as knowledge_service

        summary_res = knowledge_service.get_programming_sandbox_summary(limit=50)
        summary_items = list(summary_res.get("items") or []) if summary_res.get("ok") else []
        summary_by_lang = {str(it.get("language") or "").strip().lower(): it for it in summary_items}
        runs = []
        lines = []
        matched_summary = []
        for language in languages:
            summary = summary_by_lang.get(language)
            if summary:
                matched_summary.append(summary)
                lines.append(
                    f"- sandbox_summary {language}: pass_rate={float(summary.get('pass_rate') or 0.0):.2f}, "
                    f"runs={int(summary.get('runs') or 0)}, avg_delta={float(summary.get('avg_delta') or 0.0):.3f}, "
                    f"failure_mix={summary.get('failure_mix') or {}}"
                )
            runs_res = knowledge_service.list_programming_sandbox_runs(language=language, item_id=None, limit=limit_runs)
            if runs_res.get("ok"):
                lang_runs = list(runs_res.get("items") or [])
                runs.extend(lang_runs)
                for run in lang_runs[:3]:
                    lines.append(
                        f"- sandbox_run {language}: title={run.get('title') or '-'}, "
                        f"passed={'yes' if run.get('passed') else 'no'}, "
                        f"failure_class={run.get('failure_class') or 'none'}, "
                        f"engine={run.get('engine') or '-'}"
                    )
        return {
            "ok": True,
            "languages": languages,
            "summary": matched_summary,
            "runs": runs,
            "context": "\n".join(lines).strip(),
        }
    except Exception as exc:
        logger.warning("[agent] sandbox context retrieval failed | languages=%s error=%s", ",".join(languages), exc)
        return {"ok": False, "languages": languages, "summary": [], "runs": [], "context": "", "error": str(exc)}


def _latest_knowledge_feedback_for_task(task_id: str) -> Optional[Dict]:
    try:
        ev = event_store.list_events(db_path=_db_path(), task_id=task_id, limit=100)
        items = ev.get("items") or []
        for it in items:
            if str(it.get("event_type") or "") != "task_knowledge_feedback":
                continue
            payload = it.get("payload") if isinstance(it.get("payload"), dict) else {}
            return {
                "ts": it.get("ts"),
                "actor": it.get("actor"),
                "ok": bool(payload.get("ok")),
                "outcome": payload.get("outcome"),
                "updated": payload.get("updated"),
                "delta": payload.get("delta"),
                "knowledge_ids": payload.get("knowledge_ids"),
                "error": payload.get("error"),
            }
    except Exception as exc:
        logger.warning("[agent] latest knowledge feedback lookup failed | task_id=%s error=%s", task_id, exc)
    return None


def _safe_apply_summary(result: Dict) -> Dict:
    gate = result.get("gate") if isinstance(result, dict) else None
    preflight = result.get("preflight") if isinstance(result, dict) else None
    rollback = result.get("rollback") if isinstance(result, dict) else None
    verify_target = result.get("verify_target") if isinstance(result, dict) else None
    verify_runtime = result.get("verify_runtime") if isinstance(result, dict) else None

    gate_ok = True
    if isinstance(gate, dict) and "ok" in gate:
        gate_ok = bool(gate.get("ok"))

    preflight_ok = True
    if isinstance(preflight, dict) and "ok" in preflight:
        preflight_ok = bool(preflight.get("ok"))

    rolled_back = isinstance(rollback, dict)
    rollback_ok = True
    if isinstance(rollback, dict):
        rollback_ok = bool(rollback.get("ok"))

    verify_target_ok = True
    if isinstance(verify_target, dict) and "ok" in verify_target:
        verify_target_ok = bool(verify_target.get("ok"))

    verify_runtime_ok = True
    verify_runtime_warnings = 0
    if isinstance(verify_runtime, dict):
        if "ok" in verify_runtime:
            verify_runtime_ok = bool(verify_runtime.get("ok"))
        warnings = verify_runtime.get("warnings")
        if isinstance(warnings, list):
            verify_runtime_warnings = len(warnings)

    return {
        "gate_ok": gate_ok,
        "gate": gate if isinstance(gate, dict) else None,
        "preflight_ok": preflight_ok,
        "preflight": preflight if isinstance(preflight, dict) else None,
        "verify_target_ok": verify_target_ok,
        "verify_runtime_ok": verify_runtime_ok,
        "verify_runtime_warnings": verify_runtime_warnings,
        "verify_runtime": verify_runtime if isinstance(verify_runtime, dict) else None,
        "rollback_triggered": rolled_back,
        "rollback_ok": rollback_ok if rolled_back else None,
        "rollback": rollback if isinstance(rollback, dict) else None,
    }


def _build_task_context_note(
    *,
    base_note: str,
    knowledge_items: list[Dict[str, Any]],
    resolver: Dict[str, Any],
    failure_class: str = "",
    issue_key: str = "",
    component: str = "",
    function_hint: str = "",
    source_signal: str = "",
    improvement_mode: str = "",
    draft_strategy: str = "",
    template_name: str = "",
) -> str:
    parts = []
    existing = (base_note or "").strip()
    if existing:
        parts.append(existing)
    if knowledge_items:
        ids = [str(it.get("id")) for it in knowledge_items if it.get("id") is not None]
        if ids:
            parts.append("knowledge_ids=" + ",".join(ids))
    if isinstance(resolver, dict):
        languages = ",".join(str(x) for x in (resolver.get("language_hints") or [])[:4] if str(x or "").strip())
        modules = ",".join(str(x) for x in (resolver.get("module_hints") or [])[:4] if str(x or "").strip())
        verify_hints = ",".join(str(x) for x in (resolver.get("verify_hints") or [])[:3] if str(x or "").strip())
        sandbox_languages = ",".join(str(x) for x in (resolver.get("sandbox_languages") or [])[:4] if str(x or "").strip())
        if languages:
            parts.append("resolver_languages=" + languages)
        if modules:
            parts.append("resolver_modules=" + modules)
        if verify_hints:
            parts.append("resolver_verify=" + verify_hints)
        if sandbox_languages:
            parts.append("sandbox_languages=" + sandbox_languages)
    if failure_class:
        parts.append("failure_class=" + str(failure_class).strip())
    if issue_key:
        parts.append("issue_key=" + str(issue_key).strip())
    if component:
        parts.append("component=" + str(component).strip())
    if function_hint:
        parts.append("function_hint=" + str(function_hint).strip())
    if source_signal:
        parts.append("source_signal=" + str(source_signal).strip())
    if improvement_mode:
        parts.append("improvement_mode=" + str(improvement_mode).strip())
    if draft_strategy:
        parts.append("draft_strategy=" + str(draft_strategy).strip())
    if template_name:
        parts.append("template_name=" + str(template_name).strip())
    return " | ".join(parts)[:4000]


def _extract_note_field(note: str, key: str) -> str:
    raw = str(note or "").strip()
    field = str(key or "").strip()
    if not raw or not field:
        return ""
    match = re.search(rf"{re.escape(field)}\s*=\s*([^\|\n]+)", raw, flags=re.IGNORECASE)
    if not match:
        return ""
    return str(match.group(1) or "").strip()


def _normalize_failure_class(value: Any) -> str:
    raw = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    known = {
        "agent_guard",
        "agent_queue",
        "autodraft_json",
        "ollama_integration",
        "sandbox_tooling",
        "module_runtime",
        "apply_verify",
        "backup_restore",
        "agent_draft_quality",
        "capability_ideas",
    }
    return raw if raw in known else "module_runtime"


def _failure_class_title(failure_class: str) -> str:
    mapping = {
        "agent_guard": "Self-Improvement-Flow",
        "agent_queue": "Agent-Queue",
        "autodraft_json": "Autodraft-JSON",
        "ollama_integration": "Ollama-Integration",
        "sandbox_tooling": "Sandbox-Tooling",
        "module_runtime": "Modul-Runtime",
        "apply_verify": "Apply/Verify",
        "backup_restore": "Backup-Restore",
        "agent_draft_quality": "Agent-Draft-Qualitaet",
        "capability_ideas": "Capability Idea",
    }
    return mapping.get(_normalize_failure_class(failure_class), "Modul-Runtime")


def _self_improvement_mode_for_failure_class(failure_class: str) -> Dict[str, Any]:
    fc = _normalize_failure_class(failure_class)
    mapping: Dict[str, Dict[str, Any]] = {
        "agent_guard": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Deterministischer Guard-/Kontext-Patch fuer _verify_gate_for_task und zugehoerige Fallbacks.",
            "allow_auto_enqueue": True,
        },
        "autodraft_json": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Deterministischer Patch fuer JSON-/Parser-Fixes in der Autodraft-Kernlogik.",
            "allow_auto_enqueue": True,
        },
        "module_runtime": {
            "mode": "free_patch",
            "label": "Freier Patch",
            "description": "Freier Modell-Draft fuer lokale Runtime-/Guard-Fixes in Zielmodulen.",
            "allow_auto_enqueue": True,
        },
        "ollama_integration": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Stark eingeschraenkter Modell-Draft fuer Infrastrukturpfade mit kleinerem Kontext und Watchdog.",
            "allow_auto_enqueue": True,
        },
        "agent_queue": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Konservativer Patch fuer Queue-/Worker-Logik.",
            "allow_auto_enqueue": True,
        },
        "sandbox_tooling": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Konservativer Patch fuer Tooling-/Runner-Pfade.",
            "allow_auto_enqueue": True,
        },
        "apply_verify": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Konservativer Patch fuer Apply-/Verify- und Rollback-Pfade.",
            "allow_auto_enqueue": True,
        },
        "backup_restore": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Konservativer Patch fuer Restore-/Incident-Logik.",
            "allow_auto_enqueue": True,
        },
        "agent_draft_quality": {
            "mode": "constrained_patch",
            "label": "Begrenzter Patch",
            "description": "Konservativer Patch fuer Draft-Guarding und Qualitaetslogik.",
            "allow_auto_enqueue": True,
        },
        "capability_ideas": {
            "mode": "suggest_only",
            "label": "Nur Vorschlag",
            "description": "Keine direkte Autopatch-Ausfuehrung, erst als Ausbauidee pruefen.",
            "allow_auto_enqueue": False,
        },
    }
    return dict(mapping.get(fc, mapping["module_runtime"]))


def _extract_issue_key_from_goal(goal: str) -> str:
    text = str(goal or "").strip().lower()
    if not text:
        return ""
    mappings = (
        ("self-improvement-flow", "agent_guard:agent:self_improvement_flow"),
        ("agent-queue", "agent_queue:agent:queue"),
        ("autodraft-json", "autodraft_json:agent:autodraft_json"),
        ("ollama-integration", "ollama_integration:agent:ollama_integration"),
        ("sandbox-tooling", "sandbox_tooling:sandbox"),
        ("modul-runtime", "module_runtime:module"),
        ("apply/verify", "apply_verify:apply_verify"),
        ("backup-restore", "backup_restore:backup_restore"),
        ("agent-draft-qualitaet", "agent_draft_quality:agent:draft_quality"),
    )
    for marker, value in mappings:
        if marker in text:
            return value
    return ""


def _active_self_improvement_issue_keys() -> set[str]:
    active: set[str] = set()
    for status in ("queued", "running"):
        try:
            items = repo.list_goal_queue_items(db_path=_db_path(), status=status, limit=500)
        except Exception:
            items = []
        for item in items or []:
            key = _extract_issue_key_from_goal(item.get("goal") or "")
            if key:
                active.add(key)
    return active


def _active_self_improvement_failure_classes() -> set[str]:
    out: set[str] = set()
    for issue_key in _active_self_improvement_issue_keys():
        if ":" in issue_key:
            out.add(issue_key.split(":", 1)[0])
    return out


def _verify_root_covers_file(*, file_path: str, verify_root: str) -> bool:
    file_norm = str(file_path or "").strip().replace("\\", "/").strip("/")
    verify_norm = str(verify_root or "").strip().replace("\\", "/").strip("/")
    if not file_norm or not verify_norm:
        return False
    if verify_norm == ".":
        return True
    return file_norm == verify_norm or file_norm.startswith(verify_norm + "/")


def _scan_recent_component_log_failures(*, limit_lines: int = 1500) -> list[Dict[str, Any]]:
    log_path = os.path.join(_assistant_root(), "logs", "system.log")
    if not os.path.isfile(log_path):
        return []
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as handle:
            lines = handle.readlines()[-max(50, min(int(limit_lines or 1500), 5000)) :]
    except Exception as exc:
        logger.warning("[agent] log scan failed | error=%s", exc)
        return []

    grouped: Dict[str, Dict[str, Any]] = {}
    for raw_line in lines:
        line = str(raw_line or "").strip()
        if not line:
            continue
        upper = line.upper()
        if " - ERROR - " not in upper and " - WARNING - " not in upper:
            continue
        failure_class = ""
        component = ""
        title_target = ""
        goal_target = ""
        verify_root = "."
        file_path = ""
        function_hint = ""
        root_cause_hint = ""
        lowered = line.lower()
        if "[agent-queue]" in lowered or "queue paused" in lowered:
            failure_class = "agent_queue"
            component = "agent"
            title_target = "Agent-Queue"
            goal_target = "modules/agent/service.py"
            verify_root = "modules/agent"
            file_path = "modules/agent/service.py"
            function_hint = "_goal_queue_worker"
            root_cause_hint = "Wiederkehrender Queue-/Worker-Fehler im Systemlog."
        elif "[agent]" in lowered and ("ranked knowledge context" in lowered or "verify_root" in lowered or "planned', got 'running'" in lowered):
            failure_class = "agent_guard"
            component = "agent"
            title_target = "Self-Improvement-Flow"
            goal_target = "modules/agent/service.py"
            verify_root = "modules/agent"
            file_path = "modules/agent/service.py"
            function_hint = "_verify_gate_for_task"
            root_cause_hint = "Guard-/Kontext-Fehler erscheint direkt im Systemlog."
        elif "ollama" in lowered and ("/api/chat" in lowered or "/api/generate" in lowered or "request failed" in lowered):
            failure_class = "ollama_integration"
            component = "agent"
            title_target = "Ollama-Integration"
            goal_target = "modules/agent/autodraft.py"
            verify_root = "modules/agent"
            file_path = "modules/agent/autodraft.py"
            function_hint = "ollama_autodraft/_post_with_fallback"
            root_cause_hint = "Ollama-Endpoint oder Antwortpfad erzeugt wiederkehrende Log-Fehler."
        elif "[knowledge]" in lowered or "sandbox" in lowered or "bootstrap" in lowered:
            failure_class = "sandbox_tooling"
            component = "knowledge"
            title_target = "Sandbox-Tooling"
            goal_target = "modules/knowledge/sandbox_eval.py"
            verify_root = "modules/knowledge"
            file_path = "modules/knowledge/sandbox_eval.py"
            function_hint = "_run_external_check_isolated"
            root_cause_hint = "Knowledge-/Sandbox-Warnungen erscheinen wiederholt im Log."
        if not failure_class:
            continue
        issue_key = _build_issue_key(failure_class=failure_class, target_key=goal_target or file_path or component)
        item = grouped.setdefault(
            issue_key,
            {
                "issue_key": issue_key,
                "failure_class": failure_class,
                "component": component,
                "title_target": title_target,
                "goal_target": goal_target,
                "verify_root": verify_root,
                "file_path": file_path,
                "function_hint": function_hint,
                "source_signal": "log_signal",
                "root_cause_hint": root_cause_hint,
                "count": 0,
                "last_error": "",
            },
        )
        item["count"] += 1
        item["last_error"] = line
    return list(grouped.values())


def _derive_self_improvement_metadata_from_goal(*, goal: str, file_path: str = "", verify_root: str = "") -> Dict[str, Any]:
    text = str(goal or "").strip()
    lowered = text.lower()
    issue_key = _extract_issue_key_from_goal(text)
    failure_class = "module_runtime"
    component = "module"
    function_hint = ""
    source_signal = "task_failure"
    if issue_key.startswith("agent_guard:"):
        failure_class = "agent_guard"
        component = "agent"
        function_hint = "_verify_gate_for_task"
    elif issue_key.startswith("agent_queue:"):
        failure_class = "agent_queue"
        component = "agent"
        function_hint = "_goal_queue_worker"
    elif issue_key.startswith("autodraft_json:"):
        failure_class = "autodraft_json"
        component = "agent"
        function_hint = "ollama_autodraft/_extract_json_payload"
    elif issue_key.startswith("ollama_integration:"):
        failure_class = "ollama_integration"
        component = "agent"
        function_hint = "ollama_autodraft/_post_with_fallback"
    elif issue_key.startswith("sandbox_tooling:") or "sandbox-tooling" in lowered:
        failure_class = "sandbox_tooling"
        component = "knowledge"
        function_hint = "_run_external_check_isolated"
        source_signal = "sandbox_failure"
    elif issue_key.startswith("apply_verify:"):
        failure_class = "apply_verify"
        component = "agent"
        function_hint = "apply_task/_build_post_apply_review"
    elif issue_key.startswith("backup_restore:"):
        failure_class = "backup_restore"
        component = "agent"
        function_hint = "_restore_project_backup_files"
        source_signal = "restore_incident"
    elif issue_key.startswith("agent_draft_quality:") or "draft-qualitaet" in lowered:
        failure_class = "agent_draft_quality"
        component = "agent"
        function_hint = "ollama_autodraft/_is_weak_or_noop_draft"
    elif str(file_path or "").replace("\\", "/").endswith("__init__.py"):
        function_hint = "module_init/start"

    if not issue_key:
        target_key = str(file_path or verify_root or "general").strip().replace("\\", "/") or "general"
        issue_key = _build_issue_key(failure_class=failure_class, target_key=target_key)
    return {
        "issue_key": issue_key,
        "failure_class": _normalize_failure_class(failure_class),
        "component": component,
        "function_hint": function_hint,
        "source_signal": source_signal,
    }


def _build_prompt_knowledge_context(knowledge: Dict[str, Any]) -> str:
    if not isinstance(knowledge, dict):
        return ""
    items = list(knowledge.get("items") or [])
    if not items:
        return str(knowledge.get("context") or "")

    selected = []
    for item in items:
        sandbox = item.get("sandbox_latest") if isinstance(item.get("sandbox_latest"), dict) else None
        if sandbox and sandbox.get("passed") is False:
            continue
        selected.append(item)
        if len(selected) >= 3:
            break
    if not selected:
        selected = items[:2]

    lines = []
    for idx, it in enumerate(selected, start=1):
        title = str(it.get("title") or "").strip() or "knowledge item"
        trust = float(it.get("trust_score") or 0.0)
        rank = float(it.get("rank_score") or 0.0)
        status = str(it.get("status") or "raw").strip() or "raw"
        source_url = str(it.get("source_url") or "").strip()
        sandbox = it.get("sandbox_latest") if isinstance(it.get("sandbox_latest"), dict) else None
        line = f"{idx}. [id={it.get('id')}] {title} (status={status}, trust={trust:.2f}, rank={rank:.2f})"
        if sandbox:
            line += f" | sandbox={sandbox.get('language') or '?'}:{'pass' if sandbox.get('passed') else 'fail'}"
            if sandbox.get("failure_class"):
                line += f":{sandbox.get('failure_class')}"
        if source_url:
            line += f" | {source_url}"
        content = str(it.get("content") or "").strip()
        if content:
            if len(content) > 220:
                content = content[:220].rstrip() + "..."
            line += f"\n   summary: {content}"
        lines.append(line)
    blocks = []
    learned = []
    negative = []
    for it in items:
        source = str(it.get("source") or "").strip().lower()
        if source == "agent_task_negative":
            negative.append(it)
        elif source == "agent_task":
            learned.append(it)
        if len(learned) >= 2 and len(negative) >= 2:
            break
    if learned:
        learned_lines = []
        for idx, it in enumerate(learned, start=1):
            title = str(it.get("title") or "").strip() or "learned pattern"
            content = str(it.get("content") or "").strip()
            if len(content) > 260:
                content = content[:260].rstrip() + "..."
            learned_lines.append(f"{idx}. {title}\n   pattern: {content}")
        blocks.append("LEARNED PATTERNS:\n" + "\n".join(learned_lines))
    if negative:
        negative_lines = []
        for idx, it in enumerate(negative, start=1):
            title = str(it.get("title") or "").strip() or "failed pattern"
            content = str(it.get("content") or "").strip()
            if len(content) > 260:
                content = content[:260].rstrip() + "..."
            negative_lines.append(f"{idx}. {title}\n   avoid: {content}")
        blocks.append("AVOID THESE FAILED PATTERNS:\n" + "\n".join(negative_lines))
    blocks.append("RELEVANT KNOWLEDGE:\n" + "\n".join(lines))
    return "\n\n".join(blocks)


def _build_self_improvement_focus_context(*, failure_class: str, function_hint: str, file_path: str) -> str:
    fc = _normalize_failure_class(failure_class)
    hint = str(function_hint or "").strip()
    target_file = str(file_path or "").strip()
    focus_lines = [
        "SELF-IMPROVEMENT FOCUS:",
        f"- target_file: {target_file or '-'}",
    ]
    if hint:
        focus_lines.append(f"- target_function_hint: {hint}")
    if fc == "agent_guard":
        focus_lines.extend(
            [
                "- expected_fix_area: _verify_gate_for_task oder direkt zugehoerige Guard-/Knowledge-/Sandbox-Helfer",
                "- avoid: queue state resets, stop events, kosmetische Status- oder Runtime-Aenderungen",
            ]
        )
    elif fc == "ollama_integration":
        focus_lines.extend(
            [
                "- expected_fix_area: _candidate_ollama_urls oder Request-/Response-Fallback in ollama_autodraft",
                "- allowed_patch_shape: kleine lokale Aenderung an URL-Kandidaten, Fallback-Reihenfolge, timeout-/error-handling oder response parsing",
                "- avoid: leere replace_text-Bloecke, kaputte Funktionssignaturen, irrelevante Prompt-Texte",
                "- avoid: nur Prompt-/String-Aenderungen ohne Endpoint-, Payload- oder Error-Handling-Fix",
                "- patch_example_1: erweitere _candidate_ollama_urls um robustere Basispfad-Normalisierung oder bessere Deduplizierung",
                "- patch_example_2: haerte _request_model_json_direct gegen einen einzelnen Endpoint-Fehler, ohne die restliche Fallback-Kette zu zerbrechen",
                "- patch_example_3: verbessere response_mode/content-Extraktion lokal statt globale Logik umzubauen",
            ]
        )
    elif fc == "autodraft_json":
        focus_lines.extend(
            [
                "- expected_fix_area: _extract_json_object, _extract_balanced_json_candidate, _try_parse_json_object oder response_format/payload-Handling",
                "- avoid: nur System-/Prompt-Strings veraendern ohne Parser-Logik zu verbessern",
            ]
        )
    elif fc == "agent_queue":
        focus_lines.extend(
            [
                "- expected_fix_area: queue worker, retry/claim/update Pfade",
                "- avoid: unrelated module or prompt changes",
            ]
        )
    return "\n".join(focus_lines)


def _matches_suggestion_filters(item: Dict[str, Any], *, kinds: set[str] | None, min_priority: float) -> bool:
    if not isinstance(item, dict):
        return False
    kind = str(item.get("kind") or "").strip().lower()
    priority = float(item.get("priority") or 0.0)
    if kinds and kind not in kinds:
        return False
    if priority < min_priority:
        return False
    return True


def _history_success_like_count(bucket: Dict[str, Any]) -> int:
    if not isinstance(bucket, dict):
        return 0
    good_statuses = ("waiting_approval", "approved", "done", "done_with_warnings", "applied_with_errors")
    return sum(int(bucket.get(status) or 0) for status in good_statuses)


def _preferred_strategy_name_for_failure_class(failure_class: str) -> str:
    mapping = {
        "agent_guard": "agent_guard_context_fallback",
        "autodraft_json": "autodraft_json_parser_hardening",
        "ollama_integration": "ollama_candidate_urls_base_normalization",
    }
    return str(mapping.get(_normalize_failure_class(failure_class), "")).strip()


def _history_signal_for_suggestion(
    *,
    failure_class: str,
    improvement_mode: str,
    stats: Dict[str, Any],
) -> Dict[str, Any]:
    data = stats if isinstance(stats, dict) else {}
    by_mode = data.get("by_mode") if isinstance(data.get("by_mode"), dict) else {}
    by_failure_class = data.get("by_failure_class") if isinstance(data.get("by_failure_class"), dict) else {}
    by_strategy = data.get("by_strategy") if isinstance(data.get("by_strategy"), dict) else {}
    preferred_strategy = _preferred_strategy_name_for_failure_class(failure_class)
    strategy_bucket = by_strategy.get(preferred_strategy) if preferred_strategy else None
    class_bucket = by_failure_class.get(_normalize_failure_class(failure_class)) if failure_class else None
    mode_bucket = by_mode.get(str(improvement_mode or "").strip()) if improvement_mode else None
    bucket = None
    source = "none"
    if isinstance(strategy_bucket, dict) and int(strategy_bucket.get("total") or 0) > 0:
        bucket = strategy_bucket
        source = "strategy"
    elif isinstance(class_bucket, dict) and int(class_bucket.get("total") or 0) > 0:
        bucket = class_bucket
        source = "failure_class"
    else:
        bucket = mode_bucket
        source = "mode" if isinstance(mode_bucket, dict) else "none"
    if not isinstance(bucket, dict):
        return {"total": 0, "success_like": 0, "success_ratio": None, "health": "unknown", "source": "none"}
    total = int(bucket.get("total") or 0)
    success_like = _history_success_like_count(bucket)
    ratio = (float(success_like) / float(total)) if total > 0 else None
    health = "unknown"
    if source == "strategy" and ratio is not None and total > 0:
        recent_total = int(bucket.get("recent_total") or 0)
        recent_ratio_raw = bucket.get("recent_success_ratio")
        recent_ratio = float(recent_ratio_raw) if recent_ratio_raw is not None else None
        if recent_total >= 2 and recent_ratio is not None and recent_ratio >= 1.0:
            health = "good"
        elif ratio >= 1.0:
            health = "good"
        elif ratio >= 0.5:
            health = "mixed"
        else:
            health = "poor"
    elif total >= 5 and ratio is not None:
        if ratio < 0.20:
            health = "poor"
        elif ratio < 0.45:
            health = "mixed"
        else:
            health = "good"
    elif total > 0:
        health = "limited"
    return {
        "total": total,
        "success_like": success_like,
        "success_ratio": ratio,
        "health": health,
        "source": source,
        "strategy_name": preferred_strategy if source == "strategy" else "",
        "recent_total": int(bucket.get("recent_total") or 0) if source == "strategy" else 0,
        "recent_success_ratio": bucket.get("recent_success_ratio") if source == "strategy" else None,
    }


def _attach_self_improvement_flags(items: list[Dict[str, Any]], *, stats: Dict[str, Any] | None = None) -> list[Dict[str, Any]]:
    out: list[Dict[str, Any]] = []
    for item in items or []:
        enriched = dict(item)
        priority = float(enriched.get("priority") or 0.0)
        confidence = float(enriched.get("confidence") or 0.0)
        kind = str(enriched.get("kind") or "").strip().lower()
        failure_class = _normalize_failure_class(enriched.get("failure_class") or ((enriched.get("evidence") or {}).get("failure_class")))
        mode_meta = _self_improvement_mode_for_failure_class(failure_class)
        mode = "observe"
        if kind in {"task_failures", "backup_restore", "queue_guard", "agent_draft_quality"}:
            mode = "fix_now"
        elif kind == "sandbox_quality":
            failure_mix = enriched.get("evidence", {}).get("failure_mix") if isinstance(enriched.get("evidence"), dict) else {}
            if isinstance(failure_mix, dict) and failure_mix:
                mode = "fix_now"
            else:
                mode = "observe"
        elif kind in {"capability_ideas", "knowledge_refresh"}:
            mode = "suggest_build"
        enriched["suggestion_mode"] = mode
        enriched["improvement_mode"] = mode_meta.get("mode") or "free_patch"
        enriched["improvement_mode_label"] = mode_meta.get("label") or "Freier Patch"
        enriched["improvement_mode_description"] = mode_meta.get("description") or ""
        history = _history_signal_for_suggestion(
            failure_class=failure_class,
            improvement_mode=str(enriched.get("improvement_mode") or ""),
            stats=stats or {},
        )
        enriched["history_signal"] = history
        strategy_ready = bool(
            history.get("source") == "strategy"
            and str(history.get("health") or "").strip().lower() == "good"
        )
        enriched["strategy_ready"] = strategy_ready
        auto_enqueue = (
            mode == "fix_now"
            and bool(mode_meta.get("allow_auto_enqueue"))
            and priority >= 85.0
            and confidence >= 0.75
        )
        if history.get("health") == "poor":
            auto_enqueue = False
            enriched["auto_enqueue_reason"] = "historisch sehr schwache Erfolgsquote fuer diese Fehlerklasse/diesen Modus"
        elif history.get("health") == "mixed":
            auto_enqueue = False
            enriched["auto_enqueue_reason"] = "historisch gemischte Erfolgsquote, daher erst manuell bestaetigen"
        elif history.get("health") == "limited":
            enriched["auto_enqueue_reason"] = "nur wenige historische Daten vorhanden"
        elif strategy_ready:
            enriched["auto_enqueue_reason"] = (
                "deterministische Strategie historisch stabil"
                + (f" ({history.get('strategy_name')})" if history.get("strategy_name") else "")
            )
        enriched["auto_enqueue_recommended"] = auto_enqueue
        out.append(enriched)
    return out


def _short_reason_text(value: Any, *, max_len: int = 120) -> str:
    text = " ".join(str(value or "").strip().split())
    if len(text) <= max_len:
        return text
    return text[: max(20, max_len - 3)].rstrip() + "..."


def _extract_error_hint_from_goal(goal: str) -> str:
    text = str(goal or "").strip()
    if not text:
        return ""
    for pattern in (r"Ursache fuer '([^']+)'", r'Ursache fuer "([^"]+)"'):
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return _short_reason_text(match.group(1), max_len=160)
    return ""


def _is_internal_draft_failure_error(error_text: Any) -> bool:
    text = str(error_text or "").strip().lower()
    if not text:
        return False
    draft_markers = (
        "proposal creation failed:",
        "unsafe disable-only draft",
        "cosmetic module status relabel without root-cause fix",
        "find_text too generic",
        "assignment draft is too partial",
        "find_text too short",
        "empty find_text",
        "no-op draft",
        "module status string tweak is too small",
    )
    return any(marker in text for marker in draft_markers)


def _infer_function_hint_for_failure(*, failure_class: str, error_text: str, file_path: str) -> str:
    error_lower = str(error_text or "").strip().lower()
    file_norm = str(file_path or "").strip().replace("\\", "/")
    fc = _normalize_failure_class(failure_class)
    if fc == "agent_guard":
        if "ranked knowledge context" in error_lower or "missing knowledge_ids" in error_lower:
            return "_verify_gate_for_task"
        if "verify_root" in error_lower:
            return "_verify_gate_for_task"
        if "no matching file/task for goal" in error_lower:
            return "create_tasks_from_goal_plan"
        if "planned', got 'running'" in error_lower or "status 'running'" in error_lower:
            return "run_task_pipeline/autodraft_task"
        return "run_task_pipeline"
    if fc == "agent_queue":
        return "_goal_queue_worker"
    if fc == "autodraft_json":
        return "ollama_autodraft/_extract_json_payload"
    if fc == "ollama_integration":
        return "ollama_autodraft/_post_with_fallback"
    if fc == "sandbox_tooling":
        return "_run_external_check_isolated"
    if fc == "apply_verify":
        return "apply_task/_build_post_apply_review"
    if fc == "backup_restore":
        return "_restore_project_backup_files"
    if file_norm.endswith("__init__.py"):
        return "module_init/start"
    return ""


def _build_issue_key(*, failure_class: str, target_key: str) -> str:
    fc = _normalize_failure_class(failure_class)
    target = str(target_key or "").strip().lower().replace("\\", "/")
    return f"{fc}:{target or 'general'}"


def _classify_self_improvement_failure_target(*, task: Dict[str, Any], last_error: str) -> Dict[str, Any]:
    error_text = str(last_error or "").strip()
    error_lower = error_text.lower()
    file_path = str(task.get("file_path") or "").strip()
    verify_root = str(task.get("verify_root") or ".").strip()

    if (
        "task has no ranked knowledge context attached" in error_lower
        or "missing knowledge_ids" in error_lower
        or "verify_root too broad" in error_lower
        or "missing verify_root" in error_lower
        or "missing file_path" in error_lower
        or "no matching file/task for goal" in error_lower
        or "task status must be 'planned', got 'running'" in error_lower
        or "task is in status 'running'" in error_lower
    ):
        failure_class = "agent_guard"
        target_key = "agent:self_improvement_flow"
        return {
            "target_key": target_key,
            "issue_key": _build_issue_key(failure_class=failure_class, target_key=target_key),
            "failure_class": failure_class,
            "component": "agent",
            "title_target": "Self-Improvement-Flow",
            "goal_target": "agent self-improvement flow",
            "verify_root": "modules/agent",
            "file_path": "modules/agent/service.py",
            "function_hint": _infer_function_hint_for_failure(failure_class=failure_class, error_text=error_text, file_path=file_path),
            "source_signal": "task_failure",
            "reason_scope": "agent_guard_or_context",
            "root_cause_hint": "Guard, Kontextauflösung oder Task/Goal-Mapping greift nicht stabil genug.",
        }

    if "model output is not valid json" in error_lower or "json decode" in error_lower:
        failure_class = "autodraft_json"
        target_key = "agent:autodraft_json"
        return {
            "target_key": target_key,
            "issue_key": _build_issue_key(failure_class=failure_class, target_key=target_key),
            "failure_class": failure_class,
            "component": "agent",
            "title_target": "Autodraft-JSON",
            "goal_target": "agent autodraft json parsing und modellantwort-handling",
            "verify_root": "modules/agent",
            "file_path": "modules/agent/autodraft.py",
            "function_hint": _infer_function_hint_for_failure(failure_class=failure_class, error_text=error_text, file_path=file_path),
            "source_signal": "task_failure",
            "reason_scope": "agent_autodraft_json",
            "root_cause_hint": "Modellantwort wird nicht robust genug in gueltiges JSON ueberfuehrt.",
        }

    if "ollama request failed" in error_lower or "/api/chat" in error_lower or "/api/generate" in error_lower:
        failure_class = "ollama_integration"
        target_key = "agent:ollama_integration"
        return {
            "target_key": target_key,
            "issue_key": _build_issue_key(failure_class=failure_class, target_key=target_key),
            "failure_class": failure_class,
            "component": "agent",
            "title_target": "Ollama-Integration",
            "goal_target": "agent und ollama integration",
            "verify_root": "modules/agent",
            "file_path": "modules/agent/autodraft.py",
            "function_hint": _infer_function_hint_for_failure(failure_class=failure_class, error_text=error_text, file_path=file_path),
            "source_signal": "task_failure",
            "reason_scope": "agent_ollama_integration",
            "root_cause_hint": "Ollama-Request, Endpoint-Fallback oder Startzustand ist inkonsistent.",
        }

    target = file_path or verify_root or "."
    target_name = os.path.basename(target.replace("\\", "/")) or str(target)
    failure_class = "module_runtime"
    return {
        "target_key": target,
        "issue_key": _build_issue_key(failure_class=failure_class, target_key=target),
        "failure_class": failure_class,
        "component": "module",
        "title_target": target_name,
        "goal_target": target,
        "verify_root": verify_root,
        "file_path": file_path,
        "function_hint": _infer_function_hint_for_failure(failure_class=failure_class, error_text=error_text, file_path=file_path),
        "source_signal": "task_failure",
        "reason_scope": "target_file",
        "root_cause_hint": "Wiederkehrender Laufzeit-/Guard-Fehler in der Zielkomponente.",
    }


def list_project_backups(limit: int = 50) -> Dict[str, Any]:
    lim = max(1, min(int(limit or 50), 200))
    items = []
    for zip_path in _list_project_backups()[:lim]:
        manifest = _read_backup_manifest(zip_path)
        try:
            size_bytes = os.path.getsize(zip_path)
        except Exception:
            size_bytes = 0
        items.append(
            {
                "path": zip_path,
                "name": os.path.basename(zip_path),
                "size_bytes": size_bytes,
                "created_at": manifest.get("created_at"),
                "task_id": manifest.get("task_id"),
                "goal": manifest.get("goal"),
                "file_path": manifest.get("file_path"),
                "verify_root": manifest.get("verify_root"),
                "manifest": manifest,
            }
        )
    return {"ok": True, "items": items, "count": len(items)}


def _create_restore_learning_entry(*, backup: Dict[str, Any], task: Dict[str, Any] | None, reason: str, notes: str) -> Dict[str, Any]:
    try:
        from modules.knowledge import service as knowledge_service

        title = "Backup restore learning: " + (str(backup.get("file_path") or backup.get("goal") or "phoenix change")[:140])
        topic = "agent"
        if task:
            resolver = _resolve_goal_context(
                goal=task.get("goal") or "",
                file_path=task.get("file_path") or "",
                verify_root=task.get("verify_root") or "",
            )
            topic = (
                ((resolver.get("module_hints") or [None])[0])
                or ((resolver.get("language_hints") or [None])[0])
                or "agent"
            )
        content = (
            "Phoenix backup restore incident\n"
            f"reason: {reason}\n"
            f"notes: {notes}\n"
            f"backup_path: {backup.get('path') or ''}\n"
            f"task_id: {(task or {}).get('task_id') or backup.get('task_id') or ''}\n"
            f"goal: {(task or {}).get('goal') or backup.get('goal') or ''}\n"
            f"file_path: {(task or {}).get('file_path') or backup.get('file_path') or ''}\n"
            f"verify_root: {(task or {}).get('verify_root') or backup.get('verify_root') or ''}\n"
            f"last_error: {(task or {}).get('last_error') or ''}\n"
            "lesson: a restore was necessary; avoid repeating this change pattern without stronger verification.\n"
        )
        return knowledge_service.add_programming_knowledge(
            topic=topic,
            title=title,
            content=content,
            tags="backup_restore,self_improvement,agent_task,rollback",
            source="backup_restore",
            source_url=None,
            quality=0.8,
        )
    except Exception as exc:
        logger.warning("[agent-backup] learning entry failed | error=%s", exc)
        return {"ok": False, "error": str(exc)}


def _insert_backup_incident(
    *,
    backup_path: str,
    task_id: str,
    restore_reason: str,
    root_cause: str,
    corrective_goal: str,
    created_by: str,
    notes: str,
) -> int:
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute(
            """
            INSERT INTO agent_backup_incidents (
                ts, backup_path, task_id, restore_reason, root_cause, corrective_goal, created_by, notes, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (_utc_now(), backup_path, task_id or None, restore_reason, root_cause, corrective_goal, created_by, notes, "open"),
        )
        con.commit()
        return int(cur.lastrowid or 0)
    finally:
        con.close()


def list_backup_restore_incidents(limit: int = 20) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 20), 200))
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT id, ts, backup_path, task_id, restore_reason, root_cause, corrective_goal, created_by, notes, status
            FROM agent_backup_incidents
            ORDER BY id DESC
            LIMIT ?
            """,
            (lim,),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows], "count": len(rows)}
    finally:
        con.close()


def set_backup_restore_incident_status(
    incident_id: int,
    *,
    status: str,
    actor: str = "dashboard",
) -> Dict[str, Any]:
    init_db()
    incident_int = int(incident_id or 0)
    next_status = str(status or "").strip().lower()
    if incident_int <= 0:
        return {"ok": False, "error": "incident_id must be a positive integer"}
    if next_status not in {"open", "resolved"}:
        return {"ok": False, "error": "status must be 'open' or 'resolved'"}

    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            """
            SELECT id, task_id, status
            FROM agent_backup_incidents
            WHERE id = ?
            """,
            (incident_int,),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "incident not found"}

        current_status = str(row["status"] or "").strip().lower()
        if current_status != next_status:
            con.execute(
                "UPDATE agent_backup_incidents SET status = ? WHERE id = ?",
                (next_status, incident_int),
            )
            con.commit()

        updated = con.execute(
            """
            SELECT id, ts, backup_path, task_id, restore_reason, root_cause, corrective_goal, created_by, notes, status
            FROM agent_backup_incidents
            WHERE id = ?
            """,
            (incident_int,),
        ).fetchone()
    finally:
        con.close()

    task_id = str(updated["task_id"] or "").strip() if updated else ""
    if task_id:
        _event(
            task_id,
            "task_backup_incident_status_changed",
            actor,
            {"incident_id": incident_int, "status": next_status},
        )
    return {"ok": True, "item": dict(updated) if updated else None}


def report_backup_restored(
    *,
    backup_path: str,
    reason: str,
    actor: str = "dashboard",
    notes: str = "",
    auto_enqueue: bool = True,
    model: str | None = None,
    ollama_url: str | None = None,
) -> Dict[str, Any]:
    init_db()
    path = os.path.abspath(str(backup_path or "").strip())
    if not path:
        return {"ok": False, "error": "backup_path is required"}
    backup_root = os.path.abspath(_backup_root())
    if not os.path.isfile(path):
        return {"ok": False, "error": "backup not found"}
    if os.path.commonpath([path, backup_root]) != backup_root:
        return {"ok": False, "error": "backup path outside backup root"}

    manifest = _read_backup_manifest(path)
    task = None
    task_id = str(manifest.get("task_id") or "").strip()
    if task_id:
        task = _get_task_row(task_id)

    root_cause_parts = [str(reason or "").strip()]
    if task:
        if task.get("last_error"):
            root_cause_parts.append("last_error=" + str(task.get("last_error")))
        if task.get("file_path"):
            root_cause_parts.append("file=" + str(task.get("file_path")))
        if task.get("verify_root"):
            root_cause_parts.append("verify_root=" + str(task.get("verify_root")))
    root_cause = " | ".join([x for x in root_cause_parts if x])[:2000]

    target = (task or {}).get("file_path") or manifest.get("file_path") or "phoenix"
    corrective_goal = f"{target} nach backup restore stabilisieren und Fehlerursache dauerhaft beheben"
    incident_id = _insert_backup_incident(
        backup_path=path,
        task_id=task_id,
        restore_reason=str(reason or "").strip(),
        root_cause=root_cause,
        corrective_goal=corrective_goal,
        created_by=actor,
        notes=str(notes or "").strip(),
    )
    learning = _create_restore_learning_entry(
        backup={"path": path, **manifest},
        task=task,
        reason=str(reason or "").strip(),
        notes=str(notes or "").strip(),
    )
    queue_res = None
    if auto_enqueue:
        queue_res = enqueue_goal_queue(goals=[corrective_goal], phase="ship", max_attempts=2, created_by=actor)
        if queue_res.get("ok") and model:
            start_goal_queue(model=model, ollama_url=ollama_url or "", actor=actor)
    if task_id:
        _event(
            task_id,
            "task_backup_restored",
            actor,
            {
                "backup_path": path,
                "reason": reason,
                "root_cause": root_cause,
                "corrective_goal": corrective_goal,
                "incident_id": incident_id,
            },
        )
    return {
        "ok": True,
        "incident_id": incident_id,
        "backup": {"path": path, "manifest": manifest},
        "task": task,
        "root_cause": root_cause,
        "corrective_goal": corrective_goal,
        "learning": learning,
        "queue": queue_res,
    }


def execute_backup_restore(
    *,
    backup_path: str,
    reason: str,
    actor: str = "dashboard",
    notes: str = "",
    auto_enqueue: bool = True,
    model: str | None = None,
    ollama_url: str | None = None,
) -> Dict[str, Any]:
    restore_res = _restore_project_backup_files(backup_path=backup_path, actor=actor)
    if not restore_res.get("ok"):
        return restore_res
    report_res = report_backup_restored(
        backup_path=backup_path,
        reason=reason,
        actor=actor,
        notes=notes,
        auto_enqueue=auto_enqueue,
        model=model,
        ollama_url=ollama_url,
    )
    if not report_res.get("ok"):
        return {
            "ok": False,
            "error": report_res.get("error") or "restore report failed",
            "restore": restore_res,
            "report": report_res,
        }
    return {
        "ok": True,
        "restore": restore_res,
        "report": report_res,
        "incident_id": report_res.get("incident_id"),
        "corrective_goal": report_res.get("corrective_goal"),
        "queue": report_res.get("queue"),
        "learning": report_res.get("learning"),
    }


def _verify_gate_for_task(task: Dict[str, Any], *, phase: str) -> Dict[str, Any]:
    file_path = str(task.get("file_path") or "").strip().replace("\\", "/")
    verify_root = str(task.get("verify_root") or "").strip().replace("\\", "/")
    status = str(task.get("status") or "").strip().lower()
    if not file_path:
        return {"ok": False, "error": "task has no file_path", "reason": "missing file_path"}
    if not verify_root:
        return {"ok": False, "error": "task has no verify_root", "reason": "missing verify_root"}

    if verify_root == "." and file_path.startswith(("modules/", "templates/", "static/")):
        return {
            "ok": False,
            "error": f"task verify_root too broad for target '{file_path}'",
            "reason": "verify_root too broad",
            "file_path": file_path,
            "verify_root": verify_root,
        }

    if phase == "ship" and status not in {"planned"}:
        note_text = task.get("note") or ""
        knowledge_ids = _extract_knowledge_ids_from_note(note_text)
        sandbox_languages = _extract_sandbox_languages_from_note(note_text)
        if not sandbox_languages:
            resolver = _resolve_goal_context(
                goal=task.get("goal") or "",
                file_path=file_path,
                verify_root=verify_root,
            )
            sandbox_languages = list(resolver.get("sandbox_languages") or resolver.get("language_hints") or [])
        has_sandbox_context = False
        if sandbox_languages:
            sandbox_ctx = _retrieve_sandbox_context(resolver={"sandbox_languages": sandbox_languages}, limit_runs=4)
            has_sandbox_context = bool((sandbox_ctx.get("summary") or []) or (sandbox_ctx.get("runs") or []))
        if not knowledge_ids and not has_sandbox_context:
            return {
                "ok": False,
                "error": "task has no ranked knowledge context attached",
                "reason": "missing knowledge_ids and sandbox context",
                "file_path": file_path,
                "verify_root": verify_root,
            }

    return {"ok": True, "file_path": file_path, "verify_root": verify_root}


def _store_learning_pattern(
    *,
    task: Dict[str, Any],
    result: Dict[str, Any] | None,
    final_status: str,
    review: Dict[str, Any] | None = None,
    failure_class: str = "",
    error_text: str = "",
) -> Dict[str, Any]:
    learn_positive = final_status in {"done", "done_with_warnings"} and (review or {}).get("state") not in {"regressed", "new_failures_other_error"}
    learn_negative = bool(error_text) or (review or {}).get("state") in {"regressed", "new_failures_other_error"}
    if not learn_positive and not learn_negative:
        return {"ok": True, "skipped": True, "reason": "final status not learnable"}
    try:
        from modules.knowledge import service as knowledge_service

        resolver = _resolve_goal_context(
            goal=task.get("goal") or "",
            file_path=task.get("file_path") or "",
            verify_root=task.get("verify_root") or "",
        )
        topic = (
            ((resolver.get("language_hints") or [None])[0])
            or ((resolver.get("module_hints") or [None])[0])
            or "programming"
        )
        safe_apply = _safe_apply_summary(result if isinstance(result, dict) else {})
        note = str(task.get("note") or "")
        task_failure_class = _normalize_failure_class(failure_class or _extract_note_field(note, "failure_class") or "module_runtime")
        function_hint = _extract_note_field(note, "function_hint") or ""
        review_state = str((review or {}).get("state") or "").strip()
        pattern_kind = "successful" if learn_positive and not learn_negative else ("negative" if learn_negative and not learn_positive else "mixed")
        title_prefix = {
            "successful": "Agent pattern",
            "negative": "Agent anti-pattern",
            "mixed": "Agent pattern review",
        }.get(pattern_kind, "Agent pattern")
        title = title_prefix + ": " + str(task.get("goal") or task.get("file_path") or "safe change")[:140]
        content = (
            f"Phoenix {pattern_kind} self-improvement pattern\n"
            f"goal: {task.get('goal') or ''}\n"
            f"file_path: {task.get('file_path') or ''}\n"
            f"verify_root: {task.get('verify_root') or ''}\n"
            f"failure_class: {task_failure_class}\n"
            f"function_hint: {function_hint}\n"
            f"status: {final_status}\n"
            f"review_state: {review_state}\n"
            f"error_text: {error_text}\n"
            f"note: {note}\n"
            f"gate_ok: {safe_apply.get('gate_ok')}\n"
            f"preflight_ok: {safe_apply.get('preflight_ok')}\n"
            f"verify_target_ok: {safe_apply.get('verify_target_ok')}\n"
            f"verify_runtime_ok: {safe_apply.get('verify_runtime_ok')}\n"
            f"verify_runtime_warnings: {safe_apply.get('verify_runtime_warnings')}\n"
        )
        tags = [
            "agent_task",
            "self_improvement",
            task_failure_class,
            str(topic or "programming"),
            str((resolver.get("module_hints") or ["general"])[0] or "general"),
        ]
        if pattern_kind == "successful":
            source = "agent_task"
            quality = 0.78 if final_status == "done" else 0.62
        elif pattern_kind == "negative":
            source = "agent_task_negative"
            quality = 0.66
        else:
            source = "agent_task_review"
            quality = 0.6
        cat = "learned_pattern" if pattern_kind == "successful" else "learned_pattern"
        vpass = 1 if pattern_kind == "successful" else 0
        return knowledge_service.add_programming_knowledge(
            topic=str(topic or "programming"),
            title=title,
            content=content,
            tags=",".join(tags),
            source=source,
            source_url=None,
            quality=quality,
            category=cat,
            language="python",
            verified_pass=vpass,
        )
    except Exception as exc:
        logger.warning("[agent] learning pattern store failed | task_id=%s error=%s", task.get("task_id"), exc)
        return {"ok": False, "error": str(exc)}


def _store_success_pattern(task: Dict[str, Any], result: Dict[str, Any], final_status: str, review: Dict[str, Any] | None = None) -> Dict[str, Any]:
    return _store_learning_pattern(task=task, result=result, final_status=final_status, review=review)


def _store_failure_pattern(*, task: Dict[str, Any], error_text: str, failure_class: str, review: Dict[str, Any] | None = None) -> Dict[str, Any]:
    return _store_learning_pattern(
        task=task,
        result=None,
        final_status="failed",
        review=review,
        failure_class=failure_class,
        error_text=error_text,
    )


def run_self_improvement_benchmark_suite() -> Dict[str, Any]:
    cases = [
        {
            "name": "disable_only_flag_flip",
            "draft": {"find_text": "_system_active = True", "replace_text": "_system_active = False", "note": "disable workaround"},
            "expect_blocked": True,
        },
        {
            "name": "cosmetic_status_relabel",
            "draft": {"find_text": 'MODULE_STATUS["knowledge"] = "active"', "replace_text": 'MODULE_STATUS["knowledge"] = "initialized"', "note": "status wording"},
            "expect_blocked": True,
        },
        {
            "name": "partial_assignment_fragment",
            "draft": {"find_text": 'MODULE_STATUS["knowledge"] = "', "replace_text": '"active"', "note": "fragment"},
            "expect_blocked": True,
        },
        {
            "name": "substantive_guard_fix",
            "draft": {
                "find_text": "if not knowledge_ids:\n    return error_result\n",
                "replace_text": "if not knowledge_ids and not has_sandbox_context:\n    logger.warning('missing ranked context')\n    return error_result\n",
                "note": "Improve guard and logging for missing ranked context",
            },
            "expect_blocked": False,
        },
    ]
    results = []
    passed = 0
    for case in cases:
        blocked, reason = _is_weak_or_noop_draft(case["draft"])
        ok = bool(blocked) == bool(case["expect_blocked"])
        if ok:
            passed += 1
        results.append(
            {
                "name": case["name"],
                "blocked": blocked,
                "reason": reason,
                "expect_blocked": bool(case["expect_blocked"]),
                "ok": ok,
            }
        )
    return {"ok": True, "passed": passed, "total": len(cases), "items": results}


def set_task_verify_root(*, task_id: str, verify_root: str, actor: str = "system") -> Dict[str, Any]:
    init_db()
    task = _get_task_row(task_id)
    if not task:
        return {"ok": False, "error": "task not found"}
    root = str(verify_root or "").strip().replace("\\", "/")
    if not root:
        return {"ok": False, "error": "verify_root is required"}
    ok = repo.update_task_verify_root(
        db_path=_db_path(),
        task_id=task_id,
        verify_root=root,
        updated_at=_utc_now(),
    )
    if not ok:
        return {"ok": False, "error": "verify_root update failed"}
    _event(task_id, "task_verify_root_updated", actor, {"verify_root": root})
    updated = _get_task_row(task_id) or task
    return {"ok": True, "task_id": task_id, "verify_root": root, "task": updated}


def _recent_task_rows(limit: int = 150) -> list[Dict[str, Any]]:
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT task_id, status, goal, file_path, verify_root, last_error, note, created_by, updated_at
            FROM agent_tasks
            ORDER BY updated_at DESC
            LIMIT ?;
            """,
            (max(1, min(int(limit or 150), 1000)),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def _is_self_improvement_generated_task(task: Dict[str, Any]) -> bool:
    goal = str((task or {}).get("goal") or "").strip().lower()
    created_by = str((task or {}).get("created_by") or "").strip().lower()
    if "ursache fuer '" in goal and ("analysieren und gezielt" in goal or "gezielt beheben" in goal):
        return True
    if goal.startswith("agent self-improvement flow:"):
        return True
    if goal.startswith("self-improvement-flow"):
        return True
    if goal.startswith("autodraft-json"):
        return True
    if goal.startswith("ollama-integration"):
        return True
    if goal.startswith("agent-queue"):
        return True
    if goal.startswith("agent-draft-qualitaet"):
        return True
    if goal.startswith("agent autodraft "):
        return True
    if "dashboard:queue" in created_by and ("analysieren und gezielt" in goal or "self-improvement" in goal):
        return True
    if "improvement_mode=" in str((task or {}).get("note") or "").lower():
        return True
    return False


def _build_improvement_mode_stats(tasks: list[Dict[str, Any]], strategy_runs: list[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    by_mode: Dict[str, Dict[str, int]] = {}
    by_failure_class: Dict[str, Dict[str, Any]] = {}
    by_strategy: Dict[str, Dict[str, Any]] = {}
    recent_strategy_statuses: Dict[str, list[str]] = {}
    use_task_strategy_fallback = not bool(strategy_runs)
    for task in tasks or []:
        if not _is_self_improvement_generated_task(task):
            continue
        note = str(task.get("note") or "")
        failure_class = _normalize_failure_class(_extract_note_field(note, "failure_class") or task.get("failure_class") or "module_runtime")
        mode = str(_extract_note_field(note, "improvement_mode") or _self_improvement_mode_for_failure_class(failure_class).get("mode") or "free_patch")
        draft_strategy = str(_extract_note_field(note, "draft_strategy") or "").strip()
        template_name = str(_extract_note_field(note, "template_name") or "").strip()
        status = str(task.get("status") or "unknown").strip().lower() or "unknown"
        mode_bucket = by_mode.setdefault(mode, {"total": 0})
        mode_bucket["total"] = int(mode_bucket.get("total") or 0) + 1
        mode_bucket[status] = int(mode_bucket.get(status) or 0) + 1

        class_bucket = by_failure_class.setdefault(failure_class, {"total": 0, "improvement_mode": mode})
        class_bucket["total"] = int(class_bucket.get("total") or 0) + 1
        class_bucket[status] = int(class_bucket.get(status) or 0) + 1
        class_bucket["improvement_mode"] = mode

        if use_task_strategy_fallback and (draft_strategy or template_name):
            strategy_key = template_name or draft_strategy
            strategy_bucket = by_strategy.setdefault(
                strategy_key,
                {
                    "total": 0,
                    "improvement_mode": mode,
                    "failure_class": failure_class,
                    "draft_strategy": draft_strategy or ("template_constrained_patch" if template_name else ""),
                    "template_name": template_name,
                },
            )
            strategy_bucket["total"] = int(strategy_bucket.get("total") or 0) + 1
            strategy_bucket[status] = int(strategy_bucket.get(status) or 0) + 1

    for run in strategy_runs or []:
        strategy_key = str(run.get("template_name") or run.get("draft_strategy") or "").strip()
        if not strategy_key:
            continue
        failure_class = _normalize_failure_class(run.get("failure_class") or "module_runtime")
        improvement_mode = str(run.get("improvement_mode") or "").strip() or _self_improvement_mode_for_failure_class(failure_class).get("mode") or "free_patch"
        status = str(run.get("status") or "unknown").strip().lower() or "unknown"
        strategy_bucket = by_strategy.setdefault(
            strategy_key,
            {
                "total": 0,
                "improvement_mode": improvement_mode,
                "failure_class": failure_class,
                "draft_strategy": str(run.get("draft_strategy") or "").strip(),
                "template_name": str(run.get("template_name") or "").strip(),
            },
        )
        strategy_bucket["total"] = int(strategy_bucket.get("total") or 0) + 1
        strategy_bucket[status] = int(strategy_bucket.get(status) or 0) + 1
        recent = recent_strategy_statuses.setdefault(strategy_key, [])
        if len(recent) < 2:
            recent.append(status)

    for bucket in list(by_mode.values()) + list(by_failure_class.values()) + list(by_strategy.values()):
        total = int(bucket.get("total") or 0)
        success_like = _history_success_like_count(bucket)
        bucket["success_like"] = success_like
        bucket["success_ratio"] = round((float(success_like) / float(total)), 3) if total > 0 else None
    for strategy_key, bucket in by_strategy.items():
        recent_statuses = list(recent_strategy_statuses.get(strategy_key) or [])
        recent_total = len(recent_statuses)
        recent_success_like = sum(1 for status in recent_statuses if status in {"waiting_approval", "approved", "done", "done_with_warnings", "applied_with_errors"})
        bucket["recent_total"] = recent_total
        bucket["recent_success_like"] = recent_success_like
        bucket["recent_success_ratio"] = round((float(recent_success_like) / float(recent_total)), 3) if recent_total > 0 else None
    return {
        "by_mode": by_mode,
        "by_failure_class": by_failure_class,
        "by_strategy": by_strategy,
    }


def _collect_self_improvement_regression_summary(limit: int = 120) -> Dict[str, Any]:
    rows = _list_historical_self_improvement_tasks(limit=max(10, min(int(limit or 120), 1000)))
    reviewed: list[Dict[str, Any]] = []
    by_state: Dict[str, int] = {}
    by_failure_class: Dict[str, Dict[str, Any]] = {}
    by_strategy: Dict[str, Dict[str, Any]] = {}
    baseline_present = 0
    verify_covered = 0
    same_error_reduced = 0
    same_error_regressed = 0
    sandbox_observed = 0
    for row in rows:
        status = str(row.get("status") or "").strip().lower()
        if status not in {"done", "done_with_warnings", "applied_with_errors"}:
            continue
        task_id = str(row.get("task_id") or "").strip()
        if not task_id:
            continue
        review = _latest_task_event_payload(task_id, "task_post_apply_review")
        if not isinstance(review, dict) or not review:
            continue
        note = str(row.get("note") or "")
        failure_class = _normalize_failure_class(_extract_note_field(note, "failure_class") or review.get("failure_class") or "module_runtime")
        strategy_name = str(_extract_note_field(note, "template_name") or "").strip()
        if not strategy_name:
            strategy_name = str(_extract_note_field(note, "draft_strategy") or "").strip()
        state = str(review.get("state") or "unknown").strip().lower() or "unknown"
        reviewed.append(
            {
                "task_id": task_id,
                "failure_class": failure_class,
                "state": state,
                "strategy": strategy_name,
                "file_path": str(row.get("file_path") or ""),
                "updated_at": str(row.get("updated_at") or ""),
            }
        )
        by_state[state] = int(by_state.get(state) or 0) + 1
        if bool(review.get("pre_apply_baseline_present")):
            baseline_present += 1
        if bool(review.get("verify_root_covers_file")):
            verify_covered += 1
        regression = review.get("regression_check") if isinstance(review.get("regression_check"), dict) else {}
        if bool(regression.get("same_error_reduced")):
            same_error_reduced += 1
        if bool(regression.get("same_error_regressed")):
            same_error_regressed += 1
        if bool(regression.get("sandbox_observed")):
            sandbox_observed += 1

        class_bucket = by_failure_class.setdefault(
            failure_class,
            {"total": 0, "states": {}, "reduced": 0, "regressed": 0},
        )
        class_bucket["total"] = int(class_bucket.get("total") or 0) + 1
        class_states = class_bucket.setdefault("states", {})
        class_states[state] = int(class_states.get(state) or 0) + 1
        if bool(regression.get("same_error_reduced")):
            class_bucket["reduced"] = int(class_bucket.get("reduced") or 0) + 1
        if bool(regression.get("same_error_regressed")):
            class_bucket["regressed"] = int(class_bucket.get("regressed") or 0) + 1

        if strategy_name:
            strategy_bucket = by_strategy.setdefault(
                strategy_name,
                {"total": 0, "failure_class": failure_class, "states": {}, "reduced": 0, "regressed": 0},
            )
            strategy_bucket["total"] = int(strategy_bucket.get("total") or 0) + 1
            strategy_bucket["failure_class"] = failure_class
            strategy_states = strategy_bucket.setdefault("states", {})
            strategy_states[state] = int(strategy_states.get(state) or 0) + 1
            if bool(regression.get("same_error_reduced")):
                strategy_bucket["reduced"] = int(strategy_bucket.get("reduced") or 0) + 1
            if bool(regression.get("same_error_regressed")):
                strategy_bucket["regressed"] = int(strategy_bucket.get("regressed") or 0) + 1

    total = len(reviewed)
    baseline_ratio = round(float(baseline_present) / float(total), 3) if total else None
    verify_ratio = round(float(verify_covered) / float(total), 3) if total else None
    reduced_ratio = round(float(same_error_reduced) / float(total), 3) if total else None
    regressed_ratio = round(float(same_error_regressed) / float(total), 3) if total else None
    sandbox_ratio = round(float(sandbox_observed) / float(total), 3) if total else None
    coverage_good = bool(total >= 3 and (baseline_ratio or 0.0) >= 0.8 and (verify_ratio or 0.0) >= 0.8)
    outcome_good = bool(total >= 3 and (reduced_ratio or 0.0) >= 0.66 and (regressed_ratio or 0.0) <= 0.1)
    health = "good" if (coverage_good and outcome_good) else ("mixed" if total > 0 else "unknown")
    return {
        "ok": True,
        "count": total,
        "health": health,
        "coverage_good": coverage_good,
        "outcome_good": outcome_good,
        "baseline_present": baseline_present,
        "baseline_ratio": baseline_ratio,
        "verify_covered": verify_covered,
        "verify_ratio": verify_ratio,
        "same_error_reduced": same_error_reduced,
        "same_error_reduced_ratio": reduced_ratio,
        "same_error_regressed": same_error_regressed,
        "same_error_regressed_ratio": regressed_ratio,
        "sandbox_observed": sandbox_observed,
        "sandbox_observed_ratio": sandbox_ratio,
        "by_state": by_state,
        "by_failure_class": by_failure_class,
        "by_strategy": by_strategy,
        "latest": reviewed[:8],
    }


def get_self_improvement_regression_summary(limit: int = 120) -> Dict[str, Any]:
    init_db()
    out = _collect_self_improvement_regression_summary(limit=limit)
    out["generated_at"] = _utc_now()
    return out


def _resolved_self_improvement_issue_keys() -> Dict[str, Dict[str, Any]]:
    historical = _list_historical_self_improvement_tasks(limit=300)
    latest_success: Dict[str, Dict[str, Any]] = {}
    for row in historical:
        status = str(row.get("status") or "").strip().lower()
        if status not in {"done", "done_with_warnings", "applied_with_errors"}:
            continue
        task_id = str(row.get("task_id") or "").strip()
        note = str(row.get("note") or "")
        issue_key = str(_extract_note_field(note, "issue_key") or "").strip()
        if not issue_key:
            continue
        review = _latest_task_event_payload(task_id, "task_post_apply_review")
        if not isinstance(review, dict) or not review:
            continue
        state = str(review.get("state") or "").strip().lower()
        if state not in {"clean_so_far", "improved_so_far"}:
            continue
        updated_at = str(row.get("updated_at") or "").strip()
        prev = latest_success.get(issue_key)
        if not prev or updated_at > str(prev.get("updated_at") or ""):
            latest_success[issue_key] = {
                "task_id": task_id,
                "updated_at": updated_at,
                "state": state,
                "failure_class": _normalize_failure_class(_extract_note_field(note, "failure_class") or review.get("failure_class") or "module_runtime"),
                "strategy": str(_extract_note_field(note, "template_name") or _extract_note_field(note, "draft_strategy") or "").strip(),
            }

    if not latest_success:
        return {}

    unresolved = set()
    for task in _recent_task_rows(limit=400):
        if _is_self_improvement_generated_task(task):
            continue
        status = str(task.get("status") or "").strip().lower()
        if status not in {"failed", "blocked", "done_with_warnings"}:
            continue
        last_error = str(task.get("last_error") or "").strip()
        if not last_error:
            continue
        target_info = _classify_self_improvement_failure_target(task=task, last_error=last_error)
        issue_key = str(target_info.get("issue_key") or "").strip()
        if not issue_key or issue_key not in latest_success:
            continue
        updated_at = str(task.get("updated_at") or "").strip()
        if updated_at > str(latest_success[issue_key].get("updated_at") or ""):
            unresolved.add(issue_key)

    return {k: v for k, v in latest_success.items() if k not in unresolved}


def _list_historical_self_improvement_tasks(limit: int = 250) -> list[Dict[str, Any]]:
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT task_id, status, goal, file_path, verify_root, last_error, note, created_by, updated_at
            FROM agent_tasks
            WHERE
                goal LIKE '%Ursache fuer %'
                OR goal LIKE 'Self-Improvement-Flow:%'
                OR goal LIKE 'Self-Improvement-Flow (%'
                OR goal LIKE 'Agent-Queue (%'
                OR goal LIKE 'Autodraft-JSON (%'
                OR goal LIKE 'Ollama-Integration (%'
                OR goal LIKE 'Agent-Draft-Qualitaet%'
                OR goal LIKE 'Agent-Autodraft%'
                OR note LIKE '%improvement_mode=%'
            ORDER BY updated_at DESC
            LIMIT ?;
            """,
            (max(1, min(int(limit or 250), 1000)),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def _insert_improvement_strategy_run(
    *,
    task_id: str,
    failure_class: str,
    improvement_mode: str,
    draft_strategy: str,
    template_name: str,
    status: str,
    error: str = "",
) -> None:
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            INSERT INTO agent_improvement_strategy_runs (
                ts, task_id, failure_class, improvement_mode, draft_strategy, template_name, status, error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _utc_now(),
                str(task_id or "").strip(),
                _normalize_failure_class(failure_class),
                str(improvement_mode or "").strip(),
                str(draft_strategy or "").strip(),
                str(template_name or "").strip(),
                str(status or "").strip().lower(),
                str(error or "").strip()[:1000],
            ),
        )
        con.commit()
    finally:
        con.close()


def _list_recent_improvement_strategy_runs(limit: int = 250) -> list[Dict[str, Any]]:
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT ts, task_id, failure_class, improvement_mode, draft_strategy, template_name, status, error
            FROM agent_improvement_strategy_runs
            ORDER BY ts DESC
            LIMIT ?;
            """,
            (max(1, min(int(limit or 250), 2000)),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def get_self_improvement_suggestions(
    limit: int = 8,
    *,
    kinds: list[str] | None = None,
    min_priority: float = 0.0,
) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 8), 20))
    suggestions: list[Dict[str, Any]] = []

    recent_tasks = _recent_task_rows(limit=200)
    historical_self_tasks = _list_historical_self_improvement_tasks(limit=250)
    strategy_runs = _list_recent_improvement_strategy_runs(limit=400)
    regression_summary = _collect_self_improvement_regression_summary(limit=120)
    resolved_issue_keys = _resolved_self_improvement_issue_keys()
    failure_by_issue: Dict[str, Dict[str, Any]] = {}
    draft_quality_failures = {"count": 0, "last_error": "", "targets": set()}
    for task in recent_tasks:
        status = str(task.get("status") or "").lower()
        if status not in {"failed", "blocked", "done_with_warnings"}:
            continue
        last_error_raw = str(task.get("last_error") or "").strip()
        is_self_generated = _is_self_improvement_generated_task(task)
        if _is_internal_draft_failure_error(last_error_raw):
            draft_quality_failures["count"] += 1
            if not draft_quality_failures["last_error"] and last_error_raw:
                draft_quality_failures["last_error"] = last_error_raw
            target_hint = str(task.get("file_path") or "").strip()
            if target_hint:
                draft_quality_failures["targets"].add(target_hint)
            continue
        if is_self_generated:
            continue
        if not last_error_raw:
            continue
        target_info = _classify_self_improvement_failure_target(task=task, last_error=last_error_raw)
        issue_key = str(target_info.get("issue_key") or "").strip() or _build_issue_key(
            failure_class=target_info.get("failure_class") or "module_runtime",
            target_key=target_info.get("target_key") or task.get("file_path") or task.get("verify_root") or ".",
        )
        cur = failure_by_issue.setdefault(
            issue_key,
            {
                "count": 0,
                "last_error": "",
                "issue_key": issue_key,
                "target": target_info.get("target_key") or task.get("file_path") or task.get("verify_root") or ".",
                "verify_root": target_info.get("verify_root") or task.get("verify_root") or ".",
                "file_path": target_info.get("file_path") or task.get("file_path") or "",
                "title_target": target_info.get("title_target") or "",
                "goal_target": target_info.get("goal_target") or "",
                "component": target_info.get("component") or "module",
                "failure_class": target_info.get("failure_class") or "module_runtime",
                "function_hint": target_info.get("function_hint") or "",
                "source_signal": target_info.get("source_signal") or "task_failure",
                "reason_scope": target_info.get("reason_scope") or "",
                "root_cause_hint": target_info.get("root_cause_hint") or "",
            },
        )
        cur["count"] += 1
        if not cur["last_error"] and last_error_raw:
            cur["last_error"] = last_error_raw

    for issue_key, meta in failure_by_issue.items():
        if int(meta.get("count") or 0) < 2:
            continue
        last_error = _short_reason_text(meta.get("last_error") or "wiederkehrender Fehler")
        target = str(meta.get("target") or meta.get("file_path") or meta.get("verify_root") or "").strip()
        target_name = str(meta.get("title_target") or "").strip() or os.path.basename(str(meta.get("file_path") or target).replace("\\", "/")) or str(target)
        goal_target = str(meta.get("goal_target") or "").strip() or str(meta.get("file_path") or target).strip() or str(target)
        failure_class = _normalize_failure_class(meta.get("failure_class") or "module_runtime")
        function_hint = str(meta.get("function_hint") or "").strip()
        function_label = f" ({function_hint})" if function_hint else ""
        component_title = _failure_class_title(failure_class)
        suggestions.append(
            {
                "kind": "task_failures",
                "priority": 95,
                "confidence": 0.86,
                "failure_class": failure_class,
                "title": f"{component_title}{function_label}: wiederkehrenden Fehler beheben",
                "goal": f"{component_title}{function_label} in {goal_target}: Ursache fuer '{last_error}' gezielt beheben, Logging/Guard/Fix nachziehen und denselben Fehler danach verifizieren",
                "reason": f"{meta.get('count')} aktuelle failed/blocked/warning Tasks fuer {target} | letzter Fehler: {last_error} | Ursache: {meta.get('root_cause_hint') or '-'}",
                "evidence": {
                    "issue_key": issue_key,
                    "target": target,
                    "last_error": meta.get("last_error"),
                    "verify_root": meta.get("verify_root"),
                    "component": meta.get("component"),
                    "failure_class": failure_class,
                    "function_hint": function_hint,
                    "source_signal": meta.get("source_signal"),
                    "root_cause_hint": meta.get("root_cause_hint"),
                    "reason_scope": meta.get("reason_scope"),
                },
            }
        )

    if int(draft_quality_failures.get("count") or 0) >= 2:
        draft_error = _short_reason_text(draft_quality_failures.get("last_error") or "schwacher autodraft")
        targets = sorted(str(x) for x in (draft_quality_failures.get("targets") or set()) if str(x).strip())
        suggestions.append(
            {
                "kind": "agent_draft_quality",
                "priority": 93,
                "confidence": 0.9,
                "failure_class": "agent_draft_quality",
                "title": "Agent-Autodraft gegen Scheinfixes haerten",
                "goal": "Agent-Draft-Qualitaet (ollama_autodraft/_is_weak_or_noop_draft) gegen disable-only, kosmetische statuswechsel und fragmentierte patches weiter haerten und mit Benchmarks pruefen",
                "reason": f"{draft_quality_failures.get('count')} aktuelle Draft-Guard-Fehler | letzter Fehler: {draft_error}",
                "evidence": {
                    "issue_key": "agent_draft_quality:agent:draft_quality",
                    "last_error": draft_quality_failures.get("last_error"),
                    "targets": targets[:8],
                    "component": "agent",
                    "failure_class": "agent_draft_quality",
                    "function_hint": "ollama_autodraft/_is_weak_or_noop_draft",
                    "source_signal": "task_failure",
                    "root_cause_hint": "Der Modell-Draft adressiert die Ursache nicht oder produziert Mini-Diffs.",
                },
            }
        )

    for meta in _scan_recent_component_log_failures(limit_lines=2000):
        if int(meta.get("count") or 0) < 3:
            continue
        last_error = _short_reason_text(meta.get("last_error") or "wiederkehrender Log-Fehler")
        failure_class = _normalize_failure_class(meta.get("failure_class") or "module_runtime")
        component_title = _failure_class_title(failure_class)
        function_hint = str(meta.get("function_hint") or "").strip()
        function_label = f" ({function_hint})" if function_hint else ""
        suggestions.append(
            {
                "kind": "task_failures",
                "priority": 89,
                "confidence": 0.78,
                "failure_class": failure_class,
                "title": f"{component_title}{function_label}: wiederkehrenden Log-Fehler beheben",
                "goal": f"{component_title}{function_label} in {meta.get('goal_target') or meta.get('file_path') or meta.get('component')}: wiederkehrenden Log-Fehler '{last_error}' gezielt beheben und danach denselben Logpfad erneut pruefen",
                "reason": f"{meta.get('count')} wiederkehrende Warn-/Fehlerzeilen im Systemlog | letzter Eintrag: {last_error}",
                "evidence": {
                    "issue_key": meta.get("issue_key"),
                    "target": meta.get("goal_target") or meta.get("file_path") or meta.get("component"),
                    "verify_root": meta.get("verify_root"),
                    "last_error": meta.get("last_error"),
                    "component": meta.get("component"),
                    "failure_class": failure_class,
                    "function_hint": function_hint,
                    "source_signal": "log_signal",
                    "root_cause_hint": meta.get("root_cause_hint"),
                },
            }
        )

    try:
        from modules.knowledge import service as knowledge_service

        summary = knowledge_service.get_programming_sandbox_summary(limit=20)
        for item in (summary.get("items") or []):
            lang = str(item.get("language") or "").strip()
            pass_rate = float(item.get("pass_rate") or 0.0)
            failure_mix = item.get("failure_mix") if isinstance(item.get("failure_mix"), dict) else {}
            if not lang:
                continue
            if pass_rate >= 0.85 and not failure_mix.get("infra_error"):
                continue
            dominant_failure = ""
            if failure_mix:
                dominant_failure = max(failure_mix.items(), key=lambda kv: float(kv[1] or 0))[0]
            failure_class = "sandbox_tooling" if dominant_failure in {"dependency_missing", "infra_error", "timeout"} else "module_runtime"
            component_title = _failure_class_title(failure_class)
            suggestions.append(
                {
                    "kind": "sandbox_quality",
                    "priority": 88,
                    "confidence": 0.82,
                    "failure_class": failure_class,
                    "title": f"{component_title}: {lang} Runner-Problem beheben",
                    "goal": f"Sandbox-Tooling (_run_external_check_isolated) fuer {lang}: dominante Fehler {failure_mix} gezielt beheben, Runner/Tooling pruefen und Pass-Rate danach erneut messen",
                    "reason": f"pass_rate={pass_rate:.2f} | failure_mix={failure_mix}",
                    "evidence": {
                        "issue_key": _build_issue_key(failure_class=failure_class, target_key=f"sandbox:{lang}"),
                        "language": lang,
                        "pass_rate": pass_rate,
                        "failure_mix": failure_mix,
                        "component": "knowledge",
                        "failure_class": failure_class,
                        "function_hint": "_run_external_check_isolated",
                        "source_signal": "sandbox_failure",
                        "root_cause_hint": "Runner/Tooling oder Snippet-Validierung ist fuer diese Sprache nicht stabil genug.",
                    },
                }
            )

        insights = knowledge_service.get_programming_learning_insights(limit=5, event_limit=200)
        for item in (insights.get("frequent_failures") or [])[:4]:
            topic = str(item.get("topic") or "programming").strip()
            title = str(item.get("title") or "").strip()
            suggestions.append(
                {
                    "kind": "knowledge_refresh",
                    "priority": 80,
                    "confidence": 0.74,
                    "failure_class": "module_runtime",
                    "title": f"Wissensluecke zu {topic} schliessen",
                    "goal": f"knowledge bootstrap und sandbox revalidation fuer {topic} verbessern",
                    "reason": f"haeufige Fehlersignale oder raw-source: {title}",
                    "evidence": {
                        "topic": topic,
                        "title": title,
                        "trust_score": item.get("trust_score"),
                        "failed_count": item.get("failed_count"),
                        "component": "knowledge",
                        "failure_class": "module_runtime",
                        "source_signal": "knowledge_failure",
                    },
                }
            )
        strong_languages = [
            str(item.get("language") or "").strip()
            for item in (summary.get("items") or [])
            if str(item.get("language") or "").strip() and float(item.get("pass_rate") or 0.0) >= 0.95
        ]
        if len(strong_languages) >= 4 and not (
            bool(regression_summary.get("coverage_good"))
            and bool(regression_summary.get("outcome_good"))
        ):
            suggestions.append(
                {
                    "kind": "capability_ideas",
                    "priority": 72,
                    "confidence": 0.7,
                    "failure_class": "capability_ideas",
                    "title": "Regression-Checks fuer Self-Improvement ausbauen",
                    "goal": "post-apply regression checks und vergleichbare vorher-nachher-metriken fuer self-improvement tasks einbauen",
                    "reason": f"{len(strong_languages)} Sprachen haben bereits stabile Sandbox-Signale und eignen sich fuer echte Vorher/Nachher-Validierung",
                    "evidence": {
                        "languages": strong_languages[:8],
                        "stable_language_count": len(strong_languages),
                        "component": "agent",
                        "failure_class": "capability_ideas",
                        "source_signal": "capability_gap",
                        "regression_summary_health": regression_summary.get("health"),
                        "regression_summary_count": regression_summary.get("count"),
                    },
                }
            )
        weak_languages = [
            {
                "language": str(item.get("language") or "").strip(),
                "pass_rate": float(item.get("pass_rate") or 0.0),
            }
            for item in (summary.get("items") or [])
            if str(item.get("language") or "").strip() and float(item.get("pass_rate") or 0.0) < 0.9
        ]
        if len(weak_languages) >= 2:
            suggestions.append(
                {
                    "kind": "capability_ideas",
                    "priority": 74,
                    "confidence": 0.72,
                    "failure_class": "capability_ideas",
                    "title": "Sprachspezifische Tooling-Diagnose erweitern",
                    "goal": "pro sprache eine klare diagnose fuer fehlende runner, toolchains und sandbox-voraussetzungen im self-improvement flow einbauen",
                    "reason": f"{len(weak_languages)} Sprachen zeigen schwankende Sandbox-Qualitaet und brauchen bessere Ursachenanalyse",
                    "evidence": {"weak_languages": weak_languages[:6], "component": "knowledge", "failure_class": "capability_ideas", "source_signal": "capability_gap"},
                }
            )
    except Exception as exc:
        logger.warning("[agent] self improvement knowledge insights failed | error=%s", exc)

    queue_status = get_goal_queue_status()
    runtime = queue_status.get("runtime") if isinstance(queue_status.get("runtime"), dict) else {}
    if runtime.get("paused"):
        suggestions.append(
            {
                "kind": "queue_guard",
                "priority": 92,
                "confidence": 0.9,
                "failure_class": "agent_queue",
                "title": "Agent-Queue stabilisieren",
                "goal": "Agent-Queue (_goal_queue_worker): pause/recovery/failure-handling verbessern und denselben Queue-Stop-Fehler danach verifizieren",
                "reason": str(runtime.get("last_error") or "queue paused"),
                "evidence": {"runtime": runtime, "component": "agent", "failure_class": "agent_queue", "function_hint": "_goal_queue_worker", "source_signal": "queue_failure", "issue_key": "agent_queue:agent:queue"},
            }
        )
    elif int(queue_status.get("queued_count") or 0) + int(queue_status.get("failed_count") or 0) >= 5:
        suggestions.append(
            {
                "kind": "capability_ideas",
                "priority": 70,
                "confidence": 0.68,
                "title": "Queue-Auswertung und Fehlerklassen verbessern",
                "goal": "agent queue um bessere fehlerklassen, zusammenfassungen und automatische problem-cluster erweitern",
                "reason": "mehrere Queue-Items vorhanden; Phoenix sollte daraus bessere priorisierte Fixziele ableiten koennen",
                "evidence": {"queue_status": queue_status},
            }
        )

    try:
        incidents = list_backup_restore_incidents(limit=10)
        for item in (incidents.get("items") or [])[:5]:
            if str(item.get("status") or "open").lower() != "open":
                continue
            corrective_goal = str(item.get("corrective_goal") or "").strip()
            if not corrective_goal:
                continue
            suggestions.append(
                {
                    "kind": "backup_restore",
                    "priority": 98,
                    "confidence": 0.93,
                    "failure_class": "backup_restore",
                    "title": "Backup-Restore Ursache beheben",
                    "goal": corrective_goal,
                    "reason": str(item.get("root_cause") or item.get("restore_reason") or "backup restored"),
                    "evidence": {
                        "issue_key": _build_issue_key(failure_class="backup_restore", target_key=str(item.get("task_id") or item.get("backup_path") or "backup_restore")),
                        "incident_id": item.get("id"),
                        "backup_path": item.get("backup_path"),
                        "task_id": item.get("task_id"),
                        "component": "agent",
                        "failure_class": "backup_restore",
                        "source_signal": "restore_incident",
                    },
                }
            )
    except Exception as exc:
        logger.warning("[agent] self improvement backup incidents failed | error=%s", exc)

    try:
        backup_items = _list_project_backups()
        if len(backup_items) >= max(3, _backup_warning_threshold() // 2):
            suggestions.append(
                {
                    "kind": "capability_ideas",
                    "priority": 69,
                    "confidence": 0.67,
                    "title": "Backup-Vergleich und Restore-Kontext ausbauen",
                    "goal": "backup restore workflow um vergleichsansicht, restore-ursachen und gelernte fixes pro backup erweitern",
                    "reason": f"{len(backup_items)} Backups vorhanden; differenziertere Restore-Analyse waere jetzt sinnvoll",
                    "evidence": {"backup_count": len(backup_items)},
                }
            )
    except Exception as exc:
        logger.warning("[agent] self improvement backup summary failed | error=%s", exc)

    active_goals = _active_queue_goals()
    active_issue_keys = _active_self_improvement_issue_keys()
    dedup: Dict[str, Dict[str, Any]] = {}
    for suggestion in suggestions:
        goal = str(suggestion.get("goal") or "").strip().lower()
        if not goal:
            continue
        enriched = dict(suggestion)
        evidence = enriched.get("evidence") if isinstance(enriched.get("evidence"), dict) else {}
        issue_key = str(evidence.get("issue_key") or "").strip()
        resolved_meta = resolved_issue_keys.get(issue_key) if issue_key else None
        if resolved_meta:
            enriched["resolved_recently"] = True
            enriched["resolved_meta"] = dict(resolved_meta)
        if goal in active_goals:
            enriched["already_queued"] = True
        if issue_key and issue_key in active_issue_keys:
            enriched["already_queued"] = True
        if resolved_meta and not enriched.get("already_queued"):
            continue
        cur = dedup.get(goal)
        if not cur or float(enriched.get("priority") or 0) > float(cur.get("priority") or 0):
            dedup[goal] = enriched

    items = sorted(
        dedup.values(),
        key=lambda x: (
            0 if x.get("already_queued") else 1,
            float(x.get("priority") or 0),
            float(x.get("confidence") or 0),
        ),
        reverse=True,
    )
    kind_set = {str(x or "").strip().lower() for x in (kinds or []) if str(x or "").strip()}
    items = [it for it in items if _matches_suggestion_filters(it, kinds=kind_set or None, min_priority=float(min_priority or 0.0))]
    improvement_mode_stats = _build_improvement_mode_stats(historical_self_tasks or recent_tasks, strategy_runs=strategy_runs)
    items = _attach_self_improvement_flags(items[:lim], stats=improvement_mode_stats)
    return {
        "ok": True,
        "generated_at": _utc_now(),
        "items": items,
        "count": len(items),
        "improvement_mode_stats": improvement_mode_stats,
        "regression_summary": regression_summary,
        "filters": {"kinds": sorted(kind_set), "min_priority": float(min_priority or 0.0)},
    }


def enqueue_self_improvement_suggestions(
    *,
    limit: int = 3,
    actor: str = "system",
    start_queue: bool = False,
    manual_confirm: bool = False,
    model: str | None = None,
    ollama_url: str | None = None,
    kinds: list[str] | None = None,
    min_priority: float = 85.0,
    min_confidence: float = 0.75,
) -> Dict[str, Any]:
    suggestions = get_self_improvement_suggestions(limit=max(limit * 3, 8), kinds=kinds, min_priority=min_priority)
    if not suggestions.get("ok"):
        return suggestions
    skipped_start_health = []
    items = [
        it
        for it in (suggestions.get("items") or [])
        if float(it.get("confidence") or 0.0) >= float(min_confidence or 0.0)
        and str(it.get("suggestion_mode") or "observe") == "fix_now"
        and (manual_confirm or bool(it.get("auto_enqueue_recommended")))
    ]
    if start_queue and not manual_confirm:
        gated_items = []
        for it in items:
            history = it.get("history_signal") if isinstance(it.get("history_signal"), dict) else {}
            if str(history.get("health") or "").strip().lower() == "good":
                gated_items.append(it)
            else:
                skipped_start_health.append(
                    {
                        "goal": str(it.get("goal") or "").strip(),
                        "failure_class": _normalize_failure_class(it.get("failure_class") or ((it.get("evidence") or {}).get("failure_class"))),
                        "health": str(history.get("health") or "unknown"),
                        "reason": "automatic queue start requires history health=good",
                    }
                )
        items = gated_items
    active_goals = _active_queue_goals()
    active_failure_classes = _active_self_improvement_failure_classes()
    skipped_existing = []
    skipped_active_class = []
    skipped_manual_confirm = []
    if not manual_confirm:
        for it in (suggestions.get("items") or []):
            if float(it.get("confidence") or 0.0) < float(min_confidence or 0.0):
                continue
            if str(it.get("suggestion_mode") or "observe") != "fix_now":
                continue
            if bool(it.get("auto_enqueue_recommended")):
                continue
            skipped_manual_confirm.append(
                {
                    "goal": str(it.get("goal") or "").strip(),
                    "failure_class": _normalize_failure_class(it.get("failure_class") or ((it.get("evidence") or {}).get("failure_class"))),
                    "reason": str(it.get("auto_enqueue_reason") or "manual confirmation required"),
                }
            )
    filtered_items = []
    for it in items:
        goal_key = str(it.get("goal") or "").strip().lower()
        failure_class = _normalize_failure_class(it.get("failure_class") or ((it.get("evidence") or {}).get("failure_class")))
        if goal_key and goal_key in active_goals:
            skipped_existing.append(str(it.get("goal") or "").strip())
            continue
        if failure_class in active_failure_classes:
            skipped_active_class.append(
                {
                    "goal": str(it.get("goal") or "").strip(),
                    "failure_class": failure_class,
                }
            )
            continue
        active_failure_classes.add(failure_class)
        filtered_items.append(it)
    items = filtered_items
    items = items[: max(1, int(limit or 3))]
    goals = [str(it.get("goal") or "").strip() for it in items if str(it.get("goal") or "").strip()]
    if not goals:
        return {
            "ok": False,
            "error": "no high-confidence self-improvement suggestions available",
            "suggestions": suggestions.get("items") or [],
            "skipped_existing": skipped_existing,
            "skipped_active_class": skipped_active_class,
            "skipped_manual_confirm": skipped_manual_confirm,
            "skipped_start_health": skipped_start_health,
            "manual_confirm": bool(manual_confirm),
            "filters": {
                "kinds": kinds or [],
                "min_priority": float(min_priority or 0.0),
                "min_confidence": float(min_confidence or 0.0),
            },
        }
    enqueue_res = enqueue_goal_queue(goals=goals, phase="draft", max_attempts=2, created_by=actor)
    if not enqueue_res.get("ok"):
        return enqueue_res
    out = {
        "ok": True,
        "enqueued": enqueue_res.get("inserted", 0),
        "items": items,
        "queue": enqueue_res,
        "skipped_existing": skipped_existing,
        "skipped_active_class": skipped_active_class,
        "skipped_manual_confirm": skipped_manual_confirm,
        "skipped_start_health": skipped_start_health,
        "manual_confirm": bool(manual_confirm),
        "phase": "draft",
        "improvement_mode_stats": suggestions.get("improvement_mode_stats") or {},
        "filters": {
            "kinds": kinds or [],
            "min_priority": float(min_priority or 0.0),
            "min_confidence": float(min_confidence or 0.0),
        },
    }
    if start_queue:
        start_res = start_goal_queue(model=model or "llama3", ollama_url=ollama_url or "", actor=actor)
        out["queue_start"] = start_res
        out["ok"] = bool(start_res.get("ok"))
        if not start_res.get("ok"):
            out["error"] = start_res.get("error")
    return out


def _is_weak_or_noop_draft(draft: Dict) -> tuple[bool, str]:
    find_text = str(draft.get("find_text") or "")
    replace_text = str(draft.get("replace_text") or "")
    note_text = str(draft.get("note") or "")
    find_norm = find_text.strip()
    repl_norm = replace_text.strip()
    note_norm = note_text.strip().lower()

    if not find_norm:
        return True, "empty find_text"
    if find_norm == repl_norm:
        return True, "no-op draft (find_text equals replace_text)"
    if len(find_norm) < 8:
        return True, "find_text too short"
    if not repl_norm and len(find_norm) < 120:
        return True, "replace_text empty for a very small code block"
    if "\n" not in find_norm and len(find_norm) < 16:
        return True, "find_text too generic"
    if "\n" not in find_norm and "=" in find_norm and "=" not in repl_norm:
        return True, "assignment draft is too partial (missing full replacement expression)"
    if find_norm.endswith(("= \"", "= '", ": \"", ": '", "(\"", "('")):
        return True, "find_text ends inside a literal or call and is too partial"
    if repl_norm.startswith(("\"", "'")) and "=" in find_norm and "=" not in repl_norm:
        return True, "replace_text is only a literal and would corrupt assignment structure"
    if (
        "\n" not in find_norm
        and "(" in find_norm
        and ")" in find_norm
        and find_norm.rstrip().endswith(":")
        and "def " not in find_norm
        and "async def " not in find_norm
        and (repl_norm.startswith(("return ", '"', "'", "None", "pass")) or "\n" not in repl_norm)
    ):
        return True, "find_text is only a bare function signature fragment"
    if find_norm.startswith(("def ", "async def ", "class ")) and not repl_norm:
        return True, "code structure deletion is too risky"
    if find_norm.startswith(("def ", "async def ")) and ":" in find_norm and "def " not in repl_norm and "async def " not in repl_norm:
        return True, "function definition would be corrupted"
    if find_norm.startswith("class ") and ":" in find_norm and "class " not in repl_norm:
        return True, "class definition would be corrupted"
    if (
        "Du erzeugst sichere, kleine Code-Patches als JSON." in find_text
        and '"content": ""' in replace_text
    ):
        return True, "system prompt content was emptied"
    if (
        "Du erzeugst sichere, kleine Code-Patches als JSON." in find_text
        and '"system": ""' in replace_text
    ):
        return True, "generate system prompt was emptied"

    bool_flip_pairs = [
        ("_system_active = True", "_system_active = False"),
        ("_system_active=True", "_system_active=False"),
        ("_ACTIVE = True", "_ACTIVE = False"),
        ("_ACTIVE=True", "_ACTIVE=False"),
        ("active = True", "active = False"),
        ("active=True", "active=False"),
        ("enabled = True", "enabled = False"),
        ("enabled=True", "enabled=False"),
    ]
    for old_text, new_text in bool_flip_pairs:
        if old_text in find_text and new_text in replace_text:
            return True, f"unsafe disable-only draft ({old_text} -> {new_text})"

    lower_find = find_text.lower()
    lower_repl = replace_text.lower()
    if "return true" in lower_find and "return false" in lower_repl:
        return True, "unsafe disable-only draft (return true -> return false)"
    if '"status": "ok"' in lower_find and '"status": "disabled"' in lower_repl:
        return True, 'unsafe disable-only draft (status ok -> disabled)'
    if "'status': 'ok'" in lower_find and "'status': 'disabled'" in lower_repl:
        return True, "unsafe disable-only draft (status ok -> disabled)"
    if "start(" in lower_find and "return false" in lower_repl and ("disable" in note_norm or "deaktiv" in note_norm):
        return True, "unsafe draft disables start path instead of fixing cause"
    if "module_status[" in lower_find and "module_status[" in lower_repl:
        if ('"active"' in lower_find or "'active'" in lower_find) and (
            '"initialized"' in lower_repl or "'initialized'" in lower_repl
        ):
            return True, "cosmetic module status relabel without root-cause fix"
        if ('"active"' in lower_find or "'active'" in lower_find) and (
            '"stopped"' in lower_repl or "'stopped'" in lower_repl or '"disabled"' in lower_repl or "'disabled'" in lower_repl
        ):
            return True, "unsafe module status downgrade without root-cause fix"
        if find_norm.count("\n") <= 2 and repl_norm.count("\n") <= 2:
            return True, "module status string tweak is too small to be a real self-improvement fix"

    disable_terms = ("disable", "disabled", "deactivate", "deaktiv", "abschalt", "turn off", "ausschalten")
    if any(term in note_norm for term in disable_terms):
        return True, "draft note suggests disabling behavior instead of fixing root cause"
    return False, ""


def _self_improvement_draft_needs_root_cause_fix(*, draft: Dict[str, Any], failure_class: str, function_hint: str) -> tuple[bool, str]:
    fc = _normalize_failure_class(failure_class)
    find_text = str(draft.get("find_text") or "")
    replace_text = str(draft.get("replace_text") or "")
    note_text = str(draft.get("note") or "")
    combined = "\n".join([find_text, replace_text, note_text]).lower()
    find_lower = find_text.lower()
    replace_lower = replace_text.lower()
    if fc == "agent_guard":
        needed = ("knowledge", "sandbox", "verify", "guard", "context", "task", "goal")
        if not any(token in combined for token in needed):
            return False, "self-improvement draft does not touch guard/context root cause"
    elif fc == "autodraft_json":
        strong_needed = (
            "_extract_json",
            "_extract_json_object",
            "_try_parse_json",
            "_extract_balanced_json_candidate",
            "response_format",
            '"format": "json"',
            "json.loads",
        )
        if not any(token in combined for token in strong_needed):
            return False, "self-improvement draft does not touch json parsing root cause"
        prompt_only_markers = ('"role": "system"', '"content":', '"system":', "code-patches as json", "code-patches als json")
        if any(marker in find_lower for marker in prompt_only_markers) and not any(
            token in combined for token in ("_extract_json", "_extract_json_object", "_try_parse_json", "_extract_balanced_json_candidate", "response_format")
        ):
            return False, "self-improvement draft only edits prompt text instead of json parsing logic"
        if '"content": ""' in replace_lower or '"system": ""' in replace_lower:
            return False, "self-improvement draft weakens json prompt contract instead of parser logic"
    elif fc == "ollama_integration":
        strong_needed = (
            "_candidate_ollama_urls",
            "response_mode",
            "/api/chat",
            "/api/generate",
            "/v1/chat/completions",
            "response_format",
            "target_url",
        )
        if not any(token in combined for token in strong_needed):
            return False, "self-improvement draft does not touch ollama integration root cause"
        if find_lower.startswith("def _candidate_ollama_urls") and not replace_lower.startswith("def _candidate_ollama_urls"):
            return False, "self-improvement draft corrupts ollama endpoint helper signature"
    elif fc == "agent_queue":
        needed = ("queue", "retry", "running", "planned", "status", "worker")
        if not any(token in combined for token in needed):
            return False, "self-improvement draft does not touch queue root cause"
    elif fc == "sandbox_tooling":
        needed = ("runner", "tool", "bash", "wsl", "path", "dependency", "sandbox")
        if not any(token in combined for token in needed):
            return False, "self-improvement draft does not touch sandbox tooling root cause"
    elif fc == "apply_verify":
        needed = ("verify", "apply", "review", "rollback", "preflight")
        if not any(token in combined for token in needed):
            return False, "self-improvement draft does not touch apply/verify root cause"
    if function_hint and function_hint.lower() not in combined and "def " + function_hint.lower() not in combined:
        # Function hints are optional, but a matching note or surrounding change is a positive signal.
        pass
    return True, ""


def _read_workspace_text(rel_path: str) -> str:
    rel = str(rel_path or "").strip()
    if not rel:
        return ""
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        abs_path = os.path.abspath(os.path.join(root, rel))
        if os.path.commonpath([abs_path, root]) != root or not os.path.isfile(abs_path):
            return ""
        with open(abs_path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def _template_patch_for_self_improvement(
    *,
    failure_class: str,
    file_path: str,
    function_hint: str,
) -> Dict[str, Any]:
    fc = _normalize_failure_class(failure_class)
    rel = str(file_path or "").strip().replace("\\", "/")
    source = _read_workspace_text(rel)
    if not source:
        return {"ok": False, "error": "template source file unreadable"}

    if fc == "agent_guard" and rel == "modules/agent/service.py":
        find_text = "\n".join(
            [
                '    if phase == "ship" and status not in {"planned"}:',
                '        knowledge_ids = _extract_knowledge_ids_from_note(task.get("note") or "")',
                '        sandbox_languages = _extract_sandbox_languages_from_note(task.get("note") or "")',
                "        has_sandbox_context = False",
                "        if sandbox_languages:",
                '            sandbox_ctx = _retrieve_sandbox_context(resolver={"sandbox_languages": sandbox_languages}, limit_runs=4)',
                '            has_sandbox_context = bool((sandbox_ctx.get("summary") or []) or (sandbox_ctx.get("runs") or []))',
                "        if not knowledge_ids and not has_sandbox_context:",
                "            return {",
                '                "ok": False,',
                '                "error": "task has no ranked knowledge context attached",',
                '                "reason": "missing knowledge_ids",',
                '                "file_path": file_path,',
                '                "verify_root": verify_root,',
                "            }",
            ]
        )
        replace_text = "\n".join(
            [
                '    if phase == "ship" and status not in {"planned"}:',
                '        note_text = task.get("note") or ""',
                "        knowledge_ids = _extract_knowledge_ids_from_note(note_text)",
                "        sandbox_languages = _extract_sandbox_languages_from_note(note_text)",
                "        if not sandbox_languages:",
                "            resolver = _resolve_goal_context(",
                '                goal=task.get("goal") or "",',
                "                file_path=file_path,",
                "                verify_root=verify_root,",
                "            )",
                '            sandbox_languages = list(resolver.get("sandbox_languages") or resolver.get("language_hints") or [])',
                "        has_sandbox_context = False",
                "        if sandbox_languages:",
                '            sandbox_ctx = _retrieve_sandbox_context(resolver={"sandbox_languages": sandbox_languages}, limit_runs=4)',
                '            has_sandbox_context = bool((sandbox_ctx.get("summary") or []) or (sandbox_ctx.get("runs") or []))',
                "        if not knowledge_ids and not has_sandbox_context:",
                "            return {",
                '                "ok": False,',
                '                "error": "task has no ranked knowledge context attached",',
                '                "reason": "missing knowledge_ids and sandbox context",',
                '                "file_path": file_path,',
                '                "verify_root": verify_root,',
                "            }",
            ]
        )
        if find_text in source:
            return {
                "ok": True,
                "find_text": find_text,
                "replace_text": replace_text,
                "expected_count": 1,
                "note": "Template-Fix: Guard zieht fehlende sandbox_languages aus dem Resolver nach und meldet den Kontextfehler praeziser.",
                "strategy": "template_constrained_patch",
                "template_name": "agent_guard_context_fallback",
            }

    if fc == "ollama_integration" and rel == "modules/agent/autodraft.py":
        find_text = """def _candidate_ollama_urls(url: str) -> list[str]:
    raw = str(url or "").strip()
    if not raw:
        return []
    base = raw
    if "/api/" in raw:
        base = raw.split("/api/", 1)[0]
    elif "/v1/" in raw:
        base = raw.split("/v1/", 1)[0]
    targets = [
        {"url": raw, "mode": "chat"},
        {"url": base.rstrip("/") + "/api/generate", "mode": "generate"},
        {"url": base.rstrip("/") + "/v1/chat/completions", "mode": "openai_chat"},
    ]
    deduped = []
    seen = set()
    for item in targets:
        url_value = str(item.get("url") or "").strip()
        if not url_value or url_value in seen:
            continue
        seen.add(url_value)
        deduped.append(item)
    return deduped"""
        replace_text = """def _candidate_ollama_urls(url: str) -> list[str]:
    raw = str(url or "").strip()
    if not raw:
        return []
    base = raw.rstrip("/")
    chat_url = raw
    if "/api/" in raw:
        base = raw.split("/api/", 1)[0].rstrip("/")
        chat_url = raw
    elif "/v1/" in raw:
        base = raw.split("/v1/", 1)[0].rstrip("/")
        chat_url = base + "/api/chat"
    else:
        chat_url = base + "/api/chat"
    targets = [
        {"url": chat_url, "mode": "chat"},
        {"url": base + "/api/generate", "mode": "generate"},
        {"url": base + "/v1/chat/completions", "mode": "openai_chat"},
    ]
    deduped = []
    seen = set()
    for item in targets:
        url_value = str(item.get("url") or "").strip()
        if not url_value or url_value in seen:
            continue
        seen.add(url_value)
        deduped.append(item)
    return deduped"""
        if find_text in source:
            return {
                "ok": True,
                "find_text": find_text,
                "replace_text": replace_text,
                "expected_count": 1,
                "note": "Template-Fix: Basis-URL fuer Ollama sauber auf /api/chat normalisieren und Fallback-Kandidaten stabil halten.",
                "strategy": "template_constrained_patch",
                "template_name": "ollama_candidate_urls_base_normalization",
            }

    if fc == "autodraft_json" and rel == "modules/agent/autodraft.py":
        find_text = """def _try_parse_json_object(raw: str) -> Optional[Dict]:
    text = (raw or "").strip()
    if not text:
        return None
    variants = [text]
    no_trailing_commas = re.sub(r",(\\s*[}\\]])", r"\\1", text)
    if no_trailing_commas != text:
        variants.append(no_trailing_commas)
    for variant in variants:
        try:
            obj = json.loads(variant)
        except Exception:
            continue
        if isinstance(obj, dict):
            return obj
    return None"""
        replace_text = """def _try_parse_json_object(raw: str) -> Optional[Dict]:
    text = (raw or "").strip()
    if not text:
        return None
    variants = [text]
    normalized_quotes = (
        text.replace("\\u201c", '"')
        .replace("\\u201d", '"')
        .replace("\\u2018", "'")
        .replace("\\u2019", "'")
    )
    if normalized_quotes != text:
        variants.append(normalized_quotes)
    no_trailing_commas = re.sub(r",(\\\\s*[}\\]])", r"\\1", normalized_quotes)
    if no_trailing_commas not in variants:
        variants.append(no_trailing_commas)
    py_literalish = re.sub(r"\\bNone\\b", "null", no_trailing_commas)
    py_literalish = re.sub(r"\\bTrue\\b", "true", py_literalish)
    py_literalish = re.sub(r"\\bFalse\\b", "false", py_literalish)
    if py_literalish not in variants:
        variants.append(py_literalish)
    decoder = json.JSONDecoder()
    for variant in variants:
        try:
            obj = json.loads(variant)
        except Exception:
            obj = None
        if isinstance(obj, dict):
            return obj
        try:
            decoded, end = decoder.raw_decode(variant)
        except Exception:
            continue
        if isinstance(decoded, dict) and end > 0:
            return decoded
    return None"""
        if find_text in source:
            return {
                "ok": True,
                "find_text": find_text,
                "replace_text": replace_text,
                "expected_count": 1,
                "note": "Template-Fix: JSON-Parser robuster gegen Smart Quotes, Python-Literale, trailing commas und Prefix-Objekte machen.",
                "strategy": "template_constrained_patch",
                "template_name": "autodraft_json_parser_hardening",
            }

    return {"ok": False, "error": f"no constrained template available for {fc}:{function_hint or rel}"}


def _validate_python_draft_syntax(*, file_path: str, draft: Dict[str, Any]) -> tuple[bool, str]:
    rel = str(file_path or "").strip()
    if not rel.lower().endswith(".py"):
        return True, ""
    source = _read_workspace_text(rel)
    if not source:
        return True, ""

    find_text = str(draft.get("find_text") or "")
    replace_text = str(draft.get("replace_text") or "")
    if not find_text:
        return False, "python draft has empty find_text"

    occurrences = source.count(find_text)
    if occurrences <= 0:
        return False, "python draft find_text not found for syntax validation"

    expected_count = draft.get("expected_count")
    if expected_count is not None:
        try:
            expected_count = int(expected_count)
        except Exception:
            expected_count = None
    replace_count = expected_count if isinstance(expected_count, int) and expected_count > 0 else 1
    candidate = source.replace(find_text, replace_text, replace_count)
    try:
        compile(candidate, rel, "exec")
        return True, ""
    except SyntaxError as exc:
        return False, f"python draft would create invalid syntax: {exc.msg} (line {exc.lineno})"
    except Exception as exc:
        return False, f"python draft compile validation failed: {exc}"


def _self_improvement_related_symbols(*, failure_class: str, function_hint: str) -> list[str]:
    fc = _normalize_failure_class(failure_class)
    symbols: list[str] = []
    hint = str(function_hint or "").strip()
    if hint:
        for part in re.split(r"[/:]", hint):
            clean = str(part or "").strip()
            if clean and clean not in symbols:
                symbols.append(clean)
    extra_by_class = {
        "agent_guard": [
            "_verify_gate_for_task",
            "_retrieve_knowledge_for_goal",
            "_resolve_goal_context",
            "_retrieve_sandbox_context",
            "_build_prompt_knowledge_context",
            "_extract_knowledge_ids_from_note",
            "knowledge_ids",
            "verify_root",
            "sandbox_ctx",
        ],
        "ollama_integration": [
            "_candidate_ollama_urls",
            "_request_model_json_direct",
            "_request_model_json",
            "target_url",
            "response_mode",
            "ollama_url",
            "/api/chat",
            "/api/generate",
            "/v1/chat/completions",
        ],
        "autodraft_json": [
            "_extract_json_object",
            "_extract_balanced_json_candidate",
            "_try_parse_json_object",
            "response_format",
            "\"format\": \"json\"",
        ],
        "agent_queue": [
            "_goal_queue_worker",
            "claim_next_goal_queue_item",
            "retry_goal_queue_item",
            "update_goal_queue_item",
        ],
        "sandbox_tooling": [
            "_run_external_check_isolated",
            "_tool_runtime_ok",
            "_wsl_available",
        ],
    }
    for item in extra_by_class.get(fc, []):
        if item not in symbols:
            symbols.append(item)
    return symbols


def _symbol_scope_windows(file_text: str, symbol: str) -> list[tuple[int, int]]:
    text = str(file_text or "")
    sym = str(symbol or "").strip()
    if not text or not sym:
        return []
    windows: list[tuple[int, int]] = []
    def_patterns = [
        rf"^def\s+{re.escape(sym)}\s*\(",
        rf"^async\s+def\s+{re.escape(sym)}\s*\(",
    ]
    for pattern in def_patterns:
        match = re.search(pattern, text, flags=re.MULTILINE)
        if not match:
            continue
        start = match.start()
        next_match = re.search(r"^(?:async\s+def|def|class)\s+\w+", text[match.end():], flags=re.MULTILINE)
        end = len(text) if not next_match else match.end() + next_match.start()
        windows.append((start, end))
        return windows
    lowered = text.lower()
    pos = lowered.find(sym.lower())
    if pos != -1:
        windows.append((max(0, pos - 120), min(len(text), pos + 800)))
    return windows


def _self_improvement_draft_targets_relevant_scope(
    *,
    draft: Dict[str, Any],
    file_path: str,
    failure_class: str,
    function_hint: str,
) -> tuple[bool, str]:
    file_text = _read_workspace_text(file_path)
    if not file_text:
        return True, ""

    symbols = _self_improvement_related_symbols(failure_class=failure_class, function_hint=function_hint)
    if not symbols:
        return True, ""

    find_text = str(draft.get("find_text") or "")
    replace_text = str(draft.get("replace_text") or "")
    note_text = str(draft.get("note") or "")
    combined = "\n".join([find_text, replace_text, note_text]).lower()
    symbol_hits = [sym for sym in symbols if str(sym).strip() and str(sym).lower() in combined]
    if symbol_hits:
        return True, ""

    find_pos = file_text.find(find_text) if find_text else -1
    if find_pos == -1:
        return False, "self-improvement draft does not target the hinted function scope"

    windows: list[tuple[int, int]] = []
    for sym in symbols:
        windows.extend(_symbol_scope_windows(file_text, str(sym or "").strip()))
    if not windows:
        return True, ""
    if any(start <= find_pos <= end for start, end in windows):
        return True, ""
    return False, "self-improvement draft targets the wrong code area for this failure class"


def init_db() -> None:
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_tasks (
                task_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                goal TEXT,
                file_path TEXT NOT NULL,
                find_text TEXT NOT NULL,
                replace_text TEXT NOT NULL,
                expected_count INTEGER,
                note TEXT,
                verify_root TEXT,
                proposal_id TEXT,
                proposal_token TEXT,
                created_by TEXT,
                approved_by TEXT,
                applied_by TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_error TEXT
            );
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                ts TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT,
                payload TEXT
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_agent_tasks_status ON agent_tasks(status);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_agent_events_task ON agent_events(task_id);")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_goal_queue (
                queue_id TEXT PRIMARY KEY,
                goal TEXT NOT NULL,
                phase TEXT NOT NULL,
                status TEXT NOT NULL,
                max_attempts INTEGER NOT NULL DEFAULT 1,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                task_id TEXT,
                created_by TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                updated_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_agent_goal_queue_status ON agent_goal_queue(status);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_agent_goal_queue_created ON agent_goal_queue(created_at);")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_backup_incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                backup_path TEXT NOT NULL,
                task_id TEXT,
                restore_reason TEXT,
                root_cause TEXT,
                corrective_goal TEXT,
                created_by TEXT,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'open'
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_agent_backup_incidents_ts ON agent_backup_incidents(ts);")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_improvement_strategy_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                task_id TEXT,
                failure_class TEXT,
                improvement_mode TEXT,
                draft_strategy TEXT,
                template_name TEXT,
                status TEXT,
                error TEXT
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_agent_improvement_strategy_runs_ts ON agent_improvement_strategy_runs(ts);")

        task_cols = [r[1] for r in con.execute("PRAGMA table_info(agent_tasks);").fetchall()]
        if "simulation_command" not in task_cols:
            con.execute("ALTER TABLE agent_tasks ADD COLUMN simulation_command TEXT;")
        if "auto_fix_count" not in task_cols:
            con.execute("ALTER TABLE agent_tasks ADD COLUMN auto_fix_count INTEGER NOT NULL DEFAULT 0;")
        if "auto_fix_limit" not in task_cols:
            con.execute("ALTER TABLE agent_tasks ADD COLUMN auto_fix_limit INTEGER NOT NULL DEFAULT 3;")
        if "simulation_status" not in task_cols:
            con.execute("ALTER TABLE agent_tasks ADD COLUMN simulation_status TEXT;")

        con.commit()
    finally:
        con.close()


def plan_goal(goal: str, limit: int = 8) -> Dict:
    init_db()
    goal_context = _resolve_goal_context(goal=goal, file_path="", verify_root="")
    return build_goal_plan(
        goal=goal,
        limit=limit,
        list_workspace_files=coder_service.list_workspace_files,
        goal_context=goal_context,
    )


def create_tasks_from_goal_plan(goal: str, limit: int = 3, created_by: str = "system") -> Dict:
    init_db()
    planned = plan_goal(goal=goal, limit=limit)
    if not planned.get("ok"):
        return planned

    suggestions = planned.get("suggestions") or []
    if not suggestions:
        return {
            "ok": True,
            "goal": goal,
            "created": 0,
            "items": [],
            "note": "Keine passenden Vorschlaege fuer dieses Ziel gefunden.",
        }

    now = _utc_now()
    enriched_suggestions = []
    for suggestion in suggestions:
        enriched = dict(suggestion)
        meta = _derive_self_improvement_metadata_from_goal(
            goal=goal,
            file_path=str(enriched.get("file_path") or ""),
            verify_root=str(enriched.get("verify_root") or ""),
        )
        enriched["why"] = _build_task_context_note(
            base_note=str(enriched.get("why") or ""),
            knowledge_items=[],
            resolver={},
            failure_class=meta.get("failure_class") or "",
            issue_key=meta.get("issue_key") or "",
            component=meta.get("component") or "",
            function_hint=meta.get("function_hint") or "",
            source_signal=meta.get("source_signal") or "",
            improvement_mode=_self_improvement_mode_for_failure_class(meta.get("failure_class") or "").get("mode") or "",
        )
        enriched_suggestions.append(enriched)
    created_items = repo.create_planned_tasks(
        db_path=_db_path(),
        goal=goal,
        suggestions=enriched_suggestions,
        created_by=created_by,
        now=now,
        make_task_id=lambda: str(uuid.uuid4()),
    )

    for item in created_items:
        _event(
            task_id=item["task_id"],
            event_type="task_planned_from_goal",
            actor=created_by,
            payload={"goal": goal, "file_path": item["file_path"]},
        )

    return {
        "ok": True,
        "goal": goal,
        "created": len(created_items),
        "items": created_items,
    }


def autodraft_task(
    *,
    task_id: str,
    model: str = "",
    ollama_url: str = "",
    actor: str = "system",
    progress_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
) -> Dict:
    init_db()
    model = (model or "").strip() or os.getenv("OLLAMA_MODEL") or "qwen2.5-coder:7b"
    ollama_url = (ollama_url or "").strip() or os.getenv("OLLAMA_URL") or "http://localhost:11434"
    task = repo.get_task_row(db_path=_db_path(), task_id=task_id)
    if not task:
        return {"ok": False, "error": "task not found"}

    status = (task.get("status") or "").strip()
    if status != "planned":
        return {"ok": False, "error": f"task status must be 'planned', got '{status}'"}

    goal = (task.get("goal") or "").strip() or "Improve code safely."
    file_path = (task.get("file_path") or "").strip()
    verify_root = (task.get("verify_root") or "").strip() or "."
    if not file_path:
        return {"ok": False, "error": "task has no file_path"}
    readiness = _check_ollama_readiness(ollama_url=ollama_url, model=model)
    if not readiness.get("ok"):
        try:
            from modules.ollama.ollama_control import start_ollama, ollama_running
            if not ollama_running():
                start_ollama()
                readiness = _check_ollama_readiness(ollama_url=ollama_url, model=model)
        except Exception:
            pass
    if not readiness.get("ok"):
        err = f"ollama not ready for autodraft: {readiness.get('error')}"
        logger.warning(
            "[agent] autodraft blocked by ollama readiness | task_id=%s model=%s error=%s base=%s",
            task_id,
            model,
            readiness.get("error"),
            readiness.get("base_url"),
        )
        _set_task_status(task_id, status="planned", actor=actor, error=err)
        return {
            "ok": False,
            "error": err,
            "status": "blocked",
            "readiness": readiness,
            "task_id": task_id,
        }
    self_meta = _derive_self_improvement_metadata_from_goal(goal=goal, file_path=file_path, verify_root=verify_root)
    failure_class = self_meta.get("failure_class") or ""
    improvement_mode_meta = _self_improvement_mode_for_failure_class(failure_class)
    improvement_mode = str(improvement_mode_meta.get("mode") or "free_patch")
    strategy_failure_class = failure_class or "agent_draft_quality"
    selected_model = _select_autodraft_model(model, failure_class)
    selected_timeout = _autodraft_timeout_for_failure_class(failure_class)
    selected_max_file_chars = _autodraft_max_file_chars_for_failure_class(failure_class)
    prefer_two_stage = improvement_mode == "free_patch" and _should_prefer_two_stage_for_failure_class(failure_class)
    _set_autodraft_runtime(
        task_id,
        running=True,
        actor=actor,
        requested_model=model,
        selected_model=selected_model,
        failure_class=failure_class,
        improvement_mode=improvement_mode,
        timeout_s=selected_timeout,
        max_file_chars=selected_max_file_chars,
        draft_strategy="two_stage" if prefer_two_stage else "single_stage_first",
        started_at=_utc_now(),
    )

    def _progress(step: str, payload: Optional[Dict[str, Any]] = None) -> None:
        info = payload if isinstance(payload, dict) else {}
        _set_autodraft_runtime(
            task_id,
            current_step=step,
            current_detail=str(info.get("detail") or "").strip() or None,
            current_file_path=str(info.get("file_path") or file_path).strip() or file_path,
        )
        if callable(progress_callback):
            progress_callback(step, info)

    _progress(
        "knowledge_lookup",
        {
            "task_id": task_id,
            "file_path": file_path,
            "detail": "Suche Wissenskontext und gelernte Patterns",
        },
    )
    knowledge = _retrieve_knowledge_for_goal(goal=goal, file_path=file_path, limit=5)
    resolver = knowledge.get("resolver") if isinstance(knowledge.get("resolver"), dict) else _resolve_goal_context(
        goal=goal,
        file_path=file_path,
        verify_root=verify_root,
    )
    knowledge_items = list(knowledge.get("items") or [])
    learned_patterns = _retrieve_learned_patterns(goal=goal, file_path=file_path, resolver=resolver, limit=2)
    known_ids = {int(it.get("id") or 0) for it in knowledge_items if int(it.get("id") or 0) > 0}
    for item in learned_patterns:
        item_id = int(item.get("id") or 0)
        if item_id > 0 and item_id in known_ids:
            continue
        knowledge_items.insert(0, item)
        if item_id > 0:
            known_ids.add(item_id)
    knowledge["items"] = knowledge_items[:7]
    knowledge_context = _build_prompt_knowledge_context(knowledge)
    focus_context = _build_self_improvement_focus_context(
        failure_class=failure_class,
        function_hint=self_meta.get("function_hint") or "",
        file_path=file_path,
    )
    if focus_context:
        if knowledge_context:
            knowledge_context = focus_context + "\n\n" + knowledge_context
        else:
            knowledge_context = focus_context
    sandbox_ctx = _retrieve_sandbox_context(resolver=resolver, limit_runs=6)
    sandbox_context_text = str(sandbox_ctx.get("context") or "").strip()
    if sandbox_context_text:
        if knowledge_context:
            knowledge_context = knowledge_context.rstrip() + "\n\nSANDBOX CONTEXT:\n" + sandbox_context_text
        else:
            knowledge_context = "SANDBOX CONTEXT:\n" + sandbox_context_text
    knowledge_context = _trim_knowledge_context_for_failure_class(failure_class, knowledge_context)
    _progress(
        "ollama_wait",
        {
            "task_id": task_id,
            "file_path": file_path,
            "detail": f"Wissenskontext bereit ({len(knowledge_items[:7])} Treffer, sandbox_ctx={'yes' if sandbox_context_text else 'no'}, mode={improvement_mode}, max_file_chars={selected_max_file_chars}). Warte auf Ollama/{selected_model}",
        },
    )
    focus_markers = _self_improvement_related_symbols(
        failure_class=failure_class,
        function_hint=self_meta.get("function_hint") or "",
    ) if failure_class else []

    if improvement_mode == "constrained_patch":
        draft = _template_patch_for_self_improvement(
            failure_class=failure_class,
            file_path=file_path,
            function_hint=self_meta.get("function_hint") or "",
        )
        if draft.get("ok"):
            _set_autodraft_runtime(
                task_id,
                draft_strategy=str(draft.get("strategy") or "template_constrained_patch"),
                template_name=str(draft.get("template_name") or ""),
            )
            _progress(
                "proposal_create",
                {
                    "task_id": task_id,
                    "file_path": file_path,
                    "detail": f"Constrained template aktiv: {draft.get('template_name') or 'template_patch'}",
                },
            )
        else:
            _progress(
                "ollama_wait",
                {
                    "task_id": task_id,
                    "file_path": file_path,
                    "detail": f"Kein passendes Template. Fallback auf Modell/{selected_model}",
                },
            )
            draft = ollama_autodraft(
                goal=goal,
                file_path=file_path,
                model=selected_model,
                ollama_url=ollama_url,
                knowledge_context=knowledge_context,
                strict_find=False,
                timeout_s=selected_timeout,
                prefer_two_stage=prefer_two_stage,
                focus_markers=focus_markers,
                max_file_chars=selected_max_file_chars,
            )
    else:
        draft = ollama_autodraft(
            goal=goal,
            file_path=file_path,
            model=selected_model,
            ollama_url=ollama_url,
            knowledge_context=knowledge_context,
            strict_find=False,
            timeout_s=selected_timeout,
            prefer_two_stage=prefer_two_stage,
            focus_markers=focus_markers,
            max_file_chars=selected_max_file_chars,
        )
    if (
        not draft.get("ok")
        and failure_class == "ollama_integration"
        and "wall clock timeout" in str(draft.get("error") or "").lower()
    ):
        compact_chars = min(1800, selected_max_file_chars)
        _progress(
            "proposal_retry",
            {
                "task_id": task_id,
                "file_path": file_path,
                "detail": f"Ollama-Timeout. Starte ultra-kompakten Retry mit max_file_chars={compact_chars}",
            },
        )
        draft = ollama_autodraft(
            goal=goal,
            file_path=file_path,
            model=selected_model,
            ollama_url=ollama_url,
            knowledge_context="",
            strict_find=True,
            timeout_s=selected_timeout,
            prefer_two_stage=False,
            focus_markers=focus_markers,
            max_file_chars=compact_chars,
        )
    if not draft.get("ok"):
        runtime_state = _get_autodraft_runtime(task_id)
        _insert_improvement_strategy_run(
            task_id=task_id,
            failure_class=strategy_failure_class,
            improvement_mode=improvement_mode,
            draft_strategy=str(draft.get("strategy") or runtime_state.get("draft_strategy") or ""),
            template_name=str(draft.get("template_name") or runtime_state.get("template_name") or ""),
            status="failed",
            error=str(draft.get("error") or ""),
        )
        logger.warning(
            "[agent] autodraft failed | task_id=%s model=%s error=%s",
            task_id,
            selected_model,
            draft.get("error"),
        )
        _set_task_status(task_id, status="planned", actor=actor, error=draft.get("error"))
        _clear_autodraft_runtime(task_id)
        _store_failure_pattern(
            task={**task, "task_id": task_id},
            error_text=str(draft.get("error") or ""),
            failure_class=self_meta.get("failure_class") or "agent_draft_quality",
        )
        return draft

    _progress(
        "proposal_create",
        {
            "task_id": task_id,
            "file_path": file_path,
            "detail": "Draft erhalten. Erzeuge Proposal und Diff",
        },
    )
    proposal_note = _build_task_context_note(
        base_note=str(draft.get("note") or "").strip(),
        knowledge_items=knowledge_items,
        resolver=resolver,
        failure_class=self_meta.get("failure_class") or "",
        issue_key=self_meta.get("issue_key") or "",
        component=self_meta.get("component") or "",
        function_hint=self_meta.get("function_hint") or "",
        source_signal=self_meta.get("source_signal") or "",
        improvement_mode=improvement_mode,
        draft_strategy=str(draft.get("strategy") or ""),
        template_name=str(draft.get("template_name") or ""),
    )
    weak_draft, weak_reason = _is_weak_or_noop_draft(draft)
    if not weak_draft:
        syntax_ok, syntax_reason = _validate_python_draft_syntax(file_path=file_path, draft=draft)
        if not syntax_ok:
            weak_draft = True
            weak_reason = syntax_reason
    if not weak_draft:
        draft_ok, draft_reason = _self_improvement_draft_needs_root_cause_fix(
            draft=draft,
            failure_class=self_meta.get("failure_class") or "",
            function_hint=self_meta.get("function_hint") or "",
        )
        if not draft_ok:
            weak_draft = True
            weak_reason = draft_reason
        else:
            scope_ok, scope_reason = _self_improvement_draft_targets_relevant_scope(
                draft=draft,
                file_path=file_path,
                failure_class=self_meta.get("failure_class") or "",
                function_hint=self_meta.get("function_hint") or "",
            )
            if not scope_ok:
                weak_draft = True
                weak_reason = scope_reason
    proposal = coder_service.create_proposal(
        file_path=file_path,
        find_text=draft.get("find_text") or "",
        replace_text=draft.get("replace_text") or "",
        expected_count=draft.get("expected_count"),
        created_by=f"agent:auto:{actor}",
        note=proposal_note[:4000],
    ) if not weak_draft else {"ok": False, "error": weak_reason}
    retry_used = False
    retry_reason = ""
    if not proposal.get("ok"):
        proposal_error = str(proposal.get("error") or "")
        if ("find_text not found" in proposal_error.lower()) or weak_draft:
            retry_used = True
            retry_reason = proposal_error or weak_reason
            _progress(
                "proposal_retry",
                {
                    "task_id": task_id,
                    "file_path": file_path,
                    "detail": "Erster Draft war zu schwach. Versuche strengeren Find-Block",
                },
            )
            draft_retry = ollama_autodraft(
                goal=goal,
                file_path=file_path,
                model=selected_model,
                ollama_url=ollama_url,
                knowledge_context=knowledge_context,
                strict_find=True,
                timeout_s=selected_timeout,
                prefer_two_stage=prefer_two_stage,
                focus_markers=focus_markers,
                max_file_chars=selected_max_file_chars,
            )
            if draft_retry.get("ok"):
                weak_retry, weak_retry_reason = _is_weak_or_noop_draft(draft_retry)
                if not weak_retry:
                    retry_syntax_ok, retry_syntax_reason = _validate_python_draft_syntax(file_path=file_path, draft=draft_retry)
                    if not retry_syntax_ok:
                        weak_retry = True
                        weak_retry_reason = retry_syntax_reason
                if not weak_retry:
                    retry_ok, retry_reason_detail = _self_improvement_draft_needs_root_cause_fix(
                        draft=draft_retry,
                        failure_class=self_meta.get("failure_class") or "",
                        function_hint=self_meta.get("function_hint") or "",
                    )
                    if not retry_ok:
                        weak_retry = True
                        weak_retry_reason = retry_reason_detail
                    else:
                        retry_scope_ok, retry_scope_reason = _self_improvement_draft_targets_relevant_scope(
                            draft=draft_retry,
                            file_path=file_path,
                            failure_class=self_meta.get("failure_class") or "",
                            function_hint=self_meta.get("function_hint") or "",
                        )
                        if not retry_scope_ok:
                            weak_retry = True
                            weak_retry_reason = retry_scope_reason
                if weak_retry:
                    proposal = {"ok": False, "error": weak_retry_reason}
                else:
                    proposal_retry_note = _build_task_context_note(
                        base_note=str(draft_retry.get("note") or "").strip(),
                        knowledge_items=knowledge_items,
                        resolver=resolver,
                        failure_class=self_meta.get("failure_class") or "",
                        issue_key=self_meta.get("issue_key") or "",
                        component=self_meta.get("component") or "",
                        function_hint=self_meta.get("function_hint") or "",
                        source_signal=self_meta.get("source_signal") or "",
                        improvement_mode=improvement_mode,
                        draft_strategy=str(draft_retry.get("strategy") or ""),
                        template_name=str(draft_retry.get("template_name") or ""),
                    )
                    proposal = coder_service.create_proposal(
                        file_path=file_path,
                        find_text=draft_retry.get("find_text") or "",
                        replace_text=draft_retry.get("replace_text") or "",
                        expected_count=draft_retry.get("expected_count"),
                        created_by=f"agent:auto:{actor}",
                        note=proposal_retry_note[:4000],
                    )
                if proposal.get("ok"):
                    draft = draft_retry
        if not proposal.get("ok"):
            runtime_state = _get_autodraft_runtime(task_id)
            final_error = f"proposal creation failed: {proposal.get('error')}"
            _insert_improvement_strategy_run(
                task_id=task_id,
                failure_class="agent_draft_quality",
                improvement_mode=improvement_mode,
                draft_strategy=str(draft.get("strategy") or runtime_state.get("draft_strategy") or ""),
                template_name=str(draft.get("template_name") or runtime_state.get("template_name") or ""),
                status="failed",
                error=final_error,
            )
            logger.warning(
                "[agent] proposal creation failed | task_id=%s model=%s error=%s retry_used=%s",
                task_id,
                selected_model,
                proposal.get("error"),
                retry_used,
            )
            _set_task_status(task_id, status="planned", actor=actor, error=proposal.get("error"))
            _clear_autodraft_runtime(task_id)
            _store_failure_pattern(
                task={**task, "task_id": task_id},
                error_text=final_error,
                failure_class="agent_draft_quality",
            )
            return {
                "ok": False,
                "error": final_error,
                "retry_used": retry_used,
                "retry_reason": retry_reason,
            }

    _progress(
        "draft_ready",
        {
            "task_id": task_id,
            "file_path": file_path,
            "detail": f"Draft und Proposal sind bereit ({draft.get('strategy') or 'unknown'})",
        },
    )

    now = _utc_now()
    merged_note = (task.get("note") or "").strip()
    new_note = (draft.get("note") or "").strip()
    merged_note = _build_task_context_note(
        base_note=" | ".join([x for x in [merged_note, new_note] if x]),
        knowledge_items=knowledge_items,
        resolver=resolver,
        failure_class=self_meta.get("failure_class") or "",
        issue_key=self_meta.get("issue_key") or "",
        component=self_meta.get("component") or "",
        function_hint=self_meta.get("function_hint") or "",
        source_signal=self_meta.get("source_signal") or "",
        improvement_mode=improvement_mode,
        draft_strategy=str(draft.get("strategy") or ""),
        template_name=str(draft.get("template_name") or ""),
    )

    repo.update_task_after_autodraft(
        db_path=_db_path(),
        task_id=task_id,
        find_text=draft.get("find_text") or "",
        replace_text=draft.get("replace_text") or "",
        expected_count=draft.get("expected_count"),
        note=merged_note,
        proposal_id=proposal.get("proposal_id") or "",
        proposal_token=proposal.get("approval_token") or "",
        now=now,
    )
    _insert_improvement_strategy_run(
        task_id=task_id,
        failure_class=strategy_failure_class,
        improvement_mode=improvement_mode,
        draft_strategy=str(draft.get("strategy") or ""),
        template_name=str(draft.get("template_name") or ""),
        status="waiting_approval",
        error="",
    )

    _event(
        task_id=task_id,
        event_type="task_autodrafted",
        actor=actor,
        payload={
            "model": model,
            "selected_model": selected_model,
            "timeout_s": selected_timeout,
            "improvement_mode": improvement_mode,
            "proposal_id": proposal.get("proposal_id"),
            "truncated_file": draft.get("truncated_file"),
            "draft_strategy": draft.get("strategy"),
            "draft_fallback_from": draft.get("fallback_from"),
            "template_name": draft.get("template_name"),
            "retry_used": retry_used,
            "retry_reason": retry_reason,
            "knowledge_count": len(knowledge_items),
            "knowledge_ids": [it.get("id") for it in knowledge_items if it.get("id") is not None],
            "goal_context": resolver,
            "verify_root": verify_root,
        },
    )
    _clear_autodraft_runtime(task_id)

    return {
        "ok": True,
        "task_id": task_id,
        "status": "waiting_approval",
        "model": selected_model,
        "timeout_s": selected_timeout,
        "improvement_mode": improvement_mode,
        "proposal_id": proposal.get("proposal_id"),
        "approval_token": proposal.get("approval_token"),
        "file_path": file_path,
        "proposal_diff_preview": (proposal.get("diff") or "")[:4000],
        "draft_strategy": draft.get("strategy"),
        "draft_fallback_from": draft.get("fallback_from"),
        "template_name": draft.get("template_name"),
        "retry_used": retry_used,
        "retry_reason": retry_reason,
        "autodraft": {
            "find_text": draft.get("find_text"),
            "replace_text": draft.get("replace_text"),
            "expected_count": draft.get("expected_count"),
            "note": draft.get("note"),
            "strategy": draft.get("strategy"),
            "fallback_from": draft.get("fallback_from"),
        },
        "knowledge": {
            "ok": bool(knowledge.get("ok")),
            "count": len(knowledge_items),
            "retrieval_mode": knowledge.get("retrieval_mode") or "none",
            "strict_topic_filter": bool(knowledge.get("strict_topic_filter")),
            "resolver": resolver,
            "sandbox_context": {
                "ok": bool(sandbox_ctx.get("ok")),
                "languages": list(sandbox_ctx.get("languages") or []),
                "summary_count": len(sandbox_ctx.get("summary") or []),
                "run_count": len(sandbox_ctx.get("runs") or []),
            },
            "items": [
                {
                    "id": it.get("id"),
                    "title": it.get("title"),
                    "trust_score": it.get("trust_score"),
                    "status": it.get("status"),
                    "source_url": it.get("source_url"),
                    "rank_score": it.get("rank_score"),
                    "sandbox_latest": it.get("sandbox_latest"),
                }
                for it in knowledge_items
            ],
        },
    }


def _event(task_id: str, event_type: str, actor: str, payload: Optional[Dict] = None) -> None:
    event_store.record_event(
        db_path=_db_path(),
        task_id=task_id,
        ts=_utc_now(),
        event_type=event_type,
        actor=actor,
        payload=payload,
    )


def create_task(
    *,
    goal: str = "",
    file_path: str = "",
    find_text: str = "",
    replace_text: str = "",
    expected_count: Optional[int] = None,
    note: str = "",
    verify_root: str = ".",
    created_by: str = "system",
    actor: str = "",
    simulation_command: str = "",
    auto_fix_limit: int = 3,
) -> Dict:
    init_db()
    creator = created_by or actor or "system"
    proposal = coder_service.create_proposal(
        file_path=file_path,
        find_text=find_text,
        replace_text=replace_text,
        expected_count=expected_count,
        created_by=f"agent:{creator}",
        note=note,
    )
    if not proposal.get("ok"):
        return proposal

    task_id = str(uuid.uuid4())
    now = _utc_now()
    repo.insert_task_waiting_approval(
        db_path=_db_path(),
        task_id=task_id,
        goal=goal,
        file_path=file_path,
        find_text=find_text,
        replace_text=replace_text,
        expected_count=expected_count,
        note=note,
        verify_root=verify_root,
        proposal_id=proposal.get("proposal_id") or "",
        proposal_token=proposal.get("approval_token") or "",
        created_by=created_by,
        now=now,
    )

    if simulation_command or auto_fix_limit != 3:
        con = sqlite3.connect(_db_path())
        try:
            con.execute(
                "UPDATE agent_tasks SET simulation_command = ?, auto_fix_limit = ? WHERE task_id = ?;",
                ((simulation_command or "").strip(), max(0, int(auto_fix_limit or 3)), task_id),
            )
            con.commit()
        finally:
            con.close()

    _event(
        task_id=task_id,
        event_type="task_created",
        actor=created_by,
        payload={"proposal_id": proposal.get("proposal_id"), "file_path": file_path},
    )
    return {
        "ok": True,
        "task_id": task_id,
        "status": "waiting_approval",
        "proposal_id": proposal.get("proposal_id"),
    }


def _get_coder_proposal_row(proposal_id: str):
    return repo.get_coder_proposal_row(db_path=_db_path(), proposal_id=proposal_id)


def create_task_from_proposal(
    *,
    proposal_id: str,
    created_by: str = "system",
    verify_root: str = ".",
    approval_token: Optional[str] = None,
) -> Dict:
    init_db()
    proposal = _get_coder_proposal_row(proposal_id)
    if not proposal:
        return {"ok": False, "error": "proposal not found"}

    proposal_status = (proposal.get("status") or "").strip()
    if proposal_status not in {"proposed", "approved", "applied", "applied_with_errors"}:
        return {"ok": False, "error": f"proposal status '{proposal_status}' is not supported"}

    if proposal_status == "proposed" and not (approval_token or "").strip():
        return {"ok": False, "error": "approval_token is required for proposed proposals"}

    # Doppelte aktive Tasks für dasselbe Proposal vermeiden.
    existing = repo.get_latest_task_for_proposal(db_path=_db_path(), proposal_id=proposal_id)
    if existing and existing[1] not in {"failed"}:
        return {"ok": False, "error": f"task already exists for proposal: {existing[0]} ({existing[1]})"}

    task_status = "waiting_approval"
    if proposal_status == "approved":
        task_status = "approved"
    elif proposal_status == "applied":
        task_status = "done"
    elif proposal_status == "applied_with_errors":
        task_status = "done_with_warnings"

    task_id = str(uuid.uuid4())
    now = _utc_now()

    repo.insert_task_from_proposal(
        db_path=_db_path(),
        task_id=task_id,
        task_status=task_status,
        goal=f"from proposal {proposal_id}",
        file_path=proposal.get("file_path") or "",
        find_text=proposal.get("find_text") or "",
        replace_text=proposal.get("replace_text") or "",
        expected_count=proposal.get("expected_count"),
        note=proposal.get("note") or "",
        verify_root=verify_root,
        proposal_id=proposal_id,
        proposal_token=(approval_token or "").strip() or None,
        created_by=created_by,
        now=now,
    )

    _event(
        task_id=task_id,
        event_type="task_created_from_proposal",
        actor=created_by,
        payload={"proposal_id": proposal_id, "proposal_status": proposal_status},
    )
    return {
        "ok": True,
        "task_id": task_id,
        "status": task_status,
        "proposal_id": proposal_id,
    }


def _get_task_row(task_id: str):
    return repo.get_task_row(db_path=_db_path(), task_id=task_id)


def _latest_task_event_payload(task_id: str, event_type: str, limit: int = 50) -> Dict[str, Any]:
    try:
        res = event_store.list_events(db_path=_db_path(), task_id=task_id, limit=max(1, min(int(limit or 50), 200)))
        items = list(res.get("items") or [])
    except Exception:
        items = []
    wanted = str(event_type or "").strip()
    for item in items:
        if str(item.get("event_type") or "").strip() != wanted:
            continue
        payload = item.get("payload")
        if isinstance(payload, dict):
            return payload
    return {}


def _collect_failure_baseline(task: Dict[str, Any]) -> Dict[str, Any]:
    file_path = str(task.get("file_path") or "").strip()
    note = str(task.get("note") or "")
    task_id = str(task.get("task_id") or "").strip()
    failure_class = _normalize_failure_class(_extract_note_field(note, "failure_class") or "module_runtime")
    error_hint = _extract_error_hint_from_goal(task.get("goal") or "")
    rows = _recent_task_rows(limit=400)
    same_target = []
    matching = []
    for row in rows:
        if str(row.get("task_id") or "").strip() == task_id:
            continue
        if str(row.get("file_path") or "").strip() != file_path:
            continue
        row_status = str(row.get("status") or "").lower()
        if row_status not in {"failed", "blocked", "done_with_warnings"}:
            continue
        same_target.append(row)
        if error_hint and error_hint.lower() in str(row.get("last_error") or "").lower():
            matching.append(row)
    return {
        "captured_at": _utc_now(),
        "failure_class": failure_class,
        "file_path": file_path,
        "verify_root": str(task.get("verify_root") or ""),
        "issue_key": _extract_note_field(note, "issue_key") or "",
        "error_hint": error_hint,
        "historical_failures_same_target": len(same_target),
        "historical_matching_failures": len(matching) if error_hint else len(same_target),
        "verify_root_covers_file": _verify_root_covers_file(file_path=file_path, verify_root=str(task.get("verify_root") or "")),
    }


def _build_post_apply_review(task: Dict[str, Any]) -> Dict[str, Any]:
    status = str(task.get("status") or "").lower()
    if status not in {"done", "done_with_warnings"}:
        return {"ok": True, "skipped": True, "reason": "task not applied successfully yet"}

    file_path = str(task.get("file_path") or "").strip()
    if not file_path:
        return {"ok": True, "skipped": True, "reason": "task has no file_path"}

    task_id = str(task.get("task_id") or "").strip()
    task_updated = str(task.get("updated_at") or "").strip()
    error_hint = _extract_error_hint_from_goal(task.get("goal") or "")
    note = str(task.get("note") or "")
    failure_class = _normalize_failure_class(_extract_note_field(note, "failure_class") or "module_runtime")
    baseline = _latest_task_event_payload(task_id, "task_pre_apply_baseline")
    sandbox_languages = _extract_sandbox_languages_from_note(note)
    rows = _recent_task_rows(limit=400)
    historical_same_target = []
    newer_same_target = []
    for row in rows:
        if str(row.get("task_id") or "").strip() == task_id:
            continue
        if str(row.get("file_path") or "").strip() != file_path:
            continue
        row_status = str(row.get("status") or "").lower()
        if row_status not in {"failed", "blocked", "done_with_warnings"}:
            continue
        historical_same_target.append(row)
        if task_updated and str(row.get("updated_at") or "") > task_updated:
            newer_same_target.append(row)

    historical_matching = historical_same_target
    newer_matching = newer_same_target
    if error_hint:
        hint_lower = error_hint.lower()
        historical_matching = [row for row in historical_same_target if hint_lower in str(row.get("last_error") or "").lower()]
        newer_matching = [row for row in newer_same_target if hint_lower in str(row.get("last_error") or "").lower()]

    state = "clean_so_far"
    if newer_matching:
        state = "regressed"
    elif historical_matching:
        state = "improved_so_far"
    elif newer_same_target:
        state = "new_failures_other_error"

    sandbox_summary = []
    if sandbox_languages:
        sandbox_ctx = _retrieve_sandbox_context(resolver={"sandbox_languages": sandbox_languages}, limit_runs=4)
        sandbox_summary = list(sandbox_ctx.get("summary") or [])

    return {
        "ok": True,
        "state": state,
        "failure_class": failure_class,
        "file_path": file_path,
        "verify_root": str(task.get("verify_root") or ""),
        "verify_root_covers_file": _verify_root_covers_file(file_path=file_path, verify_root=str(task.get("verify_root") or "")),
        "error_hint": error_hint,
        "historical_failures_same_target": len(historical_same_target),
        "historical_matching_failures": len(historical_matching),
        "newer_failures_same_target": len(newer_same_target),
        "newer_matching_failures": len(newer_matching),
        "baseline_historical_failures_same_target": int(baseline.get("historical_failures_same_target") or 0),
        "baseline_historical_matching_failures": int(baseline.get("historical_matching_failures") or 0),
        "baseline_verify_root_covers_file": baseline.get("verify_root_covers_file"),
        "addressed_preexisting_issue": int(baseline.get("historical_matching_failures") or 0) > 0,
        "pre_apply_baseline_present": bool(baseline),
        "sandbox_languages": sandbox_languages,
        "sandbox_summary": sandbox_summary,
        "regression_check": {
            "same_error_reduced": state in {"clean_so_far", "improved_so_far"},
            "same_error_regressed": state == "regressed",
            "verify_covered": _verify_root_covers_file(file_path=file_path, verify_root=str(task.get("verify_root") or "")),
            "sandbox_observed": bool(sandbox_summary),
            "had_preexisting_matching_failures": int(baseline.get("historical_matching_failures") or 0) > 0,
        },
    }


def get_task(task_id: str) -> Dict:
    row = _get_task_row(task_id)
    if not row:
        return {"ok": False, "error": "task not found"}
    proposal_id = str(row.get("proposal_id") or "").strip()
    if proposal_id:
        try:
            proposal = _get_coder_proposal_row(proposal_id)
            if proposal:
                row["proposal_diff_preview"] = (proposal.get("diff") or "")[:4000]
        except Exception as exc:
            logger.warning("[agent] get_task diff lookup failed | task_id=%s proposal_id=%s error=%s", task_id, proposal_id, exc)
    row.pop("proposal_token", None)
    row["knowledge_ids"] = _extract_knowledge_ids_from_note(row.get("note") or "")
    row["issue_key"] = _extract_note_field(row.get("note") or "", "issue_key")
    row["failure_class"] = _normalize_failure_class(_extract_note_field(row.get("note") or "", "failure_class") or "module_runtime")
    row["component"] = _extract_note_field(row.get("note") or "", "component")
    row["function_hint"] = _extract_note_field(row.get("note") or "", "function_hint")
    row["source_signal"] = _extract_note_field(row.get("note") or "", "source_signal")
    row["goal_context"] = _resolve_goal_context(
        goal=row.get("goal") or "",
        file_path=row.get("file_path") or "",
        verify_root=row.get("verify_root") or "",
    )
    if row["knowledge_ids"]:
        try:
            from modules.knowledge import service as knowledge_service

            items_res = knowledge_service.get_programming_knowledge_items(item_ids=row["knowledge_ids"])
            if items_res.get("ok"):
                row["knowledge_items"] = items_res.get("items") or []
        except Exception as exc:
            logger.warning("[agent] get_task knowledge item lookup failed | task_id=%s error=%s", task_id, exc)
    latest_feedback = _latest_knowledge_feedback_for_task(task_id)
    if latest_feedback:
        row["knowledge_feedback_latest"] = latest_feedback
    runtime = _expire_stale_autodraft_runtime_if_needed(task_id)
    if runtime:
        row["autodraft_runtime"] = runtime
    row["post_apply_review"] = _build_post_apply_review(row)
    return {"ok": True, "task": row}


def list_tasks(status: Optional[str] = None, limit: int = 50) -> Dict:
    init_db()
    lim = max(1, min(int(limit or 50), 500))
    rows = repo.list_tasks(db_path=_db_path(), status=status, limit=lim)
    return {"ok": True, "items": rows}


def purge_stale_tasks(
    *,
    actor: str = "system",
    statuses: Optional[list[str]] = None,
    created_by_prefixes: Optional[list[str]] = None,
    older_than_hours: int = 1,
) -> Dict:
    init_db()
    wanted_statuses = statuses or ["planned", "waiting_approval", "failed"]
    prefixes = created_by_prefixes or ["dashboard", "dashboard-simple", "codex"]
    raw_hours = 1 if older_than_hours is None else older_than_hours
    try:
        hours = int(raw_hours)
    except Exception:
        hours = 1
    hours = max(0, min(hours, 24 * 30))
    older_than_ts = None
    if hours > 0:
        older_than_ts = (datetime.utcnow() - timedelta(hours=hours)).replace(microsecond=0).isoformat() + "Z"
    deleted = repo.delete_tasks(
        db_path=_db_path(),
        statuses=wanted_statuses,
        created_by_prefixes=prefixes,
        older_than_ts=older_than_ts,
    )
    logger.info(
        "[agent] stale task purge | actor=%s deleted=%s statuses=%s prefixes=%s older_than_hours=%s",
        actor,
        deleted,
        wanted_statuses,
        prefixes,
        hours,
    )
    return {
        "ok": True,
        "deleted": deleted,
        "statuses": wanted_statuses,
        "created_by_prefixes": prefixes,
        "older_than_hours": hours,
        "older_than_ts": older_than_ts,
    }


def start_autodraft_task_async(
    *,
    task_id: str,
    model: str,
    ollama_url: str,
    actor: str = "system",
) -> Dict:
    task = _get_task_row(task_id)
    if not task:
        return {"ok": False, "error": "task not found"}
    with _AUTODRAFT_LOCK:
        existing = dict(_AUTODRAFT_THREADS.get(task_id) or {})
        if existing.get("running"):
            return {"ok": True, "task_id": task_id, "status": "running", "runtime": existing}
        _AUTODRAFT_THREADS[task_id] = {
            "running": True,
            "actor": actor,
            "requested_model": model,
            "current_step": "queued",
            "current_detail": "Autodraft im Hintergrund eingeplant",
            "started_at": _utc_now(),
            "updated_at": _utc_now(),
        }

    def _worker() -> None:
        try:
            autodraft_task(
                task_id=task_id,
                model=model,
                ollama_url=ollama_url,
                actor=actor,
            )
        except Exception as exc:
            logger.error("[agent] autodraft async exception | task_id=%s actor=%s error=%s", task_id, actor, exc, exc_info=True)
            _set_task_status(task_id, status="planned", actor=actor, error=f"autodraft async exception: {exc}")
        finally:
            _clear_autodraft_runtime(task_id)

    thread = threading.Thread(target=_worker, name=f"phoenix-autodraft-{task_id[:8]}", daemon=True)
    thread.start()
    return {
        "ok": True,
        "task_id": task_id,
        "status": "started",
        "async": True,
        "runtime": _get_autodraft_runtime(task_id),
    }


def approve_task(task_id: str, approved_by: str = "user") -> Dict:
    task = _get_task_row(task_id)
    if not task:
        return {"ok": False, "error": "task not found"}
    if task["status"] not in {"waiting_approval", "running"}:
        return {"ok": False, "error": f"task is in status '{task['status']}'"}

    res = coder_service.approve_proposal(
        proposal_id=task["proposal_id"],
        approval_token=task["proposal_token"],
        approved_by=f"agent:{approved_by}",
    )
    if not res.get("ok"):
        _set_task_status(task_id, status="failed", actor=approved_by, error=res.get("error"))
        return res

    _set_task_status(task_id, status="approved", actor=approved_by, approved_by=approved_by)
    _event(task_id, "task_approved", approved_by, {})
    return {"ok": True, "task_id": task_id, "status": "approved"}


def apply_task(task_id: str, applied_by: str = "system") -> Dict:
    task = _get_task_row(task_id)
    if not task:
        return {"ok": False, "error": "task not found"}
    if task["status"] not in {"approved", "applied_with_errors", "running"}:
        return {"ok": False, "error": f"task is in status '{task['status']}'"}

    pre_apply_baseline = _collect_failure_baseline({**task, "task_id": task_id})
    _event(
        task_id,
        "task_pre_apply_baseline",
        applied_by,
        pre_apply_baseline,
    )

    backup_res = _create_project_backup(task=task, actor=applied_by)
    if not backup_res.get("ok"):
        _set_task_status(task_id, status="failed", actor=applied_by, error=backup_res.get("error"))
        _event(task_id, "task_backup_failed", applied_by, {"error": backup_res.get("error")})
        return {"ok": False, "error": backup_res.get("error"), "backup": backup_res}
    _event(
        task_id,
        "task_backup_created",
        applied_by,
        {
            "path": backup_res.get("path"),
            "file_count": backup_res.get("file_count"),
            "backup_count": backup_res.get("backup_count"),
            "warning": backup_res.get("warning"),
        },
    )

    v_root = task.get("verify_root") or "."
    from modules.gitops import service as gitops_service
    git_branch_res = None
    if gitops_service.health(v_root).get("inside_work_tree"):
        git_branch_res = gitops_service.checkout_or_create_branch(v_root, branch_name=f"phoenix/task-{task_id[:8]}")
        _event(task_id, "task_git_branch", applied_by, git_branch_res)

    res = coder_service.apply_proposal(
        proposal_id=task["proposal_id"],
        applied_by=f"agent:{applied_by}",
        verify_root=v_root,
    )

    sim_res = None
    sim_command = (task.get("simulation_command") or "").strip()
    if res.get("ok") and sim_command:
        from .simulation import run_simulation
        sim_res = run_simulation(command=sim_command, cwd=v_root)
        _event(
            task_id,
            "task_simulation_run",
            applied_by,
            sim_res,
        )

    final_status = "done"
    if not res.get("ok"):
        final_status = "failed"
    elif sim_res and not sim_res.get("ok"):
        final_status = "failed"
    elif res.get("status") == "applied_with_errors":
        final_status = "done_with_warnings"

    git_commit_res = None
    if final_status in {"done", "done_with_warnings"} and gitops_service.health(v_root).get("inside_work_tree"):
        target_file = task.get("target_file") or "workspace"
        git_commit_res = gitops_service.commit_all(v_root, message=f"phoenix(agent): applied task {task_id[:8]} - {target_file}")
        _event(task_id, "task_git_commit", applied_by, git_commit_res)

    task_error = None
    if not res.get("ok"):
        task_error = (res.get("apply") or {}).get("error") or res.get("error")
    elif sim_res and not sim_res.get("ok"):
        task_error = f"Simulation failed (exit {sim_res.get('exit_code')}): {sim_res.get('error') or sim_res.get('stderr') or sim_res.get('stdout')}"

    _set_task_status(
        task_id,
        status=final_status,
        actor=applied_by,
        applied_by=applied_by,
        error=task_error,
    )
    _event(
        task_id,
        "task_applied",
        applied_by,
        {
            "result_status": res.get("status"),
            "safe_apply": _safe_apply_summary(res),
            "simulation": sim_res,
            "git_branch": git_branch_res,
            "git_commit": git_commit_res,
            "backup": {
                "path": backup_res.get("path"),
                "backup_count": backup_res.get("backup_count"),
                "warning": backup_res.get("warning"),
            },
        },
    )

    auto_fix_count = int(task.get("auto_fix_count") or 0)
    auto_fix_limit = int(task.get("auto_fix_limit") or 3)
    if final_status == "failed" and auto_fix_count < auto_fix_limit:
        next_count = auto_fix_count + 1
        con = sqlite3.connect(_db_path())
        try:
            con.execute("UPDATE agent_tasks SET auto_fix_count = ? WHERE task_id = ?;", (next_count, task_id))
            con.commit()
        finally:
            con.close()

        err_feedback = {
            "error": task_error or "Unknown failure",
            "stderr": sim_res.get("stderr") if sim_res else "",
            "stdout": sim_res.get("stdout") if sim_res else "",
            "previous_find": task.get("find_text"),
            "previous_replace": task.get("replace_text"),
        }
        _event(
            task_id,
            "task_auto_fix_triggered",
            applied_by,
            {"attempt": next_count, "limit": auto_fix_limit, "feedback": err_feedback},
        )

    knowledge_feedback = None
    learned_pattern = None
    knowledge_ids = _extract_knowledge_ids_from_note(task.get("note") or "")
    if knowledge_ids:
        outcome = "failed"
        if final_status == "done":
            outcome = "success"
        elif final_status == "done_with_warnings":
            outcome = "done_with_warnings"

        try:
            from modules.knowledge import service as knowledge_service

            feedback_res = knowledge_service.apply_programming_knowledge_feedback(
                item_ids=knowledge_ids,
                outcome=outcome,
            )
            knowledge_feedback = feedback_res
            _event(
                task_id,
                "task_knowledge_feedback",
                applied_by,
                {
                    "knowledge_ids": knowledge_ids,
                    "outcome": outcome,
                    "ok": bool(feedback_res.get("ok")),
                    "updated": feedback_res.get("updated"),
                    "delta": feedback_res.get("delta"),
                },
            )
        except Exception as exc:
            logger.warning(
                "[agent] knowledge feedback apply failed | task_id=%s knowledge_ids=%s error=%s",
                task_id,
                ",".join(str(i) for i in knowledge_ids),
                exc,
            )
            knowledge_feedback = {"ok": False, "error": str(exc), "knowledge_ids": knowledge_ids}
            _event(
                task_id,
                "task_knowledge_feedback",
                applied_by,
                {
                    "knowledge_ids": knowledge_ids,
                    "outcome": outcome,
                    "ok": False,
                    "error": str(exc),
                },
            )

    post_apply_review = _build_post_apply_review({**task, "task_id": task_id, "status": final_status, "updated_at": _utc_now()})
    if final_status in {"done", "done_with_warnings"}:
        learned_pattern = _store_success_pattern(task=task, result=res, final_status=final_status, review=post_apply_review)
    else:
        learned_pattern = _store_failure_pattern(
            task={**task, "task_id": task_id},
            error_text=str((res.get("apply") or {}).get("error") or res.get("error") or ""),
            failure_class=_extract_note_field(task.get("note") or "", "failure_class") or "apply_verify",
            review=post_apply_review,
        )
    if learned_pattern and learned_pattern.get("ok") and not learned_pattern.get("skipped"):
        _event(
            task_id,
            "task_learned_pattern",
            applied_by,
            {
                "status": final_status,
                "file_path": task.get("file_path"),
                "goal": task.get("goal"),
            },
        )

    _event(
        task_id,
        "task_post_apply_review",
        applied_by,
        post_apply_review,
    )

    return {
        "ok": res.get("ok", False),
        "task_id": task_id,
        "status": final_status,
        "result": res,
        "knowledge_feedback": knowledge_feedback,
        "learned_pattern": learned_pattern,
        "post_apply_review": post_apply_review,
        "backup": backup_res,
    }


def _set_task_status(
    task_id: str,
    *,
    status: str,
    actor: str,
    approved_by: Optional[str] = None,
    applied_by: Optional[str] = None,
    error: Optional[str] = None,
) -> None:
    repo.set_task_status(
        db_path=_db_path(),
        task_id=task_id,
        status=status,
        approved_by=approved_by,
        applied_by=applied_by,
        error=error,
        updated_at=_utc_now(),
    )


def _normalize_pipeline_phase(value: str) -> str:
    v = (value or "").strip().lower()
    if v in {"draft", "ship"}:
        return v
    return "ship"


def run_task_pipeline(
    *,
    task_id: str,
    model: str = "",
    ollama_url: str = "",
    actor: str = "system",
    phase: str = "ship",
    progress_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
) -> Dict:
    """
    End-to-end pipeline for an existing task.
    phase='draft': ensure task reaches waiting_approval
    phase='ship' : ensure task reaches done/done_with_warnings
    """
    init_db()
    model = (model or "").strip() or os.getenv("OLLAMA_MODEL") or "qwen2.5-coder:7b"
    ollama_url = (ollama_url or "").strip() or os.getenv("OLLAMA_URL") or "http://localhost:11434"
    phase_norm = _normalize_pipeline_phase(phase)
    task = _get_task_row(task_id)
    if not task:
        return {"ok": False, "error": "task not found"}

    steps = []
    status = str(task.get("status") or "")
    apply_result_payload = None
    if callable(progress_callback):
        progress_callback(
            "guard_check",
            {
                "task_id": task_id,
                "phase": phase_norm,
                "file_path": task.get("file_path"),
                "detail": "Prüfe Verify-Gate und Task-Voraussetzungen",
            },
        )
    pipeline_guard = _verify_gate_for_task(task, phase=phase_norm)
    if not pipeline_guard.get("ok"):
        _set_task_status(task_id, status="blocked", actor=actor, error=pipeline_guard.get("error"))
        _event(task_id, "task_pipeline_guard_blocked", actor, pipeline_guard)
        return {
            "ok": False,
            "error": pipeline_guard.get("error") or "task pipeline guard blocked",
            "task_id": task_id,
            "status": "blocked",
            "pipeline": {"phase": phase_norm, "steps": steps, "guard": pipeline_guard},
            "task": get_task(task_id).get("task"),
        }

    # Step 1: autodraft
    if status == "planned":
        _event(task_id, "task_pipeline_step", actor, {"step": "autodraft", "state": "started"})
        draft_res = autodraft_task(
            task_id=task_id,
            model=model,
            ollama_url=ollama_url,
            actor=actor,
            progress_callback=progress_callback,
        )
        steps.append({"step": "autodraft", "ok": bool(draft_res.get("ok")), "status": draft_res.get("status")})
        if not draft_res.get("ok"):
            _set_task_status(task_id, status="failed", actor=actor, error=draft_res.get("error"))
            _event(task_id, "task_pipeline_failed", actor, {"step": "autodraft", "error": draft_res.get("error")})
            return {
                "ok": False,
                "error": draft_res.get("error") or "autodraft failed",
                "task_id": task_id,
                "pipeline": {"phase": phase_norm, "steps": steps},
            }
        task = _get_task_row(task_id) or {}
        status = str(task.get("status") or "")
        pipeline_guard = _verify_gate_for_task(task, phase=phase_norm)
        if not pipeline_guard.get("ok"):
            _set_task_status(task_id, status="blocked", actor=actor, error=pipeline_guard.get("error"))
            _event(task_id, "task_pipeline_guard_blocked", actor, pipeline_guard)
            return {
                "ok": False,
                "error": pipeline_guard.get("error") or "task pipeline guard blocked",
                "task_id": task_id,
                "status": "blocked",
                "pipeline": {"phase": phase_norm, "steps": steps, "guard": pipeline_guard},
                "task": get_task(task_id).get("task"),
            }

    if phase_norm == "draft":
        if callable(progress_callback):
            progress_callback(
                "draft_done",
                {
                    "task_id": task_id,
                    "phase": phase_norm,
                    "detail": "Draft-Phase abgeschlossen. Warte auf Freigabe oder Ship",
                },
            )
        _event(task_id, "task_pipeline_done", actor, {"phase": phase_norm, "steps": len(steps)})
        return {
            "ok": status in {"waiting_approval", "approved", "done", "done_with_warnings"},
            "task_id": task_id,
            "status": status or "unknown",
            "pipeline": {"phase": phase_norm, "steps": steps, "guard": pipeline_guard},
            "task": get_task(task_id).get("task"),
        }

    # Step 2: approve
    if status == "waiting_approval":
        _set_task_status(task_id, status="running", actor=actor, error=None)
        if callable(progress_callback):
            progress_callback(
                "approve",
                {
                    "task_id": task_id,
                    "phase": phase_norm,
                    "detail": "Freigabe wird übernommen",
                },
            )
        _event(task_id, "task_pipeline_step", actor, {"step": "approve", "state": "running"})
        approve_res = approve_task(task_id=task_id, approved_by=actor)
        steps.append({"step": "approve", "ok": bool(approve_res.get("ok")), "status": approve_res.get("status")})
        if not approve_res.get("ok"):
            _set_task_status(task_id, status="failed", actor=actor, error=approve_res.get("error"))
            _event(task_id, "task_pipeline_failed", actor, {"step": "approve", "error": approve_res.get("error")})
            return {
                "ok": False,
                "error": approve_res.get("error") or "approve failed",
                "task_id": task_id,
                "pipeline": {"phase": phase_norm, "steps": steps, "guard": pipeline_guard},
            }
        task = _get_task_row(task_id) or {}
        status = str(task.get("status") or "")

    # Step 3: apply
    if status in {"approved", "applied_with_errors"}:
        _set_task_status(task_id, status="running", actor=actor, error=None)
        if callable(progress_callback):
            progress_callback(
                "apply",
                {
                    "task_id": task_id,
                    "phase": phase_norm,
                    "detail": "Wende Proposal an und starte Verify",
                },
            )
        _event(task_id, "task_pipeline_step", actor, {"step": "apply", "state": "running"})
        apply_res = apply_task(task_id=task_id, applied_by=actor)
        apply_result_payload = apply_res.get("result")
        steps.append({"step": "apply", "ok": bool(apply_res.get("ok")), "status": apply_res.get("status")})
        if not apply_res.get("ok"):
            nested_err = None
            nested = apply_res.get("result")
            if isinstance(nested, dict):
                nested_apply = nested.get("apply")
                if isinstance(nested_apply, dict):
                    nested_err = nested_apply.get("error")
                if not nested_err:
                    nested_err = nested.get("error")
            err_msg = apply_res.get("error") or nested_err or "apply failed"
            _event(task_id, "task_pipeline_failed", actor, {"step": "apply", "error": err_msg})
            return {
                "ok": False,
                "error": err_msg,
                "task_id": task_id,
                "status": apply_res.get("status"),
                "pipeline": {"phase": phase_norm, "steps": steps, "guard": pipeline_guard},
                "result": apply_res.get("result"),
            }
        status = str(apply_res.get("status") or "")

    final = _get_task_row(task_id) or {}
    final_status = str(final.get("status") or status or "unknown")
    if final_status not in {"done", "done_with_warnings"}:
        _set_task_status(
            task_id,
            status="blocked",
            actor=actor,
            error=f"pipeline blocked in status '{final_status}'",
        )
        _event(task_id, "task_pipeline_blocked", actor, {"status": final_status, "phase": phase_norm})
        return {
            "ok": False,
            "error": f"pipeline blocked in status '{final_status}'",
            "task_id": task_id,
            "status": "blocked",
            "pipeline": {"phase": phase_norm, "steps": steps, "guard": pipeline_guard},
            "task": get_task(task_id).get("task"),
        }

    _event(task_id, "task_pipeline_done", actor, {"phase": phase_norm, "status": final_status, "steps": len(steps)})
    if callable(progress_callback):
        progress_callback(
            "done",
            {
                "task_id": task_id,
                "phase": phase_norm,
                "detail": f"Pipeline abgeschlossen ({final_status})",
            },
        )
    return {
        "ok": True,
        "task_id": task_id,
        "status": final_status,
        "pipeline": {"phase": phase_norm, "steps": steps, "guard": pipeline_guard},
        "result": apply_result_payload,
        "task": get_task(task_id).get("task"),
    }


def run_goal_pipeline(
    *,
    goal: str,
    model: str,
    ollama_url: str,
    actor: str = "system",
    phase: str = "ship",
    progress_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
) -> Dict:
    init_db()
    goal_raw = (goal or "").strip()
    if not goal_raw:
        return {"ok": False, "error": "goal is required"}

    if callable(progress_callback):
        progress_callback("planning", {"phase": phase, "detail": "Analysiere Goal und suche passende Datei/Task"})
    create_res = create_tasks_from_goal_plan(goal=goal_raw, limit=1, created_by=actor)
    if not create_res.get("ok"):
        return create_res
    first = ((create_res.get("items") or [None])[0]) or None
    if not first:
        return {"ok": False, "error": "no matching file/task for goal", "goal": goal_raw, "created": 0}

    task_id = str(first.get("task_id") or "")
    if not task_id:
        return {"ok": False, "error": "task creation failed without task_id"}
    if callable(progress_callback):
        progress_callback(
            "task_created",
            {
                "task_id": task_id,
                "phase": phase,
                "file_path": first.get("file_path"),
                "detail": f"Task erstellt für {first.get('file_path') or '-'}",
            },
        )

    run_res = run_task_pipeline(
        task_id=task_id,
        model=model,
        ollama_url=ollama_url,
        actor=actor,
        phase=phase,
        progress_callback=progress_callback,
    )
    return {
        "ok": bool(run_res.get("ok")),
        "goal": goal_raw,
        "task_id": task_id,
        "created": 1,
        "status": run_res.get("status"),
        "pipeline": run_res.get("pipeline"),
        "task": run_res.get("task"),
        "error": run_res.get("error"),
        "result": run_res.get("result"),
    }


def list_events(task_id: str, limit: int = 100) -> Dict:
    init_db()
    return event_store.list_events(db_path=_db_path(), task_id=task_id, limit=limit)


def _queue_state_snapshot() -> Dict:
    with _QUEUE_LOCK:
        return dict(_QUEUE_STATE)


def _queue_state_set(**kwargs) -> None:
    with _QUEUE_LOCK:
        for k, v in kwargs.items():
            _QUEUE_STATE[k] = v
        _QUEUE_STATE["updated_at"] = _utc_now()


def _max_consecutive_failures() -> int:
    try:
        v = int(os.getenv("PHOENIX_AGENT_QUEUE_MAX_CONSEC_FAIL", "5"))
    except Exception:
        v = 5
    return max(1, min(v, 50))


def _active_queue_goals() -> set[str]:
    active: set[str] = set()
    for status in ("queued", "running"):
        try:
            items = repo.list_goal_queue_items(db_path=_db_path(), status=status, limit=500)
        except Exception:
            items = []
        for item in items or []:
            goal = str(item.get("goal") or "").strip().lower()
            if goal:
                active.add(goal)
    return active


def _queue_error_is_retryable(*, run_res: Dict[str, Any], error: str) -> bool:
    err = str(error or "").strip().lower()
    status = str(run_res.get("status") or "").strip().lower()
    if status == "blocked":
        return False
    non_retryable_markers = (
        "task status must be 'planned'",
        "pipeline guard blocked",
        "task has no verify_root",
        "task has no file_path",
        "task not found",
        "no matching file/task for goal",
        "task creation failed without task_id",
    )
    return not any(marker in err for marker in non_retryable_markers)


def enqueue_goal_queue(
    *,
    goals: list[str],
    phase: str = "ship",
    max_attempts: int = 2,
    created_by: str = "system",
) -> Dict:
    init_db()
    clean_goals = []
    for g in goals or []:
        raw = str(g or "").strip()
        if raw:
            clean_goals.append(raw)
    clean_goals = list(dict.fromkeys(clean_goals))
    if not clean_goals:
        return {"ok": False, "error": "no goals provided"}

    phase_norm = _normalize_pipeline_phase(phase)
    attempts = max(1, min(int(max_attempts or 1), 5))
    now = _utc_now()
    items = [
        {
            "queue_id": str(uuid.uuid4()),
            "goal": g,
            "phase": phase_norm,
            "max_attempts": attempts,
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
        }
        for g in clean_goals
    ]
    inserted = repo.insert_goal_queue_items(db_path=_db_path(), items=items)
    for it in items:
        try:
            jobs_service.create_job(
                job_type="agent_goal_queue",
                module="agent",
                priority=70,
                max_retries=0,
                initial_status="blocked",
                ref_type="agent_queue",
                ref_id=str(it.get("queue_id") or ""),
                payload={
                    "goal": it.get("goal"),
                    "phase": it.get("phase"),
                    "created_by": created_by,
                },
            )
        except Exception:
            logger.debug("[agent] queue job mirror create failed | queue_id=%s", it.get("queue_id"), exc_info=True)
    return {
        "ok": True,
        "inserted": inserted,
        "phase": phase_norm,
        "max_attempts": attempts,
        "items": [{"queue_id": it["queue_id"], "goal": it["goal"]} for it in items],
    }


def list_goal_queue(*, status: Optional[str] = None, limit: int = 50) -> Dict:
    init_db()
    lim = max(1, min(int(limit or 50), 500))
    items = repo.list_goal_queue_items(db_path=_db_path(), status=(status or None), limit=lim)
    return {"ok": True, "items": items}


def retry_goal_queue_item(*, queue_id: str, actor: str = "system") -> Dict:
    init_db()
    qid = str(queue_id or "").strip()
    if not qid:
        return {"ok": False, "error": "queue_id is required"}
    ok = repo.requeue_goal_item(db_path=_db_path(), queue_id=qid, now=_utc_now(), error=f"requeued by {actor}")
    if not ok:
        return {"ok": False, "error": "queue item not found or not retryable"}
    return {"ok": True, "queue_id": qid, "status": "queued"}


def clear_goal_queue(actor: str = "system") -> Dict:
    init_db()
    canceled = repo.cancel_queued_goal_items(db_path=_db_path(), now=_utc_now())
    return {"ok": True, "canceled": canceled, "actor": actor}


def purge_goal_queue(*, actor: str = "system", include_queued: bool = False, purge_all: bool = False) -> Dict:
    init_db()
    deleted = 0
    canceled = 0
    purge_with_queued = bool(include_queued or purge_all)
    if purge_with_queued:
        canceled = repo.cancel_queued_goal_items(db_path=_db_path(), now=_utc_now())
    deleted = repo.delete_goal_queue_items_by_statuses(
        db_path=_db_path(),
        statuses=["done", "failed", "canceled"] + (["queued"] if purge_with_queued else []),
    )
    return {"ok": True, "deleted": deleted, "canceled_first": canceled, "actor": actor, "purge_all": bool(purge_all)}


def recover_goal_queue_stale_running(actor: str = "system") -> Dict:
    init_db()
    reason = f"stale running item recovered on start by {actor} at {_utc_now()}"
    recovered = repo.recover_stale_running_goal_items(
        db_path=_db_path(),
        now=_utc_now(),
        reason=reason,
    )
    if recovered > 0:
        logger.warning("[agent-queue] recovered stale running items | recovered=%s actor=%s", recovered, actor)
    return {"ok": True, "recovered": recovered, "reason": reason}


def get_goal_queue_status() -> Dict:
    init_db()
    snap = _queue_state_snapshot()
    queued = repo.list_goal_queue_items(db_path=_db_path(), status="queued", limit=500)
    running_items = repo.list_goal_queue_items(db_path=_db_path(), status="running", limit=500)
    failed_items = repo.list_goal_queue_items(db_path=_db_path(), status="failed", limit=500)
    done_items = repo.list_goal_queue_items(db_path=_db_path(), status="done", limit=500)
    canceled_items = repo.list_goal_queue_items(db_path=_db_path(), status="canceled", limit=500)
    return {
        "ok": True,
        "runtime": snap,
        "has_queued_items": bool(queued),
        "has_running_items": bool(running_items),
        "queued_count": len(queued),
        "running_count": len(running_items),
        "failed_count": len(failed_items),
        "done_count": len(done_items),
        "canceled_count": len(canceled_items),
        "stop_requested": bool(_QUEUE_STOP_EVENT.is_set()),
        "max_consecutive_failures": _max_consecutive_failures(),
    }


def _goal_queue_worker(*, model: str, ollama_url: str, actor: str) -> None:
    max_consec_fail = _max_consecutive_failures()
    _queue_state_set(
        running=True,
        paused=False,
        current_queue_id=None,
        current_goal=None,
        current_task_id=None,
        current_phase=None,
        current_step=None,
        current_detail=None,
        current_file_path=None,
        processed=0,
        succeeded=0,
        failed=0,
        consecutive_failures=0,
        started_at=_utc_now(),
        last_error=None,
    )
    try:
        while not _QUEUE_STOP_EVENT.is_set():
            item = repo.claim_next_goal_queue_item(db_path=_db_path(), now=_utc_now())
            if not item:
                break
            queue_id = str(item.get("queue_id") or "")
            goal = str(item.get("goal") or "")
            phase = str(item.get("phase") or "ship")
            attempts = int(item.get("attempts") or 0)
            max_attempts = int(item.get("max_attempts") or 1)
            _queue_state_set(
                current_queue_id=queue_id,
                current_goal=goal,
                current_phase=phase,
                current_step="planning",
                current_detail="Analysiere Goal und starte Pipeline",
                current_task_id=None,
                current_file_path=None,
            )
            _set_goal_queue_job_status(
                queue_id,
                status="running",
                progress=min(float((max(attempts, 1) - 1) / max(max_attempts, 1)) * 100.0, 95.0),
                result={"goal": goal, "phase": phase, "attempts": attempts, "max_attempts": max_attempts},
            )

            try:
                def _progress(step: str, payload: Optional[Dict[str, Any]] = None) -> None:
                    info = payload if isinstance(payload, dict) else {}
                    _queue_state_set(
                        current_queue_id=queue_id,
                        current_goal=goal,
                        current_phase=str(info.get("phase") or phase or "").strip() or None,
                        current_step=str(step or "").strip() or None,
                        current_detail=str(info.get("detail") or "").strip() or None,
                        current_task_id=str(info.get("task_id") or "").strip() or None,
                        current_file_path=str(info.get("file_path") or "").strip() or None,
                    )
                    progress_map = {
                        "planning": 10.0,
                        "knowledge": 25.0,
                        "ollama_wait": 45.0,
                        "draft": 60.0,
                        "proposal_retry": 70.0,
                        "apply": 85.0,
                        "done": 100.0,
                    }
                    _set_goal_queue_job_status(
                        queue_id,
                        progress=progress_map.get(str(step or "").strip(), None),
                        result={
                            "goal": goal,
                            "phase": str(info.get("phase") or phase or "").strip() or None,
                            "step": str(step or "").strip() or None,
                            "detail": str(info.get("detail") or "").strip() or None,
                            "task_id": str(info.get("task_id") or "").strip() or None,
                            "file_path": str(info.get("file_path") or "").strip() or None,
                        },
                    )

                run_res = run_goal_pipeline(
                    goal=goal,
                    model=model,
                    ollama_url=ollama_url,
                    actor=f"{actor}:queue",
                    phase=phase,
                    progress_callback=_progress,
                )
                if run_res.get("ok"):
                    repo.update_goal_queue_item_result(
                        db_path=_db_path(),
                        queue_id=queue_id,
                        status="done",
                        now=_utc_now(),
                        task_id=run_res.get("task_id"),
                        error=None,
                    )
                    _set_goal_queue_job_status(
                        queue_id,
                        status="done",
                        progress=100.0,
                        result={"task_id": run_res.get("task_id"), "goal": goal, "phase": phase},
                    )
                    _queue_state_set(
                        processed=int(_QUEUE_STATE.get("processed") or 0) + 1,
                        succeeded=int(_QUEUE_STATE.get("succeeded") or 0) + 1,
                        consecutive_failures=0,
                        last_error=None,
                        current_step="done",
                        current_detail="Queue-Item erfolgreich abgeschlossen",
                    )
                else:
                    err = str(run_res.get("error") or "queue run failed")
                    next_consec = int(_QUEUE_STATE.get("consecutive_failures") or 0) + 1
                    retryable = _queue_error_is_retryable(run_res=run_res, error=err)
                    if attempts < max_attempts and retryable and not _QUEUE_STOP_EVENT.is_set():
                        repo.update_goal_queue_item_result(
                            db_path=_db_path(),
                            queue_id=queue_id,
                            status="queued",
                            now=_utc_now(),
                            task_id=run_res.get("task_id"),
                            error=f"attempt {attempts}/{max_attempts} failed: {err}",
                        )
                        _set_goal_queue_job_status(
                            queue_id,
                            status="queued",
                            progress=min(float(attempts / max(max_attempts, 1)) * 100.0, 90.0),
                            result={"task_id": run_res.get("task_id"), "goal": goal, "phase": phase, "retryable": True},
                            last_error=err,
                        )
                        _queue_state_set(
                            consecutive_failures=next_consec,
                            last_error=err,
                            current_step="retry_wait",
                            current_detail="Fehlgeschlagen, wird erneut versucht",
                        )
                    else:
                        repo.update_goal_queue_item_result(
                            db_path=_db_path(),
                            queue_id=queue_id,
                            status="failed",
                            now=_utc_now(),
                            task_id=run_res.get("task_id"),
                            error=err,
                        )
                        _set_goal_queue_job_status(
                            queue_id,
                            status="failed",
                            result={"task_id": run_res.get("task_id"), "goal": goal, "phase": phase},
                            last_error=err,
                        )
                        _queue_state_set(
                            processed=int(_QUEUE_STATE.get("processed") or 0) + 1,
                            failed=int(_QUEUE_STATE.get("failed") or 0) + 1,
                            consecutive_failures=next_consec,
                            last_error=err,
                            current_step="failed",
                            current_detail=err,
                        )
                    if next_consec >= max_consec_fail:
                        pause_err = (
                            "queue paused: consecutive failures threshold reached "
                            f"({next_consec}/{max_consec_fail})"
                        )
                        logger.warning("[agent-queue] %s", pause_err)
                        _queue_state_set(paused=True, last_error=pause_err)
                        break
            except Exception as exc:
                err = str(exc)
                logger.error("[agent-queue] worker exception | queue_id=%s error=%s", queue_id, err, exc_info=True)
                next_consec = int(_QUEUE_STATE.get("consecutive_failures") or 0) + 1
                if attempts < max_attempts and not _QUEUE_STOP_EVENT.is_set():
                    repo.update_goal_queue_item_result(
                        db_path=_db_path(),
                        queue_id=queue_id,
                        status="queued",
                        now=_utc_now(),
                        error=f"attempt {attempts}/{max_attempts} exception: {err}",
                    )
                    _set_goal_queue_job_status(
                        queue_id,
                        status="queued",
                        progress=min(float(attempts / max(max_attempts, 1)) * 100.0, 90.0),
                        result={"goal": goal, "phase": phase, "retryable": True},
                        last_error=err,
                    )
                    _queue_state_set(
                        consecutive_failures=next_consec,
                        last_error=err,
                        current_step="retry_wait",
                        current_detail="Interner Fehler, Retry geplant",
                    )
                else:
                    repo.update_goal_queue_item_result(
                        db_path=_db_path(),
                        queue_id=queue_id,
                        status="failed",
                        now=_utc_now(),
                        error=err,
                    )
                    _set_goal_queue_job_status(
                        queue_id,
                        status="failed",
                        result={"goal": goal, "phase": phase},
                        last_error=err,
                    )
                    _queue_state_set(
                        processed=int(_QUEUE_STATE.get("processed") or 0) + 1,
                        failed=int(_QUEUE_STATE.get("failed") or 0) + 1,
                        consecutive_failures=next_consec,
                        last_error=err,
                        current_step="failed",
                        current_detail=err,
                    )
                if next_consec >= max_consec_fail:
                    pause_err = (
                        "queue paused: consecutive failures threshold reached "
                        f"({next_consec}/{max_consec_fail})"
                    )
                    logger.warning("[agent-queue] %s", pause_err)
                    _queue_state_set(paused=True, last_error=pause_err)
                    break
            time.sleep(0.05)
    finally:
        _queue_state_set(
            running=False,
            current_queue_id=None,
            current_goal=None,
            current_task_id=None,
            current_phase=None,
            current_step=None,
            current_detail=None,
            current_file_path=None,
        )
        _QUEUE_STOP_EVENT.clear()


def start_goal_queue(*, model: str, ollama_url: str, actor: str = "system") -> Dict:
    init_db()
    global _QUEUE_THREAD
    with _QUEUE_LOCK:
        if _QUEUE_THREAD and _QUEUE_THREAD.is_alive():
            return {"ok": False, "error": "queue worker already running"}
    queued_now = repo.list_goal_queue_items(db_path=_db_path(), status="queued", limit=1)
    if not queued_now:
        return {"ok": False, "error": "no queued items available"}
    readiness = _check_ollama_readiness(ollama_url=ollama_url, model=model)
    if not readiness.get("ok"):
        _queue_state_set(
            running=False,
            paused=True,
            current_queue_id=None,
            current_goal=None,
            current_task_id=None,
            current_phase=None,
            current_step=None,
            current_detail="Queue-Start blockiert: Ollama nicht bereit",
            current_file_path=None,
            last_error=f"queue start blocked: ollama not ready ({readiness.get('error')})",
        )
        logger.warning(
            "[agent-queue] start blocked by ollama readiness | actor=%s model=%s base=%s error=%s",
            actor,
            model,
            readiness.get("base_url"),
            readiness.get("error"),
        )
        return {"ok": False, "error": "ollama not ready for queue start", "readiness": readiness, "status": "blocked"}
    recover_info = recover_goal_queue_stale_running(actor=actor)
    _queue_state_set(paused=False, consecutive_failures=0)
    with _QUEUE_LOCK:
        _QUEUE_STOP_EVENT.clear()
        _QUEUE_THREAD = threading.Thread(
            target=_goal_queue_worker,
            kwargs={"model": model, "ollama_url": ollama_url, "actor": actor},
            daemon=True,
            name="agent-goal-queue-worker",
        )
        _QUEUE_THREAD.start()
    return {"ok": True, "status": "started", "recovered": recover_info.get("recovered", 0)}


def stop_goal_queue(*, actor: str = "system") -> Dict:
    _QUEUE_STOP_EVENT.set()
    return {"ok": True, "status": "stop_requested", "actor": actor}
