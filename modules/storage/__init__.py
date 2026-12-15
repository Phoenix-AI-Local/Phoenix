from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger
from .sqlite_store import init_db

MODULE_NAME = "storage"
_active = False


def is_active():
    return _active


def start():
    global _active
    init_db()
    _active = True
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[storage] Modul gestartet.")
    return True


def stop():
    global _active
    _active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[storage] Modul gestoppt.")
    return True


def restart():
    stop()
    start()
    logger.info("[storage] Modul neu gestartet.")
    return True


start()
