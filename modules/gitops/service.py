import os
import subprocess
from typing import Any, Dict, List, Optional


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _normalize_root(root_path: str | None) -> str:
    raw = str(root_path or "").strip()
    return os.path.abspath(raw or _assistant_root())


def _run_git(args: List[str], *, root_path: str, timeout_s: int = 20) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    if not os.path.exists(root):
        return {"ok": False, "error": f"path not found: {root}", "cwd": root}
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, int(timeout_s or 20)),
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": int(proc.returncode),
            "stdout": str(proc.stdout or ""),
            "stderr": str(proc.stderr or ""),
            "cwd": root,
            "command": ["git", *args],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "cwd": root, "command": ["git", *args]}


def _inside_work_tree(root_path: str) -> bool:
    res = _run_git(["rev-parse", "--is-inside-work-tree"], root_path=root_path, timeout_s=10)
    return bool(res.get("ok") and str(res.get("stdout") or "").strip().lower() == "true")


def health(root_path: str | None = None) -> Dict[str, Any]:
    version = _run_git(["--version"], root_path=_normalize_root(root_path), timeout_s=10)
    root = _normalize_root(root_path)
    inside = _inside_work_tree(root)
    return {
        "ok": bool(version.get("ok")),
        "git_available": bool(version.get("ok")),
        "version": str(version.get("stdout") or "").strip(),
        "root_path": root,
        "inside_work_tree": inside,
    }


def status(root_path: str | None = None) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    base = health(root)
    if not base.get("git_available"):
        return {**base, "ok": False, "error": "git not available"}
    if not base.get("inside_work_tree"):
        return {**base, "ok": False, "error": "path is not a git repository"}
    branch = _run_git(["branch", "--show-current"], root_path=root, timeout_s=10)
    short = _run_git(["status", "--short"], root_path=root, timeout_s=10)
    return {
        "ok": True,
        "root_path": root,
        "branch": str(branch.get("stdout") or "").strip(),
        "dirty": bool(str(short.get("stdout") or "").strip()),
        "status_lines": [line for line in str(short.get("stdout") or "").splitlines() if line.strip()],
    }


def diff(root_path: str | None = None, *, staged: bool = False, limit_lines: int = 400) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    args = ["diff", "--stat"] if staged else ["diff", "--stat"]
    if staged:
        args.insert(1, "--cached")
    stat = _run_git(args, root_path=root, timeout_s=20)
    diff_args = ["diff"] if not staged else ["diff", "--cached"]
    raw = _run_git(diff_args, root_path=root, timeout_s=20)
    lines = str(raw.get("stdout") or "").splitlines()
    return {
        "ok": bool(raw.get("ok")),
        "root_path": root,
        "staged": bool(staged),
        "stat": str(stat.get("stdout") or "").strip(),
        "diff": "\n".join(lines[: max(20, min(int(limit_lines or 400), 5000))]),
        "truncated": len(lines) > max(20, min(int(limit_lines or 400), 5000)),
    }


def recent_commits(root_path: str | None = None, limit: int = 10) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    lim = max(1, min(int(limit or 10), 100))
    fmt = "%H%x1f%h%x1f%an%x1f%ad%x1f%s"
    res = _run_git(["log", f"-n{lim}", f"--pretty=format:{fmt}", "--date=iso"], root_path=root, timeout_s=20)
    if not res.get("ok"):
        return {"ok": False, "error": str(res.get("stderr") or res.get("error") or "git log failed")}
    items = []
    for line in str(res.get("stdout") or "").splitlines():
        parts = line.split("\x1f")
        if len(parts) != 5:
            continue
        items.append({"sha": parts[0], "short_sha": parts[1], "author": parts[2], "date": parts[3], "subject": parts[4]})
    return {"ok": True, "root_path": root, "items": items, "count": len(items)}


def create_branch(root_path: str | None = None, *, branch_name: str) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    name = str(branch_name or "").strip()
    if not name:
        return {"ok": False, "error": "branch_name is required"}
    res = _run_git(["checkout", "-b", name], root_path=root, timeout_s=20)
    return {"ok": bool(res.get("ok")), "root_path": root, "branch": name, "stdout": res.get("stdout"), "stderr": res.get("stderr"), "error": str(res.get("stderr") or "").strip() if not res.get("ok") else None}


def checkout_or_create_branch(root_path: str | None = None, *, branch_name: str) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    name = str(branch_name or "").strip()
    if not name:
        return {"ok": False, "error": "branch_name is required"}
    res = _run_git(["checkout", name], root_path=root, timeout_s=20)
    if res.get("ok"):
        return {"ok": True, "root_path": root, "branch": name, "created": False, "stdout": res.get("stdout")}
    res_b = _run_git(["checkout", "-b", name], root_path=root, timeout_s=20)
    return {
        "ok": bool(res_b.get("ok")),
        "root_path": root,
        "branch": name,
        "created": True,
        "stdout": res_b.get("stdout"),
        "stderr": res_b.get("stderr"),
        "error": str(res_b.get("stderr") or "").strip() if not res_b.get("ok") else None,
    }


def reset_hard(root_path: str | None = None, *, target: str = "HEAD") -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    tgt = str(target or "HEAD").strip()
    res = _run_git(["reset", "--hard", tgt], root_path=root, timeout_s=20)
    return {
        "ok": bool(res.get("ok")),
        "root_path": root,
        "target": tgt,
        "stdout": res.get("stdout"),
        "stderr": res.get("stderr"),
        "error": str(res.get("stderr") or "").strip() if not res.get("ok") else None,
    }


def commit_all(root_path: str | None = None, *, message: str) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    msg = str(message or "").strip()
    if not msg:
        return {"ok": False, "error": "commit message is required"}
    add_res = _run_git(["add", "-A"], root_path=root, timeout_s=20)
    if not add_res.get("ok"):
        return {"ok": False, "error": str(add_res.get("stderr") or add_res.get("error") or "git add failed")}
    commit_res = _run_git(["commit", "-m", msg], root_path=root, timeout_s=30)
    if not commit_res.get("ok"):
        return {"ok": False, "error": str(commit_res.get("stderr") or commit_res.get("error") or "git commit failed"), "stdout": commit_res.get("stdout"), "stderr": commit_res.get("stderr")}
    log_res = recent_commits(root, limit=1)
    latest = ((log_res.get("items") or [None])[0]) if log_res.get("ok") else None
    return {"ok": True, "root_path": root, "commit": latest, "stdout": commit_res.get("stdout")}


def init_repo(root_path: str | None = None) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    os.makedirs(root, exist_ok=True)
    if _inside_work_tree(root):
        return {"ok": True, "root_path": root, "already_repo": True}
    res = _run_git(["init"], root_path=root, timeout_s=20)
    return {"ok": bool(res.get("ok")), "root_path": root, "stdout": res.get("stdout"), "stderr": res.get("stderr"), "error": str(res.get("stderr") or "").strip() if not res.get("ok") else None}


def stash_save(root_path: str | None = None, message: str = "phoenix pre-patch stash") -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    res = _run_git(["stash", "push", "-m", str(message or "phoenix pre-patch stash")], root_path=root, timeout_s=20)
    return {"ok": bool(res.get("ok")), "root_path": root, "stdout": res.get("stdout"), "stderr": res.get("stderr")}


def stash_pop(root_path: str | None = None) -> Dict[str, Any]:
    root = _normalize_root(root_path)
    st = status(root)
    if not st.get("ok"):
        return st
    res = _run_git(["stash", "pop"], root_path=root, timeout_s=20)
    return {"ok": bool(res.get("ok")), "root_path": root, "stdout": res.get("stdout"), "stderr": res.get("stderr")}
