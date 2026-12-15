"""
Phoenix LLM Provider Manager & Cascade System
Routes model requests dynamically across Native Embedded Engine, Ollama, and Cloud Fallbacks.
"""

import os
import json
import logging
import urllib.request
import urllib.parse
from typing import Generator, Dict, Any, List, Optional

from modules.llm.native_engine import (
    is_native_engine_available,
    get_native_engine_status,
    generate_stream as native_generate_stream,
    list_local_gguf_models,
    load_model as native_load_model,
)

logger = logging.getLogger("phoenix.provider_manager")

_ACTIVE_PROVIDER = "native"


def get_active_provider_info() -> Dict[str, Any]:
    """Returns telemetry and active LLM provider status."""
    native_status = get_native_engine_status()
    
    return {
        "ok": True,
        "active_provider_setting": _ACTIVE_PROVIDER,
        "effective_provider": "native",
        "native": native_status,
        "ollama": {
            "online": False,
            "url": "http://localhost:11434",
            "models": [],
        },
    }


def set_active_provider(provider_name: str) -> Dict[str, Any]:
    """Sets active provider: 'native'."""
    global _ACTIVE_PROVIDER
    _ACTIVE_PROVIDER = "native"
    return {"ok": True, "active_provider": "native"}


def stream_prompt_response(
    prompt: str,
    model: str = "Qwen3.5-9B-UD-Q4_K_XL",
    temperature: Optional[float] = None,
    preset: str = "general_thinking",
) -> Generator[str, None, None]:
    """Unified entrypoint for streaming LLM generation natively via llama.cpp."""
    from modules.llm.native_engine import touch_activity, get_native_engine_status, get_preferred_model_path, load_model as native_load_model, generate_stream as native_generate_stream
    touch_activity()

    status = get_native_engine_status()
    if not status.get("is_model_loaded"):
        preferred_path = get_preferred_model_path()
        if preferred_path:
            res = native_load_model(preferred_path)
            if not res.get("ok"):
                yield f"❌ Native Model Load Error: {res.get('error')}"
                return
        else:
            yield "❌ Keine lokalen .gguf Modelle in F:\\KI\\models\\ oder models/ gefunden."
            return

    for chunk in native_generate_stream(prompt, temperature=temperature, preset=preset):
        touch_activity()
        yield chunk


def stream_chat_with_tools(
    messages: List[Dict[str, Any]],
    temperature: Optional[float] = None,
    preset: str = "general_thinking",
    step_emitter: Optional[Any] = None,
) -> Generator[str, None, None]:
    """Unified entrypoint for native llama.cpp chat with Phoenix tool-calling."""
    from modules.llm.native_engine import (
        touch_activity,
        get_native_engine_status,
        get_preferred_model_path,
        load_model as native_load_model,
        generate_stream_with_tools,
    )
    from modules.llm.tool_calling import get_phoenix_tool_schemas, execute_phoenix_tool

    touch_activity()
    status = get_native_engine_status()
    if not status.get("is_model_loaded"):
        preferred_path = get_preferred_model_path()
        if preferred_path:
            res = native_load_model(preferred_path)
            if not res.get("ok"):
                yield f"❌ Native Model Load Error: {res.get('error')}"
                return
        else:
            yield "❌ Keine lokalen .gguf Modelle in F:\\KI\\models\\ oder models/ gefunden."
            return

    tools = get_phoenix_tool_schemas()
    for chunk in generate_stream_with_tools(
        messages=messages,
        tools=tools,
        tool_executor=execute_phoenix_tool,
        temperature=temperature,
        preset=preset,
        step_emitter=step_emitter,
    ):
        touch_activity()
        yield chunk
