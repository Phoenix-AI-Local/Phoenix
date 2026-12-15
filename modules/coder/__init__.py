from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

_active = True


def is_active():
    return _active


def start():
    global _active
    _active = True
    MODULE_STATUS["coder"] = "active"
    logger.info("[coder] Modul gestartet.")
    return True


def stop():
    global _active
    _active = False
    MODULE_STATUS["coder"] = "stopped"
    logger.info("[coder] Modul gestoppt.")
    return True


def restart():
    stop()
    return start()

