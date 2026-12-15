from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

MODULE_NAME = "gitops"
_active = True
MODULE_STATUS[MODULE_NAME] = "active"


def is_active():
    return _active


def start():
    global _active
    _active = True
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[gitops] Modul gestartet.")
    return True


def stop():
    global _active
    _active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[gitops] Modul gestoppt.")
    return True


def restart():
    stop()
    return start()
