from .log_setup import logger

def is_active():
    return True  # Core ist immer aktiv

def start():
    logger.warning("[logger] Logger-Modul kann nicht manuell gestartet werden.")
    return False

def stop():
    logger.warning("[logger] Logger-Modul kann nicht gestoppt werden.")
    return False

def restart():
    logger.warning("[logger] Logger-Modul kann nicht neugestartet werden.")
    return False
