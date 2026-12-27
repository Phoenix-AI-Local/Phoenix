# Phoenix AI – Roadmap (Geplante Weiterentwicklung)

> **Aktuelles Release:** `v0.10.0-alpha`  
> **Abgeschlossene Versionen & Änderungen:** siehe [`CHANGELOG.md`](CHANGELOG.md)  
> **Repository:** [Phoenix-AI-Local/Phoenix](https://github.com/Phoenix-AI-Local/Phoenix)

---

## Nächste Schritte (`v0.11.0-alpha` – Alltag, Linux & Game Studio Ausbau)

### Chat & Produktivität
- [ ] **Mehrere Chat-Sessions im Haupt-Chat:** Chat-Verlauf-Liste & „+ Neuer Chat“ (wie ChatGPT/Claude), um Coding, Projekte und Alltag sauber getrennt zu speichern.
- [ ] **Vision-Bild-Upload im Haupt-Chat (`Strg+V` / Handy-Foto):** Direktes Einfügen von Screenshots und Fotos im Haupt-Chat über lokale `--mmproj`-Vision-Modelle.
- [ ] **1-Klick Komplett-Backup (`data/` → `.zip`):** Schnelles Sichern & Wiederherstellen von Memory Brain, Projekten und Konfigurationen direkt aus dem Control Center.
- [ ] **Multi-Project Workspace Integration:** Verwaltung mehrerer unabhängiger Repositories mit projektgebundenen Regeln.

### Linux-Kompatibilität & Setup-Komfort
- [ ] **Native Linux-AMD-GPU-Telemetrie (`modules/stats/system_monitor.py`):** Auslesen von GPU-Temperatur, Auslastung und VRAM über Linux-`sysfs` (`/sys/class/drm/card*/device/hwmon/...`, `gpu_busy_percent`, `mem_info_vram_used`) als vollwertiger Ersatz für Windows `atiadlxx.dll`.
- [ ] **Aktive Linux-Verifikation:** End-to-End-Test von `./start-server.sh`, `./start-phoenix-gui.sh`, `llama-server`-Pfadauflösung, Vulkan-Backend und TTS-Fallback auf einem echten Linux-System.
- [ ] **1-Klick Auto-Bootstrap:** Automatisches Erstellen von `venv` und Installation fehlender Pakete aus `requirements.txt` beim allerersten Start.

### Phoenix Game Studio Ausbau
- [ ] **PBR-Materialien & Audio:** Automatisierte Normal-/Roughness-Maps sowie prozedurale SFX/Audio-Pipeline.
- [ ] **Godot 4 Export-Backend (optional):** Export von generierten 3D-Assets und Szenen-Strukturen in Richtung Godot 4.

---

## Mittelfristige Meilensteine (`v0.12.0-alpha+`)

### `v0.12.0-alpha` – Controlled Self-Improvement & Phoenix Web IDE
- [ ] **Kontrollierte Selbst-Optimierung:** Revisionssichere Selbst-Verbesserung von Phoenix unter 1-Click Human-Approval Guard.
- [ ] **Phoenix Web / Desktop IDE:** Integrierte Code-IDE auf Basis von Monaco Editor mit Multi-File-Tabs, Diff-Vorschau, integriertem Terminal und Anbindung an den Streaming-Agent-Loop (`/api/chat` + Sub-Agenten).

### `v0.13.0-alpha` – Optionales Fine-Tuning lokaler Spezialisten
- [ ] **Local Specialist Fine-Tuning:** Optionales Training lokaler LoRA/GGUF-Spezialisten (z. B. für schnelle Coder- & Planner-Aufgaben).

---

## Langfristige Architektur-Vision

1. **Capability Governance:** Dynamische Verwaltung & Vertrauens-Messung von Fähigkeiten über die Zeit.
2. **Decision Validation Layer:** Systemweiter Adversarial Check mit Risiko-Analysen & Annahmen-Verifizierung.
3. **Governance Layer:** Identitäts- & Regelschutz (*„Wie bleibt Phoenix über viele Versionen hinweg Phoenix?“*).
4. **Simulation & Prediction Layer:** Abgleich zwischen vorhergesagter und tatsächlicher Systemverbesserung.
5. **Epistemisches Fehler-Gedächtnis:** Behandeln bekannter Fehlentscheidungen als erstklassiges Wissen.
