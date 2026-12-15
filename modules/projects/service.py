import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from modules.gitops import service as gitops_service
from modules.integrations import service as integrations_service
from modules.scheduler import service as scheduler_service
from modules.secrets import service as secrets_service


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


def _as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


def init_db() -> None:
    os.makedirs(os.path.join(_assistant_root(), "data"), exist_ok=True)
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                project_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                root_path TEXT NOT NULL,
                verify_root TEXT,
                preferred_language TEXT,
                model_strategy TEXT,
                scheduler_enabled INTEGER NOT NULL DEFAULT 0,
                integrations TEXT NOT NULL DEFAULT '{}',
                payload TEXT NOT NULL DEFAULT '{}',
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
        count = int((con.execute("SELECT COUNT(*) FROM projects;").fetchone() or [0])[0] or 0)
        return {"ok": True, "rows": count}
    finally:
        con.close()


def create_project(*, name: str, root_path: str, verify_root: str = "", preferred_language: str = "", model_strategy: str = "", scheduler_enabled: bool = False, integrations: Optional[Dict[str, Any]] = None, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    init_db()
    project_id = str(uuid.uuid4())
    now = _utc_now()
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            INSERT INTO projects(project_id, name, root_path, verify_root, preferred_language, model_strategy, scheduler_enabled, integrations, payload, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (project_id, str(name or "").strip(), str(root_path or "").strip(), str(verify_root or "").strip(), str(preferred_language or "").strip(), str(model_strategy or "").strip(), 1 if scheduler_enabled else 0, _json_text(integrations or {}, "{}"), _json_text(payload or {}, "{}"), now, now),
        )
        con.commit()
    finally:
        con.close()
    return get_project(project_id)


def update_project(
    project_id: str,
    *,
    name: str,
    root_path: str,
    verify_root: str = "",
    preferred_language: str = "",
    model_strategy: str = "",
    scheduler_enabled: bool = False,
    integrations: Optional[Dict[str, Any]] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    init_db()
    pid = str(project_id or "").strip()
    if not pid:
        return {"ok": False, "error": "project_id is required"}
    current = get_project(pid)
    if not current.get("ok"):
        return current
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute(
            """
            UPDATE projects
            SET name = ?, root_path = ?, verify_root = ?, preferred_language = ?, model_strategy = ?,
                scheduler_enabled = ?, integrations = ?, payload = ?, updated_at = ?
            WHERE project_id = ?;
            """,
            (
                str(name or "").strip(),
                str(root_path or "").strip(),
                str(verify_root or "").strip(),
                str(preferred_language or "").strip(),
                str(model_strategy or "").strip(),
                1 if scheduler_enabled else 0,
                _json_text(integrations or {}, "{}"),
                _json_text(payload or {}, "{}"),
                _utc_now(),
                pid,
            ),
        )
        con.commit()
        if not (cur.rowcount or 0):
            return {"ok": False, "error": "project not found"}
    finally:
        con.close()
    return get_project(pid)


def get_project(project_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM projects WHERE project_id = ? LIMIT 1;", (str(project_id or "").strip(),)).fetchone()
        if not row:
            return {"ok": False, "error": "project not found"}
        item = dict(row)
        for key in ("integrations", "payload"):
            try:
                item[key] = json.loads(item.get(key) or "{}")
            except Exception:
                item[key] = {}
        item["scheduler_enabled"] = bool(item.get("scheduler_enabled"))
        return {"ok": True, "project": item}
    finally:
        con.close()


def list_projects(limit: int = 100) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 100), 500))
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM projects ORDER BY created_at DESC LIMIT ?;", (lim,)).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            for key in ("integrations", "payload"):
                try:
                    item[key] = json.loads(item.get(key) or "{}")
                except Exception:
                    item[key] = {}
            item["scheduler_enabled"] = bool(item.get("scheduler_enabled"))
            items.append(item)
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def project_context(project_id: str) -> Dict[str, Any]:
    item_res = get_project(project_id)
    if not item_res.get("ok"):
        return item_res
    project = dict(item_res.get("project") or {})
    root_path = str(project.get("root_path") or "").strip()
    schedules = []
    try:
        all_schedules = scheduler_service.list_schedules(limit=200).get("items") or []
        schedules = [s for s in all_schedules if str((s.get("payload") or {}).get("project_id") or "").strip() == str(project.get("project_id") or "").strip()]
    except Exception:
        schedules = []
    integrations_cfg = project.get("integrations") if isinstance(project.get("integrations"), dict) else {}
    integration_ids = _as_list(integrations_cfg.get("integration_ids"))
    secret_ids = _as_list(integrations_cfg.get("secret_ids"))
    integration_items = []
    secret_items = []
    try:
        all_integrations = integrations_service.list_integrations(limit=200).get("items") or []
        if integration_ids:
            integration_items = [item for item in all_integrations if str(item.get("integration_id") or "") in integration_ids]
        else:
            integration_items = []
    except Exception:
        integration_items = []
    try:
        all_secrets = secrets_service.list_secret_refs(limit=200).get("items") or []
        if secret_ids:
            secret_items = [item for item in all_secrets if str(item.get("secret_id") or "") in secret_ids]
        else:
            secret_items = []
    except Exception:
        secret_items = []
    git_health = gitops_service.health(root_path)
    git_status = gitops_service.status(root_path) if git_health.get("inside_work_tree") else {"ok": False, "error": "path is not a git repository", "root_path": root_path}
    return {
        "ok": True,
        "project": project,
        "git": {
            "health": git_health,
            "status": git_status,
        },
        "schedules": schedules,
        "schedule_count": len(schedules),
        "bindings": {
            "integration_ids": integration_ids,
            "secret_ids": secret_ids,
            "integrations": integration_items,
            "secrets": secret_items,
            "integration_count": len(integration_items),
            "secret_count": len(secret_items),
        },
    }


def schedule_templates(project_id: str) -> Dict[str, Any]:
    ctx = project_context(project_id)
    if not ctx.get("ok"):
        return ctx
    project = dict(ctx.get("project") or {})
    templates = [
        {
            "template_id": "observability_report",
            "name": "Observability Report",
            "cron_or_interval": "interval:300",
            "job_type": "observability_report",
            "module": "observability",
            "priority": 55,
            "payload": {
                "project_id": project.get("project_id"),
                "project_name": project.get("name"),
                "root_path": project.get("root_path"),
                "verify_root": project.get("verify_root"),
                "kind": "project_observability",
            },
        },
        {
            "template_id": "rules_evaluate",
            "name": "Rules Evaluate",
            "cron_or_interval": "interval:600",
            "job_type": "rules_evaluate",
            "module": "rules",
            "priority": 50,
            "payload": {
                "project_id": project.get("project_id"),
                "project_name": project.get("name"),
                "limit": 100,
            },
        },
        {
            "template_id": "filescan_modules",
            "name": "Filescan Verify Root",
            "cron_or_interval": "interval:1800",
            "job_type": "filescan_run",
            "module": "filescanner",
            "priority": 60,
            "payload": {
                "project_id": project.get("project_id"),
                "project_name": project.get("name"),
                "root_path": project.get("root_path"),
                "scan_root": project.get("verify_root") or project.get("root_path"),
                "limit": 500,
                "with_hash": False,
            },
        },
    ]
    return {"ok": True, "project": project, "items": templates, "count": len(templates)}


def create_project_schedule(
    *,
    project_id: str,
    name: str,
    cron_or_interval: str,
    job_type: str,
    module: str,
    priority: int = 50,
    max_retries: int = 0,
    enabled: bool = True,
    payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    ctx = project_context(project_id)
    if not ctx.get("ok"):
        return ctx
    project = dict(ctx.get("project") or {})
    merged_payload = dict(payload or {})
    merged_payload.setdefault("project_id", project.get("project_id"))
    merged_payload.setdefault("project_name", project.get("name"))
    merged_payload.setdefault("root_path", project.get("root_path"))
    if project.get("verify_root"):
        merged_payload.setdefault("verify_root", project.get("verify_root"))
    return scheduler_service.create_schedule(
        name=str(name or "").strip() or f"{project.get('name')} - {job_type}",
        cron_or_interval=str(cron_or_interval or "").strip(),
        job_type=str(job_type or "").strip(),
        module=str(module or "").strip(),
        priority=int(priority or 50),
        max_retries=int(max_retries or 0),
        enabled=bool(enabled),
        payload=merged_payload,
    )
