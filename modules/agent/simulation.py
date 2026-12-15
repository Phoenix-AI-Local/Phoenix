import os
import subprocess
import time
from typing import Dict, Optional

try:
    from modules.logger import logger
except Exception:
    import logging
    logger = logging.getLogger("agent_simulation")


def run_simulation(
    command: str,
    cwd: Optional[str] = None,
    timeout_seconds: int = 15,
) -> Dict:
    """
    Executes a simulation or test command in a subprocess.
    Captures stdout, stderr, exit_code, and execution time.
    """
    cmd_str = (command or "").strip()
    if not cmd_str:
        return {
            "ok": True,
            "skipped": True,
            "command": "",
            "exit_code": 0,
            "stdout": "",
            "stderr": "",
            "error": None,
            "duration_ms": 0,
        }

    work_dir = cwd or os.getcwd()
    start_time = time.time()
    logger.info("[agent-simulation] running simulation command=%r cwd=%r timeout=%ds", cmd_str, work_dir, timeout_seconds)

    try:
        process = subprocess.run(
            cmd_str,
            shell=True,
            cwd=work_dir,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            encoding="utf-8",
            errors="replace",
        )
        duration_ms = int((time.time() - start_time) * 1000)
        success = process.returncode == 0
        stdout = process.stdout or ""
        stderr = process.stderr or ""

        logger.info(
            "[agent-simulation] completed command=%r exit_code=%d duration=%dms ok=%s",
            cmd_str,
            process.returncode,
            duration_ms,
            success,
        )

        return {
            "ok": success,
            "skipped": False,
            "command": cmd_str,
            "exit_code": process.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "error": None if success else f"Process exited with status {process.returncode}",
            "duration_ms": duration_ms,
        }

    except subprocess.TimeoutExpired as exc:
        duration_ms = int((time.time() - start_time) * 1000)
        logger.warning("[agent-simulation] timeout exceeded for command=%r after %ds", cmd_str, timeout_seconds)
        return {
            "ok": False,
            "skipped": False,
            "command": cmd_str,
            "exit_code": -1,
            "stdout": (exc.stdout or "") if hasattr(exc, "stdout") else "",
            "stderr": (exc.stderr or "") if hasattr(exc, "stderr") else "",
            "error": f"Simulation command timed out after {timeout_seconds} seconds",
            "duration_ms": duration_ms,
        }
    except Exception as exc:
        duration_ms = int((time.time() - start_time) * 1000)
        logger.error("[agent-simulation] error executing command=%r: %s", cmd_str, exc)
        return {
            "ok": False,
            "skipped": False,
            "command": cmd_str,
            "exit_code": -1,
            "stdout": "",
            "stderr": "",
            "error": str(exc),
            "duration_ms": duration_ms,
        }
