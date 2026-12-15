# Phoenix AI – Lokales Autonomes KI-Betriebssystem (v0.09-alpha)

100 % lokaler, hochperformanter KI-Assistent & Engineering-Agent auf Basis einer **nativen `llama.cpp` Vulkan-Engine (0 % Ollama)**, isolierten Sub-Agenten, Memory Brain, Streaming-TTS, eigenem MCP-Server und zwei umschaltbaren Web-Oberflächen (**Classic Dashboard** & **Phoenix Core HUD**).

> **Engine:** Native `llama.cpp` Vulkan Server (`llama-server.exe` @ Port 8088) mit automatischer GGUF-MTP-Erkennung (`--spec-type draft-mtp`), statischem MoE-Offload (`-ncmoe`) & Engram-CPU-Offload
> **Modelle (NVMe `C:\LLM Modelle\`):** `Qwen4-35B-A3B` (Pro) · `Gemma4-26B-A4B` (MoE) · `Qwen3.5-9B` (Allround, 100 % GPU) · `Qwen3.5-4B` (Fast/Voice)
> **Repository:** [Phoenix-AI-Local/Phoenix](https://github.com/Phoenix-AI-Local/Phoenix)

---

## Kernfunktionen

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

---

## Systemvoraussetzungen & Getestete Hardware

Phoenix läuft **je nach gewähltem Modell bereits ab 8 GB VRAM** über Vulkan (keine CUDA-Pflicht – voll AMD-, Intel- und NVIDIA-kompatibel).

| Profil | GPU / VRAM | RAM | Empfohlene Modelle |
|---|---|---|---|
| **Minimum (8 GB Klasse)** | Vulkan-GPU mit **8 GB VRAM** | 16 GB DDR4 | `Qwen3.5-4B`, `Qwen3.5-9B` (100 % GPU) |
| **Empfohlen (16 GB MoE)** | Vulkan-GPU mit **16 GB VRAM** *(ReBAR + XMP empfohlen)* | 32 GB DDR4 | `Qwen4-35B-A3B`, `Gemma4-26B-A4B`, `Qwen3.6-35B-A3B` |

- **OS & Software:** Windows 10/11 (aktiv getestet), Python 3.11+, Git, NVMe-SSD (ca. 5–35 GB je nach Modell).
- **Linux-Hinweis:** Theoretisch kompatibel (Python, Flask & `llama.cpp` Vulkan), bisher jedoch **nicht aktiv unter Linux getestet** – einzelne Windows-spezifische Pfade/Binaries (z. B. `llama-server.exe`, `atiadlxx.dll`-GPU-Telemetrie oder `C:\LLM Modelle\`) müssten dort ggf. angepasst werden.

### Gemessene Praxis-Werte (`llama-server` Vulkan)

Getestet auf **Ryzen 5 3600 (6C/12T, 32 GB DDR4)** mit **AMD Radeon RX 5500 XT (8 GB)** und **AMD Radeon RX 9060 XT (16 GB OC, XMP + Re-Size BAR aktiv)**:

| Grafikkarte | Modell & Quantisierung | Offload / Modus | Prompt-Speed | Gen-Speed |
|---|---|---|---|---|
| **RX 5500 XT (8 GB)** | `Qwen3.5-4B` / `Qwen3.5-9B` | 100 % GPU (Vulkan) | – | flüssig (8 GB Basis) |
| **RX 9060 XT (16 GB)** | `Qwen3.6-35B-A3B` (`Q3_K_M`) | Statischer MoE-Offload (`-ncmoe`) | **~1.025 t/s** | **~67–70 t/s** |
| **RX 9060 XT (16 GB)** | `Gemma4-26B-A4B` (`Q4_K_M`) | Statischer MoE-Offload (`-ncmoe 5`) | **~770 t/s** | **~21–26 t/s** |
| **RX 9060 XT (16 GB)** | `Qwen4-35B-A3B` (`UD-Q4_K_XL`) | `-ncmoe 19` + Engram CPU-Offload + MTP | – | **~20–32 t/s** |

> **Tipp für 16 GB AMD-GPUs:** **XMP** und **Above 4G Decoding / Re-Size BAR** im BIOS aktivieren – zusammen mit dem statischen `-ncmoe`-Teil-Offload vervielfacht sich die Prompt- und Generierungs-Geschwindigkeit gegenüber dynamischem MoE-Caching.

---

## Installation & Einrichtung (Windows)

### 1. Repository klonen & Python-Umgebung einrichten

```powershell
git clone https://github.com/Phoenix-AI-Local/Phoenix.git
cd Phoenix
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Native `llama.cpp` Vulkan-Engine hinterlegen

1. Aktuelles Windows-Vulkan-Release (`llama-...-bin-win-vulkan-x64.zip`) von [ggml-org/llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) herunterladen.
2. Den Inhalt (insbesondere `llama-server.exe` und zugehörige DLLs) nach **`modules/llm/bin_vulkan/`** entpacken.
   - Alternativ kann ein eigener Pfad über die Umgebungsvariable `PHOENIX_LLAMA_SERVER_BIN` gesetzt werden.

### 3. GGUF-Modelle ablegen

1. Einen Modell-Ordner anlegen (Standard: **`C:\LLM Modelle\`**, oder eigener Pfad über die Umgebungsvariable `PHOENIX_MODELS_DIR`).
2. Ein oder mehrere `.gguf`-Modelle (z. B. von HuggingFace) dort hineinlegen:
   - **8 GB VRAM:** z. B. `Qwen3.5-4B` oder `Qwen3.5-9B` (`Q4_K_M`)
   - **16 GB VRAM:** z. B. `Qwen4-35B-A3B` (`UD-Q4_K_XL`), `Gemma4-26B-A4B` (`Q4_K_M`) oder `Qwen3.6-35B-A3B` (`Q3_K_M`)

### 4. Phoenix starten & Ersteinrichtung

- **Desktop Control Center (empfohlen):** Doppelklick auf `start-phoenix-gui.cmd` → Klick auf **Server starten**
- **Konsole:** `.\start-server.cmd` oder `.\venv\Scripts\python.exe app.py`
- **Web-Oberflächen im Browser öffnen:**
  - Classic Dashboard: `http://127.0.0.1:5000/`
  - Phoenix Core HUD: `http://127.0.0.1:5000/hud`
  - Memory Brain Graph: `http://127.0.0.1:5000/brain`
- **Erster Start:** Oben im Dashboard das gewünschte GGUF-Modell auswählen. Beim ersten Chat führt dich das automatische Onboarding (`data/persona/BOOTSTRAP.md`) kurz durch deine persönliche Einrichtung (`IDENTITY.md`, `SOUL.md`, `USER.md`).

### Linux (Experimentell / Nicht aktiv getestet)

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

---

## Dokumentation

- **Architektur:** [`ARCHITECTURE.md`](ARCHITECTURE.md)
- **Modul-Übersicht:** [`modules/README.md`](modules/README.md)
- **System-Identität:** [`IDENTITY.md`](IDENTITY.md) & `data/persona/` (`IDENTITY.md`, `SOUL.md`, `USER.md`)
- **Verfassung & Safety:** [`CONSTITUTION.md`](CONSTITUTION.md)
- **Changelog:** [`CHANGELOG.md`](CHANGELOG.md)
- **Lizenz:** [`LICENSE`](LICENSE) (MIT)
