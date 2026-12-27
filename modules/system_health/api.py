"""Flask API routes for System Health, Selftest, Module Control, Logs & Storage Index."""

from __future__ import annotations

import os
import sqlite3
import time
from collections import deque
from flask import jsonify, redirect, request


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


def register_system_health_api(
    app,
    *,
    api_bad_request,
    get_system_stats,
    system_health_db_checks,
    system_health_file_checks,
    system_health_tool_checks,
    health_summary,
    run_system_selftest,
    cache_module,
    logger,
    module_status,
    module_meta,
    control_module,
    start_filescan,
    default_scan_root,
):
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
        db_checks = system_health_db_checks()
        file_checks = system_health_file_checks()
        tool_checks = system_health_tool_checks()
        summary = health_summary(db_checks, file_checks, tool_checks)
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

    @app.route("/clear_cache")
    def clear_cache():
        if not cache_module.is_active() or cache_module.cache_instance is None:
            logger.warning("[cache] clear requested while cache module is inactive")
            return redirect("/")
        cache_module.cache_instance.clear()
        return redirect("/")

    @app.route("/module_status_data")
    def module_status_data():
        items = []
        for name, status in (module_status or {}).items():
            meta = module_meta.get(name, {})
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

    @app.route("/logs_files")
    def logs_files():
        files = _list_log_files()
        return jsonify({"ok": True, "files": files})

    @app.route("/logs_data")
    def logs_data():
        try:
            limit = int(request.args.get("limit") or 300)
        except (TypeError, ValueError):
            return api_bad_request("/logs_data", "limit must be an integer", limit=request.args.get("limit"))

        selected = request.args.get("file")
        log_path = _resolve_log_file(selected)
        if not log_path:
            return api_bad_request("/logs_data", "invalid log file", file=selected)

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
        meta = module_meta.get(name, {})
        if action == "stop" and bool(meta.get("stop_blocked", False)):
            logger.warning("[module-control] stop blocked for critical module | module=%s", name)
            return jsonify({"success": False, "error": f"stop blocked for critical module: {name}"}), 403
        success = control_module(name, action)
        return jsonify({"success": success})

    @app.route("/scan_filesystem", methods=["POST"])
    def scan_filesystem():
        try:
            started = start_filescan(root_path=default_scan_root(), limit=2000, with_hash=False)
            if not started.get("ok"):
                logger.warning("[api] scan_filesystem start failed | error=%s", started.get("error"))
                return jsonify({"success": False, "error": started.get("error")}), 400
            return jsonify({"success": True, "started": True})
        except Exception as e:
            logger.error(f"[filescanner] Scan-Fehler: {e}", exc_info=True)
            return jsonify({"success": False, "error": str(e)}), 500

    @app.route("/api/storage/files", methods=["GET"])
    def api_storage_files():
        q = (request.args.get("q") or "").strip()
        present_raw = (request.args.get("present") or "").strip().lower()
        try:
            limit = int(request.args.get("limit") or 100)
        except (TypeError, ValueError):
            return api_bad_request("/api/storage/files", "limit must be an integer", limit=request.args.get("limit"))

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
