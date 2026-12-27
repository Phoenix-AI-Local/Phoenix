# Phoenix Modules Overview (v0.10.1-alpha)

This document describes the responsibilities of each module in the **Phoenix AI System (`v0.10.1-alpha`)**.

---

## Module Architecture & Conventions

- `__init__.py`: Module lifecycle (`start/stop/restart`, status).
- `api.py`: Flask routes for a module.
- `service.py`: Orchestration and domain logic.
- `repository.py`: Database access with SQLite WAL mode and concurrency timeout pool.

---

## System Modules (29)

| Module | Primary Responsibility |
|---|---|
| `agent/` | Agent orchestrator, task planning, sub-agent runner, RBAC permissions, and self-improvement guards. |
| `cache/` | Local caching for frequent queries and intermediate results. |
| `chat/` | Main chat endpoints, streaming SSE loop, dynamic context scaling, and session storage. |
| `coder/` | Safe proposal generation, multi-language syntax checks, and Safe-Apply patch loop. |
| `core/` | Core configuration, Event Bus, Capability Registry, UI page routes, and DE/EN `i18n`. |
| `filescanner/` | Single-pass filesystem scanner with live progress and ETA. |
| `gamedev/` | Phoenix Game Studio: Web 2D/3D agent loop, headless Blender `.glb` engine, `sd-cli` textures, Vision self-check, and GDD planner. |
| `gitops/` | Git operations (`status`, `diff`, `commit_all`, `stash_save`, `stash_pop`). |
| `insights/` | Analysis and long-term learning feedback. |
| `integrations/` | External service webhooks and health probes. |
| `jobs/` | Job queue, background workers, and retry handling. |
| `knowledge/` | Documentation bootstrap, Trust Engine, provenance store, and subprocess sandbox evaluation. |
| `llm/` | Native Vulkan GPU streaming engine (`llama-server` @ Port 8088), universal `llm_config.json`, tool calling, and `--mmproj` vision. |
| `logger/` | Structured system and event logging. |
| `media/` | Streaming TTS/STT audio pipeline (0 MB VRAM). |
| `memory/` | Multi-layer Memory Brain, SQLite persistence, local semantic search (`semantic_search.py`), and Memory Hygiene. |
| `notifications/` | System alert dispatcher and UI toast notifications. |
| `observability/` | Performance metrics and system monitoring. |
| `persona/` | OpenClaw-style Persona engine, onboarding (`BOOTSTRAP.md`), and identity injection (`IDENTITY.md`, `SOUL.md`, `USER.md`). |
| `planner/` | Graph-based goal refinement. |
| `projects/` | Project profiles, Git, and schedule context. |
| `remote/` | Remote access and host management endpoints. |
| `rules/` | Rule engine and auto-healing actions for system bottlenecks. |
| `scheduler/` | Scheduled cron jobs and auto-maintenance execution. |
| `secrets/` | Encrypted Secrets Vault and master-key rotation (`rotate_vault_key()`). |
| `stats/` | System resource telemetry (CPU, RAM, AMD GPU via ADL2). |
| `storage/` | SQLite storage layer, maintenance (`VACUUM`), and index sync. |
| `system_health/` | Health checks, watchdogs, and diagnostic probes. |
| `websearch/` | Live web search and source extraction. |
