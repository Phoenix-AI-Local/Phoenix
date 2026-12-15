from .ollama_control import start_ollama, restart_ollama, stop_ollama, ollama_running
from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

MODULE_NAME = "ollama"

def is_active():
    return ollama_running()


def start():
    ok = bool(start_ollama())
    MODULE_STATUS[MODULE_NAME] = "active" if ok else "error: start failed"
    if ok:
        logger.info("[ollama] Modul gestartet.")
    else:
        logger.warning("[ollama] Modulstart fehlgeschlagen.")
    return ok


def stop():
    ok = bool(stop_ollama())
    MODULE_STATUS[MODULE_NAME] = "stopped" if ok else "error: stop failed"
    if ok:
        logger.info("[ollama] Modul gestoppt.")
    else:
        logger.warning("[ollama] Modulstop fehlgeschlagen.")
    return ok


def restart():
    ok = bool(restart_ollama())
    MODULE_STATUS[MODULE_NAME] = "active" if ok else "error: restart failed"
    if ok:
        logger.info("[ollama] Modul neu gestartet.")
    else:
        logger.warning("[ollama] Modulrestart fehlgeschlagen.")
    return ok
