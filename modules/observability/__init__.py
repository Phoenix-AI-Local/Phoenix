from modules.core.module_registry import MODULE_STATUS

MODULE_NAME = "observability"
_active = True
MODULE_STATUS[MODULE_NAME] = "active"


def is_active():
    return _active


def start():
    global _active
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
