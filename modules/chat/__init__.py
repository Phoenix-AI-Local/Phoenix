from modules.chat.chat_manager import ChatManager
from modules.core.module_registry import MODULE_STATUS
from modules.logger import logger

chat_instance = ChatManager()
_active = True
MODULE_NAME = "chat"

MODULE_STATUS[MODULE_NAME] = "active"

def is_active():
    return _active

def start():
    global _active, chat_instance
    if not _active:
        chat_instance = ChatManager()
        _active = True
        logger.info("[chat] Modul gestartet.")
    MODULE_STATUS[MODULE_NAME] = "active"
    return True

def stop():
    global _active
    _active = False
    MODULE_STATUS[MODULE_NAME] = "stopped"
    logger.info("[chat] Modul gestoppt.")
    return True

def restart():
    stop()
    start()
    logger.info("[chat] Modul neu gestartet.")
    return True
