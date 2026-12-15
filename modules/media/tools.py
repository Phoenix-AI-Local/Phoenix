"""
Phoenix Multimedia Opt-In Plugin Tools (`modules/media/tools.py`).

Exposes `speak_text` to Phoenix via the official `@phoenix_tool` registry.
"""

from __future__ import annotations

from typing import Any, Dict

from modules.llm.tool_registry import phoenix_tool
from modules.media.audio_engine import DEFAULT_VOICE, synthesize_speech


@phoenix_tool(
    name="speak_text",
    description=(
        "Erzeugt eine gesprochene Audio-Datei (.mp3/.wav) aus Text (0 MB VRAM, Standard-Stimme: de-DE-KatjaNeural). "
        "Nützlich wenn der Nutzer ausdrücklich um eine Sprachausgabe oder Audio-Nachricht bittet."
    ),
    risk="low",
    category="media",
    parameters={
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "Der vorzulesende Text (Deutsch oder Englisch).",
            },
            "voice": {
                "type": "string",
                "description": "Optionale Stimme (z. B. 'de-DE-KatjaNeural', 'de-DE-ConradNeural', 'en-US-AriaNeural').",
            },
        },
        "required": ["text"],
    },
)
def speak_text_tool(args: Dict[str, Any]) -> Dict[str, Any]:
    text = str(args.get("text") or "").strip()
    voice = str(args.get("voice") or DEFAULT_VOICE).strip()
    return synthesize_speech(text, voice=voice)
