# Phoenix AI – Local Autonomous AI Operating System (v0.09-alpha)

[English](#english) | [Deutsch](#deutsch)

> **Engine:** Native `llama.cpp` Vulkan Server (`llama-server.exe` @ Port 8088) with automatic GGUF MTP detection (`--spec-type draft-mtp`), static MoE offload (`-ncmoe`) & Engram CPU offload  
> **Models (`C:\LLM Modelle\` / `PHOENIX_MODELS_DIR`):** `Qwen4-35B-A3B` (Pro) · `Gemma4-26B-A4B` (MoE) · `Qwen3.5-9B` (Allround, 100 % GPU) · `Qwen3.5-4B` (Fast/Voice)  
> **Repository:** [Phoenix-AI-Local/Phoenix](https://github.com/Phoenix-AI-Local/Phoenix) · **License:** [MIT](LICENSE)

---

## English

100 % local, high-performance AI assistant and engineering agent built on a **native `llama.cpp` Vulkan engine (0 % Ollama)**, isolated sub-agents, a multi-layer Memory Brain, streaming TTS, a built-in MCP server, and switchable web interfaces (**Classic Dashboard** & **Phoenix Core HUD**).

### Core Features

1. **Native Vulkan LLM Engine (`modules/llm/native_engine.py`):**
   - 0 % Ollama – direct orchestration of `llama-server` including static partial MoE offload (`-ncmoe`), Engram CPU offload for Qwen4, MTP speculative decoding, Gemma 4 support, and live model switching in the dashboard.
   - Live inference and context telemetry (context fill level, smoothed prompt progress, prompt/gen t/s, MTP acceptance rate).
2. **Three Modern Web Interfaces:**
   - **`/` (Classic Dashboard):** Productive ChatGPT/Claude-style layout with collapsible tool and thinking timeline, live telemetry, AMD GPU temp/load (`atiadlxx.dll`), and model switcher.
   - **`/hud` (Phoenix Core HUD):** Standalone sci-fi interface with an interactive, live-reactive Phoenix energy core and glass widgets.
   - **`/brain` (Memory Brain Graph):** Interactive knowledge galaxy across `memory_items`, `decisions`, `programming_knowledge`, and sub-agents.
   - Also included: **`/governance`** (audit log & telemetry) and **`/llm_studio`**.
3. **Autonomous Tools, Sandbox & Sub-Agents (`modules/llm/tool_calling.py`, `modules/agent/subagent_runner.py`):**
   - Atomic `apply_and_test_patch` (edit + syntax/test + auto-rollback), Python sandbox (`run_code_sandbox` up to 180 s), GitOps, and backup restore.
   - Isolated sub-agents (`researcher`, `coder`, `reviewer`) with dedicated context windows.
   - Opt-in `@phoenix_tool` plugin registry (`modules/*/tools.py`).
4. **Audio & Voice – 0 MB VRAM (`modules/media/`):**
   - **Sentence-by-sentence streaming TTS** (`edge-tts` + offline Windows SAPI fallback) and microphone voice input.
5. **OpenClaw-Style Persona & Onboarding (`modules/persona/`, `data/persona/`):**
   - Plain-text files `IDENTITY.md`, `SOUL.md`, `USER.md` plus a one-time, self-deleting `BOOTSTRAP.md` onboarding ritual via `update_persona`.
6. **MCP Server & Desktop Control Center:**
   - Zero-dependency MCP server (`phoenix_mcp_server.py`) for IDE and external agent integrations.
   - Cross-platform Control Center (`phoenix_control.py` / `start-phoenix-gui.cmd`) with Start/Stop/Restart, VRAM unload, and live logs.
7. **Localhost Security Guard (`app.py`):**
   - DNS rebinding protection (`Host` check), CSRF protection (`Origin` / `Sec-Fetch-Site`), and security headers (`X-Frame-Options: DENY`, `nosniff`, `no-referrer`).

### System Requirements & Tested Hardware

Depending on the selected model, Phoenix runs starting at **8 GB VRAM** via Vulkan (no CUDA required – compatible with AMD, Intel, and NVIDIA GPUs).

| Profile | GPU / VRAM | RAM | Recommended Models |
|---|---|---|---|
| **Minimum (8 GB class)** | Vulkan GPU with **8 GB VRAM** | 16 GB DDR4 | `Qwen3.5-4B`, `Qwen3.5-9B` (100 % GPU) |
| **Recommended (16 GB MoE)** | Vulkan GPU with **16 GB VRAM** *(ReBAR + XMP recommended)* | 32 GB DDR4 | `Qwen4-35B-A3B`, `Gemma4-26B-A4B`, `Qwen3.6-35B-A3B` |

- **OS & Software:** Windows 10/11 (actively tested), Python 3.11+, Git, NVMe SSD (~5–35 GB depending on model).
- **Linux Note:** Theoretically compatible (Python, Flask, and `llama.cpp` Vulkan), but **not actively tested on Linux yet** – Windows-specific defaults (e.g., `llama-server.exe`, `atiadlxx.dll` GPU telemetry, or `C:\LLM Modelle\`) must be configured via environment variables where needed.

#### Measured Benchmarks (`llama-server` Vulkan)

Tested on **Ryzen 5 3600 (6C/12T, 32 GB DDR4)** with **AMD Radeon RX 5500 XT (8 GB)** and **AMD Radeon RX 9060 XT (16 GB OC, XMP + Re-Size BAR enabled)**:

| GPU | Model & Quantization | Offload / Mode | Prompt Speed | Gen Speed |
|---|---|---|---|---|
| **RX 5500 XT (8 GB)** | `Qwen3.5-4B` / `Qwen3.5-9B` | 100 % GPU (Vulkan) | – | smooth (8 GB baseline) |
| **RX 9060 XT (16 GB)** | `Qwen3.6-35B-A3B` (`Q3_K_M`) | Static MoE offload (`-ncmoe`) | **~1,025 t/s** | **~67–70 t/s** |
| **RX 9060 XT (16 GB)** | `Gemma4-26B-A4B` (`Q4_K_M`) | Static MoE offload (`-ncmoe 5`) | **~770 t/s** | **~21–26 t/s** |
| **RX 9060 XT (16 GB)** | `Qwen4-35B-A3B` (`UD-Q4_K_XL`) | `-ncmoe 19` + Engram CPU offload + MTP | – | **~20–32 t/s** |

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
   - **8 GB VRAM:** e.g., `Qwen3.5-4B` or `Qwen3.5-9B` (`Q4_K_M`)
   - **16 GB VRAM:** e.g., `Qwen4-35B-A3B` (`UD-Q4_K_XL`), `Gemma4-26B-A4B` (`Q4_K_M`), or `Qwen3.6-35B-A3B` (`Q3_K_M`)

#### 4. Launch Phoenix & First-Time Setup

- **Desktop Control Center (recommended):** Double-click `start-phoenix-gui.cmd` -> click **Server starten**
- **Console:** `.\start-server.cmd` or `.\venv\Scripts\python.exe app.py`
- **Open Web UIs in Browser:**
  - Classic Dashboard: `http://127.0.0.1:5000/`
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

100 % lokaler, hochperformanter KI-Assistent & Engineering-Agent auf Basis einer **nativen `llama.cpp` Vulkan-Engine (0 % Ollama)**, isolierten Sub-Agenten, Memory Brain, Streaming-TTS, eigenem MCP-Server und zwei umschaltbaren Web-Oberflächen (**Classic Dashboard** & **Phoenix Core HUD**).

### Kernfunktionen

1. **Native Vulkan LLM Engine (`modules/llm/native_engine.py`):**
   - 0 % Ollama – direkte Steuerung von `llama-server` inkl. statischem MoE-Teil-Offload (`-ncmoe`), Engram-CPU-Offload für Qwen4, MTP Speculative Decoding, Gemma-4-Support und Live-Switch direkt im Dashboard.
   - Live-Inference- & Kontext-Telemetrie (Kontext-Füllstand, geglätteter Prompt-Fortschritt, Prompt/Gen t/s, MTP-Akzeptanz).
2. **Drei moderne Web-Oberflächen:**
   - **`/` (Classic Dashboard):** Produktives ChatGPT/Claude-Style Layout mit einklappbarer Tool- & Gedanken-Timeline, Live-Telemetrie, AMD-GPU-Temp/Last (`atiadlxx.dll`) & Modell-Wechsler.
   - **`/hud` (Phoenix Core HUD):** Eigenständige Sci-Fi-Oberfläche mit interaktivem, live reagierendem Phoenix-Energie-Kern & Glas-Widgets.
   - **`/brain` (Memory Brain Graph):** Interaktive Wissens-Galaxie über `memory_items`, `decisions`, `programming_knowledge` & Sub-Agenten.
   - Außerdem: **`/governance`** (Audit-Log & Telemetrie) und **`/llm_studio`**.
3. **Autonome Tools, Sandbox & Sub-Agenten (`modules/llm/tool_calling.py`, `modules/agent/subagent_runner.py`):**
   - Atomares `apply_and_test_patch` (Edit + Syntax/Test + Auto-Rollback), Python-Sandbox (`run_code_sandbox` bis 180 s), GitOps & Backup-Restore.
   - Isolierte Sub-Agenten (`researcher`, `coder`, `reviewer`) mit eigenem Kontextfenster.
   - Opt-In `@phoenix_tool` Plugin-Registry (`modules/*/tools.py`).
4. **Audio & Voice – 0 MB VRAM (`modules/media/`):**
   - **Satz-für-Satz-Streaming-TTS** (`edge-tts` `de-DE-KatjaNeural` + Offline Windows SAPI Fallback) + Mikrofon-Spracheingabe.
5. **OpenClaw-Style Persona & Onboarding (`modules/persona/`, `data/persona/`):**
   - Klartext-Dateien `IDENTITY.md`, `SOUL.md`, `USER.md` + einmaliges, selbstlöschendes `BOOTSTRAP.md`-Kennenlern-Ritual via `update_persona`.
6. **MCP-Server & Desktop Control Center:**
   - Zero-Dependency MCP-Server (`phoenix_mcp_server.py`) für IDE/Agent-Integrationen.
   - Cross-Platform Control Center (`phoenix_control.py` / `start-phoenix-gui.cmd`) mit Start/Stop/Restart, VRAM-Entladen & Live-Logs.
7. **Localhost-Security-Guard (`app.py`):**
   - DNS-Rebinding-Schutz (`Host`-Check), CSRF-Schutz (`Origin` / `Sec-Fetch-Site`) & Security-Header (`X-Frame-Options: DENY`, `nosniff`, `no-referrer`).

### Systemvoraussetzungen & Getestete Hardware

Phoenix läuft **je nach gewähltem Modell bereits ab 8 GB VRAM** über Vulkan (keine CUDA-Pflicht – voll AMD-, Intel- und NVIDIA-kompatibel).

| Profil | GPU / VRAM | RAM | Empfohlene Modelle |
|---|---|---|---|
| **Minimum (8 GB Klasse)** | Vulkan-GPU mit **8 GB VRAM** | 16 GB DDR4 | `Qwen3.5-4B`, `Qwen3.5-9B` (100 % GPU) |
| **Empfohlen (16 GB MoE)** | Vulkan-GPU mit **16 GB VRAM** *(ReBAR + XMP empfohlen)* | 32 GB DDR4 | `Qwen4-35B-A3B`, `Gemma4-26B-A4B`, `Qwen3.6-35B-A3B` |

- **OS & Software:** Windows 10/11 (aktiv getestet), Python 3.11+, Git, NVMe-SSD (ca. 5–35 GB je nach Modell).
- **Linux-Hinweis:** Theoretisch kompatibel (Python, Flask & `llama.cpp` Vulkan), bisher jedoch **nicht aktiv unter Linux getestet** – einzelne Windows-spezifische Pfade/Binaries (z. B. `llama-server.exe`, `atiadlxx.dll`-GPU-Telemetrie oder `C:\LLM Modelle\`) müssten dort ggf. angepasst werden.

#### Gemessene Praxis-Werte (`llama-server` Vulkan)

Getestet auf **Ryzen 5 3600 (6C/12T, 32 GB DDR4)** mit **AMD Radeon RX 5500 XT (8 GB)** und **AMD Radeon RX 9060 XT (16 GB OC, XMP + Re-Size BAR aktiv)**:

| Grafikkarte | Modell & Quantisierung | Offload / Modus | Prompt-Speed | Gen-Speed |
|---|---|---|---|---|
| **RX 5500 XT (8 GB)** | `Qwen3.5-4B` / `Qwen3.5-9B` | 100 % GPU (Vulkan) | – | flüssig (8 GB Basis) |
| **RX 9060 XT (16 GB)** | `Qwen3.6-35B-A3B` (`Q3_K_M`) | Statischer MoE-Offload (`-ncmoe`) | **~1.025 t/s** | **~67–70 t/s** |
| **RX 9060 XT (16 GB)** | `Gemma4-26B-A4B` (`Q4_K_M`) | Statischer MoE-Offload (`-ncmoe 5`) | **~770 t/s** | **~21–26 t/s** |
| **RX 9060 XT (16 GB)** | `Qwen4-35B-A3B` (`UD-Q4_K_XL`) | `-ncmoe 19` + Engram CPU-Offload + MTP | – | **~20–32 t/s** |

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
   - **8 GB VRAM:** z. B. `Qwen3.5-4B` oder `Qwen3.5-9B` (`Q4_K_M`)
   - **16 GB VRAM:** z. B. `Qwen4-35B-A3B` (`UD-Q4_K_XL`), `Gemma4-26B-A4B` (`Q4_K_M`) oder `Qwen3.6-35B-A3B` (`Q3_K_M`)

#### 4. Phoenix starten & Ersteinrichtung

- **Desktop Control Center (empfohlen):** Doppelklick auf `start-phoenix-gui.cmd` -> Klick auf **Server starten**
- **Konsole:** `.\start-server.cmd` oder `.\venv\Scripts\python.exe app.py`
- **Web-Oberflächen im Browser öffnen:**
  - Classic Dashboard: `http://127.0.0.1:5000/`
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
