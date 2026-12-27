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
from modules.core.core_bootstrap import start_all_modules, control_module
from modules.logger import logger
from modules.core.module_registry import MODULE_STATUS
from modules.agent.intent_classifier import classify_user_intent
from modules.memory import memory_system
from modules.coder import service as coder_service
from modules.coder.api import register_coder_api
from modules.filescanner.api import register_filescan_api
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
from modules.gamedev.api import register_gamedev_api
from modules.remote.api import register_remote_api
from modules.system_health.api import register_system_health_api
from modules.system_health.checks import (
    system_health_db_checks as _system_health_db_checks,
    system_health_file_checks as _system_health_file_checks,
    system_health_tool_checks as _system_health_tool_checks,
    health_summary as _health_summary,
    run_system_selftest as _run_system_selftest_impl,
)
from modules.core.pages import register_core_pages
from modules.memory.api import register_memory_api
from modules.persona.api import register_persona_api
from modules.chat.api import register_chat_api

MODULE_META = {
    "core": {"category": "Systemkern", "critical": True, "stop_blocked": True, "recommended_stop": False},
    "logger": {"category": "Systemkern", "critical": True, "stop_blocked": True, "recommended_stop": False},
    "storage": {"category": "Systemkern", "critical": True, "stop_blocked": True, "recommended_stop": False},
    "memory": {"category": "Systemkern", "critical": False, "stop_blocked": False, "recommended_stop": True},
    "cache": {"category": "Systemkern", "critical": False, "stop_blocked": False, "recommended_stop": False},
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
_TAILSCALE_IPV4_NET = ipaddress.ip_network("100.64.0.0/10")
_EXTRA_ALLOWED_HOSTS = {
    h.strip().lower()
    for h in os.getenv("PHOENIX_ALLOWED_HOSTS", "").split(",")
    if h.strip()
}


def _is_allowed_host(host_only: str) -> bool:
    if not host_only:
        return False
    if host_only in _ALLOWED_LOCAL_HOSTS or host_only in _EXTRA_ALLOWED_HOSTS:
        return True
    if host_only.endswith(".ts.net"):
        return True
    try:
        ip = ipaddress.ip_address(host_only.strip("[]"))
        if ip.is_private or ip.is_loopback:
            return True
        if isinstance(ip, ipaddress.IPv4Address) and ip in _TAILSCALE_IPV4_NET:
            return True
        return False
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

# Chat & memory helpers moved to modules/chat/api.py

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


def run_system_selftest(deep: bool = False) -> dict:
    return _run_system_selftest_impl(
        app=app,
        module_meta=MODULE_META,
        module_route_guards=MODULE_ROUTE_GUARDS,
        module_active_state=_module_active_state,
        logger=logger,
        deep=deep,
    )

# =========================================
# ROUTES
# =========================================

# Main chat routes (/, /set_model, /chat, /clear, /api/chat/append) moved to modules/chat/api.py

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
register_gamedev_api(app)
register_remote_api(app, _api_result, _api_bad_request)
register_coder_api(app, _api_result, _api_bad_request)
register_filescan_api(
    app,
    api_result=_api_result,
    api_bad_request=_api_bad_request,
    jobs_service=jobs_service,
    default_scan_root=_default_scan_root,
    list_scan_roots=_list_scan_roots,
    start_filescan=start_filescan,
    stop_filescan=stop_filescan,
    filescan_lock=_filescan_lock,
    filescan_state=_filescan_state,
)
register_core_pages(app, chat_manager=chat_manager)
register_system_health_api(
    app,
    api_bad_request=_api_bad_request,
    get_system_stats=get_system_stats,
    system_health_db_checks=_system_health_db_checks,
    system_health_file_checks=_system_health_file_checks,
    system_health_tool_checks=_system_health_tool_checks,
    health_summary=_health_summary,
    run_system_selftest=run_system_selftest,
    cache_module=cache_module,
    logger=logger,
    module_status=MODULE_STATUS,
    module_meta=MODULE_META,
    control_module=control_module,
    start_filescan=start_filescan,
    default_scan_root=_default_scan_root,
)
register_memory_api(
    app,
    api_bad_request=_api_bad_request,
    memory_system=memory_system,
    assistant_root=assistant_root,
    logger=logger,
)

def _get_current_model() -> str:
    return current_model


def _set_current_model(model_name: str) -> None:
    global current_model, _cached_models
    current_model = str(model_name).strip()
    if _cached_models and current_model not in _cached_models:
        _cached_models.insert(0, current_model)


register_persona_api(app, chat_manager=chat_manager)
register_chat_api(
    app,
    api_bad_request=_api_bad_request,
    chat_manager=chat_manager,
    memory_system=memory_system,
    coder_service=coder_service,
    assistant_root=assistant_root,
    resolve_target=resolve_target,
    read_text=read_text,
    logger=logger,
    allowed_memory_namespaces=ALLOWED_MEMORY_NAMESPACES,
    get_available_models=get_available_models,
    get_current_model=_get_current_model,
    set_current_model=_set_current_model,
    run_system_selftest=run_system_selftest,
    start_filescan=start_filescan,
    filescan_lock=_filescan_lock,
    filescan_state=_filescan_state,
)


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
