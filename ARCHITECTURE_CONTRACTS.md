# 📜 Phoenix Architecture Contracts (v0.02-alpha)

> **Golden Rule:** *"Kein Modul darf sich selbst vollständig vertrauen. Phoenix kann beweisen, warum es etwas getan hat und welche Grenzen dabei eingehalten wurden."*

---

## 1. Event Contract (`modules/core/event_bus.py`)

### 1.1 Mandatory Event Envelope Schema (v1)
Jedes Event im Phoenix-Ecosystem muss folgendem Schema entsprechen:
```json
{
  "event_id": "evt_20260724_001",
  "schema_version": "v1",
  "timestamp": "2026-07-24T15:33:00Z",
  "source_agent": "coder_agent",
  "event_type": "code.patch.applied",
  "correlation_id": "corr_task_8921",
  "payload": {},
  "trust_context": {
    "final_confidence": 0.94
  }
}
```

### 1.2 Reglementierte Event-Klassen
- `memory.*` (`memory.updated`, `memory.deleted`)
- `code.*` (`code.patch.requested`, `code.patch.applied`, `code.rollback.executed`)
- `trust.*` (`trust.updated`, `trust.demoted`)
- `job.*` (`job.queued`, `job.started`, `job.finished`, `job.failed`)
- `rule.*` (`rule.evaluated`, `rule.triggered`)
- `system.*` (`system.started`, `system.alert_dispatched`)

### 1.3 Schema-Validierung & Fehlerverhalten
- **Unbekannte Event-Typen:** Werden im Dead-Letter Queue Log isoliert und abgelehnt (`invalid_event_type`).
- **Fehlende Herkunft (`source_agent`):** Werden vom Event Bus **strikt verweigert** (`missing_source_origin`).

---

## 2. Trust Contract (`modules/knowledge/trust_engine.py`)

### 2.1 Domänenspezifische Trust-Profile
Trust ist kein Berechtigungssystem, sondern eine **Entscheidungshilfe**.

- **`code_trust_profile`:**
  - `execution_validation`: 0.45 (Sandbox-Ergebnis)
  - `version_compatibility`: 0.25 (Python/JS Version-Match)
  - `historical_success`: 0.20 (Vergangene Patches)
  - `source_reliability`: 0.10 (Herkunft)
- **`knowledge_trust_profile`:**
  - `source_reliability`: 0.45 (Offizielle Doku vs Forum)
  - `version_compatibility`: 0.35 (Versions-Match)
  - `execution_validation`: 0.20 (Beispielcode-Test)
- **`decision_trust_profile`:**
  - `historical_success`: 0.40 (Erfolgsquote)
  - `self_confidence`: 0.30 (Metakognition)
  - `adversarial_penalty`: -0.50 (Abzug bei früheren Rollbacks)

### 2.2 Dynamische Regeln
- **Automatisches Steigen:** NUR durch erfolgreiche Sandbox-Evaluierung oder User-Explizit-Bestätigung.
- **Pflicht-Demotion:** Sofortiger Abzug bei Verify-Fehlern, Rollbacks oder Syntax-Fehlern.

---

## 3. Capability Contract (`modules/core/capability_registry.py`)

### 3.1 Definition einer Capability
Eine Fähigkeit beschreibt eine systemweite Aktion inklusive ihrer Sicherheitsanforderungen:
```json
{
  "capability_id": "python_refactoring",
  "name": "Python Code Refactoring & Patching",
  "owner_agent": "coding_agent",
  "prerequisites": ["ast_check", "sandbox_eval"],
  "permissions_required": ["filesystem_write", "git_commit"],
  "risk_category": "medium"
}
```

### 3.2 Risiko-Kategorien
- `none` / `low`: Nur-Lese-Operationen & Telemetrie.
- `medium`: Lokale Dateiänderungen mit Preflight-Guard.
- `high`: Vault-Verschlüsselung & Systemkonfiguration.
- `critical`: Modul-Strukturänderungen & System-Reboots.

---

## 4. Decision Contract (`modules/memory/decision_store.py`)

### 4.1 Lebenszyklus einer Entscheidung
Eine Entscheidung durchläuft 5 Phasen:
1. `proposed` (Vorschlag durch Agent)
2. `reviewed` (Kritik & Risiko-Prüfung durch Critic Agent)
3. `rejected` (Ablehnung nach Risiko-Check oder User-Nein)
4. `executed` (Ausführung via Capability Engine)
5. `outcome_evaluated` (Nachträgliche Vorher/Nachher Bewertung)

### 4.2 Revisionssichere Versionierung (Append-Only)
Entscheidungen werden niemals überschrieben. Änderungen erzeugen eine neue Version (`v1`, `v2`, `v3`) unter Beibehaltung der `decision_id`.

---

## 5. Permission Contract (`modules/agent/permissions.py`)

### 5.1 Default Deny Principle
- **Kein Vertrauen per Default:** Alle Aktionen sind standardmäßig gesperrt.
- **Explizite Freigabe:** Agenten besitzen nur Berechtigungen für zugewiesene Capabilities.
- **Audit-Logging:** Jede privilegierte Aaktionsausführung wird im Event Bus protokolliert.
- **Selbstverteidigung:** RBAC kann sich nicht selbst neue Rechte vergeben.
