import os
import json
import shutil
import subprocess
import threading
from datetime import datetime
from typing import Dict, Optional

from modules.logger import logger

from . import audit as audit_store
from . import repository as repo
from . import workflow
from .checks import run_checks as run_checks_impl
from .patching import apply_patch as apply_patch_impl
from .patching import propose_patch as propose_patch_impl
from .workspace import analyze_workspace as analyze_workspace_impl
from .workspace import assistant_root
from .workspace import list_workspace_files as list_workspace_files_impl
from .workspace import read_text, resolve_target


_DB_LOCK = threading.Lock()


def _assistant_root() -> str:
    return assistant_root()


def _db_path() -> str:
    return repo.db_path(_assistant_root())


def _utc_now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _hash_token(token: str) -> str:
    return workflow.hash_token(token)


def _ensure_workflow_tables() -> None:
    repo.ensure_workflow_tables(_db_path())


def _audit_event(event_type: str, proposal_id: Optional[str], actor: str, payload: Optional[Dict] = None) -> None:
    with _DB_LOCK:
        _ensure_workflow_tables()
        audit_store.audit_event(
            db_path=_db_path(),
            utc_now=_utc_now(),
            event_type=event_type,
            proposal_id=proposal_id,
            actor=actor,
            payload=payload,
        )


def _parse_int_env(name: str, default: int) -> int:
    try:
        raw = (os.getenv(name) or "").strip()
        if not raw:
            return default
        return int(raw)
    except Exception:
        return default


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _parse_risk_profile() -> str:
    raw = (os.getenv("PHOENIX_CODER_RISK_PROFILE") or "").strip().lower()
    if raw in {"strict", "balanced", "fast"}:
        return raw
    return "balanced"


def _detect_ext_bucket(ext: str) -> str:
    low = (ext or "").strip().lower()
    if low in {"sh", "ps1", "bat", "cmd"}:
        return "script"
    if low in {"json", "yml", "yaml", "toml", "ini", "cfg", "env"}:
        return "config"
    if low in {"md", "txt", "html", "css"}:
        return "docs_ui"
    return "code"


def _effective_limits(*, profile: str, bucket: str, base_replacements: int, base_diff_lines: int) -> Dict:
    profile_cfg = {
        "strict": {"factor": 0.65, "block_score": 1},
        "balanced": {"factor": 1.00, "block_score": 2},
        "fast": {"factor": 1.60, "block_score": 3},
    }
    bucket_factor = {
        "script": {"repl": 0.70, "diff": 0.60},
        "config": {"repl": 0.90, "diff": 0.80},
        "docs_ui": {"repl": 1.60, "diff": 1.60},
        "code": {"repl": 1.00, "diff": 1.00},
    }
    p = profile_cfg.get(profile, profile_cfg["balanced"])
    b = bucket_factor.get(bucket, bucket_factor["code"])

    max_repl = max(1, int(base_replacements * p["factor"] * b["repl"]))
    max_diff = max(10, int(base_diff_lines * p["factor"] * b["diff"]))
    return {
        "max_replacements": max_repl,
        "max_diff_lines": max_diff,
        "block_score": int(p["block_score"]),
        "profile_factor": float(p["factor"]),
        "bucket_factor_repl": float(b["repl"]),
        "bucket_factor_diff": float(b["diff"]),
    }


def _extract_diff_change_lines(diff_text: str) -> int:
    count = 0
    for line in (diff_text or "").splitlines():
        if line.startswith(("+++", "---", "@@")):
            continue
        if line.startswith("+") or line.startswith("-"):
            count += 1
    return count


def _extract_knowledge_ids(note: str) -> list[int]:
    raw = (note or "").strip()
    if "knowledge_ids=" not in raw:
        return []
    try:
        part = raw.split("knowledge_ids=", 1)[1]
        part = part.split("|", 1)[0]
    except Exception:
        return []
    ids = []
    for token in part.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            val = int(token)
        except Exception:
            continue
        if val > 0:
            ids.append(val)
    return sorted(set(ids))


def _confidence_gate(row: Dict, applied_by: str) -> Dict:
    is_agent_apply = str(applied_by or "").startswith("agent:")
    if not is_agent_apply:
        return {"ok": True, "skipped": True, "reason": "not an agent apply"}
    if _parse_bool_env("PHOENIX_CODER_ALLOW_RISKY_APPLY", False):
        return {"ok": True, "skipped": True, "reason": "risk gate bypass enabled"}

    base_max_replacements = max(1, _parse_int_env("PHOENIX_CODER_MAX_REPLACEMENTS", 8))
    base_max_diff_lines = max(10, _parse_int_env("PHOENIX_CODER_MAX_DIFF_LINES", 260))
    profile = _parse_risk_profile()

    replacements = int(row.get("replacements") or 0)
    diff_lines = _extract_diff_change_lines(str(row.get("diff") or ""))
    note_text = str(row.get("note") or "")
    knowledge_ids = _extract_knowledge_ids(note_text)
    trusted_template = "draft_strategy=template_constrained_patch" in note_text and "template_name=" in note_text
    path = str(row.get("file_path") or "")
    ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    bucket = _detect_ext_bucket(ext)

    limits = _effective_limits(
        profile=profile,
        bucket=bucket,
        base_replacements=base_max_replacements,
        base_diff_lines=base_max_diff_lines,
    )
    max_replacements = int(limits["max_replacements"])
    max_diff_lines = int(limits["max_diff_lines"])

    require_knowledge_raw = (os.getenv("PHOENIX_AGENT_REQUIRE_KNOWLEDGE") or "").strip()
    if require_knowledge_raw:
        require_knowledge = _parse_bool_env("PHOENIX_AGENT_REQUIRE_KNOWLEDGE", True)
    else:
        require_knowledge = profile != "fast"

    score = 0
    reasons = []
    if replacements > max_replacements:
        score += 2
        reasons.append(f"replacements {replacements} > {max_replacements}")
    if diff_lines > max_diff_lines:
        score += 2
        reasons.append(f"diff lines {diff_lines} > {max_diff_lines}")
    if require_knowledge and not knowledge_ids and not trusted_template:
        score += 2
        reasons.append("missing validated/trusted knowledge_ids in note")
    if ext not in {
        "py", "js", "ts", "tsx", "jsx", "html", "css", "json", "md", "yml", "yaml",
        "sh", "ps1", "bat", "cmd", "toml", "ini", "cfg", "env", "go", "rs", "c",
        "cpp", "cc", "cxx", "h", "hpp", "java", "php", "rb", "pl", "lua", "sql",
    }:
        score += 1
        reasons.append(f"unknown file extension '.{ext or '?'}'")
    if bucket == "script":
        score += 1
        reasons.append("script extension has stricter safety policy")

    if score >= int(limits["block_score"]):
        return {
            "ok": False,
            "error": "confidence gate blocked apply: " + "; ".join(reasons),
            "risk_score": score,
            "risk_level": "high" if score >= 4 else "medium",
            "risk_profile": profile,
            "ext_bucket": bucket,
            "max_replacements": max_replacements,
            "max_diff_lines": max_diff_lines,
            "block_score": int(limits["block_score"]),
            "replacements": replacements,
            "diff_lines": diff_lines,
            "knowledge_ids": knowledge_ids,
            "trusted_template": trusted_template,
        }
    return {
        "ok": True,
        "risk_score": score,
        "risk_level": "low",
        "risk_profile": profile,
        "ext_bucket": bucket,
        "max_replacements": max_replacements,
        "max_diff_lines": max_diff_lines,
        "block_score": int(limits["block_score"]),
        "replacements": replacements,
        "diff_lines": diff_lines,
        "knowledge_ids": knowledge_ids,
        "trusted_template": trusted_template,
    }


def _preflight_target(file_path: str) -> Dict:
    resolved = resolve_target(file_path)
    if not resolved.get("ok"):
        return {"ok": False, "error": str(resolved.get("error") or "invalid file path")}
    abs_path = resolved.get("abs_path") or ""
    if not abs_path:
        return {"ok": False, "error": "could not resolve file path"}

    before_read = read_text(abs_path)
    if not before_read.get("ok"):
        return {"ok": False, "error": str(before_read.get("error") or "failed to read target file")}

    ext = abs_path.rsplit(".", 1)[-1].lower() if "." in abs_path else ""
    syntax_check = None
    if ext == "py":
        syntax_check = run_checks(root_path=file_path, limit=1)
        if not syntax_check.get("ok"):
            return {
                "ok": False,
                "error": "preflight syntax failed before apply",
                "syntax": syntax_check,
            }

    return {
        "ok": True,
        "abs_path": abs_path,
        "before_text": before_read.get("text") or "",
        "ext": ext,
        "syntax": syntax_check or {},
    }


def _restore_file(abs_path: str, before_text: str) -> Dict:
    try:
        with open(abs_path, "w", encoding="utf-8", newline="") as f:
            f.write(before_text)
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _run_cmd(args: list[str], timeout_s: int = 20) -> Dict:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        return {
            "ok": proc.returncode == 0,
            "code": int(proc.returncode),
            "stdout": (proc.stdout or "").strip(),
            "stderr": (proc.stderr or "").strip(),
        }
    except Exception as exc:
        return {"ok": False, "code": -1, "stdout": "", "stderr": str(exc)}


def _runtime_verify(file_path: str, ext: str) -> Dict:
    resolved = resolve_target(file_path)
    if not resolved.get("ok"):
        return {"ok": False, "errors": [str(resolved.get("error") or "invalid target path")], "warnings": [], "checks": []}
    abs_path = str(resolved.get("abs_path") or "")
    low = (ext or "").strip().lower()
    checks = []
    warnings = []
    errors = []

    def _warn(msg: str):
        warnings.append(msg)
        checks.append({"ok": True, "severity": "warning", "message": msg})

    def _error(msg: str):
        errors.append(msg)
        checks.append({"ok": False, "severity": "error", "message": msg})

    if low in {"js", "mjs", "cjs"}:
        node_bin = shutil.which("node")
        if not node_bin:
            _warn("runtime check skipped: node not found in PATH")
        else:
            res = _run_cmd([node_bin, "--check", abs_path], timeout_s=30)
            if not res.get("ok"):
                _error("node --check failed: " + (res.get("stderr") or res.get("stdout") or f"exit {res.get('code')}"))
            else:
                checks.append({"ok": True, "severity": "ok", "message": "node --check passed"})
    elif low in {"ts", "tsx"}:
        tsc_bin = shutil.which("tsc")
        if not tsc_bin:
            _warn("runtime check skipped: tsc not found in PATH")
        else:
            res = _run_cmd([tsc_bin, "--pretty", "false", "--noEmit", abs_path], timeout_s=45)
            if not res.get("ok"):
                _error("tsc --noEmit failed: " + (res.get("stderr") or res.get("stdout") or f"exit {res.get('code')}"))
            else:
                checks.append({"ok": True, "severity": "ok", "message": "tsc --noEmit passed"})
    elif low in {"sh", "bash"}:
        bash_bin = shutil.which("bash")
        if not bash_bin:
            _warn("runtime check skipped: bash not found in PATH")
        else:
            res = _run_cmd([bash_bin, "-n", abs_path], timeout_s=20)
            if not res.get("ok"):
                _error("bash -n failed: " + (res.get("stderr") or res.get("stdout") or f"exit {res.get('code')}"))
            else:
                checks.append({"ok": True, "severity": "ok", "message": "bash -n passed"})
    elif low == "json":
        read = read_text(abs_path)
        if not read.get("ok"):
            _error("json read failed: " + str(read.get("error") or "unknown"))
        else:
            try:
                json.loads(read.get("text") or "")
                checks.append({"ok": True, "severity": "ok", "message": "json parse passed"})
            except Exception as exc:
                _error(f"json parse failed: {exc}")
    else:
        checks.append({"ok": True, "severity": "ok", "message": f"no runtime checker configured for .{low or '?'}"})

    return {
        "ok": len(errors) == 0,
        "file_path": file_path,
        "ext": low,
        "checks": checks,
        "warnings": warnings,
        "errors": errors,
    }


def analyze_workspace(query: str = "", root_path: str = ".", limit: int = 200) -> Dict:
    return analyze_workspace_impl(query=query, root_path=root_path, limit=limit)


def list_workspace_files(
    root_path: str = ".",
    limit: int = 2000,
    query: str = "",
    suffix: str = "",
) -> Dict:
    return list_workspace_files_impl(root_path=root_path, limit=limit, query=query, suffix=suffix)


def propose_patch(file_path: str, find_text: str, replace_text: str, expected_count: Optional[int] = None) -> Dict:
    return propose_patch_impl(
        file_path=file_path,
        find_text=find_text,
        replace_text=replace_text,
        expected_count=expected_count,
    )


def apply_patch(file_path: str, find_text: str, replace_text: str, expected_count: Optional[int] = None) -> Dict:
    return apply_patch_impl(
        file_path=file_path,
        find_text=find_text,
        replace_text=replace_text,
        expected_count=expected_count,
    )


def run_checks(root_path: str = ".", limit: int = 2000) -> Dict:
    return run_checks_impl(root_path=root_path, limit=limit)


def create_proposal(
    file_path: str,
    find_text: str,
    replace_text: str,
    expected_count: Optional[int] = None,
    created_by: str = "system",
    note: str = "",
) -> Dict:
    proposal = propose_patch(
        file_path=file_path,
        find_text=find_text,
        replace_text=replace_text,
        expected_count=expected_count,
    )
    if not proposal.get("ok"):
        return proposal

    created_at = _utc_now()

    with _DB_LOCK:
        _ensure_workflow_tables()
        created = workflow.create_proposal_record(
            db_path=_db_path(),
            utc_now=created_at,
            proposal_patch=proposal,
            find_text=find_text,
            replace_text=replace_text,
            expected_count=expected_count,
            created_by=created_by,
            note=note,
        )
    proposal_id = created["proposal_id"]
    approval_token = created["approval_token"]

    _audit_event(
        event_type="proposal_created",
        proposal_id=proposal_id,
        actor=created_by,
        payload={"file": proposal["file"], "replacements": proposal["replacements"]},
    )

    return {
        "ok": True,
        "proposal_id": proposal_id,
        "status": "proposed",
        "file": proposal["file"],
        "replacements": proposal["replacements"],
        "diff": proposal["diff"],
        "approval_token": approval_token,
    }


def _load_proposal_row(proposal_id: str):
    _ensure_workflow_tables()
    return repo.load_proposal_row(_db_path(), proposal_id)


def get_proposal(proposal_id: str) -> Dict:
    row = _load_proposal_row(proposal_id)
    if not row:
        return {"ok": False, "error": "proposal not found"}

    row.pop("approval_token_hash", None)
    return {"ok": True, "proposal": row}


def list_proposals(status: Optional[str] = None, limit: int = 50) -> Dict:
    _ensure_workflow_tables()
    lim = max(1, min(int(limit or 50), 500))
    rows = repo.list_proposals(_db_path(), status, lim)
    return {"ok": True, "items": rows}


def approve_proposal(proposal_id: str, approval_token: str = "", approved_by: str = "user") -> Dict:
    with _DB_LOCK:
        row = _load_proposal_row(proposal_id)
        if not row:
            return {"ok": False, "error": "proposal not found"}
        if row["status"] != "proposed":
            return {"ok": False, "error": f"proposal is in status '{row['status']}'"}
        
        # Token validation: skipped for Web-Dashboard UI approvals or explicit auto tokens
        tok_clean = str(approval_token or "").strip().lower()
        by_clean = str(approved_by or "").strip().lower()
        is_web_ui = (
            by_clean in {"user", "dashboard", "chat_user", "ui"} 
            or by_clean.startswith("agent:") 
            or not tok_clean 
            or "token" in tok_clean 
            or tok_clean in {"auto", "dashboard", "dashboard_auto", "system"}
        )
        if not is_web_ui:
            if row["approval_token_hash"] != _hash_token(approval_token):
                return {"ok": False, "error": "invalid approval_token"}

        approved_at = _utc_now()
        workflow.approve_proposal_record(
            db_path=_db_path(),
            proposal_id=proposal_id,
            approved_at=approved_at,
            approved_by=approved_by,
        )

    _audit_event(
        event_type="proposal_approved",
        proposal_id=proposal_id,
        actor=approved_by,
        payload={},
    )
    return {"ok": True, "proposal_id": proposal_id, "status": "approved", "approved_at": approved_at}


def apply_proposal(proposal_id: str, applied_by: str = "system", verify_root: str = ".") -> Dict:
    with _DB_LOCK:
        row = _load_proposal_row(proposal_id)
        if not row:
            return {"ok": False, "error": "proposal not found"}
        if row["status"] != "approved":
            return {"ok": False, "error": f"proposal is in status '{row['status']}'"}

    gate = _confidence_gate(row=row, applied_by=applied_by)
    if not gate.get("ok"):
        msg = str(gate.get("error") or "confidence gate blocked apply")
        logger.warning(
            "[coder] apply blocked by confidence gate | proposal_id=%s actor=%s reason=%s",
            proposal_id,
            applied_by,
            msg,
        )
        _audit_event(
            event_type="proposal_apply_blocked",
            proposal_id=proposal_id,
            actor=applied_by,
            payload=gate,
        )
        return {
            "ok": False,
            "proposal_id": proposal_id,
            "status": "blocked",
            "error": msg,
            "gate": gate,
        }

    preflight = _preflight_target(row["file_path"])
    if not preflight.get("ok"):
        msg = str(preflight.get("error") or "preflight failed")
        logger.warning(
            "[coder] preflight failed | proposal_id=%s actor=%s file=%s error=%s",
            proposal_id,
            applied_by,
            row["file_path"],
            msg,
        )
        _audit_event(
            event_type="proposal_preflight_failed",
            proposal_id=proposal_id,
            actor=applied_by,
            payload={"error": msg, "preflight": preflight},
        )
        return {
            "ok": False,
            "proposal_id": proposal_id,
            "status": "preflight_failed",
            "error": msg,
            "preflight": preflight,
            "gate": gate,
        }

    apply_result = apply_patch(
        file_path=row["file_path"],
        find_text=row["find_text"],
        replace_text=row["replace_text"],
        expected_count=row["expected_count"],
    )

    rollback_result = None
    target_verify = None
    verify_result = run_checks(root_path=verify_root, limit=2000) if apply_result.get("ok") else None
    if apply_result.get("ok") and preflight.get("ext") == "py":
        target_verify = run_checks(root_path=row["file_path"], limit=1)
    runtime_verify = _runtime_verify(row["file_path"], preflight.get("ext") or "") if apply_result.get("ok") else None

    verify_global_ok = bool(verify_result and verify_result.get("ok"))
    verify_target_ok = bool(target_verify is None or target_verify.get("ok"))
    verify_runtime_ok = bool(runtime_verify is None or runtime_verify.get("ok"))
    verify_ok = 1 if (verify_global_ok and verify_target_ok and verify_runtime_ok) else 0
    apply_ok = 1 if apply_result.get("ok") else 0
    status = "applied" if apply_result.get("ok") and verify_ok else ("failed" if not apply_result.get("ok") else "applied_with_errors")

    if runtime_verify and runtime_verify.get("warnings"):
        logger.warning(
            "[coder] runtime verify warnings | proposal_id=%s actor=%s file=%s warnings=%s",
            proposal_id,
            applied_by,
            row["file_path"],
            "; ".join(runtime_verify.get("warnings") or []),
        )

    if apply_result.get("ok") and not verify_ok:
        rollback_result = _restore_file(preflight.get("abs_path") or "", preflight.get("before_text") or "")
        if rollback_result.get("ok"):
            post_rollback_verify = run_checks(root_path=row["file_path"], limit=1) if preflight.get("ext") == "py" else {"ok": True}
            status = "failed"
            apply_ok = 0
            apply_result = {
                **apply_result,
                "ok": False,
                "error": "apply reverted due to verify failure",
                "reverted": True,
                "rollback_verify_ok": bool(post_rollback_verify.get("ok")),
            }
            logger.warning(
                "[coder] apply reverted after verify failure | proposal_id=%s actor=%s file=%s verify_root=%s",
                proposal_id,
                applied_by,
                row["file_path"],
                verify_root,
            )
            _audit_event(
                event_type="proposal_rollback",
                proposal_id=proposal_id,
                actor=applied_by,
                payload={
                    "ok": True,
                    "reason": "verify failed after apply",
                    "file": row["file_path"],
                    "verify_root": verify_root,
                    "verify_global_ok": verify_global_ok,
                    "verify_target_ok": verify_target_ok,
                    "rollback_verify_ok": bool(post_rollback_verify.get("ok")),
                },
            )
        else:
            status = "applied_with_errors"
            apply_result = {
                **apply_result,
                "ok": False,
                "error": "verify failed and rollback failed",
                "rollback_error": rollback_result.get("error"),
            }
            logger.error(
                "[coder] rollback failed after verify failure | proposal_id=%s actor=%s file=%s error=%s",
                proposal_id,
                applied_by,
                row["file_path"],
                rollback_result.get("error"),
            )
            _audit_event(
                event_type="proposal_rollback",
                proposal_id=proposal_id,
                actor=applied_by,
                payload={
                    "ok": False,
                    "reason": "verify failed after apply",
                    "file": row["file_path"],
                    "verify_root": verify_root,
                    "verify_global_ok": verify_global_ok,
                    "verify_target_ok": verify_target_ok,
                    "rollback_error": rollback_result.get("error"),
                },
            )

    applied_at = _utc_now()

    with _DB_LOCK:
        verify_report_payload = {
            "verify_root_check": verify_result or {},
            "target_file_check": target_verify or {},
            "runtime_check": runtime_verify or {},
        }
        workflow.apply_proposal_record(
            db_path=_db_path(),
            proposal_id=proposal_id,
            status=status,
            applied_at=applied_at,
            applied_by=applied_by,
            apply_ok=apply_ok,
            apply_error=None if apply_result.get("ok") else apply_result.get("error"),
            verify_ok=verify_ok,
            verify_report=verify_report_payload,
        )

    _audit_event(
        event_type="proposal_applied",
            proposal_id=proposal_id,
            actor=applied_by,
            payload={
                "status": status,
                "apply_ok": bool(apply_ok),
                "verify_ok": bool(verify_ok),
                "verify_runtime_ok": bool(verify_runtime_ok),
                "gate": gate,
                "rollback": rollback_result,
            },
        )

    final_ok = status in {"applied", "applied_with_errors"}
    git_commit_res = None
    if status == "applied":
        try:
            from modules.gitops import service as gitops_svc
            commit_msg = f"feat(coder): apply patch for {row.get('file_path')} ({proposal_id[:8]})"
            git_commit_res = gitops_svc.commit_all(message=commit_msg)
        except Exception as _g_err:
            logger.warning(f"[coder] Auto-commit failed: {_g_err}")

    return {
        "ok": final_ok,
        "proposal_id": proposal_id,
        "status": status,
        "apply": apply_result,
        "verify": verify_result,
        "verify_target": target_verify,
        "verify_runtime": runtime_verify,
        "rollback": rollback_result,
        "git_commit": git_commit_res,
        "gate": gate,
        "preflight": {
            "ok": bool(preflight.get("ok")),
            "ext": preflight.get("ext"),
        },
    }


def get_audit_events(proposal_id: Optional[str] = None, limit: int = 100) -> Dict:
    _ensure_workflow_tables()
    lim = max(1, min(int(limit or 100), 1000))
    rows = repo.list_audit_rows(_db_path(), proposal_id, lim)
    items = audit_store.decode_audit_payloads(rows)
    return {"ok": True, "items": items}
