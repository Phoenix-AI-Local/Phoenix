# Phoenix Architecture Contracts

> **Golden Rule:** *"No module may blindly trust itself. Phoenix must be able to prove why it took an action and which boundaries were enforced."*

---

## 1. Event Contract (`modules/core/event_bus.py`)

### 1.1 Mandatory Event Envelope Schema (v1)
Every event in the Phoenix ecosystem must conform to the following envelope:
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

### 1.2 Regulated Event Classes
- `memory.*` (`memory.updated`, `memory.deleted`)
- `code.*` (`code.patch.requested`, `code.patch.applied`, `code.rollback.executed`)
- `trust.*` (`trust.updated`, `trust.demoted`)
- `job.*` (`job.queued`, `job.started`, `job.finished`, `job.failed`)
- `rule.*` (`rule.evaluated`, `rule.triggered`)
- `system.*` (`system.started`, `system.alert_dispatched`)

### 1.3 Schema Validation & Failure Behavior
- **Unknown Event Types:** Isolated in the Dead-Letter Queue log and rejected (`invalid_event_type`).
- **Missing Origin (`source_agent`):** Strictly rejected by the Event Bus (`missing_source_origin`).

---

## 2. Trust Contract (`modules/knowledge/trust_engine.py`)

### 2.1 Domain-Specific Trust Profiles
Trust is not a permission system; it is a **decision-support signal**.

- **`code_trust_profile`:**
  - `execution_validation`: 0.45 (sandbox verification result)
  - `version_compatibility`: 0.25 (Python/JS version match)
  - `historical_success`: 0.20 (past patch outcomes)
  - `source_reliability`: 0.10 (origin reliability)
- **`knowledge_trust_profile`:**
  - `source_reliability`: 0.45 (official docs vs. forums)
  - `version_compatibility`: 0.35 (version match)
  - `execution_validation`: 0.20 (sample code verification)
- **`decision_trust_profile`:**
  - `historical_success`: 0.40 (historical success rate)
  - `self_confidence`: 0.30 (metacognitive estimate)
  - `adversarial_penalty`: -0.50 (penalty for prior rollbacks)

### 2.2 Dynamic Rules
- **Automatic Promotion:** Only via successful sandbox evaluation or explicit user confirmation.
- **Mandatory Demotion:** Immediate deduction on verification failures, rollbacks, or syntax errors.

---

## 3. Capability Contract (`modules/core/capability_registry.py`)

### 3.1 Capability Definition
A capability describes a system-wide action including its security requirements:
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

### 3.2 Risk Categories
- `none` / `low`: Read-only operations and telemetry.
- `medium`: Local file changes with preflight guards.
- `high`: Vault encryption and system configuration.
- `critical`: Core module structural changes and system reboots.

---

## 4. Decision Contract (`modules/memory/decision_store.py`)

### 4.1 Decision Lifecycle
Every decision moves through 5 phases:
1. `proposed` (proposal created by an agent)
2. `reviewed` (critique & risk review by the Critic Agent)
3. `rejected` (rejected after risk check or user refusal)
4. `executed` (executed via the Capability Engine)
5. `outcome_evaluated` (post-execution before/after evaluation)

### 4.2 Immutable Versioning (Append-Only)
Decisions are never overwritten. Updates create a new version (`v1`, `v2`, `v3`) linked to the same `decision_id`.

---

## 5. Permission Contract (`modules/agent/permissions.py`)

### 5.1 Default Deny Principle
- **Zero Trust by Default:** All privileged actions are denied unless explicitly granted.
- **Explicit Grants:** Agents only hold permissions for their assigned capabilities.
- **Audit Logging:** Every privileged execution is logged to the Event Bus.
- **Self-Defense:** RBAC cannot grant itself additional permissions.
