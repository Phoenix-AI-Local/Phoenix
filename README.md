# Phoenix AI – Local Autonomous AI Operating System (v0.10.2-alpha)

[![Tests](https://github.com/Phoenix-AI-Local/Phoenix/actions/workflows/tests.yml/badge.svg)](https://github.com/Phoenix-AI-Local/Phoenix/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/tag/Phoenix-AI-Local/Phoenix?label=version)](https://github.com/Phoenix-AI-Local/Phoenix/releases)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[English](#english) | [Deutsch](#deutsch)

> **Engine:** Native `llama.cpp` Vulkan Server (`llama-server.exe` @ Port 8088) with automatic GGUF MTP detection (`--spec-type draft-mtp`), static MoE offload (`-ncmoe`), Engram CPU offload & automatic `--mmproj` Vision projector detection  
> **Models (`C:\LLM Modelle\` / `PHOENIX_MODELS_DIR`):** Works with any GGUF via auto-categorized `data/llm_config.json` (e.g. `Qwen4-35B-A3B`, `Gemma4-26B-A4B`, `Qwen3.5-9B`, `Qwen3.5-4B`, Llama, Mistral, DeepSeek)  
> **Repository:** [Phoenix-AI-Local/Phoenix](https://github.com/Phoenix-AI-Local/Phoenix) · **License:** [MIT](LICENSE)

---

## English

100 % local, high-performance AI assistant and engineering agent built on a **native `llama.cpp` Vulkan engine (0 % Ollama)**, isolated sub-agents, a semantic Memory Brain, **Phoenix Game Studio (2D/3D + Blender + Vision)**, streaming TTS, a built-in MCP server, a desktop Control Center, and mobile PWA / Tailscale support.

### Core Features

1. **Native Vulkan LLM Engine & Universal Config (`modules/llm/native_engine.py`, `data/llm_config.json`):**
   - 0 % Ollama – direct orchestration of `llama-server` with static partial MoE offload (`-ncmoe`), Engram CPU offload for Qwen4, MTP speculative decoding, automatic `--mmproj` vision attachment, and live model switching.
   - **Auto-Categorized Config:** Automatically classifies any GGUF into 5 universal categories (`dense_small`, `dense_medium`, `dense_large`, `moe_medium`, `moe_large`) plus optional `model_overrides` – editable via the **Desktop Control Center (`LLM-Konfiguration`)**, **LLM Studio**, or any text editor.
   - Live inference and context telemetry (32k default MoE context, fill bar, prompt/gen t/s, MTP acceptance rate).
2. **Modern Web Interfaces & Studios:**
   - **`/` (Classic Dashboard):** ChatGPT/Claude-style layout with collapsible tool/thinking timeline, live telemetry, AMD GPU temp/load (`atiadlxx.dll`), live context bar, 1-click Memory Hygiene, and model switcher.
   - **`/gamedev` (Phoenix Game Studio):** Autonomous Web 2D/3D game-dev agent (HTML5 Canvas & Three.js) with live preview, headless **Blender** `.glb` + preview rendering, local Vulkan `sd-cli` texture/sprite generator, Vision self-check loop, modular `docs/` GDD planner, and Knowledge Base integration.
   - **`/hud` (Phoenix Core HUD):** Standalone sci-fi interface with a live-reactive energy core and glass widgets.
   - **`/brain` (Memory Brain Graph):** Interactive knowledge galaxy across `memory_items`, `decisions`, `programming_knowledge`, and sub-agents.
   - Also included: **`/governance`** (audit log & telemetry) and **`/llm_studio`**.
3. **Memory Brain 2.0 – 0 MB VRAM (`modules/memory/`):**
   - Zero-dependency local CPU semantic & fuzzy memory search (`modules/memory/semantic_search.py`) with German/English stemming, n-gram TF-IDF, and concept matching.
   - Dynamic chat history scaling based on active model `ctx`, timestamped conflict resolution, silent auto-learning of durable facts, and 1-click **Memory Hygiene** (`POST /api/memory/hygiene`).
4. **Autonomous Tools, Sandbox & Sub-Agents (`modules/llm/tool_calling.py`, `modules/agent/subagent_runner.py`):**
   - Atomic `apply_and_test_patch` (edit + syntax/test + auto-rollback), Python sandbox (`run_code_sandbox` up to 180 s), GitOps, and backup restore.
   - Isolated sub-agents (`researcher`, `coder`, `reviewer`) with dedicated context windows.
   - Opt-in `@phoenix_tool` plugin registry (`modules/*/tools.py`) and modular Flask API architecture (`app.py` ~1,000 lines, ~1.6 s cold boot).
5. **Audio & Voice – 0 MB VRAM (`modules/media/`):**
   - **Sentence-by-sentence streaming TTS** (`edge-tts` + offline Windows SAPI fallback) and microphone voice input.
6. **OpenClaw-Style Persona & Onboarding (`modules/persona/`, `data/persona/`):**
   - Plain-text files `IDENTITY.md`, `SOUL.md`, `USER.md` plus a one-time, self-deleting `BOOTSTRAP.md` onboarding ritual via `update_persona`.
7. **MCP Server, Desktop Control Center & Mobile PWA:**
   - Zero-dependency MCP server (`phoenix_mcp_server.py`) for IDE and external agent integrations.
   - Desktop Control Center (`phoenix_control.py` / `start-phoenix-gui.cmd`) with Start/Stop/Restart, VRAM unload, live logs, and built-in **`LLM-Konfiguration`** editor.
   - Installable **Mobile PWA** (`/manifest.json`, `/sw.js`) + responsive mobile UI + **DE/EN Localization** (`locales/de.json`, `locales/en.json`, topbar & Control Center switcher).
8. **Localhost & Tailscale Security Guard (`app.py`):**
   - DNS rebinding protection (`Host` check allowing localhost, private LAN, and **Tailscale `100.64.0.0/10` / `*.ts.net`**), CSRF protection (`Origin` / `Sec-Fetch-Site`), and security headers.

### System Requirements & Tested Hardware

Depending on the selected model, Phoenix runs starting at **8 GB VRAM** via Vulkan (no CUDA required – compatible with AMD, Intel, and NVIDIA GPUs).

| Profile | GPU / VRAM | RAM | Recommended Models |
|---|---|---|---|
| **Minimum (8 GB class)** | Vulkan GPU with **8 GB VRAM** | 16 GB DDR4 | `Qwen3.5-4B`, `Qwen3.5-9B` (100 % GPU) |
| **Recommended (16 GB MoE)** | Vulkan GPU with **16 GB VRAM** *(ReBAR + XMP recommended)* | 32 GB DDR4 | `Qwen4-35B-A3B`, `Gemma4-26B-A4B`, `Qwen3.6-35B-A3B` |

- **OS & Software:** Windows 10/11 (actively tested), Python 3.11+, Git, NVMe SSD (~5–35 GB depending on model). Optional: Blender (for 3D `.glb` generation in Game Studio).
- **Linux Note:** Theoretically compatible (Python, Flask, and `llama.cpp` Vulkan), but **not actively tested on Linux yet** – Windows-specific defaults (e.g., `llama-server.exe`, `atiadlxx.dll` GPU telemetry, or `C:\LLM Modelle\`) must be configured via environment variables where needed.

#### Measured Benchmarks (`llama-server` Vulkan)

Tested on **Ryzen 5 3600 (6C/12T, 32 GB DDR4)** with **AMD Radeon RX 5500 XT (8 GB)** and **AMD Radeon RX 9060 XT (16 GB OC, XMP + Re-Size BAR enabled)**:

| GPU | Model & Quantization | Offload / Mode | Prompt Speed | Gen Speed |
|---|---|---|---|---|
| **RX 5500 XT (8 GB)** | `Qwen3.5-4B` / `Qwen3.5-9B` | 100 % GPU (Vulkan) | – | smooth (8 GB baseline) |
| **RX 9060 XT (16 GB)** | `Qwen3.6-35B-A3B` (`Q3_K_M`) | Static MoE offload (`-ncmoe 12`) | **~1,025 t/s** | **~67–70 t/s** |
| **RX 9060 XT (16 GB)** | `Gemma4-26B-A4B` (`Q4_K_M`) | Static MoE offload (`-ncmoe 6`) | **~770 t/s** | **~21–26 t/s** |
| **RX 9060 XT (16 GB)** | `Qwen4-35B-A3B` (`UD-Q4_K_XL`) | `-ncmoe 22` + Engram CPU offload + MTP (32k ctx) | – | **~18–26 t/s** |

> **Tip for 16 GB AMD GPUs:** Enable **XMP** and **Above 4G Decoding / Re-Size BAR** in BIOS – combined with static `-ncmoe` partial offload, this dramatically increases both prompt and generation speed compared to dynamic MoE caching.

### Installation & Setup (Windows)

#### 1. Clone Repository & Create Python Environment

```powershell
git clone https://github.com/Phoenix-AI-Local/Phoenix.git
cd Phoenix
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

#### 2. Add Native `llama.cpp` Vulkan Engine

1. Download the latest Windows Vulkan release (`llama-...-bin-win-vulkan-x64.zip`) from [ggml-org/llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases).
2. Extract the contents (especially `llama-server.exe` and its DLLs) into **`modules/llm/bin_vulkan/`**.
   - Alternatively, set a custom binary path via the `PHOENIX_LLAMA_SERVER_BIN` environment variable.

#### 3. Add GGUF Models

1. Create a model directory (default: **`C:\LLM Modelle\`**, or set a custom path via `PHOENIX_MODELS_DIR`).
2. Place one or more `.gguf` models (e.g., from HuggingFace) inside:
   - **8 GB VRAM:** e.g., `Qwen3.5-4B` or `Qwen3.5-9B` (`Q4_K_M`, optional matching `*mmproj*.gguf` for Vision)
   - **16 GB VRAM:** e.g., `Qwen4-35B-A3B` (`UD-Q4_K_XL`), `Gemma4-26B-A4B` (`Q4_K_M`), or `Qwen3.6-35B-A3B` (`Q3_K_M`)

#### 4. Launch Phoenix & First-Time Setup

- **Desktop Control Center (recommended):** Double-click `start-phoenix-gui.cmd` -> click **Start** (adjust LLM parameters anytime in the **`LLM-Konfiguration`** tab)
- **Console:** `.\start-server.cmd` or `.\venv\Scripts\python.exe app.py`
- **Open Web UIs in Browser:**
  - Classic Dashboard: `http://127.0.0.1:5000/`
  - Phoenix Game Studio: `http://127.0.0.1:5000/gamedev`
  - Phoenix Core HUD: `http://127.0.0.1:5000/hud`
  - Memory Brain Graph: `http://127.0.0.1:5000/brain`
- **First Chat:** Select your GGUF model at the top of the dashboard. On the first chat, the automatic onboarding (`data/persona/BOOTSTRAP.md`) walks you through personalizing `IDENTITY.md`, `SOUL.md`, and `USER.md`.

#### Linux (Experimental / Not Actively Tested)

```bash
git clone https://github.com/Phoenix-AI-Local/Phoenix.git
cd Phoenix
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

export PHOENIX_LLAMA_SERVER_BIN=/path/to/llama-server
export PHOENIX_MODELS_DIR=/path/to/llm-models
./start-server.sh
# or directly: python app.py
```

*(Note: On Linux systems with a graphical desktop environment, the Control Center can also be launched via `./start-phoenix-gui.sh` or `python phoenix_control.py`; for headless servers, `./start-server.sh` is sufficient. Windows-specific GPU telemetry such as `atiadlxx.dll` is automatically skipped on Linux.)*

### Documentation

- **Architecture:** [`ARCHITECTURE.md`](ARCHITECTURE.md)
- **Module Overview:** [`modules/README.md`](modules/README.md)
- **System Identity:** [`IDENTITY.md`](IDENTITY.md) & `data/persona/` (`IDENTITY.md`, `SOUL.md`, `USER.md`)
- **Constitution & Safety:** [`CONSTITUTION.md`](CONSTITUTION.md)
- **Roadmap:** [`PHOENIX_ROADMAP.md`](PHOENIX_ROADMAP.md)
- **Changelog:** [`CHANGELOG.md`](CHANGELOG.md)
- **License:** [`LICENSE`](LICENSE) (MIT)

---

## Deutsch

100 % lokaler, hochperformanter KI-Assistent & Engineering-Agent auf Basis einer **nativen `llama.cpp` Vulkan-Engine (0 % Ollama)**, isolierten Sub-Agenten, semantischem Memory Brain, **Phoenix Game Studio (2D/3D + Blender + Vision)**, Streaming-TTS, eigenem MCP-Server, Desktop Control Center und Mobile-PWA-/Tailscale-Support.

### Kernfunktionen

1. **Native Vulkan LLM Engine & Universelle Config (`modules/llm/native_engine.py`, `data/llm_config.json`):**
   - 0 % Ollama – direkte Steuerung von `llama-server` inkl. statischem MoE-Teil-Offload (`-ncmoe`), Engram-CPU-Offload für Qwen4, MTP Speculative Decoding, automatischer `--mmproj` Vision-Erkennung und Live-Modellwechsel.
   - **Auto-kategorisierte Config:** Ordnet jedes beliebige GGUF automatisch in 5 universelle Kategorien ein (`dense_small`, `dense_medium`, `dense_large`, `moe_medium`, `moe_large`) + optionale `model_overrides` – direkt bearbeitbar im **Desktop Control Center (`LLM-Konfiguration`)**, im **LLM Studio** oder per Texteditor.
   - Live-Inference- & Kontext-Telemetrie (Standard 32k Kontext für MoE, Füllstandsbalken, Prompt/Gen t/s, MTP-Akzeptanz).
2. **Moderne Web-Oberflächen & Studios:**
   - **`/` (Classic Dashboard):** ChatGPT/Claude-Style Layout mit einklappbarer Tool- & Gedanken-Timeline, Live-Telemetrie, AMD-GPU-Temp/Last (`atiadlxx.dll`), Live-Kontext-Anzeige, 1-Klick Memory-Hygiene & Modell-Wechsler.
   - **`/gamedev` (Phoenix Game Studio):** Autonomer Web-2D/3D-Game-Dev-Agent (HTML5 Canvas & Three.js) mit Live-Preview, Headless **Blender** `.glb`-Export + Vorschau-Render, lokalem Vulkan `sd-cli` Textur-/Sprite-Generator, Vision-Self-Check, modularem `docs/`-GDD-Planer & Knowledge-Base-Anbindung.
   - **`/hud` (Phoenix Core HUD):** Eigenständige Sci-Fi-Oberfläche mit interaktivem, live reagierendem Phoenix-Energie-Kern & Glas-Widgets.
   - **`/brain` (Memory Brain Graph):** Interaktive Wissens-Galaxie über `memory_items`, `decisions`, `programming_knowledge` & Sub-Agenten.
   - Außerdem: **`/governance`** (Audit-Log & Telemetrie) und **`/llm_studio`**.
3. **Memory Brain 2.0 – 0 MB VRAM (`modules/memory/`):**
   - Lokale CPU-Bedeutungs- & Ähnlichkeitssuche (`modules/memory/semantic_search.py`, < 2 ms, keine Extra-Pakete) mit deutschem/englischem Stemming, N-Gramm-TF-IDF und Konzept-Matching.
   - Dynamisch an `ctx` skaliertes Chat-Verlaufsfenster, Datums-/Widerspruchs-Regel, stilles Auto-Lernen wichtiger Fakten und 1-Klick **Memory-Hygiene** (`POST /api/memory/hygiene`).
4. **Autonome Tools, Sandbox & Sub-Agenten (`modules/llm/tool_calling.py`, `modules/agent/subagent_runner.py`):**
   - Atomares `apply_and_test_patch` (Edit + Syntax/Test + Auto-Rollback), Python-Sandbox (`run_code_sandbox` bis 180 s), GitOps & Backup-Restore.
   - Isolierte Sub-Agenten (`researcher`, `coder`, `reviewer`) mit eigenem Kontextfenster.
   - Opt-In `@phoenix_tool` Plugin-Registry (`modules/*/tools.py`) und entschlackte modulare Flask-Architektur (`app.py` ~1.000 Zeilen, ~1,6 s Kaltstart).
5. **Audio & Voice – 0 MB VRAM (`modules/media/`):**
   - **Satz-für-Satz-Streaming-TTS** (`edge-tts` + Offline Windows SAPI Fallback) + Mikrofon-Spracheingabe.
6. **OpenClaw-Style Persona & Onboarding (`modules/persona/`, `data/persona/`):**
   - Klartext-Dateien `IDENTITY.md`, `SOUL.md`, `USER.md` + einmaliges, selbstlöschendes `BOOTSTRAP.md`-Kennenlern-Ritual via `update_persona`.
7. **MCP-Server, Desktop Control Center & Mobile PWA:**
   - Zero-Dependency MCP-Server (`phoenix_mcp_server.py`) für IDE/Agent-Integrationen.
   - Desktop Control Center (`phoenix_control.py` / `start-phoenix-gui.cmd`) mit Start/Stop/Restart, VRAM-Entladen, Live-Logs & eigenem **`LLM-Konfiguration`**-Tab.
   - Installierbare **Mobile PWA** (`/manifest.json`, `/sw.js`) + responsives Handy-Layout + **DE/EN Lokalisierung** (`locales/de.json`, `locales/en.json`, Umschalter in Topbar & Control Center).
8. **Localhost- & Tailscale-Security-Guard (`app.py`):**
   - DNS-Rebinding-Schutz (`Host`-Check erlaubt Localhost, privates LAN und **Tailscale `100.64.0.0/10` / `*.ts.net`**), CSRF-Schutz (`Origin` / `Sec-Fetch-Site`) & Security-Header.

### Systemvoraussetzungen & Getestete Hardware

Phoenix läuft **je nach gewähltem Modell bereits ab 8 GB VRAM** über Vulkan (keine CUDA-Pflicht – voll AMD-, Intel- und NVIDIA-kompatibel).

| Profil | GPU / VRAM | RAM | Empfohlene Modelle |
|---|---|---|---|
| **Minimum (8 GB Klasse)** | Vulkan-GPU mit **8 GB VRAM** | 16 GB DDR4 | `Qwen3.5-4B`, `Qwen3.5-9B` (100 % GPU) |
| **Empfohlen (16 GB MoE)** | Vulkan-GPU mit **16 GB VRAM** *(ReBAR + XMP empfohlen)* | 32 GB DDR4 | `Qwen4-35B-A3B`, `Gemma4-26B-A4B`, `Qwen3.6-35B-A3B` |

- **OS & Software:** Windows 10/11 (aktiv getestet), Python 3.11+, Git, NVMe-SSD (ca. 5–35 GB je nach Modell). Optional: Blender (für 3D-`.glb`-Modelle im Game Studio).
- **Linux-Hinweis:** Theoretisch kompatibel (Python, Flask & `llama.cpp` Vulkan), bisher jedoch **nicht aktiv unter Linux getestet** – einzelne Windows-spezifische Pfade/Binaries (z. B. `llama-server.exe`, `atiadlxx.dll`-GPU-Telemetrie oder `C:\LLM Modelle\`) müssten dort ggf. angepasst werden.

#### Gemessene Praxis-Werte (`llama-server` Vulkan)

Getestet auf **Ryzen 5 3600 (6C/12T, 32 GB DDR4)** mit **AMD Radeon RX 5500 XT (8 GB)** und **AMD Radeon RX 9060 XT (16 GB OC, XMP + Re-Size BAR aktiv)**:

| Grafikkarte | Modell & Quantisierung | Offload / Modus | Prompt-Speed | Gen-Speed |
|---|---|---|---|---|
| **RX 5500 XT (8 GB)** | `Qwen3.5-4B` / `Qwen3.5-9B` | 100 % GPU (Vulkan) | – | flüssig (8 GB Basis) |
| **RX 9060 XT (16 GB)** | `Qwen3.6-35B-A3B` (`Q3_K_M`) | Statischer MoE-Offload (`-ncmoe 12`) | **~1.025 t/s** | **~67–70 t/s** |
| **RX 9060 XT (16 GB)** | `Gemma4-26B-A4B` (`Q4_K_M`) | Statischer MoE-Offload (`-ncmoe 6`) | **~770 t/s** | **~21–26 t/s** |
| **RX 9060 XT (16 GB)** | `Qwen4-35B-A3B` (`UD-Q4_K_XL`) | `-ncmoe 22` + Engram CPU-Offload + MTP (32k ctx) | – | **~18–26 t/s** |

> **Tipp für 16 GB AMD-GPUs:** **XMP** und **Above 4G Decoding / Re-Size BAR** im BIOS aktivieren – zusammen mit dem statischen `-ncmoe`-Teil-Offload vervielfacht sich die Prompt- und Generierungs-Geschwindigkeit gegenüber dynamischem MoE-Caching.

### Installation & Einrichtung (Windows)

#### 1. Repository klonen & Python-Umgebung einrichten

```powershell
git clone https://github.com/Phoenix-AI-Local/Phoenix.git
cd Phoenix
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

#### 2. Native `llama.cpp` Vulkan-Engine hinterlegen

1. Aktuelles Windows-Vulkan-Release (`llama-...-bin-win-vulkan-x64.zip`) von [ggml-org/llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) herunterladen.
2. Den Inhalt (insbesondere `llama-server.exe` und zugehörige DLLs) nach **`modules/llm/bin_vulkan/`** entpacken.
   - Alternativ kann ein eigener Pfad über die Umgebungsvariable `PHOENIX_LLAMA_SERVER_BIN` gesetzt werden.

#### 3. GGUF-Modelle ablegen

1. Einen Modell-Ordner anlegen (Standard: **`C:\LLM Modelle\`**, oder eigener Pfad über die Umgebungsvariable `PHOENIX_MODELS_DIR`).
2. Ein oder mehrere `.gguf`-Modelle (z. B. von HuggingFace) dort hineinlegen:
   - **8 GB VRAM:** z. B. `Qwen3.5-4B` oder `Qwen3.5-9B` (`Q4_K_M`, optional passendes `*mmproj*.gguf` für Vision)
   - **16 GB VRAM:** z. B. `Qwen4-35B-A3B` (`UD-Q4_K_XL`), `Gemma4-26B-A4B` (`Q4_K_M`) oder `Qwen3.6-35B-A3B` (`Q3_K_M`)

#### 4. Phoenix starten & Ersteinrichtung

- **Desktop Control Center (empfohlen):** Doppelklick auf `start-phoenix-gui.cmd` -> Klick auf **Start** (LLM-Parameter jederzeit im Tab **`LLM-Konfiguration`** anpassbar)
- **Konsole:** `.\start-server.cmd` oder `.\venv\Scripts\python.exe app.py`
- **Web-Oberflächen im Browser öffnen:**
  - Classic Dashboard: `http://127.0.0.1:5000/`
  - Phoenix Game Studio: `http://127.0.0.1:5000/gamedev`
  - Phoenix Core HUD: `http://127.0.0.1:5000/hud`
  - Memory Brain Graph: `http://127.0.0.1:5000/brain`
- **Erster Start:** Oben im Dashboard das gewünschte GGUF-Modell auswählen. Beim ersten Chat führt dich das automatische Onboarding (`data/persona/BOOTSTRAP.md`) kurz durch deine persönliche Einrichtung (`IDENTITY.md`, `SOUL.md`, `USER.md`).

#### Linux (Experimentell / Nicht aktiv getestet)

```bash
git clone https://github.com/Phoenix-AI-Local/Phoenix.git
cd Phoenix
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

export PHOENIX_LLAMA_SERVER_BIN=/pfad/zu/llama-server
export PHOENIX_MODELS_DIR=/pfad/zu/llm-modellen
./start-server.sh
# oder direkt: python app.py
```

*(Hinweis: Falls eine grafische Desktop-Oberfläche vorhanden ist, lässt sich das Control Center unter Linux auch über `./start-phoenix-gui.sh` bzw. `python phoenix_control.py` starten – für Headless-Server genügt `./start-server.sh`. Windows-spezifische GPU-Telemetrie wie `atiadlxx.dll` wird unter Linux automatisch übersprungen.)*

### Dokumentation

- **Architektur:** [`ARCHITECTURE.md`](ARCHITECTURE.md)
- **Modul-Übersicht:** [`modules/README.md`](modules/README.md)
- **System-Identität:** [`IDENTITY.md`](IDENTITY.md) & `data/persona/` (`IDENTITY.md`, `SOUL.md`, `USER.md`)
- **Verfassung & Safety:** [`CONSTITUTION.md`](CONSTITUTION.md)
- **Roadmap:** [`PHOENIX_ROADMAP.md`](PHOENIX_ROADMAP.md)
- **Changelog:** [`CHANGELOG.md`](CHANGELOG.md)
- **Lizenz:** [`LICENSE`](LICENSE) (MIT)
