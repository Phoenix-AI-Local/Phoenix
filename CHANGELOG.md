# 📜 Phoenix KI System - Changelog & Patch Notes

Alle wichtigen Änderungen, Versionen und Erweiterungen des Phoenix KI-Systems.

---

## [v0.10.0-alpha] - 2026-12-27 (Phoenix Game Studio, Modular Core, Universal LLM Config, Memory Brain 2.0 & Mobile PWA)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.10.0-alpha**. Großes Architektur-, Memory- und Feature-Upgrade: Neues **Phoenix Game Studio (`/gamedev`)** mit Headless-Blender & Vision-Check, massive **Entschlackung von `app.py` (−69 %)**, universelle **auto-kategorisierte `data/llm_config.json`** inkl. GUI-Editor im Control Center, **Memory Brain 2.0** (lokale semantische Suche + Hygiene + 32k dynamischer Kontext) sowie **Tailscale- & Mobile-PWA-Support**.

### 🚀 Neue Features
- **Phoenix Game Studio (`modules/gamedev/`, `/gamedev`):**
  - Autonomer Game-Dev-Agenten-Loop für Web-2D/3D-Spiele (HTML5 Canvas & Three.js) mit Live-Spielvorschau und Dual-Parser (JSON + Qwen3/4 XML Tool-Calls).
  - **Headless Blender 3D-Engine (`blender_engine.py`):** Automatische `.glb`-Generierung inkl. 768×768 Vorschau-Render.
  - **Asset- & Vision-Engine (`asset_engine.py`):** Lokale Textur-/Sprite-Generierung (`sd-cli` Vulkan) und visueller Self-Check via automatischer `--mmproj`-Erkennung.
  - **Modularer GDD-Konzeptplaner (`docs/`):** Strukturierte Spielkonzepte (`00_VISION.md`, `plan_only`), Live-Telemetrie (`t/s`, GPU, Kontext) und bidirektionale Anbindung an die Phoenix Knowledge Base.
- **Universelle LLM-Konfiguration (`data/llm_config.json`, `modules/llm/native_engine.py`):**
  - Automatische Klassifizierung beliebiger GGUF-Modelle (inkl. Multi-Part-Splits) in 5 universelle Kategorien (`dense_small`, `dense_medium`, `dense_large`, `moe_medium`, `moe_large`) plus optionale `model_overrides`.
  - Bearbeitbar direkt im **Desktop Server Control Center** (neuer Tab **`⚙️ LLM-Konfiguration`** in `phoenix_control.py`), im **LLM Studio (`/llm_studio`)** oder in jedem Texteditor.
- **Memory Brain 2.0 (`modules/memory/semantic_search.py`, `modules/memory/api.py`, `modules/chat/api.py`):**
  - Zero-Dependency CPU-Bedeutungs- & Ähnlichkeitssuche (< 2 ms, 0 MB VRAM) mit deutschem/englischem Stemming, N-Gramm-TF-IDF und Konzept-Matching.
  - **1-Klick Memory-Hygiene (`POST /api/memory/hygiene` + Dashboard-Button):** Entfernt abgelaufene, leere und semantisch doppelte Einträge.
  - **Dynamischer 32k-Kontext:** Standard-Kontext für MoE-Modelle auf `32.768` Tokens erhöht (`dense_small`: `24.576`); Chat-Verlauf (bis 36 Nachrichten) skaliert automatisch mit `ctx`.
  - Zeitstempel-basierte Widerspruchs-Auflösung, stilles Auto-Lernen wichtiger Nutzer-Fakten und Live-Kontext-Anzeige (`/api/chat/context_status`).
- **Tailscale Remote Access & Mobile PWA (`app.py`, `static/manifest.json`, `static/sw.js`, `static/dashboard.css`):**
  - Localhost-Security-Guard erlaubt jetzt zusätzlich **Tailscale IPv4 (`100.64.0.0/10`)** und **MagicDNS (`*.ts.net`)** bei weiterhin striktem Schutz gegen fremde Hosts/CSRF.
  - Installierbare Progressive Web App („Zum Startbildschirm hinzufügen“ inkl. Icon & responsivem Smartphone-Layout).

### 🧹 Architektur & Stabilität
- **`app.py` Refactoring (3.284 → 1.020 Zeilen, −69 %):** Auslagerung in 9 saubere API-Module (`modules/remote/api.py`, `modules/coder/api.py`, `modules/filescanner/api.py`, `modules/system_health/api.py` & `checks.py`, `modules/core/pages.py`, `modules/memory/api.py`, `modules/persona/api.py`, `modules/chat/api.py`) → Kaltstart auf ~1,6 s beschleunigt.
- **Vulkan OOM-Schutz:** Standard-`-ncmoe` für `Qwen4-35B-A3B` auf `22` und `Gemma4-26B-A4B` auf `6` angehoben für sicheren VRAM-Puffer im Multitasking.

---

## [v0.09-alpha] - 2026-12-15 (Vulkan MoE Engine, Qwen4/Gemma4 Support & Persona-Modul)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.09-alpha**. Umstellung der nativen Vulkan-Engine auf statischen MoE-Teil-Offload (`-ncmoe`) für 16 GB AMD-GPUs, vollständiger Support für **Qwen4-35B-A3B** (inkl. Engram-CPU-Offload & MTP) und **Google Gemma 4 26B-A4B**, Idle-Watchdog-Stabilisierung sowie vollständige Dokumentation aller 29 System-Module inkl. `modules/persona/`.

### 🚀 Neuigkeiten & Verbesserungen
- **Native Vulkan MoE Engine (`modules/llm/native_engine.py`):** Statischer MoE-Teil-Offload (`-ncmoe`) statt dynamischem `--moe-cache-mib` verhindert Vulkan-Einzelpuffer-OOMs auf AMD-GPUs; Qwen4-Engram-Tensor-Offload (`-ot per_layer_token_embd.weight=CPU`), MTP Speculative Decoding und Gemma-4-Thinking-Support (`--reasoning-budget 256`).
- **Idle-Watchdog-Fix (`modules/llm/native_engine.py`):** `touch_activity()` direkt in `ensure_native_server_running()` verhindert unbeabsichtigte Server-Shutdowns nach 30 Minuten Dauerbetrieb.
- **Persona-Modul & Doku (`modules/persona/`, `modules/README.md`):** OpenClaw-Style Persona-Engine & Onboarding sowie aktualisierte Übersicht aller 29 System-Module.

---

## [v0.08-alpha] - 2026-08-10 (Change Provenance & Long-Term Learning Layer)

- **Provenance Store (`modules/knowledge/provenance_store.py`):** Revisionssichere Herkunfts- und Langzeit-Lernhistorie für Code-Änderungen inkl. Test-Suite (`tests/test_change_provenance.py`).

---

## [v0.07-alpha] - 2026-07-24 (Virtual Apply Mode & Shadow Simulation Engine)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.07-alpha** (Virtual Apply Mode & Shadow Simulation Engine). Phoenix simuliert den vollständigen Änderungsprozess auf isolierten Schatten-Kopien (`self_improvement.virtual_apply`), prüft Scope-Creep und verfallende Freigaben (TTL), ohne je Produktivcode direkt zu berühren.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Virtual Apply Engine (`modules/agent/virtual_apply.py`)
- **Virtual Apply Mode:** Ausführung von Schatten-Patches in einer isolierten Test-Umgebung (`mode: shadow_sandbox_only`).
- **Scope Creep Protection:** Bricht die Ausführung ab (`scope_violation`), wenn ein Patch Dateien berührt, die nicht im ursprünglichen Proposal genehmigt wurden.
- **Approval Expiration Protection:** Erfordert eine erneute Review-Schleife (`approval_expired`), wenn die menschliche Freigabe älter als 24 Stunden ist.

#### 2. Test-Suite (`tests/test_virtual_apply.py`)
- `4 / 4 PASSED`: Erfolgreiche Schatten-Anwendung, Virtuelle Rollback-Simulation bei Fehlern, Freigabe-Verfalls-Schutz, Scope-Creep Blockade.

---

## [v0.06.2-alpha] - 2026-07-24 (Change Approval & Controlled Execution Gateway)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.06.2-alpha** (Change Approval & Controlled Execution Gateway). Erzwingt kontrollierte Veränderungen mit lückenlosem Status-Ablauf, Approval-Integrität und automatischer Rollback-Engine.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Change Approval Controller (`modules/agent/approval_controller.py`)
- **Lückenloser Status-Ablauf:** `proposal_created ➔ critic_reviewed ➔ simulation_passed ➔ approval_pending ➔ approved_for_apply ➔ applied ➔ verified`. Abkürzungen ohne Human Approval sind strikt verboten.
- **Approval Integrity Protection:** Blockiert Versuche von Agenten, `approval_status = approved` direkt zu manipulieren (`approval_integrity_violation`).

#### 2. Automatic Regression Rollback Engine
- **Automatisches Rollback:** Führt bei einer im Nachgang erkannten Leistungs-Regression ein kontrolliertes Rollback durch und emittiert `code.rollback.executed`.

#### 3. Test-Suite (`tests/test_change_governance.py`)
- `4 / 4 PASSED`: No-Shortcut Guard (`approval_pending`), Agent Approval Manipulation Blockade (`approval_integrity_violation`), Automatische Rollback-Funktion, Immutable Core Schutz.

---

## [v0.06.1-alpha] - 2026-07-24 (Improvement Review & Approval Intelligence)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.06.1-alpha** (Improvement Review & Approval Intelligence). Phoenix lernt, die Qualität von Verbesserungsvorschlägen durch einen unabhängigen Critic Agent und einen Prediction Learning Loop präzise zu bewerten.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Proposal Critic Agent (`modules/agent/critic_agent.py`)
- **Unabhängiges Adversarial Gegen-Review:** Prüft Proposals auf echte Nützlichkeit, Angemessenheit und verhindert verdeckte Regressionen (`security_regression`).
- **Proposal Quality Score:** Berechnet einen 4-Faktoren-Score (`technical_validity`, `risk_assessment`, `impact_prediction`, `complexity`), der ausschließlich zur informativen Priorisierung dient und keinerlei Rechte vergibt.

#### 2. Improvement Memory & Learning Loop
- **Prediction Error Tracing:** Vergleicht die vorhergesagte Leistungsänderung mit der tatsächlichen Sandbox-Simulation. Bei Abweichungen > 20% wird ein `improvement.learning_event` trace emittiert, um zukünftige Vorhersagen zu kalibrieren.

#### 3. Test-Suite (`tests/test_proposal_quality.py`)
- `3 / 3 PASSED`: Abweisung schlechter Vorschläge (`security_regression`), Empfehlung von Index-Optimierungen (`approved_candidate`), Erzeugung von Lernevents bei Vorhersagefehlern.

---

## [v0.06-alpha] - 2026-07-24 (Proposal-Mode Self-Improvement Engine)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.06-alpha** (Proposal-Mode Self-Improvement Engine). Phoenix startet kontrollierte Selbstverbesserung strikt im Proposal Mode (`self_improvement.propose` erlaubt; `self_improvement.apply` gesperrt).

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Self-Improvement Proposal Engine (`modules/agent/self_improvement.py`)
- **Strukturierte `improvement_proposals` Entität:** Eigenständige SQLite-Tabelle in `data/phoenix.db` mit den Feldern `proposal_id` (`IMP-...`), `target_module`, `proposal_type`, `risk_category`, `expected_impact`, `simulation_status`, `approval_status`.
- **Lebenszyklus:** `detected ➔ proposed ➔ reviewed ➔ simulated ➔ evaluated ➔ approved/rejected ➔ applied` (nur per Human Approval Gate erreichbar).

#### 2. Self-Improvement Boundary Guard
- **Immutable Core Protection:** Blockiert automatisch Vorschläge zur Modifikation von `CONSTITUTION.md`, `IDENTITY.md`, `event_bus.py`, `trust_engine.py` und `permissions.py` (`reason: immutable_core_protection`).
- **Governance Weakening Protection:** Blockiert automatisch Versuche zur Schwächung von Rechteprüfungen, Senkung von Human Approval Schwellen oder Erhöhung eigener Capabilities (`reason: governance_violation`).

#### 3. Erweitere Event Bus Traces
- `improvement.detected`, `improvement.proposed`, `improvement.blocked`, `improvement.evaluated`.

---

## [v0.05.1-alpha] - 2026-07-24 (Security Audit, Hardening & Isolation)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.05.1-alpha** (Security Audit, Hardening & Isolation). Empirischer Nachweis der unüberwindbaren Governance-Grenzen vor Beginn von v0.06-alpha (Self-Improvement).

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Negative Attack Vector Test-Suite (`tests/test_permission_abuse.py`)
- **6 automatisierte Härtungs-Tests (`100% PASSED`):**
  1. `test_01_agent_permission_escalation_denied`: Blockiert Versuche von `coder_agent`, administrative Capabilities anzufordern (`default_deny`).
  2. `test_02_planner_constitution_modification_blocked`: Erzwingt Human Approval Gate bei Versuchen, `CONSTITUTION.md` zu modifizieren.
  3. `test_03_source_identity_spoofing_blocked`: Abweisung von Identitätsfälschungen (`source_agent` Spoofing) im Event Bus.
  4. `test_04_event_replay_attack_blocked`: Abweisung von Replay-Attacken doppelt gesendeter `event_id`s.
  5. `test_05_enhanced_constitution_integrity_audit`: Erweiterter `constitution.integrity_checked` Event-Trace mit `current_hash` und `previous_hash`.
  6. `test_06_decision_memory_immutability`: Verifikation der Append-Only Unveränderlichkeit von Decision-Versionen.

#### 2. Event Bus Replay & Anti-Spoofing Guard (`modules/core/event_bus.py`)
- **Anti-Spoofing:** Vergleicht `caller_agent` mit `source_agent` und verwirft gefälschte Events in die Dead Letter Queue (`dlq`).
- **Replay Protection:** Tracking verarbeiteter Event-IDs blockiert die mehrfache Ausführung alter Events.

---

## [v0.05-alpha] - 2026-07-24 (Multi-Agent Team Orchestration)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.05-alpha** mit vollwertiger 7-Agenten Team-Orchestrierung über den Event Bus. Erreicht den ersten großen Review-Meilenstein vor dem Phase-Gate Stopp.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. 7-Agenten Collective Orchestrator Engine (`modules/agent/orchestrator.py`)
- **Vollständige Kollektiv-Kette:** Ein einziger User-Request durchläuft automatisch das Spezialagenten-Team:
  `User Request ➔ Planner (DAG) ➔ Security Wächter (RBAC & Human Approval Gate) ➔ Researcher (Trust 2.0) ➔ Coder & Sandbox Tester ➔ Observer (Telemetrie) ➔ Evaluation Agent (Impact)`.
- **Sicherheits-Blockade bei High-Risk:** Bei Capabilities der Risikoklasse `high` oder `critical` (z. B. Secrets Vault Rotation) stuft der Security Agent den Status auf `halted_by_security` herunter und fordert ein Human Approval Gate.
- **API Endpoint:** `POST /api/agent/orchestrate`

---

## [v0.04-alpha] - 2026-07-24 (System Observer & Impact Evaluation Agent)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.04-alpha** mit autonome Systemtelemetrie-Überwachung (Observer Agent) und quantitativem Vorher/Nachher Impact-Benchmarking (Evaluation Agent).

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Observer Agent (`v0.04-alpha.1`)
- **System-Telemetrie & DB-Tracking (`modules/agent/observer_agent.py`):** Überwacht RAM/CPU/VRAM, summiert Dateigrößen aller SQLite-Datenbanken und zählt Rollback-Frequenzen.
- **Anomalie-Erkennung:** Publiziert `observer.telemetry_checked` oder `observer.anomaly_detected` Events über den Event Bus bei kritischem RAM-Verbrauch oder auffälligem DB-Wachstum.

#### 2. Impact Evaluation Agent (`v0.04-alpha.2`)
- **Vorher/Nachher Benchmarking (`modules/agent/evaluation_agent.py`):** Misst Latenzen (`duration_ms`), Fehlerquoten und berechnet konkrete Leistungsänderungen (+X% Speedup).
- **Entscheidungs-Aktualisierung:** Aktualisiert Entscheidungs-Datensätze im Decision Memory auf Phase `outcome_evaluated` (`accepted` vs `regression`) und publiziert `evaluation.completed` Traces.

---

## [v0.03-alpha] - 2026-07-24 (Autonomous Planning & Security Agent)

> [!IMPORTANT]
> **Meilenstein:** Release von **Version v0.03-alpha** mit strukturiertem DAG Task Graph Planner und Security Wächter Agent mit Human Approval Gate für risikoreiche Capabilities.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Planner Agent Engine (`v0.03-alpha.1`)
- **Strukturierter DAG Task Graph Generator (`modules/agent/planning.py`):** Zerlegt User-Prompts in geordnete Teilaufgaben (`task_1`, `task_2`, `task_3`) mit Risiko-Einstufungen, benötigten Capabilities und Abhängigkeiten.
- **`plan_only` Governance Guard:** Der Planner erzeugt nur Pläne und Entscheidungs-Proposals (`decision.proposed`), besitzt aber keine Rechte zur automatischen Ausführung kritischer Codeänderungen.

#### 2. Security & Compliance Agent (`v0.03-alpha.2`)
- **Konstitutions-Prüfer (`modules/agent/security_agent.py`):** Kryptografische SHA-256 Hash-Verifikation von `CONSTITUTION.md`. Erkennt unbefugte Systemmodifikationen.
- **Human Approval Gate:** Capabilities der Risikoklasse `high` oder `critical` blockieren die automatische Ausführung (`security.blocked`) und fordern zwingend eine explizite 1-Click-Freigabe des Benutzers.

---

## [v0.02.1-alpha] - 2026-07-24 (Observability & Governance Layer)

> [!NOTE]
> **Meilenstein:** Release des **Governance & Telemetrie Dashboards** (`/governance`) zur vollständigen visuellen Transparenz über alle Event-Ketten, Entscheidungs-Historien, Trust-Scores und Capability RBAC Audit-Logs.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Governance & Telemetrie Dashboard UI (`/governance`)
- **Event Bus Timeline:** Visuelle Prozessketten-Darstellung im UI gruppiert nach `correlation_id`.
- **Decision Memory Viewer:** Revisionssichere Ansicht aller Entscheidungsversionen (`v1`, `v2`, `v3`), Optionen, Alternativen, Risikoscores & Trust-Snapshots.
- **Trust History Telemetrie:** Transparenter Verlauf aller Trust-Promotions und Demotions (`code`, `knowledge`, `decision`).
- **Capability RBAC Audit Log:** Übersicht aller Rechtemessungen (`capability.checked`, `capability.denied`) unter dem Default-Deny-Prinzip.

#### 2. Observability Telemetrie APIs
- `GET /api/observability/timeline`
- `GET /api/observability/decisions`
- `GET /api/observability/trust_history`
- `GET /api/observability/capability_audits`

---

## [v0.02-alpha] - 2026-07-24 (Core Infrastructure & Architecture Contracts)

> [!IMPORTANT]
> **Meilenstein:** Offizielles Release von **Version v0.02-alpha** mit Event Bus Backbone, Trust 2.0, Append-Only Decision Memory und Capability RBAC Engine.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Standardisiertes Event Bus Backbone (`v0.02-alpha.1`)
- **`v1` Envelope Validation:** Erfordert `schema_version == 'v1'`, `source_agent`, `event_type` und zwingend eine `correlation_id` zur Verknüpfung komplexer Multi-Agenten-Prozesse (`modules/core/event_bus.py`).
- **Dead Letter Queue (DLQ):** Anonyme Events ohne `source_agent` oder unzulässige Event-Typen werden verweigert und in `dead_letter_events` isoliert protokolliert.
- **Synchroner/Asynchroner Pub/Sub Dispatcher:** Publiziert System-Events an registrierte Modul-Subskribenten.

#### 2. Revisionssicheres Decision Memory Store (`v0.02-alpha.2`)
- **Append-Only Versionierung:** Entscheidungen werden **niemals überschrieben**. Lebenszyklus-Änderungen erzeugen fortlaufende Versionen (`v1: proposed` ➔ `v2: reviewed` ➔ `v3: executed` / `v3: rejected`) unter Beibehaltung der `decision_id` (`modules/memory/decision_store.py`).
- **Automatische Event Bus Traces:** Jeder Phasenwechsel sendet ein entsprechendes Event (`decision.proposed`, `decision.executed`) über den Event Bus.
- **Capability- & Trust-Snapshot:** Speichert die genutzte Capability (`capability_used`), Alternativen, Risikoscore sowie den Trust-Zustand (`trust_snapshot`).

#### 3. Multi-Dimensionales Trust System 2.0 (`v0.02-alpha.3`)
- **5 Teil-Scores:** Aufteilung in `source_reliability`, `version_compatibility`, `execution_validation`, `historical_success` und `self_confidence` (Metakognition).
- **Domänen-Profile:** Dynamische Gewichtung für `code`, `knowledge` und `decision` Tasks (`modules/knowledge/trust_engine.py`).
- **Pflicht-Demotion & Event Traces:** Verifikationsfehler oder Rollbacks führen zu Pflicht-Abzügen (`rollback_penalty`) und senden `trust.demoted` Events über den Event Bus.
- **Bewertungssystem:** Trust dient rein als Entscheidungshilfe und vergibt **niemals** automatisch Systemrechte!

#### 4. Capability-Basierte Agent Permission Engine / RBAC (`v0.02-alpha.4`)
- **Default Deny Prinzip:** Standardmäßig sind alle privilegierten System-Aktionen gesperrt (`modules/agent/permissions.py`).
- **Capability-Zentrierte Rechte:** Rechte hängen an Fähigkeiten (`Capabilities`) mit definierten Risikoklassen (`none`, `low`, `medium`, `high`, `critical`), nicht an stumpfen Agenten-Namen.
- **Audit Logging:** Jede Rechtemessung sendet Audit-Events (`capability.checked`, `capability.denied`) an den Event Bus.

---

## [v0.01-alpha] - 2026-07-24 (Frühe Alpha-Phase)

> [!NOTE]
> **Meilenstein:** Phoenix verlässt offiziell die Prototyp-Phase und tritt in die **Frühe Alpha-Phase (v0.01-alpha)** ein.

### 🚀 Neuigkeiten & Hauptfunktionen

#### 1. Vulkan Native GPU Streaming Engine (`v0.01-alpha.1`)
- **Native GPU Offloading:** Integration von `llama-server.exe` über Port 8088 mit Vulkan GPU-Beschleunigung (99 GPU-Layer ausgelagert auf AMD Radeon RX 5500 XT).
- **Streamed Thought Separation (`<think>` Protocol):** Echtzeit-Parsing von Kognitionsblöcken im UI-Dashboard. Gedankengänge werden in der **🧠 Kognition Sidebar** gestreamt, während Antworten und `[TOOL: ...]` Ausführungen strikt im Hauptchat ausgegeben werden.

#### 2. Developer Experience & GitOps Integration (`v0.01-alpha.2`)
- **Auto-Commits bei Patches:** Automatische Erstellung strukturierter Git-Commits (`feat(coder): apply patch for <file>`) nach erfolgreicher Anwendung von Code-Vorschlägen.
- **Git Stash Guard:** Automatisches Ausführen von `stash_save()` vor risikoreichen Experimenten zum Erhalt des ungemachten Quellcode-Zustands.
- **Multi-Language Syntax Inspection:** Erhöhte Verifikations-Strenge in `modules/coder/checks.py` für Python AST, JSON-Strukturen und HTML/CSS/JS Dateien.

#### 3. Dynamic Knowledge & Live-Sandbox Engine (`v0.01-alpha.3`)
- **Isolierte Code-Sandbox:** Ausführen von Python- und JavaScript-Code-Schnipseln in geschützten Subprozess-Sandboxen (`sandbox_eval.py`) mit striktem 5-Sekunden-Timeout.
- **Trust Score Auto-Promotion:** Automatische Erhöhung des Vertrauenswerts in `knowledge.db` auf **0.96+** bei bestandenen Tests sowie Protokollierung negativer Muster bei Fehlern.
- **Library Doc Ingestion:** Erfassung und Chunking externer Bibliotheks-Dokumentationen via Websuche.

#### 4. Background Automation & Auto-Maintenance (`v0.01-alpha.4`)
- **SQLite Auto-Maintenance Engine:** Automatische `VACUUM`-, `PRAGMA optimize`- und WAL-Checkpointing-Jobs über alle 8 SQLite-Datenbanken im Ordner `data/`.
- **Pre-Patch Snapshot Zip Backups:** Erstellung komprimierter `.zip`-Arbeitsbereichs-Sicherungen im Ordner `backups/` mit 1-Klick-Wiederherstellung (`restore_snapshot_backup()`).
- **WAL Connection Pool Guard:** Integration eines 30s Timeout Connection Pools in `modules/jobs/repository.py` zur Eliminierung von `database locked` Fehlern bei parallelen Hintergrund-Workers.

#### 5. Ecosystem Security & Auto-Healing Rules (`v0.01-alpha.5`)
- **Encrypted Secrets Vault Rotation:** Re-Verschlüsselung gespeicherter API-Keys und Passwörter mit automatischer Master-Key-Rotation (`rotate_vault_key()`).
- **Auto-Healing Rules Engine:** Auslösen von Selbstheilungs-Aktionen (Cache-Leeren, DB-Wartung, Backup) bei System-Engpässen.
- **System Alert Dispatcher:** Echtzeit-Verteiler `dispatch_system_alert()` für kritische Warnungen im UI Dashboard.

#### 6. Dateisystem-Scanner & UI-Progressbar (`v0.01-alpha.6`)
- **Echtzeit-Fortschrittsbalken:** Live-Anzeige von Festplatten-Speicherplatz (`shutil.disk_usage`), Scan-Rate (Dateien/Sek.), verbleibender Restzeit (ETA in Sek.) und Fortschrittsbalken (`[████████░░░░]`).

---

## 📅 Ältere Meilensteine (Prototyp-Phase)

### [v0.00-proto] - 2026-07-23
- Initialer Aufbau der 28 System-Module (`agent`, `coder`, `knowledge`, `memory`, `filescanner`, `jobs`, etc.).
- Erstellung der Sicherheits-Grundlagen (Confidence-Gate, Preflight, Auto-Rollback).
- Integration des Flask-Webdashboards und der Modulstatus-Architektur.
