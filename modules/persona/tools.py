"""
Phoenix Persona & Onboarding Opt-In Plugin Tools (`modules/persona/tools.py`).

Exposes `update_persona` via `@phoenix_tool` so Phoenix can autonomously update
IDENTITY.md, SOUL.md, USER.md and finish the BOOTSTRAP.md onboarding ritual.
"""

from __future__ import annotations

from typing import Any, Dict

from modules.llm.tool_registry import phoenix_tool
from modules.persona.persona_manager import (
    complete_onboarding,
    get_persona_state,
    update_persona_file,
)


@phoenix_tool(
    name="update_persona",
    description=(
        "Liest oder aktualisiert Phoenix' OpenClaw-style Persona-Dateien (IDENTITY.md, SOUL.md, USER.md) "
        "und schließt das einmalige BOOTSTRAP.md-Onboarding-Ritual ab (löscht BOOTSTRAP.md automatisch)."
    ),
    risk="low",
    category="persona",
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "description": (
                    "Aktion: 'get_persona' (aktuellen Stand lesen), 'update_identity' (IDENTITY.md speichern), "
                    "'update_soul' (SOUL.md speichern), 'update_user' (USER.md speichern) oder "
                    "'complete_onboarding' (BOOTSTRAP.md nach Abschluss des Kennenlernens automatisch entfernen)."
                ),
            },
            "content": {
                "type": "string",
                "description": "Neuer Markdown-Inhalt für update_identity / update_soul / update_user.",
            },
        },
        "required": ["action"],
    },
)
def update_persona_tool(args: Dict[str, Any]) -> Dict[str, Any]:
    action = str(args.get("action") or "").strip().lower()
    content = str(args.get("content") or "")
    if action == "get_persona":
        return get_persona_state()
    if action == "update_identity":
        return update_persona_file("identity", content)
    if action == "update_soul":
        return update_persona_file("soul", content)
    if action == "update_user":
        return update_persona_file("user", content)
    if action == "complete_onboarding":
        return complete_onboarding()
    return {
        "ok": False,
        "error": f"Unbekannte Aktion '{action}'. Erlaubt: get_persona, update_identity, update_soul, update_user, complete_onboarding.",
    }
