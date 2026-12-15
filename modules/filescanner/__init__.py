# modules/filescanner/__init__.py
"""
Filescanner module for Phoenix.

Goals:
- Index file metadata into a local SQLite DB (phoenix.db) in a safe way.
- Avoid dangerous/system locations.
- Be modular: exposes start/stop/restart and a scan() entrypoint.
"""

from __future__ import annotations

from modules.logger import logger
from modules.core.module_registry import MODULE_STATUS

from .scanner import scan, set_active, is_active

MODULE_NAME = "filescanner"

def start():
    set_active(True)
    MODULE_STATUS[MODULE_NAME] = "active"
    logger.info("[filescanner] Modul gestartet.")

def stop():
    set_active(False)
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[filescanner] Modul gestoppt.")

def restart():
    stop()
    start()
    logger.info("[filescanner] Modul neu gestartet.")
