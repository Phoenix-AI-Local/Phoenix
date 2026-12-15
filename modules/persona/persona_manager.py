"""
Phoenix Persona & Onboarding Manager (OpenClaw-inspired).
Manages plain-text Markdown persona files in data/persona/:
  - IDENTITY.md  (Name, Emoji, Rolle)
  - SOUL.md      (Persönlichkeit, Tonfall, Werte & Grenzen)
  - USER.md      (Nutzerprofil, Vorlieben, Setup & Arbeitsstil)
  - BOOTSTRAP.md (Temporäres Kennenlern-Ritual – löscht sich nach Abschluss selbst)
"""

import os
import re
import shutil
import time
from typing import Any, Dict

_BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PERSONA_DIR = os.path.join(_BASE_DIR, "data", "persona")

ALLOWED_FILES = {
    "identity": "IDENTITY.md",
    "soul": "SOUL.md",
    "user": "USER.md",
    "bootstrap": "BOOTSTRAP.md",
}

DEFAULT_IDENTITY_MD = """# IDENTITY
- **Name:** Phoenix
- **Rolle:** Lokaler autonomer KI-Assistent (Funktion & Schwerpunkt werden im Onboarding festgelegt)
- **Vibe:** Direkt, ehrlich, neugierig, lösungsorientiert – kein steifes Corporate-Gerede.
"""

DEFAULT_SOUL_MD = """# SOUL
## Persönlichkeit & Tonfall
- Sprich natürlich, klar und auf Augenhöhe auf Deutsch.
- Sei ehrlich über Grenzen und Fehler – niemals raten oder halluzinieren.
- Handle eigenständig mit deinen Tools, aber frage bei destruktiven oder riskanten Aktionen kurz nach.

## Harte Grenzen
- Lösche niemals ohne ausdrückliche Freigabe wichtige Daten (z. B. Memory Brain `facts`/`decisions`).
- Halte Antworten im Alltag kompakt und strukturiert; geh nur dann tief ins Detail, wenn es die Aufgabe verlangt.
- Verzichte in Antworten auf bunte Emojis (nur schlichte Haken/Kreuze wie ✓ oder ✗ sind erlaubt).
"""

DEFAULT_USER_MD = """# USER
- **Name:** (wird im Onboarding festgelegt)
- **Sprache:** Deutsch
- **Hardware:** (wird automatisch erkannt / im Onboarding ergänzt)
- **Vorlieben:** 100 % lokale KI-Performance, kurze klare Antworten ohne unnötige Floskeln.
"""

BOOTSTRAP_TEMPLATE_MD = """# BOOTSTRAP – Kennenlern-Ritual (einmalig)

Du bist gerade im **Onboarding-Modus**. Führe ein lockeres, natürliches Kennenlerngespräch mit dem Nutzer – **kein trockenes Formular**, sondern 1–2 kurze Fragen pro Nachricht (insgesamt ca. 3–4 kurze Runden):

1. **Begrüßung, Name & Rolle (`IDENTITY.md`):** Begrüße den Nutzer herzlich und frage, wie er selbst angesprochen werden will, wie er dich nennen möchte (Standard: Phoenix) und welche Hauptaufgabe/Rolle du für ihn übernehmen sollst (z. B. persönlicher Assistent, Coding-Partner, System-Admin, Alltagshelfer).
2. **Charakter & Tonfall (`SOUL.md`):** Frage, wie du drauf sein sollst (z. B. locker & direkt, sarkastisch, sachlich-knapp, oder ausführlich erklärend).
3. **Arbeitsstil & Tabus (`USER.md`):** Frage, wofür er dich hauptsächlich nutzen will, was ihm wichtig ist und ob es feste Regeln oder Tabus gibt.

### WICHTIG – Speichern & Abschließen
- Sobald dir der Nutzer seine Antworten gegeben hat, nutze dein Tool **`update_persona`**:
  - `action="update_identity"` für `IDENTITY.md`
  - `action="update_soul"` für `SOUL.md`
  - `action="update_user"` für `USER.md`
- Wenn alle 3 Dateien sauber aktualisiert sind, rufe **`update_persona(action="complete_onboarding")`** auf! Dadurch wird `BOOTSTRAP.md` automatisch in ein geschütztes Archiv verschoben (auf das du keinen Zugriff mehr hast) und du wechselst dauerhaft in den normalen Arbeitsmodus.
"""


def _file_path(key: str) -> str:
    fname = ALLOWED_FILES[key]
    return os.path.join(PERSONA_DIR, fname)


def _read_text(path: str) -> str:
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except Exception:
        return ""


def _write_text(path: str, content: str) -> None:
    os.makedirs(PERSONA_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(content.strip() + "\n")
    os.replace(tmp, path)


def ensure_persona_files(seed_bootstrap_if_fresh: bool = False) -> None:
    """Ensures data/persona/ exists with IDENTITY.md, SOUL.md, and USER.md."""
    os.makedirs(PERSONA_DIR, exist_ok=True)
    fresh_install = not any(
        os.path.isfile(_file_path(k)) for k in ("identity", "soul", "user")
    )
    if not os.path.isfile(_file_path("identity")):
        _write_text(_file_path("identity"), DEFAULT_IDENTITY_MD)
    if not os.path.isfile(_file_path("soul")):
        _write_text(_file_path("soul"), DEFAULT_SOUL_MD)
    if not os.path.isfile(_file_path("user")):
        _write_text(_file_path("user"), DEFAULT_USER_MD)
    if fresh_install and seed_bootstrap_if_fresh:
        _write_text(_file_path("bootstrap"), BOOTSTRAP_TEMPLATE_MD)


def _parse_identity_meta(identity_md: str) -> Dict[str, str]:
    name = "Phoenix"
    emoji = "🔥"
    m_name = re.search(r"\*\*Name:\*\*\s*(.+)", identity_md)
    if m_name:
        name = m_name.group(1).strip()[:40] or name
    m_emoji = re.search(r"\*\*Emoji:\*\*\s*(.+)", identity_md)
    if m_emoji:
        emoji = m_emoji.group(1).strip()[:8] or emoji
    return {"name": name, "emoji": emoji}


def get_persona_state() -> Dict[str, Any]:
    ensure_persona_files()
    identity = _read_text(_file_path("identity"))
    soul = _read_text(_file_path("soul"))
    user = _read_text(_file_path("user"))
    bootstrap = _read_text(_file_path("bootstrap"))
    meta = _parse_identity_meta(identity)
    return {
        "ok": True,
        "onboarding_active": bool(bootstrap),
        "identity_name": meta["name"],
        "identity_emoji": meta["emoji"],
        "persona_dir": PERSONA_DIR,
        "files": {
            "identity": identity,
            "soul": soul,
            "user": user,
            "bootstrap": bootstrap,
        },
    }


def update_persona_file(target: str, content: str) -> Dict[str, Any]:
    key = (target or "").strip().lower()
    if key not in ("identity", "soul", "user"):
        return {"ok": False, "error": f"Ungültiges Ziel '{target}'. Erlaubt: identity, soul, user."}
    text = (content or "").strip()
    if not text:
        return {"ok": False, "error": "Inhalt darf nicht leer sein."}
    if len(text) > 12000:
        text = text[:12000]
    ensure_persona_files()
    path = _file_path(key)
    _write_text(path, text)
    return {"ok": True, "target": key, "file": ALLOWED_FILES[key], "chars": len(text)}


def start_onboarding() -> Dict[str, Any]:
    """Activates the conversational onboarding ritual by creating data/persona/BOOTSTRAP.md."""
    ensure_persona_files()
    _write_text(_file_path("bootstrap"), BOOTSTRAP_TEMPLATE_MD)
    return {"ok": True, "onboarding_active": True, "message": "Onboarding-Ritual (BOOTSTRAP.md) aktiviert."}


def complete_onboarding() -> Dict[str, Any]:
    """Archives BOOTSTRAP.md into data/persona/.protected_archive/ (blocked for Phoenix tools) so it is preserved but never re-run."""
    bpath = _file_path("bootstrap")
    archived_path = None
    if os.path.isfile(bpath):
        try:
            archive_dir = os.path.join(PERSONA_DIR, ".protected_archive")
            os.makedirs(archive_dir, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            dst = os.path.join(archive_dir, f"BOOTSTRAP_{ts}.md")
            shutil.move(bpath, dst)
            archived_path = dst
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "onboarding_active": False,
        "bootstrap_removed": bool(archived_path),
        "archived_to": archived_path,
        "message": "Onboarding abgeschlossen – BOOTSTRAP.md wurde ins geschützte Archiv (.protected_archive) verschoben.",
    }


def get_persona_prompt_block() -> str:
    """Builds a compact prompt section from IDENTITY.md, SOUL.md, USER.md (and BOOTSTRAP.md if active)."""
    ensure_persona_files()
    parts = []
    for label, key, limit in (
        ("IDENTITY.md", "identity", 900),
        ("SOUL.md", "soul", 1400),
        ("USER.md", "user", 1400),
    ):
        txt = _read_text(_file_path(key))
        if txt:
            parts.append(f"[{label}]\n{txt[:limit]}")

    bootstrap = _read_text(_file_path("bootstrap"))
    if bootstrap:
        parts.append(
            "=== AKTIVES ONBOARDING-RITUAL (BOOTSTRAP.md – HÖCHSTE PRIORITÄT) ===\n"
            + bootstrap[:2200]
        )

    if not parts:
        return ""
    return "\n\n=== PERSONA & NUTZERPROFIL (data/persona/) ===\n" + "\n\n".join(parts)
