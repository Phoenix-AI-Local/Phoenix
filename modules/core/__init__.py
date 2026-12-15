from modules.logger import logger

def is_active():
    return True  # Core ist immer aktiv

def start():
    logger.warning("[core] Core-Modul kann nicht manuell gestartet werden.")
    return False

def stop():
    logger.warning("[core] Core-Modul kann nicht gestoppt werden.")
    return False

def restart():
    logger.warning("[core] Core-Modul kann nicht neugestartet werden.")
    return False
