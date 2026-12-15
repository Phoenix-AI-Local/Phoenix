# modules/system_health/__init__.py
"""
Phoenix System Health & Diagnostic Extension Module
Auto-discovered and registered by core_bootstrap.py
"""

from .service import get_system_health_report, run_health_check, is_active

_MODULE_ACTIVE = True


def start() -> bool:
    global _MODULE_ACTIVE
    _MODULE_ACTIVE = True
    return True


def stop() -> bool:
    global _MODULE_ACTIVE
    _MODULE_ACTIVE = False
    return True


def is_active() -> bool:
    return _MODULE_ACTIVE


def get_status() -> dict:
    return {
        "module": "system_health",
        "active": _MODULE_ACTIVE,
        "report": get_system_health_report() if _MODULE_ACTIVE else None,
    }
