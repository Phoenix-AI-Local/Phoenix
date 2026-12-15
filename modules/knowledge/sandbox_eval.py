from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

from modules.logger import logger

from . import programming_store as store


SUPPORTED_LANGUAGES = {
    "python",
    "javascript",
    "typescript",
    "go",
    "rust",
    "java",
    "c",
    "cpp",
    "csharp",
    "php",
    "ruby",
    "perl",
    "lua",
    "bash",
}
_JOBS_LOCK = threading.Lock()
_BATCH_JOBS: Dict[str, Dict[str, Any]] = {}
_MAX_BATCH_JOBS = 30
_TOOL_JOBS_LOCK = threading.Lock()
_TOOL_INSTALL_JOBS: Dict[str, Dict[str, Any]] = {}
_MAX_TOOL_INSTALL_JOBS = 20

TOOLING_CATALOG: Dict[str, Dict[str, Any]] = {
    "python": {
        "name": "Python",
        "check_bins": ["python"],
        "size_mb": 120,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "Python.Python.3.12"]},
        ],
        "manual_hint": "Install Python from python.org and ensure 'python' is in PATH.",
    },
    "node": {
        "name": "Node.js (inkl. npm)",
        "check_bins": ["node"],
        "size_mb": 90,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "OpenJS.NodeJS.LTS"]},
        ],
        "manual_hint": "Install Node.js LTS and ensure 'node' and 'npm' are in PATH.",
    },
    "tsc": {
        "name": "TypeScript Compiler (tsc)",
        "check_bins": ["tsc"],
        "size_mb": 35,
        "install_methods": [
            {"kind": "npm", "command": ["npm", "install", "-g", "typescript"]},
        ],
        "manual_hint": "Install via 'npm install -g typescript'.",
    },
    "go": {
        "name": "Go",
        "check_bins": ["go"],
        "size_mb": 180,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "GoLang.Go"]},
        ],
        "manual_hint": "Install Go and ensure 'go' is in PATH.",
    },
    "rustc": {
        "name": "Rust (rustc/cargo)",
        "check_bins": ["rustc"],
        "size_mb": 420,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "Rustlang.Rustup"]},
        ],
        "manual_hint": "Install Rust via rustup and ensure 'rustc' is in PATH.",
    },
    "javac": {
        "name": "JDK (javac)",
        "check_bins": ["javac"],
        "size_mb": 320,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "Microsoft.OpenJDK.21"]},
        ],
        "manual_hint": "Install a JDK and ensure 'javac' is in PATH.",
    },
    "c_compiler": {
        "name": "C Compiler (gcc/clang)",
        "check_bins": ["gcc", "clang"],
        "size_mb": 650,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "LLVM.LLVM"]},
        ],
        "manual_hint": "Install GCC/Clang and ensure compiler is in PATH.",
    },
    "cpp_compiler": {
        "name": "C++ Compiler (g++/clang++)",
        "check_bins": ["g++", "clang++"],
        "size_mb": 650,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "LLVM.LLVM"]},
        ],
        "manual_hint": "Install G++/Clang++ and ensure compiler is in PATH.",
    },
    "csharp_compiler": {
        "name": "C# Compiler (csc/mcs)",
        "check_bins": ["csc", "mcs"],
        "size_mb": 260,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "Microsoft.DotNet.SDK.8"]},
        ],
        "manual_hint": "Install .NET SDK or Mono and ensure csc/mcs is in PATH.",
    },
    "php": {
        "name": "PHP",
        "check_bins": ["php"],
        "size_mb": 110,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "PHP.PHP"]},
        ],
        "manual_hint": "Install PHP and ensure 'php' is in PATH.",
    },
    "ruby": {
        "name": "Ruby",
        "check_bins": ["ruby"],
        "size_mb": 140,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "RubyInstallerTeam.RubyWithDevKit.3.2"]},
        ],
        "manual_hint": "Install Ruby and ensure 'ruby' is in PATH.",
    },
    "perl": {
        "name": "Perl",
        "check_bins": ["perl"],
        "size_mb": 160,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "StrawberryPerl.StrawberryPerl"]},
        ],
        "manual_hint": "Install Perl and ensure 'perl' is in PATH.",
    },
    "luac": {
        "name": "Lua Compiler (luac)",
        "check_bins": ["luac"],
        "size_mb": 30,
        "install_methods": [],
        "manual_hint": "Install Lua (with luac) and ensure 'luac' is in PATH.",
    },
    "bash": {
        "name": "Bash",
        "check_bins": ["bash"],
        "size_mb": 400,
        "install_methods": [
            {"kind": "winget", "command": ["winget", "install", "-e", "--id", "Git.Git"]},
        ],
        "manual_hint": "Install Git for Windows (Git Bash) or WSL and ensure 'bash' is in PATH.",
    },
}

LANGUAGE_TOOL_REQUIREMENTS: Dict[str, List[str]] = {
    "python": ["python"],
    "javascript": ["node"],
    "typescript": ["node", "tsc"],
    "go": ["go"],
    "rust": ["rustc"],
    "java": ["javac"],
    "c": ["c_compiler"],
    "cpp": ["cpp_compiler"],
    "csharp": ["csharp_compiler"],
    "php": ["php"],
    "ruby": ["ruby"],
    "perl": ["perl"],
    "lua": ["luac"],
    "bash": ["bash"],
}

WSL_APT_PACKAGE_BY_TOOL: Dict[str, str] = {
    "python": "python3",
    "node": "nodejs npm",
    "tsc": "node-typescript",
    "go": "golang",
    "rustc": "rustc cargo",
    "javac": "openjdk-21-jdk",
    "c_compiler": "build-essential",
    "cpp_compiler": "g++",
    "csharp_compiler": "dotnet-sdk-8.0",
    "php": "php-cli",
    "ruby": "ruby-full",
    "perl": "perl",
    "luac": "lua5.4",
    "bash": "bash",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _snapshot_job(job: Dict[str, Any]) -> Dict[str, Any]:
    # job payload contains only JSON-compatible values.
    return json.loads(json.dumps(job, ensure_ascii=False))


SMOKE_SNIPPETS: Dict[str, List[str]] = {
    "python": [
        "import json\nitems=[{'k':i} for i in range(3)]\nprint(json.dumps(items))",
        "def add(a:int,b:int)->int:\n    return a+b\nassert add(2,3)==5",
        "from pathlib import Path\np=Path('sandbox_tmp.txt')\n_ = str(p)",
    ],
    "javascript": [
        "const items=[1,2,3].map(x=>x*2); if(items.length!==3){ throw new Error('bad'); }",
        "async function f(){ return await Promise.resolve(42); } f();",
        "const obj={a:1,b:2}; const s=JSON.stringify(obj); if(!s){throw new Error('bad');}",
    ],
    "typescript": [
        "type Item={id:number;name:string}; const x:Item={id:1,name:'ok'}; export {};",
        "function id<T>(v:T):T{return v;} const n=id<number>(3); if(n!==3){throw new Error('bad');} export {};",
        "interface User{ id:number }; const u:User={id:1}; void u; export {};",
    ],
    "go": [
        "package main\nfunc add(a int, b int) int { return a + b }\nfunc main() { _ = add(2, 3) }",
        "package main\ntype Item struct { ID int }\nfunc main() { _ = Item{ID: 1} }",
    ],
    "rust": [
        "fn add(a:i32,b:i32)->i32{a+b}\nfn main(){let _x=add(2,3);}",
        "struct Item{ id:i32 }\nfn main(){ let _i=Item{ id: 1 }; }",
    ],
    "java": [
        "class SmokeA { static int add(int a,int b){ return a+b; } }",
        "class SmokeB { void run(){ int x = 2 + 3; } }",
    ],
    "c": [
        "int add(int a,int b){return a+b;} int main(void){return add(2,3)-5;}",
        "struct Item { int id; }; int main(void){ struct Item i = {1}; return i.id-1; }",
    ],
    "cpp": [
        "int add(int a,int b){return a+b;} int main(){return add(2,3)-5;}",
        "template <typename T> T id(T v){ return v; } int main(){ return id<int>(0); }",
    ],
    "csharp": [
        "using System; class SmokeA { static int Add(int a,int b){ return a+b; } }",
        "namespace Sandbox { class SmokeB { int Id { get; set; } = 1; } }",
    ],
    "php": [
        "<?php function add(int $a, int $b): int { return $a + $b; }",
        "<?php $arr = [1,2,3]; $x = count($arr);",
    ],
    "ruby": [
        "def add(a,b)\n  a+b\nend\nx = add(2,3)",
        "items = [1,2,3].map { |i| i * 2 }",
    ],
    "perl": [
        "use strict;\nuse warnings;\nmy $x = 2 + 3;",
        "use strict;\nuse warnings;\nsub add { my ($a,$b)=@_; return $a+$b; }",
    ],
    "lua": [
        "local function add(a,b) return a+b end\nlocal x = add(2,3)",
        "local t = {a=1,b=2}\nlocal _ = t.a + t.b",
    ],
    "bash": [
        "x=2\ny=3\nz=$((x+y))\n[ \"$z\" -eq 5 ]",
        "for i in 1 2 3; do :; done",
    ],
}


def _load_doc_hosts(language: str) -> set[str]:
    path = Path(__file__).with_name("doc_sources.json")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    langs = raw.get("languages") if isinstance(raw, dict) else {}
    items = langs.get((language or "").strip().lower()) if isinstance(langs, dict) else []
    hosts = set()
    for it in (items or []):
        if not isinstance(it, dict):
            continue
        url = str(it.get("url") or "").strip()
        if not url:
            continue
        try:
            netloc = (urlparse(url).netloc or "").lower()
        except Exception:
            netloc = ""
        if netloc:
            hosts.add(netloc)
    return hosts


def _run_external_check(command: List[str], timeout_s: int = 8) -> Dict[str, Any]:
    return _run_external_check_isolated(command=command, timeout_s=timeout_s, cwd=None)


def _sandbox_env() -> Dict[str, str]:
    keep = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "HOME",
        "USERPROFILE",
        "TMP",
        "TEMP",
        "LANG",
        "LC_ALL",
        "TERM",
    }
    env = {}
    for k, v in os.environ.items():
        if k.upper() in keep:
            env[k] = v
    # Best-effort: avoid inherited proxy side-effects in validation runs.
    for k in list(env.keys()):
        if k.upper() in {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}:
            env.pop(k, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return env


def _sandbox_cpu_limit_seconds() -> int:
    try:
        v = int(os.getenv("PHOENIX_SANDBOX_MAX_CPU_SECONDS", "6"))
    except Exception:
        v = 6
    return max(1, min(v, 60))


def _sandbox_memory_limit_mb() -> int:
    try:
        v = int(os.getenv("PHOENIX_SANDBOX_MAX_MEMORY_MB", "512"))
    except Exception:
        v = 512
    return max(64, min(v, 16384))


def _sanitize_runner_mode(value: str | None) -> str:
    v = str(value or "").strip().lower()
    if v in {"native", "wsl"}:
        return v
    return "native"


def _supports_posix_limits() -> bool:
    return os.name == "posix"


def _has_wsl() -> bool:
    return bool(shutil.which("wsl.exe") or shutil.which("wsl"))


def _windows_to_wsl_path(path: str) -> str:
    raw = str(path or "")
    m = re.match(r"^([A-Za-z]):\\(.*)$", raw)
    if not m:
        return raw.replace("\\", "/")
    drive = m.group(1).lower()
    rest = m.group(2).replace("\\", "/")
    return f"/mnt/{drive}/{rest}"


def _build_posix_preexec(cpu_limit_s: int, memory_limit_mb: int):
    def _preexec():
        import resource
        # CPU hard/soft cap.
        resource.setrlimit(resource.RLIMIT_CPU, (int(cpu_limit_s), int(cpu_limit_s)))
        # Virtual memory cap (address space).
        mem_bytes = int(memory_limit_mb) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        # No core dumps in sandbox.
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return _preexec


def _classify_failure(*, ok: bool, returncode: int, stderr: str, missing_requirements: List[str] | None = None) -> str:
    if ok:
        return "none"
    if missing_requirements:
        return "dependency_missing"
    err = (stderr or "").strip().lower()
    if "timeout" in err:
        return "timeout"
    if "permission denied" in err or "operation not permitted" in err or "access is denied" in err:
        return "infra_error"
    if "winerror" in err or "createprocess" in err or "failed to create process" in err:
        return "infra_error"
    if "not found" in err or "is not recognized" in err or "no such file or directory" in err:
        return "dependency_missing"
    if "syntax" in err or "parse" in err or "expected" in err:
        return "syntax_error"
    if returncode != 0:
        return "runtime_error"
    return "unknown"


def evaluate_code_snippet(code: str, language: str = "python", timeout_s: int = 5) -> Dict[str, Any]:
    import sys
    lang = str(language or "python").strip().lower()
    code_text = str(code or "").strip()
    if not code_text:
        return {"ok": False, "error": "code snippet is empty"}

    with tempfile.TemporaryDirectory(prefix="sandbox_eval_") as tmpdir:
        if lang == "python":
            script_file = os.path.join(tmpdir, "script.py")
            with open(script_file, "w", encoding="utf-8") as f:
                f.write(code_text)
            cmd = [sys.executable, script_file]
        elif lang in {"javascript", "js", "node"}:
            script_file = os.path.join(tmpdir, "script.js")
            with open(script_file, "w", encoding="utf-8") as f:
                f.write(code_text)
            node_bin = shutil.which("node") or "node"
            cmd = [node_bin, script_file]
        else:
            return {"ok": False, "error": f"unsupported sandbox language: {lang}"}

        return _run_external_check_isolated(command=cmd, timeout_s=timeout_s, cwd=tmpdir)


def _run_external_check_isolated(
    *,
    command: List[str],
    timeout_s: int = 8,
    cwd: str | None = None,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    start = time.perf_counter()
    mode = _sanitize_runner_mode(runner_mode)
    cpu_limit_v = int(cpu_limit_s) if cpu_limit_s is not None else _sandbox_cpu_limit_seconds()
    memory_limit_v = int(memory_limit_mb) if memory_limit_mb is not None else _sandbox_memory_limit_mb()
    use_wsl = (mode == "wsl" and os.name == "nt")
    limits_supported = _supports_posix_limits() or use_wsl
    try:
        if use_wsl:
            wsl_bin = shutil.which("wsl.exe") or shutil.which("wsl")
            if not wsl_bin:
                return {
                    "ok": False,
                    "returncode": -1,
                    "stdout": "",
                    "stderr": "wsl not found",
                    "failure_class": "dependency_missing",
                    "infra_error": False,
                    "isolation": "process_tempdir_env_wsl",
                    "runner_mode": "wsl",
                    "limits_supported": True,
                    "limits": {"cpu_seconds": cpu_limit_v, "memory_mb": memory_limit_v},
                    "duration_ms": int((time.perf_counter() - start) * 1000),
                }
            cmd_parts = []
            for idx, part in enumerate(command):
                p = str(part or "")
                if idx > 0 and re.match(r"^[A-Za-z]:\\", p):
                    p = _windows_to_wsl_path(p)
                cmd_parts.append(shlex.quote(p))
            cmd_str = " ".join(cmd_parts)
            wsl_cwd = _windows_to_wsl_path(cwd) if cwd else ""
            mem_kb = int(memory_limit_v) * 1024
            pre = f"ulimit -t {int(cpu_limit_v)}; ulimit -v {mem_kb}; "
            if wsl_cwd:
                pre += f"cd {shlex.quote(wsl_cwd)}; "
            script = pre + "exec " + cmd_str
            proc = subprocess.run(
                [wsl_bin, "bash", "-lc", script],
                capture_output=True,
                text=True,
                timeout=max(2, int(timeout_s)),
                check=False,
                shell=False,
                env=_sandbox_env(),
                start_new_session=True,
            )
        else:
            run_kwargs: Dict[str, Any] = {
                "capture_output": True,
                "text": True,
                "timeout": max(2, int(timeout_s)),
                "check": False,
                "shell": False,
                "cwd": cwd,
                "env": _sandbox_env(),
                "start_new_session": True,
            }
            if _supports_posix_limits():
                run_kwargs["preexec_fn"] = _build_posix_preexec(cpu_limit_s=cpu_limit_v, memory_limit_mb=memory_limit_v)
            proc = subprocess.run(
                command,
                **run_kwargs,
            )
        stderr = (proc.stderr or "").strip()[:500]
        cls = _classify_failure(ok=(proc.returncode == 0), returncode=int(proc.returncode), stderr=stderr)
        return {
            "ok": proc.returncode == 0,
            "returncode": int(proc.returncode),
            "stdout": (proc.stdout or "").strip()[:300],
            "stderr": stderr,
            "failure_class": cls,
            "infra_error": cls == "infra_error",
            "isolation": "process_tempdir_env_wsl" if use_wsl else "process_tempdir_env",
            "runner_mode": "wsl" if use_wsl else "native",
            "limits_supported": limits_supported,
            "limits": {
                "cpu_seconds": cpu_limit_v if limits_supported else None,
                "memory_mb": memory_limit_v if limits_supported else None,
            },
            "duration_ms": int((time.perf_counter() - start) * 1000),
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "returncode": -1,
            "stdout": "",
            "stderr": "timeout",
            "failure_class": "timeout",
            "infra_error": False,
            "isolation": "process_tempdir_env_wsl" if use_wsl else "process_tempdir_env",
            "runner_mode": "wsl" if use_wsl else "native",
            "limits_supported": limits_supported,
            "limits": {
                "cpu_seconds": cpu_limit_v if limits_supported else None,
                "memory_mb": memory_limit_v if limits_supported else None,
            },
            "duration_ms": int((time.perf_counter() - start) * 1000),
        }
    except Exception as exc:
        msg = str(exc)
        cls = _classify_failure(ok=False, returncode=-1, stderr=msg)
        return {
            "ok": False,
            "returncode": -1,
            "stdout": "",
            "stderr": msg,
            "failure_class": cls,
            "infra_error": cls == "infra_error",
            "isolation": "process_tempdir_env_wsl" if use_wsl else "process_tempdir_env",
            "runner_mode": "wsl" if use_wsl else "native",
            "limits_supported": limits_supported,
            "limits": {
                "cpu_seconds": cpu_limit_v if limits_supported else None,
                "memory_mb": memory_limit_v if limits_supported else None,
            },
            "duration_ms": int((time.perf_counter() - start) * 1000),
        }


def _resolve_tool(candidates: List[str], *, runner_mode: str = "native") -> str | None:
    mode = _sanitize_runner_mode(runner_mode)
    if mode == "wsl" and os.name == "nt":
        wsl_bin = shutil.which("wsl.exe") or shutil.which("wsl")
        if not wsl_bin:
            return None
        for name in candidates:
            try:
                probe = subprocess.run(
                    [wsl_bin, "bash", "-lc", f"command -v {shlex.quote(name)} >/dev/null 2>&1"],
                    capture_output=True,
                    text=True,
                    timeout=6,
                    check=False,
                    shell=False,
                    start_new_session=True,
                )
                if probe.returncode == 0:
                    return name
            except Exception:
                continue
        return None
    if mode == "native" and os.name == "nt" and any(str(c or "").lower() == "bash" for c in candidates):
        preferred = [
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Git", "bin", "bash.exe"),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Git", "usr", "bin", "bash.exe"),
            os.path.join(os.environ.get("ProgramW6432", r"C:\Program Files"), "Git", "bin", "bash.exe"),
            os.path.join(os.environ.get("ProgramW6432", r"C:\Program Files"), "Git", "usr", "bin", "bash.exe"),
        ]
        for path in preferred:
            if path and os.path.isfile(path):
                return path
    for name in candidates:
        p = shutil.which(name)
        if p:
            if mode == "native" and os.name == "nt" and str(name).lower() == "bash":
                p_norm = str(p).replace("/", "\\").lower()
                if "\\windowsapps\\bash.exe" in p_norm:
                    continue
            return p
    return None


def _missing_requirements(language: str, engine: str, requirements: List[str], hint: str) -> Dict[str, Any]:
    return {
        "ok": False,
        "language": language,
        "engine": engine,
        "error": "missing runtime requirement(s)",
        "failure_class": "dependency_missing",
        "infra_error": False,
        "missing_requirements": requirements,
        "hint": hint,
    }


def run_language_sandbox(
    language: str,
    *,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    lang = (language or "").strip().lower()
    mode = _sanitize_runner_mode(runner_mode)
    snippets = list(SMOKE_SNIPPETS.get(lang) or [])
    if not snippets:
        return {"ok": False, "error": f"unsupported language: {lang}", "language": lang}
    if mode == "wsl" and os.name == "nt" and not _has_wsl():
        return _missing_requirements(
            lang,
            "sandbox",
            ["wsl"],
            "Install/enable WSL and ensure 'wsl' is available.",
        )

    tests: List[Dict[str, Any]] = []
    engine = ""
    runnable = True

    if lang == "python":
        engine = "python-compile"
        py = _resolve_tool(["python3", "python"], runner_mode=mode)
        if not py:
            return _missing_requirements(lang, engine, ["python"], "Install Python and ensure 'python' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_py_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.py")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[py, "-I", "-B", "-m", "py_compile", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "javascript":
        node = _resolve_tool(["node"], runner_mode=mode)
        engine = "node-check"
        if not node:
            return _missing_requirements(lang, engine, ["node"], "Install Node.js and ensure 'node' is in PATH.")
        else:
            with tempfile.TemporaryDirectory(prefix="phoenix_js_sandbox_") as tmp:
                for idx, snippet in enumerate(snippets, start=1):
                    file_path = os.path.join(tmp, f"smoke_{idx}.js")
                    Path(file_path).write_text(snippet, encoding="utf-8")
                    res = _run_external_check_isolated(
                        command=[node, "--check", file_path],
                        timeout_s=timeout_s,
                        cwd=tmp,
                        runner_mode=mode,
                        cpu_limit_s=cpu_limit_s,
                        memory_limit_mb=memory_limit_mb,
                    )
                    tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "typescript":
        tsc = _resolve_tool(["tsc"], runner_mode=mode)
        engine = "tsc-noemit"
        if not tsc:
            return _missing_requirements(
                lang,
                engine,
                ["tsc"],
                "Install TypeScript compiler and ensure 'tsc' is in PATH (e.g. npm i -g typescript).",
            )
        else:
            with tempfile.TemporaryDirectory(prefix="phoenix_ts_sandbox_") as tmp:
                for idx, snippet in enumerate(snippets, start=1):
                    file_path = os.path.join(tmp, f"smoke_{idx}.ts")
                    Path(file_path).write_text(snippet, encoding="utf-8")
                    res = _run_external_check_isolated(
                        command=[tsc, "--noEmit", "--pretty", "false", file_path],
                        timeout_s=timeout_s,
                        cwd=tmp,
                        runner_mode=mode,
                        cpu_limit_s=cpu_limit_s,
                        memory_limit_mb=memory_limit_mb,
                    )
                    tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "go":
        go = _resolve_tool(["go"], runner_mode=mode)
        engine = "go-compile"
        if not go:
            return _missing_requirements(lang, engine, ["go"], "Install Go and ensure 'go' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_go_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.go")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[go, "tool", "compile", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "rust":
        rustc = _resolve_tool(["rustc"], runner_mode=mode)
        engine = "rustc-check"
        if not rustc:
            return _missing_requirements(lang, engine, ["rustc"], "Install Rust toolchain and ensure 'rustc' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_rust_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.rs")
                out_file = os.path.join(tmp, f"smoke_{idx}.rmeta")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[rustc, "--edition=2021", "--emit=metadata", "-o", out_file, file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "java":
        javac = _resolve_tool(["javac"], runner_mode=mode)
        engine = "javac-check"
        if not javac:
            return _missing_requirements(lang, engine, ["javac"], "Install JDK and ensure 'javac' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_java_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"Smoke{idx}.java")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[javac, "-Xlint:none", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "c":
        cc = _resolve_tool(["gcc", "clang"], runner_mode=mode)
        engine = "c-syntax"
        if not cc:
            return _missing_requirements(lang, engine, ["gcc|clang"], "Install GCC or Clang and ensure compiler is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_c_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.c")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[cc, "-fsyntax-only", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "cpp":
        cxx = _resolve_tool(["g++", "clang++"], runner_mode=mode)
        engine = "cpp-syntax"
        if not cxx:
            return _missing_requirements(lang, engine, ["g++|clang++"], "Install G++ or Clang++ and ensure compiler is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_cpp_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.cpp")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[cxx, "-fsyntax-only", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "csharp":
        csc = _resolve_tool(["csc", "mcs"], runner_mode=mode)
        engine = "csharp-compile"
        if not csc:
            return _missing_requirements(lang, engine, ["csc|mcs"], "Install .NET SDK/Mono and ensure csc or mcs is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_cs_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.cs")
                out_file = os.path.join(tmp, f"smoke_{idx}.dll")
                Path(file_path).write_text(snippet, encoding="utf-8")
                if os.path.basename(csc).lower().startswith("mcs"):
                    cmd = [csc, "-target:library", f"-out:{out_file}", file_path]
                else:
                    cmd = [csc, "/nologo", "/target:library", f"/out:{out_file}", file_path]
                res = _run_external_check_isolated(
                    command=cmd,
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "php":
        php = _resolve_tool(["php"], runner_mode=mode)
        engine = "php-lint"
        if not php:
            return _missing_requirements(lang, engine, ["php"], "Install PHP and ensure 'php' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_php_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.php")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[php, "-l", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "ruby":
        ruby = _resolve_tool(["ruby"], runner_mode=mode)
        engine = "ruby-check"
        if not ruby:
            return _missing_requirements(lang, engine, ["ruby"], "Install Ruby and ensure 'ruby' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_ruby_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.rb")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[ruby, "-c", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "perl":
        perl = _resolve_tool(["perl"], runner_mode=mode)
        engine = "perl-check"
        if not perl:
            return _missing_requirements(lang, engine, ["perl"], "Install Perl and ensure 'perl' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_perl_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.pl")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[perl, "-c", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "lua":
        luac = _resolve_tool(["luac"], runner_mode=mode)
        engine = "lua-parse"
        if not luac:
            return _missing_requirements(lang, engine, ["luac"], "Install Lua compiler tools and ensure 'luac' is in PATH.")
        with tempfile.TemporaryDirectory(prefix="phoenix_lua_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.lua")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[luac, "-p", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})
    elif lang == "bash":
        bash_mode = mode
        bash = _resolve_tool(["bash"], runner_mode=bash_mode)
        if not bash and mode == "native" and os.name == "nt" and _has_wsl():
            bash_mode = "wsl"
            bash = _resolve_tool(["bash"], runner_mode=bash_mode)
        engine = "bash-parse"
        if not bash:
            return _missing_requirements(lang, engine, ["bash"], "Install Git Bash or enable WSL and ensure Bash is available.")
        with tempfile.TemporaryDirectory(prefix="phoenix_bash_sandbox_") as tmp:
            for idx, snippet in enumerate(snippets, start=1):
                file_path = os.path.join(tmp, f"smoke_{idx}.sh")
                Path(file_path).write_text(snippet, encoding="utf-8")
                res = _run_external_check_isolated(
                    command=[bash, "-n", file_path],
                    timeout_s=timeout_s,
                    cwd=tmp,
                    runner_mode=bash_mode,
                    cpu_limit_s=cpu_limit_s,
                    memory_limit_mb=memory_limit_mb,
                )
                tests.append({"name": f"smoke_{idx}", **res})

    total = len(tests)
    passed = len([t for t in tests if t.get("ok")])
    pass_rate = (float(passed) / float(total)) if total > 0 else 0.0
    out = {
        "ok": True,
        "language": lang,
        "engine": engine or "sandbox",
        "runnable": runnable,
        "isolation_mode": "process_tempdir_env_wsl" if mode == "wsl" else "process_tempdir_env",
        "runner_mode": mode,
        "limits": {
            "cpu_seconds": int(cpu_limit_s) if cpu_limit_s is not None else _sandbox_cpu_limit_seconds(),
            "memory_mb": int(memory_limit_mb) if memory_limit_mb is not None else _sandbox_memory_limit_mb(),
        },
        "total": total,
        "passed": passed,
        "failed": max(0, total - passed),
        "pass_rate": pass_rate,
        "tests": tests,
    }
    failure_classes: Dict[str, int] = {}
    infra_errors = 0
    for t in tests:
        cls = str(t.get("failure_class") or ("none" if t.get("ok") else "unknown"))
        failure_classes[cls] = int(failure_classes.get(cls) or 0) + 1
        if bool(t.get("infra_error")):
            infra_errors += 1
    out["failure_classes"] = failure_classes
    out["infra_errors"] = infra_errors
    non_none = {k: v for k, v in failure_classes.items() if k != "none"}
    if non_none:
        out["primary_failure_class"] = sorted(non_none.items(), key=lambda kv: kv[1], reverse=True)[0][0]
    else:
        out["primary_failure_class"] = "none"
    logger.info(
        "[knowledge-sandbox] run | language=%s engine=%s runnable=%s passed=%s total=%s pass_rate=%.2f",
        lang,
        out["engine"],
        out["runnable"],
        passed,
        total,
        pass_rate,
    )
    return out


def _base_delta_from_pass_rate(pass_rate: float) -> float:
    if pass_rate >= 0.95:
        return 0.06
    if pass_rate >= 0.75:
        return 0.00
    if pass_rate >= 0.50:
        return -0.02
    return -0.06


def evaluate_sources_for_language(
    *,
    language: str,
    topic: str | None = None,
    limit: int = 100,
    dry_run: bool = False,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    lang = (language or "").strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        return {"ok": False, "error": f"unsupported language: {lang}", "supported": sorted(SUPPORTED_LANGUAGES)}

    suite = run_language_sandbox(
        lang,
        timeout_s=timeout_s,
        runner_mode=runner_mode,
        cpu_limit_s=cpu_limit_s,
        memory_limit_mb=memory_limit_mb,
    )
    if not suite.get("ok"):
        return suite

    lim = max(1, min(int(limit or 100), 1000))
    target_topic = (topic or "").strip() or lang
    base = store.search_items(query="", topic=target_topic, limit=lim)
    if not base.get("ok"):
        return {"ok": False, "error": base.get("error", "search failed")}
    items = base.get("items") or []
    if not items:
        return {"ok": True, "language": lang, "topic": target_topic, "suite": suite, "count": 0, "updated": 0, "items": []}

    doc_hosts = _load_doc_hosts(lang)
    suite_runnable = bool(suite.get("runnable"))
    suite_pass_rate = float(suite.get("pass_rate") or 0.0)
    suite_passed = bool(suite_runnable and suite_pass_rate >= 0.50)
    suite_failure_classes = dict(suite.get("failure_classes") or {})
    suite_primary_failure_class = str(suite.get("primary_failure_class") or ("none" if suite_passed else "unknown"))
    suite_infra_errors = int(suite.get("infra_errors") or 0)
    if not suite_runnable:
        base_delta = -0.05
    else:
        base_delta = _base_delta_from_pass_rate(suite_pass_rate)
    changes = []
    updated = 0
    for it in items:
        item_id = int(it.get("id") or 0)
        if item_id <= 0:
            continue
        source_url = str(it.get("source_url") or "").strip()
        source = str(it.get("source") or "").strip().lower()
        status = str(it.get("status") or "raw").strip().lower()
        bonus = 0.0
        try:
            host = (urlparse(source_url).netloc or "").lower()
        except Exception:
            host = ""
        if host and host in doc_hosts:
            bonus += 0.02
        if source in {"seed_docs", "manual"}:
            bonus += 0.01
        if not source_url:
            bonus -= 0.02
        if status == "raw":
            bonus -= 0.01

        # Never reward sources when the language suite itself failed/unavailable.
        if not suite_passed and bonus > 0.0:
            bonus = 0.0
        delta = max(-0.20, min(0.20, base_delta + bonus))
        eval_details = {
            "suite_pass_rate": suite.get("pass_rate"),
            "suite_runnable": suite_runnable,
            "suite_passed": suite_passed,
            "suite_failure_classes": suite_failure_classes,
            "suite_primary_failure_class": suite_primary_failure_class,
            "suite_infra_errors": suite_infra_errors,
            "suite_isolation_mode": suite.get("isolation_mode"),
            "suite_runner_mode": suite.get("runner_mode"),
            "suite_limits": suite.get("limits"),
            "source": source,
            "source_url": source_url,
            "source_host": host,
            "doc_host_match": bool(host and host in doc_hosts),
            "base_delta": base_delta,
            "bonus": bonus,
            "language": lang,
            "failure_class": "none" if suite_passed else suite_primary_failure_class,
            "infra_error": bool(suite_infra_errors > 0),
        }

        if dry_run:
            changes.append({"item_id": item_id, "delta": delta, "details": eval_details, "dry_run": True})
            continue

        applied = store.apply_sandbox_eval_result(
            item_id=item_id,
            language=lang,
            engine=str(suite.get("engine") or "sandbox"),
            passed=suite_passed,
            delta=delta,
            reason="language_sandbox_eval",
            details=eval_details,
        )
        changes.append(applied)
        if applied.get("ok"):
            updated += 1

    logger.info(
        "[knowledge-sandbox] evaluate_sources | language=%s topic=%s count=%s updated=%s dry_run=%s",
        lang,
        target_topic,
        len(items),
        updated,
        bool(dry_run),
    )
    return {
        "ok": True,
        "language": lang,
        "topic": target_topic,
        "suite": suite,
        "count": len(items),
        "updated": updated,
        "dry_run": bool(dry_run),
        "items": changes,
    }


def evaluate_all_supported_languages(
    *,
    topic_mode: str = "language",
    limit_per_language: int = 100,
    dry_run: bool = False,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    mode = (topic_mode or "language").strip().lower()
    if mode not in {"language", "programming"}:
        mode = "language"

    results = []
    total_updated = 0
    total_items = 0
    for lang in sorted(SUPPORTED_LANGUAGES):
        topic = lang if mode == "language" else "programming"
        res = evaluate_sources_for_language(
            language=lang,
            topic=topic,
            limit=limit_per_language,
            dry_run=dry_run,
            timeout_s=timeout_s,
            runner_mode=runner_mode,
            cpu_limit_s=cpu_limit_s,
            memory_limit_mb=memory_limit_mb,
        )
        results.append(res)
        if res.get("ok"):
            total_updated += int(res.get("updated") or 0)
            total_items += int(res.get("count") or 0)

    logger.info(
        "[knowledge-sandbox] evaluate_all | languages=%s items=%s updated=%s dry_run=%s topic_mode=%s",
        len(results),
        total_items,
        total_updated,
        bool(dry_run),
        mode,
    )
    return {
        "ok": True,
        "topic_mode": mode,
        "languages": sorted(SUPPORTED_LANGUAGES),
        "results": results,
        "total_items": total_items,
        "total_updated": total_updated,
        "dry_run": bool(dry_run),
        "runner_mode": _sanitize_runner_mode(runner_mode),
        "limits": {
            "cpu_seconds": int(cpu_limit_s) if cpu_limit_s is not None else _sandbox_cpu_limit_seconds(),
            "memory_mb": int(memory_limit_mb) if memory_limit_mb is not None else _sandbox_memory_limit_mb(),
        },
    }


def list_supported_languages() -> Dict[str, Any]:
    return {"ok": True, "languages": sorted(SUPPORTED_LANGUAGES), "count": len(SUPPORTED_LANGUAGES)}


def get_runner_readiness(*, languages: List[str] | None = None) -> Dict[str, Any]:
    langs = _resolve_languages(languages)
    if not langs:
        return {"ok": False, "error": "no valid languages provided"}

    wsl_available = _has_wsl() if os.name == "nt" else False
    rows = []
    for lang in langs:
        reqs = list(LANGUAGE_TOOL_REQUIREMENTS.get(lang) or [])
        native_missing = []
        wsl_missing = []
        for tid in reqs:
            meta = TOOLING_CATALOG.get(tid) or {}
            bins = list(meta.get("check_bins") or [])
            if not _resolve_tool(bins, runner_mode="native"):
                native_missing.append(tid)
            if wsl_available:
                if not _resolve_tool(bins, runner_mode="wsl"):
                    wsl_missing.append(tid)
            else:
                wsl_missing.append(tid)

        rows.append(
            {
                "language": lang,
                "required_tools": reqs,
                "native_ok": len(native_missing) == 0,
                "native_missing": native_missing,
                "wsl_ok": wsl_available and (len(wsl_missing) == 0),
                "wsl_missing": wsl_missing,
            }
        )

    return {
        "ok": True,
        "platform": platform.system().lower(),
        "wsl_available": bool(wsl_available),
        "languages": langs,
        "items": rows,
        "count": len(rows),
    }


def get_wsl_install_plan(*, languages: List[str] | None = None) -> Dict[str, Any]:
    langs = _resolve_languages(languages)
    if not langs:
        return {"ok": False, "error": "no valid languages provided"}
    if os.name != "nt":
        return {"ok": False, "error": "wsl install plan is only relevant on windows hosts"}

    readiness = get_runner_readiness(languages=langs)
    if not readiness.get("ok"):
        return readiness

    items = readiness.get("items") or []
    missing_tools = sorted(
        {
            t
            for it in items
            for t in (it.get("wsl_missing") or [])
            if str(t or "").strip()
        }
    )
    missing_pkgs = sorted(
        {
            pkg
            for tool in missing_tools
            for pkg in str(WSL_APT_PACKAGE_BY_TOOL.get(tool) or "").split()
            if pkg
        }
    )

    cmd = ""
    if missing_pkgs:
        cmd = "sudo apt-get update && sudo apt-get install -y " + " ".join(missing_pkgs)

    return {
        "ok": True,
        "wsl_available": bool(readiness.get("wsl_available")),
        "languages": langs,
        "missing_tools": missing_tools,
        "missing_packages": missing_pkgs,
        "install_command": cmd,
        "note": "Run inside WSL terminal. Some package names may vary by distro.",
    }


def _winget_id_for_tool(tool_id: str) -> str:
    meta = TOOLING_CATALOG.get(tool_id) or {}
    for method in (meta.get("install_methods") or []):
        if str(method.get("kind") or "").strip().lower() != "winget":
            continue
        cmd = list(method.get("command") or [])
        for idx, part in enumerate(cmd):
            if str(part).strip().lower() == "--id" and idx + 1 < len(cmd):
                return str(cmd[idx + 1]).strip()
    return ""


def get_cross_platform_install_plan(
    *,
    languages: List[str] | None = None,
    platform_target: str | None = None,
) -> Dict[str, Any]:
    langs = _resolve_languages(languages)
    if not langs:
        return {"ok": False, "error": "no valid languages provided"}

    readiness = get_runner_readiness(languages=langs)
    if not readiness.get("ok"):
        return readiness
    items = readiness.get("items") or []

    windows_missing_tools = sorted(
        {
            t
            for it in items
            for t in (it.get("native_missing") or [])
            if str(t or "").strip()
        }
    )
    winget_ids = sorted({wid for t in windows_missing_tools for wid in [_winget_id_for_tool(t)] if wid})
    winget_commands = [f"winget install -e --id {wid}" for wid in winget_ids]

    linux_missing_tools = sorted(
        {
            t
            for it in items
            for t in (it.get("wsl_missing") or [])
            if str(t or "").strip()
        }
    )
    linux_pkgs = sorted(
        {
            pkg
            for tool in linux_missing_tools
            for pkg in str(WSL_APT_PACKAGE_BY_TOOL.get(tool) or "").split()
            if pkg
        }
    )
    linux_cmd = ""
    if linux_pkgs:
        linux_cmd = "sudo apt-get update && sudo apt-get install -y " + " ".join(linux_pkgs)

    plans = {
        "windows": {
            "missing_tools": windows_missing_tools,
            "winget_ids": winget_ids,
            "commands": winget_commands,
            "note": "Run in elevated PowerShell on Windows. winget required.",
        },
        "linux": {
            "missing_tools": linux_missing_tools,
            "missing_packages": linux_pkgs,
            "install_command": linux_cmd,
            "note": "APT baseline. Package names can differ by distro.",
        },
    }

    target = str(platform_target or "").strip().lower()
    if target in {"windows", "linux"}:
        plans = {target: plans[target]}

    return {
        "ok": True,
        "platform": platform.system().lower(),
        "wsl_available": bool(readiness.get("wsl_available")),
        "languages": langs,
        "plans": plans,
    }


def _run_batch_job(job_id: str) -> None:
    with _JOBS_LOCK:
        job = _BATCH_JOBS.get(job_id)
        if not job:
            return
        job["status"] = "running"
        job["started_at"] = _utc_now()

    languages = sorted(SUPPORTED_LANGUAGES)
    for lang in languages:
        with _JOBS_LOCK:
            job = _BATCH_JOBS.get(job_id)
            if not job:
                return
            job["current_language"] = lang
        try:
            topic = lang if job.get("topic_mode") == "language" else "programming"
            res = evaluate_sources_for_language(
                language=lang,
                topic=topic,
                limit=int(job.get("limit_per_language") or 100),
                dry_run=bool(job.get("dry_run")),
                timeout_s=int(job.get("timeout_s") or 8),
                runner_mode=str(job.get("runner_mode") or "native"),
                cpu_limit_s=int(job.get("cpu_limit_s") or _sandbox_cpu_limit_seconds()),
                memory_limit_mb=int(job.get("memory_limit_mb") or _sandbox_memory_limit_mb()),
            )
        except Exception as exc:
            res = {"ok": False, "language": lang, "error": str(exc)}

        with _JOBS_LOCK:
            job = _BATCH_JOBS.get(job_id)
            if not job:
                return
            job["results"].append(res)
            job["done_count"] = int(job.get("done_count") or 0) + 1
            if res.get("ok"):
                job["total_items"] = int(job.get("total_items") or 0) + int(res.get("count") or 0)
                job["total_updated"] = int(job.get("total_updated") or 0) + int(res.get("updated") or 0)
            else:
                err_entry = {"language": lang, "error": str(res.get("error") or "unknown error")}
                if res.get("missing_requirements"):
                    err_entry["missing_requirements"] = res.get("missing_requirements")
                if res.get("hint"):
                    err_entry["hint"] = res.get("hint")
                job["errors"].append(err_entry)

    with _JOBS_LOCK:
        job = _BATCH_JOBS.get(job_id)
        if not job:
            return
        job["status"] = "done"
        job["current_language"] = None
        job["finished_at"] = _utc_now()

    logger.info(
        "[knowledge-sandbox] async batch done | job_id=%s topic_mode=%s total_items=%s total_updated=%s errors=%s",
        job_id,
        job.get("topic_mode"),
        job.get("total_items"),
        job.get("total_updated"),
        len(job.get("errors") or []),
    )


def start_evaluate_all_job(
    *,
    topic_mode: str = "language",
    limit_per_language: int = 100,
    dry_run: bool = False,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    mode = (topic_mode or "language").strip().lower()
    if mode not in {"language", "programming"}:
        mode = "language"
    runner_mode_v = _sanitize_runner_mode(runner_mode)
    cpu_limit_v = int(cpu_limit_s) if cpu_limit_s is not None else _sandbox_cpu_limit_seconds()
    memory_limit_v = int(memory_limit_mb) if memory_limit_mb is not None else _sandbox_memory_limit_mb()

    job_id = str(uuid.uuid4())
    languages = sorted(SUPPORTED_LANGUAGES)
    job = {
        "job_id": job_id,
        "status": "queued",
        "created_at": _utc_now(),
        "started_at": None,
        "finished_at": None,
        "topic_mode": mode,
        "limit_per_language": max(1, min(int(limit_per_language or 100), 1000)),
        "dry_run": bool(dry_run),
        "timeout_s": max(2, min(int(timeout_s or 8), 60)),
        "runner_mode": runner_mode_v,
        "cpu_limit_s": max(1, min(cpu_limit_v, 60)),
        "memory_limit_mb": max(64, min(memory_limit_v, 16384)),
        "languages": languages,
        "total_count": len(languages),
        "done_count": 0,
        "current_language": None,
        "total_items": 0,
        "total_updated": 0,
        "errors": [],
        "results": [],
    }

    with _JOBS_LOCK:
        _BATCH_JOBS[job_id] = job
        if len(_BATCH_JOBS) > _MAX_BATCH_JOBS:
            keys = sorted(_BATCH_JOBS.keys(), key=lambda k: _BATCH_JOBS[k].get("created_at") or "")
            overflow = max(0, len(_BATCH_JOBS) - _MAX_BATCH_JOBS)
            for k in keys[:overflow]:
                _BATCH_JOBS.pop(k, None)

    thread = threading.Thread(target=_run_batch_job, args=(job_id,), daemon=True)
    thread.start()
    logger.info(
        "[knowledge-sandbox] async batch started | job_id=%s topic_mode=%s dry_run=%s limit_per_language=%s timeout_s=%s runner_mode=%s cpu_limit_s=%s memory_limit_mb=%s",
        job_id,
        mode,
        bool(dry_run),
        int(job["limit_per_language"]),
        int(job["timeout_s"]),
        runner_mode_v,
        int(job["cpu_limit_s"]),
        int(job["memory_limit_mb"]),
    )
    return {"ok": True, "job_id": job_id, "job": _snapshot_job(job)}


def get_evaluate_all_job(job_id: str) -> Dict[str, Any]:
    jid = (job_id or "").strip()
    if not jid:
        return {"ok": False, "error": "job_id is required"}
    with _JOBS_LOCK:
        job = _BATCH_JOBS.get(jid)
        if not job:
            return {"ok": False, "error": "job not found"}
        return {"ok": True, "job": _snapshot_job(job)}


def list_evaluate_all_jobs(limit: int = 20) -> Dict[str, Any]:
    lim = max(1, min(int(limit or 20), 100))
    with _JOBS_LOCK:
        jobs = sorted(_BATCH_JOBS.values(), key=lambda j: j.get("created_at") or "", reverse=True)[:lim]
        return {"ok": True, "items": [_snapshot_job(j) for j in jobs], "count": len(jobs)}


def _resolve_languages(languages: List[str] | None) -> List[str]:
    if not languages:
        return sorted(SUPPORTED_LANGUAGES)
    out = []
    seen = set()
    for raw in languages:
        lang = str(raw or "").strip().lower()
        if not lang or lang not in SUPPORTED_LANGUAGES or lang in seen:
            continue
        out.append(lang)
        seen.add(lang)
    return sorted(out)


def _refresh_windows_path() -> None:
    if os.name != "nt":
        return
    try:
        import winreg
    except Exception:
        return
    parts = [os.environ.get("PATH") or ""]
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment") as hklm:
            parts.append(str(winreg.QueryValueEx(hklm, "Path")[0] or ""))
    except Exception:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as hkcu:
            parts.append(str(winreg.QueryValueEx(hkcu, "Path")[0] or ""))
    except Exception:
        pass
    merged = []
    seen = set()
    for chunk in ";".join(parts).split(";"):
        p = chunk.strip()
        if not p:
            continue
        key = p.lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(p)
    if merged:
        os.environ["PATH"] = ";".join(merged)


def _tool_probe(tool_id: str) -> Dict[str, Any]:
    meta = TOOLING_CATALOG.get(tool_id) or {}
    bins = list(meta.get("check_bins") or [])
    path = _resolve_tool(bins)
    return {
        "tool_id": tool_id,
        "name": meta.get("name") or tool_id,
        "size_mb": int(meta.get("size_mb") or 0),
        "ok": bool(path),
        "path": path,
        "check_bins": bins,
        "manual_hint": meta.get("manual_hint") or "",
        "has_auto_install": bool(meta.get("install_methods")),
    }


def get_tooling_status(*, languages: List[str] | None = None) -> Dict[str, Any]:
    langs = _resolve_languages(languages)
    if not langs:
        return {"ok": False, "error": "no valid languages provided"}
    required_tool_ids = sorted(
        {
            tool_id
            for lang in langs
            for tool_id in (LANGUAGE_TOOL_REQUIREMENTS.get(lang) or [])
            if tool_id in TOOLING_CATALOG
        }
    )
    tools = [_tool_probe(tid) for tid in required_tool_ids]
    by_tool = {t["tool_id"]: t for t in tools}
    per_language = []
    missing_by_language = {}
    for lang in langs:
        req = list(LANGUAGE_TOOL_REQUIREMENTS.get(lang) or [])
        missing = [tid for tid in req if not bool((by_tool.get(tid) or {}).get("ok"))]
        missing_by_language[lang] = missing
        per_language.append({"language": lang, "required_tools": req, "missing_tools": missing})
    missing_tools = [t for t in tools if not t.get("ok")]
    total_size_mb = sum(int(t.get("size_mb") or 0) for t in missing_tools)
    return {
        "ok": True,
        "languages": langs,
        "per_language": per_language,
        "tools": tools,
        "missing_tools": missing_tools,
        "missing_tools_count": len(missing_tools),
        "missing_tools_total_size_mb": total_size_mb,
        "all_ready": len(missing_tools) == 0,
        "missing_by_language": missing_by_language,
    }


def _install_tool(tool_id: str, timeout_s: int) -> Dict[str, Any]:
    meta = TOOLING_CATALOG.get(tool_id) or {}
    methods = _get_platform_install_methods(tool_id, meta)
    if not methods:
        return {
            "ok": False,
            "status": "manual_required",
            "error": "no auto install method configured",
            "manual_hint": meta.get("manual_hint") or "",
        }
    errors = []
    for method in methods:
        cmd = list(method.get("command") or [])
        if not cmd:
            continue
        started = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=max(60, int(timeout_s)),
                check=False,
                shell=False,
            )
            duration_ms = int((time.perf_counter() - started) * 1000)
            if proc.returncode == 0:
                _refresh_windows_path()
                probe = _tool_probe(tool_id)
                if probe.get("ok"):
                    return {
                        "ok": True,
                        "status": "installed",
                        "method": method.get("kind") or "auto",
                        "command": cmd,
                        "duration_ms": duration_ms,
                        "path": probe.get("path"),
                    }
                errors.append(f"installed but tool still not in PATH ({tool_id})")
                continue
            stderr = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
            errors.append(f"{method.get('kind') or 'auto'} rc={proc.returncode}: {stderr[:260]}")
        except subprocess.TimeoutExpired:
            errors.append(f"{method.get('kind') or 'auto'} timeout")
        except Exception as exc:
            errors.append(f"{method.get('kind') or 'auto'} exception: {exc}")
    return {
        "ok": False,
        "status": "failed",
        "error": "; ".join(errors)[:1200] or "install failed",
        "manual_hint": meta.get("manual_hint") or "",
    }


def _get_platform_install_methods(tool_id: str, meta: Dict[str, Any]) -> List[Dict[str, Any]]:
    methods = list(meta.get("install_methods") or [])
    system_name = platform.system().lower()

    linux_pkgs = {
        "python": {"apt-get": "python3", "dnf": "python3", "pacman": "python", "zypper": "python3"},
        "node": {"apt-get": "nodejs npm", "dnf": "nodejs npm", "pacman": "nodejs npm", "zypper": "nodejs npm"},
        "tsc": {"apt-get": "node-typescript", "dnf": "typescript", "pacman": "typescript", "zypper": "nodejs-typescript"},
        "go": {"apt-get": "golang", "dnf": "golang", "pacman": "go", "zypper": "go"},
        "rustc": {"apt-get": "rustc cargo", "dnf": "rust cargo", "pacman": "rust", "zypper": "rust cargo"},
        "javac": {"apt-get": "openjdk-21-jdk", "dnf": "java-21-openjdk-devel", "pacman": "jdk-openjdk", "zypper": "java-21-openjdk-devel"},
        "c_compiler": {"apt-get": "build-essential", "dnf": "gcc clang", "pacman": "gcc clang", "zypper": "gcc clang"},
        "cpp_compiler": {"apt-get": "g++ clang", "dnf": "gcc-c++ clang", "pacman": "gcc clang", "zypper": "gcc-c++ clang"},
        "csharp_compiler": {"apt-get": "dotnet-sdk-8.0", "dnf": "dotnet-sdk-8.0", "pacman": "dotnet-sdk", "zypper": "dotnet-sdk-8.0"},
        "php": {"apt-get": "php-cli", "dnf": "php-cli", "pacman": "php", "zypper": "php8"},
        "ruby": {"apt-get": "ruby-full", "dnf": "ruby", "pacman": "ruby", "zypper": "ruby"},
        "perl": {"apt-get": "perl", "dnf": "perl", "pacman": "perl", "zypper": "perl"},
        "luac": {"apt-get": "lua5.4", "dnf": "lua", "pacman": "lua", "zypper": "lua54"},
        "bash": {"apt-get": "bash", "dnf": "bash", "pacman": "bash", "zypper": "bash"},
    }
    brew_pkgs = {
        "python": "python",
        "node": "node",
        "tsc": "typescript",
        "go": "go",
        "rustc": "rust",
        "javac": "openjdk",
        "c_compiler": "llvm",
        "cpp_compiler": "llvm",
        "csharp_compiler": "dotnet",
        "php": "php",
        "ruby": "ruby",
        "perl": "perl",
        "luac": "lua",
        "bash": "bash",
    }

    if system_name.startswith("linux"):
        pkg = linux_pkgs.get(tool_id) or {}
        if shutil.which("apt-get") and pkg.get("apt-get"):
            methods.append({"kind": "apt-get", "command": ["sudo", "apt-get", "install", "-y", *str(pkg["apt-get"]).split()]})
        if shutil.which("dnf") and pkg.get("dnf"):
            methods.append({"kind": "dnf", "command": ["sudo", "dnf", "install", "-y", *str(pkg["dnf"]).split()]})
        if shutil.which("pacman") and pkg.get("pacman"):
            methods.append({"kind": "pacman", "command": ["sudo", "pacman", "-S", "--noconfirm", *str(pkg["pacman"]).split()]})
        if shutil.which("zypper") and pkg.get("zypper"):
            methods.append({"kind": "zypper", "command": ["sudo", "zypper", "--non-interactive", "install", *str(pkg["zypper"]).split()]})
    elif system_name.startswith("darwin"):
        brew_pkg = brew_pkgs.get(tool_id)
        if brew_pkg and shutil.which("brew"):
            methods.append({"kind": "brew", "command": ["brew", "install", brew_pkg]})

    # De-duplicate by command signature
    unique = []
    seen = set()
    for m in methods:
        cmd = tuple(m.get("command") or [])
        if not cmd or cmd in seen:
            continue
        seen.add(cmd)
        unique.append(m)
    return unique


def _run_tool_install_job(job_id: str) -> None:
    with _TOOL_JOBS_LOCK:
        job = _TOOL_INSTALL_JOBS.get(job_id)
        if not job:
            return
        job["status"] = "running"
        job["started_at"] = _utc_now()
    tools = list(job.get("tools") or [])
    total = len(tools)
    for idx, tool in enumerate(tools, start=1):
        tool_id = str(tool.get("tool_id") or "")
        with _TOOL_JOBS_LOCK:
            job = _TOOL_INSTALL_JOBS.get(job_id)
            if not job:
                return
            job["current_tool"] = tool_id
            for row in job.get("tools", []):
                if row.get("tool_id") == tool_id:
                    row["status"] = "running"
                    row["started_at"] = _utc_now()
                    break
        result = _install_tool(tool_id, timeout_s=int(job.get("timeout_s") or 1800))
        with _TOOL_JOBS_LOCK:
            job = _TOOL_INSTALL_JOBS.get(job_id)
            if not job:
                return
            for row in job.get("tools", []):
                if row.get("tool_id") != tool_id:
                    continue
                row["finished_at"] = _utc_now()
                row["ok"] = bool(result.get("ok"))
                row["status"] = result.get("status") if not result.get("ok") else "installed"
                row["error"] = result.get("error")
                row["path"] = result.get("path") or row.get("path")
                row["method"] = result.get("method")
                row["manual_hint"] = result.get("manual_hint") or row.get("manual_hint")
                break
            job["done_count"] = idx
            if result.get("ok"):
                job["installed_count"] = int(job.get("installed_count") or 0) + 1
            else:
                job["failed_count"] = int(job.get("failed_count") or 0) + 1
    with _TOOL_JOBS_LOCK:
        job = _TOOL_INSTALL_JOBS.get(job_id)
        if not job:
            return
        job["status"] = "done"
        job["current_tool"] = None
        job["finished_at"] = _utc_now()
        job["progress"] = {"done": total, "total": total, "percent": 100}
    logger.info(
        "[knowledge-sandbox] tooling install done | job_id=%s installed=%s failed=%s total=%s",
        job_id,
        job.get("installed_count"),
        job.get("failed_count"),
        total,
    )


def start_tool_install_job(*, languages: List[str] | None = None, timeout_s: int = 1800) -> Dict[str, Any]:
    status = get_tooling_status(languages=languages)
    if not status.get("ok"):
        return status
    missing = list(status.get("missing_tools") or [])
    job_id = str(uuid.uuid4())
    tools_payload = []
    for it in missing:
        tools_payload.append(
            {
                "tool_id": it.get("tool_id"),
                "name": it.get("name"),
                "size_mb": int(it.get("size_mb") or 0),
                "status": "queued",
                "ok": False,
                "path": it.get("path"),
                "manual_hint": it.get("manual_hint") or "",
                "has_auto_install": bool(it.get("has_auto_install")),
                "error": None,
                "method": None,
                "started_at": None,
                "finished_at": None,
            }
        )
    job = {
        "job_id": job_id,
        "status": "done" if not tools_payload else "queued",
        "created_at": _utc_now(),
        "started_at": None,
        "finished_at": _utc_now() if not tools_payload else None,
        "languages": list(status.get("languages") or []),
        "tools": tools_payload,
        "done_count": 0 if tools_payload else len(tools_payload),
        "installed_count": 0,
        "failed_count": 0,
        "current_tool": None,
        "timeout_s": max(60, min(int(timeout_s or 1800), 7200)),
        "progress": {
            "done": 0 if tools_payload else len(tools_payload),
            "total": len(tools_payload),
            "percent": 0 if tools_payload else 100,
        },
    }
    with _TOOL_JOBS_LOCK:
        _TOOL_INSTALL_JOBS[job_id] = job
        if len(_TOOL_INSTALL_JOBS) > _MAX_TOOL_INSTALL_JOBS:
            keys = sorted(_TOOL_INSTALL_JOBS.keys(), key=lambda k: _TOOL_INSTALL_JOBS[k].get("created_at") or "")
            overflow = max(0, len(_TOOL_INSTALL_JOBS) - _MAX_TOOL_INSTALL_JOBS)
            for k in keys[:overflow]:
                _TOOL_INSTALL_JOBS.pop(k, None)
    if tools_payload:
        thread = threading.Thread(target=_run_tool_install_job, args=(job_id,), daemon=True)
        thread.start()
        logger.info(
            "[knowledge-sandbox] tooling install started | job_id=%s languages=%s tools=%s",
            job_id,
            ",".join(job["languages"]),
            len(tools_payload),
        )
    return {"ok": True, "job_id": job_id, "job": _snapshot_job(job), "tooling_status": status}


def get_tool_install_job(job_id: str) -> Dict[str, Any]:
    jid = (job_id or "").strip()
    if not jid:
        return {"ok": False, "error": "job_id is required"}
    with _TOOL_JOBS_LOCK:
        job = _TOOL_INSTALL_JOBS.get(jid)
        if not job:
            return {"ok": False, "error": "job not found"}
        snap = _snapshot_job(job)
    total = len(snap.get("tools") or [])
    done = int(snap.get("done_count") or 0)
    percent = int((done / total) * 100) if total > 0 else 100
    snap["progress"] = {"done": done, "total": total, "percent": percent}
    return {"ok": True, "job": snap}
