"""Phoenix OpenClaw-style Persona & Conversational Onboarding Manager."""
from .persona_manager import (
    ensure_persona_files,
    get_persona_prompt_block,
    get_persona_state,
    update_persona_file,
    start_onboarding,
    complete_onboarding,
)

__all__ = [
    "ensure_persona_files",
    "get_persona_prompt_block",
    "get_persona_state",
    "update_persona_file",
    "start_onboarding",
    "complete_onboarding",
]
