"""
Phoenix Coder Plugin Tools (Opt-In @phoenix_tool).

Provides atomic `apply_and_test_patch`:
  1. Policy & workspace boundary check
  2. Pre-write Python syntax validation
  3. Automatic backup in backups/tool_edits/
  4. Apply patch
  5. Run verification (unittest file, custom test snippet, or import/compile check)
  6. Keep patch + hot-reload on PASS, or automatic instant rollback to backup on FAIL
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Dict

from modules.llm.tool_registry import phoenix_tool


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _python_exe() -> str:
    root = _assistant_root()
    venv_py = os.path.join(root, "venv", "Scripts", "python.exe") if sys.platform == "win32" else os.path.join(root, "venv", "bin", "python")
    return venv_py if os.path.isfile(venv_py) else sys.executable


@phoenix_tool(
    name="apply_and_test_patch",
    description=(
        "Atomare Edit->Test->Auto-Rollback Pipeline im Phoenix-Workspace: "
        "Erstellt Backup, wendet Patch an, führt Verifikation aus (test_file, test_code oder Import-Check) "
        "und rollt bei Testfehler automatisch sofort auf das Backup zurück."
    ),
    risk="medium",
    category="coder",
    parameters={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Dateipfad innerhalb von F:\\KI\\assistant (z. B. 'modules/observability/service.py').",
            },
            "target": {
                "type": "string",
                "description": "Exakter bestehender Textblock, der ersetzt werden soll.",
            },
            "replacement": {
                "type": "string",
                "description": "Neuer Textblock als Ersatz für target.",
            },
            "test_file": {
                "type": "string",
                "description": "Optional: Testdatei (z. B. 'tests/test_tool_calling.py'), die via unittest ausgeführt wird.",
            },
            "test_code": {
                "type": "string",
                "description": "Optional: Python-Verifikations-Snippet (z. B. Assertions), das nach dem Patch ausgeführt wird.",
            },
            "timeout_s": {
                "type": "integer",
                "description": "Timeout für den Testlauf in Sekunden (Standard: 25, Maximum: 60).",
            },
        },
        "required": ["path", "target", "replacement"],
    },
)
def apply_and_test_patch(args: Dict[str, Any]) -> Dict[str, Any]:
    from modules.llm.tool_calling import _check_path_policy

    raw_path = str(args.get("path") or "").strip()
    target = str(args.get("target") or "")
    replacement = str(args.get("replacement") or "")
    test_file = str(args.get("test_file") or "").strip()
    test_code = str(args.get("test_code") or "").strip()
    timeout_s = min(60, max(3, int(args.get("timeout_s") or 25)))

    allowed, abs_p, reason = _check_path_policy(raw_path)
    if not allowed:
        return {"ok": False, "policy_blocked": True, "rolled_back": False, "error": reason}

    root = os.path.abspath(_assistant_root())
    try:
        in_workspace = os.path.commonpath([root, abs_p]) == root
    except ValueError:
        in_workspace = False

    if not in_workspace:
        return {
            "ok": False,
            "policy_blocked": True,
            "rolled_back": False,
            "error": f"Security-Policy: Schreibzugriff ist nur innerhalb von {root} erlaubt.",
        }
    if "\\.git\\" in abs_p.lower() or "/.git/" in abs_p.lower():
        return {
            "ok": False,
            "policy_blocked": True,
            "rolled_back": False,
            "error": "Security-Policy: .git-Verzeichnis darf nicht bearbeitet werden.",
        }
    if not os.path.isfile(abs_p):
        return {"ok": False, "rolled_back": False, "error": f"Datei nicht gefunden: {abs_p}"}
    if not target:
        return {"ok": False, "rolled_back": False, "error": "Parameter 'target' darf nicht leer sein."}

    with open(abs_p, "r", encoding="utf-8", errors="replace") as f:
        original = f.read()

    if target not in original:
        return {
            "ok": False,
            "rolled_back": False,
            "error": "Der angegebene 'target'-Textblock wurde in der Datei nicht exakt gefunden.",
        }

    updated = original.replace(target, replacement, 1)

    # Pre-write syntax check for Python files
    is_py = abs_p.lower().endswith(".py")
    if is_py:
        try:
            compile(updated, abs_p, "exec")
        except SyntaxError as exc:
            return {
                "ok": False,
                "rolled_back": False,
                "error": f"Pre-flight Syntax-Check fehlgeschlagen (Datei unverändert): {exc}",
            }

    # Create backup before mutation
    backup_dir = os.path.join(root, "backups", "tool_edits")
    os.makedirs(backup_dir, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(backup_dir, f"{os.path.basename(abs_p)}.{ts}.atomic.bak")
    shutil.copy2(abs_p, backup_path)

    # Apply patch
    try:
        with open(abs_p, "w", encoding="utf-8") as f:
            f.write(updated)
    except Exception as exc:
        shutil.copy2(backup_path, abs_p)
        return {"ok": False, "rolled_back": True, "backup_path": backup_path, "error": f"Schreibfehler (zurückgerollt): {exc}"}

    # Build verification command
    py = _python_exe()
    creationflags = 0x08000000 if sys.platform == "win32" else 0
    verify_mode = "compile_and_import"
    cmd = []

    if test_file:
        ok_tf, abs_tf, reason_tf = _check_path_policy(test_file)
        if not ok_tf or not os.path.isfile(abs_tf):
            shutil.copy2(backup_path, abs_p)
            return {
                "ok": False,
                "rolled_back": True,
                "backup_path": backup_path,
                "error": f"Ungültige test_file '{test_file}' (zurückgerollt): {reason_tf or 'nicht gefunden'}",
            }
        verify_mode = f"unittest:{os.path.relpath(abs_tf, root)}"
        rel_tf = os.path.relpath(abs_tf, root)
        cmd = [py, "-m", "unittest", rel_tf]
    elif test_code:
        verify_mode = "test_code_snippet"
        cmd = [py, "-c", test_code]
    elif is_py:
        rel_p = os.path.relpath(abs_p, root)
        if rel_p.startswith("modules" + os.sep) or rel_p.startswith("modules/"):
            mod_name = os.path.splitext(rel_p)[0].replace("\\", ".").replace("/", ".")
            verify_mode = f"import_check:{mod_name}"
            cmd = [py, "-c", f"import importlib; importlib.import_module({mod_name!r}); print('IMPORT_OK')"]
        else:
            verify_mode = "py_compile"
            cmd = [py, "-m", "py_compile", abs_p]
    else:
        verify_mode = "non_python_saved"

    test_stdout = ""
    test_stderr = ""
    test_passed = True

    if cmd:
        try:
            proc = subprocess.run(
                cmd,
                cwd=root,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                creationflags=creationflags,
            )
            test_stdout = (proc.stdout or "")[-2000:]
            test_stderr = (proc.stderr or "")[-2000:]
            test_passed = proc.returncode == 0
        except subprocess.TimeoutExpired:
            test_passed = False
            test_stderr = f"Verifikation nach {timeout_s}s wegen Timeout abgebrochen."
        except Exception as exc:
            test_passed = False
            test_stderr = f"Verifikations-Ausführung fehlgeschlagen: {exc}"

    if not test_passed:
        # Automatic atomic rollback
        shutil.copy2(backup_path, abs_p)
        return {
            "ok": False,
            "committed": False,
            "rolled_back": True,
            "path": abs_p,
            "backup_path": os.path.relpath(backup_path, root),
            "verify_mode": verify_mode,
            "test_stdout": test_stdout,
            "test_stderr": test_stderr,
            "error": f"Verifikation ({verify_mode}) fehlgeschlagen – Datei automatisch auf Backup zurückgerollt!",
        }

    # Test passed -> hot-reload module if currently loaded in process
    reloaded_module = None
    if is_py:
        try:
            rel_mod = os.path.relpath(abs_p, root)
            if rel_mod.startswith("modules" + os.sep) or rel_mod.startswith("modules/"):
                mod_name = os.path.splitext(rel_mod)[0].replace("\\", ".").replace("/", ".")
                if mod_name in sys.modules:
                    importlib.reload(sys.modules[mod_name])
                    reloaded_module = mod_name
        except Exception:
            pass

    return {
        "ok": True,
        "committed": True,
        "rolled_back": False,
        "path": abs_p,
        "backup_path": os.path.relpath(backup_path, root),
        "verify_mode": verify_mode,
        "reloaded_module": reloaded_module,
        "test_stdout": test_stdout,
        "test_stderr": test_stderr,
        "message": f"Patch erfolgreich angewendet und via {verify_mode} verifiziert.",
    }
