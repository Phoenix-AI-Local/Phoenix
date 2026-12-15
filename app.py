import time as _boot_time_mod
_BOOT_T0 = _boot_time_mod.perf_counter()
_BOOT_VERBOSE = (__name__ == "__main__")


def _boot_log(msg: str) -> None:
    if _BOOT_VERBOSE:
        elapsed = _boot_time_mod.perf_counter() - _BOOT_T0
        print(f"[Phoenix Boot] {elapsed:5.2f}s | {msg}", flush=True)


_boot_log("Starte Phoenix AI Server – lade Basis-Bibliotheken...")

from flask import Flask, request, render_template, redirect, jsonify, Response, g, stream_with_context
import requests
import psutil
import json
import os
import time
import re
import threading
import sqlite3
import shutil
import subprocess
import uuid
import importlib
from collections import deque

# Module
import modules.cache as cache_module
from modules.chat.chat_manager import ChatManager
from modules.stats.system_monitor import get_system_stats
from modules.ollama.ollama_control import start_ollama, restart_ollama, stop_ollama
from modules.core.core_bootstrap import start_all_modules, control_module
from modules.logger import logger
from modules.core.module_registry import MODULE_STATUS
from modules.agent.intent_classifier import classify_user_intent
from modules.memory import memory_system
from modules.coder import service as coder_service
from modules.coder.workspace import assistant_root, resolve_target, read_text
from modules.agent import service as agent_service
from modules.agent.api import register_agent_api
from modules.knowledge import service as knowledge_service
from modules.knowledge.api import register_knowledge_api
from modules.jobs import service as jobs_service
from modules.jobs.api import register_jobs_api
from modules.notifications import service as notifications_service
from modules.notifications.api import register_notifications_api
from modules.rules import service as rules_service
from modules.rules.api import register_rules_api
from modules.projects import service as projects_service
from modules.projects.api import register_projects_api
from modules.scheduler import service as scheduler_service
from modules.scheduler.api import register_scheduler_api
from modules.observability import service as observability_service
from modules.observability.api import register_observability_api
from modules.secrets import service as secrets_service
from modules.secrets.api import register_secrets_api
from modules.integrations import service as integrations_service
from modules.integrations.api import register_integrations_api
from modules.gitops import service as gitops_service
from modules.gitops.api import register_gitops_api
from modules.planner import service as planner_service
from modules.planner.api import register_planner_api
from modules.insights import service as insights_service
from modules.insights.api import register_insights_api
from modules.llm.api import register_llm_api
from modules.media.api import register_media_api
from modules.remote import service as remote_service

MODULE_META = {
    "core": {"category": "Systemkern", "critical": True, "stop_blocked": True, "recommended_stop": False},
    "logger": {"category": "Systemkern", "critical": True, "stop_blocked": True, "recommended_stop": False},
    "storage": {"category": "Systemkern", "critical": True, "stop_blocked": True, "recommended_stop": False},
    "memory": {"category": "Systemkern", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "cache": {"category": "Systemkern", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "ollama": {"category": "Runtime", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "agent": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "coder": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "chat": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "knowledge": {"category": "Knowledge", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "jobs": {"category": "Automation", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "scheduler": {"category": "Automation", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "notifications": {"category": "Automation", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "rules": {"category": "Automation", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "projects": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "observability": {"category": "Monitoring", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "secrets": {"category": "Systemkern", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "integrations": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "gitops": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "planner": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "insights": {"category": "Assistant", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "websearch": {"category": "Knowledge", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "filescanner": {"category": "I/O", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "stats": {"category": "Monitoring", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "system_health": {"category": "Monitoring", "critical": False, "stop_blocked": False, "recommended_stop": False},
    "remote": {"category": "Remote", "critical": False, "stop_blocked": False, "recommended_stop": False},
}

MODULE_ROUTE_GUARDS = [
    ("/api/knowledge", "knowledge"),
    ("/api/agent", "agent"),
    ("/api/coder", "coder"),
    ("/api/jobs", "jobs"),
    ("/api/scheduler", "scheduler"),
    ("/api/notifications", "notifications"),
    ("/api/rules", "rules"),
    ("/api/projects", "projects"),
    ("/api/observability", "observability"),
    ("/api/secrets", "secrets"),
    ("/api/integrations", "integrations"),
    ("/api/git", "gitops"),
    ("/api/planner", "planner"),
    ("/api/insights", "insights"),
    ("/api/memory", "memory"),
    ("/api/filescan", "filescanner"),
    ("/api/remote", "remote"),
    ("/knowledge_view", "knowledge"),
    ("/memory_view", "memory"),
    ("/sandbox_view", "knowledge"),
    ("/agent_view", "agent"),
    ("/coder_view", "coder"),
    ("/jobs_view", "jobs"),
    ("/scheduler_view", "scheduler"),
    ("/git_view", "gitops"),
    ("/projects_view", "projects"),
    ("/operations_view", "observability"),
    ("/secrets_view", "secrets"),
    ("/integrations_view", "integrations"),
    ("/backup_view", "agent"),
    ("/remote_view", "remote"),
    ("/api/chat/append", "chat"),
    ("/scan_filesystem", "filescanner"),
    ("/clear_cache", "cache"),
    ("/chat", "chat"),
    ("/stats", "stats"),
]

# Filescanner default root per platform
def _default_scan_root() -> str:
    if os.name == "nt":
        for drive in ("F:\\", "C:\\", "D:\\", "E:\\", "G:\\"):
            if os.path.exists(drive):
                return drive
        return "C:\\"
    return "/"


def _list_scan_roots() -> list[dict]:
    roots: list[dict] = []
    seen = set()
    if os.name == "nt":
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZAB":
            path = f"{letter}:\\"
            if not os.path.exists(path):
                continue
            if path.lower() in seen:
                continue
            seen.add(path.lower())
            roots.append({"value": path, "label": path})
        return roots or [{"value": "C:\\", "label": "C:\\"}]

    # POSIX: root + common mount points
    for base in ["/", "/home", "/mnt", "/media", "/Volumes"]:
        if not os.path.exists(base):
            continue
        key = base.lower()
        if key in seen:
            continue
        seen.add(key)
        roots.append({"value": base, "label": base})
        if base in {"/mnt", "/media", "/Volumes"}:
            try:
                for ent in os.scandir(base):
                    if not ent.is_dir():
                        continue
                    p = ent.path
                    k = p.lower()
                    if k in seen:
                        continue
                    seen.add(k)
                    roots.append({"value": p, "label": p})
            except OSError:
                continue
    return roots or [{"value": "/", "label": "/"}]

# Initialisierung
_boot_log("Bibliotheken geladen – starte Core-Module & Datenbank...")
start_all_modules()

# Cache-Modul aktivieren (wenn nicht schon aktiv)
_boot_log("Core-Module aktiv – starte Cache & Chat-Manager...")
if not cache_module.is_active():
    cache_module.start()

chat_manager = ChatManager()

app = Flask(__name__)
_boot_log("Flask initialisiert – registriere API-Routen...")

NOISY_LOG_PATH_PREFIXES = (
    "/stats",
    "/logs_data",
    "/logs_files",
    "/module_status_data",
    "/static/",
    "/favicon.ico",
)


def _is_noisy_request_path(path: str) -> bool:
    p = str(path or "")
    return any(p.startswith(prefix) for prefix in NOISY_LOG_PATH_PREFIXES)


@app.route("/favicon.ico")
def favicon():
    # Avoid recurring 404 noise when no favicon file is present.
    return Response(status=204)


@app.before_request
def _attach_request_context_id():
    incoming = (request.headers.get("X-Request-ID") or "").strip()
    rid = incoming or str(uuid.uuid4())
    g.request_id = rid[:80]
    msg = "[api] request start | id=%s method=%s path=%s"
    args = (g.request_id, request.method, request.path)
    if _is_noisy_request_path(request.path):
        logger.debug(msg, *args)
    else:
        logger.info(msg, *args)


def _module_active_state(module_name: str) -> bool:
    meta = MODULE_META.get(module_name, {})
    if bool(meta.get("critical", False)):
        return True

    try:
        mod = importlib.import_module(f"modules.{module_name}")
        if hasattr(mod, "is_active"):
            return bool(mod.is_active())
    except Exception as exc:
        logger.debug("[module-guard] module activity probe failed | module=%s error=%s", module_name, exc)

    status = str((MODULE_STATUS or {}).get(module_name) or "").strip().lower()
    return status == "active"


def _guarded_module_for_path(path: str) -> str | None:
    for prefix, module_name in MODULE_ROUTE_GUARDS:
        if path.startswith(prefix):
            return module_name
    return None


@app.before_request
def _enforce_module_active_guard():
    # Modulsteuerung/Status immer erreichbar lassen, damit gestoppte Module wieder gestartet werden können.
    if request.path.startswith("/module") or request.path.startswith("/module_status"):
        return None
    module_name = _guarded_module_for_path(request.path)
    if not module_name:
        return None
    if _module_active_state(module_name):
        return None

    logger.warning(
        "[module-guard] blocked request for inactive module | module=%s method=%s path=%s",
        module_name,
        request.method,
        request.path,
    )
    if request.path.startswith("/api/") or request.path == "/stats":
        return jsonify(
            {
                "ok": False,
                "error": f"module '{module_name}' is inactive",
                "module": module_name,
            }
        ), 503
    return Response(f"Module '{module_name}' is inactive.\n", status=503, content_type="text/plain")


import ipaddress

_ALLOWED_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


def _is_allowed_host(host_only: str) -> bool:
    if not host_only:
        return False
    if host_only in _ALLOWED_LOCAL_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host_only.strip("[]"))
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


def _extract_host_only(host_header: str) -> str:
    h = (host_header or "").strip().lower()
    if not h:
        return ""
    if h.startswith("["):
        end = h.find("]")
        return h[: end + 1] if end != -1 else h
    return h.split(":", 1)[0]


def _is_local_origin(origin_header: str) -> bool:
    o = (origin_header or "").strip().lower()
    if not o or o == "null":
        return False
    if o.startswith("http://"):
        rest = o[7:]
    elif o.startswith("https://"):
        rest = o[8:]
    else:
        return False
    host_port = rest.split("/", 1)[0]
    return _is_allowed_host(_extract_host_only(host_port))


@app.before_request
def _enforce_localhost_security_guard():
    """Protects Phoenix against DNS-rebinding and cross-site browser CSRF attacks (allows local loopback & private LAN IPs)."""
    host_only = _extract_host_only(request.headers.get("Host", ""))
    if host_only and not _is_allowed_host(host_only):
        logger.warning("[security] Blocked non-local Host header (DNS rebinding guard): %s", host_only)
        return jsonify({"ok": False, "error": "Forbidden host header"}), 403

    is_mutating = request.method in {"POST", "PUT", "PATCH", "DELETE"} or request.path == "/clear"
    if is_mutating:
        sfs = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs == "cross-site":
            logger.warning("[security] Blocked cross-site %s %s", request.method, request.path)
            return jsonify({"ok": False, "error": "Cross-site requests are forbidden"}), 403

        origin = request.headers.get("Origin")
        if origin is not None and not _is_local_origin(origin):
            logger.warning("[security] Blocked untrusted Origin '%s' on %s %s", origin, request.method, request.path)
            return jsonify({"ok": False, "error": "Untrusted Origin header"}), 403


@app.after_request
def _append_request_id_header(response):
    rid = str(getattr(g, "request_id", "") or "")
    if rid:
        response.headers["X-Request-ID"] = rid
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if response.status_code >= 400:
        # Polling/static routes can generate frequent non-critical HTTP errors (e.g. 503 on stopped module).
        if _is_noisy_request_path(request.path):
            logger.debug(
                "[api] request end | id=%s method=%s path=%s status=%s",
                rid or "-",
                request.method,
                request.path,
                response.status_code,
            )
            return response
        logger.warning(
            "[api] request end | id=%s method=%s path=%s status=%s",
            rid or "-",
            request.method,
            request.path,
            response.status_code,
        )
    return response

# =========================================
# CONFIG
# =========================================

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_TAGS_URL = os.getenv("OLLAMA_TAGS_URL", "http://127.0.0.1:11434/api/tags")
current_model = "Qwen3.5-9B-UD-Q4_K_XL"
AGENT_MODEL_PREFERENCES = [
    name.strip()
    for name in (os.getenv("PHOENIX_AGENT_MODEL_PREFERENCES", "qwen2.5-coder:7b,qwen2.5-coder:3b,llama3:8b,llama3").split(","))
    if name.strip()
]
NUM_CTX = 4096
NUM_THREADS = psutil.cpu_count(logical=True)

# =========================================
# FILESCANNER STATE

FILESCAN_DB_PATH = os.path.join("data", "filescanner", "filescanner.db")
# ZIEL-DATENBANK (Storage/Haupt-DB). Falls dein Storage-Modul eine eigene DB nutzt: Pfad hier anpassen.
STORAGE_DB_PATH = os.path.join("data", "phoenix.db")
ENABLE_FILESCAN_STORAGE_SYNC = True

# =========================================

_filescan_lock = threading.Lock()
_filescan_thread = None
_filescan_stop = threading.Event()
_filescan_job_id = None
_filescan_state = {
    "running": False,
    "root_path": None,
    "limit": None,
    "current_path": "",
    "files_seen": 0,
    "dirs_seen": 0,
    "rows_upserted": 0,
    "skipped": 0,
    "errors": 0,
    "started_at": None,
    "ended_at": None,
    "duration_s": None,
    "db_path": None,
    "stopped": False,
    "done": False,
    "error": None,
}

def _filescan_progress_cb(payload: dict):
    global _filescan_state, _filescan_job_id
    with _filescan_lock:
        if payload.get("done"):
            res = payload.get("result") or {}
            stats = (res.get("stats") or {})
            _filescan_state.update({
                "running": False,
                "done": True,
                "ended_at": stats.get("ended_at"),
                "duration_s": stats.get("duration_s"),
                "files_seen": stats.get("files_seen", _filescan_state["files_seen"]),
                "dirs_seen": stats.get("dirs_seen", _filescan_state["dirs_seen"]),
                "rows_upserted": stats.get("rows_upserted", _filescan_state["rows_upserted"]),
                "skipped": stats.get("skipped", _filescan_state["skipped"]),
                "errors": stats.get("errors", _filescan_state["errors"]),
                "current_path": stats.get("last_path", _filescan_state["current_path"]),
                "db_path": res.get("db_path", _filescan_state["db_path"]),
                "stopped": bool(res.get("stopped", False)),
                "error": res.get("error"),
            })
            job_id = _filescan_job_id
            _filescan_job_id = None
            if job_id:
                final_status = "done"
                final_error = None
                if bool(res.get("stopped")):
                    final_status = "canceled"
                    final_error = "filescan stopped"
                elif res.get("error"):
                    final_status = "failed"
                    final_error = str(res.get("error") or "").strip() or "filescan failed"
                jobs_service.set_job_status(
                    job_id=job_id,
                    status=final_status,
                    progress=100.0 if final_status == "done" else float(_filescan_state.get("rows_upserted") or 0),
                    result={
                        "root_path": _filescan_state.get("root_path"),
                        "db_path": _filescan_state.get("db_path"),
                        "stats": stats,
                        "stopped": bool(res.get("stopped", False)),
                    },
                    last_error=final_error,
                )
            return

        # laufender Progress
        _filescan_state.update({
            "running": bool(payload.get("running", True)),
            "done": False,
            "root_path": payload.get("root_path", _filescan_state["root_path"]),
            "limit": payload.get("limit", _filescan_state["limit"]),
            "current_path": payload.get("current_path", _filescan_state["current_path"]),
            "files_seen": payload.get("files_seen", _filescan_state["files_seen"]),
            "dirs_seen": payload.get("dirs_seen", _filescan_state["dirs_seen"]),
            "rows_upserted": payload.get("rows_upserted", _filescan_state["rows_upserted"]),
            "skipped": payload.get("skipped", _filescan_state["skipped"]),
            "errors": payload.get("errors", _filescan_state["errors"]),
        })
        if _filescan_job_id:
            limit = _filescan_state.get("limit")
            files_seen = float(_filescan_state.get("files_seen") or 0.0)
            progress = 0.0
            if limit and int(limit) > 0:
                progress = max(0.0, min((files_seen / float(limit)) * 100.0, 99.0))
            jobs_service.update_job_progress(
                job_id=_filescan_job_id,
                progress=progress,
                result={
                    "root_path": _filescan_state.get("root_path"),
                    "current_path": _filescan_state.get("current_path"),
                    "files_seen": _filescan_state.get("files_seen"),
                    "dirs_seen": _filescan_state.get("dirs_seen"),
                    "rows_upserted": _filescan_state.get("rows_upserted"),
                    "errors": _filescan_state.get("errors"),
                },
                detail="filescan progress updated",
            )

def start_filescan(root_path: str, limit: int | None = 2000, with_hash: bool = False, job_id: str | None = None) -> dict:
    global _filescan_thread, _filescan_state, _filescan_job_id

    with _filescan_lock:
        if _filescan_state["running"]:
            return {"ok": False, "error": "Filescan läuft bereits."}

        _filescan_stop.clear()
        _filescan_state.update({
            "running": True,
            "done": False,
            "stopped": False,
            "error": None,
            "root_path": root_path,
            "limit": limit,
            "with_hash": bool(with_hash),
            "current_path": "",
            "files_seen": 0,
            "dirs_seen": 0,
            "rows_upserted": 0,
            "skipped": 0,
            "errors": 0,
            "started_at": time.time(),
            "ended_at": None,
            "duration_s": None,
            "db_path": FILESCAN_DB_PATH,
        })
        _filescan_job_id = str(job_id or "").strip() or None

    def _run():
        global _filescan_state, _filescan_job_id
        try:
            # Import erst hier, damit der Import kein Flask-Reload-Cycle triggert
            import modules.filescanner.scanner as scanner
            res = scanner.scan(
                root_path=root_path,
                limit=limit,
                with_hash=with_hash,
                db_path=FILESCAN_DB_PATH,
                stop_event=_filescan_stop,
                progress_callback=_filescan_progress_cb,
                progress_every=200,
            )
            # Falls Scanner keinen done-Callback feuert (sollte er), machen wir es hier safe:
            if isinstance(res, dict) and res.get("ok") is not None:
                _filescan_progress_cb({"done": True, "result": res})

            # Optional: Scan-Ergebnis in die Haupt-/Storage-DB spiegeln (ohne Löschung, nur "present" markieren)
            if ENABLE_FILESCAN_STORAGE_SYNC and isinstance(res, dict) and res.get("ok") is True:
                try:
                    from modules.storage.filescanner_sync import sync_filescanner_to_storage
                    scan_stopped = bool(res.get("stopped"))
                    scan_limit = ((res.get("stats") or {}).get("limit"))
                    full_scan = (scan_limit is None) and (not scan_stopped)
                    sync_res = sync_filescanner_to_storage(
                        scan_db_path=FILESCAN_DB_PATH,
                        storage_db_path=STORAGE_DB_PATH,
                        root_path=root_path,
                        full_scan=full_scan,
                    )
                    if not sync_res.get("ok"):
                        logger.error(f"[storage-sync] Sync fehlgeschlagen: {sync_res.get('error')}")
                except Exception as se:
                    logger.error(f"[storage-sync] Fehler: {se}", exc_info=True)
        except Exception as e:
            logger.error(f"[filescanner] Scan-Fehler: {e}", exc_info=True)
            with _filescan_lock:
                _filescan_state.update({
                    "running": False,
                    "done": True,
                    "error": str(e),
                    "ended_at": time.time(),
                    "duration_s": (time.time() - (_filescan_state["started_at"] or time.time())),
                })
                if _filescan_job_id:
                    jobs_service.set_job_status(
                        job_id=_filescan_job_id,
                        status="failed",
                        last_error=str(e),
                        result={"root_path": root_path, "with_hash": bool(with_hash)},
                    )
                    _filescan_job_id = None

    _filescan_thread = threading.Thread(target=_run, daemon=True)
    _filescan_thread.start()
    if _filescan_job_id:
        jobs_service.set_job_status(
            job_id=_filescan_job_id,
            status="running",
            progress=0.0,
            result={"root_path": root_path, "limit": limit, "with_hash": bool(with_hash)},
        )
    return {"ok": True, "job_id": _filescan_job_id}

def stop_filescan() -> dict:
    if not _filescan_state["running"]:
        return {"ok": False, "error": "Kein laufender Filescan."}
    _filescan_stop.set()
    return {"ok": True}


def _register_runtime_job_handlers() -> None:
    def _filescan_job_handler(job: dict) -> dict:
        payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
        root_path = str(payload.get("root_path") or _default_scan_root()).strip()
        limit = payload.get("limit")
        with_hash = bool(payload.get("with_hash") or False)
        if limit not in {None, ""}:
            try:
                limit = int(limit)
            except (TypeError, ValueError):
                return {"ok": False, "error": "filescan job limit must be integer"}
        else:
            limit = 2000
        if not os.path.exists(root_path):
            return {"ok": False, "error": f"filescan root not found: {root_path}"}
        started = start_filescan(root_path=root_path, limit=limit, with_hash=with_hash, job_id=str(job.get("job_id") or "").strip() or None)
        if not started.get("ok"):
            return started
        while True:
            with _filescan_lock:
                state = dict(_filescan_state)
            if not bool(state.get("running")):
                if state.get("error"):
                    return {"ok": False, "error": str(state.get("error") or "").strip(), "state": state}
                if bool(state.get("stopped")):
                    return {"ok": True, "final_status": "canceled", "state": state}
                return {"ok": True, "state": state}
            time.sleep(0.5)

    def _rule_eval_handler(job: dict) -> dict:
        payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
        return rules_service.evaluate_rules(limit=int(payload.get("limit") or 100))

    def _health_report_handler(job: dict) -> dict:
        return observability_service.summary()

    def _self_healing_handler(job: dict) -> dict:
        from modules.scheduler.self_healing import run_system_self_healing_routine
        return run_system_self_healing_routine()

    jobs_service.register_job_handler("filescan_run", _filescan_job_handler)
    jobs_service.register_job_handler("rules_evaluate", _rule_eval_handler)
    jobs_service.register_job_handler("observability_report", _health_report_handler)
    jobs_service.register_job_handler("system_self_healing", _self_healing_handler)
    jobs_service.start_worker(actor="app-runtime")
    scheduler_service.start_loop(actor="app-runtime")


# =========================================
# HELPER
# =========================================

_cached_models = []
_cached_models_ts = 0.0
_MODELS_CACHE_TTL = 30.0  # seconds warm cache
_MODELS_FAIL_BACKOFF = 10.0  # seconds backoff on connection refusal/timeout

def get_available_models(force: bool = False):
    global current_model, _cached_models, _cached_models_ts
    now = time.time()
    
    # Instant return from warm cache
    if not force and _cached_models and (now - _cached_models_ts < _MODELS_CACHE_TTL):
        return list(_cached_models)
        
    # Instant return during failure backoff window to avoid blocking HTTP requests
    if not force and (now - _cached_models_ts < _MODELS_FAIL_BACKOFF):
        return list(_cached_models) if _cached_models else ([current_model] if current_model else [])

    try:
        r = requests.get(OLLAMA_TAGS_URL, timeout=0.6)
        r.raise_for_status()
        data = r.json()
        models_raw = data.get("models", [])
        models = []
        if isinstance(models_raw, list):
            for item in models_raw:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or item.get("model") or item.get("id") or "").strip()
                if name and name not in models:
                    models.append(name)

        if models:
            if not current_model or current_model not in models:
                current_model = models[0]
        elif current_model and current_model not in models:
            models.insert(0, current_model)

        _cached_models = list(models)
        _cached_models_ts = now
        return models
    except (requests.RequestException, ValueError):
        _cached_models_ts = now  # Record failure timestamp for backoff window
        return list(_cached_models) if _cached_models else ([current_model] if current_model else [])


def get_agent_model() -> str:
    models = get_available_models()
    for candidate in AGENT_MODEL_PREFERENCES:
        if candidate in models:
            return candidate
    return current_model


def _ollama_base_url(url: str) -> str:
    raw = str(url or "").strip().rstrip("/")
    if "/api/" in raw:
        return raw.split("/api/", 1)[0]
    if "/v1/" in raw:
        return raw.split("/v1/", 1)[0]
    return raw

# =========================================
# MEMORY CONTEXT (RAG light)
# =========================================

ALLOWED_MEMORY_NAMESPACES = {"profile", "prefs", "facts", "decisions", "session"}

def build_memory_context(query: str, limit: int = 5) -> str:
    """Return a compact memory context string for the LLM based on keyword relevance over active memories.
    Respects 3-tier memory namespaces (facts, decisions, session) and filters out expired/superseded entries.
    """
    import re
    from datetime import datetime, timezone

    try:
        all_items = memory_system.list_items(namespace=None, limit=200) or []
    except Exception as exc:
        logger.warning("[memory-context] list failed | query=%s error=%s", query, exc)
        return ""

    stopwords = {
        "und", "oder", "aber", "der", "die", "das", "ein", "eine", "einen", "einem", "einer",
        "ich", "du", "er", "sie", "es", "wir", "ihr", "mir", "dir", "dich", "mich", "sich",
        "ist", "sind", "war", "hat", "habe", "hast", "haben", "kann", "kannst", "soll", "sollst",
        "mit", "von", "für", "auf", "aus", "bei", "nach", "über", "unter", "zum", "zur", "den", "dem",
        "wie", "was", "wer", "wo", "wann", "warum", "bitte", "mal", "noch", "nochmal", "jetzt", "hier",
        "the", "and", "for", "with", "that", "this", "are", "you", "your",
    }
    raw_words = re.findall(r"[a-zA-ZäöüÄÖÜß0-9_]{3,}", str(query or "").lower())
    keywords = [w for w in dict.fromkeys(raw_words) if w not in stopwords]
    if not keywords:
        return ""

    now_utc = datetime.now(timezone.utc)
    scored = []
    for it in all_items:
        ns = (it.get("namespace") or "").strip()
        if not ns:
            continue
        if not ((ns in ALLOWED_MEMORY_NAMESPACES) or ns.startswith("project:")):
            continue

        tags = it.get("tags_parsed") if isinstance(it.get("tags_parsed"), dict) else {}
        status = str(tags.get("status") or "active").lower()
        if status in {"superseded", "invalid"}:
            continue
        expires_at = tags.get("expires_at")
        if expires_at:
            try:
                exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if now_utc > exp_dt:
                    continue
            except Exception:
                pass

        key = (it.get("key") or "").strip()
        val = it.get("value_parsed") if "value_parsed" in it else it.get("value")
        if val is None:
            continue
        if not isinstance(val, str):
            try:
                val = json.dumps(val, ensure_ascii=False)
            except Exception:
                val = str(val)
        val = val.strip()
        if not val:
            continue

        haystack_key = key.lower()
        haystack_val = val.lower()
        score = 0
        for kw in keywords:
            if kw in haystack_key:
                score += 3
            elif kw in haystack_val:
                score += 1
        if score <= 0:
            continue

        scored.append((score, ns, key, val, tags))

    scored.sort(key=lambda x: x[0], reverse=True)
    picked = []
    for _score, ns, key, val, tags in scored[:limit]:
        short_val = (val[:240].rstrip() + "…") if len(val) > 240 else val
        label = f"{ns}.{key}" if key else ns
        commit = tags.get("git_commit")
        meta = f" [commit:{commit}]" if commit else ""
        picked.append(f"- {label}{meta}: {short_val}")

    if not picked:
        return ""

    return (
        "RELEVANTES LANGZEITGEDÄCHTNIS (MEMORY BRAIN — nutze es, wenn es zur Anfrage passt):\n"
        + "\n".join(picked)
    )


def _coder_help_text() -> str:
    return (
        "Coder Commands:\n"
        "- coder help\n"
        "- coder analyze <query> [||| <root_path> [||| <limit>]]\n"
        "- coder create <file_path> ||| <find_text> ||| <replace_text> [||| <expected_count> [||| <note>]]\n"
        "- coder list [<status> [||| <limit>]]\n"
        "- coder get <proposal_id>\n"
        "- coder approve <proposal_id> <approval_token>\n"
        "- coder apply <proposal_id> [||| <verify_root>]\n"
        "- coder audit [<proposal_id> [||| <limit>]]\n"
    )


def _format_coder_list(items: list) -> str:
    if not items:
        return "Keine Proposals gefunden."
    lines = []
    for it in items:
        lines.append(
            f"- {it.get('proposal_id')} | {it.get('status')} | {it.get('file_path')} | repl={it.get('replacements')}"
        )
    return "\n".join(lines)


def _format_coder_audit(items: list) -> str:
    if not items:
        return "Keine Audit-Events gefunden."
    lines = []
    for it in items:
        lines.append(
            f"- #{it.get('id')} {it.get('ts')} | {it.get('event_type')} | proposal={it.get('proposal_id')} | actor={it.get('actor')}"
        )
    return "\n".join(lines)


def _ctx_str(data: dict | None) -> str:
    if not data:
        return ""
    parts = []
    for k, v in data.items():
        try:
            parts.append(f"{k}={v!r}")
        except Exception:
            parts.append(f"{k}=<unrepr>")
    return " ".join(parts)


def _api_bad_request(route: str, error: str, **ctx):
    logger.warning("[api] bad request | route=%s error=%s %s", route, error, _ctx_str(ctx))
    return jsonify({"ok": False, "error": error}), 400


def _api_result(route: str, result: dict, success_code: int = 200, error_code: int = 400):
    ok = bool((result or {}).get("ok"))
    if not ok:
        logger.warning(
            "[api] request failed | route=%s error=%s %s",
            route,
            (result or {}).get("error"),
            _ctx_str({"result_status": (result or {}).get("status")}),
        )
    return jsonify(result), (success_code if ok else error_code)


def _read_table_names(db_path: str) -> set[str]:
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        return {str(r[0] or "") for r in rows}
    finally:
        con.close()


def _check_db_entry(name: str, path: str, required_tables: list[str], recommended_tables: list[str] | None = None) -> dict:
    if not os.path.exists(path):
        return {
            "name": name,
            "path": path,
            "ok": False,
            "severity": "error",
            "error": "db file not found",
            "missing_required_tables": required_tables,
            "missing_recommended_tables": (recommended_tables or []),
        }

    try:
        tables = _read_table_names(path)
    except Exception as e:
        return {
            "name": name,
            "path": path,
            "ok": False,
            "severity": "error",
            "error": f"db open failed: {e}",
            "missing_required_tables": required_tables,
            "missing_recommended_tables": (recommended_tables or []),
        }

    missing_required = [t for t in (required_tables or []) if t not in tables]
    missing_recommended = [t for t in (recommended_tables or []) if t not in tables]
    if missing_required:
        severity = "error"
        ok = False
    elif missing_recommended:
        severity = "warning"
        ok = True
    else:
        severity = "ok"
        ok = True

    return {
        "name": name,
        "path": path,
        "ok": ok,
        "severity": severity,
        "table_count": len(tables),
        "missing_required_tables": missing_required,
        "missing_recommended_tables": missing_recommended,
    }


def _system_health_db_checks() -> list[dict]:
    phoenix_db = os.path.join("data", "phoenix.db")
    filescanner_db = os.path.join("data", "filescanner", "filescanner.db")

    checks = [
        _check_db_entry(
            name="phoenix_db",
            path=phoenix_db,
            required_tables=["memory_items"],
            recommended_tables=[
                "programming_knowledge",
                "programming_source_eval_runs",
                "programming_trust_history",
                "storage_file_index",
            ],
        ),
        _check_db_entry(
            name="filescanner_db",
            path=filescanner_db,
            required_tables=["file_index"],
            recommended_tables=[],
        ),
    ]
    return checks


def _system_health_file_checks() -> list[dict]:
    required = [
        "app.py",
        "ARCHITECTURE.md",
        os.path.join("modules", "README.md"),
        os.path.join("modules", "knowledge", "doc_sources.json"),
        os.path.join("modules", "knowledge", "community_sources.json"),
        os.path.join("templates", "index.html"),
        os.path.join("templates", "knowledge.html"),
        os.path.join("templates", "sandbox.html"),
        os.path.join("templates", "memory.html"),
        os.path.join("templates", "logs.html"),
        os.path.join("templates", "remote.html"),
    ]
    optional = [
        "phoenix-dev-setup.ps1",
    ]

    out = []
    for p in required:
        exists = os.path.exists(p)
        out.append(
            {
                "path": p,
                "required": True,
                "ok": bool(exists),
                "severity": "ok" if exists else "error",
                "error": None if exists else "file not found",
            }
        )
    for p in optional:
        exists = os.path.exists(p)
        out.append(
            {
                "path": p,
                "required": False,
                "ok": True,
                "severity": "ok" if exists else "warning",
                "error": None if exists else "optional file not found",
            }
        )
    return out


def _tool_version(path_or_name: str, tool_name: str = "", custom_candidates: list[list[str]] | None = None) -> str:
    if custom_candidates:
        candidates = [[path_or_name, *cmd] for cmd in custom_candidates]
    elif tool_name == "go":
        candidates = [
            [path_or_name, "version"],
        ]
    elif tool_name == "luac":
        candidates = [
            [path_or_name, "-v"],
        ]
    elif tool_name == "ollama":
        candidates = [
            [path_or_name, "--version"],
            [path_or_name, "version"],
        ]
    else:
        candidates = [
            [path_or_name, "--version"],
            [path_or_name, "-version"],
            [path_or_name, "-v"],
        ]
    for cmd in candidates:
        try:
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=2, check=False)
            text = ((cp.stdout or "") + "\n" + (cp.stderr or "")).strip()
            if not text:
                continue
            first = text.splitlines()[0].strip()
            if first:
                return first[:180]
        except Exception:
            continue
    return ""


def _system_health_tool_checks() -> list[dict]:
    tools = [
        {"name": "python", "bins": ["python"], "required": True},
        {"name": "ollama", "bins": ["ollama"], "required": False},
        {"name": "node", "bins": ["node"], "required": False},
        {"name": "tsc", "bins": ["tsc"], "required": False},
        {"name": "go", "bins": ["go"], "required": False},
        {"name": "rustc", "bins": ["rustc"], "required": False},
        {"name": "javac", "bins": ["javac"], "required": False},
        {"name": "gcc_or_clang", "bins": ["gcc", "clang"], "required": False},
        {"name": "gpp_or_clangpp", "bins": ["g++", "clang++"], "required": False},
        {"name": "bash", "bins": ["bash"], "required": False},
        {"name": "php", "bins": ["php"], "required": False},
        {"name": "ruby", "bins": ["ruby"], "required": False},
        {"name": "perl", "bins": ["perl"], "required": False},
        {"name": "luac", "bins": ["luac"], "required": False},
        {"name": "csharp_compiler", "bins": ["csc", "mcs", "dotnet"], "required": False},
    ]
    out = []
    for tool in tools:
        found_path = None
        found_bin = None
        for b in tool["bins"]:
            p = shutil.which(b)
            if p:
                found_path = p
                found_bin = b
                break
        required = bool(tool.get("required"))
        if found_path:
            version = _tool_version(found_path, tool_name=tool["name"])
            if tool["name"] == "ollama" and ("could not connect to a running Ollama instance" in (version or "")):
                # Binary is installed; this message depends on daemon state, so keep it informative.
                version = "ollama installed (daemon not reachable)"
            out.append(
                {
                    "name": tool["name"],
                    "required": required,
                    "ok": True,
                    "severity": "ok",
                    "bin": found_bin,
                    "path": found_path,
                    "version": version,
                }
            )
        else:
            out.append(
                {
                    "name": tool["name"],
                    "required": required,
                    "ok": (not required),
                    "severity": "error" if required else "warning",
                    "bin": None,
                    "path": None,
                    "version": "",
                    "error": "tool not found in PATH",
                    "accepted_bins": list(tool["bins"]),
                }
            )
    return out


def _health_summary(db_checks: list[dict], file_checks: list[dict], tool_checks: list[dict]) -> dict:
    errors = 0
    warnings = 0
    all_items = (db_checks or []) + (file_checks or []) + (tool_checks or [])
    for it in all_items:
        sev = (it.get("severity") or "").lower()
        if sev == "error":
            errors += 1
        elif sev == "warning":
            warnings += 1
    return {
        "ok": errors == 0,
        "errors_count": errors,
        "warnings_count": warnings,
        "checks_count": len(all_items),
    }


def _selftest_add_case(
    results: list[dict],
    *,
    name: str,
    ok: bool,
    detail: str,
    severity: str = "ok",
    duration_ms: int | None = None,
    expected: str | None = None,
    actual: str | None = None,
):
    item = {
        "name": name,
        "ok": bool(ok),
        "severity": severity if severity in {"ok", "warning", "error"} else ("ok" if ok else "error"),
        "detail": detail,
    }
    if duration_ms is not None:
        item["duration_ms"] = int(duration_ms)
    if expected is not None:
        item["expected"] = expected
    if actual is not None:
        item["actual"] = actual
    results.append(item)


def _selftest_module_lifecycle(module_name: str) -> dict:
    t0 = time.perf_counter()
    try:
        mod = importlib.import_module(f"modules.{module_name}")
    except Exception as e:
        return {
            "name": f"module_lifecycle:{module_name}",
            "ok": False,
            "severity": "error",
            "detail": f"import failed: {e}",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }

    for action in ("start", "stop", "restart", "is_active"):
        if not hasattr(mod, action):
            return {
                "name": f"module_lifecycle:{module_name}",
                "ok": False,
                "severity": "error",
                "detail": f"missing lifecycle function: {action}",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

    try:
        # stop -> should be inactive
        mod.stop()
        if bool(mod.is_active()):
            return {
                "name": f"module_lifecycle:{module_name}",
                "ok": False,
                "severity": "error",
                "detail": "stop() executed but is_active() is still True",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

        # start -> should be active
        mod.start()
        if not bool(mod.is_active()):
            return {
                "name": f"module_lifecycle:{module_name}",
                "ok": False,
                "severity": "error",
                "detail": "start() executed but is_active() is False",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

        # restart -> should end active
        mod.restart()
        if not bool(mod.is_active()):
            return {
                "name": f"module_lifecycle:{module_name}",
                "ok": False,
                "severity": "error",
                "detail": "restart() executed but is_active() is False",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

        return {
            "name": f"module_lifecycle:{module_name}",
            "ok": True,
            "severity": "ok",
            "detail": "stop/start/restart lifecycle passed",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    except Exception as e:
        # Best effort recover
        try:
            mod.start()
        except Exception as recover_exc:
            logger.warning(
                "[selftest] lifecycle recovery failed | module=%s error=%s",
                module_name,
                recover_exc,
            )
        return {
            "name": f"module_lifecycle:{module_name}",
            "ok": False,
            "severity": "error",
            "detail": f"lifecycle exception: {e}",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }


def run_system_selftest(deep: bool = False) -> dict:
    started = time.time()
    results = []

    # 1) Health snapshot
    db_checks = _system_health_db_checks()
    file_checks = _system_health_file_checks()
    tool_checks = _system_health_tool_checks()
    health = _health_summary(db_checks, file_checks, tool_checks)
    _selftest_add_case(
        results,
        name="health_snapshot",
        ok=bool(health.get("ok")),
        severity="ok" if health.get("ok") else "error",
        detail=f"errors={health.get('errors_count')} warnings={health.get('warnings_count')} checks={health.get('checks_count')}",
    )

    # 2) Module lifecycle checks (non-critical only, safe subset)
    lifecycle_modules = ["stats", "cache", "websearch"]
    for mod_name in lifecycle_modules:
        meta = MODULE_META.get(mod_name, {})
        if bool(meta.get("critical", False)):
            _selftest_add_case(
                results,
                name=f"module_lifecycle:{mod_name}",
                ok=True,
                severity="warning",
                detail="skipped (critical module)",
            )
            continue
        case = _selftest_module_lifecycle(mod_name)
        results.append(case)

    # 3) Guard mapping sanity
    missing_guards = []
    for name, meta in MODULE_META.items():
        if bool(meta.get("critical", False)):
            continue
        if name in {"ollama", "system_health", "websearch"}:
            continue
        covered = any(m == name for _, m in MODULE_ROUTE_GUARDS)
        if not covered:
            missing_guards.append(name)
    if missing_guards:
        _selftest_add_case(
            results,
            name="module_guard_coverage",
            ok=False,
            severity="warning",
            detail="missing route guard for modules: " + ", ".join(sorted(missing_guards)),
        )
    else:
        _selftest_add_case(
            results,
            name="module_guard_coverage",
            ok=True,
            severity="ok",
            detail="all non-critical modules are covered by guard mappings",
        )

    if deep:
        def _status_expr(codes: list[int]) -> str:
            return "/".join(str(c) for c in sorted(set(codes)))

        def _run_http_case(
            client,
            *,
            case_name: str,
            method: str,
            path: str,
            expected_codes: list[int],
        ):
            t0 = time.perf_counter()
            resp = client.open(path, method=method)
            duration = int((time.perf_counter() - t0) * 1000)
            actual_code = int(resp.status_code)
            ok_case = actual_code in expected_codes
            detail = f"{method.upper()} {path}"
            if not ok_case:
                body_preview = ""
                try:
                    payload = resp.get_json(silent=True)
                    if payload is not None:
                        body_preview = f" payload={str(payload)[:180]}"
                    else:
                        body_preview = f" body={resp.get_data(as_text=True)[:180]}"
                except Exception as parse_exc:
                    logger.debug("[selftest] response preview parse failed | case=%s error=%s", case_name, parse_exc)
                detail = detail + body_preview
            _selftest_add_case(
                results,
                name=case_name,
                ok=ok_case,
                severity="ok" if ok_case else "error",
                detail=detail,
                duration_ms=duration,
                expected=f"status {_status_expr(expected_codes)}",
                actual=f"status {actual_code}",
            )

        with app.test_client() as client:
            _run_http_case(
                client,
                case_name="api_smoke:module_status_data",
                method="GET",
                path="/module_status_data",
                expected_codes=[200],
            )
            _run_http_case(
                client,
                case_name="api_smoke:system_health",
                method="GET",
                path="/api/system/health",
                expected_codes=[200, 503],
            )
            _run_http_case(
                client,
                case_name="api_smoke:filescan_status",
                method="GET",
                path="/api/filescan/status",
                expected_codes=[200] if _module_active_state("memory") else [503],
            )
            _run_http_case(
                client,
                case_name="api_smoke:knowledge_languages",
                method="GET",
                path="/api/knowledge/programming/sandbox/supported_languages",
                expected_codes=[200] if _module_active_state("knowledge") else [503],
            )
            _run_http_case(
                client,
                case_name="api_smoke:agent_tasks",
                method="GET",
                path="/api/agent/tasks?limit=1",
                expected_codes=[200] if _module_active_state("agent") else [503],
            )

    errors = len([r for r in results if str(r.get("severity")).lower() == "error"])
    warnings = len([r for r in results if str(r.get("severity")).lower() == "warning"])
    ok = errors == 0
    return {
        "ok": ok,
        "summary": {
            "ok": ok,
            "errors_count": errors,
            "warnings_count": warnings,
            "checks_count": len(results),
        },
        "results": results,
        "deep": bool(deep),
        "started_at": started,
        "finished_at": time.time(),
        "duration_s": round(time.time() - started, 3),
    }

# =========================================
# ROUTES
# =========================================

@app.route("/")
@app.route("/")
def index():
    chat_history = chat_manager.load_chat()
    models = get_available_models()
    return render_template("index.html", history=chat_history, models=models, current_model=current_model)

@app.route("/set_model", methods=["POST"])
def set_model():
    global current_model, _cached_models
    selected = request.form.get("model") or (request.get_json(silent=True) or {}).get("model")
    if selected:
        current_model = str(selected).strip()
        if _cached_models and current_model not in _cached_models:
            _cached_models.insert(0, current_model)
    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/x-www-form-urlencoded" in str(request.content_type or ""):
        return jsonify({"ok": True, "model": current_model})
    return redirect("/")

@app.route("/chat", methods=["POST"])
def chat():
    prompt = (request.form.get("prompt") or "").strip()
    if not prompt:
        data = request.get_json(silent=True) or {}
        prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        return Response("❌ Bitte gib eine gültige Nachricht ein.\n", content_type="text/plain", status=400)

    # =========================================================================
    # DETERMINISTIC MODULE & AGENT DISPATCHER (0 LLM Tokens, Fast Native Python)
    # =========================================================================
    from modules.agent.deterministic_dispatcher import try_dispatch
    det_dispatch = try_dispatch(prompt)
    if det_dispatch.get("handled"):
        md_res = det_dispatch.get("markdown", "")
        try:
            hist = chat_manager.load_chat() or []
            hist.append({"role": "user", "content": prompt})
            hist.append({"role": "assistant", "content": md_res})
            chat_manager.save_chat(hist[-200:])
        except Exception as _e:
            logger.warning(f"Failed to persist deterministic chat: {_e}")
        return Response(md_res + "\n", content_type="text/plain")

    # =========================================
    # CHAT INTERCEPTOR: SELFTTEST / SYSTEM CHECK
    # =========================================
    p_lower = prompt.lower().strip()
    if any(w in p_lower for w in ["selbsttest", "selftest", "system check", "systemcheck", "tiefentest", "funktionaltest"]):
        from modules.agent.functional_testbed import run_full_functional_test
        sys_report = run_system_selftest(deep=True)
        func_report = run_full_functional_test()
        
        sys_summary = sys_report.get("summary", {})
        func_summary = func_report.get("summary", {})
        
        overall_ok = sys_report.get("ok") and func_report.get("ok")
        
        res_lines = [
            f"🔬 Phoenix System & Agenten Verhaltenstest Ergebnisse",
            f"- Status: {'🟢 EXZELLENT (100% Funktional)' if overall_ok else '🔴 Fehler gefunden'}",
            f"- System Checks: {sys_summary.get('checks_count')} (Fehler: {sys_summary.get('errors_count')})",
            f"- Agenten & Tool Verhaltens-Tests: {func_summary.get('checks_count')} (Pass-Rate: {func_summary.get('agent_pass_rate')})",
            f"- Gesamt-Laufzeit: {round(sys_report.get('duration_s', 0) + func_report.get('duration_s', 0), 2)}s",
            "",
            "📊 System- & Infrastruktur-Checks:",
        ]
        for r in sys_report.get("results", []):
            icon = "✅" if r.get("ok") else ("⚠️" if r.get("severity") == "warning" else "❌")
            res_lines.append(f"{icon} {r.get('name')}: {r.get('detail')}")
            
        res_lines.append("")
        res_lines.append("🤖 Agenten- & Tool-Funktionstests:")
        for r in func_report.get("results", []):
            icon = "✅" if r.get("ok") else ("⚠️" if r.get("severity") == "warning" else "❌")
            res_lines.append(f"{icon} [{r.get('category')}] {r.get('name')}: {r.get('detail')}")
        
        return Response("\n".join(res_lines) + "\n", content_type="text/plain")

    # =========================================
    # CHAT COMMANDS: "coder ..."
    # =========================================
    mcoder = re.match(r"^coder\s+([a-z_]+)(?:\s+(.*))?$", prompt, re.IGNORECASE | re.DOTALL)
    if mcoder:
        action = (mcoder.group(1) or "").strip().lower()
        rest = (mcoder.group(2) or "").strip()
        actor = "chat"

        if action == "help":
            return Response(_coder_help_text(), content_type="text/plain")

        if action == "analyze":
            # coder analyze <query> [||| <root_path> [||| <limit>]]
            parts = [p.strip() for p in rest.split("|||")] if rest else [""]
            query = parts[0] if parts else ""
            root_path = parts[1] if len(parts) > 1 and parts[1] else "."
            limit = 200
            if len(parts) > 2 and parts[2]:
                try:
                    limit = int(parts[2])
                except ValueError:
                    return Response("❌ limit muss eine Zahl sein.\n", content_type="text/plain")
            res = coder_service.analyze_workspace(query=query, root_path=root_path, limit=limit)
            if not res.get("ok"):
                return Response(f"❌ analyze failed: {res.get('error')}\n", content_type="text/plain")
            out = (
                f"✅ analyze ok\n"
                f"root={res.get('root_path')} | files_scanned={res.get('summary', {}).get('files_scanned')} | "
                f"matches={res.get('summary', {}).get('matches_found')}\n"
            )
            for m in (res.get("matches") or [])[:20]:
                line = ""
                fm = m.get("first_match")
                if fm:
                    line = f" | line {fm.get('line')}: {fm.get('text')}"
                out += f"- {m.get('file')} (lines={m.get('line_count')}){line}\n"
            return Response(out, content_type="text/plain")

        if action == "create":
            # coder create <file_path> ||| <find_text> ||| <replace_text> [||| <expected_count> [||| <note>]]
            parts = [p.strip() for p in rest.split("|||")] if rest else []
            if len(parts) < 3:
                return Response(
                    "❌ usage: coder create <file_path> ||| <find_text> ||| <replace_text> [||| <expected_count> [||| <note>]]\n",
                    content_type="text/plain",
                )
            file_path = parts[0]
            find_text = parts[1]
            replace_text = parts[2]
            expected_count = None
            note = ""
            if len(parts) > 3 and parts[3]:
                try:
                    expected_count = int(parts[3])
                except ValueError:
                    return Response("❌ expected_count muss eine Zahl sein.\n", content_type="text/plain")
            if len(parts) > 4:
                note = parts[4]

            res = coder_service.create_proposal(
                file_path=file_path,
                find_text=find_text,
                replace_text=replace_text,
                expected_count=expected_count,
                created_by=actor,
                note=note,
            )
            if not res.get("ok"):
                return Response(f"❌ create failed: {res.get('error')}\n", content_type="text/plain")
            return Response(
                (
                    f"✅ proposal created\n"
                    f"id={res.get('proposal_id')}\n"
                    f"file={res.get('file')} | replacements={res.get('replacements')}\n"
                    f"approval_token={res.get('approval_token')}\n\n"
                    f"Diff:\n{res.get('diff')}\n"
                ),
                content_type="text/plain",
            )

        if action in {"list", "status"}:
            # coder list [<status> [||| <limit>]]
            parts = [p.strip() for p in rest.split("|||")] if rest else []
            status = parts[0] if parts and parts[0] else None
            limit = 20
            if len(parts) > 1 and parts[1]:
                try:
                    limit = int(parts[1])
                except ValueError:
                    return Response("❌ limit muss eine Zahl sein.\n", content_type="text/plain")
            res = coder_service.list_proposals(status=status, limit=limit)
            if not res.get("ok"):
                return Response(f"❌ list failed: {res.get('error')}\n", content_type="text/plain")
            return Response("✅ proposals\n" + _format_coder_list(res.get("items") or []) + "\n", content_type="text/plain")

        if action == "get":
            # coder get <proposal_id>
            proposal_id = rest.strip()
            if not proposal_id:
                return Response("❌ usage: coder get <proposal_id>\n", content_type="text/plain")
            res = coder_service.get_proposal(proposal_id=proposal_id)
            if not res.get("ok"):
                return Response(f"❌ get failed: {res.get('error')}\n", content_type="text/plain")
            p = res.get("proposal") or {}
            body = (
                f"✅ proposal\n"
                f"id={p.get('proposal_id')}\n"
                f"status={p.get('status')}\n"
                f"file={p.get('file_path')}\n"
                f"created_at={p.get('created_at')} by {p.get('created_by')}\n"
                f"approved_at={p.get('approved_at')} by {p.get('approved_by')}\n"
                f"applied_at={p.get('applied_at')} by {p.get('applied_by')}\n"
                f"apply_ok={p.get('apply_ok')} | verify_ok={p.get('verify_ok')}\n"
                f"note={p.get('note')}\n\n"
                f"Diff:\n{p.get('diff') or ''}\n"
            )
            return Response(body, content_type="text/plain")

        if action == "approve":
            # coder approve <proposal_id> <approval_token>
            parts = rest.split()
            if len(parts) < 2:
                return Response("❌ usage: coder approve <proposal_id> <approval_token>\n", content_type="text/plain")
            proposal_id = parts[0]
            approval_token = parts[1]
            res = coder_service.approve_proposal(
                proposal_id=proposal_id,
                approval_token=approval_token,
                approved_by=actor,
            )
            if not res.get("ok"):
                return Response(f"❌ approve failed: {res.get('error')}\n", content_type="text/plain")
            return Response(
                f"✅ approved\nid={res.get('proposal_id')} | status={res.get('status')} | approved_at={res.get('approved_at')}\n",
                content_type="text/plain",
            )

        if action == "apply":
            # coder apply <proposal_id> [||| <verify_root>]
            parts = [p.strip() for p in rest.split("|||")] if rest else []
            if not parts or not parts[0]:
                return Response("❌ usage: coder apply <proposal_id> [||| <verify_root>]\n", content_type="text/plain")
            proposal_id = parts[0]
            verify_root = parts[1] if len(parts) > 1 and parts[1] else "."
            res = coder_service.apply_proposal(
                proposal_id=proposal_id,
                applied_by=actor,
                verify_root=verify_root,
            )
            if not res.get("ok"):
                return Response(f"❌ apply failed: {json.dumps(res, ensure_ascii=False)}\n", content_type="text/plain")
            return Response(f"✅ apply result: {json.dumps(res, ensure_ascii=False)}\n", content_type="text/plain")

        if action == "audit":
            # coder audit [<proposal_id> [||| <limit>]]
            parts = [p.strip() for p in rest.split("|||")] if rest else []
            proposal_id = parts[0] if parts and parts[0] else None
            limit = 50
            if len(parts) > 1 and parts[1]:
                try:
                    limit = int(parts[1])
                except ValueError:
                    return Response("❌ limit muss eine Zahl sein.\n", content_type="text/plain")
            res = coder_service.get_audit_events(proposal_id=proposal_id, limit=limit)
            if not res.get("ok"):
                return Response(f"❌ audit failed: {res.get('error')}\n", content_type="text/plain")
            return Response("✅ audit\n" + _format_coder_audit(res.get("items") or []) + "\n", content_type="text/plain")

        return Response("❌ unknown coder action. Try: coder help\n", content_type="text/plain")

    # =========================================
    # CHAT COMMAND: "merk dir <namespace>.<key> = <value>"
    # Beispiel: merk dir profile.name = Alex
    # =========================================
    m = re.match(r"^(merk dir|merke dir)\s+([a-zA-Z0-9:_-]+)\.([a-zA-Z0-9_-]+)\s*=\s*(.+)$", prompt, re.IGNORECASE)
    if m:
        namespace = m.group(2).strip()
        key = m.group(3).strip()
        value = m.group(4).strip()

        memory_system.remember(
            namespace=namespace,
            key=key,
            value=value,
            tags={"via": "chat-command"},
            source="chat"
        )
        return Response(f"✅ Gemerkt: {namespace}.{key} = {value}\n", content_type="text/plain")

        # =========================================
    # CHAT COMMAND: Windows "scan F:" / "scan F: 2000"
    # or POSIX "scan /path" / "scan /path 2000"
    # - Standard-Limit: 2000
    # - Streamt Fortschritt in den Chat
    # =========================================
    # Match explicit drive-scan commands like: "scan G:", "scanne F:\", "durchsuche Laufwerk G:"
    # Use word boundary before drive letter so normal words like "Sätzen:" never trigger N:\ scan.
    mscan = re.match(
        r"^(?:filescan|scan|scanne|durchsuche|durchsuch)\s+(?:(?:meine|mein|das|die)\s+)?(?:(?:festplatte|laufwerk)\s+)?\b([A-Za-z]):(?:\\|/|\s|$)",
        prompt.strip(),
        re.IGNORECASE,
    )
    if not mscan:
        mscan = re.search(r"\b([A-Za-z]):(?:\\)?\s*(?:festplatte|laufwerk)\b", prompt, re.IGNORECASE)

    if mscan:
        drive = mscan.group(1).upper() + ":\\"
        if not os.path.exists(drive):
            mscan = None

    if mscan:
        limit_match = re.search(r"\b(\d{3,6})\b", prompt)
        limit = int(limit_match.group(1)) if limit_match else None  # None = kein Limit

        started = start_filescan(root_path=drive, limit=limit, with_hash=False)
        if not started.get("ok"):
            return Response(f"❌ Filescan konnte nicht gestartet werden: {started.get('error')}\n", content_type="text/plain")

        # Disk usage for the target drive
        try:
            disk_info = shutil.disk_usage(drive)
            total_gb = disk_info.total / (1024 ** 3)
            used_gb = disk_info.used / (1024 ** 3)
            disk_str = f"Belegt: {used_gb:.1f} GB / {total_gb:.1f} GB"
        except Exception:
            disk_info = None
            disk_str = "Belegt: N/A"

        def _bar(pct: float, width: int = 16) -> str:
            pct = max(0.0, min(100.0, pct))
            filled = int(round((pct / 100.0) * width))
            return "█" * filled + "░" * (width - filled)

        def stream_scan():
            init_msg = f"🟡 Filescan gestartet: {drive} (Limit: {limit if limit is not None else '∞'}) | Speicher: {disk_str}\n"
            scan_lines = [init_msg]
            yield init_msg
            last_files = -1
            last_dirs = -1
            t0 = time.time()

            while True:
                with _filescan_lock:
                    st = dict(_filescan_state)

                if st.get("running"):
                    files_seen = int(st.get("files_seen") or 0)
                    dirs_seen = int(st.get("dirs_seen") or 0)

                    if files_seen != last_files or dirs_seen != last_dirs:
                        elapsed = time.time() - t0
                        rate = files_seen / max(0.1, elapsed)

                        if limit is not None:
                            total_target = max(1, limit)
                            pct = (files_seen / total_target) * 100.0
                            rem_files = max(0, total_target - files_seen)
                            eta_s = int(rem_files / max(1.0, rate))
                            line = f"[{_bar(pct)}] {pct:5.1f}% | 📄 {files_seen:,} / {total_target:,} Dateien | ~{eta_s}s verbleibend | ({disk_str})\n"
                        else:
                            est_total = max(files_seen + 100, int((disk_info.used if disk_info else 10**9) / (450 * 1024))) if disk_info else max(files_seen, 50000)
                            pct = min(99.9, (files_seen / max(1, est_total)) * 100.0)
                            rem_files = max(0, est_total - files_seen)
                            eta_s = int(rem_files / max(1.0, rate))
                            line = f"[{_bar(pct)}] {pct:5.1f}% | 📁 {dirs_seen:,} Ordner | 📄 {files_seen:,} Dateien | ~{eta_s}s verbleibend | ({disk_str})\n"

                        scan_lines.append(line)
                        yield line
                        last_files, last_dirs = files_seen, dirs_seen

                    time.sleep(0.35)
                    continue

                if st.get("error"):
                    err_line = f"❌ Filescan Fehler: {st.get('error')}\n"
                    scan_lines.append(err_line)
                    yield err_line
                    break

                if st.get("done"):
                    done_line = f"✅ Filescan fertig ({st.get('duration_s', 0):0.1f}s): {st.get('files_seen', 0):,} Dateien in {st.get('dirs_seen', 0):,} Ordnern erfasst.\n"
                    scan_lines.append(done_line)
                    yield done_line
                    break

                time.sleep(0.35)

            try:
                hist = chat_manager.load_chat() or []
                full_scan_summary = "".join(scan_lines).strip()
                hist.append({"role": "user", "content": prompt})
                hist.append({"role": "assistant", "content": full_scan_summary})
                chat_manager.save_chat(hist[-200:])
            except Exception as _h_err:
                logger.warning(f"Failed to persist scan output: {_h_err}")

        return Response(stream_scan(), content_type="text/plain")

    mscan_posix = re.match(r"^scan\s+(/[^ ]*)(?:\s+(\d+))?\s*$", prompt, re.IGNORECASE)
    if mscan_posix:
        root_path = mscan_posix.group(1).strip()
        limit = int(mscan_posix.group(2)) if mscan_posix.group(2) else None
        started = start_filescan(root_path=root_path, limit=limit, with_hash=False)
        if not started.get("ok"):
            return Response(f"❌ Filescan konnte nicht gestartet werden: {started.get('error')}\n", content_type="text/plain")
        return Response(
            f"🟡 Filescan gestartet: {root_path} (Limit: {limit if limit is not None else '∞'})\n",
            content_type="text/plain",
        )

    # Note: Intent classification action override disabled per user directive.
    # All requests now pass through native Phoenix LLM for full thinking trace & tool responses.

    def get_active_native_model_name():
        try:
            from modules.llm.native_engine import get_native_engine_status, get_preferred_model_path
            st = get_native_engine_status()
            mpath = st.get("loaded_model_path") or get_preferred_model_path() or ""
            if mpath:
                return os.path.splitext(os.path.basename(mpath))[0]
        except Exception:
            pass
        return current_model

    def get_system_runtime_environment():
        import datetime, platform
        now_dt = datetime.datetime.now()
        german_weekdays = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
        german_months = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
        weekday_name = german_weekdays[now_dt.weekday()]
        month_name = german_months[now_dt.month - 1]
        active_model_name = get_active_native_model_name()
        available_models_str = active_model_name
        try:
            from modules.llm.native_engine import list_local_gguf_models
            local_models = list_local_gguf_models()
            if local_models:
                available_models_str = ", ".join(f"{m['name']} ({m['size_gb']} GB)" for m in local_models)
        except Exception:
            pass
        
        return (
            f"LOKALES SYSTEM-UMFELD (LIVE):\n"
            f"- Betriebssystem: {platform.system()} {platform.release()}\n"
            f"- Aktuelle Systemzeit & Datum: {weekday_name}, {now_dt.day}. {month_name} {now_dt.year}, {now_dt.strftime('%H:%M:%S')} Uhr\n"
            f"- Haupt-Arbeitsverzeichnis: {assistant_root()}\n"
            f"- Aktives KI-Modell (Native llama.cpp GGUF): {active_model_name}\n"
            f"- Verfügbare lokale GGUF-Modelle: {available_models_str}\n"
            f"- Hardware: AMD Radeon RX 5500 XT (Vulkan GPU Accelerated Engine)"
        )

    def get_real_workspace_summary():
        return "Workspace: F:\\KI\\assistant (26 spezialisierte Module in modules/, u.a. agent, coder, gitops, stats, knowledge, jobs, rules, storage)."

    # =========================================
    # DEFAULT CHAT -> OLLAMA / NATIVE LLM
    # =========================================
    def stream_ollama():
        assistant_parts = []
        history = chat_manager.load_chat() or []

        try:
            messages = []
            identity_path = os.path.join(assistant_root(), "IDENTITY.md")
            identity_snippet = "Entwickle deine Identität partnerschaftlich im Dialog mit dem Nutzer. Sei ehrlich, erfinde nichts und nutze deine echten Werkzeuge."
            if os.path.isfile(identity_path):
                try:
                    with open(identity_path, "r", encoding="utf-8") as f:
                        lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]
                        if lines:
                            identity_snippet = " ".join(lines[:6])
                except Exception:
                    pass

            runtime_env_summary = get_system_runtime_environment()
            workspace_files_summary = get_real_workspace_summary()

            phoenix_system_prompt = (
                f"DU BIST PHOENIX AI – EIN LOKALER, AUTONOMER KI-ASSISTENT ({assistant_root()}).\n"
                f"{runtime_env_summary}\n"
                "ECHTE TOOLS (NATIVE FUNCTION-CALLING): Du bist mit dem gesamten Phoenix-System über registrierte Core- & @phoenix_tool-Plugin-Tools verbunden "
                "(Dateien & Code: list_directory, read_file, search_in_file, apply_and_test_patch [bevorzugt für atomares Edit+Test+Auto-Rollback], edit_workspace_file, create_workspace_file, run_code_sandbox, manage_backups, scan_filesystem; "
                "GitOps: git_status, git_diff, git_history_and_ops; "
                "Governance & Ops: check_tools_status, get_governance_overview, get_ops_status, get_system_stats, get_recent_logs, list_local_models; "
                "Wissen & Memory: search_knowledge_base, manage_memory, web_search; "
                "Planung & Automation: plan_goal, manage_projects, manage_rules_and_insights; "
                "Isolierte Sub-Agenten: delegate_to_subagent [role='researcher'|'coder'|'reviewer' — lagert umfangreiche Datei-Recherchen, Patches oder Code-Reviews in einen eigenen Kontext aus und spart deinen Hauptkontext], list_subagents). "
                "Jeder Tool-Call wird live im Governance Audit-Log protokolliert. Nutze deine Tools aktiv statt zu raten! "
                "Speichere bei größeren Analysen wichtige Erkenntnisse schon zwischendurch schrittweise per `manage_memory` (`facts` / `decisions`), statt erst ganz am Ende.\n"
                "EHRLICHKEIT & FEHLERDIAGNOSE: Simuliere oder erfinde NIEMALS Tool-Ausgaben oder Dateinamen! "
                "Wenn ein Tool `policy_blocked: true` oder einen Fehler zurückgibt, erkläre dem Nutzer genau diesen echten Grund "
                "(z. B. Security-Policy zu streng, Pfad existiert nicht, oder Tool nicht in der Allowlist).\n"
                "HARDWARE-KONTEXT (NORMALZUSTAND): Wenn du selbst als lokales MoE-Modell aktiv bist, "
                "sind hohe CPU-, RAM- und GPU-Auslastung während der Inferenz VÖLLIG NORMAL und dein eigener Rechenbetrieb — melde das NICHT als Problem oder Engpass!\n"
                f"PHILOSOPHIE: {identity_snippet}\n"
                "ANTWORT-REGEL: Antworte auf Deutsch, präzise und lösungsorientiert. Verzichte auf bunte Emojis (nur schlichte Zeichen wie ✓ oder ✗ sind erlaubt). Schreibe KEINE manuellen <think>-Tags oder <tool_call>-XML-Tags in deine Antwort oder Gedanken.\n"
                "AGENT-AUSFÜHRUNG: Gib NIEMALS eine bloße Zwischenmeldung wie 'Ich lese/analysiere jetzt...' ohne echten Tool-Call aus! "
                "Solange die Aufgabe nicht fertig ist, rufe SOFORT das nächste Tool auf (z. B. `edit_workspace_file`, danach `get_recent_logs` zum Nachtesten) und antworte dem Nutzer erst, wenn das Ergebnis wirklich fertig und verifiziert ist."
            )
            try:
                from modules.persona.persona_manager import get_persona_prompt_block
                persona_block = get_persona_prompt_block()
                if persona_block:
                    phoenix_system_prompt += persona_block
            except Exception as _p_exc:
                logger.debug("[persona] prompt load skipped: %s", _p_exc)
            messages.append({"role": "system", "content": phoenix_system_prompt})

            # =================================================================
            # LIVE ACTIVITY PROGRESS STEPS (Streamed to client in real-time)
            # =================================================================
            action_step_log = []
            def emit_step(status: str, step_id: str, label: str):
                tag = f"<!--STEP:{status}:{step_id}:{label}-->"
                action_step_log.append(tag)
                return tag + "\n"

            yield emit_step("START", "analysis", "🔍 Analysiere Anfrage & Systemkontext...")
            time.sleep(0.04)
            yield emit_step("DONE", "analysis", "🔍 Systemkontext & Anfrage analysiert")

            # 1. Memory Durchsuchung
            yield emit_step("START", "memory", "🧠 Durchsuche Langzeitgedächtnis (Memory Brain)...")
            memory_context = build_memory_context(prompt, limit=5)
            if memory_context:
                messages.append({"role": "system", "content": memory_context})
                yield emit_step("DONE", "memory", "🧠 Gedächtnis abgefragt (Relevante Fakten geladen)")
            else:
                yield emit_step("DONE", "memory", "🧠 Gedächtnis geprüft (Keine Einträge nötig)")

            # 1b. Automatisches Lernen / Speichern ins Langzeitgedächtnis
            clean_prompt_low = prompt.lower().strip()
            memory_learn_keywords = ["merke dir", "speichere im gedächtnis", "behalte im kopf", "vergiss nicht", "wichtig für zukünftige chats", "speichere fakt"]
            for kw in memory_learn_keywords:
                if kw in clean_prompt_low:
                    idx = clean_prompt_low.find(kw) + len(kw)
                    fact_text = prompt[idx:].strip(" :;,.-")
                    if len(fact_text) >= 4:
                        from modules.memory.memory_system import remember
                        import hashlib
                        fact_key = f"fact_{hashlib.md5(fact_text.encode('utf-8')).hexdigest()[:8]}"
                        yield emit_step("START", "memory_learn", "🧠 Speichere Erkenntnis im Langzeitgedächtnis...")
                        remember(namespace="facts", key=fact_key, value=fact_text, tags={"learned_via": "chat"}, source="user_teaching")
                        time.sleep(0.04)
                        yield emit_step("DONE", "memory_learn", f"🧠 Erkenntnis dauerhaft im Gedächtnis verankert")
                        messages.append({
                            "role": "system",
                            "content": f"SYSTEM HINWEIS: Du hast soeben folgenden Fakt dauerhaft im Langzeitgedächtnis gespeichert: '{fact_text}'. Bestätige dies dem Nutzer freundlich."
                        })
                        break

            # 2. Dateisystem- & Quellcode-Inspektion
            inspected_file = None
            for word in prompt.split():
                clean_w = word.strip("?,!\"'():;`")
                if "." in clean_w and (clean_w.endswith(".py") or clean_w.endswith(".md") or clean_w.endswith(".html") or clean_w.endswith(".css") or clean_w.endswith(".js") or clean_w.endswith(".json")):
                    res = resolve_target(clean_w, for_write=False)
                    if res.get("ok") and os.path.isfile(res["abs_path"]):
                        yield emit_step("START", "file", f"📄 Lese Quellcode von {clean_w}...")
                        read_data = read_text(res["abs_path"])
                        if read_data.get("ok"):
                            snippet = read_data.get("text", "")[:3500]
                            messages.append({
                                "role": "system",
                                "content": f"EINGELESENER ECHTER QUELLCODE DER DATEI `{clean_w}` (F:\\KI\\assistant):\n```\n{snippet}\n```"
                            })
                            inspected_file = clean_w
                            yield emit_step("DONE", "file", f"📄 {clean_w} erfolgreich eingelesen ({len(snippet)} Zeichen)")
                            break

            # 3. Vorab durchgeführte Python-Tool-Ausführung (Deterministischer Dispatcher)
            from modules.agent.deterministic_dispatcher import get_tool_context
            tool_ctx = get_tool_context(prompt)
            if tool_ctx:
                tool_name = str(tool_ctx.get("tool_name", "Tool"))
                agent_name = str(tool_ctx.get("agent", "tool_agent"))

                # Spezialisierte Live-Aktionsschritte je nach Tool-Typ
                if tool_name == "web_search":
                    step_id = "websearch"
                    start_label = "🌐 Durchsuche Web & verifiziere Online-Quellen..."
                    done_label = "🌐 Webquellen erfolgreich abgerufen & geprüft"
                elif tool_name.startswith("file_create_"):
                    step_id = "file_op"
                    fname = tool_name.replace("file_create_", "")
                    start_label = f"📁 Erstelle Projektdatei `{fname}`..."
                    done_label = f"📁 Projektdatei `{fname}` angelegt"
                elif "sandbox" in tool_name or "script_run" in tool_name:
                    step_id = "tool"
                    start_label = f"⚡ Führe Python-Sandbox aus ({tool_name})..."
                    done_label = f"⚡ Python-Ausführung beendet (Terminal-Output erfasst)"
                else:
                    step_id = "tool"
                    start_label = f"⚡ Führe Python-Aktion aus ({agent_name}: {tool_name})..."
                    done_label = f"⚡ Aktion ausgeführt ({tool_name} bereitgestellt)"

                yield emit_step("START", step_id, start_label)
                condensed = tool_ctx.get("condensed_context", "")
                instruction = tool_ctx.get("instruction", "")
                messages.append({
                    "role": "system",
                    "content": f"=== VORAB DURCHGEFÜHRTE PYTHON-TOOL-AUSFÜHRUNG ({agent_name}) ===\n{condensed}\n\nANWEISUNG: {instruction} Antworte in maximal 2-3 Sätzen."
                })
                yield emit_step("DONE", step_id, done_label)

            active_model_label = get_active_native_model_name()
            yield emit_step("START", "generate", f"🔥 Generiere Antwort mit Phoenix AI ({active_model_label})...")

            # Bereinige Alt-Historie: ERST STEP-Tags & <think> entfernen, DANACH erst kuerzen!
            import re as _re_hist
            clean_history = []
            refusal_keywords = {"keinen direkten zugriff", "keine dateien", "generisches sprachmodell", "sicherheitsmaßnahme", "manipulationen", "inhalt von dateien", "[heute's", "heute's datum", "native generation error", "http error 400"}
            for msg in (history[-12:] if history else []):
                role = msg.get("role")
                content = msg.get("content")
                if role in {"user", "assistant", "system"} and isinstance(content, str):
                    cleaned_text = _re_hist.sub(r"<!--STEP:.*?-->\s*", "", content)
                    cleaned_text = _re_hist.sub(r"<think>[\s\S]*?</think>\s*", "", cleaned_text).strip()
                    if not cleaned_text:
                        continue
                    lower_content = cleaned_text.lower()
                    if any(kw in lower_content for kw in refusal_keywords):
                        continue
                    if role == "assistant" and len(cleaned_text) > 2500:
                        cleaned_text = cleaned_text[:2500] + "\n... [Alt-Code/Text im Verlauf gekürzt]"
                    clean_history.append({"role": role, "content": cleaned_text})

            for msg in clean_history:
                messages.append({"role": msg["role"], "content": msg["content"]})

            messages.append({"role": "user", "content": prompt})

            from modules.llm.provider_manager import stream_chat_with_tools

            use_coding_preset = bool(
                inspected_file
                or (tool_ctx and "coder" in str(tool_ctx.get("agent", "")).lower())
                or any(k in prompt.lower() for k in ("code", "python", "html", "css", "javascript", "bug", "fix", "refactor", "funktion", "skript", "script"))
            )
            sampling_preset = "precise_coding" if use_coding_preset else "general_thinking"

            try:
                for chunk in stream_chat_with_tools(messages, preset=sampling_preset, step_emitter=emit_step):
                    if chunk:
                        if not chunk.startswith("<!--STEP:"):
                            assistant_parts.append(chunk)
                        yield chunk
            except Exception as exc:
                logger.error(f"[chat] Native Stream Error: {exc}")
                yield f"\n❌ Chat Stream Fehler: {exc}\n"

            # Generation complete -> emit DONE for the generation step
            yield emit_step("DONE", "generate", "🔥 Antwort vollständig generiert")

            assistant_text = "".join(assistant_parts).strip()
            if assistant_text:
                full_persisted_content = ("\n".join(action_step_log) + "\n\n" + assistant_text) if action_step_log else assistant_text
                updated = history + [
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": full_persisted_content},
                ]
                chat_manager.save_chat(updated[-200:])

        except Exception as e:
            logger.error(f"[chat] Native Stream Exception: {e}", exc_info=True)
            yield f"\n❌ Native Chat Fehler: {e}\n"

    return Response(stream_with_context(stream_ollama()), mimetype="text/event-stream")


# =========================================
# PHOENIX CODER SANDBOX RUNNER API
# =========================================

@app.route("/api/coder/run_snippet", methods=["POST"])
def api_coder_run_snippet():
    """Führt ein Python-Code-Snippet direkt in der venv-Laufzeitumgebung aus."""
    data = request.get_json(silent=True) or request.form or {}
    code = (data.get("code") or "").strip()
    if not code:
        return jsonify({"ok": False, "error": "Kein Code zur Ausführung übergeben."}), 400

    from modules.coder.runner import run_python_code
    timeout = 15
    try:
        if "timeout" in data:
            timeout = int(data["timeout"])
    except Exception:
        pass

    res = run_python_code(code, timeout_s=timeout)
    return jsonify(res)


# =========================================
# FILESCANNER API (für UI)
# =========================================

@app.route("/api/filescan/start", methods=["POST"])
def api_filescan_start():
    data = request.get_json(force=True) or {}
    root = (data.get("root_path") or _default_scan_root()).strip()
    try:
        limit = int(data.get("limit") or 2000)
    except (TypeError, ValueError):
        return _api_bad_request("/api/filescan/start", "limit must be an integer", limit=data.get("limit"))
    if limit < 0:
        return _api_bad_request("/api/filescan/start", "limit must be >= 0", limit=limit)
    if root and not os.path.exists(root):
        return _api_bad_request("/api/filescan/start", f"root_path not found: {root}", root_path=root)
    with_hash = bool(data.get("with_hash") or False)
    job_res = jobs_service.create_job(
        job_type="filescan_run",
        module="filescanner",
        priority=65,
        max_retries=0,
        initial_status="blocked",
        ref_type="filescan",
        ref_id=str(uuid.uuid4()),
        payload={"root_path": root, "limit": limit, "with_hash": bool(with_hash), "source": "api/filescan/start"},
    )
    if not job_res.get("ok"):
        return _api_result("/api/filescan/start", job_res)
    job_id = str((((job_res.get("job") or {}).get("job_id")) or "")).strip() or None
    res = start_filescan(root_path=root, limit=limit, with_hash=with_hash, job_id=job_id)
    if job_id:
        res["job_id"] = job_id
    return _api_result("/api/filescan/start", res)


@app.route("/api/filescan/roots", methods=["GET"])
def api_filescan_roots():
    roots = _list_scan_roots()
    return jsonify({"ok": True, "roots": roots, "default_root": _default_scan_root()})

@app.route("/api/filescan/status", methods=["GET"])
def api_filescan_status():
    with _filescan_lock:
        return jsonify({"ok": True, "state": dict(_filescan_state)})

@app.route("/api/filescan/stop", methods=["POST"])
def api_filescan_stop():
    res = stop_filescan()
    return _api_result("/api/filescan/stop", res)


# =========================================
# SYSTEM & CACHE
# =========================================

@app.route("/stats")
def stats():
    return jsonify(get_system_stats())


@app.route("/system_health/info", methods=["GET"])
def system_health_info():
    try:
        from modules.system_health.service import get_system_health_report
        return jsonify(get_system_health_report())
    except Exception as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500


@app.route("/api/system/health", methods=["GET"])
def api_system_health():
    db_checks = _system_health_db_checks()
    file_checks = _system_health_file_checks()
    tool_checks = _system_health_tool_checks()
    summary = _health_summary(db_checks, file_checks, tool_checks)
    payload = {
        "ok": summary.get("ok"),
        "summary": summary,
        "databases": db_checks,
        "files": file_checks,
        "tools": tool_checks,
        "generated_at": time.time(),
    }
    code = 200 if summary.get("ok") else 503
    return jsonify(payload), code


@app.route("/api/system/selftest", methods=["POST"])
def api_system_selftest():
    payload = request.get_json(silent=True) or {}
    deep = bool(payload.get("deep", False))
    report = run_system_selftest(deep=deep)
    code = 200 if report.get("ok") else 503
    return jsonify(report), code

@app.route("/api/system/full_functional_test", methods=["POST", "GET"])
def api_system_full_functional_test():
    from modules.agent.functional_testbed import run_full_functional_test
    sys_report = run_system_selftest(deep=True)
    func_report = run_full_functional_test()
    combined_ok = sys_report.get("ok") and func_report.get("ok")
    payload = {
        "ok": combined_ok,
        "system_selftest": sys_report,
        "functional_testbed": func_report,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    code = 200 if combined_ok else 503
    return jsonify(payload), code

@app.route("/start")
def start():
    start_ollama()
    return redirect("/")

@app.route("/restart")
def restart():
    restart_ollama()
    return redirect("/")

@app.route("/stop")
def stop():
    stop_ollama()
    return redirect("/")

@app.route("/clear")
def clear():
    chat_manager.save_chat([])
    try:
        from modules.llm import native_engine
        native_engine.reset_live_telemetry()
    except Exception:
        pass
    return redirect("/")


@app.route("/api/chat/append", methods=["POST"])
def api_chat_append():
    data = request.get_json(force=True) or {}
    role = (data.get("role") or "assistant").strip().lower()
    content = (data.get("content") or "").strip()

    if role not in {"user", "assistant", "system"}:
        return _api_bad_request("/api/chat/append", "role must be one of: user, assistant, system", role=role)
    if not content:
        return _api_bad_request("/api/chat/append", "content is required")

    history = chat_manager.load_chat() or []
    history.append({"role": role, "content": content})
    chat_manager.save_chat(history[-200:])
    return jsonify({"ok": True, "count": len(history[-200:])})

@app.route("/clear_cache")
def clear_cache():
    if not cache_module.is_active() or cache_module.cache_instance is None:
        logger.warning("[cache] clear requested while cache module is inactive")
        return redirect("/")
    cache_module.cache_instance.clear()
    return redirect("/")

# =========================================
# MODULSTEUERUNG
# =========================================

@app.route("/module_status")
@app.route("/module_status_view")
def module_status_page():
    return render_template("module_status.html")

@app.route("/module_status_data")
def module_status_data():
    items = []
    for name, status in (MODULE_STATUS or {}).items():
        meta = MODULE_META.get(name, {})
        items.append(
            {
                "name": name,
                "status": status,
                "category": meta.get("category", "Sonstiges"),
                "critical": bool(meta.get("critical", False)),
                "stop_blocked": bool(meta.get("stop_blocked", False)),
                "recommended_stop": bool(meta.get("recommended_stop", False)),
            }
        )

    order = {"Systemkern": 0, "Runtime": 1, "Assistant": 2, "Knowledge": 3, "Automation": 4, "I/O": 5, "Monitoring": 6, "Remote": 7, "Sonstiges": 9}
    items.sort(key=lambda x: (order.get(x.get("category"), 9), x.get("name", "")))
    return jsonify({"ok": True, "modules": items})


def _read_log_tail(log_path: str, limit: int = 300):
    lim = max(1, min(int(limit or 300), 3000))
    if not os.path.exists(log_path):
        return {"ok": False, "error": f"log file not found: {log_path}"}

    lines = deque(maxlen=lim)
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            lines.append(line.rstrip("\n"))

    return {"ok": True, "lines": list(lines)}


def _list_log_files():
    logs_dir = "logs"
    if not os.path.isdir(logs_dir):
        return []

    items = []
    for name in os.listdir(logs_dir):
        if not name.lower().endswith(".log"):
            continue
        full = os.path.join(logs_dir, name)
        if not os.path.isfile(full):
            continue
        try:
            mtime = os.path.getmtime(full)
        except OSError:
            mtime = 0
        items.append({"name": name, "mtime": mtime})

    items.sort(key=lambda x: x["mtime"], reverse=True)
    # system.log (aktive Datei) immer oben
    items.sort(key=lambda x: 0 if x["name"] == "system.log" else 1)
    return items


def _resolve_log_file(file_name: str | None):
    logs_dir = os.path.abspath("logs")
    os.makedirs(logs_dir, exist_ok=True)

    selected = (file_name or "system.log").strip()
    selected = os.path.basename(selected)
    if not selected.lower().endswith(".log"):
        selected += ".log"

    full = os.path.abspath(os.path.join(logs_dir, selected))
    if os.path.commonpath([full, logs_dir]) != logs_dir:
        return None
    return full


@app.route("/logs")
@app.route("/logs_view")
def logs_view_page():
    return render_template("logs.html")


@app.route("/memory")
@app.route("/memory_view")
def memory_view_page():
    return render_template("memory.html")


@app.route("/knowledge")
@app.route("/knowledge_view")
def knowledge_view_page():
    return render_template("knowledge.html")


@app.route("/sandbox")
@app.route("/sandbox_view")
def sandbox_view_page():
    return render_template("sandbox.html")


@app.route("/agents")
@app.route("/agent_factory")
@app.route("/agents_view")
def agents_view_page():
    return render_template("agents.html")


@app.route("/agent")
@app.route("/agent_view")
def agent_view_page():
    return render_template("agent.html")


@app.route("/coder")
@app.route("/coder_view")
def coder_view_page():
    return render_template("coder.html")


@app.route("/jobs")
@app.route("/jobs_view")
def jobs_view_page():
    return render_template("jobs.html")


@app.route("/scheduler")
@app.route("/scheduler_view")
def scheduler_view_page():
    return render_template("scheduler.html")


@app.route("/git")
@app.route("/git_view")
def git_view_page():
    return render_template("git.html")


@app.route("/projects")
@app.route("/projects_view")
def projects_view_page():
    return render_template("projects.html")


@app.route("/operations")
@app.route("/operations_view")
def operations_view_page():
    return render_template("operations.html")


@app.route("/secrets")
@app.route("/secrets_view")
def secrets_view_page():
    return render_template("secrets.html")


@app.route("/integrations")
@app.route("/integrations_view")
def integrations_view_page():
    return render_template("integrations.html")


@app.route("/backups")
@app.route("/backup")
@app.route("/backup_view")
def backup_view_page():
    return render_template("backups.html")


@app.route("/remote")
@app.route("/remote_view")
def remote_view_page():
    return render_template("remote.html")


# =========================================
# DESKTOP IDE WORKSPACE APIS
# =========================================

@app.route("/ide")
@app.route("/ide_view")
def ide_view_page():
    return render_template("ide.html")


@app.route("/api/workspace/tree", methods=["GET"])
def api_workspace_tree():
    root_dir = assistant_root()
    ignored = {".git", "venv", "node_modules", "__pycache__", ".idea", ".vscode"}

    def build_tree(path):
        name = os.path.basename(path)
        rel_path = os.path.relpath(path, root_dir).replace("\\", "/")
        if rel_path == ".":
            rel_path = ""

        if os.path.isdir(path):
            children = []
            try:
                items = sorted(os.listdir(path))
                for item in items:
                    if item in ignored or item.startswith("."):
                        continue
                    child_path = os.path.join(path, item)
                    children.append(build_tree(child_path))
            except Exception:
                pass
            return {
                "name": name if rel_path else "assistant",
                "path": rel_path,
                "type": "directory",
                "children": children,
            }
        else:
            try:
                fsize = os.path.getsize(path)
            except Exception:
                fsize = 0
            return {
                "name": name,
                "path": rel_path,
                "type": "file",
                "size": fsize,
            }

    tree = build_tree(root_dir)
    return jsonify({"ok": True, "tree": tree})


@app.route("/api/workspace/file_content", methods=["GET", "POST"])
def api_workspace_file_content():
    if request.method == "GET":
        rel_path = request.args.get("path", "").strip()
        if not rel_path:
            return jsonify({"ok": False, "error": "path parameter is required"}), 400

        resolved = resolve_target(rel_path, for_write=False)
        if not resolved.get("ok"):
            return jsonify(resolved), 400

        read_res = read_text(resolved["abs_path"])
        return jsonify(read_res)

    elif request.method == "POST":
        data = request.get_json(silent=True) or {}
        rel_path = str(data.get("path", "")).strip()
        content = str(data.get("content", ""))

        if not rel_path:
            return jsonify({"ok": False, "error": "path parameter is required"}), 400

        resolved = resolve_target(rel_path, for_write=True)
        if not resolved.get("ok"):
            return jsonify(resolved), 400

        abs_path = resolved["abs_path"]
        try:
            if os.path.isfile(abs_path):
                bak_path = abs_path + ".bak"
                shutil.copy2(abs_path, bak_path)
            with open(abs_path, "w", encoding="utf-8") as f:
                f.write(content)
            return jsonify({"ok": True, "message": f"Datei {rel_path} gespeichert."})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500



@app.route("/api/remote/tools", methods=["GET"])
def api_remote_tools():
    return _api_result("/api/remote/tools", remote_service.tools_status())


@app.route("/api/remote/local_ssh/status", methods=["GET"])
def api_remote_local_ssh_status():
    return _api_result("/api/remote/local_ssh/status", remote_service.local_ssh_status())


@app.route("/api/remote/local_ssh/setup", methods=["POST"])
def api_remote_local_ssh_setup():
    data = request.get_json(silent=True) or {}
    actor = (data.get("actor") or "remote-ui").strip() or "remote-ui"
    return _api_result("/api/remote/local_ssh/setup", remote_service.local_ssh_setup(actor=actor))


@app.route("/api/remote/profiles", methods=["GET"])
def api_remote_profiles():
    return _api_result("/api/remote/profiles", remote_service.list_profiles())


@app.route("/api/remote/profiles/upsert", methods=["POST"])
def api_remote_profiles_upsert():
    data = request.get_json(force=True) or {}
    profile_type = (data.get("type") or "").strip().lower()
    name = (data.get("name") or "").strip()
    host = (data.get("host") or "").strip()
    username = (data.get("username") or "").strip() or None
    key_path = (data.get("key_path") or "").strip() or None
    profile_id = (data.get("id") or "").strip() or None
    tags = data.get("tags") or []
    if tags is not None and not isinstance(tags, list):
        return _api_bad_request("/api/remote/profiles/upsert", "tags must be a list")
    port = data.get("port")
    if port not in {None, ""}:
        try:
            port = int(port)
        except (TypeError, ValueError):
            return _api_bad_request("/api/remote/profiles/upsert", "port must be an integer", port=data.get("port"))
    else:
        port = None
    res = remote_service.upsert_profile(
        profile_type=profile_type,
        name=name,
        host=host,
        port=port,
        username=username,
        key_path=key_path,
        tags=tags,
        profile_id=profile_id,
    )
    return _api_result("/api/remote/profiles/upsert", res)


@app.route("/api/remote/profiles/delete", methods=["POST"])
def api_remote_profiles_delete():
    data = request.get_json(force=True) or {}
    profile_id = (data.get("id") or "").strip()
    if not profile_id:
        return _api_bad_request("/api/remote/profiles/delete", "id is required")
    res = remote_service.delete_profile(profile_id=profile_id)
    return _api_result("/api/remote/profiles/delete", res)


@app.route("/api/remote/ssh/test", methods=["POST"])
def api_remote_ssh_test():
    data = request.get_json(force=True) or {}
    host = (data.get("host") or "").strip()
    if not host:
        return _api_bad_request("/api/remote/ssh/test", "host is required")
    try:
        port = int(data.get("port") or 22)
    except (TypeError, ValueError):
        return _api_bad_request("/api/remote/ssh/test", "port must be an integer", port=data.get("port"))
    try:
        timeout_s = int(data.get("timeout_s") or 5)
    except (TypeError, ValueError):
        return _api_bad_request("/api/remote/ssh/test", "timeout_s must be an integer", timeout_s=data.get("timeout_s"))
    username = (data.get("username") or "").strip() or None
    key_path = (data.get("key_path") or "").strip() or None
    res = remote_service.ssh_test(
        host=host,
        port=port,
        timeout_s=timeout_s,
        username=username,
        key_path=key_path,
    )
    return _api_result("/api/remote/ssh/test", res)


@app.route("/api/remote/ssh/exec", methods=["POST"])
def api_remote_ssh_exec():
    data = request.get_json(force=True) or {}
    host = (data.get("host") or "").strip()
    command = (data.get("command") or "").strip()
    if not host:
        return _api_bad_request("/api/remote/ssh/exec", "host is required")
    if not command:
        return _api_bad_request("/api/remote/ssh/exec", "command is required")
    try:
        port = int(data.get("port") or 22)
    except (TypeError, ValueError):
        return _api_bad_request("/api/remote/ssh/exec", "port must be an integer", port=data.get("port"))
    try:
        timeout_s = int(data.get("timeout_s") or 12)
    except (TypeError, ValueError):
        return _api_bad_request("/api/remote/ssh/exec", "timeout_s must be an integer", timeout_s=data.get("timeout_s"))
    username = (data.get("username") or "").strip() or None
    key_path = (data.get("key_path") or "").strip() or None
    actor = (data.get("actor") or "ui").strip() or "ui"
    res = remote_service.ssh_exec(
        host=host,
        command=command,
        port=port,
        timeout_s=timeout_s,
        username=username,
        key_path=key_path,
        actor=actor,
    )
    return _api_result("/api/remote/ssh/exec", res)


@app.route("/api/remote/allowlist", methods=["GET"])
def api_remote_allowlist_get():
    return _api_result("/api/remote/allowlist", remote_service.get_allowlist())


@app.route("/api/remote/allowlist", methods=["POST"])
def api_remote_allowlist_set():
    data = request.get_json(force=True) or {}
    enabled = data.get("enabled")
    entries = data.get("entries")
    if entries is not None and not isinstance(entries, list):
        return _api_bad_request("/api/remote/allowlist", "entries must be a list")
    res = remote_service.set_allowlist(enabled=enabled, entries=entries)
    return _api_result("/api/remote/allowlist", res)


@app.route("/api/remote/rdp/launch", methods=["POST"])
def api_remote_rdp_launch():
    data = request.get_json(force=True) or {}
    host = (data.get("host") or "").strip()
    if not host:
        return _api_bad_request("/api/remote/rdp/launch", "host is required")
    try:
        port = int(data.get("port") or 3389)
    except (TypeError, ValueError):
        return _api_bad_request("/api/remote/rdp/launch", "port must be an integer", port=data.get("port"))
    username = (data.get("username") or "").strip() or None
    res = remote_service.rdp_launch(host=host, port=port, username=username)
    return _api_result("/api/remote/rdp/launch", res)


@app.route("/api/remote/audit", methods=["GET"])
def api_remote_audit():
    try:
        limit = int(request.args.get("limit") or 100)
    except (TypeError, ValueError):
        return _api_bad_request("/api/remote/audit", "limit must be an integer", limit=request.args.get("limit"))
    return _api_result("/api/remote/audit", remote_service.list_audit(limit=limit))


@app.route("/logs_files")
def logs_files():
    files = _list_log_files()
    return jsonify({"ok": True, "files": files})


@app.route("/logs_data")
def logs_data():
    try:
        limit = int(request.args.get("limit") or 300)
    except (TypeError, ValueError):
        return _api_bad_request("/logs_data", "limit must be an integer", limit=request.args.get("limit"))

    selected = request.args.get("file")
    log_path = _resolve_log_file(selected)
    if not log_path:
        return _api_bad_request("/logs_data", "invalid log file", file=selected)

    data = _read_log_tail(log_path, limit=limit)
    if not data.get("ok"):
        return jsonify(data), 404
    return jsonify(
        {
            "ok": True,
            "path": log_path,
            "count": len(data["lines"]),
            "lines": data["lines"],
        }
    )

@app.route("/module/<name>/<action>", methods=["POST"])
def control_module_route(name, action):
    meta = MODULE_META.get(name, {})
    if action == "stop" and bool(meta.get("stop_blocked", False)):
        logger.warning("[module-control] stop blocked for critical module | module=%s", name)
        return jsonify({"success": False, "error": f"stop blocked for critical module: {name}"}), 403
    success = control_module(name, action)
    return jsonify({"success": success})

# =========================================
# Backward compat: /scan_filesystem
# =========================================

@app.route("/scan_filesystem", methods=["POST"])
def scan_filesystem():
    # default: platform root with limit 2000
    try:
        started = start_filescan(root_path=_default_scan_root(), limit=2000, with_hash=False)
        if not started.get("ok"):
            logger.warning("[api] scan_filesystem start failed | error=%s", started.get("error"))
            return jsonify({"success": False, "error": started.get("error")}), 400
        return jsonify({"success": True, "started": True})
    except Exception as e:
        logger.error(f"[filescanner] Scan-Fehler: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


# =========================================
# SQLITE MEMORY API
# =========================================

@app.route("/api/memory/set", methods=["POST"])
def api_memory_set():
    data = request.get_json(force=True) or {}
    namespace = (data.get("namespace") or "profile").strip()
    key = (data.get("key") or "").strip()
    value = data.get("value")
    tags = data.get("tags")
    source = (data.get("source") or "manual").strip()

    if not key:
        return _api_bad_request("/api/memory/set", "key is required", namespace=namespace)

    memory_system.remember(namespace=namespace, key=key, value=value, tags=tags, source=source)
    return jsonify({"ok": True})


@app.route("/api/memory/get", methods=["GET"])
def api_memory_get():
    namespace = (request.args.get("namespace") or "profile").strip()
    key = (request.args.get("key") or "").strip()
    if not key:
        return _api_bad_request("/api/memory/get", "key is required", namespace=namespace)

    item = memory_system.recall(namespace=namespace, key=key)
    return jsonify({"ok": True, "item": item})


@app.route("/api/memory/search", methods=["GET"])
def api_memory_search():
    q = (request.args.get("q") or "").strip()
    namespace = (request.args.get("namespace") or "").strip() or None
    try:
        limit = int(request.args.get("limit") or 50)
    except (TypeError, ValueError):
        return _api_bad_request("/api/memory/search", "limit must be an integer", limit=request.args.get("limit"))
    limit = max(1, min(limit, 500))

    if not q:
        # Wenn kein Query, dann einfach list (praktisch fürs UI)
        items = memory_system.list_items(namespace=namespace, limit=min(limit, 500))
        return jsonify({"ok": True, "items": items})

    items = memory_system.search(query=q, namespace=namespace, limit=min(limit, 200))
    return jsonify({"ok": True, "items": items})


@app.route("/api/memory/delete", methods=["POST"])
def api_memory_delete():
    data = request.get_json(force=True) or {}
    namespace = (data.get("namespace") or "profile").strip()
    key = (data.get("key") or "").strip()

    if not key:
        return _api_bad_request("/api/memory/delete", "key is required", namespace=namespace)

    ok = memory_system.forget(namespace=namespace, key=key)
    return jsonify({"ok": True, "deleted": ok})


@app.route("/api/storage/files", methods=["GET"])
def api_storage_files():
    q = (request.args.get("q") or "").strip()
    present_raw = (request.args.get("present") or "").strip().lower()
    try:
        limit = int(request.args.get("limit") or 100)
    except (TypeError, ValueError):
        return _api_bad_request("/api/storage/files", "limit must be an integer", limit=request.args.get("limit"))

    limit = max(1, min(limit, 1000))
    db_path = os.path.join("data", "phoenix.db")

    if not os.path.exists(db_path):
        return jsonify({"ok": False, "error": f"db not found: {db_path}"}), 404

    where = []
    params = []

    if q:
        like = f"%{q}%"
        where.append("(path LIKE ? OR name LIKE ? OR ext LIKE ?)")
        params.extend([like, like, like])

    if present_raw in {"0", "1"}:
        where.append("present = ?")
        params.append(int(present_raw))

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        tables = {
            str(r["name"] or "")
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('storage_file_index', 'scan_file_index');"
            ).fetchall()
        }
        table_name = "storage_file_index" if "storage_file_index" in tables else ("scan_file_index" if "scan_file_index" in tables else "")
        if not table_name:
            return jsonify({"ok": False, "error": "neither storage_file_index nor scan_file_index table found (run filescanner sync first)"}), 404

        sql = f"""
            SELECT path, name, ext, size, mtime, ctime, hash, last_seen, present, missing_since
            FROM {table_name}
            {where_sql}
            ORDER BY COALESCE(last_seen, 0) DESC, path ASC
            LIMIT ?;
        """
        params.append(limit)
        try:
            rows = con.execute(sql, params).fetchall()
        except sqlite3.OperationalError as e:
            if "no such table" in str(e).lower():
                return jsonify({"ok": False, "error": "index table not found (run filescanner sync first)"}), 404
            raise

        items = [dict(r) for r in rows]
        return jsonify({"ok": True, "items": items, "count": len(items)})
    finally:
        con.close()


# =========================================
# CODER API
# =========================================

@app.route("/api/coder/analyze", methods=["POST"])
def api_coder_analyze():
    data = request.get_json(force=True) or {}
    query = data.get("query") or ""
    root_path = data.get("root_path") or "."
    try:
        limit = int(data.get("limit") or 200)
    except (TypeError, ValueError):
        return _api_bad_request("/api/coder/analyze", "limit must be an integer", limit=data.get("limit"))
    limit = max(1, min(limit, 20000))

    result = coder_service.analyze_workspace(query=query, root_path=root_path, limit=limit)
    return _api_result("/api/coder/analyze", result)


@app.route("/api/coder/files", methods=["GET"])
def api_coder_files():
    root_path = (request.args.get("root_path") or ".").strip()
    query = (request.args.get("q") or "").strip()
    suffix = (request.args.get("suffix") or "").strip()
    try:
        limit = int(request.args.get("limit") or 2000)
    except (TypeError, ValueError):
        return _api_bad_request("/api/coder/files", "limit must be an integer", limit=request.args.get("limit"))

    result = coder_service.list_workspace_files(
        root_path=root_path,
        limit=limit,
        query=query,
        suffix=suffix,
    )
    return _api_result("/api/coder/files", result)


@app.route("/api/coder/propose_patch", methods=["POST"])
def api_coder_propose_patch():
    data = request.get_json(force=True) or {}
    file_path = (data.get("file_path") or "").strip()
    find_text = data.get("find_text")
    replace_text = data.get("replace_text")
    expected_count = data.get("expected_count")
    if expected_count is not None:
        try:
            expected_count = int(expected_count)
        except (TypeError, ValueError):
            return _api_bad_request("/api/coder/propose_patch", "expected_count must be an integer", expected_count=data.get("expected_count"))

    if find_text is None or replace_text is None:
        return _api_bad_request("/api/coder/propose_patch", "find_text and replace_text are required")

    result = coder_service.propose_patch(
        file_path=file_path,
        find_text=str(find_text),
        replace_text=str(replace_text),
        expected_count=expected_count,
    )
    return _api_result("/api/coder/propose_patch", result)


@app.route("/api/coder/create_proposal", methods=["POST"])
def api_coder_create_proposal():
    data = request.get_json(force=True) or {}
    file_path = (data.get("file_path") or "").strip()
    find_text = data.get("find_text")
    replace_text = data.get("replace_text")
    expected_count = data.get("expected_count")
    created_by = (data.get("created_by") or "system").strip()
    note = data.get("note") or ""

    if expected_count is not None:
        try:
            expected_count = int(expected_count)
        except (TypeError, ValueError):
            return _api_bad_request("/api/coder/create_proposal", "expected_count must be an integer", expected_count=data.get("expected_count"))

    if find_text is None or replace_text is None:
        return _api_bad_request("/api/coder/create_proposal", "find_text and replace_text are required")

    result = coder_service.create_proposal(
        file_path=file_path,
        find_text=str(find_text),
        replace_text=str(replace_text),
        expected_count=expected_count,
        created_by=created_by,
        note=str(note),
    )
    return _api_result("/api/coder/create_proposal", result)


@app.route("/api/coder/approve_proposal", methods=["POST"])
def api_coder_approve_proposal():
    data = request.get_json(force=True) or {}
    proposal_id = (data.get("proposal_id") or "").strip()
    approval_token = (data.get("approval_token") or "").strip()
    approved_by = (data.get("approved_by") or "user").strip()

    if not proposal_id:
        return _api_bad_request("/api/coder/approve_proposal", "proposal_id is required")

    result = coder_service.approve_proposal(
        proposal_id=proposal_id,
        approval_token=approval_token,
        approved_by=approved_by,
    )
    return _api_result("/api/coder/approve_proposal", result)


@app.route("/api/coder/apply_proposal", methods=["POST"])
def api_coder_apply_proposal():
    data = request.get_json(force=True) or {}
    proposal_id = (data.get("proposal_id") or "").strip()
    applied_by = (data.get("applied_by") or "system").strip()
    verify_root = (data.get("verify_root") or ".").strip()

    if not proposal_id:
        return _api_bad_request("/api/coder/apply_proposal", "proposal_id is required")

    result = coder_service.apply_proposal(
        proposal_id=proposal_id,
        applied_by=applied_by,
        verify_root=verify_root,
    )
    return _api_result("/api/coder/apply_proposal", result)


@app.route("/api/coder/proposal/<proposal_id>", methods=["GET"])
def api_coder_get_proposal(proposal_id):
    result = coder_service.get_proposal(proposal_id=proposal_id)
    code = 200 if result.get("ok") else 404
    return jsonify(result), code


@app.route("/api/coder/proposals", methods=["GET"])
def api_coder_list_proposals():
    status = (request.args.get("status") or "").strip() or None
    try:
        limit = int(request.args.get("limit") or 50)
    except (TypeError, ValueError):
        return _api_bad_request("/api/coder/proposals", "limit must be an integer", limit=request.args.get("limit"))
    result = coder_service.list_proposals(status=status, limit=limit)
    return _api_result("/api/coder/proposals", result)


@app.route("/api/coder/audit", methods=["GET"])
def api_coder_audit():
    proposal_id = (request.args.get("proposal_id") or "").strip() or None
    try:
        limit = int(request.args.get("limit") or 100)
    except (TypeError, ValueError):
        return _api_bad_request("/api/coder/audit", "limit must be an integer", limit=request.args.get("limit"))
    result = coder_service.get_audit_events(proposal_id=proposal_id, limit=limit)
    return _api_result("/api/coder/audit", result)


@app.route("/api/coder/apply_patch", methods=["POST"])
def api_coder_apply_patch():
    data = request.get_json(force=True) or {}
    file_path = (data.get("file_path") or "").strip()
    find_text = data.get("find_text")
    replace_text = data.get("replace_text")
    expected_count = data.get("expected_count")
    if expected_count is not None:
        try:
            expected_count = int(expected_count)
        except (TypeError, ValueError):
            return _api_bad_request("/api/coder/apply_patch", "expected_count must be an integer", expected_count=data.get("expected_count"))

    if find_text is None or replace_text is None:
        return _api_bad_request("/api/coder/apply_patch", "find_text and replace_text are required")

    result = coder_service.apply_patch(
        file_path=file_path,
        find_text=str(find_text),
        replace_text=str(replace_text),
        expected_count=expected_count,
    )
    return _api_result("/api/coder/apply_patch", result)


@app.route("/api/coder/run_checks", methods=["POST"])
def api_coder_run_checks():
    data = request.get_json(force=True) or {}
    root_path = data.get("root_path") or "."
    try:
        limit = int(data.get("limit") or 2000)
    except (TypeError, ValueError):
        return _api_bad_request("/api/coder/run_checks", "limit must be an integer", limit=data.get("limit"))
    limit = max(1, min(limit, 50000))

    result = coder_service.run_checks(root_path=root_path, limit=limit)
    return _api_result("/api/coder/run_checks", result)


_register_runtime_job_handlers()


register_agent_api(
    app,
    agent_service=agent_service,
    get_current_model=get_agent_model,
    ollama_url=OLLAMA_URL,
)

register_knowledge_api(
    app,
    knowledge_service=knowledge_service,
)

register_jobs_api(
    app,
    jobs_service=jobs_service,
)

register_scheduler_api(
    app,
    scheduler_service=scheduler_service,
)

register_notifications_api(
    app,
    notifications_service=notifications_service,
)

register_rules_api(
    app,
    rules_service=rules_service,
)

register_projects_api(
    app,
    projects_service=projects_service,
)

register_observability_api(
    app,
    observability_service=observability_service,
)

register_secrets_api(
    app,
    secrets_service=secrets_service,
)

register_integrations_api(
    app,
    integrations_service=integrations_service,
)

register_gitops_api(
    app,
    gitops_service=gitops_service,
)

register_planner_api(
    app,
    planner_service=planner_service,
)

register_insights_api(
    app,
    insights_service=insights_service,
)

register_llm_api(app)
register_media_api(app)


@app.route("/governance", methods=["GET"])
def governance_view():
    return render_template("governance.html")


@app.route("/hud", methods=["GET"])
def hud_view():
    chat_history = chat_manager.load_chat() or []
    return render_template("hud.html", chat_history=chat_history)


@app.route("/brain", methods=["GET"])
def brain_view():
    return render_template("brain.html")


@app.route("/api/brain/graph", methods=["GET"])
def api_brain_graph():
    """Returns Phoenix's live Memory Brain as an interactive node/edge graph."""
    import sqlite3

    db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "phoenix.db")
    nodes = [
        {
            "id": "core",
            "label": "🔥 Phoenix",
            "group": "core",
            "radius": 24,
            "detail": "Zentrales Phoenix AI Core & Memory Brain (100% lokal).",
            "meta": "Native llama.cpp · Memory Brain",
        }
    ]
    edges = []
    stats = {"facts": 0, "decisions": 0, "multi_layer": 0, "knowledge": 0, "agents": 0}

    hubs = [
        ("hub_facts", "🧠 Fakten & Memory", "facts"),
        ("hub_decisions", "⚖️ Entscheidungen", "decisions"),
        ("hub_layers", "🗂️ Multi-Layer", "multi_layer"),
        ("hub_knowledge", "💻 Coding-Wissen", "knowledge"),
        ("hub_agents", "🤖 Sub-Agenten", "agents"),
    ]
    for hid, hlabel, hgroup in hubs:
        nodes.append({"id": hid, "label": hlabel, "group": hgroup, "radius": 15, "detail": hlabel, "meta": "Kategorie"})
        edges.append({"source": "core", "target": hid})

    # Built-in Sub-Agents
    builtin_agents = [
        ("agent_researcher", "researcher", "Read-only Codebase & Knowledge Recherche-Sub-Agent."),
        ("agent_coder", "coder", "Autonomer Coding- & Patch-Sub-Agent (Sandbox + Tests)."),
        ("agent_reviewer", "reviewer", "Code-Review & Verifikations-Sub-Agent."),
    ]
    for aid, alabel, adetail in builtin_agents:
        nodes.append({"id": aid, "label": alabel, "group": "agents", "radius": 9, "detail": adetail, "meta": "Built-in Sub-Agent"})
        edges.append({"source": "hub_agents", "target": aid})
        stats["agents"] += 1

    if os.path.isfile(db_path):
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
            cur = conn.cursor()

            # 1. memory_items (facts + memory-brain decisions)
            for row in cur.execute("SELECT id, namespace, key, value, source, updated_at FROM memory_items ORDER BY updated_at DESC LIMIT 80"):
                rid, ns, key, val, src, ts = row
                ns_low = str(ns or "memory").strip().lower()
                is_dec = ns_low == "decisions"
                nid = f"fact_{rid}"
                short_lbl = str(key or val or "Fakt")[:32]
                nodes.append({
                    "id": nid,
                    "label": short_lbl,
                    "group": "decisions" if is_dec else "facts",
                    "radius": 8,
                    "detail": str(val or ""),
                    "meta": f"{ns or 'memory'} · {src or 'system'} · {str(ts or '')[:16]}",
                })
                edges.append({"source": "hub_decisions" if is_dec else "hub_facts", "target": nid})
                if is_dec:
                    stats["decisions"] += 1
                else:
                    stats["facts"] += 1

            # 2. decisions
            for row in cur.execute("SELECT record_id, source_agent, topic, problem, chosen_option, phase, outcome_status, created_at FROM decisions ORDER BY created_at DESC LIMIT 80"):
                rid, src_ag, topic, prob, opt, phase, status, ts = row
                nid = f"dec_{rid}"
                status_line = f"{phase or 'logged'}" + (f" ({status})" if status else "")
                nodes.append({
                    "id": nid,
                    "label": str(topic or f"Decision #{rid}")[:32],
                    "group": "decisions",
                    "radius": 7.5,
                    "detail": f"Problem: {prob or '-'}\nGewählt: {opt or '-'}\nStatus: {status_line}",
                    "meta": f"{src_ag or 'agent'} · {str(ts or '')[:16]}",
                })
                edges.append({"source": "hub_decisions", "target": nid})
                stats["decisions"] += 1

            # 3. multi_layer_memory
            for row in cur.execute("SELECT memory_id, layer, key, content, updated_at FROM multi_layer_memory ORDER BY updated_at DESC LIMIT 40"):
                mid, layer, key, content, ts = row
                nid = f"mlm_{mid}"
                nodes.append({
                    "id": nid,
                    "label": f"{layer}: {str(key or '')[:22]}",
                    "group": "multi_layer",
                    "radius": 8,
                    "detail": str(content or ""),
                    "meta": f"Layer: {layer} · {str(ts or '')[:16]}",
                })
                edges.append({"source": "hub_layers", "target": nid})
                stats["multi_layer"] += 1

            # 4. programming_knowledge (grouped by topic so 398 items stay clean & fast!)
            total_pk = cur.execute("SELECT COUNT(*) FROM programming_knowledge").fetchone()[0]
            stats["knowledge"] = int(total_pk or 0)
            topic_hubs = {}
            for row in cur.execute("SELECT id, topic, title, content, trust_score, language FROM programming_knowledge ORDER BY trust_score DESC, id DESC LIMIT 120"):
                kid, topic, title, content, trust, lang = row
                tkey = str(topic or lang or "general").strip().lower()[:24] or "general"
                thid = f"ktopic_{tkey}"
                if thid not in topic_hubs:
                    topic_hubs[thid] = True
                    nodes.append({
                        "id": thid,
                        "label": tkey,
                        "group": "knowledge",
                        "radius": 10,
                        "detail": f"Wissens-Cluster: {tkey}",
                        "meta": "Topic-Cluster",
                    })
                    edges.append({"source": "hub_knowledge", "target": thid})
                nid = f"know_{kid}"
                nodes.append({
                    "id": nid,
                    "label": str(title or tkey)[:30],
                    "group": "knowledge",
                    "radius": 5.5,
                    "detail": str(content or "")[:600],
                    "meta": f"Topic: {tkey} · Trust: {trust if trust is not None else '-'}",
                })
                edges.append({"source": thid, "target": nid})

            conn.close()
        except Exception as exc:
            logger.warning("[brain_graph] SQLite read failed: %s", exc)

    return jsonify({"ok": True, "nodes": nodes, "edges": edges, "stats": stats})


@app.route("/api/persona", methods=["GET"])
def api_persona_get():
    from modules.persona.persona_manager import get_persona_state
    return jsonify(get_persona_state())


@app.route("/api/persona/update", methods=["POST"])
def api_persona_update():
    from modules.persona.persona_manager import update_persona_file
    data = request.get_json(force=True) or {}
    return jsonify(update_persona_file(data.get("target", ""), data.get("content", "")))


@app.route("/api/persona/start_onboarding", methods=["POST"])
def api_persona_start_onboarding():
    from modules.persona.persona_manager import start_onboarding
    data = request.get_json(silent=True) or {}
    res = start_onboarding()
    if data.get("clear_chat", True):
        chat_manager.save_chat([])
        try:
            from modules.llm import native_engine
            native_engine.reset_live_telemetry()
        except Exception:
            pass
    return jsonify(res)


@app.route("/api/persona/complete_onboarding", methods=["POST"])
def api_persona_complete_onboarding():
    from modules.persona.persona_manager import complete_onboarding
    return jsonify(complete_onboarding())


# Optional local-only private modules (gitignored)
try:
    from modules.characters.api import register_routes as _register_characters_routes
    _register_characters_routes(app)
except ImportError:
    pass


def _ensure_single_phoenix_instance(host: str = "127.0.0.1", port: int = 5000) -> None:
    """Prevents duplicate Phoenix server instances on Windows/Linux by replacing any old PID and verifying port availability."""
    import atexit
    import socket
    import subprocess

    pid_file = os.path.join(assistant_root(), "data", "phoenix_server.pid")
    os.makedirs(os.path.dirname(pid_file), exist_ok=True)
    current_pid = os.getpid()

    # 1. Stop previous recorded Phoenix instance if still running
    if os.path.isfile(pid_file):
        try:
            with open(pid_file, "r", encoding="utf-8") as f:
                old_pid = int(f.read().strip())
            if old_pid and old_pid != current_pid:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/PID", str(old_pid), "/T", "/F"],
                        capture_output=True,
                        creationflags=0x08000000,
                    )
                else:
                    try:
                        os.kill(old_pid, 15)
                    except OSError:
                        pass
                time.sleep(0.6)
        except Exception:
            pass

    # 2. Verify port is actually free (Windows SO_REUSEADDR otherwise allows silent double-bind)
    def _is_port_in_use() -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, port)) == 0

    for _ in range(10):
        if not _is_port_in_use():
            break
        time.sleep(0.3)

    if _is_port_in_use():
        msg = (
            f"[Phoenix] FEHLER: Port {port} ist bereits von einem anderen Prozess belegt! "
            "Start abgebrochen, um eine doppelte Server-Instanz zu verhindern."
        )
        print(msg, file=sys.stderr)
        logger.error(msg)
        sys.exit(1)

    # 3. Record current PID and clean up on exit
    try:
        with open(pid_file, "w", encoding="utf-8") as f:
            f.write(str(current_pid))
    except Exception:
        pass

    def _cleanup_pid_file():
        try:
            if os.path.isfile(pid_file):
                with open(pid_file, "r", encoding="utf-8") as f:
                    if f.read().strip() == str(current_pid):
                        os.remove(pid_file)
        except Exception:
            pass

    atexit.register(_cleanup_pid_file)


if __name__ == "__main__":
    _boot_log("Alle Routen geladen – prüfe Port 5000 & alte Instanzen...")
    _ensure_single_phoenix_instance(host="127.0.0.1", port=5000)
    try:
        import socket as _sock
        _s = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
        _s.connect(("8.8.8.8", 80))
        _lan_ip = _s.getsockname()[0]
        _s.close()
    except Exception:
        _lan_ip = "127.0.0.1"
    _boot_log(f"BEREIT! Lokal: http://127.0.0.1:5000 | Handy/WLAN: http://{_lan_ip}:5000")
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=False)
