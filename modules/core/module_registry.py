# modules/core/module_registry.py

# Zentrale Statusübersicht aller Module
# Beispielstruktur:
# {
#     "modules.chat": {"status": "green", "error": None},
#     "modules.ollama": {"status": "yellow", "error": "Connection timeout"},
#     ...
# }

MODULE_STATUS = {}
