from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

from . import service

_active = True
MODULE_NAME = "integrations"

try:
    service.init_db()
    MODULE_STATUS[MODULE_NAME] = "active"
except Exception as e:
    MODULE_STATUS[MODULE_NAME] = f"error: {str(e)}"
    logger.error(f"[integrations] Init-Fehler: {e}", exc_info=True)


def is_active():
    return _active


def start():
    global _active
    service.init_db()
    _active = True
    MODULE_STATUS[MODULE_NAME] = "active"
    return True


def stop():
    global _active
    _active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    return True


def restart():
    stop()
    return start()
