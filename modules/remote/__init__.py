from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger
from . import service

MODULE_NAME = "remote"
_active = True

MODULE_STATUS[MODULE_NAME] = "active"


def is_active():
    return bool(_active and service.is_active())


def start():
    global _active
    _active = True
    service.set_active(True)
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[remote] Modul gestartet.")
    return True


def stop():
    global _active
    _active = False
    service.set_active(False)
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[remote] Modul gestoppt.")
    return True


def restart():
    stop()
    start()
    logger.info("[remote] Modul neu gestartet.")
    return True
