document.addEventListener("DOMContentLoaded", function(){

    const chatForm = document.getElementById("chatForm");
    const chatContainer = document.getElementById("chatContainer");
    const status = document.getElementById("inference-status");
    const sendBtn = document.getElementById("sendBtn");
    const stopBtn = document.getElementById("stopBtn");
    const ollamaDot = document.getElementById("ollama-dot");

    let controller = null;
    let statsInFlight = false;
    let statsTimer = null;
    let statsPausedForInactiveModule = false;
    function finishRequest(){
        if (sendBtn) sendBtn.disabled = false;
        if (stopBtn) stopBtn.disabled = true;

        if (status) {
            status.innerText = "Idle";
            status.className = "idle";
        }
    }

    if (chatForm) {
        chatForm.addEventListener("submit", async function(e){
            e.preventDefault();

            const input = document.getElementById("prompt");
            const message = input ? input.value.trim() : "";
            if (!message) return;

            if (input) input.value = "";

            const userDiv = document.createElement("div");
            userDiv.className = "chat-message user";
            userDiv.innerHTML = `<strong>user:</strong> ${message.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")}`;
            if (chatContainer) chatContainer.appendChild(userDiv);

            const aiId = "ai-" + Date.now();
            const aiDiv = document.createElement("div");
            aiDiv.className = "chat-message assistant";
            aiDiv.innerHTML = `<strong>assistant:</strong> <span id="${aiId}"></span>`;
            if (chatContainer) chatContainer.appendChild(aiDiv);

            if (typeof scrollChat === "function") scrollChat();

            if (sendBtn) sendBtn.disabled = true;
            if (stopBtn) stopBtn.disabled = false;

            if (status) {
                status.innerText = "Thinking...";
                status.className = "running";
            }

            const startTime = performance.now();
            let charCount = 0;

            controller = new AbortController();

            try {
                const response = await fetch("/chat", {
                    method: "POST",
                    body: new URLSearchParams({ prompt: message }),
                    signal: controller.signal
                });

                const reader = response.body.getReader();
                const decoder = new TextDecoder();
                const aiElement = document.getElementById(aiId);
                let rawStreamBuffer = "";

                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;

                    const chunk = decoder.decode(value);
                    charCount += chunk.length;
                    rawStreamBuffer += chunk;

                    if (aiElement) {
                        if (typeof marked !== "undefined" && typeof marked.parse === "function") {
                            try {
                                aiElement.innerHTML = marked.parse(rawStreamBuffer);
                            } catch (e) {
                                aiElement.innerHTML = rawStreamBuffer.replace(/\n/g, "<br>");
                            }
                        } else {
                            aiElement.innerHTML = rawStreamBuffer.replace(/\n/g, "<br>");
                        }
                    }
                    if (typeof scrollChat === "function") scrollChat();

                    const seconds = (performance.now() - startTime) / 1000;
                    const tps = seconds > 0 ? (charCount / seconds).toFixed(1) : "0.0";

                    const tpsEl = document.getElementById("tps");
                    const durEl = document.getElementById("duration");
                    if (tpsEl) tpsEl.innerText = tps;
                    if (durEl) durEl.innerText = seconds.toFixed(1);
                }

            } catch (err) {
                if (err.name !== "AbortError") {
                    console.error(err);
                }
            }

            finishRequest();
        });
    }

    if (stopBtn) {
        stopBtn.addEventListener("click", function(){
            if (controller) {
                controller.abort();
            }
        });
    }

    async function updateStats() {
        if (statsInFlight || statsPausedForInactiveModule) return;
        statsInFlight = true;
        try {
            const response = await fetch('/stats');
            if (response.status === 503) {
                statsPausedForInactiveModule = true;
                if (statsTimer) {
                    clearInterval(statsTimer);
                    statsTimer = null;
                }
                const cpuEl = document.getElementById("cpu");
                const ramEl = document.getElementById("ram");
                const gpuEl = document.getElementById("gpu");
                const readEl = document.getElementById("read");
                const writeEl = document.getElementById("write");
                if (cpuEl) cpuEl.innerText = "inactive";
                if (ramEl) ramEl.innerText = "inactive";
                if (gpuEl) gpuEl.innerText = "inactive";
                if (readEl) readEl.innerText = "-";
                if (writeEl) writeEl.innerText = "-";
                return;
            }
            const data = await response.json();

                    document.getElementById("cpu").innerText = data.cpu + "%";
                    document.getElementById("ram").innerText = data.ram + "%";
                    document.getElementById("gpu").innerText = data.gpu_load + "%";
                    document.getElementById("read").innerText = data.read_speed;
                    document.getElementById("write").innerText = data.write_speed;


            if (data.ollama) {
                ollamaDot.classList.remove("offline");
                ollamaDot.classList.add("online");
            } else {
                ollamaDot.classList.remove("online");
                ollamaDot.classList.add("offline");
            }

        } catch (e) {
            console.log(e);
        } finally {
            statsInFlight = false;
        }
    }

    statsTimer = setInterval(updateStats, 1000);
    updateStats();

    document.addEventListener("visibilitychange", async () => {
        if (document.hidden) {
            if (statsTimer) {
                clearInterval(statsTimer);
                statsTimer = null;
            }
            return;
        }
        if (statsPausedForInactiveModule) {
            try {
                const res = await fetch('/stats');
                if (!res.ok) return;
                statsPausedForInactiveModule = false;
            } catch (e) {
                return;
            }
        }
        if (!statsTimer) {
            statsTimer = setInterval(updateStats, 1000);
        }
        await updateStats();
    });

    function scrollChat() {
        chatContainer.scrollTop = chatContainer.scrollHeight;
    }

});


// ================================
// Dashboard Workspace Overview
// ================================
(function () {
  const ids = {
    queue: "dashboard-agent-queue-status",
    selfImprove: "dashboard-self-improve-status",
    backups: "dashboard-backup-status",
    queueCard: "dashboard-agent-queue-card",
    selfCard: "dashboard-self-improve-card",
    backupCard: "dashboard-backup-card",
  };

  function el(name) {
    return document.getElementById(ids[name]);
  }

  function mounted() {
    return !!el("queue");
  }

  async function loadOverview() {
    const [queueRes, selfRes, backupRes, incidentRes] = await Promise.all([
      fetch("/api/agent/queue/status").then((r) => r.json()),
      fetch("/api/agent/self_improve/suggestions?limit=3&min_priority=80").then((r) => r.json()),
      fetch("/api/agent/backups?limit=20").then((r) => r.json()),
      fetch("/api/agent/backup_restore/incidents?limit=20").then((r) => r.json()),
    ]);

    const queueNode = el("queue");
    const selfNode = el("selfImprove");
    const backupNode = el("backups");
    const queueCard = el("queueCard");
    const selfCard = el("selfCard");
    const backupCard = el("backupCard");
    const clearTone = (node) => {
      if (!node) return;
      node.classList.remove("warn", "err");
    };
    clearTone(queueCard);
    clearTone(selfCard);
    clearTone(backupCard);

    if (queueNode) {
      const runtime = (queueRes && queueRes.runtime && typeof queueRes.runtime === "object") ? queueRes.runtime : {};
      const worker = runtime.running ? "running" : "idle";
      const paused = !!runtime.paused;
      const current = String(runtime.current_goal || "").trim();
      const consecutiveFailures = Number(runtime.consecutive_failures || 0);
      queueNode.textContent = "worker=" + worker
        + (paused ? " | paused=yes" : "")
        + (consecutiveFailures ? (" | fail_seq=" + consecutiveFailures) : "")
        + (current ? (" | current=" + current) : "");
      if (paused && queueCard) queueCard.classList.add("err");
      else if (consecutiveFailures > 0 && queueCard) queueCard.classList.add("warn");
    }
    if (selfNode) {
      const count = Number((selfRes && selfRes.count) || 0);
      const top = (((selfRes && selfRes.items) || [])[0] || {});
      const topClass = String(top.failure_class || (top.evidence && top.evidence.failure_class) || "").trim();
      const history = (top.history_signal && typeof top.history_signal === "object") ? top.history_signal : {};
      const historyHealth = String(history.health || "").trim();
      const strategyReady = !!top.strategy_ready;
      const enqueueHint = count
        ? (top.auto_enqueue_recommended ? "auto=ja" : (top.auto_enqueue_reason ? "auto=manuell" : "auto=nein"))
        : "";
      selfNode.textContent = count
        ? (
          String(top.title || top.goal || count + " Vorschläge")
          + (topClass ? (" | class=" + topClass) : "")
          + (strategyReady ? " | strategy=ready" : "")
          + (historyHealth ? (" | health=" + historyHealth) : "")
          + (enqueueHint ? (" | " + enqueueHint) : "")
          + " | count=" + count
        )
        : "Keine dringenden Vorschläge";
      if (count > 0 && selfCard) {
        if (historyHealth === "poor") selfCard.classList.add("err");
        else if (strategyReady) selfCard.classList.add("ok");
        else selfCard.classList.add("warn");
      }
    }
    if (backupNode) {
      const count = Number((backupRes && backupRes.count) || 0);
      const top = (((backupRes && backupRes.items) || [])[0] || {});
      const incidents = Array.isArray((incidentRes && incidentRes.items)) ? incidentRes.items : [];
      const openIncidents = incidents.filter((item) => String((item && item.status) || "").toLowerCase() === "open").length;
      backupNode.textContent = count
        ? ("count=" + count + " | open_incidents=" + openIncidents + " | latest=" + String(top.created_at || "-"))
        : "Keine Backups gefunden";
      if (openIncidents > 0 && backupCard) backupCard.classList.add("err");
      else if (count >= 10 && backupCard) backupCard.classList.add("warn");
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    if (!mounted()) return;
    const selfCard = el("selfCard");
    if (selfCard) {
      selfCard.style.cursor = "pointer";
      selfCard.addEventListener("click", () => {
        window.open("/agent_view#radar", "_blank");
      });
    }
    try {
      await loadOverview();
    } catch (e) {
      const queueNode = el("queue");
      const selfNode = el("selfImprove");
      const backupNode = el("backups");
      if (queueNode) queueNode.textContent = "Laden fehlgeschlagen";
      if (selfNode) selfNode.textContent = "Laden fehlgeschlagen";
      if (backupNode) backupNode.textContent = "Laden fehlgeschlagen";
    }
  });
})();


// ================================
// System Health UI
// ================================
(function () {
  const ids = {
    btn: "health-check-btn",
    selftestBtn: "selftest-run-btn",
    selftestDeep: "selftest-deep",
    auto: "health-auto-refresh",
    issuesOnly: "health-issues-only",
    errorsOnly: "health-errors-only",
    summary: "health-summary",
    filterCount: "health-filter-count",
    detail: "health-detail",
  };
  let timer = null;
  let lastHealthPayload = null;

  function el(name) {
    return document.getElementById(ids[name]);
  }

  function mounted() {
    return !!el("btn");
  }

  function setSummary(text, tone) {
    const box = el("summary");
    if (!box) return;
    box.classList.remove("ok", "warn", "error");
    if (tone) box.classList.add(tone);
    box.textContent = text;
  }

  function buildFilteredPayload(data) {
    const copy = JSON.parse(JSON.stringify(data || {}));
    const onlyErrors = !!(el("errorsOnly") && el("errorsOnly").checked);
    const include = (arr) => (arr || []).filter((x) => {
      const sev = String((x && x.severity) || "").toLowerCase();
      if (onlyErrors) return sev === "error";
      return sev === "warning" || sev === "error";
    });
    copy.databases = include(copy.databases);
    copy.files = include(copy.files);
    copy.tools = include(copy.tools);
    return copy;
  }

  function allIssuesCount(data) {
    const sev = [];
    const push = (arr) => (arr || []).forEach((x) => sev.push(String((x && x.severity) || "").toLowerCase()));
    push(data && data.databases);
    push(data && data.files);
    push(data && data.tools);
    const errors = sev.filter((s) => s === "error").length;
    const warnings = sev.filter((s) => s === "warning").length;
    return { errors, warnings };
  }

  function setFilterCount(data, filteredData) {
    const box = el("filterCount");
    if (!box) return;
    const total = allIssuesCount(data || {});
    const shown = allIssuesCount(filteredData || {});
    box.textContent =
      "Gefiltert: Errors " +
      shown.errors +
      "/" +
      total.errors +
      " | Warnings " +
      shown.warnings +
      "/" +
      total.warnings;
  }

  function setDetail(data) {
    const box = el("detail");
    if (!box) return;
    const issuesOnly = !!(el("issuesOnly") && el("issuesOnly").checked);
    const payload = issuesOnly ? buildFilteredPayload(data) : data;
    setFilterCount(data, payload);
    box.textContent = JSON.stringify(payload, null, 2);
  }

  async function runHealthCheck() {
    setSummary("Prüfe System Health...", "");
    try {
      const res = await fetch("/api/system/health");
      const requestId = (res.headers.get("X-Request-ID") || "").trim();
      const reqTag = requestId ? ` [req:${requestId}]` : "";
      const data = await res.json();
      if (!res.ok) {
        throw new Error(((data && data.error) ? data.error : ("HTTP " + res.status)) + reqTag);
      }
      if (!data || typeof data !== "object") {
        throw new Error("invalid response" + reqTag);
      }
      lastHealthPayload = data;
      setDetail(data);
      const summary = data.summary || {};
      const errors = Number(summary.errors_count || 0);
      const warnings = Number(summary.warnings_count || 0);
      const ok = !!summary.ok;
      if (ok) {
        setSummary("OK: Keine kritischen Fehler.", "ok");
      } else if (errors > 0) {
        setSummary("Fehler: " + errors + " | Warnungen: " + warnings, "error");
      } else {
        setSummary("Warnungen: " + warnings, "warn");
      }
    } catch (e) {
      setSummary("Health-Check fehlgeschlagen: " + e.message, "error");
    }
  }

  async function runSelfTest() {
    const deep = !!(el("selftestDeep") && el("selftestDeep").checked);
    setSummary("Starte " + (deep ? "Deep-" : "") + "Self-Test...", "");
    try {
      const res = await fetch("/api/system/selftest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ deep }),
      });
      const requestId = (res.headers.get("X-Request-ID") || "").trim();
      const reqTag = requestId ? ` [req:${requestId}]` : "";
      const data = await res.json();
      if (!res.ok) {
        throw new Error(((data && data.error) ? data.error : ("HTTP " + res.status)) + reqTag);
      }
      if (!data || typeof data !== "object") {
        throw new Error("invalid response" + reqTag);
      }
      lastHealthPayload = data;
      setDetail(data);
      const summary = data.summary || {};
      const errors = Number(summary.errors_count || 0);
      const warnings = Number(summary.warnings_count || 0);
      const ok = !!summary.ok;
      const label = deep ? "Deep-Self-Test" : "Self-Test";
      if (ok) setSummary(label + " OK: keine kritischen Fehler.", "ok");
      else if (errors > 0) setSummary(label + " Fehler: " + errors + " | Warnungen: " + warnings, "error");
      else setSummary(label + " Warnungen: " + warnings, "warn");
    } catch (e) {
      setSummary("Self-Test fehlgeschlagen: " + e.message, "error");
    }
  }

  function stopAuto() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  function startAuto() {
    stopAuto();
    timer = setInterval(() => {
      runHealthCheck();
    }, 30000);
  }

  document.addEventListener("DOMContentLoaded", async () => {
    if (!mounted()) return;
    el("btn").addEventListener("click", async () => {
      await runHealthCheck();
    });
    el("selftestBtn").addEventListener("click", async () => {
      await runSelfTest();
    });
    el("auto").addEventListener("change", () => {
      if (el("auto").checked) {
        startAuto();
      } else {
        stopAuto();
      }
    });
    el("issuesOnly").addEventListener("change", () => {
      if (el("issuesOnly").checked && el("errorsOnly")) {
        el("errorsOnly").disabled = false;
      } else if (el("errorsOnly")) {
        el("errorsOnly").checked = false;
        el("errorsOnly").disabled = true;
      }
      if (lastHealthPayload) setDetail(lastHealthPayload);
    });
    el("errorsOnly").addEventListener("change", () => {
      if (el("errorsOnly").checked && !el("issuesOnly").checked) {
        el("issuesOnly").checked = true;
      }
      if (lastHealthPayload) setDetail(lastHealthPayload);
    });
    if (el("errorsOnly")) el("errorsOnly").disabled = true;
    await runHealthCheck();
  });
})();

// ================================
// Filescanner UI (Progress + Stop)
// ================================
(function () {
  let filescanPollTimer = null;
  const STORAGE_KEY = "phoenix_filescan_prefs_v1";

  function ensureFilescanUI() {
    const box = document.getElementById('filescan-status');
    if (!box) return null;

    if (!document.getElementById('filescan-progress')) {
      box.innerHTML = `
        <div class="scan-line" id="filescan-line">Idle</div>
        <div class="progress" id="filescan-progress">
          <div class="progress-bar" id="filescan-bar" style="width:0%"></div>
        </div>
        <div class="scan-sub" id="filescan-sub"></div>
      `;
    }
    return box;
  }

  function getPrefsElements() {
    return {
      drive: document.getElementById("filescan-drive"),
      limit: document.getElementById("filescan-limit"),
      hash: document.getElementById("filescan-hash"),
      startBtn: document.getElementById("filescan-start-btn"),
      stopBtn: document.getElementById("filescan-stop-btn"),
    };
  }

  async function loadScanRoots() {
    const driveEl = document.getElementById("filescan-drive");
    if (!driveEl) return;
    try {
      const res = await fetch("/api/filescan/roots");
      const data = await res.json();
      if (!res.ok || !data || !data.ok) return;
      const roots = Array.isArray(data.roots) ? data.roots : [];
      const current = driveEl.value;
      driveEl.innerHTML = "";
      for (const root of roots) {
        const value = String((root && root.value) || "").trim();
        if (!value) continue;
        const label = String((root && root.label) || value);
        const opt = document.createElement("option");
        opt.value = value;
        opt.textContent = label;
        driveEl.appendChild(opt);
      }
      const defaultRoot = String(data.default_root || "").trim();
      if (current && Array.from(driveEl.options).some((o) => o.value === current)) {
        driveEl.value = current;
      } else if (defaultRoot && Array.from(driveEl.options).some((o) => o.value === defaultRoot)) {
        driveEl.value = defaultRoot;
      } else if (driveEl.options.length > 0) {
        driveEl.value = driveEl.options[0].value;
      }
    } catch (e) {
      // ignore, keep static fallback options
    }
  }

  function defaultScanRoot() {
    const driveEl = document.getElementById("filescan-drive");
    if (driveEl && driveEl.options && driveEl.options.length > 0) {
      const values = Array.from(driveEl.options).map((o) => String(o.value || ""));
      if (values.includes("/")) return "/";
      if (values.includes("F:\\")) return "F:\\";
      return values[0] || "/";
    }
    return "/";
  }

  function setScanButtonsState(isRunning) {
    const { startBtn, stopBtn } = getPrefsElements();
    if (startBtn) startBtn.disabled = !!isRunning;
    if (stopBtn) stopBtn.disabled = !isRunning;
  }

  function savePrefs() {
    const { drive, limit, hash } = getPrefsElements();
    const payload = {
      drive: (drive && drive.value) ? drive.value : defaultScanRoot(),
      limit: (limit && limit.value) ? limit.value : "2000",
      withHash: !!(hash && hash.checked),
    };
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
    } catch (e) {
      // ignore
    }
  }

  function loadPrefs() {
    const { drive, limit, hash } = getPrefsElements();
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const payload = JSON.parse(raw);
      if (drive && payload.drive && Array.from(drive.options).some((o) => o.value === payload.drive)) {
        drive.value = payload.drive;
      }
      if (limit && payload.limit && Array.from(limit.options).some((o) => o.value === String(payload.limit))) {
        limit.value = String(payload.limit);
      }
      if (hash) hash.checked = !!payload.withHash;
    } catch (e) {
      // ignore
    }
  }

  function getScanPayload() {
    const { drive, limit, hash } = getPrefsElements();
    const rootPath = (drive && drive.value) ? drive.value : defaultScanRoot();
    const limitRaw = (limit && limit.value) ? limit.value : "2000";
    const parsedLimit = Number(limitRaw);
    const withHash = !!(hash && hash.checked);
    return {
      root_path: rootPath,
      limit: Number.isFinite(parsedLimit) ? parsedLimit : 2000,
      with_hash: withHash,
    };
  }

  async function fetchFilescanStatus() {
    const r = await fetch('/api/filescan/status');
    const data = await r.json();
    return data.state;
  }

  function renderFilescan(state) {
    ensureFilescanUI();

    const line = document.getElementById('filescan-line');
    const sub = document.getElementById('filescan-sub');
    const bar = document.getElementById('filescan-bar');

    if (!line || !sub || !bar) return;

    const limit = Number(state.limit || 0);
    const files = Number(state.files_seen || 0);
    const dirs = Number(state.dirs_seen || 0);
    const up = Number(state.rows_upserted || 0);
    const cur = state.current_path || '';
    const root = state.root_path || '';

    if (state.running) {
      line.textContent = `Scanne: ${root || "-"} | Ordner: ${dirs} | Dateien: ${files} | Upserts: ${up}`;
      sub.textContent = cur ? `Aktuell: ${cur}` : "Starte Scan...";
      if (limit > 0) {
        const pct = Math.min(100, Math.round((files / limit) * 100));
        bar.style.width = pct + '%';
      } else {
        bar.style.width = '15%';
      }
      setScanButtonsState(true);
      return;
    }

    // not running
    if (state.done) {
      const dur = state.duration_s ? state.duration_s.toFixed(1) : '?';
      if (state.error) {
        line.textContent = `❌ Filescan Fehler: ${state.error}`;
        sub.textContent = '';
      } else if (state.stopped) {
        line.textContent = `⛔ Abgebrochen: ${root || "-"} | Ordner ${dirs} | Dateien ${files} | Dauer ${dur}s`;
        sub.textContent = state.db_path ? `DB: ${state.db_path}` : '';
      } else {
        line.textContent = `✅ Fertig: ${root || "-"} | Ordner ${dirs} | Dateien ${files} | Dauer ${dur}s`;
        sub.textContent = state.db_path ? `DB: ${state.db_path}` : '';
      }
      if (limit > 0) {
        const pct = Math.min(100, Math.round((files / limit) * 100));
        bar.style.width = pct + '%';
      } else {
        bar.style.width = '100%';
      }
      setScanButtonsState(false);
      return;
    }

    line.textContent = 'Idle';
    sub.textContent = 'Bereit. Einstellungen wählen und Scan starten.';
    bar.style.width = '0%';
    setScanButtonsState(false);
  }

  async function pollFilescan() {
    try {
      const state = await fetchFilescanStatus();
      renderFilescan(state);

      if (state.running) return; // keep polling
      // stop polling once done
      if (filescanPollTimer) {
        clearInterval(filescanPollTimer);
        filescanPollTimer = null;
      }
    } catch (e) {
      // ignore
    }
  }

  window.triggerFileScan = async function () {
    ensureFilescanUI();
    const payload = getScanPayload();
    savePrefs();
    setScanButtonsState(true);

    try {
      const res = await fetch('/api/filescan/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const requestId = (res.headers.get("X-Request-ID") || "").trim();
      const reqTag = requestId ? ` [req:${requestId}]` : "";
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(((data && data.error) ? data.error : ("HTTP " + res.status)) + reqTag);
      }
    } catch (e) {
      setScanButtonsState(false);
      const line = document.getElementById('filescan-line');
      if (line) line.textContent = "❌ Start fehlgeschlagen: " + e.message;
      return;
    }

    // sofort poll starten
    await pollFilescan();
    if (!filescanPollTimer) {
      filescanPollTimer = setInterval(pollFilescan, 700);
    }
  };

  // Stop-Button soll auch einen laufenden Filescan abbrechen
  async function stopFilescan() {
    try {
      await fetch('/api/filescan/stop', { method: 'POST' });
    } catch (e) {
      // ignore
    }
  }

  document.addEventListener('DOMContentLoaded', async () => {
    ensureFilescanUI();
    await loadScanRoots();
    loadPrefs();

    // Beim Laden: Status anzeigen + ggf. weiter pollen
    try {
      const state = await fetchFilescanStatus();
      renderFilescan(state);
      if (state.running && !filescanPollTimer) {
        filescanPollTimer = setInterval(pollFilescan, 700);
      }
    } catch (e) {}

    const { drive, limit, hash, startBtn, stopBtn } = getPrefsElements();
    if (drive) drive.addEventListener("change", savePrefs);
    if (limit) limit.addEventListener("change", savePrefs);
    if (hash) hash.addEventListener("change", savePrefs);

    if (startBtn) {
      startBtn.addEventListener("click", async () => {
        await window.triggerFileScan();
      });
    }

    if (stopBtn) {
      stopBtn.addEventListener("click", async () => {
        await stopFilescan();
        await pollFilescan();
      });
    }

    // Hook in bestehenden Stop-Button
    const chatStopBtn = document.getElementById('stopBtn');
    if (chatStopBtn) {
      chatStopBtn.addEventListener('click', async () => {
        await stopFilescan();
        await pollFilescan();
      }, { capture: true });
    }
  });
})();


// ================================
// Agent Tasks UI
// ================================
(function () {
  const ids = {
    goal: "agent-goal",
    filePath: "agent-file-path",
    findText: "agent-find-text",
    replaceText: "agent-replace-text",
    expectedCount: "agent-expected-count",
    verifyRoot: "agent-verify-root",
    simpleGoal: "agent-simple-goal",
    simpleRunBtn: "agent-simple-run-btn",
    simpleShipBtn: "agent-simple-ship-btn",
    simpleOutput: "agent-simple-output",
    queueGoals: "agent-queue-goals",
    queueEnqueueBtn: "agent-queue-enqueue-btn",
    queueStartBtn: "agent-queue-start-btn",
    queueStopBtn: "agent-queue-stop-btn",
    queueRefreshBtn: "agent-queue-refresh-btn",
    queueClearBtn: "agent-queue-clear-btn",
    queuePurgeBtn: "agent-queue-purge-btn",
    queueRetryFailedBtn: "agent-queue-retry-failed-btn",
    queueFilter: "agent-queue-filter",
    queueAutoRefresh: "agent-queue-auto-refresh",
    queueProgress: "agent-queue-progress",
    queuePipeline: "agent-queue-pipeline",
    queueOutput: "agent-queue-output",
    queueList: "agent-queue-list",
    queueOpenTaskBtn: "agent-queue-open-task-btn",
    queueDetail: "agent-queue-detail",
    previewMeta: "agent-preview-meta",
    previewOld: "agent-preview-old",
    previewNew: "agent-preview-new",
    previewDiff: "agent-preview-diff",
    selfScanBtn: "agent-self-scan-btn",
    selfEnqueueBtn: "agent-self-enqueue-btn",
    selfConfirmBtn: "agent-self-confirm-btn",
    selfEnqueueStartBtn: "agent-self-enqueue-start-btn",
    selfOutput: "agent-self-output",
    selfList: "agent-self-list",
    selfKindFilter: "agent-self-kind-filter",
    selfMinPriority: "agent-self-min-priority",
    selfRegressionSummary: "agent-self-regression-summary",
    backupRefreshBtn: "agent-backup-refresh-btn",
    backupSelect: "agent-backup-select",
    backupReason: "agent-backup-reason",
    backupNotes: "agent-backup-notes",
    backupRestoreBtn: "agent-backup-restore-btn",
    backupReportBtn: "agent-backup-report-btn",
    backupOutput: "agent-backup-output",
    planBtn: "agent-plan-btn",
    planCount: "agent-plan-count",
    planCreateBtn: "agent-plan-create-btn",
    createBtn: "agent-create-btn",
    refreshBtn: "agent-refresh-btn",
    taskId: "agent-task-id",
    autodraftBtn: "agent-autodraft-btn",
    approveBtn: "agent-approve-btn",
    applyBtn: "agent-apply-btn",
    eventsBtn: "agent-events-btn",
    taskPurgeBtn: "agent-task-purge-btn",
    status: "agent-status",
    list: "agent-task-list",
    plan: "agent-plan",
    detail: "agent-detail",
    events: "agent-events",
    safety: "agent-safety-summary",
    autodraftRuntime: "agent-autodraft-runtime-summary",
    knowledge: "agent-knowledge-summary",
    goalContext: "agent-goal-context-summary",
    guard: "agent-guard-summary",
    postApply: "agent-post-apply-summary",
    guardApplyVerifyBtn: "agent-guard-apply-verify-btn",
    eventsSafetyOnly: "agent-events-safety-only",
    eventsLatestApply: "agent-events-latest-apply",
    eventsCount: "agent-events-count",
  };

  let selectedTaskId = "";
  let selectedQueueId = "";
  const taskSafetyById = {};
  const taskKnowledgeById = {};
  const taskGoalContextById = {};
  const taskGuardById = {};
  const taskEventsById = {};
  const taskDetailById = {};
  const previewLoadingTaskIds = {};
  let queueAutoTimer = null;
  let queueRefreshInFlight = false;
  let queueItemsCache = [];
  let queueStatusCache = null;
  let selfSuggestionsCache = [];
  let backupItemsCache = [];
  let autodraftRuntimePollTimer = null;

  function el(name) {
    return document.getElementById(ids[name]);
  }

  function mounted() {
    return !!el("createBtn");
  }

  function setStatus(message, isError = false) {
    const box = el("status");
    if (!box) return;
    box.style.color = isError ? "#ff9a9a" : "#acd0b7";
    box.textContent = message;
  }

  async function api(url, options) {
    const response = await fetch(url, options);
    const requestId = (response.headers.get("X-Request-ID") || "").trim();
    const reqTag = requestId ? ` [req:${requestId}]` : "";
    const contentType = (response.headers.get("content-type") || "").toLowerCase();
    let data = null;

    if (contentType.includes("application/json")) {
      data = await response.json();
    } else {
      const raw = await response.text();
      const htmlLike = raw.trim().toLowerCase().startsWith("<!doctype") || raw.trim().startsWith("<");
      const hint = htmlLike
        ? "Server liefert HTML statt JSON (oft: Route fehlt oder App muss neu gestartet werden)."
        : "Server liefert keine JSON-Antwort.";
      throw new Error(`HTTP ${response.status}: ${hint}${reqTag}`);
    }

    if (!response.ok || !data.ok) {
      const msg = (data && data.error) ? data.error : ("HTTP " + response.status);
      const statusHint = (data && data.status) ? (" | status=" + String(data.status)) : "";
      throw new Error(msg + statusHint + reqTag);
    }
    return data;
  }

  function normalizeStatus(status) {
    const s = String(status || "").toLowerCase();
    if (s === "planned") return "unknown";
    if (s === "running") return "running";
    if (s === "blocked") return "blocked";
    if (s === "waiting_approval") return "proposed";
    if (s === "approved") return "approved";
    if (s === "done") return "applied";
    if (s === "done_with_warnings") return "applied_with_errors";
    if (s === "failed") return "failed";
    return "unknown";
  }

  function setSelectedTask(taskId) {
    selectedTaskId = taskId || "";
    if (el("taskId")) el("taskId").value = selectedTaskId;
    const list = el("list");
    if (!list) return;
    const rows = list.querySelectorAll(".agent-task-item");
    rows.forEach((row) => {
      if (row.dataset.taskId === selectedTaskId) row.classList.add("active");
      else row.classList.remove("active");
    });
  }

  function setDetail(data) {
    if (!el("detail")) return;
    el("detail").textContent = JSON.stringify(data, null, 2);

    const base = (data && data.task && typeof data.task === "object") ? data.task : data;
    if (selectedTaskId && base && typeof base === "object") taskDetailById[selectedTaskId] = base;
    renderAgentPreview(base);
    if (base && typeof base === "object" && base.autodraft_runtime) {
      setAutodraftRuntime(base.autodraft_runtime, base);
      startAutodraftRuntimePolling();
    } else {
      setAutodraftRuntime(null, base);
      stopAutodraftRuntimePolling();
    }
    const goalContext = extractGoalContext(base);
    if (goalContext) {
      if (selectedTaskId) taskGoalContextById[selectedTaskId] = goalContext;
      setGoalContext(goalContext);
    } else if (selectedTaskId && taskGoalContextById[selectedTaskId]) {
      setGoalContext(taskGoalContextById[selectedTaskId]);
    } else {
      setGoalContext(null);
    }

    const guard = extractPipelineGuard(data);
    if (guard) {
      if (selectedTaskId) taskGuardById[selectedTaskId] = guard;
      setGuard(guard);
    } else if (selectedTaskId && taskGuardById[selectedTaskId]) {
      setGuard(taskGuardById[selectedTaskId]);
    } else {
      setGuard(null);
    }

    const knowledge = extractKnowledgeInsight(data);
    if (knowledge) {
      if (selectedTaskId) taskKnowledgeById[selectedTaskId] = knowledge;
      setKnowledgeInsight(knowledge);
    } else if (selectedTaskId && taskKnowledgeById[selectedTaskId]) {
      setKnowledgeInsight(taskKnowledgeById[selectedTaskId]);
    } else {
      setKnowledgeInsight(null);
    }

    if (base && typeof base === "object" && base.post_apply_review) {
      setPostApplyReview(base.post_apply_review);
    } else {
      setPostApplyReview(null);
    }

    const fromDetail = extractSafetyFromAny(data);
    if (fromDetail) {
      if (selectedTaskId) taskSafetyById[selectedTaskId] = fromDetail;
      setSafety(fromDetail);
      return;
    }
    if (selectedTaskId && taskSafetyById[selectedTaskId]) {
      setSafety(taskSafetyById[selectedTaskId]);
    } else {
      setSafety(null);
    }
  }

  function setPlan(data) {
    if (!el("plan")) return;
    const suggestions = Array.isArray(data && data.suggestions) ? data.suggestions : [];
    const directMatches = suggestions.filter((item) => !!(item && item.direct_file_match));
    if (directMatches.length) {
      const summary = [
        "Plan-Info:",
        "Direkter Dateitreffer erkannt.",
        ...directMatches.slice(0, 5).map((item, idx) =>
          (idx + 1) + ". " + String(item.file_path || "-") + " | verify_root=" + String(item.verify_root || ".")
        ),
        "",
        JSON.stringify(data, null, 2),
      ];
      el("plan").textContent = summary.join("\n");
      return;
    }
    el("plan").textContent = JSON.stringify(data, null, 2);
  }

  function setAutodraftRuntime(runtime, task) {
    const box = el("autodraftRuntime");
    if (!box) return;
    const base = (task && typeof task === "object") ? task : {};
    const rt = (runtime && typeof runtime === "object") ? runtime : null;
    if (!rt) {
      box.textContent = "Autodraft Runtime: keine aktive Hintergrundausführung.";
      return;
    }
    const lines = [];
    lines.push("Autodraft Runtime:");
    if (rt.selected_model) lines.push("model=" + String(rt.selected_model));
    else if (rt.requested_model) lines.push("requested_model=" + String(rt.requested_model));
    if (rt.timeout_s != null) lines.push("timeout_s=" + String(rt.timeout_s));
    if (rt.draft_strategy) lines.push("strategy=" + String(rt.draft_strategy));
    if (rt.draft_fallback_from) lines.push("fallback_from=" + String(rt.draft_fallback_from));
    if (rt.current_step) lines.push("step=" + String(rt.current_step));
    if (rt.current_detail) lines.push("detail=" + String(rt.current_detail));
    if (rt.updated_at) lines.push("updated_at=" + String(rt.updated_at));
    if (base.status) lines.push("task_status=" + String(base.status));
    box.textContent = lines.join(" | ");
  }

  function shouldPollAutodraftRuntime(task) {
    const base = (task && typeof task === "object") ? task : {};
    const runtime = (base.autodraft_runtime && typeof base.autodraft_runtime === "object") ? base.autodraft_runtime : null;
    if (runtime && runtime.running) return true;
    const status = String(base.status || "").toLowerCase();
    return status === "planned" || status === "running";
  }

  function stopAutodraftRuntimePolling() {
    if (autodraftRuntimePollTimer) {
      clearInterval(autodraftRuntimePollTimer);
      autodraftRuntimePollTimer = null;
    }
  }

  function startAutodraftRuntimePolling() {
    stopAutodraftRuntimePolling();
    autodraftRuntimePollTimer = setInterval(async () => {
      if (document.hidden) return;
      const taskId = String(selectedTaskId || "").trim();
      if (!taskId) {
        stopAutodraftRuntimePolling();
        return;
      }
      const cached = taskDetailById[taskId];
      if (!shouldPollAutodraftRuntime(cached)) {
        stopAutodraftRuntimePolling();
        return;
      }
      try {
        await loadTask(taskId);
      } catch (e) {
        stopAutodraftRuntimePolling();
        setStatus("Autodraft Runtime Refresh fehlgeschlagen: " + e.message, true);
      }
    }, 2500);
  }

  function setEvents(data) {
    if (!el("events")) return;
    const taskId = selectedTaskId || "";
    const itemsRaw = Array.isArray(data) ? data : ((data && data.items) || []);
    if (taskId) taskEventsById[taskId] = itemsRaw;
    const items = applyEventsFilter(itemsRaw);
    el("events").textContent = JSON.stringify(items, null, 2);
    const countBox = el("eventsCount");
    if (countBox) countBox.textContent = String(items.length) + "/" + String(itemsRaw.length);
    for (const item of items) {
      if (!item || item.event_type !== "task_pipeline_guard_blocked") continue;
      const payload = (item.payload && typeof item.payload === "object") ? item.payload : {};
      if (selectedTaskId) taskGuardById[selectedTaskId] = payload;
      setGuard(payload);
      break;
    }
    for (const item of items) {
      if (!item || item.event_type !== "task_applied") continue;
      const payload = item.payload || {};
      const safe = extractSafetyFromAny(payload);
      if (safe) {
        if (selectedTaskId) taskSafetyById[selectedTaskId] = safe;
        setSafety(safe);
        break;
      }
    }
    for (const item of items) {
      if (!item || item.event_type !== "task_knowledge_feedback") continue;
      const payload = (item.payload && typeof item.payload === "object") ? item.payload : {};
      const insight = {
        knowledge_ids: Array.isArray(payload.knowledge_ids) ? payload.knowledge_ids : [],
        latest: {
          ts: item.ts,
          actor: item.actor,
          ok: !!payload.ok,
          outcome: payload.outcome,
          updated: payload.updated,
          delta: payload.delta,
          error: payload.error,
          knowledge_ids: payload.knowledge_ids,
        },
      };
      if (selectedTaskId) taskKnowledgeById[selectedTaskId] = insight;
      setKnowledgeInsight(insight);
      break;
    }
  }

  function isSafetyEvent(item) {
    if (!item || typeof item !== "object") return false;
    const eventType = String(item.event_type || "").toLowerCase();
    if (eventType.includes("knowledge_feedback")) return false;
    if (eventType.includes("apply") || eventType.includes("autodraft")) return true;
    const payload = item.payload || {};
    return !!extractSafetyFromAny(payload);
  }

  function applyEventsFilter(items) {
    let out = Array.isArray(items) ? [...items] : [];
    const safetyOnly = !!(el("eventsSafetyOnly") && el("eventsSafetyOnly").checked);
    const latestApply = !!(el("eventsLatestApply") && el("eventsLatestApply").checked);

    if (safetyOnly) {
      out = out.filter((item) => isSafetyEvent(item));
    }

    if (latestApply) {
      let latestApplyIdx = -1;
      for (let i = 0; i < out.length; i++) {
        const et = String((out[i] && out[i].event_type) || "").toLowerCase();
        if (et === "task_applied" || et.includes("apply")) {
          latestApplyIdx = i;
          break;
        }
      }
      if (latestApplyIdx >= 0) {
        const latestTs = out[latestApplyIdx].ts || "";
        out = out.filter((item) => String(item.ts || "") >= String(latestTs));
      }
    }
    return out;
  }

  function refreshEventsViewFromCache() {
    const taskId = selectedTaskId || "";
    const raw = taskId ? (taskEventsById[taskId] || []) : [];
    const countBox = el("eventsCount");
    if (!el("events")) return;
    const filtered = applyEventsFilter(raw);
    el("events").textContent = JSON.stringify(filtered, null, 2);
    if (countBox) countBox.textContent = String(filtered.length) + "/" + String(raw.length);
  }

  function normalizeBool(v) {
    if (v === true) return true;
    if (v === false) return false;
    return null;
  }

  function extractSafetyFromAny(data) {
    if (!data || typeof data !== "object") return null;

    if (data.result && typeof data.result === "object") {
      const r = data.result;
      const gateOk = normalizeBool(r.gate && r.gate.ok);
      const preflightOk = normalizeBool(r.preflight && r.preflight.ok);
      const verifyOk = normalizeBool(r.verify_target && r.verify_target.ok);
      const verifyRuntimeOk = normalizeBool(r.verify_runtime && r.verify_runtime.ok);
      const verifyRuntimeWarnings = Array.isArray(r.verify_runtime && r.verify_runtime.warnings)
        ? (r.verify_runtime.warnings || []).length
        : 0;
      const rollbackTriggered = !!(r.rollback && typeof r.rollback === "object");
      const rollbackOk = rollbackTriggered ? normalizeBool(r.rollback.ok) : null;
      return {
        gate_ok: gateOk,
        preflight_ok: preflightOk,
        verify_target_ok: verifyOk,
        verify_runtime_ok: verifyRuntimeOk,
        verify_runtime_warnings: verifyRuntimeWarnings,
        verify_runtime: (r.verify_runtime && typeof r.verify_runtime === "object") ? r.verify_runtime : null,
        rollback_triggered: rollbackTriggered,
        rollback_ok: rollbackOk,
        gate: (r.gate && typeof r.gate === "object") ? r.gate : null,
        preflight: (r.preflight && typeof r.preflight === "object") ? r.preflight : null,
        rollback: rollbackTriggered ? r.rollback : null,
      };
    }

    if (data.safe_apply && typeof data.safe_apply === "object") {
      return data.safe_apply;
    }
    if (typeof data.gate_ok === "boolean" || typeof data.preflight_ok === "boolean") {
      return data;
    }
    return null;
  }

  function dotClass(v, neutralAsWarn = true) {
    if (v === true) return "ok";
    if (v === false) return "err";
    return neutralAsWarn ? "warn" : "ok";
  }

  function buildSafetyPill(label, value, neutralText = "n/a") {
    let txt = neutralText;
    if (value === true) txt = "ok";
    if (value === false) txt = "fail";
    const cls = dotClass(value, true);
    return (
      "<span class=\"agent-safety-pill\">"
      + "<span class=\"agent-safety-dot " + cls + "\"></span>"
      + escapeHtml(label + ": " + txt)
      + "</span>"
    );
  }

  function setSafety(safe) {
    const box = el("safety");
    if (!box) return;
    if (!safe || typeof safe !== "object") {
      box.innerHTML = "Safe-Apply: keine Daten.";
      return;
    }

    const gateOk = normalizeBool(safe.gate_ok);
    const preflightOk = normalizeBool(safe.preflight_ok);
    const verifyOk = normalizeBool(safe.verify_target_ok);
    const verifyRuntimeOk = normalizeBool(safe.verify_runtime_ok);
    const rollbackTriggered = !!safe.rollback_triggered;
    const rollbackOk = rollbackTriggered ? normalizeBool(safe.rollback_ok) : null;
    const rollbackLabel = rollbackTriggered ? "Rollback" : "Rollback (nicht noetig)";
    const rollbackValue = rollbackTriggered ? rollbackOk : null;

    const row = (
      "<div class=\"agent-safety-row\">"
      + buildSafetyPill("Gate", gateOk)
      + buildSafetyPill("Preflight", preflightOk)
      + buildSafetyPill("Verify", verifyOk)
      + buildSafetyPill("Runtime", verifyRuntimeOk)
      + buildSafetyPill(rollbackLabel, rollbackValue, rollbackTriggered ? "n/a" : "-")
      + "</div>"
    );

    const meta = [];
    if (safe.gate && typeof safe.gate === "object") {
      if (safe.gate.risk_profile) meta.push("risk_profile=" + safe.gate.risk_profile);
      if (safe.gate.risk_level) meta.push("risk_level=" + safe.gate.risk_level);
      if (safe.gate.risk_score !== undefined) meta.push("risk_score=" + String(safe.gate.risk_score));
      if (safe.gate.replacements !== undefined) meta.push("replacements=" + String(safe.gate.replacements));
      if (safe.gate.diff_lines !== undefined) meta.push("diff_lines=" + String(safe.gate.diff_lines));
    }
    if (safe.preflight && typeof safe.preflight === "object" && safe.preflight.ext) {
      meta.push("ext=" + String(safe.preflight.ext));
    }
    if (safe.verify_runtime_warnings !== undefined) {
      meta.push("runtime_warnings=" + String(safe.verify_runtime_warnings));
    }
    if (rollbackTriggered && safe.rollback && typeof safe.rollback === "object" && safe.rollback.error) {
      meta.push("rollback_error=" + String(safe.rollback.error));
    }
    const metaLine = meta.length
      ? "<div class=\"agent-safety-meta\">" + escapeHtml(meta.join(" | ")) + "</div>"
      : "";

    box.innerHTML = row + metaLine;
  }

  function parseKnowledgeIdsFromNote(note) {
    const raw = String(note || "");
    const m = raw.match(/knowledge_ids\s*=\s*([0-9,\s]+)/i);
    if (!m || !m[1]) return [];
    const ids = m[1]
      .split(",")
      .map((x) => Number((x || "").trim()))
      .filter((n) => Number.isFinite(n) && n > 0);
    return Array.from(new Set(ids)).sort((a, b) => a - b);
  }

  function parseResolverField(note, fieldName) {
    const raw = String(note || "");
    const safeName = String(fieldName || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const m = raw.match(new RegExp(safeName + "\\s*=\\s*([^|]+)", "i"));
    if (!m || !m[1]) return [];
    return m[1]
      .split(",")
      .map((x) => String(x || "").trim())
      .filter((x) => !!x);
  }

  function extractGoalContext(data) {
    if (!data || typeof data !== "object") return null;
    const ctx = (data.goal_context && typeof data.goal_context === "object") ? data.goal_context : null;
    const note = String(data.note || "");
    if (ctx) return ctx;
    const languageHints = parseResolverField(note, "resolver_languages");
    const moduleHints = parseResolverField(note, "resolver_modules");
    const verifyHints = parseResolverField(note, "resolver_verify");
    if (!languageHints.length && !moduleHints.length && !verifyHints.length) return null;
    return {
      language_hints: languageHints,
      module_hints: moduleHints,
      verify_hints: verifyHints,
      file_path: data.file_path || "",
      verify_root: data.verify_root || "",
    };
  }

  function setGoalContext(ctx) {
    const box = el("goalContext");
    if (!box) return;
    if (!ctx || typeof ctx !== "object") {
      box.innerHTML = "Goal Context: keine Daten.";
      return;
    }
    const languageHints = Array.isArray(ctx.language_hints) ? ctx.language_hints : [];
    const moduleHints = Array.isArray(ctx.module_hints) ? ctx.module_hints : [];
    const topicHints = Array.isArray(ctx.topic_hints) ? ctx.topic_hints : [];
    const verifyHints = Array.isArray(ctx.verify_hints) ? ctx.verify_hints : [];
    const sandboxLanguages = Array.isArray(ctx.sandbox_languages) ? ctx.sandbox_languages : [];
    const row = (
      "<div class=\"agent-goal-context-row\">"
      + "<span class=\"agent-goal-context-pill\">Lang: " + escapeHtml(languageHints.length ? languageHints.join(", ") : "-") + "</span>"
      + "<span class=\"agent-goal-context-pill\">Module: " + escapeHtml(moduleHints.length ? moduleHints.join(", ") : "-") + "</span>"
      + "<span class=\"agent-goal-context-pill\">Verify: " + escapeHtml(verifyHints.length ? verifyHints.join(", ") : "-") + "</span>"
      + "</div>"
    );
    const meta = [];
    if (topicHints.length) meta.push("topics=" + topicHints.join(", "));
    if (sandboxLanguages.length) meta.push("sandbox=" + sandboxLanguages.join(", "));
    if (ctx.file_path) meta.push("file=" + String(ctx.file_path));
    if (ctx.verify_root) meta.push("verify_root=" + String(ctx.verify_root));
    if (ctx.require_verified_apply !== undefined) meta.push("require_verified_apply=" + String(!!ctx.require_verified_apply));
    const metaLine = meta.length
      ? "<div class=\"agent-goal-context-meta\">" + escapeHtml(meta.join(" | ")) + "</div>"
      : "";
    box.innerHTML = row + metaLine;
  }

  function extractPipelineGuard(data) {
    if (!data || typeof data !== "object") return null;
    if (data.pipeline && data.pipeline.guard && typeof data.pipeline.guard === "object") {
      return data.pipeline.guard;
    }
    if (data.guard && typeof data.guard === "object") {
      return data.guard;
    }
    return null;
  }

  function buildGuardText(guard) {
    if (!guard || typeof guard !== "object") return "Pipeline Guard: keine Daten.";
    if (guard.ok) {
      const parts = [];
      if (guard.verify_root) parts.push("verify_root=" + guard.verify_root);
      if (guard.file_path) parts.push("file=" + guard.file_path);
      return "Pipeline Guard: ok" + (parts.length ? " | " + parts.join(" | ") : "");
    }
    const parts = [];
    if (guard.reason) parts.push("reason=" + String(guard.reason));
    if (guard.file_path) parts.push("file=" + String(guard.file_path));
    if (guard.verify_root) parts.push("verify_root=" + String(guard.verify_root));
    if (guard.error) parts.push("error=" + String(guard.error));
    return "Pipeline Guard blockiert" + (parts.length ? " | " + parts.join(" | ") : "");
  }

  function setGuard(guard) {
    const box = el("guard");
    const applyBtn = el("guardApplyVerifyBtn");
    if (!box) return;
    if (!guard || typeof guard !== "object") {
      box.innerHTML = "Pipeline Guard: keine Daten.";
      if (applyBtn) applyBtn.disabled = true;
      return;
    }
    const tone = guard.ok ? "ok" : "err";
    const text = buildGuardText(guard);
    const canSuggestVerify =
      !guard.ok
      && String(guard.reason || "").toLowerCase().includes("verify_root")
      && !!String(guard.file_path || "").trim();
    if (applyBtn) applyBtn.disabled = !canSuggestVerify;
    box.innerHTML =
      "<div class=\"agent-guard-row\">"
      + "<span class=\"agent-guard-dot " + tone + "\"></span>"
      + "<span>" + escapeHtml(text) + "</span>"
      + "</div>";
  }

  function buildPostApplyReviewText(review) {
    if (!review || typeof review !== "object") return "Post-Apply Review: keine Daten.";
    if (review.skipped) return "Post-Apply Review: " + String(review.reason || "keine Daten");
    const parts = [];
    if (review.state) parts.push("state=" + String(review.state));
    if (review.failure_class) parts.push("class=" + String(review.failure_class));
    if (review.file_path) parts.push("file=" + String(review.file_path));
    if (review.verify_root) parts.push("verify_root=" + String(review.verify_root));
    if (review.verify_root_covers_file !== undefined) parts.push("verify_cover=" + (review.verify_root_covers_file ? "yes" : "no"));
    if (review.error_hint) parts.push("error_hint=" + String(review.error_hint));
    if (review.pre_apply_baseline_present !== undefined) parts.push("baseline=" + (review.pre_apply_baseline_present ? "yes" : "no"));
    if (review.addressed_preexisting_issue !== undefined) parts.push("preexisting_issue=" + (review.addressed_preexisting_issue ? "yes" : "no"));
    if (review.baseline_historical_matching_failures !== undefined) parts.push("baseline_match=" + String(review.baseline_historical_matching_failures));
    if (review.historical_matching_failures !== undefined) parts.push("historical_match=" + String(review.historical_matching_failures));
    if (review.newer_matching_failures !== undefined) parts.push("newer_match=" + String(review.newer_matching_failures));
    if (Array.isArray(review.sandbox_languages) && review.sandbox_languages.length) parts.push("sandbox=" + review.sandbox_languages.join(","));
    return "Post-Apply Review: " + parts.join(" | ");
  }

  function setPostApplyReview(review) {
    const box = el("postApply");
    if (!box) return;
    box.textContent = buildPostApplyReviewText(review);
  }

  function extractKnowledgeInsight(data) {
    if (!data || typeof data !== "object") return null;
    const base = (data.task && typeof data.task === "object") ? data.task : data;
    const idsDirect = Array.isArray(base.knowledge_ids) ? base.knowledge_ids : [];
    const idsFromNote = parseKnowledgeIdsFromNote(base.note || "");
    const ids = Array.from(new Set([...(idsDirect || []), ...(idsFromNote || [])]))
      .filter((x) => Number.isFinite(Number(x)))
      .map((x) => Number(x))
      .sort((a, b) => a - b);

    const latest =
      (base.knowledge_feedback_latest && typeof base.knowledge_feedback_latest === "object")
        ? base.knowledge_feedback_latest
        : ((data.knowledge_feedback && typeof data.knowledge_feedback === "object") ? data.knowledge_feedback : null);

    const items = Array.isArray(base.knowledge_items)
      ? base.knowledge_items
      : ((base.knowledge && Array.isArray(base.knowledge.items)) ? base.knowledge.items : []);
    const retrievalMode =
      (base.knowledge && typeof base.knowledge === "object" && base.knowledge.retrieval_mode)
        ? base.knowledge.retrieval_mode
        : "";
    if (!ids.length && !latest && !items.length) return null;
    return { knowledge_ids: ids, latest, items, retrieval_mode: retrievalMode };
  }

  function setKnowledgeInsight(insight) {
    const box = el("knowledge");
    if (!box) return;
    if (!insight || typeof insight !== "object") {
      box.innerHTML = "Knowledge: keine Daten.";
      return;
    }

    const ids = Array.isArray(insight.knowledge_ids) ? insight.knowledge_ids : [];
    const latest = (insight.latest && typeof insight.latest === "object") ? insight.latest : null;
    const items = Array.isArray(insight.items) ? insight.items : [];
    const deltaNum = latest && latest.delta !== undefined && latest.delta !== null ? Number(latest.delta) : null;
    const deltaStr = (deltaNum !== null && Number.isFinite(deltaNum))
      ? ((deltaNum >= 0 ? "+" : "") + deltaNum.toFixed(3))
      : "n/a";

    const row = (
      "<div class=\"agent-knowledge-row\">"
      + "<span class=\"agent-knowledge-pill\">IDs: " + escapeHtml(ids.length ? ids.join(", ") : "-") + "</span>"
      + "<span class=\"agent-knowledge-pill\">Outcome: " + escapeHtml((latest && latest.outcome) ? String(latest.outcome) : "noch keins") + "</span>"
      + "<span class=\"agent-knowledge-pill\">Delta: " + escapeHtml(deltaStr) + "</span>"
      + "<span class=\"agent-knowledge-pill\">Updated: " + escapeHtml(String((latest && latest.updated !== undefined) ? latest.updated : "0")) + "</span>"
      + "</div>"
    );

    const meta = [];
    if (insight.retrieval_mode) meta.push("retrieval=" + String(insight.retrieval_mode));
    if (latest && latest.ts) meta.push("ts=" + String(latest.ts));
    if (latest && latest.actor) meta.push("actor=" + String(latest.actor));
    if (latest && latest.error) meta.push("error=" + String(latest.error));
    if (items.length) {
      const ranked = items.slice(0, 3).map((it) => {
        const title = String((it && it.title) || "-");
        const rank = Number((it && it.rank_score) || 0).toFixed(2);
        const sandbox = (it && it.sandbox_latest && typeof it.sandbox_latest === "object") ? it.sandbox_latest : null;
        let suffix = "rank=" + rank;
        if (sandbox) {
          suffix += " | sb=" + String(sandbox.language || "?") + ":" + (sandbox.passed ? "pass" : "fail");
          if (sandbox.failure_class) suffix += ":" + String(sandbox.failure_class);
        }
        return title + " (" + suffix + ")";
      });
      meta.push("top=" + ranked.join(" || "));
    }
    const metaLine = meta.length
      ? "<div class=\"agent-knowledge-meta\">" + escapeHtml(meta.join(" | ")) + "</div>"
      : "";

    box.innerHTML = row + metaLine;
  }

  function setSimpleOutput(data) {
    if (!el("simpleOutput")) return;
    if (typeof data === "string") {
      el("simpleOutput").textContent = data;
      return;
    }
    el("simpleOutput").textContent = JSON.stringify(data, null, 2);
  }

  function setQueueOutput(data) {
    if (!el("queueOutput")) return;
    if (typeof data === "string") {
      el("queueOutput").textContent = data;
      return;
    }
    el("queueOutput").textContent = JSON.stringify(data, null, 2);
  }

  function setPreviewText(idName, text) {
    const node = el(idName);
    if (!node) return;
    node.textContent = String(text || "");
  }

  function renderAgentPreview(task) {
    const meta = el("previewMeta");
    const oldNode = el("previewOld");
    const newNode = el("previewNew");
    const diffNode = el("previewDiff");
    if (!meta || !oldNode || !newNode || !diffNode) return;
    if (!task || typeof task !== "object") {
      meta.textContent = "Keine Änderung ausgewählt.";
      setPreviewText("previewOld", "Noch keine Daten.");
      setPreviewText("previewNew", "Noch keine Daten.");
      setPreviewText("previewDiff", "Noch keine Daten.");
      return;
    }
    const filePath = String(task.file_path || "-");
    const status = String(task.status || "-");
    const proposalId = String(task.proposal_id || "").trim();
    meta.textContent =
      "Datei: " + filePath
      + " | Status: " + status
      + (proposalId ? (" | Proposal: " + proposalId) : "");
    setPreviewText("previewOld", String(task.find_text || "") || "Noch kein ALT-Ausschnitt vorhanden.");
    setPreviewText("previewNew", String(task.replace_text || "") || "Noch kein NEU-Ausschnitt vorhanden.");
    setPreviewText("previewDiff", String(task.proposal_diff_preview || "") || "Noch keine Diff-Vorschau vorhanden.");
  }

  async function syncPreviewFromQueueSelection() {
    const item = findQueueItemById(selectedQueueId);
    if (!item) {
      renderAgentPreview(null);
      return;
    }
    const taskId = String(item.task_id || "").trim();
    if (!taskId) {
      const meta = el("previewMeta");
      if (meta) meta.textContent = "Goal: " + String(item.goal || "-") + " | Noch kein Task/Draft verknüpft.";
      setPreviewText("previewOld", "Noch kein Task verknüpft.");
      setPreviewText("previewNew", "Noch kein Draft erzeugt.");
      setPreviewText("previewDiff", "Noch keine Diff-Vorschau vorhanden.");
      return;
    }
    if (taskDetailById[taskId]) {
      renderAgentPreview(taskDetailById[taskId]);
      return;
    }
    if (previewLoadingTaskIds[taskId]) return;
    previewLoadingTaskIds[taskId] = true;
    const meta = el("previewMeta");
    if (meta) meta.textContent = "Lade Vorschau für Task " + taskId + "...";
    try {
      await loadTask(taskId);
    } catch (e) {
      if (meta) meta.textContent = "Vorschau laden fehlgeschlagen: " + e.message;
      setPreviewText("previewOld", "Fehler beim Laden.");
      setPreviewText("previewNew", "Fehler beim Laden.");
      setPreviewText("previewDiff", "Fehler beim Laden.");
    } finally {
      delete previewLoadingTaskIds[taskId];
    }
  }

  function parseQueueGoals() {
    const raw = String((el("queueGoals") && el("queueGoals").value) || "");
    return raw
      .split(/\r?\n/g)
      .map((line) => line.trim())
      .filter((line) => !!line);
  }

  function normalizeQueueStatus(status) {
    const s = String(status || "").toLowerCase();
    if (s === "queued") return "queued";
    if (s === "running") return "running";
    if (s === "done") return "applied";
    if (s === "failed") return "failed";
    if (s === "canceled") return "canceled";
    return "unknown";
  }

  function currentQueueFilter() {
    const v = String((el("queueFilter") && el("queueFilter").value) || "active").toLowerCase();
    if (["queued", "running", "done", "failed", "canceled", "all", "active"].includes(v)) return v;
    return "active";
  }

  function applyQueueFilter(items) {
    const rows = Array.isArray(items) ? items : [];
    const f = currentQueueFilter();
    if (f === "active") {
      return rows.filter((item) => {
        const st = String((item && item.status) || "").toLowerCase();
        return st === "queued" || st === "running" || st === "failed";
      });
    }
    if (f === "all") return rows;
    return rows.filter((item) => String((item && item.status) || "").toLowerCase() === f);
  }

  function findQueueItemById(queueId) {
    const qid = String(queueId || "").trim();
    if (!qid) return null;
    return (queueItemsCache || []).find((item) => String(item.queue_id || "") === qid) || null;
  }

  function setSelectedQueue(queueId) {
    selectedQueueId = String(queueId || "").trim();
    renderQueueDetail();
    void syncPreviewFromQueueSelection();
    const list = el("queueList");
    if (!list) return;
    const rows = list.querySelectorAll(".agent-task-item");
    rows.forEach((row) => {
      if (String(row.dataset.queueId || "") === selectedQueueId) row.classList.add("active");
      else row.classList.remove("active");
    });
  }

  function renderQueueDetail() {
    const box = el("queueDetail");
    if (!box) return;
    const item = findQueueItemById(selectedQueueId);
    const runtime = (queueStatusCache && queueStatusCache.runtime && typeof queueStatusCache.runtime === "object") ? queueStatusCache.runtime : {};
    if (!item) {
      box.textContent = "Kein Queue-Item ausgewählt.";
      const openBtn = el("queueOpenTaskBtn");
      if (openBtn) openBtn.disabled = true;
      return;
    }
    const lines = [];
    lines.push("queue_id: " + String(item.queue_id || "-"));
    lines.push("goal: " + String(item.goal || "-"));
    lines.push("status: " + String(item.status || "-"));
    lines.push("phase: " + String(item.phase || "ship"));
    lines.push("tries: " + String(item.attempts || 0) + "/" + String(item.max_attempts || 1));
    if (item.task_id) lines.push("task_id: " + String(item.task_id));
    if (String(runtime.current_queue_id || "") === String(item.queue_id || "")) {
      if (runtime.current_task_id) lines.push("current_task_id: " + String(runtime.current_task_id));
      if (runtime.current_step) lines.push("current_step: " + String(runtime.current_step));
      if (runtime.current_detail) lines.push("current_detail: " + String(runtime.current_detail));
      if (runtime.current_file_path) lines.push("current_file: " + String(runtime.current_file_path));
    }
    if (item.last_error) lines.push("last_error: " + String(item.last_error));
    if (item.started_at) lines.push("started_at: " + String(item.started_at));
    if (item.finished_at) lines.push("finished_at: " + String(item.finished_at));
    box.textContent = lines.join("\n");
    const openBtn = el("queueOpenTaskBtn");
    const effectiveTaskId = String(item.task_id || runtime.current_task_id || "").trim();
    if (openBtn) openBtn.disabled = !effectiveTaskId;
  }

  function setQueueProgress(items, statusRes) {
    const box = el("queueProgress");
    if (!box) return;
    const rows = Array.isArray(items) ? items : [];
    const count = (name) => rows.filter((x) => String((x && x.status) || "").toLowerCase() === name).length;
    const queued = count("queued");
    const running = count("running");
    const done = count("done");
    const failed = count("failed");
    const canceled = count("canceled");
    const runtime = (statusRes && statusRes.runtime && typeof statusRes.runtime === "object") ? statusRes.runtime : {};
    const currentGoal = String(runtime.current_goal || "").trim();
    const currentStep = String(runtime.current_step || "").trim();
    const currentDetail = String(runtime.current_detail || "").trim();
    const currentTaskId = String(runtime.current_task_id || "").trim();
    const currentFilePath = String(runtime.current_file_path || "").trim();
    const paused = !!runtime.paused;
    const maxConsec = Number((statusRes && statusRes.max_consecutive_failures) || 0);
    const worker = runtime.running ? "worker=running" : "worker=idle";
    const pauseTag = paused ? " | paused=yes" : "";
    const consec = Number(runtime.consecutive_failures || 0);
    const consecTag = " | consec_fail=" + consec + (maxConsec > 0 ? ("/" + maxConsec) : "");
    const current = currentGoal ? (" | current=" + currentGoal) : "";
    const live = buildQueueLiveStatus({
      step: currentStep,
      detail: currentDetail,
      taskId: currentTaskId,
      filePath: currentFilePath,
    });
    box.textContent =
      "Queue: done=" + done
      + " | failed=" + failed
      + " | queued=" + queued
      + " | running=" + running
      + " | canceled=" + canceled
      + " | " + worker
      + pauseTag
      + consecTag
      + current
      + (live ? ("\nLive: " + live) : "");
    renderQueuePipeline(runtime);
  }

  function buildQueueLiveStatus(info) {
    const step = String((info && info.step) || "").trim().toLowerCase();
    const detail = String((info && info.detail) || "").trim();
    const taskId = String((info && info.taskId) || "").trim();
    const filePath = String((info && info.filePath) || "").trim();
    const labels = {
      planning: "Analysiert Goal und sucht passende Datei oder Task",
      task_created: "Task wurde erstellt",
      guard_check: "Prüft Verify-Gate und Voraussetzungen",
      knowledge_lookup: "Durchsucht Wissensbasis und gelernte Patterns",
      ollama_wait: "Wartet auf Ollama bzw. Modellantwort",
      proposal_create: "Erzeugt Proposal und Diff",
      proposal_retry: "Versucht strengeren Draft",
      draft_ready: "Draft ist bereit",
      draft_done: "Draft-Phase abgeschlossen",
      approve: "Übernimmt Freigabe",
      apply: "Wendet Änderung an und verifiziert",
      retry_wait: "Bereitet neuen Versuch vor",
      failed: "Lauf fehlgeschlagen",
      done: "Lauf abgeschlossen",
    };
    const parts = [];
    if (labels[step]) parts.push(labels[step]);
    else if (step) parts.push(step);
    if (detail && (!labels[step] || detail.toLowerCase() !== labels[step].toLowerCase())) parts.push(detail);
    if (filePath) parts.push("datei=" + filePath);
    if (taskId) parts.push("task=" + taskId);
    return parts.join(" | ");
  }

  function renderQueuePipeline(runtime) {
    const box = el("queuePipeline");
    if (!box) return;
    const currentStep = String((runtime && runtime.current_step) || "").trim().toLowerCase();
    const currentDetail = String((runtime && runtime.current_detail) || "").trim();
    const currentFilePath = String((runtime && runtime.current_file_path) || "").trim();
    const currentTaskId = String((runtime && runtime.current_task_id) || "").trim();
    const running = !!(runtime && runtime.running);
    const errored = currentStep === "failed";
    const steps = [
      { key: "planning", label: "Planung", wait: "warte" },
      { key: "knowledge", label: "Knowledge", wait: "warte" },
      { key: "ollama", label: "Ollama", wait: "warte" },
      { key: "draft", label: "Draft", wait: "warte" },
      { key: "apply", label: "Apply", wait: "warte" },
      { key: "done", label: "Done", wait: "warte" },
    ];
    const map = {
      planning: "planning",
      task_created: "planning",
      guard_check: "planning",
      knowledge_lookup: "knowledge",
      ollama_wait: "ollama",
      proposal_create: "draft",
      proposal_retry: "draft",
      draft_ready: "draft",
      draft_done: "draft",
      approve: "apply",
      apply: "apply",
      retry_wait: "apply",
      failed: "apply",
      done: "done",
    };
    const currentGroup = map[currentStep] || "";
    const activeIndex = steps.findIndex((step) => step.key === currentGroup);
    const html = steps.map((step, index) => {
      let cls = "agent-pipeline-step is-waiting";
      let state = step.wait;
      if (activeIndex >= 0 && index < activeIndex) {
        cls = "agent-pipeline-step is-done";
        state = "ok";
      }
      if (activeIndex >= 0 && index === activeIndex) {
        cls = "agent-pipeline-step is-active";
        state = errored ? "fehler" : (running ? "aktiv" : "bereit");
      }
      if (step.key === "done" && currentStep === "done") {
        cls = "agent-pipeline-step is-done";
        state = "ok";
      }
      if (errored && step.key === "apply") {
        cls = "agent-pipeline-step is-error";
        state = "fehler";
      }
      return "<div class=\"" + cls + "\"><strong>" + escapeHtml(step.label) + "</strong><span>" + escapeHtml(state) + "</span></div>";
    }).join("");
    const captionParts = [];
    if (currentDetail) captionParts.push(currentDetail);
    if (currentFilePath) captionParts.push("datei=" + currentFilePath);
    if (currentTaskId) captionParts.push("task=" + currentTaskId);
    const caption = captionParts.length ? captionParts.join(" | ") : "Keine aktive Pipeline.";
    box.innerHTML =
      "<div class=\"agent-pipeline-track\">" + html + "</div>"
      + "<div class=\"agent-pipeline-caption\">" + escapeHtml(caption) + "</div>";
  }

  function canRetryQueueItem(item) {
    const st = String((item && item.status) || "").toLowerCase();
    return st === "failed" || st === "canceled";
  }

  function renderQueueList(items, runtime) {
    const list = el("queueList");
    if (!list) return;
    const rowsAll = Array.isArray(items) ? items : [];
    const rows = applyQueueFilter(rowsAll);
    if (!rows.length) {
      list.textContent = "Keine Queue-Items.";
      return;
    }

    const currentQueueId = String((runtime && runtime.current_queue_id) || "");
    list.innerHTML = "";
    rows.forEach((item) => {
      const queueId = String(item.queue_id || "");
      const goal = String(item.goal || "-");
      const phase = String(item.phase || "ship");
      const attempts = Number(item.attempts || 0);
      const maxAttempts = Number(item.max_attempts || 1);
      const status = String(item.status || "unknown");
      const row = document.createElement("div");
      const isActive = (queueId && queueId === selectedQueueId) || (!selectedQueueId && queueId && queueId === currentQueueId);
      row.className = "agent-task-item" + (isActive ? " active" : "");
      row.dataset.queueId = queueId;

      const left = document.createElement("div");
      left.className = "agent-task-main";
      left.textContent = goal + " | phase=" + phase + " | tries=" + attempts + "/" + maxAttempts;

      const right = document.createElement("div");
      right.style.display = "inline-flex";
      right.style.gap = "6px";
      right.style.alignItems = "center";

      const pill = document.createElement("span");
      pill.className = "agent-status-pill status-" + normalizeQueueStatus(status);
      pill.textContent = status;
      right.appendChild(pill);

      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "agent-queue-retry-btn";
      retryBtn.dataset.queueRetry = queueId;
      retryBtn.textContent = "Retry";
      retryBtn.disabled = !canRetryQueueItem(item);
      right.appendChild(retryBtn);

      row.appendChild(left);
      row.appendChild(right);
      list.appendChild(row);
    });
  }

  function renderQueueFromCache() {
    renderQueueList(queueItemsCache, (queueStatusCache && queueStatusCache.runtime) || {});
    setQueueProgress(queueItemsCache, queueStatusCache || {});
    if (!selectedQueueId) {
      const runtime = (queueStatusCache && queueStatusCache.runtime) || {};
      const currentQueueId = String(runtime.current_queue_id || "");
      if (currentQueueId && findQueueItemById(currentQueueId)) {
        selectedQueueId = currentQueueId;
      } else if ((queueItemsCache || []).length > 0) {
        selectedQueueId = String(queueItemsCache[0].queue_id || "");
      }
    } else if (!findQueueItemById(selectedQueueId)) {
      selectedQueueId = (queueItemsCache || []).length ? String(queueItemsCache[0].queue_id || "") : "";
    }
    renderQueueDetail();
    void syncPreviewFromQueueSelection();
  }

  async function queueRetry(queueId) {
    const qid = String(queueId || "").trim();
    if (!qid) throw new Error("queue_id fehlt");
    const data = await api("/api/agent/queue/retry/" + encodeURIComponent(qid), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "dashboard-simple" }),
    });
    setStatus("Queue-Item requeued: " + qid);
    setQueueOutput(data);
    await queueRefresh();
  }

  async function queueRetryAllFailed() {
    const failed = (queueItemsCache || []).filter((item) => String((item && item.status) || "").toLowerCase() === "failed");
    if (!failed.length) {
      setStatus("Keine failed Queue-Items zum Retry.");
      return;
    }
    let okCount = 0;
    let failCount = 0;
    for (const item of failed) {
      const qid = String(item.queue_id || "");
      if (!qid) continue;
      try {
        await api("/api/agent/queue/retry/" + encodeURIComponent(qid), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ actor: "dashboard-simple" }),
        });
        okCount += 1;
      } catch (e) {
        failCount += 1;
      }
    }
    setStatus("Retry all failed: ok=" + okCount + " | failed=" + failCount, failCount > 0);
    await queueRefresh();
  }

  function startQueueAutoRefresh() {
    stopQueueAutoRefresh();
    queueAutoTimer = setInterval(async () => {
      if (document.hidden) return;
      try {
        await queueRefresh();
      } catch (e) {
        // keep silent; status already shown on manual actions
      }
    }, 3000);
  }

  function stopQueueAutoRefresh() {
    if (queueAutoTimer) {
      clearInterval(queueAutoTimer);
      queueAutoTimer = null;
    }
  }

  async function queueEnqueue() {
    const goals = parseQueueGoals();
    if (!goals.length) throw new Error("Bitte mindestens ein Goal eintragen (pro Zeile eins)");
    const data = await api("/api/agent/queue/enqueue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        goals,
        phase: "ship",
        max_attempts: 2,
        actor: "dashboard-simple",
      }),
    });
    setQueueOutput(data);
    setStatus("Queue befüllt: " + String(data.inserted || 0) + " Goals.");
    await queueRefresh();
  }

  async function queueStart() {
    const data = await api("/api/agent/queue/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "dashboard-simple" }),
    });
    setQueueOutput(data);
    setStatus("Queue gestartet.");
    await queueRefresh();
  }

  async function queueStop() {
    const data = await api("/api/agent/queue/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "dashboard-simple" }),
    });
    setQueueOutput(data);
    setStatus("Queue Stop angefordert.");
    await queueRefresh();
  }

  async function queueClear() {
    const data = await api("/api/agent/queue/clear", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "dashboard-simple" }),
    });
    setQueueOutput(data);
    setStatus("Wartende Queue-Items abgebrochen: " + String(data.canceled || 0));
    await queueRefresh();
  }

  async function queuePurge() {
    const data = await api("/api/agent/queue/purge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "dashboard-simple", include_queued: true }),
    });
    setQueueOutput(data);
    setStatus(
      "Queue geleert: deleted=" + String(data.deleted || 0) + " | canceled_first=" + String(data.canceled_first || 0)
    );
    await queueRefresh();
  }

  async function queueRefresh() {
    if (queueRefreshInFlight) return;
    queueRefreshInFlight = true;
    try {
      const [statusRes, itemsRes] = await Promise.all([
        api("/api/agent/queue/status"),
        api("/api/agent/queue/items?limit=20"),
      ]);
      queueItemsCache = Array.isArray(itemsRes.items) ? itemsRes.items : [];
      queueStatusCache = statusRes;
      renderQueueFromCache();
      setQueueOutput({
        status: statusRes,
        items: queueItemsCache,
        filter: currentQueueFilter(),
      });
    } finally {
      queueRefreshInFlight = false;
    }
  }

  function setSelfOutput(data) {
    const box = el("selfOutput");
    if (!box) return;
    box.textContent = JSON.stringify(data || {}, null, 2);
  }

  function currentSelfKindFilter() {
    return String((el("selfKindFilter") && el("selfKindFilter").value) || "").trim();
  }

  function currentSelfMinPriority() {
    const raw = String((el("selfMinPriority") && el("selfMinPriority").value) || "0").trim();
    const num = Number(raw);
    return Number.isFinite(num) ? num : 0;
  }

  function renderSelfSuggestions(items) {
    const list = el("selfList");
    if (!list) return;
    const rows = Array.isArray(items) ? items : [];
    if (!rows.length) {
      list.textContent = "Keine Self-Improvement-Vorschläge.";
      return;
    }
    list.innerHTML = "";
    rows.forEach((item, idx) => {
      const row = document.createElement("div");
      row.className = "agent-task-item";
      const history = (item.history_signal && typeof item.history_signal === "object") ? item.history_signal : {};

      const main = document.createElement("div");
      main.className = "agent-task-main";
      const priority = Number(item.priority || 0);
      const confidence = Number(item.confidence || 0).toFixed(2);
      const mainLabel =
        (idx + 1)
        + ". "
        + String(item.title || item.goal || "Vorschlag")
        + " | priority=" + priority
        + " | confidence=" + confidence
        + " | kind=" + String(item.kind || "-")
        + " | mode=" + String(item.suggestion_mode || "observe")
        + " | improvement=" + String(item.improvement_mode_label || item.improvement_mode || "-")
        + " | class=" + String(item.failure_class || ((item.evidence && item.evidence.failure_class) || "-"));
      main.textContent = mainLabel;
      if (item.direct_file_match) {
        const badge = document.createElement("span");
        badge.className = "agent-inline-badge direct";
        badge.textContent = "direkter Dateitreffer";
        main.appendChild(badge);
      }
      if (item.strategy_ready) {
        const badge = document.createElement("span");
        badge.className = "agent-inline-badge strategy";
        badge.textContent = "strategy-ready";
        main.appendChild(badge);
      }
      if (String(history.health || "").trim().toLowerCase() === "good") {
        const badge = document.createElement("span");
        badge.className = "agent-inline-badge good";
        badge.textContent = "health=good";
        main.appendChild(badge);
      }
      if (!item.auto_enqueue_recommended && item.auto_enqueue_reason) {
        const badge = document.createElement("span");
        badge.className = "agent-inline-badge manual";
        badge.textContent = "manuell";
        main.appendChild(badge);
      }

      const detail = document.createElement("div");
      detail.style.fontSize = "12px";
      detail.style.opacity = "0.92";
      detail.style.marginTop = "4px";
      const reason = String(item.reason || "-");
      const goal = String(item.goal || "-");
      detail.textContent =
        "Goal: " + goal
        + " | Grund: " + reason
        + (item.improvement_mode_description ? (" | Modus: " + String(item.improvement_mode_description)) : "")
        + (item.already_queued ? " | bereits in queue/aktiv" : "")
        + (item.auto_enqueue_recommended ? " | auto=empfohlen" : "")
        + (!item.auto_enqueue_recommended && item.auto_enqueue_reason ? (" | auto=nein: " + String(item.auto_enqueue_reason)) : "")
        + (!item.auto_enqueue_recommended && item.suggestion_mode === "suggest_build" ? " | erst als Ausbauidee pruefen" : "")
        + (!item.auto_enqueue_recommended && item.suggestion_mode === "observe" ? " | erst beobachten" : "");
      const evidence = (item.evidence && typeof item.evidence === "object") ? item.evidence : {};
      const evidenceParts = [];
      if (evidence.component) evidenceParts.push("component=" + String(evidence.component));
      if (evidence.failure_class) evidenceParts.push("failure_class=" + String(evidence.failure_class));
      if (evidence.function_hint) evidenceParts.push("function=" + String(evidence.function_hint));
      if (evidence.source_signal) evidenceParts.push("source=" + String(evidence.source_signal));
      if (evidence.target) evidenceParts.push("target=" + String(evidence.target));
      if (evidence.verify_root) evidenceParts.push("verify_root=" + String(evidence.verify_root));
      if (evidence.last_error) evidenceParts.push("last_error=" + String(evidence.last_error));
      if (evidence.root_cause_hint) evidenceParts.push("root_cause=" + String(evidence.root_cause_hint));
      if (evidence.language) evidenceParts.push("language=" + String(evidence.language));
      if (evidence.pass_rate !== undefined) evidenceParts.push("pass_rate=" + String(evidence.pass_rate));
      if (evidence.failed_count !== undefined) evidenceParts.push("failed_count=" + String(evidence.failed_count));
      if (evidence.incident_id !== undefined) evidenceParts.push("incident_id=" + String(evidence.incident_id));
      if (evidence.backup_count !== undefined) evidenceParts.push("backup_count=" + String(evidence.backup_count));
      if (history.health) evidenceParts.push("history_health=" + String(history.health));
      if (history.total !== undefined) evidenceParts.push("history_total=" + String(history.total));
      if (history.success_ratio !== undefined && history.success_ratio !== null) evidenceParts.push("history_success_ratio=" + String(history.success_ratio));
      if (history.source) evidenceParts.push("history_source=" + String(history.source));
      if (history.strategy_name) evidenceParts.push("strategy=" + String(history.strategy_name));

      row.appendChild(main);
      row.appendChild(detail);
      if (evidenceParts.length) {
        const evidenceRow = document.createElement("div");
        evidenceRow.style.fontSize = "11px";
        evidenceRow.style.opacity = "0.82";
        evidenceRow.style.marginTop = "3px";
        evidenceRow.textContent = "Evidence: " + evidenceParts.join(" | ");
        row.appendChild(evidenceRow);
      }
      list.appendChild(row);
    });
  }

  function renderSelfModeStats(stats) {
    const box = el("selfModeStats");
    if (!box) return;
    const data = (stats && typeof stats === "object") ? stats : {};
    const byMode = (data.by_mode && typeof data.by_mode === "object") ? data.by_mode : {};
    const byClass = (data.by_failure_class && typeof data.by_failure_class === "object") ? data.by_failure_class : {};
    const byStrategy = (data.by_strategy && typeof data.by_strategy === "object") ? data.by_strategy : {};
    const entries = Object.entries(byMode);
    if (!entries.length) {
      box.textContent = "Improvement-Modi: keine historischen Self-Improvement-Daten.";
      return;
    }
    const order = ["free_patch", "constrained_patch", "suggest_only"];
    entries.sort((a, b) => {
      const ai = order.indexOf(String(a[0]));
      const bi = order.indexOf(String(b[0]));
      const aw = ai === -1 ? 99 : ai;
      const bw = bi === -1 ? 99 : bi;
      return aw - bw || String(a[0]).localeCompare(String(b[0]));
    });
    const modeParts = entries.map(([mode, bucket]) => {
      const row = (bucket && typeof bucket === "object") ? bucket : {};
      return String(mode)
        + ": total=" + String(row.total || 0)
        + " | success=" + String(row.success_like || 0)
        + " | ratio=" + String(row.success_ratio ?? "-")
        + " | waiting=" + String(row.waiting_approval || 0)
        + " | done=" + String(row.done || 0)
        + " | failed=" + String(row.failed || 0)
        + " | planned=" + String(row.planned || 0);
    });
    const topClasses = Object.entries(byClass)
      .sort((a, b) => Number(b[1] && b[1].total || 0) - Number(a[1] && a[1].total || 0))
      .slice(0, 3)
      .map(([failureClass, bucket]) => {
        const row = (bucket && typeof bucket === "object") ? bucket : {};
        return String(failureClass)
          + ": total=" + String(row.total || 0)
          + " | ratio=" + String(row.success_ratio ?? "-")
          + " | mode=" + String(row.improvement_mode || "-");
      });
    const topStrategies = Object.entries(byStrategy)
      .sort((a, b) => Number(b[1] && b[1].total || 0) - Number(a[1] && a[1].total || 0))
      .slice(0, 2)
      .map(([name, bucket]) => {
        const row = (bucket && typeof bucket === "object") ? bucket : {};
        return String(name)
          + ": total=" + String(row.total || 0)
          + " | ratio=" + String(row.success_ratio ?? "-")
          + " | class=" + String(row.failure_class || "-");
      });
    box.textContent =
      "Improvement-Modi: " + modeParts.join(" || ")
      + (topClasses.length ? " || Klassen: " + topClasses.join(" || ") : "")
      + (topStrategies.length ? " || Strategien: " + topStrategies.join(" || ") : "");
  }

  function renderSelfRegressionSummary(summary) {
    const box = el("selfRegressionSummary");
    if (!box) return;
    const data = (summary && typeof summary === "object") ? summary : {};
    const count = Number(data.count || 0);
    if (!count) {
      box.textContent = "Regression-Summary: noch keine erfolgreichen Self-Improvement-Reviews.";
      return;
    }
    const byState = (data.by_state && typeof data.by_state === "object") ? data.by_state : {};
    const topStrategies = Object.entries((data.by_strategy && typeof data.by_strategy === "object") ? data.by_strategy : {})
      .sort((a, b) => Number((b[1] && b[1].total) || 0) - Number((a[1] && a[1].total) || 0))
      .slice(0, 3)
      .map(([name, bucket]) => {
        const row = (bucket && typeof bucket === "object") ? bucket : {};
        return String(name)
          + ": total=" + String(row.total || 0)
          + " | reduced=" + String(row.reduced || 0)
          + " | regressed=" + String(row.regressed || 0)
          + " | class=" + String(row.failure_class || "-");
      });
    box.textContent =
      "Regression-Summary: health=" + String(data.health || "unknown")
      + " | reviews=" + String(count)
      + " | baseline=" + String(data.baseline_ratio ?? "-")
      + " | verify=" + String(data.verify_ratio ?? "-")
      + " | reduced=" + String(data.same_error_reduced_ratio ?? "-")
      + " | regressed=" + String(data.same_error_regressed_ratio ?? "-")
      + " | sandbox=" + String(data.sandbox_observed_ratio ?? "-")
      + (Object.keys(byState).length ? " | states=" + Object.entries(byState).map(([k, v]) => String(k) + ":" + String(v)).join(",") : "")
      + (topStrategies.length ? " | top_strategies=" + topStrategies.join(" || ") : "");
  }

  async function loadSelfSuggestions() {
    const kind = currentSelfKindFilter();
    const minPriority = currentSelfMinPriority();
    const qs = new URLSearchParams({
      limit: "8",
      min_priority: String(minPriority),
    });
    if (kind) qs.set("kinds", kind);
    const data = await api("/api/agent/self_improve/suggestions?" + qs.toString());
    selfSuggestionsCache = Array.isArray(data.items) ? data.items : [];
    renderSelfSuggestions(selfSuggestionsCache);
    renderSelfModeStats(data.improvement_mode_stats);
    renderSelfRegressionSummary(data.regression_summary);
    setSelfOutput(data);
    setStatus("Self-Improvement-Vorschläge geladen: " + String(data.count || selfSuggestionsCache.length || 0));
  }

  async function enqueueSelfSuggestions(startQueue, manualConfirm) {
    const kind = currentSelfKindFilter();
    const minPriority = Math.max(80, currentSelfMinPriority());
    const data = await api("/api/agent/self_improve/enqueue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        actor: "dashboard",
        limit: 3,
        start_queue: !!startQueue,
        manual_confirm: !!manualConfirm,
        kinds: kind ? [kind] : [],
        min_priority: minPriority,
        min_confidence: 0.75,
      }),
    });
    selfSuggestionsCache = Array.isArray(data.items) ? data.items : selfSuggestionsCache;
    renderSelfSuggestions(selfSuggestionsCache);
    renderSelfModeStats(data.improvement_mode_stats);
    renderSelfRegressionSummary(data.regression_summary);
    const selectedItems = Array.isArray(data.items) ? data.items : [];
    const queuedItems = Array.isArray(data.queue && data.queue.items) ? data.queue.items : [];
    const started = !!(data.queue_start && data.queue_start.ok);
    const queueRuntime = (data.queue_start && data.queue_start.runtime && typeof data.queue_start.runtime === "object")
      ? data.queue_start.runtime
      : {};
    const feedback = {
      ok: !!data.ok,
      action: startQueue ? "top3_queue_start" : (manualConfirm ? "top3_manual_confirm" : "top3_queue"),
      phase: String(data.phase || "draft"),
      enqueued: Number(data.enqueued || 0),
      manual_confirm: !!data.manual_confirm,
      queue_started: startQueue ? started : null,
      selected_titles: selectedItems.map((item) => String(item.title || item.goal || "-")),
      selected_goals: selectedItems.map((item) => String(item.goal || "-")),
      skipped_existing: Array.isArray(data.skipped_existing) ? data.skipped_existing : [],
      skipped_active_class: Array.isArray(data.skipped_active_class) ? data.skipped_active_class : [],
      skipped_manual_confirm: Array.isArray(data.skipped_manual_confirm) ? data.skipped_manual_confirm : [],
      skipped_start_health: Array.isArray(data.skipped_start_health) ? data.skipped_start_health : [],
      queue_items: queuedItems,
      queue_runtime: startQueue ? {
        running: !!queueRuntime.running,
        paused: !!queueRuntime.paused,
        current_goal: String(queueRuntime.current_goal || ""),
      } : null,
      raw: data,
    };
    setSelfOutput(feedback);
    await queueRefresh();
    const enqueued = Number(data.enqueued || 0);
    const goalSummary = selectedItems.length
      ? selectedItems.map((item, idx) => (idx + 1) + ". " + String(item.title || item.goal || "-")).join(" | ")
      : "keine Ziele";
    const skippedSummary = Array.isArray(data.skipped_existing) && data.skipped_existing.length
      ? (" | skipped_existing=" + data.skipped_existing.length)
      : "";
    const skippedClassSummary = Array.isArray(data.skipped_active_class) && data.skipped_active_class.length
      ? (" | skipped_active_class=" + data.skipped_active_class.length)
      : "";
    const skippedManualSummary = Array.isArray(data.skipped_manual_confirm) && data.skipped_manual_confirm.length
      ? (" | manual_confirm_needed=" + data.skipped_manual_confirm.length)
      : "";
    const skippedStartHealthSummary = Array.isArray(data.skipped_start_health) && data.skipped_start_health.length
      ? (" | start_requires_good=" + data.skipped_start_health.length)
      : "";
    setStatus(
      "Self-Improvement: "
      + goalSummary
      + " | phase=" + String(data.phase || "draft")
      + " | enqueued=" + enqueued
      + skippedSummary
      + skippedClassSummary
      + skippedManualSummary
      + skippedStartHealthSummary
      + (manualConfirm ? " | mode=manual_confirm" : "")
      + (startQueue ? (" | queue_started=" + (started ? "yes" : "no")) : ""),
      !data.ok
    );
  }

  async function applySuggestedVerifyRoot() {
    const taskId = ((el("taskId").value || "").trim()) || selectedTaskId;
    if (!taskId) throw new Error("Kein Task ausgewaehlt");
    const guard = taskGuardById[taskId];
    if (!guard || typeof guard !== "object") throw new Error("Keine Guard-Daten verfuegbar");
    const filePath = String(guard.file_path || "").trim();
    if (!filePath) throw new Error("Guard enthaelt keinen file_path");
    const parts = filePath.replaceAll("\\", "/").split("/").filter((x) => !!x);
    const verifyRoot = parts.length > 1 ? parts.slice(0, -1).join("/") : ".";
    const data = await api("/api/agent/tasks/" + encodeURIComponent(taskId) + "/verify_root", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        verify_root: verifyRoot,
        actor: "dashboard",
      }),
    });
    if (el("verifyRoot")) el("verifyRoot").value = verifyRoot;
    if (el("filePath") && filePath) el("filePath").value = filePath;
    setDetail(data.task || data);
    setSelfOutput({
      ok: true,
      action: "verify_root_updated",
      task_id: taskId,
      verify_root: verifyRoot,
    });
    setStatus("Verify Root gesetzt: " + verifyRoot);
  }

  function setBackupOutput(data) {
    const box = el("backupOutput");
    if (!box) return;
    box.textContent = JSON.stringify(data || {}, null, 2);
  }

  function renderBackupSelect(items) {
    const select = el("backupSelect");
    if (!select) return;
    const rows = Array.isArray(items) ? items : [];
    select.innerHTML = "";
    const first = document.createElement("option");
    first.value = "";
    first.textContent = "Backup auswählen";
    select.appendChild(first);
    rows.forEach((item) => {
      const opt = document.createElement("option");
      opt.value = String(item.path || "");
      const created = String(item.created_at || "").trim();
      const filePath = String(item.file_path || item.goal || item.name || "");
      opt.textContent = (created ? (created + " | ") : "") + filePath;
      select.appendChild(opt);
    });
  }

  async function loadBackups() {
    const data = await api("/api/agent/backups?limit=50");
    backupItemsCache = Array.isArray(data.items) ? data.items : [];
    renderBackupSelect(backupItemsCache);
    setBackupOutput(data);
    setStatus("Backups geladen: " + String(data.count || backupItemsCache.length || 0));
  }

  async function reportBackupRestore() {
    const backupPath = String((el("backupSelect") && el("backupSelect").value) || "").trim();
    const reason = String((el("backupReason") && el("backupReason").value) || "").trim();
    const notes = String((el("backupNotes") && el("backupNotes").value) || "").trim();
    if (!backupPath) throw new Error("Bitte ein Backup auswählen");
    if (!reason) throw new Error("Bitte einen Restore-Grund eingeben");
    const data = await api("/api/agent/backup_restore/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        backup_path: backupPath,
        reason,
        notes,
        actor: "dashboard",
        auto_enqueue: true,
      }),
    });
    setBackupOutput(data);
    setSelfOutput({
      incident_id: data.incident_id,
      corrective_goal: data.corrective_goal,
      queue: data.queue,
      learning: data.learning,
    });
    await loadSelfSuggestions();
    await queueRefresh();
    setStatus("Backup-Restore analysiert. Korrekturziel erstellt" + (data.queue && data.queue.ok ? " und in Queue gelegt." : "."));
  }

  async function executeBackupRestore() {
    const backupPath = String((el("backupSelect") && el("backupSelect").value) || "").trim();
    const reason = String((el("backupReason") && el("backupReason").value) || "").trim();
    const notes = String((el("backupNotes") && el("backupNotes").value) || "").trim();
    if (!backupPath) throw new Error("Bitte ein Backup auswählen");
    if (!reason) throw new Error("Bitte einen Restore-Grund eingeben");
    const ok = window.confirm(
      "Dieses Backup jetzt wirklich zurückspielen?\n\n"
      + backupPath
      + "\n\nPhoenix überschreibt damit archivierte Projektdateien und erstellt davor noch ein Sicherheits-Backup."
    );
    if (!ok) {
      setStatus("Backup-Restore abgebrochen.");
      return;
    }
    const data = await api("/api/agent/backup_restore/execute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        backup_path: backupPath,
        reason,
        notes,
        actor: "dashboard",
        auto_enqueue: true,
      }),
    });
    setBackupOutput(data);
    setSelfOutput({
      incident_id: data.incident_id,
      corrective_goal: data.corrective_goal,
      queue: data.queue,
      learning: data.learning,
      restore: data.restore,
    });
    await loadBackups();
    await loadSelfSuggestions();
    await queueRefresh();
    setStatus("Backup geladen und analysiert. Korrekturziel " + ((data.queue && data.queue.ok) ? "in Queue gelegt." : "erstellt."));
  }

  function escapeHtml(text) {
    return String(text || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");
  }

  function appendAssistantMessageToChatUi(content, asHtml = false) {
    const chatContainer = document.getElementById("chatContainer");
    if (!chatContainer) return;

    const wrapper = document.createElement("div");
    wrapper.className = "chat-message assistant";

    const strong = document.createElement("strong");
    strong.textContent = "assistant:";
    wrapper.appendChild(strong);
    wrapper.appendChild(document.createTextNode(" "));

    const span = document.createElement("span");
    if (asHtml) span.innerHTML = content;
    else span.textContent = content;
    wrapper.appendChild(span);

    chatContainer.appendChild(wrapper);
    chatContainer.scrollTop = chatContainer.scrollHeight;
  }

  function buildCodeCompareHtml(payload) {
    const filePath = escapeHtml(payload.file_path || "-");
    const findText = escapeHtml(payload.find_text || "");
    const replaceText = escapeHtml(payload.replace_text || "");
    const diff = escapeHtml(payload.diff_preview || "");

    return (
      "<div class=\"agent-chat-summary\">"
      + "<div><strong>Geplante Änderung:</strong> " + filePath + "</div>"
      + "<details open><summary>ALT (find_text)</summary><pre><code>" + findText + "</code></pre></details>"
      + "<details open><summary>NEU (replace_text)</summary><pre><code>" + replaceText + "</code></pre></details>"
      + (diff
        ? "<details><summary>Diff-Preview</summary><pre><code>" + diff + "</code></pre></details>"
        : "")
      + "</div>"
    );
  }

  function buildKnowledgeSummaryText(knowledge) {
    const items = (knowledge && knowledge.items) ? knowledge.items : [];
    const mode = (knowledge && knowledge.retrieval_mode) ? knowledge.retrieval_mode : "none";
    if (!items.length) return "Wissensquellen: keine Treffer (mode=" + mode + ").";
    const lines = ["Wissensquellen (" + items.length + "):"];
    lines.push("mode=" + mode);
    items.slice(0, 5).forEach((it) => {
      const id = (it && it.id != null) ? it.id : "-";
      const title = (it && it.title) ? it.title : "-";
      const trust = Number((it && it.trust_score) || 0).toFixed(2);
      const rank = Number((it && it.rank_score) || 0).toFixed(2);
      const sandbox = (it && it.sandbox_latest && typeof it.sandbox_latest === "object") ? it.sandbox_latest : null;
      let line = "- id=" + id + " | trust=" + trust + " | rank=" + rank + " | " + title;
      if (sandbox) {
        line += " | sb=" + String(sandbox.language || "?") + ":" + (sandbox.passed ? "pass" : "fail");
        if (sandbox.failure_class) line += ":" + String(sandbox.failure_class);
      }
      lines.push(line);
    });
    return lines.join("\n");
  }

  function buildKnowledgeSummaryHtml(knowledge) {
    const items = (knowledge && knowledge.items) ? knowledge.items : [];
    const mode = (knowledge && knowledge.retrieval_mode) ? knowledge.retrieval_mode : "none";
    if (!items.length) {
      return (
        "<div class=\"agent-chat-summary\">"
        + "<div><strong>Wissensquellen:</strong> keine Treffer (mode=" + escapeHtml(mode) + ").</div>"
        + "</div>"
      );
    }
    const rows = items.slice(0, 5).map((it, idx) => {
      const id = escapeHtml((it && it.id != null) ? String(it.id) : "-");
      const title = escapeHtml((it && it.title) ? it.title : "-");
      const trust = escapeHtml(Number((it && it.trust_score) || 0).toFixed(2));
      const rank = escapeHtml(Number((it && it.rank_score) || 0).toFixed(2));
      const status = escapeHtml((it && it.status) ? it.status : "raw");
      const sourceUrl = escapeHtml((it && it.source_url) ? it.source_url : "");
      const sandbox = (it && it.sandbox_latest && typeof it.sandbox_latest === "object") ? it.sandbox_latest : null;
      return (
        "<div>"
        + (idx + 1) + ". [id=" + id + "] " + title
        + " (status=" + status + ", trust=" + trust + ", rank=" + rank + ")"
        + (sandbox
          ? "<br><code>sandbox=" + escapeHtml(String(sandbox.language || "?")) + ":" + escapeHtml(sandbox.passed ? "pass" : "fail")
            + (sandbox.failure_class ? (":" + escapeHtml(String(sandbox.failure_class))) : "")
            + "</code>"
          : "")
        + (sourceUrl ? "<br><code>" + sourceUrl + "</code>" : "")
        + "</div>"
      );
    }).join("<hr class=\"divider\">");
    return (
      "<div class=\"agent-chat-summary\">"
      + "<div><strong>Verwendete Wissensquellen:</strong> " + items.length + " | mode=" + escapeHtml(mode) + "</div>"
      + "<details open><summary>Relevant Knowledge</summary>" + rows + "</details>"
      + "</div>"
    );
  }

  async function appendAssistantSummaryToChat(content, htmlContent = null) {
    const text = (content || "").trim();
    if (!text) return;
    if (htmlContent) appendAssistantMessageToChatUi(htmlContent, true);
    else appendAssistantMessageToChatUi(text);
    try {
      await fetch("/api/chat/append", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: "assistant",
          content: text,
        }),
      });
    } catch (e) {
      // UI already updated; persistence is best-effort.
    }
  }

  async function loadTask(taskId) {
    if (!taskId) return;
    const data = await api("/api/agent/tasks/" + encodeURIComponent(taskId));
    setSelectedTask(taskId);
    setDetail(data.task || data);
    refreshEventsViewFromCache();
  }

  async function refreshTasks() {
    const data = await api("/api/agent/tasks?limit=50");
    const list = el("list");
    if (!list) return;
    list.innerHTML = "";

    const items = data.items || [];
    if (!items.length) {
      list.textContent = "Keine Tasks.";
      return;
    }

    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "agent-task-item";
      row.dataset.taskId = item.task_id;

      const main = document.createElement("div");
      main.className = "agent-task-main";
      main.textContent = item.task_id + " | " + (item.file_path || "");

      const pill = document.createElement("span");
      pill.className = "agent-status-pill status-" + normalizeStatus(item.status);
      pill.textContent = item.status || "unknown";

      row.appendChild(main);
      row.appendChild(pill);

      row.addEventListener("click", async () => {
        try {
          await loadTask(item.task_id);
          setStatus("Task geladen: " + item.task_id);
        } catch (e) {
          setStatus("Task laden fehlgeschlagen: " + e.message, true);
        }
      });
      list.appendChild(row);
    });

    if (selectedTaskId) setSelectedTask(selectedTaskId);
  }

  async function createTask() {
    const expectedRaw = (el("expectedCount").value || "").trim();
    const payload = {
      goal: (el("goal").value || "").trim(),
      file_path: (el("filePath").value || "").trim(),
      find_text: el("findText").value || "",
      replace_text: el("replaceText").value || "",
      expected_count: expectedRaw ? Number(expectedRaw) : null,
      verify_root: (el("verifyRoot").value || ".").trim() || ".",
      created_by: "dashboard",
    };

    const data = await api("/api/agent/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    setSelectedTask(data.task_id);
    await refreshTasks();
    await loadTask(data.task_id);
    setStatus("Task erstellt: " + data.task_id);
  }

  async function planGoal() {
    const goal = (el("goal").value || "").trim();
    if (!goal) throw new Error("goal fehlt");
    const data = await api("/api/agent/plan_goal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        goal,
        limit: 8,
      }),
    });
    setPlan(data);

    const first = ((data.suggestions || [])[0]) || null;
    if (first) {
      if (el("filePath")) el("filePath").value = first.file_path || "";
      if (el("verifyRoot")) el("verifyRoot").value = first.verify_root || ".";
      setStatus("Plan erstellt. Top-Datei gesetzt: " + (first.file_path || "-"));
    } else {
      setStatus("Plan erstellt, aber ohne konkrete Datei-Vorschlaege.");
    }
  }

  async function createTasksFromGoalPlan() {
    const goal = (el("goal").value || "").trim();
    if (!goal) throw new Error("goal fehlt");
    const lim = Number((el("planCount").value || "3").trim());
    const data = await api("/api/agent/tasks/from_goal_plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        goal,
        limit: Number.isFinite(lim) ? lim : 3,
        created_by: "dashboard",
      }),
    });

    setPlan(data);
    await refreshTasks();
    const first = ((data.items || [])[0]) || null;
    if (first) {
      await loadTask(first.task_id);
    }
    setStatus("Geplante Tasks erstellt: " + (data.created || 0));
  }

  function buildSimpleNextAction(status) {
    const s = String(status || "").toLowerCase();
    if (s === "done") return "Nächster Schritt: Neue Aufgabe starten oder Logs/Events prüfen.";
    if (s === "done_with_warnings") return "Nächster Schritt: Task Details + Events prüfen und gezielten Follow-up Task erstellen.";
    if (s === "failed") return "Nächster Schritt: Events öffnen, Fehler prüfen, dann mit angepasstem Goal erneut starten.";
    return "Nächster Schritt: Task-Status prüfen und passend fortfahren.";
  }

  function buildSimpleSafetyHint(applyRes) {
    const r = (applyRes && applyRes.result && typeof applyRes.result === "object") ? applyRes.result : {};
    const gate = (r.gate && typeof r.gate === "object") ? r.gate : {};
    const preflight = (r.preflight && typeof r.preflight === "object") ? r.preflight : {};
    const rollback = (r.rollback && typeof r.rollback === "object") ? r.rollback : null;
    const runtime = (r.verify_runtime && typeof r.verify_runtime === "object") ? r.verify_runtime : {};

    const parts = [];
    if (gate.risk_profile) parts.push("RiskProfile=" + String(gate.risk_profile));
    if (gate.risk_level) parts.push("RiskLevel=" + String(gate.risk_level));
    if (preflight.ext) parts.push("Dateityp=." + String(preflight.ext));
    if (rollback) parts.push("Rollback=" + (rollback.ok ? "ja (ok)" : "ja (fehlerhaft)"));
    else parts.push("Rollback=nein");
    if (runtime && Array.isArray(runtime.warnings) && runtime.warnings.length) {
      parts.push("Runtime-Warnungen=" + runtime.warnings.length);
    }
    if (!parts.length) return "Safety: keine zusätzlichen Hinweise.";
    return "Safety: " + parts.join(" | ");
  }

  async function runSimpleMode() {
    const goal = (el("simpleGoal").value || "").trim();
    if (!goal) throw new Error("Bitte zuerst ein Ziel eingeben");
    if (el("goal")) el("goal").value = goal;

    setStatus("Simple Mode: Starte Pipeline (Draft)...");
    const runRes = await api("/api/agent/pipeline/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        goal,
        phase: "draft",
        created_by: "dashboard-simple",
        actor: "dashboard-simple",
      }),
    });

    const taskId = String(runRes.task_id || "");
    if (!taskId) {
      setSimpleOutput(runRes);
      throw new Error("Keine passende Datei fuer dieses Ziel gefunden");
    }
    const task = (runRes.task && typeof runRes.task === "object") ? runRes.task : {};

    const planText =
      "Simple-Plan gestartet.\n"
      + "Ziel: " + goal + "\n"
      + "Geplanter Weg:\n"
      + "1) Passende Datei finden\n"
      + "2) AI erstellt sichere Aenderung (Draft)\n"
      + "3) Danach wartend auf deine Freigabe\n"
      + "Datei: " + (task.file_path || "-") + "\n"
      + "Verify Root: " + (task.verify_root || ".");
    const planCtx = extractGoalContext(task);
    const planHtml = planCtx
      ? (
        "<div class=\"agent-chat-summary\">"
        + "<div><strong>Simple-Plan gestartet.</strong></div>"
        + "<div>Ziel: " + escapeHtml(goal) + "</div>"
        + "<div>Datei: " + escapeHtml(task.file_path || "-") + "</div>"
        + "<div>Verify Root: " + escapeHtml(task.verify_root || ".") + "</div>"
        + "<details open><summary>Goal Context</summary><pre><code>"
        + escapeHtml(JSON.stringify(planCtx, null, 2))
        + "</code></pre></details>"
        + "</div>"
      )
      : null;
    await appendAssistantSummaryToChat(planText, planHtml);

    setSelectedTask(taskId);
    await refreshTasks();
    await loadTask(taskId);
    await loadEvents();
    const cachedTask = taskDetailById[taskId];
    const currentTask = ((cachedTask && cachedTask.task_id === taskId) ? cachedTask : task) || {};

    const draftText = (
      "Auto-Draft fertig fuer Task " + taskId + ".\n"
      + "Was geaendert werden soll:\n"
      + "- find_text: " + JSON.stringify(currentTask.find_text || "").slice(0, 260) + "\n"
      + "- replace_text: " + JSON.stringify(currentTask.replace_text || "").slice(0, 260) + "\n"
      + "- expected_count: " + ((currentTask.expected_count ?? "null")) + "\n"
      + "Nächster Schritt: '2) Approve + Apply'."
    );
    const draftHtml = buildCodeCompareHtml({
      file_path: currentTask.file_path || "",
      find_text: currentTask.find_text || "",
      replace_text: currentTask.replace_text || "",
      diff_preview: (currentTask.proposal_diff_preview || ""),
    });
    const knowledgeInsight = extractKnowledgeInsight(currentTask);
    const knowledgeHtml = (currentTask.knowledge && currentTask.knowledge.items && currentTask.knowledge.items.length)
      ? buildKnowledgeSummaryHtml(currentTask.knowledge)
      : "";
    await appendAssistantSummaryToChat(draftText, draftHtml + knowledgeHtml);

    setSimpleOutput({
      goal,
      task_id: taskId,
      status: runRes.status || "waiting_approval",
      proposal_id: currentTask.proposal_id || "",
      pipeline: runRes.pipeline || null,
      next: "Jetzt auf '2) Approve + Apply' klicken.",
    });
    setStatus("Simple Mode bereit: Task wartet auf Freigabe.");
  }

  async function simpleApproveAndApply() {
    const taskId = ((el("taskId").value || "").trim()) || selectedTaskId;
    if (!taskId) throw new Error("Kein Task ausgewaehlt");
    const ok = window.confirm("Diesen Simple-Task jetzt direkt approven und anwenden?");
    if (!ok) {
      setStatus("Simple Ship abgebrochen.");
      return;
    }

    setStatus("Simple Mode: Pipeline Ship...");
    const applyRes = await api("/api/agent/pipeline/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        task_id: taskId,
        phase: "ship",
        actor: "dashboard-simple",
      }),
    });

    setDetail(applyRes);
    await refreshTasks();
    await loadTask(taskId);
    await loadEvents();

    const safetyHint = buildSimpleSafetyHint(applyRes);
    const nextAction = buildSimpleNextAction(applyRes.status || "done");

    const finalText =
      "Simple-Run abgeschlossen.\n"
      + "Task: " + taskId + "\n"
      + "Status: " + (applyRes.status || "done") + "\n"
      + safetyHint + "\n"
      + nextAction + "\n"
      + "Hinweis: Details stehen in Task Details und Events.";
    const guard = extractPipelineGuard(applyRes);
    const guardHtml = guard
      ? (
        "<div class=\"agent-chat-summary\">"
        + "<div><strong>Pipeline Guard</strong></div>"
        + "<pre><code>" + escapeHtml(JSON.stringify(guard, null, 2)) + "</code></pre>"
        + "</div>"
      )
      : null;
    await appendAssistantSummaryToChat(finalText, guardHtml);

    setSimpleOutput({
      task_id: taskId,
      status: applyRes.status || "done",
      safety: safetyHint,
      next: nextAction,
      result: "Fertig. Details unten in Task Details / Events.",
    });
    setStatus("Simple Mode fertig: " + (applyRes.status || "done") + " | " + nextAction);
  }

  async function approveTask() {
    const taskId = ((el("taskId").value || "").trim()) || selectedTaskId;
    if (!taskId) throw new Error("task_id fehlt");
    await api("/api/agent/tasks/" + encodeURIComponent(taskId) + "/approve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approved_by: "dashboard" }),
    });
    setSelectedTask(taskId);
    await refreshTasks();
    await loadTask(taskId);
    setStatus("Task approved: " + taskId);
  }

  async function autodraftTask() {
    const taskId = ((el("taskId").value || "").trim()) || selectedTaskId;
    if (!taskId) throw new Error("task_id fehlt");
    const data = await api("/api/agent/tasks/" + encodeURIComponent(taskId) + "/autodraft", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "dashboard", async: true }),
    });
    setSelectedTask(taskId);
    setDetail(data);
    await refreshTasks();
    await loadTask(taskId);
    startAutodraftRuntimePolling();
    setStatus("Auto-Draft gestartet: " + taskId + " | laeuft im Hintergrund");
  }

  async function purgeStaleTasks() {
    const data = await api("/api/agent/tasks/purge_stale", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        actor: "dashboard",
        statuses: ["planned", "waiting_approval", "failed"],
        created_by_prefixes: ["dashboard", "dashboard-simple", "codex"],
        older_than_hours: 1,
      }),
    });
    setDetail(data);
    await refreshTasks();
    setStatus("Alte Test-Tasks bereinigt: deleted=" + String(data.deleted || 0));
  }

  async function applyTask() {
    const taskId = ((el("taskId").value || "").trim()) || selectedTaskId;
    if (!taskId) throw new Error("task_id fehlt");
    const ok = window.confirm("Task wirklich anwenden?\n\nID: " + taskId);
    if (!ok) {
      setStatus("Apply abgebrochen.");
      return;
    }
    const data = await api("/api/agent/tasks/" + encodeURIComponent(taskId) + "/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ applied_by: "dashboard" }),
    });
    setSelectedTask(taskId);
    setDetail(data);
    await refreshTasks();
    await loadTask(taskId);
    await loadEvents();
    setStatus("Task angewendet: " + taskId + " | " + buildSimpleNextAction(data.status || "done"));
  }

  async function loadEvents() {
    const taskId = ((el("taskId").value || "").trim()) || selectedTaskId;
    if (!taskId) throw new Error("task_id fehlt");
    const data = await api("/api/agent/tasks/" + encodeURIComponent(taskId) + "/events?limit=50");
    setEvents(data.items || data);
  }

  document.addEventListener("DOMContentLoaded", async () => {
    if (!mounted()) return;

    el("planBtn").addEventListener("click", async () => {
      try {
        await planGoal();
      } catch (e) {
        setStatus("Goal-Plan fehlgeschlagen: " + e.message, true);
      }
    });

    el("planCreateBtn").addEventListener("click", async () => {
      try {
        await createTasksFromGoalPlan();
      } catch (e) {
        setStatus("Plan->Tasks fehlgeschlagen: " + e.message, true);
      }
    });

    el("simpleRunBtn").addEventListener("click", async () => {
      try {
        await runSimpleMode();
      } catch (e) {
        setStatus("Simple Start fehlgeschlagen: " + e.message, true);
      }
    });

    el("simpleShipBtn").addEventListener("click", async () => {
      try {
        await simpleApproveAndApply();
      } catch (e) {
        setStatus("Simple Ship fehlgeschlagen: " + e.message, true);
      }
    });

    if (el("queueEnqueueBtn")) {
      el("queueEnqueueBtn").addEventListener("click", async () => {
        try {
          await queueEnqueue();
        } catch (e) {
          setStatus("Queue befüllen fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queueStartBtn")) {
      el("queueStartBtn").addEventListener("click", async () => {
        try {
          await queueStart();
        } catch (e) {
          setStatus("Queue Start fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queueStopBtn")) {
      el("queueStopBtn").addEventListener("click", async () => {
        try {
          await queueStop();
        } catch (e) {
          setStatus("Queue Stop fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queueClearBtn")) {
      el("queueClearBtn").addEventListener("click", async () => {
        try {
          await queueClear();
        } catch (e) {
          setStatus("Queue Clear fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queueRetryFailedBtn")) {
      el("queueRetryFailedBtn").addEventListener("click", async () => {
        try {
          await queueRetryAllFailed();
        } catch (e) {
          setStatus("Retry all failed fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queueRefreshBtn")) {
      el("queueRefreshBtn").addEventListener("click", async () => {
        try {
          await queueRefresh();
          setStatus("Queue geladen.");
        } catch (e) {
          setStatus("Queue laden fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queuePurgeBtn")) {
      el("queuePurgeBtn").addEventListener("click", async () => {
        try {
          await queuePurge();
        } catch (e) {
          setStatus("Queue leeren fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queueFilter")) {
      el("queueFilter").addEventListener("change", () => {
        renderQueueFromCache();
      });
    }

    if (el("queueAutoRefresh")) {
      el("queueAutoRefresh").addEventListener("change", () => {
        if (el("queueAutoRefresh").checked) startQueueAutoRefresh();
        else stopQueueAutoRefresh();
      });
    }

    if (el("queueList")) {
      el("queueList").addEventListener("click", async (ev) => {
        const target = ev.target;
        if (!target || !(target instanceof HTMLElement)) return;
        const retryId = target.dataset ? target.dataset.queueRetry : "";
        if (!retryId) return;
        try {
          await queueRetry(retryId);
        } catch (e) {
          setStatus("Queue Retry fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("queueList")) {
      el("queueList").addEventListener("click", (ev) => {
        const target = ev.target;
        if (!target || !(target instanceof HTMLElement)) return;
        if (target.dataset && target.dataset.queueRetry) return;
        const row = target.closest(".agent-task-item");
        if (!row) return;
        const qid = String(row.dataset.queueId || "").trim();
        if (!qid) return;
        setSelectedQueue(qid);
      });
    }

    if (el("queueOpenTaskBtn")) {
      el("queueOpenTaskBtn").addEventListener("click", async () => {
        try {
          const item = findQueueItemById(selectedQueueId);
          const runtime = (queueStatusCache && queueStatusCache.runtime && typeof queueStatusCache.runtime === "object") ? queueStatusCache.runtime : {};
          const isCurrent = String(runtime.current_queue_id || "") === String((item && item.queue_id) || "");
          const taskId = String((item && item.task_id) || (isCurrent ? runtime.current_task_id : "") || "").trim();
          if (!taskId) {
            setStatus("Dieses Queue-Item hat noch keine task_id.", true);
            return;
          }
          await loadTask(taskId);
          setStatus("Task aus Queue geöffnet: " + taskId);
        } catch (e) {
          setStatus("Task öffnen fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("selfScanBtn")) {
      el("selfScanBtn").addEventListener("click", async () => {
        try {
          await loadSelfSuggestions();
        } catch (e) {
          setStatus("Self-Improvement Scan fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("selfKindFilter")) {
      el("selfKindFilter").addEventListener("change", async () => {
        try {
          await loadSelfSuggestions();
        } catch (e) {
          setStatus("Self-Improvement Filter fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("selfMinPriority")) {
      el("selfMinPriority").addEventListener("change", async () => {
        try {
          await loadSelfSuggestions();
        } catch (e) {
          setStatus("Self-Improvement Prioritaet fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("selfEnqueueBtn")) {
      el("selfEnqueueBtn").addEventListener("click", async () => {
        try {
          await enqueueSelfSuggestions(false, false);
        } catch (e) {
          setStatus("Self-Improvement Enqueue fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("selfConfirmBtn")) {
      el("selfConfirmBtn").addEventListener("click", async () => {
        try {
          await enqueueSelfSuggestions(false, true);
        } catch (e) {
          setStatus("Self-Improvement manuelle Bestätigung fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("selfEnqueueStartBtn")) {
      el("selfEnqueueStartBtn").addEventListener("click", async () => {
        try {
          await enqueueSelfSuggestions(true, false);
        } catch (e) {
          setStatus("Self-Improvement Enqueue+Start fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("backupRefreshBtn")) {
      el("backupRefreshBtn").addEventListener("click", async () => {
        try {
          await loadBackups();
        } catch (e) {
          setStatus("Backup-Liste laden fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("backupReportBtn")) {
      el("backupReportBtn").addEventListener("click", async () => {
        try {
          await reportBackupRestore();
        } catch (e) {
          setStatus("Backup-Restore Analyse fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("backupRestoreBtn")) {
      el("backupRestoreBtn").addEventListener("click", async () => {
        try {
          await executeBackupRestore();
        } catch (e) {
          setStatus("Backup laden fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("guardApplyVerifyBtn")) {
      el("guardApplyVerifyBtn").addEventListener("click", async () => {
        try {
          await applySuggestedVerifyRoot();
        } catch (e) {
          setStatus("Verify-Root-Reparatur fehlgeschlagen: " + e.message, true);
        }
      });
    }

    el("createBtn").addEventListener("click", async () => {
      try {
        await createTask();
      } catch (e) {
        setStatus("Create fehlgeschlagen: " + e.message, true);
      }
    });

    el("refreshBtn").addEventListener("click", async () => {
      try {
        await refreshTasks();
        setStatus("Liste aktualisiert.");
      } catch (e) {
        setStatus("Refresh fehlgeschlagen: " + e.message, true);
      }
    });

    el("approveBtn").addEventListener("click", async () => {
      try {
        await approveTask();
      } catch (e) {
        setStatus("Approve fehlgeschlagen: " + e.message, true);
      }
    });

    el("autodraftBtn").addEventListener("click", async () => {
      try {
        await autodraftTask();
      } catch (e) {
        setStatus("Auto-Draft fehlgeschlagen: " + e.message, true);
      }
    });

    el("applyBtn").addEventListener("click", async () => {
      try {
        await applyTask();
      } catch (e) {
        setStatus("Apply fehlgeschlagen: " + e.message, true);
      }
    });

    el("eventsBtn").addEventListener("click", async () => {
      try {
        await loadEvents();
        setStatus("Events geladen.");
      } catch (e) {
        setStatus("Events fehlgeschlagen: " + e.message, true);
      }
    });

    if (el("taskPurgeBtn")) {
      el("taskPurgeBtn").addEventListener("click", async () => {
        try {
          await purgeStaleTasks();
        } catch (e) {
          setStatus("Task-Bereinigung fehlgeschlagen: " + e.message, true);
        }
      });
    }

    if (el("eventsSafetyOnly")) {
      el("eventsSafetyOnly").addEventListener("change", () => {
        refreshEventsViewFromCache();
      });
    }
    if (el("eventsLatestApply")) {
      el("eventsLatestApply").addEventListener("change", () => {
        refreshEventsViewFromCache();
      });
    }

    el("taskId").addEventListener("change", async () => {
      const id = (el("taskId").value || "").trim();
      if (!id) return;
      try {
        await loadTask(id);
      } catch (e) {
        setStatus("Task laden fehlgeschlagen: " + e.message, true);
      }
    });

    try {
      await refreshTasks();
      await queueRefresh();
      await loadSelfSuggestions();
      await loadBackups();
      if (el("queueAutoRefresh") && el("queueAutoRefresh").checked) {
        startQueueAutoRefresh();
      }
      setStatus("Agent UI bereit.");
    } catch (e) {
      setStatus("Initialisierung fehlgeschlagen: " + e.message, true);
    }
  });
})();


// ================================
// Coder Workflow UI
// ================================
(function () {
  const ids = {
    filePath: "coder-file-path",
    fileQuery: "coder-file-query",
    fileSelect: "coder-file-select",
    loadFilesBtn: "coder-load-files-btn",
    findText: "coder-find-text",
    replaceText: "coder-replace-text",
    expectedCount: "coder-expected-count",
    note: "coder-note",
    createBtn: "coder-create-btn",
    refreshBtn: "coder-refresh-btn",
    proposalId: "coder-proposal-id",
    approvalToken: "coder-approval-token",
    verifyRoot: "coder-verify-root",
    approveBtn: "coder-approve-btn",
    applyBtn: "coder-apply-btn",
    auditBtn: "coder-audit-btn",
    toAgentBtn: "coder-to-agent-btn",
    toAgentRunBtn: "coder-to-agent-run-btn",
    filterStatus: "coder-filter-status",
    autoRefresh: "coder-auto-refresh",
    status: "coder-status",
    list: "coder-proposal-list",
    detail: "coder-detail",
    safety: "coder-safety-summary",
    rollbackHistory: "coder-rollback-history",
    audit: "coder-audit",
  };

  let selectedProposalId = "";
  let autoRefreshTimer = null;
  const proposalSafetyById = {};

  function el(name) {
    return document.getElementById(ids[name]);
  }

  function mounted() {
    return !!el("createBtn");
  }

  function setStatus(message, isError = false) {
    const box = el("status");
    if (!box) return;
    box.style.color = isError ? "#ff8d8d" : "#9fb4d1";
    box.textContent = message;
  }

  function resetFileSelect(items) {
    const sel = el("fileSelect");
    if (!sel) return;
    sel.innerHTML = "";
    const first = document.createElement("option");
    first.value = "";
    first.textContent = "-- Datei aus Liste wählen --";
    sel.appendChild(first);

    (items || []).forEach((path) => {
      const opt = document.createElement("option");
      opt.value = path;
      opt.textContent = path;
      sel.appendChild(opt);
    });
  }

  async function api(url, options) {
    const response = await fetch(url, options);
    const requestId = (response.headers.get("X-Request-ID") || "").trim();
    const reqTag = requestId ? ` [req:${requestId}]` : "";
    const contentType = (response.headers.get("content-type") || "").toLowerCase();
    let data = null;

    if (contentType.includes("application/json")) {
      data = await response.json();
    } else {
      const raw = await response.text();
      const htmlLike = raw.trim().toLowerCase().startsWith("<!doctype") || raw.trim().startsWith("<");
      const hint = htmlLike
        ? "Server liefert HTML statt JSON (oft: Route fehlt oder App muss neu gestartet werden)."
        : "Server liefert keine JSON-Antwort.";
      throw new Error(`HTTP ${response.status}: ${hint}${reqTag}`);
    }

    if (!response.ok || !data.ok) {
      const msg = (data && data.error) ? data.error : ("HTTP " + response.status);
      const statusHint = (data && data.status) ? (" | status=" + String(data.status)) : "";
      throw new Error(msg + statusHint + reqTag);
    }
    return data;
  }

  function setDetail(data) {
    const detail = el("detail");
    if (!detail) return;
    detail.innerHTML = renderDetailHtml(data);
    const safety = extractCoderSafety(data);
    if (safety) {
      if (selectedProposalId) proposalSafetyById[selectedProposalId] = safety;
      setCoderSafety(safety);
      return;
    }
    if (selectedProposalId && proposalSafetyById[selectedProposalId]) {
      setCoderSafety(proposalSafetyById[selectedProposalId]);
    } else {
      setCoderSafety(null);
    }
  }

  function setAudit(data) {
    const audit = el("audit");
    if (!audit) return;
    audit.textContent = JSON.stringify(data, null, 2);
    setRollbackHistory(data);
  }

  function escapeHtml(text) {
    return String(text || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");
  }

  function normalizeStatus(status) {
    const s = String(status || "").toLowerCase();
    if (s === "proposed") return "proposed";
    if (s === "approved") return "approved";
    if (s === "applied") return "applied";
    if (s === "applied_with_errors") return "applied_with_errors";
    if (s === "failed") return "failed";
    return "unknown";
  }

  function normalizeBool(v) {
    if (v === true) return true;
    if (v === false) return false;
    return null;
  }

  function extractCoderSafety(data) {
    if (!data || typeof data !== "object") return null;
    const d = data.result && typeof data.result === "object" ? data.result : data;
    const hasAny = !!(
      (d && d.gate && typeof d.gate === "object")
      || (d && d.preflight && typeof d.preflight === "object")
      || (d && d.rollback && typeof d.rollback === "object")
      || (d && d.verify_target && typeof d.verify_target === "object")
    );
    if (!hasAny) return null;
    const rollbackTriggered = !!(d.rollback && typeof d.rollback === "object");
    return {
      gate_ok: normalizeBool(d.gate && d.gate.ok),
      preflight_ok: normalizeBool(d.preflight && d.preflight.ok),
      verify_target_ok: normalizeBool(d.verify_target && d.verify_target.ok),
      rollback_triggered: rollbackTriggered,
      rollback_ok: rollbackTriggered ? normalizeBool(d.rollback && d.rollback.ok) : null,
      gate: (d.gate && typeof d.gate === "object") ? d.gate : null,
      preflight: (d.preflight && typeof d.preflight === "object") ? d.preflight : null,
      rollback: rollbackTriggered ? d.rollback : null,
    };
  }

  function safetyDotClass(v, neutralAsWarn = true) {
    if (v === true) return "ok";
    if (v === false) return "err";
    return neutralAsWarn ? "warn" : "ok";
  }

  function buildCoderSafetyPill(label, value, neutralText = "n/a") {
    let txt = neutralText;
    if (value === true) txt = "ok";
    if (value === false) txt = "fail";
    const cls = safetyDotClass(value, true);
    return (
      "<span class=\"coder-safety-pill\">"
      + "<span class=\"coder-safety-dot " + cls + "\"></span>"
      + escapeHtml(label + ": " + txt)
      + "</span>"
    );
  }

  function setCoderSafety(safety) {
    const box = el("safety");
    if (!box) return;
    if (!safety || typeof safety !== "object") {
      box.innerHTML = "Safe-Apply: keine Daten.";
      return;
    }

    const rollbackTriggered = !!safety.rollback_triggered;
    const rollbackLabel = rollbackTriggered ? "Rollback" : "Rollback (nicht noetig)";
    const rollbackValue = rollbackTriggered ? normalizeBool(safety.rollback_ok) : null;
    const row = (
      "<div class=\"coder-safety-row\">"
      + buildCoderSafetyPill("Gate", normalizeBool(safety.gate_ok))
      + buildCoderSafetyPill("Preflight", normalizeBool(safety.preflight_ok))
      + buildCoderSafetyPill("Verify", normalizeBool(safety.verify_target_ok))
      + buildCoderSafetyPill(rollbackLabel, rollbackValue, rollbackTriggered ? "n/a" : "-")
      + "</div>"
    );

    const meta = [];
    const gate = safety.gate || {};
    const preflight = safety.preflight || {};
    const rollback = safety.rollback || {};
    if (gate.risk_profile) meta.push("risk_profile=" + String(gate.risk_profile));
    if (gate.risk_level) meta.push("risk_level=" + String(gate.risk_level));
    if (gate.risk_score !== undefined) meta.push("risk_score=" + String(gate.risk_score));
    if (gate.replacements !== undefined) meta.push("replacements=" + String(gate.replacements));
    if (gate.diff_lines !== undefined) meta.push("diff_lines=" + String(gate.diff_lines));
    if (preflight.ext) meta.push("ext=" + String(preflight.ext));
    if (rollbackTriggered && rollback.error) meta.push("rollback_error=" + String(rollback.error));
    const metaLine = meta.length
      ? "<div class=\"coder-safety-meta\">" + escapeHtml(meta.join(" | ")) + "</div>"
      : "";
    box.innerHTML = row + metaLine;
  }

  function statusHint(status, applyError) {
    const s = String(status || "").toLowerCase();
    if (s === "blocked") {
      return "Blockiert durch Confidence-Gate. Prüfe Risk-Score, Diff-Groesse und Knowledge-IDs.";
    }
    if (s === "preflight_failed") {
      return "Preflight fehlgeschlagen. Datei/Syntax vor Apply pruefen und dann neuen Draft erzeugen.";
    }
    if (s === "failed") {
      if (String(applyError || "").toLowerCase().includes("rollback")) {
        return "Apply fehlgeschlagen, Rollback war noetig oder fehlgeschlagen. Bitte Audit pruefen.";
      }
      return "Apply fehlgeschlagen. Details stehen in apply_error/Audit.";
    }
    if (s === "applied_with_errors") {
      return "Apply lief, aber Verify war nicht sauber. Bitte Verify-Bericht/Audit pruefen.";
    }
    if (s === "applied") {
      return "Apply + Verify erfolgreich.";
    }
    return "";
  }

  function renderDiffHtml(diffText) {
    if (!diffText) return "<div class=\"diff-line meta\">(kein diff)</div>";
    const lines = String(diffText).split("\n");
    return lines.map((line) => {
      let cls = "meta";
      if (line.startsWith("@@")) cls = "hunk";
      else if (line.startsWith("+") && !line.startsWith("+++")) cls = "add";
      else if (line.startsWith("-") && !line.startsWith("---")) cls = "del";
      return `<div class="diff-line ${cls}">${escapeHtml(line)}</div>`;
    }).join("");
  }

  function setRollbackHistory(auditData) {
    const box = el("rollbackHistory");
    if (!box) return;
    const items = Array.isArray(auditData) ? auditData : ((auditData && auditData.items) || []);
    const rows = [];

    for (const item of items) {
      if (!item || typeof item !== "object") continue;
      const payload = (item.payload && typeof item.payload === "object") ? item.payload : {};
      const eventType = String(item.event_type || "");
      const ts = String(item.ts || "");

      if (eventType === "proposal_rollback") {
        const ok = !!payload.ok;
        const reason = payload.reason ? String(payload.reason) : "rollback event";
        const err = payload.rollback_error ? (" | error=" + String(payload.rollback_error)) : "";
        rows.push({
          ts,
          ok,
          text: reason + err,
        });
        continue;
      }

      if (eventType === "proposal_applied" && payload.rollback && typeof payload.rollback === "object") {
        const rb = payload.rollback;
        const ok = !!rb.ok;
        const err = rb.error ? (" | error=" + String(rb.error)) : "";
        rows.push({
          ts,
          ok,
          text: "rollback from proposal_applied" + err,
        });
      }
    }

    if (!rows.length) {
      box.textContent = "Rollback-Historie: keine Eintraege.";
      return;
    }

    const top = rows.slice(0, 8).map((r) => {
      const cls = r.ok ? "ok" : "err";
      return (
        "<div class=\"coder-rollback-item\">"
        + "<span class=\"coder-rollback-dot " + cls + "\"></span>"
        + "<span>" + escapeHtml((r.ts || "-") + " | " + (r.ok ? "ok" : "failed") + " | " + (r.text || "")) + "</span>"
        + "</div>"
      );
    }).join("");
    box.innerHTML = top;
  }

  function renderDetailHtml(data) {
    if (!data || typeof data !== "object") return escapeHtml(String(data || ""));
    const d = data;
    const parts = [];
    const push = (label, value) => {
      if (value === undefined || value === null || value === "") return;
      parts.push(`<div class="diff-line meta">${escapeHtml(label + ": " + String(value))}</div>`);
    };

    push("proposal_id", d.proposal_id);
    push("status", d.status);
    push("file", d.file_path || d.file);
    push("created_at", d.created_at);
    push("approved_at", d.approved_at);
    push("applied_at", d.applied_at);
    push("replacements", d.replacements);
    push("apply_ok", d.apply_ok);
    push("verify_ok", d.verify_ok);
    push("apply_error", d.apply_error || (d.apply && d.apply.error));
    push("note", d.note);
    const hint = statusHint(d.status, d.apply_error || (d.apply && d.apply.error));
    if (hint) {
      parts.push(`<div class="diff-line hunk">${escapeHtml("hint: " + hint)}</div>`);
    }

    parts.push("<div class=\"diff-line meta\">--- diff ---</div>");
    parts.push(renderDiffHtml(d.diff));

    if (!d.diff && Object.keys(d).length > 0) {
      parts.push(`<div class="diff-line meta">raw: ${escapeHtml(JSON.stringify(d, null, 2))}</div>`);
    }

    return parts.join("");
  }

  function setSelectedProposal(proposalId) {
    selectedProposalId = proposalId || "";
    const input = el("proposalId");
    if (input) input.value = selectedProposalId;
    const list = el("list");
    if (!list) return;
    const rows = list.querySelectorAll(".coder-proposal-item");
    rows.forEach((row) => {
      if (row.dataset.proposalId === selectedProposalId) row.classList.add("active");
      else row.classList.remove("active");
    });
  }

  async function loadProposal(proposalId) {
    if (!proposalId) return;
    const data = await api("/api/coder/proposal/" + encodeURIComponent(proposalId));
    setSelectedProposal(proposalId);
    setDetail(data.proposal || data);
  }

  function getFilterStatus() {
    const sel = el("filterStatus");
    return sel ? (sel.value || "").trim() : "";
  }

  async function refreshProposals() {
    const status = getFilterStatus();
    const qs = status
      ? ("?status=" + encodeURIComponent(status) + "&limit=50")
      : "?limit=50";
    const data = await api("/api/coder/proposals" + qs);
    const list = el("list");
    if (!list) return;
    list.innerHTML = "";

    const items = data.items || [];
    if (items.length === 0) {
      list.textContent = "Keine Proposals.";
      return;
    }

    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "coder-proposal-item";
      row.dataset.proposalId = item.proposal_id;
      const main = document.createElement("div");
      main.className = "coder-proposal-main";
      main.textContent = item.proposal_id + " | " + item.file_path;

      const pill = document.createElement("span");
      const statusNorm = normalizeStatus(item.status);
      pill.className = "coder-status-pill status-" + statusNorm;
      pill.textContent = item.status || "unknown";

      row.appendChild(main);
      row.appendChild(pill);
      row.addEventListener("click", async () => {
        try {
          await loadProposal(item.proposal_id);
          setStatus("Proposal geladen: " + item.proposal_id);
        } catch (e) {
          setStatus("Proposal laden fehlgeschlagen: " + e.message, true);
        }
      });
      list.appendChild(row);
    });

    if (selectedProposalId) setSelectedProposal(selectedProposalId);
  }

  async function createProposal() {
    const filePath = (el("filePath").value || "").trim();
    const findText = el("findText").value || "";
    const replaceText = el("replaceText").value || "";
    const expectedRaw = (el("expectedCount").value || "").trim();
    const note = (el("note").value || "").trim();
    const expectedCount = expectedRaw ? Number(expectedRaw) : null;

    const payload = {
      file_path: filePath,
      find_text: findText,
      replace_text: replaceText,
      expected_count: expectedCount,
      created_by: "dashboard",
      note: note,
    };

    const data = await api("/api/coder/create_proposal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (el("approvalToken")) el("approvalToken").value = data.approval_token || "";
    setSelectedProposal(data.proposal_id);
    setDetail(data);
    await refreshProposals();
    await loadProposal(data.proposal_id);
    setStatus("Proposal erstellt: " + data.proposal_id);
  }

  async function loadFiles() {
    const query = (el("fileQuery").value || "").trim();
    const params = new URLSearchParams();
    params.set("limit", "5000");
    params.set("suffix", ".py");
    if (query) params.set("q", query);

    const data = await api("/api/coder/files?" + params.toString());
    resetFileSelect(data.items || []);
    setStatus("Dateiliste geladen: " + (data.count || 0) + " Dateien.");
  }

  async function approveProposal() {
    const proposalId = ((el("proposalId").value || "").trim()) || selectedProposalId;
    const token = (el("approvalToken").value || "").trim() || "auto";
    if (!proposalId) throw new Error("proposal_id fehlt");

    const data = await api("/api/coder/approve_proposal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        proposal_id: proposalId,
        approval_token: token,
        approved_by: "dashboard",
      }),
    });

    setSelectedProposal(proposalId);
    await refreshProposals();
    await loadProposal(proposalId);
    setStatus("Proposal approved: " + data.proposal_id);
  }

  async function applyProposal() {
    const proposalId = ((el("proposalId").value || "").trim()) || selectedProposalId;
    const verifyRoot = (el("verifyRoot").value || ".").trim() || ".";
    if (!proposalId) throw new Error("proposal_id fehlt");
    const ok = window.confirm(
      "Proposal wirklich anwenden?\n\nID: " + proposalId + "\nVerify root: " + verifyRoot
    );
    if (!ok) {
      setStatus("Apply abgebrochen.");
      return;
    }

    const data = await api("/api/coder/apply_proposal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        proposal_id: proposalId,
        applied_by: "dashboard",
        verify_root: verifyRoot,
      }),
    });

    setSelectedProposal(proposalId);
    setDetail(data);
    const safetyNow = extractCoderSafety(data);
    if (safetyNow) proposalSafetyById[proposalId] = safetyNow;
    await refreshProposals();
    await loadProposal(proposalId);
    await loadAudit();
    const hint = statusHint(data.status, (data.apply && data.apply.error) || data.error);
    const suffix = hint ? (" | " + hint) : "";
    setStatus("Proposal angewendet: " + proposalId + " -> " + (data.status || "done") + suffix, data.status !== "applied");
  }

  async function loadAudit() {
    const proposalId = ((el("proposalId").value || "").trim()) || selectedProposalId;
    const qs = proposalId ? ("?proposal_id=" + encodeURIComponent(proposalId) + "&limit=50") : "?limit=50";
    const data = await api("/api/coder/audit" + qs);
    setAudit(data.items || data);
  }

  async function createAgentTaskFromProposal() {
    const proposalId = ((el("proposalId").value || "").trim()) || selectedProposalId;
    const approvalToken = (el("approvalToken").value || "").trim();
    const verifyRoot = (el("verifyRoot").value || ".").trim() || ".";
    if (!proposalId) throw new Error("proposal_id fehlt");

    const payload = {
      proposal_id: proposalId,
      created_by: "dashboard",
      verify_root: verifyRoot,
    };
    if (approvalToken) payload.approval_token = approvalToken;

    const data = await api("/api/agent/tasks/from_proposal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    // Optional direkte Übergabe ins Agent-Panel, falls vorhanden
    const agentTaskInput = document.getElementById("agent-task-id");
    if (agentTaskInput) {
      agentTaskInput.value = data.task_id || "";
      agentTaskInput.dispatchEvent(new Event("change"));
    }
    const agentRefreshBtn = document.getElementById("agent-refresh-btn");
    if (agentRefreshBtn) {
      agentRefreshBtn.click();
    }

    setStatus("Agent-Task erstellt: " + data.task_id);
    return data;
  }

  async function createAgentTaskAndRun() {
    const proposalId = ((el("proposalId").value || "").trim()) || selectedProposalId;
    if (!proposalId) throw new Error("proposal_id fehlt");
    const ok = window.confirm(
      "Proposal direkt als Agent-Task erstellen, approven und anwenden?\n\nProposal ID: " + proposalId
    );
    if (!ok) {
      setStatus("One-click abgebrochen.");
      return;
    }

    const bridge = await createAgentTaskFromProposal();
    const taskId = bridge.task_id;
    if (!taskId) throw new Error("task_id fehlt nach bridge");

    await api("/api/agent/tasks/" + encodeURIComponent(taskId) + "/approve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approved_by: "dashboard" }),
    });

    const applyRes = await api("/api/agent/tasks/" + encodeURIComponent(taskId) + "/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ applied_by: "dashboard" }),
    });

    const agentTaskInput = document.getElementById("agent-task-id");
    if (agentTaskInput) {
      agentTaskInput.value = taskId;
      agentTaskInput.dispatchEvent(new Event("change"));
    }
    const agentEventsBtn = document.getElementById("agent-events-btn");
    if (agentEventsBtn) agentEventsBtn.click();

    setStatus("One-click fertig: Task " + taskId + " -> " + (applyRes.status || "done"));
  }

  function stopAutoRefresh() {
    if (autoRefreshTimer) {
      clearInterval(autoRefreshTimer);
      autoRefreshTimer = null;
    }
  }

  function startAutoRefresh() {
    stopAutoRefresh();
    autoRefreshTimer = setInterval(async () => {
      try {
        await refreshProposals();
      } catch (e) {
        setStatus("Auto refresh fehlgeschlagen: " + e.message, true);
      }
    }, 5000);
  }

  document.addEventListener("DOMContentLoaded", async () => {
    if (!mounted()) return;

    el("createBtn").addEventListener("click", async () => {
      try {
        await createProposal();
      } catch (e) {
        setStatus("Create fehlgeschlagen: " + e.message, true);
      }
    });

    el("refreshBtn").addEventListener("click", async () => {
      try {
        await refreshProposals();
        setStatus("Liste aktualisiert.");
      } catch (e) {
        setStatus("Refresh fehlgeschlagen: " + e.message, true);
      }
    });

    el("loadFilesBtn").addEventListener("click", async () => {
      try {
        await loadFiles();
      } catch (e) {
        setStatus("Dateiliste fehlgeschlagen: " + e.message, true);
      }
    });

    el("fileSelect").addEventListener("change", () => {
      const selected = el("fileSelect").value || "";
      if (selected) {
        el("filePath").value = selected;
        setStatus("Datei gesetzt: " + selected);
      }
    });

    el("filterStatus").addEventListener("change", async () => {
      try {
        await refreshProposals();
        setStatus("Filter gesetzt: " + (getFilterStatus() || "all"));
      } catch (e) {
        setStatus("Filter fehlgeschlagen: " + e.message, true);
      }
    });

    el("autoRefresh").addEventListener("change", () => {
      if (el("autoRefresh").checked) {
        startAutoRefresh();
        setStatus("Auto refresh aktiv (5s).");
      } else {
        stopAutoRefresh();
        setStatus("Auto refresh aus.");
      }
    });

    el("approveBtn").addEventListener("click", async () => {
      try {
        await approveProposal();
      } catch (e) {
        setStatus("Approve fehlgeschlagen: " + e.message, true);
      }
    });

    el("applyBtn").addEventListener("click", async () => {
      try {
        await applyProposal();
      } catch (e) {
        setStatus("Apply fehlgeschlagen: " + e.message, true);
      }
    });

    el("auditBtn").addEventListener("click", async () => {
      try {
        await loadAudit();
        setStatus("Audit geladen.");
      } catch (e) {
        setStatus("Audit fehlgeschlagen: " + e.message, true);
      }
    });

    el("toAgentBtn").addEventListener("click", async () => {
      try {
        await createAgentTaskFromProposal();
      } catch (e) {
        setStatus("Bridge fehlgeschlagen: " + e.message, true);
      }
    });

    el("toAgentRunBtn").addEventListener("click", async () => {
      try {
        await createAgentTaskAndRun();
      } catch (e) {
        setStatus("One-click fehlgeschlagen: " + e.message, true);
      }
    });

    el("proposalId").addEventListener("change", async () => {
      const id = (el("proposalId").value || "").trim();
      if (!id) return;
      try {
        await loadProposal(id);
      } catch (e) {
        setStatus("Proposal laden fehlgeschlagen: " + e.message, true);
      }
    });

    try {
      await loadFiles();
      await refreshProposals();
      await loadAudit();
      setStatus("Coder UI bereit.");
    } catch (e) {
      setStatus("Initialisierung fehlgeschlagen: " + e.message, true);
    }
  });
})();
