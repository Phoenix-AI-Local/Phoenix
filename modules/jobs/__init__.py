from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

from . import service

_active = True
MODULE_NAME = "jobs"

try:
    service.init_db()
    service.register_builtin_handlers()
    MODULE_STATUS[MODULE_NAME] = "active"
except Exception as e:
    MODULE_STATUS[MODULE_NAME] = f"error: {str(e)}"
    logger.error(f"[jobs] Init-Fehler: {e}", exc_info=True)


def is_active():
    return _active


def start():
    global _active
    service.init_db()
    service.register_builtin_handlers()
    service.start_worker(actor="jobs-module")
    _active = True
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[jobs] Modul gestartet.")
    return True


def stop():
    global _active
    service.stop_worker(actor="jobs-module")
    _active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[jobs] Modul gestoppt.")
    return True


def restart():
    stop()
    return start()
