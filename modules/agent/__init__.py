from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger
from . import service

_active = True

try:
    service.init_db()
    MODULE_STATUS["agent"] = "active"
except Exception as e:
    MODULE_STATUS["agent"] = f"error: {str(e)}"
    logger.error(f"[agent] Init-Fehler: {e}", exc_info=True)


def is_active():
    return _active


def start():
    global _active
    service.init_db()
    _active = True
    MODULE_STATUS["agent"] = "active"
    logger.info("[agent] Modul gestartet.")
    return True


def stop():
    global _active
    _active = False
    MODULE_STATUS["agent"] = "stopped"
    logger.info("[agent] Modul gestoppt.")
    return True


def restart():
    stop()
    return start()

