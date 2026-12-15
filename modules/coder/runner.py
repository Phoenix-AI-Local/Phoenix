# modules/coder/runner.py
"""
Phoenix Coder - Python Subprocess & Sandbox Execution Engine
Ermöglicht das sichere Ausführen von Python-Code-Snippets und Script-Dateien
in der Projekt-Laufzeitumgebung (venv) mit Timeout-Schutz, Output-Capture
und Fehlerdiagnose.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import subprocess
from typing import Any, Dict, List, Optional

from modules.logger import logger
from modules.coder.workspace import assistant_root, resolve_target


def get_python_executable() -> str:
    """Ermittelt den Pfad zum venv-Python-Interpreter."""
    root = assistant_root()
    # 1. Lokales venv im Projekt bevorzugen
    venv_py_win = os.path.join(root, "venv", "Scripts", "python.exe")
    if os.path.isfile(venv_py_win):
        return venv_py_win
    venv_py_unix = os.path.join(root, "venv", "bin", "python")
    if os.path.isfile(venv_py_unix):
        return venv_py_unix
    # 2. Fallback auf aktuellen Interpreter
    return sys.executable


def run_python_code(
    code: str,
    *,
    timeout_s: int = 15,
    max_output_chars: int = 8000,
    cwd: Optional[str] = None,
    extra_args: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Führt einen Python-Codeblock in einem isolierten temporären Script aus.
    Gibt stdout, stderr, exit_code und duration_ms zurück.
    """
    clean_code = str(code or "").strip()
    if not clean_code:
        return {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": "Kein Python-Code zur Ausführung übergeben.",
            "duration_ms": 0.0,
        }

    work_dir = cwd or assistant_root()
    python_bin = get_python_executable()

    # Erstelle temporäre Scriptdatei
    temp_file = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            delete=False,
            encoding="utf-8",
            dir=tempfile.gettempdir(),
        ) as f:
            f.write("# -*- coding: utf-8 -*-\n")
            f.write(clean_code + "\n")
            temp_file = f.name

        cmd = [python_bin, temp_file]
        if extra_args:
            cmd.extend(extra_args)

        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd,
            cwd=work_dir,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            encoding="utf-8",
            errors="replace",
        )
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()

        # Kürzen falls zu lang
        truncated = False
        if len(stdout) > max_output_chars:
            stdout = stdout[:max_output_chars] + f"\n... [Ausgabe nach {max_output_chars} Zeichen gekürzt]"
            truncated = True
        if len(stderr) > max_output_chars:
            stderr = stderr[:max_output_chars] + f"\n... [Fehlerausgabe nach {max_output_chars} Zeichen gekürzt]"
            truncated = True

        ok = proc.returncode == 0
        logger.info(
            "[coder_runner] snippet executed | ok=%s exit_code=%d ms=%.2f stdout_len=%d",
            ok, proc.returncode, duration_ms, len(stdout)
        )

        return {
            "ok": ok,
            "exit_code": proc.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "duration_ms": duration_ms,
            "truncated": truncated,
            "python_bin": python_bin,
        }

    except subprocess.TimeoutExpired:
        logger.warning("[coder_runner] execution timed out after %ds", timeout_s)
        return {
            "ok": False,
            "exit_code": 124,
            "stdout": "",
            "stderr": f"❌ Timeout: Die Ausführung wurde nach {timeout_s} Sekunden abgebrochen.",
            "duration_ms": timeout_s * 1000.0,
            "timeout": True,
        }
    except Exception as exc:
        logger.error("[coder_runner] execution exception: %s", exc, exc_info=True)
        return {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": f"❌ Systemfehler beim Starten des Python-Prozesses: {exc}",
            "duration_ms": 0.0,
        }
    finally:
        if temp_file and os.path.exists(temp_file):
            try:
                os.remove(temp_file)
            except Exception:
                pass


def run_script_file(
    file_path: str,
    *,
    args: Optional[List[str]] = None,
    timeout_s: int = 20,
    max_output_chars: int = 8000,
) -> Dict[str, Any]:
    """
    Führt eine bestehende Python-Datei im Workspace aus.
    """
    res = resolve_target(file_path, for_write=False)
    if not res.get("ok"):
        return {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Datei nicht gefunden: {res.get('error', file_path)}",
            "duration_ms": 0.0,
        }

    abs_path = res["abs_path"]
    if not os.path.isfile(abs_path):
        return {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Ungültiger Pfad (keine Datei): {abs_path}",
            "duration_ms": 0.0,
        }

    python_bin = get_python_executable()
    cmd = [python_bin, abs_path]
    if args:
        cmd.extend(args)

    work_dir = os.path.dirname(abs_path) or assistant_root()

    try:
        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd,
            cwd=work_dir,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            encoding="utf-8",
            errors="replace",
        )
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()

        ok = proc.returncode == 0
        logger.info(
            "[coder_runner] script file executed | file=%s ok=%s exit_code=%d ms=%.2f",
            file_path, ok, proc.returncode, duration_ms
        )

        return {
            "ok": ok,
            "exit_code": proc.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "duration_ms": duration_ms,
            "target_file": file_path,
            "python_bin": python_bin,
        }

    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "exit_code": 124,
            "stdout": "",
            "stderr": f"❌ Timeout: Die Script-Ausführung von `{file_path}` wurde nach {timeout_s}s abgebrochen.",
            "duration_ms": timeout_s * 1000.0,
            "timeout": True,
        }
    except Exception as exc:
        return {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": f"❌ Fehler bei Ausführung von `{file_path}`: {exc}",
            "duration_ms": 0.0,
        }
