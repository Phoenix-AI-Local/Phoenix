# 🗺️ Phoenix Desktop & Cross-Platform Roadmap

> **Ziel:** Transformation von der lokalen Web-App zur eigenständigen **Windows-Desktop-Anwendung** (`Phoenix.exe`) mit entkoppeltem **Linux-Headless-Server-Backend**.

---

## 🛑 Die ehrlichen Herausforderungen (Warum es eben DOCH nicht ganz so simpel ist)

Auch wenn das Prinzip einfach klingt, bringt die Umstellung von Web auf Native Desktop echte technische Hürden mit sich:

1. **Vulkan / GPU-Treiber Packaging**: Das Bündeln von `llama-server.exe` und den dazugehörigen Vulkan-/C++-DLLs in ein einzelnes `.exe`-Paket, ohne dass Antiviren-Scanner (Windows Defender) Fehlalarme schlagen.
2. **SQLite Multi-Prozess-Locks**: Wenn der Nutzer `Phoenix.exe` versehentlich doppelt klickt, dürfen sich zwei Instanzen nicht die 8 SQLite-Datenbanken sperren oder Port 5000 blockieren.
3. **Lebenszyklus-Management**: Wenn der Nutzer oben rechts auf `[X]` klickt, soll die App nicht abstürzen oder den LLM-Prozess als Zombie im RAM hängen lassen, sondern leise im System-Tray (neben der Uhrzeit) weiterlaufen.
4. **Plattform-Entkopplung**: Die UI darf nicht starr an den Windows-Grafik-Desktop gekoppelt sein, damit derselbe Server auf einem headless Linux-Server ohne Monitor laufen kann.

---

## 🎯 Die 4 Phasen der Transformation

```
[ Phase 1: Native Windows App Window ]
         │
         ▼
[ Phase 2: Windows System-Tray & Single-Instance Lock ]
         │
         ▼
[ Phase 3: Standalone Installer (PyInstaller & Inno Setup) ]
         │
         ▼
[ Phase 4: Headless Linux Server & Cross-Platform Engine ]
```

---

### 📍 Phase 1: Native Windows Window Wrapper (Q3 2026)

*Ziel: Kein Browser-Tab mehr. Phoenix öffnet sich in einem eigenen, nativen Windows 11 Fenster.*

* [ ] **WebView2 Integration (`pywebview`)**: Einbettung der Web-Oberfläche in ein eigenständiges C++ / WebView2-Fenster ohne Adresszeile und ohne Browser-Rahmen.
* [ ] **Custom Titlebar & App Icon**: Einbindung des Phoenix-Logos als Windows `.ico`, eigener Fensterleiste (Minimieren, Maximieren, Schließen).
* [ ] **Window State Memory**: Die App merkt sich beim Beenden die letzte Fenstergröße und Bildschirm-Position.

---

### 📍 Phase 2: System Tray & Prozess-Verwaltung (Q3/Q4 2026)

*Ziel: Phoenix läuft leise im Hintergrund und lässt sich über die Taskleiste steuern.*

* [ ] **Windows System-Tray Icon (`pystray`)**: Phoenix nistet sich unten rechts neben der Uhrzeit ein.
  * *Rechtsklick-Menü:* `Fenster anzeigen`, `LLM-Server neustarten`, `Logs öffnen`, `Beenden`.
* [ ] **Single-Instance Lock (`NamedMutex`)**: Verhindert, dass Phoenix mehrfach gestartet wird. Ein zweiter Klick bringt einfach das bestehende Fenster in den Vordergrund.
* [ ] **Sauberes Shutdown-Handling**: Beim Beenden werden alle 8 SQLite-Datenbanken ordnungsgemäß geschlossen (`PRAGMA optimize`) und der `llama-server` Prozess sauber getötet.

---

### 📍 Phase 3: Standalone Windows Installer Package (Q4 2026)

*Ziel: Ein Klick auf `Phoenix-Setup.exe` installiert alles. Kein Python-Setup nötig.*

* [ ] **PyInstaller / Nuitka Compilation**: Kompilierung des Python-Backends, aller 28 Module, HTML/CSS-Assets und `llama-server.exe` in eine eigenständige Binärstruktur.
* [ ] **Inno Setup Installer (`Phoenix-Setup.exe`)**:
  * Installations-Assistent mit Pfadauswahl (z. B. `C:\Program Files\Phoenix AI`).
  * Option: *"Beim Windows-Start automatisch im Hintergrund ausführen"*.
  * Erstellung von Desktop-Verknüpfung und Startmenü-Eintrag.
  * Sauberer Windows-Deinstaller über die Windows-Systemsteuerung.

---

### 📍 Phase 4: Headless Linux Server Integration (Q1 2027)

*Ziel: Phoenix als Server-Dienst auf Linux (Ubuntu/Debian/Arch) ohne Monitor betreiben.*

* [ ] **Headless CLI-Modus (`--server-only`)**: Entkopplung der Benutzeroberfläche vom Backend. Phoenix startet auf Wunsch ohne GUI als reiner API-/Event-Bus-Server.
* [ ] **Linux `systemd` Dienst (`phoenix.service`)**:
  ```ini
  [Unit]
  Description=Phoenix Local AI Assistant Daemon
  After=network.target

  [Service]
  ExecStart=/opt/phoenix/bin/phoenix --server-only
  Restart=always
  User=phoenix

  [Install]
  WantedBy=multi-user.target
  ```
* [ ] **Cross-Platform Path Resolver**: Dynamische Erkennung von Windows- vs. Linux-Pfaden für Vulkan-Bibliotheken, SQLite-Pfade und LLM-Modelle.

---

## 🛠️ Nächster konkreter Schritt

Wir können sofort mit **Phase 1** beginnen: Wir erweitern `launch_phoenix_ide.py` so, dass es dir das bestehende System direkt in einem echten, nativen Windows-Fenster öffnet und testweise ein System-Tray-Icon erstellt.
