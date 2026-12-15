import os
import subprocess
import time
import requests
import platform
import shutil
from modules.logger import logger

_OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
_OLLAMA_TAGS_URL = _OLLAMA_BASE_URL + "/api/tags"
_OLLAMA_VERSION_URL = _OLLAMA_BASE_URL + "/api/version"

def _default_models_path() -> str:
    env_path = (os.environ.get("OLLAMA_MODELS_PATH") or os.environ.get("OLLAMA_MODELS") or "").strip()
    if env_path:
        return env_path
    if platform.system().lower().startswith("win"):
        for cand in [r"F:\KI\ollama\models", r"F:\ollama\models", r"G:\ollama\models"]:
            if os.path.isdir(cand):
                return cand
        return os.path.join(os.path.expanduser("~"), ".ollama", "models")
    return os.path.join(os.path.expanduser("~"), ".ollama", "models")


OLLAMA_MODELS_PATH = _default_models_path()


def ollama_running():
    try:
        if _ollama_api_ready(timeout=1.5):
            return True
        r = requests.get(_OLLAMA_BASE_URL, timeout=1)
        return r.status_code == 200
    except requests.RequestException:
        return False


def _ollama_api_ready(timeout: float = 2.0) -> bool:
    for url in (_OLLAMA_TAGS_URL, _OLLAMA_VERSION_URL, _OLLAMA_BASE_URL):
        try:
            r = requests.get(url, timeout=timeout)
            if r.ok:
                return True
        except requests.RequestException:
            continue
    return False


def _wait_for_ollama_ready(timeout_s: float = 20.0, poll_s: float = 0.5) -> bool:
    deadline = time.time() + max(1.0, float(timeout_s))
    while time.time() < deadline:
        if _ollama_api_ready(timeout=1.5):
            return True
        time.sleep(max(0.1, float(poll_s)))
    return False


def _windows_ollama_app_path(ollama_bin: str) -> str:
    try:
        install_dir = os.path.dirname(os.path.abspath(ollama_bin))
    except Exception:
        return ""
    candidate = os.path.join(install_dir, "ollama app.exe")
    return candidate if os.path.isfile(candidate) else ""


def _spawn_windows_ollama(ollama_bin: str, env: dict) -> bool:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    subprocess.Popen([ollama_bin, "serve"], env=env, creationflags=creationflags)
    logger.info("[ollama] started CLI serve in background | path=%s", ollama_bin)
    return True

def _find_ollama_bin() -> str:
    bin_path = shutil.which("ollama")
    if bin_path and os.path.isfile(bin_path):
        return bin_path
    candidate = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
    if os.path.isfile(candidate):
        return candidate
    return ""

def start_ollama():
    try:
        if _ollama_api_ready(timeout=1.5):
            logger.info("[ollama] API already ready, skip start")
            return True
        ollama_bin = _find_ollama_bin()
        if not ollama_bin:
            logger.warning("[ollama] ollama binary not found")
            return False
        env = os.environ.copy()
        env["OLLAMA_MODELS"] = OLLAMA_MODELS_PATH
        if platform.system().lower().startswith("win"):
            # Für AMD Radeon GPUs (z.B. RX 5500 XT / RDNA1 / GFX1010) GFX Override & Flash Attention
            env.setdefault("HSA_OVERRIDE_GFX_VERSION", "10.1.0")
            env.setdefault("OLLAMA_FLASH_ATTENTION", "1")

        if platform.system().lower().startswith("win"):
            _spawn_windows_ollama(ollama_bin, env)
        else:
            subprocess.Popen([ollama_bin, "serve"], env=env)
        ready = _wait_for_ollama_ready(timeout_s=20.0, poll_s=0.5)
        if not ready:
            logger.warning("[ollama] process started but API not ready after timeout")
        return ready
    except Exception as e:
        logger.error(f"[ollama] start_ollama failed: {e}", exc_info=True)
        return False


def restart_ollama():
    try:
        _kill_ollama_process()

        time.sleep(1.5)
        return bool(start_ollama())
    except Exception as e:
        logger.error(f"[ollama] restart_ollama failed: {e}", exc_info=True)
        return False


def stop_ollama():
    try:
        _kill_ollama_process()

        time.sleep(1.0)
        return not _ollama_api_ready(timeout=1.0)
    except Exception as e:
        logger.error(f"[ollama] stop_ollama failed: {e}", exc_info=True)
        return False


def _kill_ollama_process() -> None:
    if platform.system().lower().startswith("win"):
        subprocess.run(
            ["taskkill", "/IM", "ollama.exe", "/F"],
            check=False,
            capture_output=True,
            text=True,
        )
        return
    subprocess.run(["pkill", "-f", "ollama"], check=False, capture_output=True, text=True)
