# Phoenix AI – Changelog

[English](#english) | [Deutsch](#deutsch)

> Per-version release notes are also published under **GitHub Releases** (linked to each Git tag such as `v0.10.0-alpha`).  
> Versionsbezogene Release Notes erscheinen zusätzlich direkt unter **GitHub Releases** (jeweils am Git-Tag wie `v0.10.0-alpha`).

---

## English

### [v0.10.2-alpha] - 2026-12-27

- **GitHub CI & Project Standardization:**
  - Added `.github/workflows/tests.yml` running `py_compile` and `pytest` across Ubuntu and Windows (Python 3.11 & 3.12).
  - Added `pyproject.toml`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, GitHub Issue/PR templates, and `README.md` status badges.
- **Cross-Platform & CI Test Fixes:**
  - Fixed missing `Optional` import in `modules/llm/dataset_collector.py`.
  - Hardened `_check_path_policy()` in `modules/llm/tool_calling.py` to block Windows drive-letter / UNC paths on Linux as outside-workspace access.
  - Mocked live web search calls in `tests/test_deterministic_dispatcher.py` for deterministic offline CI runs.

### [v0.10.1-alpha] - 2026-12-27

- **DE/EN Localization (`modules/core/i18n.py`, `locales/de.json`, `locales/en.json`):**
  - Added `DE | EN` language switcher in the Web UI topbar (`/api/i18n`) and Desktop Server Control Center (`phoenix_control.py`), persisted in `data/ui_settings.json` (or `PHOENIX_LANG`).
  - Localized Topbar, Main Dashboard (`/`), LLM Studio (`/llm_studio`), Phoenix Game Studio (`/gamedev`), and the Desktop Control Center.
  - Main Chat system prompt automatically adapts Phoenix's default response language to the selected UI language.

### [v0.10.0-alpha] - 2026-12-27

Major architecture, studio, configuration, and memory upgrade.

#### New Features
- **Phoenix Game Studio (`modules/gamedev/`, `/gamedev`):**
  - Autonomous Web 2D/3D game-dev agent loop (HTML5 Canvas & Three.js) with live preview and dual tool-call parser (JSON + Qwen3/4 XML).
  - **Headless Blender 3D Engine (`blender_engine.py`):** Automated `.glb` generation plus 768x768 preview rendering.
  - **Asset & Vision Engine (`asset_engine.py`):** Local texture/sprite generation (`sd-cli` Vulkan) and visual self-check via automatic `--mmproj` vision projector detection.
  - **Modular GDD Concept Planner (`docs/`):** Structured design documents (`00_VISION.md`, `plan_only`), live telemetry (`t/s`, GPU, context), and bidirectional Phoenix Knowledge Base integration.
- **Universal LLM Configuration (`data/llm_config.json`, `modules/llm/native_engine.py`):**
  - Automatic classification of any GGUF model (including multi-part splits) into 5 universal categories (`dense_small`, `dense_medium`, `dense_large`, `moe_medium`, `moe_large`) plus optional `model_overrides`.
  - Editable directly in the **Desktop Server Control Center** (new `LLM-Konfiguration` tab in `phoenix_control.py`), **LLM Studio (`/llm_studio`)**, or any text editor.
- **Memory Brain 2.0 (`modules/memory/semantic_search.py`, `modules/memory/api.py`, `modules/chat/api.py`):**
  - Zero-dependency local CPU semantic & fuzzy search (< 2 ms, 0 MB VRAM) with German/English stemming, n-gram TF-IDF, and concept matching.
  - **1-Click Memory Hygiene (`POST /api/memory/hygiene` + Dashboard button):** Removes expired, empty, and near-duplicate entries.
  - **Dynamic 32k Context:** Default MoE context raised to `32,768` tokens (`dense_small`: `24,576`); chat history window (up to 36 messages) scales automatically with active `ctx`.
  - Timestamp-based conflict resolution, silent auto-learning of durable user facts, and live context status (`/api/chat/context_status`).
- **Tailscale Remote Access & Mobile PWA (`app.py`, `static/manifest.json`, `static/sw.js`, `static/dashboard.css`):**
  - Localhost security guard now allows **Tailscale IPv4 (`100.64.0.0/10`)** and **MagicDNS (`*.ts.net`)** while keeping strict protection against external hosts and CSRF.
  - Installable Progressive Web App ("Add to Home Screen") with custom icon and responsive mobile layout.

#### Architecture & Stability
- **`app.py` Modularization (3,284 -> 1,020 lines, -69 %):** Split into 9 dedicated API modules (`modules/remote/api.py`, `modules/coder/api.py`, `modules/filescanner/api.py`, `modules/system_health/api.py` & `checks.py`, `modules/core/pages.py`, `modules/memory/api.py`, `modules/persona/api.py`, `modules/chat/api.py`), reducing cold boot time to ~1.6 s.
- **Vulkan OOM Hardening:** Raised default `-ncmoe` for `Qwen4-35B-A3B` to `22` and `Gemma4-26B-A4B` to `6` for safe VRAM headroom during multitasking.

<details>
<summary>Previous Releases (v0.09-alpha and earlier)</summary>

#### [v0.09-alpha] - 2026-12-15
- Native Vulkan MoE engine with static partial offload (`-ncmoe`), Qwen4 Engram CPU offload, MTP speculative decoding, and Gemma 4 support.
- Idle watchdog fix (`touch_activity()`).
- OpenClaw-style Persona & Onboarding module (`modules/persona/`) and bilingual documentation.

#### [v0.08-alpha] - 2026-08-10
- Change Provenance Store (`modules/knowledge/provenance_store.py`) and test suite (`tests/test_change_provenance.py`).

#### [v0.07-alpha] - 2026-07-24
- Virtual Apply Mode & Shadow Simulation Engine (`modules/agent/virtual_apply.py`), scope-creep guard, and approval TTL guard.

#### [v0.01-alpha – v0.06-alpha]
- Core Event Bus, Trust 2.0, RBAC Permission Engine, Decision Memory, Multi-Agent Orchestration, Security Hardening, and Proposal-Mode Self-Improvement Engine.

</details>

---

## Deutsch

### [v0.10.2-alpha] - 2026-12-27

- **GitHub CI & Projekt-Standardisierung:**
  - Neuer GitHub-Actions-Workflow `.github/workflows/tests.yml` (`py_compile` + `pytest` auf Ubuntu & Windows, Python 3.11 & 3.12).
  - `pyproject.toml`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, Issue-/PR-Templates und Status-Badges in der `README.md` ergänzt.
- **Cross-Platform- & Test-Fixes:**
  - Fehlenden `Optional`-Import in `modules/llm/dataset_collector.py` behoben.
  - `_check_path_policy()` in `modules/llm/tool_calling.py` blockiert Windows-Laufwerkspfade (`C:\...`) jetzt auch unter Linux zuverlässig als Außenzugriff.
  - Websuche in `tests/test_deterministic_dispatcher.py` für Offline-CI-Umgebungen sauber gemockt.

### [v0.10.1-alpha] - 2026-12-27

- **DE/EN Lokalisierung (`modules/core/i18n.py`, `locales/de.json`, `locales/en.json`):**
  - Neuer `DE | EN` Sprachumschalter in der Web-UI-Topbar (`/api/i18n`) und im Desktop Server Control Center (`phoenix_control.py`), dauerhaft gespeichert in `data/ui_settings.json` (oder per `PHOENIX_LANG`).
  - Übersetzte Oberflächen für Topbar, Haupt-Dashboard (`/`), LLM Studio (`/llm_studio`), Phoenix Game Studio (`/gamedev`) und das Desktop Control Center.
  - Der Haupt-Chat passt die Standard-Antwortsprache von Phoenix automatisch an die gewählte Sprache an.

### [v0.10.0-alpha] - 2026-12-27

Großes Architektur-, Studio-, Konfigurations- und Memory-Upgrade.

#### Neue Features
- **Phoenix Game Studio (`modules/gamedev/`, `/gamedev`):**
  - Autonomer Game-Dev-Agenten-Loop für Web-2D/3D-Spiele (HTML5 Canvas & Three.js) mit Live-Spielvorschau und Dual-Parser (JSON + Qwen3/4 XML Tool-Calls).
  - **Headless Blender 3D-Engine (`blender_engine.py`):** Automatische `.glb`-Generierung inkl. 768x768 Vorschau-Render.
  - **Asset- & Vision-Engine (`asset_engine.py`):** Lokale Textur-/Sprite-Generierung (`sd-cli` Vulkan) und visueller Self-Check via automatischer `--mmproj`-Erkennung.
  - **Modularer GDD-Konzeptplaner (`docs/`):** Strukturierte Spielkonzepte (`00_VISION.md`, `plan_only`), Live-Telemetrie (`t/s`, GPU, Kontext) und bidirektionale Anbindung an die Phoenix Knowledge Base.
- **Universelle LLM-Konfiguration (`data/llm_config.json`, `modules/llm/native_engine.py`):**
  - Automatische Klassifizierung beliebiger GGUF-Modelle (inkl. Multi-Part-Splits) in 5 universelle Kategorien (`dense_small`, `dense_medium`, `dense_large`, `moe_medium`, `moe_large`) plus optionale `model_overrides`.
  - Bearbeitbar direkt im **Desktop Server Control Center** (neuer Tab `LLM-Konfiguration` in `phoenix_control.py`), im **LLM Studio (`/llm_studio`)** oder in jedem Texteditor.
- **Memory Brain 2.0 (`modules/memory/semantic_search.py`, `modules/memory/api.py`, `modules/chat/api.py`):**
  - Zero-Dependency CPU-Bedeutungs- & Ähnlichkeitssuche (< 2 ms, 0 MB VRAM) mit deutschem/englischem Stemming, N-Gramm-TF-IDF und Konzept-Matching.
  - **1-Klick Memory-Hygiene (`POST /api/memory/hygiene` + Dashboard-Button):** Entfernt abgelaufene, leere und semantisch doppelte Einträge.
  - **Dynamischer 32k-Kontext:** Standard-Kontext für MoE-Modelle auf `32.768` Tokens erhöht (`dense_small`: `24.576`); Chat-Verlauf (bis 36 Nachrichten) skaliert automatisch mit `ctx`.
  - Zeitstempel-basierte Widerspruchs-Auflösung, stilles Auto-Lernen wichtiger Nutzer-Fakten und Live-Kontext-Anzeige (`/api/chat/context_status`).
- **Tailscale Remote Access & Mobile PWA (`app.py`, `static/manifest.json`, `static/sw.js`, `static/dashboard.css`):**
  - Localhost-Security-Guard erlaubt jetzt zusätzlich **Tailscale IPv4 (`100.64.0.0/10`)** und **MagicDNS (`*.ts.net`)** bei weiterhin striktem Schutz gegen fremde Hosts/CSRF.
  - Installierbare Progressive Web App („Zum Startbildschirm hinzufügen“ inkl. Icon & responsivem Smartphone-Layout).

#### Architektur & Stabilität
- **`app.py` Refactoring (3.284 -> 1.020 Zeilen, -69 %):** Auslagerung in 9 saubere API-Module (`modules/remote/api.py`, `modules/coder/api.py`, `modules/filescanner/api.py`, `modules/system_health/api.py` & `checks.py`, `modules/core/pages.py`, `modules/memory/api.py`, `modules/persona/api.py`, `modules/chat/api.py`) – Kaltstart auf ~1,6 s beschleunigt.
- **Vulkan OOM-Schutz:** Standard-`-ncmoe` für `Qwen4-35B-A3B` auf `22` und `Gemma4-26B-A4B` auf `6` angehoben für sicheren VRAM-Puffer im Multitasking.

<details>
<summary>Ältere Versionen (v0.09-alpha und früher)</summary>

#### [v0.09-alpha] - 2026-12-15
- Native Vulkan MoE Engine mit statischem Teil-Offload (`-ncmoe`), Qwen4 Engram CPU-Offload, MTP Speculative Decoding & Gemma-4-Support.
- Idle-Watchdog-Fix (`touch_activity()`).
- OpenClaw-Style Persona & Onboarding (`modules/persona/`) und zweisprachige Dokumentation.

#### [v0.08-alpha] - 2026-08-10
- Change Provenance Store (`modules/knowledge/provenance_store.py`) inkl. Test-Suite (`tests/test_change_provenance.py`).

#### [v0.07-alpha] - 2026-07-24
- Virtual Apply Mode & Shadow Simulation Engine (`modules/agent/virtual_apply.py`), Scope-Creep-Guard & Approval-TTL-Guard.

#### [v0.01-alpha – v0.06-alpha]
- Event Bus Backbone, Trust 2.0, RBAC Permission Engine, Decision Memory, Multi-Agent-Orchestrierung, Security Hardening & Proposal-Mode Self-Improvement Engine.

</details>
