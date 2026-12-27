# Phoenix Architecture

Overview of the core data, inference, studio, memory, and security flows of the Phoenix AI system (`v0.10.1-alpha`).

---

## 1) End-to-End System Flow

1. **UI Layer (`templates/*`, `static/*`, `locales/*`):**
   - `/` Classic Dashboard (`index.html`), `/gamedev` Phoenix Game Studio (`gamedev.html`), `/hud` Phoenix Core HUD (`hud.html`), `/brain` Memory Brain Graph (`brain.html`), `/governance`, `/llm_studio`.
   - Streaming chat via Fetch/SSE, live context bar, sentence-by-sentence streaming TTS (`PhoenixStreamTTS`), DE/EN localization (`modules/core/i18n.py`), and installable Mobile PWA (`/manifest.json`, `/sw.js`).
2. **Modular Flask API Core & Security Middleware (`app.py` + `modules/*/api.py`):**
   - Slimmed `app.py` (~1,000 lines, ~1.6 s cold boot) delegating routes to dedicated API modules (`chat`, `memory`, `persona`, `llm`, `gamedev`, `coder`, `remote`, `filescanner`, `system_health`, `core/pages`).
   - Security Guard enforcing DNS-rebinding protection (`Host` check allowing localhost, private LAN, and Tailscale `100.64.0.0/10` / `*.ts.net`), CSRF protection (`Origin` / `Sec-Fetch-Site`), and strict security headers.
   - Dynamic persona & onboarding injection from `data/persona/` (`IDENTITY.md`, `SOUL.md`, `USER.md`, optional `BOOTSTRAP.md`).
3. **Native Vulkan LLM Engine & Universal Config (`modules/llm/native_engine.py`, `data/llm_config.json`):**
   - Orchestrates `llama-server` on port `8088` with Vulkan GPU offloading, static MoE partial offload (`-ncmoe`), Engram CPU offload, KV-cache quantization (`q8_0`/`q4_0`), automatic GGUF MTP detection, and automatic `--mmproj` vision projector attachment.
   - Auto-classifies any GGUF into 5 universal categories (`dense_small`, `dense_medium`, `dense_large`, `moe_medium`, `moe_large`) + optional `model_overrides`, editable via the Desktop Control Center (`phoenix_control.py`) or LLM Studio.
4. **Memory Brain 2.0 (`modules/memory/`):**
   - Local zero-dependency CPU semantic & fuzzy search (`semantic_search.py`), timestamp-aware conflict resolution, silent auto-learning, dynamic context window scaling, and 1-click Memory Hygiene (`/api/memory/hygiene`).
5. **Phoenix Game Studio (`modules/gamedev/`):**
   - Autonomous 2D/3D web game-dev loop (HTML5 Canvas & Three.js) with headless Blender `.glb` + preview rendering (`blender_engine.py`), local Vulkan `sd-cli` texture/sprite + Vision self-check (`asset_engine.py`), modular `docs/` GDD planner, and bidirectional Knowledge Base integration.
6. **Tooling, Plugin Registry & Sub-Agents (`modules/llm/tool_calling.py`, `modules/agent/subagent_runner.py`):**
   - 23+ core tools plus opt-in `@phoenix_tool` plugins (`modules/*/tools.py`).
   - Isolated sub-agents (`researcher`, `coder`, `reviewer`) with scoped tool allowlists and governance attribution.
7. **Persistence (`data/phoenix.db`, `data/llm_config.json`, `data/ui_settings.json`, `Chats/main_chat.json`, `data/persona/`):**
   - Central SQLite database `data/phoenix.db` (WAL mode, `busy_timeout`) for `memory_items`, `decisions`, `programming_knowledge`, `jobs`, `rules`, and `projects`.
8. **Hardware, Media & External Integrations (`modules/stats/`, `modules/media/`, `phoenix_mcp_server.py`, `phoenix_control.py`):**
   - Direct AMD GPU telemetry (°C & GFX %) via `atiadlxx.dll` (ADL2) on Windows.
   - 0-MB-VRAM streaming TTS (`edge-tts` + Windows SAPI fallback).
   - Zero-dependency MCP server (`phoenix_mcp_server.py`) and cross-platform Desktop Control Center (`phoenix_control.py`).

---

## 2) Safe-Apply & Tool-Execution Loop

```mermaid
flowchart TD
    A["User Prompt / MCP"] --> B["Security Guard\n(Localhost & Tailscale)"]
    B --> C["Persona, i18n &\nSemantic Memory"]
    C --> D["Native llama-server\n(Vulkan)"]
    D -->|Tool Call| E["Allowlist &\nPolicy Check"]
    E -->|OK| F["Tool / Sandbox /\nBlender / Sub-Agent"]
    F --> G["Governance\nAudit Log"]
    G --> D
    D -->|Final Answer| H["Live Stream +\nStreaming TTS"]
```
