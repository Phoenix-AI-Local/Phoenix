"""
Phoenix Audio Engine (TTS & STT-ready, 0 MB VRAM).

Provides natural German/English Text-to-Speech via:
1. Local Piper CLI binary (if installed in modules/media/bin/piper[.exe])
2. edge-tts Neural Voices (default, pure Python, e.g. de-DE-KatjaNeural)
3. Windows native SAPI offline fallback (System.Speech WAV generation)

Also cleans Markdown / code blocks / <think> / <!--STEP:...--> tags before speaking
and auto-prunes old audio files in `data/media/audio/`.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

from modules.logger import logger

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AUDIO_OUT_DIR = os.path.join(ROOT_DIR, "data", "media", "audio")
MEDIA_BIN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin")

DEFAULT_VOICE = "de-DE-SeraphinaMultilingualNeural"
AVAILABLE_VOICES: List[Dict[str, str]] = [
    {"id": "de-DE-SeraphinaMultilingualNeural", "label": "✨ Seraphina HD (Weiblich)", "lang": "de-DE"},
    {"id": "de-DE-FlorianMultilingualNeural", "label": "✨ Florian HD (Männlich)", "lang": "de-DE"},
    {"id": "de-DE-TanjaNeural", "label": "Tanja (Weiblich)", "lang": "de-DE"},
    {"id": "de-DE-ChristophNeural", "label": "Christoph (Männlich)", "lang": "de-DE"},
    {"id": "de-DE-KatjaNeural", "label": "Katja (Klassisch)", "lang": "de-DE"},
    {"id": "de-DE-ConradNeural", "label": "Conrad (Männlich)", "lang": "de-DE"},
    {"id": "en-US-AriaNeural", "label": "Aria (English)", "lang": "en-US"},
]

_STEP_RE = re.compile(r"<!--STEP:.*?-->", re.DOTALL)
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_URL_RE = re.compile(r"https?://\S+")
_MD_SYMBOLS_RE = re.compile(r"[#*_~>|]+")


def clean_text_for_speech(raw_text: str, max_chars: int = 1800) -> str:
    """Strips internal tags, code blocks, URLs and markdown noise for natural speech."""
    txt = str(raw_text or "")
    txt = _STEP_RE.sub(" ", txt)
    txt = _THINK_RE.sub(" ", txt)
    if "<think>" in txt:
        txt = txt.split("<think>", 1)[0]
    txt = _CODE_BLOCK_RE.sub(" (Codeblock ausgelassen) ", txt)
    txt = _LINK_RE.sub(r"\1", txt)
    txt = _URL_RE.sub(" ", txt)
    txt = _INLINE_CODE_RE.sub(r"\1", txt)
    txt = _MD_SYMBOLS_RE.sub(" ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > max_chars:
        txt = txt[:max_chars].rsplit(" ", 1)[0] + "…"
    return txt


def _prune_old_audio(max_files: int = 40) -> None:
    try:
        if not os.path.isdir(AUDIO_OUT_DIR):
            return
        files = [
            os.path.join(AUDIO_OUT_DIR, f)
            for f in os.listdir(AUDIO_OUT_DIR)
            if f.endswith((".mp3", ".wav"))
        ]
        if len(files) <= max_files:
            return
        files.sort(key=lambda p: os.path.getmtime(p))
        for old in files[: len(files) - max_files]:
            try:
                os.remove(old)
            except Exception:
                pass
    except Exception:
        pass


def _is_edge_tts_available() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except Exception:
        return False


def _synthesize_edge_tts(text: str, voice: str, out_path: str) -> bool:
    import edge_tts

    async def _run() -> None:
        comm = edge_tts.Communicate(text=text, voice=voice)
        await comm.save(out_path)

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_run())
    finally:
        loop.close()
    return os.path.isfile(out_path) and os.path.getsize(out_path) > 0


def _synthesize_windows_sapi(text: str, out_path: str) -> bool:
    if sys.platform != "win32":
        return False
    safe_text = text.replace("'", "''")
    safe_out = out_path.replace("'", "''")
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{safe_out}'); "
        f"$s.Speak('{safe_text}'); "
        "$s.Dispose();"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=30,
    )
    return res.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 0


def synthesize_speech(
    text: str,
    *,
    voice: Optional[str] = None,
    prefer_offline: bool = False,
) -> Dict[str, Any]:
    """Generates a speech audio file (.mp3 or .wav) from text with 0 MB VRAM."""
    t0 = time.perf_counter()
    cleaned = clean_text_for_speech(text)
    if not cleaned:
        return {"ok": False, "error": "Kein sprechbarer Text vorhanden."}

    os.makedirs(AUDIO_OUT_DIR, exist_ok=True)
    chosen_voice = str(voice or DEFAULT_VOICE).strip() or DEFAULT_VOICE
    valid_ids = {v["id"] for v in AVAILABLE_VOICES}
    if chosen_voice not in valid_ids:
        chosen_voice = DEFAULT_VOICE

    digest = hashlib.sha256(f"{chosen_voice}|{cleaned}".encode("utf-8")).hexdigest()[:16]
    mp3_name = f"tts_{digest}.mp3"
    wav_name = f"tts_{digest}.wav"
    mp3_path = os.path.join(AUDIO_OUT_DIR, mp3_name)
    wav_path = os.path.join(AUDIO_OUT_DIR, wav_name)

    # Cache hit
    if not prefer_offline and os.path.isfile(mp3_path) and os.path.getsize(mp3_path) > 0:
        return {
            "ok": True,
            "cached": True,
            "engine": "edge-tts",
            "voice": chosen_voice,
            "filename": mp3_name,
            "url": f"/api/media/audio/{mp3_name}",
            "chars": len(cleaned),
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }

    # Try edge-tts first (natural neural voice)
    if not prefer_offline and _is_edge_tts_available():
        try:
            if _synthesize_edge_tts(cleaned, chosen_voice, mp3_path):
                _prune_old_audio()
                return {
                    "ok": True,
                    "cached": False,
                    "engine": "edge-tts",
                    "voice": chosen_voice,
                    "filename": mp3_name,
                    "url": f"/api/media/audio/{mp3_name}",
                    "chars": len(cleaned),
                    "duration_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                }
        except Exception as exc:
            logger.warning("[media.audio] edge-tts failed, falling back to offline SAPI: %s", exc)

    # Offline Windows SAPI fallback
    try:
        if _synthesize_windows_sapi(cleaned, wav_path):
            _prune_old_audio()
            return {
                "ok": True,
                "cached": False,
                "engine": "windows-sapi-offline",
                "voice": "system-default",
                "filename": wav_name,
                "url": f"/api/media/audio/{wav_name}",
                "chars": len(cleaned),
                "duration_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
    except Exception as exc:
        logger.error("[media.audio] Offline SAPI TTS failed: %s", exc)

    return {"ok": False, "error": "TTS-Synthese fehlgeschlagen (weder edge-tts noch Offline-SAPI verfügbar)."}


def get_media_status() -> Dict[str, Any]:
    """Returns status of Phoenix Multimedia capabilities (Audio active, Image/Video slots prepared)."""
    return {
        "ok": True,
        "audio": {
            "tts_ready": _is_edge_tts_available() or sys.platform == "win32",
            "edge_tts_installed": _is_edge_tts_available(),
            "offline_sapi_available": sys.platform == "win32",
            "stt_browser_webspeech": True,
            "default_voice": DEFAULT_VOICE,
            "voices": AVAILABLE_VOICES,
            "vram_mb": 0,
        },
        "image": {
            "ready": False,
            "planned_engine": "stable-diffusion.cpp (Vulkan + VRAM-Swap)",
        },
        "video": {
            "ready": False,
            "planned_engine": "experimental 1.3B-2B GGUF / API slot",
        },
    }
