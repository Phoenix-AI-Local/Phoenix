from modules.logger import logger
from modules.core.module_registry import MODULE_STATUS
from . import system_monitor

_system_active = True
MODULE_NAME = "stats"
MODULE_STATUS[MODULE_NAME] = "active"

def is_active():
    return bool(_system_active and system_monitor.is_active())

def start():
    global _system_active
    _system_active = True
    system_monitor.set_active(True)
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[stats] Modul gestartet.")
    return True

def stop():
    global _system_active
    _system_active = False
    system_monitor.set_active(False)
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[stats] Modul gestoppt.")
    return True

def restart():
    stop()
    logger.info("[stats] Modul neu gestartet.")
    return start()

def get_system_stats():
    if not _system_active:
        return {"status": "disabled"}

    return system_monitor.get_system_stats()
