import importlib
import os
import sys

from modules.logger import logger
from modules.core.module_registry import MODULE_STATUS


def _status_from_module_state(mod, default_active: bool = True) -> str:
    if hasattr(mod, "is_active"):
        try:
            return "active" if bool(mod.is_active()) else "stopped"
        except Exception as e:
            logger.warning("[core-bootstrap] is_active() check failed | module=%s error=%s", mod.__name__, e)
    return "active" if default_active else "stopped"


def start_all_modules():
    logger.info("Starte automatisches Modul-Loading...")

    modules_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    modules_path = os.path.abspath(modules_path)

    for item in os.listdir(modules_path):
        full_path = os.path.join(modules_path, item)

        if (
            os.path.isdir(full_path)
            and not item.startswith(".")
            and not item.startswith("__")
            and os.path.isfile(os.path.join(full_path, "__init__.py"))
        ):
            full_import_path = f"modules.{item}"

            try:
                mod = importlib.import_module(full_import_path)
                logger.info(f"Modul geladen: {full_import_path}")
                MODULE_STATUS[item] = _status_from_module_state(mod, default_active=True)
            except Exception as e:
                logger.error(f"Fehler beim Laden von {full_import_path}: {e}")
                logger.debug("", exc_info=True)
                MODULE_STATUS[item] = f"error: {str(e)}"

    logger.info("Modul-Ladevorgang abgeschlossen.")

def start_module(modulename):
    try:
        mod = importlib.import_module(f"modules.{modulename}")
        if hasattr(mod, "start"):
            action_result = mod.start()
            if action_result is False:
                MODULE_STATUS[modulename] = "error: start returned False"
                logger.warning("[core-bootstrap] start() returned False | module=%s", modulename)
                return False
        MODULE_STATUS[modulename] = _status_from_module_state(mod, default_active=True)
        logger.info(f"Modul gestartet: modules.{modulename}")
        return True
    except Exception as e:
        MODULE_STATUS[modulename] = f"error: {str(e)}"
        logger.error(f"Fehler beim Starten von {modulename}: {e}")
        logger.debug("", exc_info=True)
        return False

def stop_module(modulename):
    try:
        mod = importlib.import_module(f"modules.{modulename}")
        if hasattr(mod, "stop"):
            action_result = mod.stop()
            if action_result is False:
                MODULE_STATUS[modulename] = "error: stop returned False"
                logger.warning("[core-bootstrap] stop() returned False | module=%s", modulename)
                return False
            MODULE_STATUS[modulename] = _status_from_module_state(mod, default_active=False)
        else:
            if f"modules.{modulename}" in sys.modules:
                del sys.modules[f"modules.{modulename}"]
            MODULE_STATUS[modulename] = "stopped"
        logger.info(f"Modul gestoppt: modules.{modulename}")
        return True
    except Exception as e:
        logger.error(f"Fehler beim Stoppen von {modulename}: {e}")
        logger.debug("", exc_info=True)
        return False

def restart_module(modulename):
    stop_module(modulename)
    return start_module(modulename)

def control_module(module_name, action):
    full_module_path = f"modules.{module_name}"
    try:
        mod = importlib.import_module(full_module_path)
        if not hasattr(mod, action):
            logger.warning(f"[{module_name}] Aktion nicht vorhanden: {action}")
            MODULE_STATUS[module_name] = f"error: action not supported: {action}"
            return False

        action_result = getattr(mod, action)()
        if action_result is False:
            MODULE_STATUS[module_name] = f"error: {action} returned False"
            return False

        # Bevorzugt echten Modulstatus über is_active(), falls verfügbar.
        if hasattr(mod, "is_active"):
            try:
                active_now = bool(mod.is_active())
                MODULE_STATUS[module_name] = "active" if active_now else "stopped"
                return True
            except Exception as e:
                logger.warning(f"[{module_name}] is_active() fehlgeschlagen nach {action}: {e}")

        # Fallback, falls Modul kein is_active anbietet.
        if action == "start":
            MODULE_STATUS[module_name] = "active"
        elif action == "stop":
            MODULE_STATUS[module_name] = "stopped"
        elif action == "restart":
            MODULE_STATUS[module_name] = "active"
        return True
    except Exception as e:
        logger.error(f"[{module_name}] Fehler bei {action}: {e}", exc_info=True)
        MODULE_STATUS[module_name] = f"error: {str(e)}"
    return False

