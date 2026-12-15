# 🏗️ Phoenix Architecture

Übersicht der zentralen Daten-, Inference- und Sicherheitsflüsse des Phoenix KI-Systems.

---

## 1) End-to-End System-Flow

1. **UI-Layer (`templates/*`, `static/*`):**
   - `/` Classic Dashboard (`index.html`), `/hud` Phoenix Core HUD (`hud.html`), `/brain` Knowledge Graph (`brain.html`), `/governance`, `/llm_studio`.
   - Streaming-Chat via Fetch/SSE, stabile Timeline-IDs und Satz-für-Satz-Streaming-TTS (`PhoenixStreamTTS`).
2. **Flask API Core & Security Middleware (`app.py` + `modules/*/api.py`):**
   - Localhost-Security-Guard (DNS-Rebinding `Host`-Prüfung, `Origin`/`Sec-Fetch-Site` CSRF-Schutz, Security-Header).
   - Dynamische Persona- & Onboarding-Injektion aus `data/persona/` (`IDENTITY.md`, `SOUL.md`, `USER.md`, optional `BOOTSTRAP.md`).
3. **Native Vulkan LLM Engine (`modules/llm/native_engine.py`):**
   - Steuert `llama-server.exe` (`llama.cpp b13024`) auf Port `8088` mit Vulkan GPU Offloading, `-c 16384`, KV-Cache Quantisierung (`q8_0`/`q4_0`), automatischer GGUF-MTP-Erkennung und MoE-Caching (`-cmoe`).
   - Normalisiert `system`-Nachrichten für strikte Jinja-Templates (`Qwen3.5` / `Qwen4`) und liefert Live-Telemetrie aus `logs/llama_server.log`.
4. **Tooling, Plugin-Registry & Sub-Agenten (`modules/llm/tool_calling.py`, `modules/agent/subagent_runner.py`):**
   - 23+ Core-Tools plus dynamische `@phoenix_tool` Plugins (`modules/*/tools.py`).
   - Isolierte Sub-Agenten (`researcher`, `coder`, `reviewer`) mit gefilterten Tool-Allowlists und Governance-Attribution.
5. **Persistenz (`data/phoenix.db`, `Chats/main_chat.json`, `data/persona/`):**
   - Zentrale SQLite-Datenbank `data/phoenix.db` (WAL-Modus, `busy_timeout`) für `memory_items`, `decisions`, `programming_knowledge`, `jobs`, `rules`, `projects`.
   - Klartext-Persona-Dateien in `data/persona/` und Chat-Verlauf in `Chats/main_chat.json`.
6. **Hardware- & Media-Services (`modules/stats/`, `modules/media/`):**
   - Direkte AMD-GPU-Auslesung (°C & GFX %) über `atiadlxx.dll` (ADL2).
   - 0-MB-VRAM Audio-TTS (`edge-tts` + Windows SAPI Fallback).
7. **Externe Integrationen (`phoenix_mcp_server.py`, `phoenix_control.py`):**
   - Zero-Dependency MCP-Server für IDE-Agents (`phoenix_status`, `phoenix_chat`, `phoenix_teach_memory`, `phoenix_search_memory`, `phoenix_run_subagent`, `phoenix_save_training_example`).

---

## 2) Safe-Apply & Tool-Execution Loop

```mermaid
graph TD
    A[User Prompt / MCP] --> B[Localhost Security Guard]
    B --> C[Persona & Memory Injection]
    C --> D[Native llama-server Vulkan]
    D -->|Tool Call| E[Allowlist & Policy Check]
    E -->|OK| F[Tool / Sandbox / Sub-Agent]
    F --> G[Governance Audit Log]
    G --> D
    D -->|Final Answer| H[Stream + Satz-für-Satz TTS]
```
