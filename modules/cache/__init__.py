from .cache import ResponseCache
from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

cache_instance = None
MODULE_NAME = "cache"

def start():
    global cache_instance
    cache_instance = ResponseCache()
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[cache] Modul gestartet.")
    return True

def stop():
    global cache_instance
    cache_instance = None
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[cache] Modul gestoppt.")
    return True

def restart():
    stop()
    start()
    logger.info("[cache] Modul neu gestartet.")
    return True

def is_active():
    return cache_instance is not None
