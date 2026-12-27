"""
Lightweight DE/EN Internationalization (i18n) for Phoenix AI Web UI, AI Prompts & Desktop Control Center.
Zero external dependencies; persists active language in data/ui_settings.json.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict

SUPPORTED_LANGS = ("de", "en")
_ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LOCALES_DIR = os.path.join(_ROOT_DIR, "locales")
_SETTINGS_PATH = os.path.join(_ROOT_DIR, "data", "ui_settings.json")

_CACHE: Dict[str, Dict[str, str]] = {}


def _load_locale_file(lang: str) -> Dict[str, str]:
    code = lang if lang in SUPPORTED_LANGS else "de"
    if code in _CACHE:
        return _CACHE[code]
    path = os.path.join(_LOCALES_DIR, f"{code}.json")
    data: Dict[str, str] = {}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fp:
                raw = json.load(fp)
            if isinstance(raw, dict):
                data = {str(k): str(v) for k, v in raw.items()}
        except Exception:
            data = {}
    _CACHE[code] = data
    return data


def reload_locales() -> None:
    _CACHE.clear()


def get_language() -> str:
    env_lang = os.getenv("PHOENIX_LANG", "").strip().lower()
    if os.path.isfile(_SETTINGS_PATH):
        try:
            with open(_SETTINGS_PATH, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            val = str((data or {}).get("language") or "").strip().lower()
            if val in SUPPORTED_LANGS:
                return val
        except Exception:
            pass
    if env_lang in SUPPORTED_LANGS:
        return env_lang
    return "de"


def set_language(lang: str) -> str:
    code = str(lang or "de").strip().lower()
    if code not in SUPPORTED_LANGS:
        code = "de"
    current: Dict[str, Any] = {}
    if os.path.isfile(_SETTINGS_PATH):
        try:
            with open(_SETTINGS_PATH, "r", encoding="utf-8") as fp:
                loaded = json.load(fp)
            if isinstance(loaded, dict):
                current = loaded
        except Exception:
            current = {}
    current["language"] = code
    os.makedirs(os.path.dirname(_SETTINGS_PATH), exist_ok=True)
    tmp = _SETTINGS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(current, fp, ensure_ascii=False, indent=2)
    os.replace(tmp, _SETTINGS_PATH)
    return code


def get_translations(lang: str | None = None) -> Dict[str, str]:
    code = lang if lang in SUPPORTED_LANGS else get_language()
    merged = dict(_load_locale_file("de"))
    if code != "de":
        merged.update(_load_locale_file(code))
    return merged


def t(key: str, lang: str | None = None, **kwargs: Any) -> str:
    code = lang if lang in SUPPORTED_LANGS else get_language()
    table = _load_locale_file(code)
    val = table.get(key)
    if val is None and code != "de":
        val = _load_locale_file("de").get(key)
    if val is None:
        val = key
    if kwargs:
        try:
            return val.format(**kwargs)
        except Exception:
            return val
    return val
