from modules.logger import logger
from modules.core.module_registry import MODULE_STATUS
from . import service

_system_active = True
MODULE_NAME = "knowledge"

try:
    service.init_db()
    MODULE_STATUS["knowledge"] = "active"
except Exception as e:
    MODULE_STATUS["knowledge"] = f"error: {str(e)}"
    logger.error(f"[knowledge] Init-Fehler: {e}", exc_info=True)

def is_active():
    return _system_active

def start():
    global _system_active
    _system_active = True
    service.init_db()
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[knowledge] Modul gestartet.")
    return True

def stop():
    global _system_active
    _system_active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[knowledge] Modul gestoppt.")
    return True

def restart():
    stop()
    logger.info("[knowledge] Modul neu gestartet.")
    return start()

def get_system_stats():
    if not _system_active:
        return {"status": "disabled"}
    return {"status": "active"}
