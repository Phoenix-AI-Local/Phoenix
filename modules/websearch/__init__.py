from modules.logger import logger
from modules.core.module_registry import MODULE_STATUS

_system_active = True
MODULE_NAME = "websearch"

MODULE_STATUS[MODULE_NAME] = "active"

def is_active():
    return _system_active

def start():
    global _system_active
    _system_active = True
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[websearch] Modul gestartet.")
    return True

def stop():
    global _system_active
    _system_active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[websearch] Modul gestoppt.")
    return True

def restart():
    stop()
    logger.info("[websearch] Modul neu gestartet.")
    return start()

def get_system_stats():
    if not _system_active:
        return {"status": "disabled"}
    return {"status": "active"}
