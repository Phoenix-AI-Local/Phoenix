from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

from . import service

_active = True
MODULE_NAME = "scheduler"

try:
    service.init_db()
    MODULE_STATUS[MODULE_NAME] = "active"
except Exception as e:
    MODULE_STATUS[MODULE_NAME] = f"error: {str(e)}"
    logger.error(f"[scheduler] Init-Fehler: {e}", exc_info=True)


def is_active():
    return _active


def start():
    global _active
    service.init_db()
    service.start_loop(actor="scheduler-module")
    _active = True
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[scheduler] Modul gestartet.")
    return True


def stop():
    global _active
    service.stop_loop(actor="scheduler-module")
    _active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[scheduler] Modul gestoppt.")
    return True


def restart():
    stop()
    return start()
