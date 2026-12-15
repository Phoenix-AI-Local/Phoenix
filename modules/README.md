# 🧰 Phoenix Modules Overview (v0.09-alpha)

Dieses Dokument beschreibt die Verantwortlichkeiten pro Modul des **Phoenix KI-Systems (v0.09-alpha)**.

---

## Modul-Architektur & Grundregeln

- `__init__.py`: Modul-Lifecycle (`start/stop/restart`, Status).
- `api.py`: Flask-Routen für ein Modul.
- `service.py`: Orchestrierung / Fachlogik.
- `repository.py`: Datenbankzugriffe mit WAL-Modus & Concurrency Timeout-Pool.

---

## Liste der 29 System-Module

| Modul | Hauptaufgabe |
|---|---|
| `agent/` | Agent-Orchestrator, Task-Planung & Intent-Klassifizierung. |
| `cache/` | Lokales Caching für häufige Abfragen & Zwischenergebnisse. |
| `chat/` | Chat-Endpunkte, Verlaufsspeicherung & Session-Verwaltung. |
| `coder/` | Sichere Proposal-Erstellung, Multi-Language Syntax-Check & Safe-Apply Loop. |
| `core/` | Zentrale Kern-Konfiguration, Event-Bus & Basis-Hilfsfunktionen. |
| `filescanner/` | Single-Pass Dateisystem-Scanner mit Fortschrittsbalken & ETA. |
| `gitops/` | Git-Aktionen (`status`, `diff`, `commit_all`, `stash_save`, `stash_pop`). |
| `insights/` | Analyse & Lern-Feedback. |
| `integrations/` | Externe Service-Schnittstellen. |
| `jobs/` | Job-Queue, Background Worker & Retry-Mechanismen. |
| `knowledge/` | Dokumentations-Bootstrap, Trust Engine & Subprozess Sandbox-Evaluierung. |
| `llm/` | Native Vulkan GPU Streaming Engine (`llama-server.exe` @ Port 8088). |
| `logger/` | Strukturiertes System- & Ereignis-Logging. |
| `media/` | Sprach-Ein-/Ausgabe (TTS/STT) & Medien-Verarbeitung. |
| `memory/` | 6-Layer Multi-Level Gedächtnisspeicher & Vektor-Kontext. |
| `notifications/` | System-Alert Dispatcher & UI-Toast Benachrichtigungen. |
| `observability/` | Performance Metrics & System-Monitoring. |
| `ollama/` | Optionale Ollama-Anbindung & Modell-Fallback. |
| `persona/` | OpenClaw-Style Persona-Engine, Onboarding & Identitäts-Injektion (`IDENTITY.md`, `SOUL.md`, `USER.md`). |
| `planner/` | Graph-basierte Ziel-Verfeinerung. |
| `projects/` | Projektprofile, Git- & Schedule-Kontext. |
| `remote/` | Fernzugriff & Remote-Steuerungs-Endpunkte. |
| `rules/` | Regelwerk & Auto-Healing Aktionen bei System-Engpässen. |
| `scheduler/` | Zeitgesteuerte Cron-Jobs & Auto-Maintenance Ausführung. |
| `secrets/` | Verschlüsselter Vault & Master-Key Rotation (`rotate_vault_key()`). |
| `stats/` | Systemressourcen-Überwachung (RAM/VRAM/CPU). |
| `storage/` | SQLite Storage, Maintenance (`VACUUM`) & Index-Sync. |
| `system_health/` | Gesundheitsprüfungen, Watchdogs & Diagnose-Checks. |
| `websearch/` | Live-Websuche & Quellen-Extraktion. |
