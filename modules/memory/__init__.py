from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger
from . import memory_system

_active = True
MODULE_NAME = "memory"

MODULE_STATUS[MODULE_NAME] = "active"

def is_active():
    return _active

def start():
    global _active
    _active = True
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[memory] Modul gestartet (SQLite).")
    return True

def stop():
    global _active
    _active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[memory] Modul gestoppt.")
    return True

def restart():
    stop()
    start()
    logger.info("[memory] Modul neu gestartet.")
    return True
