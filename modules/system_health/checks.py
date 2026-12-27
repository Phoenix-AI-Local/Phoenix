"""System Health Checks & Selftest Runner extracted from app.py."""

from __future__ import annotations

import importlib
import os
import shutil
import sqlite3
import subprocess
import time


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


def system_health_db_checks() -> list[dict]:
    phoenix_db = os.path.join("data", "phoenix.db")
    filescanner_db = os.path.join("data", "filescanner", "filescanner.db")

    return [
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


def system_health_file_checks() -> list[dict]:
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
    return out


def _tool_version(path_or_name: str, tool_name: str = "", custom_candidates: list[list[str]] | None = None) -> str:
    if custom_candidates:
        candidates = [[path_or_name, *cmd] for cmd in custom_candidates]
    elif tool_name == "go":
        candidates = [[path_or_name, "version"]]
    elif tool_name == "luac":
        candidates = [[path_or_name, "-v"]]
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


def system_health_tool_checks() -> list[dict]:
    tools = [
        {"name": "python", "bins": ["python"], "required": True},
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


def health_summary(db_checks: list[dict], file_checks: list[dict], tool_checks: list[dict]) -> dict:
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


def _selftest_module_lifecycle(module_name: str, *, logger) -> dict:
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
        mod.stop()
        if bool(mod.is_active()):
            return {
                "name": f"module_lifecycle:{module_name}",
                "ok": False,
                "severity": "error",
                "detail": "stop() executed but is_active() is still True",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

        mod.start()
        if not bool(mod.is_active()):
            return {
                "name": f"module_lifecycle:{module_name}",
                "ok": False,
                "severity": "error",
                "detail": "start() executed but is_active() is False",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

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


def run_system_selftest(
    *,
    app,
    module_meta: dict,
    module_route_guards: list,
    module_active_state,
    logger,
    deep: bool = False,
) -> dict:
    started = time.time()
    results = []

    db_checks = system_health_db_checks()
    file_checks = system_health_file_checks()
    tool_checks = system_health_tool_checks()
    health = health_summary(db_checks, file_checks, tool_checks)
    _selftest_add_case(
        results,
        name="health_snapshot",
        ok=bool(health.get("ok")),
        severity="ok" if health.get("ok") else "error",
        detail=f"errors={health.get('errors_count')} warnings={health.get('warnings_count')} checks={health.get('checks_count')}",
    )

    lifecycle_modules = ["stats", "cache", "websearch"]
    for mod_name in lifecycle_modules:
        meta = module_meta.get(mod_name, {})
        if bool(meta.get("critical", False)):
            _selftest_add_case(
                results,
                name=f"module_lifecycle:{mod_name}",
                ok=True,
                severity="warning",
                detail="skipped (critical module)",
            )
            continue
        results.append(_selftest_module_lifecycle(mod_name, logger=logger))

    missing_guards = []
    for name, meta in module_meta.items():
        if bool(meta.get("critical", False)):
            continue
        if name in {"system_health", "websearch"}:
            continue
        covered = any(m == name for _, m in module_route_guards)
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

        def _run_http_case(client, *, case_name: str, method: str, path: str, expected_codes: list[int]):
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
            _run_http_case(client, case_name="api_smoke:module_status_data", method="GET", path="/module_status_data", expected_codes=[200])
            _run_http_case(client, case_name="api_smoke:system_health", method="GET", path="/api/system/health", expected_codes=[200, 503])
            _run_http_case(client, case_name="api_smoke:filescan_status", method="GET", path="/api/filescan/status", expected_codes=[200] if module_active_state("memory") else [503])
            _run_http_case(client, case_name="api_smoke:knowledge_languages", method="GET", path="/api/knowledge/programming/sandbox/supported_languages", expected_codes=[200] if module_active_state("knowledge") else [503])
            _run_http_case(client, case_name="api_smoke:agent_tasks", method="GET", path="/api/agent/tasks?limit=1", expected_codes=[200] if module_active_state("agent") else [503])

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
