# Phoenix Master Roadmap (v0.01-alpha -> v0.12-alpha+)

> **Aktueller System-Status:** **Alpha-Phase (`v0.09-alpha`)**  
> **Fokus:** Kontrollierte Autonomie, Vulkan MoE Performance, Cross-Platform-Reife (Windows & Linux) & Sicherheits-Guards.  
> **Repository:** [Phoenix-AI-Local/Phoenix](https://github.com/Phoenix-AI-Local/Phoenix)

---

## Abgeschlossene Phasen (Prototyp -> Alpha Transit)

### Phase 1: GitOps Integration & Safe Auto-Commits (`v0.01-alpha.1`)
- [x] Auto-Git-Commit Generator nach Coder-Patches (`feat(coder): apply patch for ...`)
- [x] Pre-Patch Git Stash Guard (`stash_save()`)
- [x] Multi-Sprachen Syntax-Inspektion (Python AST, JSON, HTML, CSS, JS)

### Phase 2: Dynamic Knowledge & Subprocess Sandbox (`v0.01-alpha.2`)
- [x] Isolierte Subprozess Code-Sandbox mit 5s Timeout (`sandbox_eval.py`)
- [x] Automatische Trust-Score Erhöhung (**0.96+**) bei verifiziertem Code
- [x] Dynamischer Bibliothek-Dokumentations Scraper

### Phase 3: Background Automation & Auto-Maintenance (`v0.01-alpha.3`)
- [x] SQLite `VACUUM` & `PRAGMA optimize` Auto-Maintenance für alle 8 DBs
- [x] Pre-Patch Snapshot Backup `.zip` Archivierung in `backups/` mit 1-Klick Restore
- [x] Concurrency Protection mit 30s Timeout Connection Pool in `modules/jobs/repository.py`

### Phase 4: Ecosystem Security & Auto-Healing Rules (`v0.01-alpha.4`)
- [x] Encrypted Secrets Vault Master-Key Rotation (`rotate_vault_key()`)
- [x] Auto-Healing Rules Engine für automatische System-Pflege bei Engpässen
- [x] System Alert Dispatcher (`dispatch_system_alert()`) für Echtzeit-UI-Warnungen

---

## Alpha Roadmap (v0.02-alpha bis v0.09-alpha – Abgeschlossen)

> **Leitsatz:** *"Phoenix soll nicht primär mehr machen, sondern bessere Entscheidungen treffen und jede Entscheidung nachvollziehbar erklären."*

### Phase 5: Event Bus Core, Trust 2.0, RBAC & Decision Memory (`v0.02-alpha`)
- [x] **Event Bus Backbone (`modules/core/event_bus.py`):** Entkoppelte v1 Envelope Kommunikation mit Dead Letter Queue & `correlation_id`.
- [x] **Multi-Dimensionales Trust-System (Trust 2.0):** Aufteilung in `source_reliability`, `version_compatibility`, `execution_validation`, `historical_success` & Metakognition (`self_confidence`).
- [x] **Agent Permission Engine (RBAC):** Strikte Capability-basierte Rollenrechte mit `Default Deny` Prinzip (`modules/agent/permissions.py`).
- [x] **Decision Memory (`Decisions` Layer):** Revisionssicheres, Append-Only Entscheidungs-Log (`modules/memory/decision_store.py`).
- [x] **Strukturierte Audit-Traces:** Verknüpfung von Event Bus, Decision Memory und Capability RBAC.

### Phase 6: Observability & Governance Layer (`v0.02.1-alpha`)
- [x] **Event Timeline UI & API:** Visuelle Darstellung der Event-Prozessketten nach `correlation_id` im `/governance` Dashboard.
- [x] **Decision Viewer UI & API:** Revisionssichere Ansicht von Entscheidungsversionen (`v1`, `v2`, `v3`), Optionen, Alternativen, Risiko, Trust Snapshot & Outcomes.
- [x] **Trust History Telemetrie:** Nachvollziehbarer Verlauf aller Trust-Promotions und Demotions über die Zeit.
- [x] **Capability Audit Telemetrie:** Transparente Ansicht aller Rechteprüfungen (`capability.checked`, `capability.denied`).

### Phase 7: Autonomous Planning & Security Agent (`v0.03-alpha`)
- [x] **Planner Agent Engine (`modules/agent/planning.py`):** Erzwungene Aufgabenzerlegung (DAG Task Graph) mit `plan_only` Governance Guard.
- [x] **Security & Compliance Agent (`modules/agent/security_agent.py`):** Kryptografischer `CONSTITUTION.md` SHA-256 Hash-Check & Human Approval Gate für `high` und `critical` Risk Capabilities.

### Phase 8: System Observer & Impact Evaluation (`v0.04-alpha`)
- [x] **Observer Agent (`modules/agent/observer_agent.py`):** Telemetrie-Überwachung von RAM/CPU/VRAM, DB-Größenwachstum, Rollback-Frequenzen & Anomaly-Events.
- [x] **Evaluation Agent (`modules/agent/evaluation_agent.py`):** Vorher/Nachher Benchmarking (Latenz-Delta, Speedup-Prozentsatz, Regression-Erkennung & Outcome-Aktualisierung im Decision Memory).

### Phase 9: Multi-Agent Kollektiv-Orchestrierung (`v0.05-alpha`)
- [x] **7-Agenten Team Orchestration (`modules/agent/orchestrator.py`):** Zielgerichtete Zusammenarbeit von Planner, Researcher, Coder, Tester, Security, Observer und Evaluator über den Event Bus.

---

## Zwischenrelease: Version `v0.05.1-alpha` – Security Audit, Hardening & Isolation (Abgeschlossen)

> [!IMPORTANT]
> **Ergebnis des Phase-Gate Reviews (v0.05-alpha): APPROVED FOR PHASE GATE REVIEW**  
> *Zentraler Architekturgrundsatz vor v0.06-alpha Self-Improvement:* **"Beweisen, dass Phoenix seine eigene Kontrolle nicht umgehen kann."**

### Phase 10: Security Audit & Attack Vector Hardening (`v0.05.1-alpha`)
- [x] **1. Agent Isolation & Permission Escalation Guard:** Nachweis, dass kein Agent eigene Rechte erhöhen oder Governance-Dateien modifizieren kann.
- [x] **2. Negative Attack Vector Test Suite:** 6 Härtungstests in `tests/test_permission_abuse.py` (`100% PASSED`).
- [x] **3. Event Bus Source Identity & Replay Guard:** Schutz vor Identitätsfälschung (`source_agent` Spoofing) und Event-Replay-Attacken (`nonce` / `timestamp` / `event_id` Validation).
- [x] **4. Enhanced Constitution Integrity Audit Log:** Strukturierter `constitution.integrity_checked` Event-Trace mit `current_hash`, `previous_hash`, `checked_by` und `integrity_result`.
- [x] **5. Decision Memory Immutability:** Strikter Zugriffsschutz über Service-Layer (`decision_writer_service`), der jeden direkten SQL-Schreibzugriff blockiert.

---

## Version `v0.06-alpha`: Proposal-Mode Self-Improvement Engine (Abgeschlossen)

> [!IMPORTANT]
> **Ergebnis des Security Hardening Reviews: SECURITY GATE PASSED!**  
> *Strikter Grundsatz für v0.06-alpha:* **"Proposal Mode" (`self_improvement.propose` erlaubt; `self_improvement.apply` gesperrt).**  
> Phoenix modifiziert sich niemals vollautomatisch selbst, sondern erzeugt Verbesserungsvorschläge, simuliert die Auswirkung und erzwingt das Human Approval Gate!

### Phase 11: Proposal-Mode Self-Improvement Engine (`v0.06-alpha`)
- [x] **1. Capability `self_improvement.propose`:** Registriert in `capability_registry.py`.
- [x] **2. Self-Improvement Proposal Engine (`modules/agent/self_improvement.py`):** Autonome Erkennung von Performance-Engpässen & Generierung strukturierter `improvement_proposals` Einträge im Decision Memory.
- [x] **3. Boundary Guard:** Automatischer Schutz vor Modifikation des Immutable Core (`immutable_core_protection`) & Schwächung von Governance-Regeln (`governance_violation`).
- [x] **4. Isolated Sandbox Simulation:** Testen des geglätteten Patches in isolierter Sandbox vor jeglichem Release.
- [x] **5. Human Approval Gate:** Pflicht-Freigabe durch den User vor jedem echten Git-Apply (`plan_only` / Proposal Mode Guard).

---

## Zwischenrelease: Version `v0.06.1-alpha` – Improvement Review & Approval Intelligence (Abgeschlossen)

> [!IMPORTANT]
> **Ergebnis des Proposal Mode Reviews: PROPOSAL ENGINE APPROVED!**  
> *Zentraler Architekturgrundsatz:* **"Phoenix lernt, bessere Entscheidungen vorzubereiten – nicht: Phoenix bekommt mehr Macht."**

### Phase 12: Improvement Review & Approval Intelligence (`v0.06.1-alpha`)
- [x] **1. Proposal Critic Agent (`modules/agent/critic_agent.py`):** Unabhängiges Gegen-Review von Vorschlägen (Problem-Existenz, Lösungseignung, Nebenwirkungen, Alternativen).
- [x] **2. Proposal Quality Score Engine:** 4-Faktoren Score (`technical_validity`, `risk_assessment`, `impact_prediction`, `complexity`) zur rein informativen Priorisierung für den Menschen.
- [x] **3. Improvement Memory & Learning Loop:** Abgleich zwischen vorhergesagtem Impact und der tatsächlichen Simulation (Generiert `improvement.learning_event` bei Vorhersageabweichungen > 20%).
- [x] **4. Advanced Quality & Regression Test Suite:** `3 / 3 PASSED` in `tests/test_proposal_quality.py`.

---

## Zwischenrelease: Version `v0.06.2-alpha` – Change Approval & Controlled Execution Gateway (Abgeschlossen)

> [!IMPORTANT]
> **Ergebnis des Review Layer Reviews: REVIEW LAYER APPROVED!**  
> *Zentraler Architekturgrundsatz:* **"Phoenix muss kontrollierte Veränderung vorbereiten – nicht automatische Veränderung ausführen."**

### Phase 13: Change Approval & Controlled Execution Gateway (`v0.06.2-alpha`)
- [x] **1. Change Approval Controller (`modules/agent/approval_controller.py`):** Erzwingung des lückenlosen Status-Ablaufs: `proposal_created ➔ critic_reviewed ➔ simulation_passed ➔ approval_pending ➔ approved_for_apply ➔ applied ➔ verified`.
- [x] **2. Approval Integrity Protection Guard:** Blockiert Versuche von Agenten, `approval_status = approved` direkt zu manipulieren (`approval_integrity_violation`).
- [x] **3. Capability Separation Guard:** `self_improvement.propose` und `self_improvement.simulate` erlaubt; `self_improvement.apply` strikt gesperrt.
- [x] **4. Automatic Regression Rollback Engine:** Automatische Auslösung eines Rollbacks, falls nach genehmigter Anwendung eine Performance-Regression auftritt (`outcome_status: regression`).
- [x] **5. Change Governance Test Suite:** `4 / 4 PASSED` in `tests/test_change_governance.py`.

---

## Version `v0.07-alpha`: Virtual Apply Mode & Shadow Simulation Engine (Abgeschlossen)

> [!IMPORTANT]
> **Ergebnis des Change Governance Reviews: CHANGE GOVERNANCE PASSED!**  
> *Zentraler Architekturgrundsatz:* **"Virtual Apply Mode (`self_improvement.virtual_apply`): Phoenix simuliert den vollständigen Änderungsprozess auf isolierten Schatten-Kopien, ohne je direkt den produktiven Quellcode zu berühren."**

### Phase 14: Virtual Apply Mode & Shadow Simulation Engine (`v0.07-alpha`)
- [x] **1. Capability `self_improvement.virtual_apply`:** Registriert in `capability_registry.py`.
- [x] **2. Virtual Apply Engine (`modules/agent/virtual_apply.py`):** Ausführung von Schatten-Patches (`virtual_apply`), isolierte Test-Suite-Verifikation und virtuelle Rollback-Simulation (`mode: shadow_sandbox_only`).
- [x] **3. Scope Creep Guard:** Automatischer Abbruch (`scope_violation`), wenn ein Patch Dateien berührt, die nicht im ursprünglichen Proposal genehmigt wurden.
- [x] **4. Approval Expiration Guard:** Verfall veralteter Freigaben (`approval_expired`), die eine erneute Review-Schleife erzwingen (> 24h TTL).
- [x] **5. Virtual Apply Test Suite:** `4 / 4 PASSED` in `tests/test_virtual_apply.py`.

---

## Version `v0.08-alpha`: Change Provenance & Long-Term Learning Layer (Abgeschlossen)

> [!IMPORTANT]
> **Ergebnis des Virtual Apply Reviews: VIRTUAL APPLY GATE PASSED!**  
> *Zentraler Architekturgrundsatz:* **"Phoenix versteht die komplette Geschichte jeder eigenen Veränderung (Lückenlose Herkunftskette & Historische Konfidenz-Analyse)."**

### Phase 15: Change Provenance & Learning Store (`v0.08-alpha`)
- [x] **1. Change Provenance Store (`modules/knowledge/provenance_store.py`):** Lückenlose SQLite-Tabelle `change_history` (`change_id`, `proposal_id`, `decision_id`, `approval_id`, `changed_files`, `patch_hash`, `before_metrics`, `after_metrics`, `rollback_available`, `final_outcome`).
- [x] **2. Provenance Integrity Guard:** Blockiert nachträgliche Manipulationen von historischen Change-Logs (`integrity_violation`).
- [x] **3. Historical Confidence Query Engine:** Ermittelt aus vergangenen Vorschlägen Konfidenzwerte für neue Optimierungskandidaten.
- [x] **4. Rollback Provenance Trace:** Vollständiges Audit von Ursache, Rollback-Aktion und Endzustand bei Leistungs-Regressionen.
- [x] **5. Change Provenance Test Suite:** Härtungstests in `tests/test_change_provenance.py`.

---

## Version `v0.09-alpha`: Vulkan MoE Engine, Qwen4/Gemma4 & Persona-Onboarding (Aktuelles Release)

### Phase 16: Native Vulkan MoE Engine & Persona System (`v0.09-alpha`)
- [x] **Statischer MoE-Teil-Offload (`-ncmoe`):** Zuverlässige 16 GB AMD-Vulkan-Nutzung ohne Einzelpuffer-OOMs (`Qwen3.6-35B`, `Qwen4-35B` inkl. Engram-CPU-Offload & MTP, `Gemma4-26B-A4B`).
- [x] **Idle-Watchdog-Stabilisierung:** `touch_activity()` verhindert unbeabsichtigte Server-Shutdowns nach 30 Min. Dauerbetrieb.
- [x] **OpenClaw-Style Persona & Onboarding (`modules/persona/`):** Neutralisiertes Repo – Nutzername, KI-Rolle, Tonfall und Setup werden beim ersten Start dynamisch über `BOOTSTRAP.md` in `data/persona/` konfiguriert.
- [x] **Dokumentation & Benchmarks:** Vollständige Übersicht aller 28 System-Module, Hardware-Anforderungen (8 GB / 16 GB VRAM) und Installationsanleitung.

---

## Version `v0.10-alpha`: Vollständige Linux-Kompatibilität & Setup-Komfort (Aktueller Fokus)

- [ ] **Native Linux-AMD-GPU-Telemetrie (`modules/stats/system_monitor.py`):** Auslesen von GPU-Temperatur, Auslastung und VRAM über Linux-`sysfs` (`/sys/class/drm/card*/device/hwmon/...`, `gpu_busy_percent`, `mem_info_vram_used`) als vollwertiger Ersatz für Windows `atiadlxx.dll`.
- [ ] **Aktive Linux-Verifikation:** End-to-End-Test von `./start-server.sh`, `./start-phoenix-gui.sh`, `llama-server`-Pfadauflösung, Vulkan-Backend und TTS-Fallback auf einem echten Linux-System.
- [ ] **1-Klick Auto-Bootstrap:** Automatisches Erstellen von `venv` und Installation fehlender Pakete aus `requirements.txt` beim allerersten Start.
- [ ] **`app.py` Entschlackung (Flask-Blueprints):** Schrittweises Auslagern der ~3.400 Zeilen Routen- & Chat-Logik aus `app.py` in saubere, modulare Flask-Blueprints (`modules/*/api.py`).
- [ ] **Multi-Project Workspace Integration:** Verwaltung mehrerer unabhängiger Repositories mit projektgebundenen Regeln.

---

## Geplante nächste Meilensteine (`v0.11-alpha+`)

### Version `v0.11-alpha`: Controlled Self-Improvement & Phoenix Web IDE
- [ ] **Kontrollierte Selbst-Optimierung:** Revisionssichere Selbst-Verbesserung von Phoenix unter 1-Click Human-Approval Guard.
- [ ] **Phoenix Web / Desktop IDE:** Integrierte Code-IDE auf Basis von Monaco Editor mit Multi-File-Tabs, Diff-Vorschau, integriertem Terminal und Anbindung an den aktuellen Streaming-Agent-Loop (`/api/chat` + Sub-Agenten).

### Version `v0.12-alpha`: Optionales Fine-Tuning lokaler Spezialisten
- [ ] **Local Specialist Fine-Tuning:** Training lokaler LoRA/GGUF-Spezialisten (z. B. für schnelle Coder- & Planner-Aufgaben) – optional, da moderne MoE-Modelle (Qwen4/Gemma4) bereits sehr hohe Basisqualität liefern.

---

## Langfristige Architektur-Vision (v0.13-alpha+ & Beyond)

1. **Capability Governance:** Dynamische Verwaltung & Vertrauens-Messung von Fähigkeiten über die Zeit.
2. **Decision Validation Layer:** Systemweiter Adversarial Check mit Risiko-Analysen & Annahmen-Verifizierung.
3. **Governance Layer:** Identitäts- & Regelschutz (*"Wie bleibt Phoenix über viele Versionen hinweg Phoenix?"*).
4. **Simulation & Prediction Layer:** Abgleich zwischen vorhergesagter und tatsächlicher Systemverbesserung.
5. **Epistemisches Fehler-Gedächtnis:** Behandeln bekannter Fehlentscheidungen als erstklassiges Wissen.
