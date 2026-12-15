/**
 * Phoenix Modern Dashboard Controller
 */

document.addEventListener("DOMContentLoaded", function () {
    const chatForm = document.getElementById("chatForm");
    const chatContainer = document.getElementById("chatContainer");
    const promptInput = document.getElementById("prompt");
    const sendBtn = document.getElementById("sendBtn");
    const stopBtn = document.getElementById("stopBtn");
    const modelSelect = document.getElementById("modelSelect");

    const tpsEl = document.getElementById("tps");
    const durationEl = document.getElementById("duration");
    const inferenceStatusEl = document.getElementById("inference-status");

    let abortController = null;

    // SCROLL CHAT TO BOTTOM
    let chatAutoScroll = true;
    let thoughtAutoScroll = true;

    function isNearBottom(el, threshold = 90) {
        if (!el) return true;
        return (el.scrollHeight - el.scrollTop - el.clientHeight) <= threshold;
    }

    if (chatContainer) {
        chatContainer.addEventListener("scroll", () => {
            chatAutoScroll = isNearBottom(chatContainer, 90);
        }, { passive: true });
    }
    const _initThoughtContainer = document.getElementById("thought-container");
    if (_initThoughtContainer) {
        _initThoughtContainer.addEventListener("scroll", () => {
            thoughtAutoScroll = isNearBottom(_initThoughtContainer, 60);
        }, { passive: true });
    }

    function scrollChat(force = false) {
        if (chatContainer && (force || chatAutoScroll)) {
            chatContainer.scrollTop = chatContainer.scrollHeight;
        }
    }

    // ESCAPE HTML FOR SAFETY
    function escapeHtml(str) {
        if (!str) return "";
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;");
    }

    // FORMAT MARKDOWN & CODE BLOCKS WITH COPY BUTTON & THINK ACCORDION & REAL-TIME ACTIVITY STEPS
    function formatMarkdown(rawText, isComplete = false, stableTlId = null) {
        if (!rawText) return "";

        let stepsHtml = "";
        let thoughtHtml = "";
        let contentText = rawText;

        // Extract <!--STEP:...--> activity indicators & <think>...</think> blocks
        // and combine them into ONE compact, collapsible Tool & Thinking Timeline.
        const parsedSteps = [];
        const stepMatches = contentText.match(/<!--STEP:(START|DONE)(?::([a-zA-Z0-9_\-]+))?:(.*?)-->/g);
        if (stepMatches && stepMatches.length > 0) {
            const stepsMap = new Map();

            stepMatches.forEach(tag => {
                const m = tag.match(/<!--STEP:(START|DONE)(?::([a-zA-Z0-9_\-]+))?:(.*?)-->/);
                if (m) {
                    const status = m[1];
                    let key = m[2];
                    const label = m[3] ? m[3].trim() : "";

                    if (!key) {
                        if (label.includes("🔍") || label.toLowerCase().includes("analysier") || label.toLowerCase().includes("systemkontext")) key = "analysis";
                        else if (label.includes("🧠") && (label.toLowerCase().includes("speicher") || label.toLowerCase().includes("gesichert") || label.toLowerCase().includes("verankert"))) key = "memory_learn";
                        else if (label.includes("🧠") || label.toLowerCase().includes("gedächtnis") || label.toLowerCase().includes("memory")) key = "memory";
                        else if (label.includes("🌐") || label.toLowerCase().includes("web") || label.toLowerCase().includes("online")) key = "websearch";
                        else if (label.includes("📁") || label.toLowerCase().includes("datei") || label.toLowerCase().includes("projektdatei")) key = "file_op";
                        else if (label.includes("📄") || label.toLowerCase().includes("quellcode") || label.toLowerCase().includes("lese")) key = "file";
                        else if (label.includes("⚡") || label.toLowerCase().includes("aktion") || label.toLowerCase().includes("tool")) key = "tool";
                        else if (label.includes("🔥") || label.toLowerCase().includes("generier") || label.toLowerCase().includes("antwort")) key = "generate";
                        else key = label;
                    }

                    if (stepsMap.has(key)) {
                        const existing = stepsMap.get(key);
                        existing.status = status;
                        if (label) existing.label = label;
                    } else {
                        stepsMap.set(key, { id: key, status: status, label: label });
                    }
                }
            });

            contentText = contentText.replace(/<!--STEP:(START|DONE)(?::[a-zA-Z0-9_\-]+)?:.*?-->/g, "");

            const nonStepText = contentText.replace(/<think>[\s\S]*?<\/think>/g, "").trim();
            const hasStartedGenerating = nonStepText.length > 0 || contentText.includes("<think>");

            stepsMap.forEach((step, key) => {
                if (isComplete) {
                    step.status = "DONE";
                } else if (hasStartedGenerating && key !== "generate") {
                    step.status = "DONE";
                }
                parsedSteps.push(step);
            });
        }

        // Extract ALL <think>...</think> blocks (supports multi-round tool-calling & live streaming)
        let thoughtBody = "";
        let hasOpenThink = false;
        if (contentText.includes("<think>")) {
            const parts = contentText.split("<think>");
            let outsideText = parts[0] || "";
            const thoughtChunks = [];

            for (let i = 1; i < parts.length; i++) {
                const seg = parts[i];
                const closeIdx = seg.indexOf("</think>");
                if (closeIdx !== -1) {
                    const tBody = seg.slice(0, closeIdx).trim();
                    if (tBody) thoughtChunks.push(tBody);
                    outsideText += seg.slice(closeIdx + "</think>".length);
                } else {
                    const tBody = seg.trim();
                    if (tBody) thoughtChunks.push(tBody);
                    hasOpenThink = true;
                }
            }

            thoughtBody = thoughtChunks.join("\n\n---\n\n");
            contentText = outsideText;
        }

        // Build unified compact collapsible Tool & Thinking Timeline
        if (parsedSteps.length > 0 || thoughtBody) {
            window._openTimelines = window._openTimelines || new Set();
            const hashSeed = parsedSteps.map(s => s.id).join("|") + "|" + (contentText.trim().slice(0, 60) || thoughtBody.slice(0, 60));
            const tlId = stableTlId || ("tl-" + simpleHash(hashSeed));
            const isOpen = window._openTimelines.has(tlId);

            let hasRunning = hasOpenThink;
            let doneCount = 0;
            let toolCount = 0;
            let activeLabel = "";

            let rowsHtml = "";
            parsedSteps.forEach(step => {
                const isDone = step.status === "DONE";
                if (isDone) doneCount++;
                else {
                    hasRunning = true;
                    activeLabel = step.label;
                }
                const isTool = step.id.startsWith("tool_") || step.label.includes("🔧") || step.label.includes("🛡️") || step.label.includes("↩️");
                if (isTool) toolCount++;
                const isBlocked = step.label.includes("🛡️") || step.label.includes("⚠️");
                const dotClass = !isDone ? "running" : (isBlocked ? "warn" : "done");

                rowsHtml += `
                    <div class="tl-step ${!isDone ? 'is-running' : ''}">
                        <span class="tl-dot ${dotClass}"></span>
                        <span class="tl-label">${escapeHtml(step.label)}</span>
                    </div>
                `;
            });

            if (thoughtBody) {
                rowsHtml += `
                    <div class="tl-thought-box">
                        <div class="tl-thought-title">🧠 Gedankenprozess${hasOpenThink ? ' (läuft…)' : ''}</div>
                        <div class="tl-thought-text">${escapeHtml(thoughtBody)}</div>
                    </div>
                `;
            }

            let summaryText = "";
            if (hasRunning) {
                const hint = activeLabel
                    ? activeLabel.replace(/^[🔍🧠🔧🛡️⚡🔥📄📁🌐⏳✅\s]+/, "").slice(0, 44)
                    : (hasOpenThink ? "Denkt nach…" : "Verarbeitet…");
                summaryText = `Arbeitet… · ${hint}`;
            } else {
                const metaParts = [];
                if (parsedSteps.length > 0) metaParts.push(`${parsedSteps.length} ${parsedSteps.length === 1 ? 'Schritt' : 'Schritte'}`);
                if (toolCount > 0) metaParts.push(`${toolCount} ${toolCount === 1 ? 'Tool' : 'Tools'}`);
                if (thoughtBody) metaParts.push("Gedanken");
                summaryText = metaParts.join(" · ");
            }

            stepsHtml = `
                <div class="phoenix-timeline ${isOpen ? 'is-open' : ''} ${hasRunning ? 'is-running' : 'is-done'}" id="${tlId}">
                    <button type="button" class="tl-trigger" onclick="togglePhoenixTimeline('${tlId}')">
                        <span class="tl-status-dot ${hasRunning ? 'running' : 'done'}"></span>
                        <span class="tl-summary">${escapeHtml(summaryText)}</span>
                        <span class="tl-chevron">▸</span>
                    </button>
                    <div class="tl-body">
                        ${rowsHtml}
                    </div>
                </div>
            `;
        }

        // Render main markdown content using marked.js if available, else fallback
        let rendered = "";
        const cleanContent = contentText.trim();
        if (cleanContent) {
            if (typeof marked !== "undefined" && typeof marked.parse === "function") {
                try {
                    marked.setOptions({
                        gfm: true,
                        breaks: true,
                    });
                    rendered = marked.parse(cleanContent);
                } catch (e) {
                    console.warn("marked.parse error, using fallback:", e);
                    rendered = fallbackFormatMarkdown(cleanContent);
                }
            } else {
                rendered = fallbackFormatMarkdown(cleanContent);
            }

            // Enhance code blocks with custom headers and copy buttons
            rendered = enhanceCodeBlocks(rendered);
        }

        return stepsHtml + thoughtHtml + rendered;
    }

    // TOGGLE UNIFIED PHOENIX TIMELINE
    window.togglePhoenixTimeline = function (id) {
        window._openTimelines = window._openTimelines || new Set();
        const el = document.getElementById(id);
        if (!el) return;
        const willOpen = !el.classList.contains("is-open");
        el.classList.toggle("is-open", willOpen);
        if (willOpen) window._openTimelines.add(id);
        else window._openTimelines.delete(id);
    };

    // TOGGLE ACTION STEPS ACCORDION (legacy fallback)
    window.toggleActionSteps = function (id) {
        const el = document.getElementById(id);
        if (el) {
            el.classList.toggle("is-collapsed");
        }
    };

    // TOGGLE THOUGHT ACCORDION
    window.toggleThought = function (id) {
        const el = document.getElementById(id);
        if (el) {
            el.classList.toggle("open");
        }
    };

    // FALLBACK LIGHTWEIGHT MARKDOWN PARSER
    function fallbackFormatMarkdown(text) {
        if (!text) return "";
        let t = escapeHtml(text);
        t = t.replace(/```([a-zA-Z0-9_+\-]*)\s*([\s\S]*?)```/g, function (match, lang, code) {
            return `<pre><code class="language-${lang}">${code}</code></pre>`;
        });
        t = t.replace(/`([^`]+)`/g, "<code>$1</code>");
        t = t.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
        t = t.replace(/\n/g, "<br>");
        return t;
    }

    // DETERMINISTIC CODE ID HASH & EXECUTION CACHE
    window._executedSnippets = window._executedSnippets || new Map();

    function simpleHash(str) {
        let hash = 0;
        for (let i = 0; i < str.length; i++) {
            hash = ((hash << 5) - hash) + str.charCodeAt(i);
            hash |= 0;
        }
        return Math.abs(hash).toString(36);
    }

    // ENHANCE PRE/CODE TAGS WITH BEAUTIFUL HEADER, COPY BUTTON & CODE RUNNER
    function enhanceCodeBlocks(html) {
        if (!html) return "";
        return html.replace(/<pre><code(?:\s+class="language-([a-zA-Z0-9_\-]+)")?>([\s\S]*?)<\/code><\/pre>/gi, function (match, lang, code) {
            const cleanLang = (lang || "code").trim();
            const codeId = "code-" + simpleHash(cleanLang + ":" + code);
            const isPython = cleanLang.toLowerCase() === "python" || cleanLang.toLowerCase() === "py";
            const runBtn = isPython
                ? `<button type="button" class="run-btn" id="run-btn-${codeId}" onclick="runPythonSnippet('${codeId}')">▶ Ausführen</button>`
                : "";

            let consoleHtml = "";
            if (window._executedSnippets && window._executedSnippets.has(codeId)) {
                const prev = window._executedSnippets.get(codeId);
                const statusClass = prev.isOk ? "success" : "error";
                const statusBadge = prev.isOk ? "✅ Erfolgreich" : "❌ Fehler";
                consoleHtml = `
                    <div class="code-console" id="console-${codeId}" style="display: block;">
                        <div class="console-header ${statusClass}">
                            <div class="console-header-left">
                                <span class="console-tag">⚡ Terminal Output</span>
                                <span class="console-duration">Dauer: ${prev.ms}</span>
                            </div>
                            <span class="console-badge ${statusClass}">${statusBadge} [Exit ${prev.exitCode}]</span>
                        </div>
                        <div class="console-output ${prev.isOk ? '' : 'error'}">${escapeHtml(prev.outputText)}</div>
                    </div>
                `;
            } else {
                consoleHtml = `<div class="code-console" id="console-${codeId}" style="display: none;"></div>`;
            }

            return `
                <pre class="code-block" id="block-${codeId}">
                    <div class="code-header">
                        <span class="code-lang">${escapeHtml(cleanLang)}</span>
                        <div class="code-header-actions">
                            ${runBtn}
                            <button type="button" class="copy-btn" onclick="copyCode('${codeId}')">📋 Kopieren</button>
                        </div>
                    </div>
                    <code id="${codeId}">${code}</code>
                    ${consoleHtml}
                </pre>
            `;
        });
    }

    // INITIALIZE HISTORICAL MESSAGES ON LOAD
    function renderHistoricalMessages() {
        const bubbles = document.querySelectorAll(".chat-bubble");
        bubbles.forEach(bubble => {
            const contentDiv = bubble.querySelector(".message-content") || bubble.querySelector("div:not(.role-tag)");
            if (contentDiv && !contentDiv.dataset.formatted) {
                const raw = contentDiv.getAttribute("data-raw-content") !== null
                    ? contentDiv.getAttribute("data-raw-content")
                    : (contentDiv.innerText || contentDiv.textContent || "");
                if (bubble.classList.contains("user")) {
                    contentDiv.innerHTML = escapeHtml(raw).replace(/\n/g, "<br>");
                } else {
                    contentDiv.innerHTML = formatMarkdown(raw, true);
                }
                contentDiv.dataset.formatted = "true";
            }
        });
    }

    renderHistoricalMessages();

    // Immediately jump to latest message on page load / refresh
    scrollChat(true);
    requestAnimationFrame(() => scrollChat(true));
    setTimeout(() => scrollChat(true), 80);

    // GLOBAL COPY CODE FUNCTION
    window.copyCode = function (codeId) {
        const codeEl = document.getElementById(codeId);
        if (!codeEl) return;
        const text = codeEl.innerText || codeEl.textContent || "";
        navigator.clipboard.writeText(text).then(() => {
            const btn = codeEl.parentElement ? codeEl.parentElement.querySelector(".copy-btn") : null;
            if (btn) {
                const orig = btn.innerText;
                btn.innerText = "✅ Kopiert!";
                setTimeout(() => { btn.innerText = orig; }, 2000);
            }
        }).catch(err => {
            console.error("Fehler beim Kopieren:", err);
        });
    };

    // GLOBAL RUN PYTHON SNIPPET FUNCTION
    window.runPythonSnippet = async function (codeId) {
        const codeEl = document.getElementById(codeId);
        const consoleEl = document.getElementById("console-" + codeId);
        const runBtn = document.getElementById("run-btn-" + codeId);
        if (!codeEl) return;

        const rawCode = codeEl.innerText || codeEl.textContent || "";
        if (!rawCode.trim()) return;

        if (consoleEl) {
            consoleEl.style.display = "block";
            consoleEl.innerHTML = `
                <div class="console-header">
                    <span class="console-tag">⏳ Führe Code in Python venv Sandbox aus...</span>
                </div>
            `;
        }
        if (runBtn) {
            runBtn.disabled = true;
            runBtn.innerHTML = "⏳ Läuft...";
        }

        try {
            const res = await fetch("/api/coder/run_snippet", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ code: rawCode, timeout: 15 }),
            });
            const data = await res.json();

            const isOk = Boolean(data.ok);
            const exitCode = data.exit_code !== undefined ? data.exit_code : (isOk ? 0 : 1);
            const ms = data.duration_ms ? data.duration_ms.toFixed(1) + "ms" : "0ms";
            const statusClass = isOk ? "success" : "error";
            const statusBadge = isOk ? "✅ Erfolgreich" : "❌ Fehler";

            let outputText = data.stdout || "";
            if (data.stderr) {
                if (outputText) outputText += "\n\n";
                outputText += data.stderr;
            }
            if (!outputText.trim()) {
                outputText = "(Script beendet ohne Konsolenausgabe)";
            }

            // Save in persistent execution map
            window._executedSnippets.set(codeId, {
                isOk,
                exitCode,
                ms,
                outputText,
            });

            const freshConsoleEl = document.getElementById("console-" + codeId);
            if (freshConsoleEl) {
                freshConsoleEl.style.display = "block";
                freshConsoleEl.innerHTML = `
                    <div class="console-header ${statusClass}">
                        <div class="console-header-left">
                            <span class="console-tag">⚡ Terminal Output</span>
                            <span class="console-duration">Dauer: ${ms}</span>
                        </div>
                        <span class="console-badge ${statusClass}">${statusBadge} [Exit ${exitCode}]</span>
                    </div>
                    <div class="console-output ${isOk ? '' : 'error'}">${escapeHtml(outputText)}</div>
                `;
            }
        } catch (err) {
            const freshConsoleEl = document.getElementById("console-" + codeId);
            if (freshConsoleEl) {
                freshConsoleEl.style.display = "block";
                freshConsoleEl.innerHTML = `
                    <div class="console-header error">
                        <span class="console-tag">❌ Verbindungsfehler</span>
                    </div>
                    <div class="console-output error">${escapeHtml(err.message)}</div>
                `;
            }
        } finally {
            const freshRunBtn = document.getElementById("run-btn-" + codeId);
            if (freshRunBtn) {
                freshRunBtn.disabled = false;
                freshRunBtn.innerHTML = "▶ Ausführen";
            }
            scrollChat();
        }
    };

    // SUBMIT CHAT FORM
    if (chatForm) {
        chatForm.addEventListener("submit", async function (e) {
            e.preventDefault();

            const message = promptInput ? promptInput.value.trim() : "";
            if (!message) return;

            if (promptInput) promptInput.value = "";

            const welcomeEl = document.getElementById("chatWelcome");
            if (welcomeEl) welcomeEl.remove();

            // User Message Bubble (clean pill)
            const userBubble = document.createElement("div");
            userBubble.className = "chat-bubble user";
            userBubble.innerHTML = `<div class="message-content">${escapeHtml(message)}</div>`;
            chatContainer.appendChild(userBubble);

            // Assistant Message Bubble Placeholder (Claude/ChatGPT style)
            const aiId = "ai-stream-" + Date.now();
            const aiBubble = document.createElement("div");
            aiBubble.className = "chat-bubble assistant";
            aiBubble.innerHTML = `<div class="role-tag"><span class="phoenix-avatar">🔥</span><span class="phoenix-name">Phoenix</span><button type="button" class="btn-speak-msg" onclick="speakAssistantBubble(this)" title="Antwort vorlesen">🔊</button></div><div id="${aiId}" class="message-content"></div>`;
            chatContainer.appendChild(aiBubble);

            scrollChat();

            if (sendBtn) sendBtn.disabled = true;
            if (stopBtn) stopBtn.disabled = false;
            if (inferenceStatusEl) {
                inferenceStatusEl.innerText = "Thinking...";
                inferenceStatusEl.className = "running";
            }

            const startTime = performance.now();
            let charCount = 0;
            let rawBuffer = "";

            if (window.PhoenixStreamTTS) window.PhoenixStreamTTS.reset();
            abortController = new AbortController();

            try {
                const response = await fetch("/chat", {
                    method: "POST",
                    headers: { "Content-Type": "application/x-www-form-urlencoded" },
                    body: new URLSearchParams({ prompt: message }),
                    signal: abortController.signal,
                });

                if (!response.ok) {
                    throw new Error(`HTTP ${response.status}: ${response.statusText}`);
                }

                const reader = response.body.getReader();
                const decoder = new TextDecoder();
                const aiElement = document.getElementById(aiId);

                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;

                    const chunk = decoder.decode(value, { stream: true });
                    charCount += chunk.length;
                    rawBuffer += chunk;

                    // REAL-TIME THOUGHT & ANSWER PARSER (<think>...</think>)
                    let thoughtContent = "";
                    let displayAnswer = rawBuffer;

                    const thoughtContainer = document.getElementById("thought-container");
                    const thoughtStatusEl = document.getElementById("thought-status");

                    if (rawBuffer.includes("<think>")) {
                        const parts = rawBuffer.split("<think>");
                        let outsideText = parts[0] || "";
                        const thoughtChunks = [];
                        let hasOpenThink = false;

                        for (let i = 1; i < parts.length; i++) {
                            const seg = parts[i];
                            const closeIdx = seg.indexOf("</think>");
                            if (closeIdx !== -1) {
                                const tBody = seg.slice(0, closeIdx).trim();
                                if (tBody) thoughtChunks.push(tBody);
                                outsideText += seg.slice(closeIdx + "</think>".length);
                            } else {
                                const tBody = seg.trim();
                                if (tBody) thoughtChunks.push(tBody);
                                hasOpenThink = true;
                            }
                        }

                        thoughtContent = thoughtChunks.join("\n\n---\n\n");
                        displayAnswer = outsideText;

                        if (thoughtContainer) {
                            const keepBottom = thoughtAutoScroll && isNearBottom(thoughtContainer, 60);
                            thoughtContainer.innerText = thoughtContent.trim();
                            if (keepBottom) {
                                thoughtContainer.scrollTop = thoughtContainer.scrollHeight;
                            }
                        }
                        if (thoughtStatusEl) {
                            thoughtStatusEl.innerText = !hasOpenThink ? "✅ Gedanken analysiert" : "🧠 Denkt nach...";
                            thoughtStatusEl.style.color = !hasOpenThink ? "#c084fc" : "#eab308";
                        }
                    } else if (rawBuffer.includes("DENKSCHRITTE:") || rawBuffer.includes("GEDANKEN:")) {
                        // Fallback parsing for DENKSCHRITTE: blocks
                        const lines = rawBuffer.split("\n");
                        let thoughtLines = [];
                        let answerLines = [];
                        let inThought = false;

                        for (const line of lines) {
                            if (line.includes("DENKSCHRITTE:") || line.includes("GEDANKEN:")) {
                                inThought = true;
                                continue;
                            }
                            if (line.includes("ANTWORT:") || line.includes("FAZIT:")) {
                                inThought = false;
                                continue;
                            }
                            if (inThought) {
                                thoughtLines.push(line);
                            } else {
                                answerLines.push(line);
                            }
                        }
                        if (thoughtLines.length > 0) {
                            if (thoughtContainer) {
                                const keepBottom = thoughtAutoScroll && isNearBottom(thoughtContainer, 60);
                                thoughtContainer.innerText = thoughtLines.join("\n").trim();
                                if (keepBottom) {
                                    thoughtContainer.scrollTop = thoughtContainer.scrollHeight;
                                }
                            }
                            displayAnswer = answerLines.join("\n").trim();
                        }
                    }

                    if (aiElement) {
                        aiElement.innerHTML = formatMarkdown(rawBuffer, false, "tl-" + aiId);
                    }
                    if (window._phoenixAutoSpeak && window.PhoenixStreamTTS) {
                        window.PhoenixStreamTTS.feed(rawBuffer, aiBubble.querySelector(".btn-speak-msg"));
                    }
                    scrollChat();

                    const seconds = (performance.now() - startTime) / 1000;
                    const tps = seconds > 0 ? (charCount / seconds).toFixed(1) : "0.0";

                    if (tpsEl) tpsEl.innerText = tps;
                    if (durationEl) durationEl.innerText = seconds.toFixed(1) + "s";
                }

                // Stream finished -> format final markdown with isComplete = true
                if (aiElement && rawBuffer) {
                    aiElement.setAttribute("data-raw-content", rawBuffer);
                    aiElement.innerHTML = formatMarkdown(rawBuffer, true, "tl-" + aiId);
                    scrollChat();
                    if (window._phoenixAutoSpeak && window.PhoenixStreamTTS) {
                        window.PhoenixStreamTTS.flush(rawBuffer, aiBubble.querySelector(".btn-speak-msg"));
                    }
                }

            } catch (err) {
                if (err.name !== "AbortError") {
                    console.error("Chat Error:", err);
                    const aiElement = document.getElementById(aiId);
                    if (aiElement) {
                        aiElement.innerHTML += `<br><span style="color:#ef4444;">❌ Fehler: ${escapeHtml(err.message)}</span>`;
                    }
                }
            } finally {
                const aiElement = document.getElementById(aiId);
                if (aiElement && rawBuffer) {
                    aiElement.innerHTML = formatMarkdown(rawBuffer, true);
                }
                if (sendBtn) sendBtn.disabled = false;
                if (stopBtn) stopBtn.disabled = true;
                if (inferenceStatusEl) {
                    inferenceStatusEl.innerText = "Idle";
                    inferenceStatusEl.className = "idle";
                }
            }
        });
    }

    // STOP BUTTON
    if (stopBtn) {
        stopBtn.addEventListener("click", function () {
            if (abortController) {
                abortController.abort();
            }
        });
    }

    // MODEL SELECTION CHANGE
    if (modelSelect) {
        modelSelect.addEventListener("change", async function () {
            const selectedModel = modelSelect.value;
            try {
                const res = await fetch("/set_model", {
                    method: "POST",
                    headers: { "Content-Type": "application/x-www-form-urlencoded" },
                    body: new URLSearchParams({ model: selectedModel }),
                });
                const data = await res.json();
                if (data.ok) {
                    document.getElementById("active-model-display").innerText = data.model;
                }
            } catch (err) {
                console.error("Model set error:", err);
            }
        });
    }

    // SYSTEM MONITOR POLLING
    async function updateStats() {
        try {
            const res = await fetch("/stats");
            if (!res.ok) return;
            const data = await res.json();

            // CPU
            const cpu = Number(data.cpu !== undefined ? data.cpu : (data.cpu_percent || 0));
            const cpuValEl = document.getElementById("cpu-val");
            const cpuBarEl = document.getElementById("cpu-bar");
            if (cpuValEl) cpuValEl.innerText = cpu.toFixed(1) + "%";
            if (cpuBarEl) cpuBarEl.style.width = Math.min(100, cpu) + "%";

            // RAM
            const ram = Number(data.ram !== undefined ? data.ram : (data.ram_percent || 0));
            const ramValEl = document.getElementById("ram-val");
            const ramBarEl = document.getElementById("ram-bar");
            if (ramValEl) ramValEl.innerText = ram.toFixed(1) + "%";
            if (ramBarEl) ramBarEl.style.width = Math.min(100, ram) + "%";

            // GPU (+ live °C temperature if available via AMD ADL)
            const gpu = Number(data.gpu_load !== undefined ? data.gpu_load : (data.gpu_percent || 0));
            const gpuTemp = Number(data.gpu_temp || 0);
            const gpuValEl = document.getElementById("gpu-val");
            const gpuBarEl = document.getElementById("gpu-bar");
            if (gpuValEl) {
                gpuValEl.innerText = gpuTemp > 0 ? `${gpu.toFixed(1)}% · ${gpuTemp.toFixed(0)}°C` : `${gpu.toFixed(1)}%`;
            }
            if (gpuBarEl) gpuBarEl.style.width = Math.min(100, gpu) + "%";

            // Disk Read / Write
            const readMB = Number(data.read_speed !== undefined ? data.read_speed : (data.disk_read_mbs || 0)).toFixed(1);
            const writeMB = Number(data.write_speed !== undefined ? data.write_speed : (data.disk_write_mbs || 0)).toFixed(1);
            const readEl = document.getElementById("disk-read-val");
            const writeEl = document.getElementById("disk-write-val");
            if (readEl) readEl.innerText = readMB + " MB/s";
            if (writeEl) writeEl.innerText = writeMB + " MB/s";

            // Ollama Dot
            const dot = document.getElementById("ollama-dot");
            if (dot) {
                const isOnline = data.ollama !== undefined ? data.ollama : data.ollama_online;
                if (isOnline) {
                    dot.className = "status-dot status-online";
                } else {
                    dot.className = "status-dot status-offline";
                }
            }
        } catch (err) {
            console.debug("Stats update skipped:", err);
        }
    }

    // =========================================================================
    // PHOENIX VOICE CONTROLLER (TTS Audio Player + Browser Mic STT, 0 MB VRAM)
    // =========================================================================
    let activeAudio = null;
    let activeSpeakBtn = null;
    window._phoenixAutoSpeak = localStorage.getItem("phoenix_auto_speak") === "1";

    const autoSpeakBtn = document.getElementById("autoSpeakBtn");
    function updateAutoSpeakUi() {
        if (!autoSpeakBtn) return;
        if (window._phoenixAutoSpeak) {
            autoSpeakBtn.classList.add("is-active");
            autoSpeakBtn.innerText = "🔊";
            autoSpeakBtn.title = "Auto-Vorlesen: AN (Klicken zum Ausschalten)";
        } else {
            autoSpeakBtn.classList.remove("is-active");
            autoSpeakBtn.innerText = "🔇";
            autoSpeakBtn.title = "Auto-Vorlesen: AUS (Klicken zum Einschalten)";
        }
    }
    updateAutoSpeakUi();

    if (autoSpeakBtn) {
        autoSpeakBtn.addEventListener("click", () => {
            window._phoenixAutoSpeak = !window._phoenixAutoSpeak;
            localStorage.setItem("phoenix_auto_speak", window._phoenixAutoSpeak ? "1" : "0");
            if (!window._phoenixAutoSpeak) {
                if (window.PhoenixStreamTTS) window.PhoenixStreamTTS.stop();
                if (activeAudio) {
                    activeAudio.pause();
                    activeAudio = null;
                }
            }
            updateAutoSpeakUi();
        });
    }

    function getSelectedTtsVoice() {
        return localStorage.getItem("phoenix_tts_voice") || "de-DE-SeraphinaMultilingualNeural";
    }

    const voiceSelect = document.getElementById("voiceSelect");
    if (voiceSelect) {
        voiceSelect.value = getSelectedTtsVoice();
        voiceSelect.addEventListener("change", () => {
            localStorage.setItem("phoenix_tts_voice", voiceSelect.value);
            if (typeof window.speakTextViaPhoenix === "function") {
                window.speakTextViaPhoenix("Hallo, so klinge ich jetzt als Phoenix!");
            }
        });
    }

    function resetSpeakBtn(btn) {
        if (!btn) return;
        btn.classList.remove("is-speaking", "is-loading");
        btn.innerText = "🔊";
        btn.title = "Antwort vorlesen";
    }

    // SENTENCE-BY-SENTENCE STREAMING TTS QUEUE (speaks right after the 1st sentence!)
    window._phoenixSpeaking = false;
    window.PhoenixStreamTTS = (function () {
        let sessionId = 0;
        let spokenOffset = 0;
        let queue = []; // array of Promise<string|null> resolving to audio URL
        let playing = false;
        let currentAudio = null;
        let currentBtn = null;

        function extractCleanProse(raw) {
            if (!raw) return "";
            let t = raw.replace(/<!--STEP:.*?-->/g, "");
            // Strip complete <think>...</think> blocks
            t = t.replace(/<think>[\s\S]*?<\/think>/gi, "");
            // If an unclosed <think> is still streaming, drop everything from <think> onward
            const openThink = t.toLowerCase().indexOf("<think>");
            if (openThink !== -1) t = t.slice(0, openThink);
            // Strip fenced code blocks (complete or in-progress)
            t = t.replace(/```[\s\S]*?```/g, " ");
            const openFence = t.indexOf("```");
            if (openFence !== -1) t = t.slice(0, openFence);
            // Strip markdown formatting noise
            t = t.replace(/[#*_`>|]/g, " ").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
            return t.replace(/\s+/g, " ").trim();
        }

        function requestAudioUrl(sentence) {
            return fetch("/api/media/tts", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ text: sentence, voice: getSelectedTtsVoice() }),
            })
                .then(r => r.json())
                .then(d => (d && d.ok && d.url ? d.url : null))
                .catch(() => null);
        }

        async function drainQueue(mySession) {
            if (playing) return;
            playing = true;
            window._phoenixSpeaking = true;
            if (currentBtn) {
                currentBtn.classList.remove("is-loading");
                currentBtn.classList.add("is-speaking");
                currentBtn.innerText = "⏹";
                currentBtn.title = "Vorlesen stoppen";
            }
            while (queue.length > 0 && mySession === sessionId) {
                const urlPromise = queue.shift();
                const url = await urlPromise;
                if (!url || mySession !== sessionId) continue;
                await new Promise(resolve => {
                    const audio = new Audio(url);
                    currentAudio = audio;
                    activeAudio = audio;
                    audio.onended = () => {
                        if (currentAudio === audio) currentAudio = null;
                        if (activeAudio === audio) activeAudio = null;
                        resolve();
                    };
                    audio.onerror = () => {
                        if (currentAudio === audio) currentAudio = null;
                        if (activeAudio === audio) activeAudio = null;
                        resolve();
                    };
                    audio.play().catch(() => resolve());
                });
            }
            if (mySession === sessionId) {
                playing = false;
                window._phoenixSpeaking = false;
                resetSpeakBtn(currentBtn);
            }
        }

        function enqueueSentence(sentence, btn) {
            const clean = sentence.trim();
            if (clean.length < 4) return;
            currentBtn = btn || currentBtn;
            const mySession = sessionId;
            queue.push(requestAudioUrl(clean));
            drainQueue(mySession);
        }

        return {
            reset() {
                this.stop();
                spokenOffset = 0;
            },
            stop() {
                sessionId++;
                spokenOffset = 0;
                queue = [];
                playing = false;
                window._phoenixSpeaking = false;
                if (currentAudio) {
                    try { currentAudio.pause(); } catch (e) {}
                    currentAudio = null;
                }
                resetSpeakBtn(currentBtn);
                currentBtn = null;
            },
            feed(rawBuffer, btn) {
                const prose = extractCleanProse(rawBuffer);
                if (prose.length <= spokenOffset) return;
                const remaining = prose.slice(spokenOffset);
                // Look for completed sentence boundary (. ! ? followed by space)
                const match = remaining.match(/^([\s\S]{18,}?[.!?])(?:\s+|$)/);
                if (match && remaining.length > match[1].length) {
                    const sentence = match[1].trim();
                    spokenOffset += match[0].length;
                    enqueueSentence(sentence, btn);
                }
            },
            flush(rawBuffer, btn) {
                const prose = extractCleanProse(rawBuffer);
                if (prose.length <= spokenOffset) return;
                const tail = prose.slice(spokenOffset).trim();
                spokenOffset = prose.length;
                if (tail.length >= 2) {
                    enqueueSentence(tail, btn);
                }
            },
        };
    })();

    window.speakTextViaPhoenix = async function (rawText, triggerBtn = null) {
        if (window.PhoenixStreamTTS) window.PhoenixStreamTTS.stop();
        if (activeAudio) {
            const wasSame = triggerBtn && activeSpeakBtn === triggerBtn;
            activeAudio.pause();
            activeAudio = null;
            resetSpeakBtn(activeSpeakBtn);
            activeSpeakBtn = null;
            if (wasSame) return;
        }
        if (!rawText || !rawText.trim()) return;

        if (triggerBtn) {
            triggerBtn.classList.add("is-loading");
            triggerBtn.innerText = "⏳";
            triggerBtn.title = "Erzeuge Sprachausgabe…";
        }
        try {
            const res = await fetch("/api/media/tts", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ text: rawText, voice: getSelectedTtsVoice() }),
            });
            const data = await res.json();
            if (!data.ok || !data.url) {
                resetSpeakBtn(triggerBtn);
                return;
            }
            const audio = new Audio(data.url);
            activeAudio = audio;
            activeSpeakBtn = triggerBtn;
            if (triggerBtn) {
                triggerBtn.classList.remove("is-loading");
                triggerBtn.classList.add("is-speaking");
                triggerBtn.innerText = "⏹";
                triggerBtn.title = "Vorlesen stoppen";
            }
            audio.onended = () => {
                if (activeAudio === audio) {
                    activeAudio = null;
                    resetSpeakBtn(activeSpeakBtn);
                    activeSpeakBtn = null;
                }
            };
            audio.onerror = () => {
                if (activeAudio === audio) {
                    activeAudio = null;
                    resetSpeakBtn(activeSpeakBtn);
                    activeSpeakBtn = null;
                }
            };
            await audio.play();
        } catch (err) {
            console.warn("TTS playback error:", err);
            resetSpeakBtn(triggerBtn);
        }
    };

    window.speakAssistantBubble = function (btn) {
        const bubble = btn ? btn.closest(".chat-bubble") : null;
        if (!bubble) return;
        const contentEl = bubble.querySelector(".message-content");
        if (!contentEl) return;
        const raw = contentEl.getAttribute("data-raw-content") || contentEl.innerText || "";
        window.speakTextViaPhoenix(raw, btn);
    };

    // Browser Web Speech API Microphone (de-DE, 0 MB VRAM)
    const micBtn = document.getElementById("micBtn");
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (micBtn) {
        if (!SpeechRec) {
            micBtn.style.display = "none";
        } else {
            let recognition = null;
            let listening = false;
            micBtn.addEventListener("click", () => {
                if (listening && recognition) {
                    recognition.stop();
                    return;
                }
                recognition = new SpeechRec();
                recognition.lang = "de-DE";
                recognition.interimResults = true;
                recognition.continuous = false;

                const baseText = promptInput ? promptInput.value.trim() : "";
                listening = true;
                micBtn.classList.add("is-recording");
                micBtn.title = "Aufnahme läuft… (Klicken zum Stoppen)";

                recognition.onresult = (event) => {
                    let transcript = "";
                    for (let i = 0; i < event.results.length; i++) {
                        transcript += event.results[i][0].transcript;
                    }
                    if (promptInput) {
                        promptInput.value = baseText ? `${baseText} ${transcript}` : transcript;
                    }
                };
                recognition.onerror = () => {
                    listening = false;
                    micBtn.classList.remove("is-recording");
                    micBtn.title = "Spracheingabe (Mikrofon)";
                };
                recognition.onend = () => {
                    listening = false;
                    micBtn.classList.remove("is-recording");
                    micBtn.title = "Spracheingabe (Mikrofon)";
                    if (promptInput) promptInput.focus();
                };
                recognition.start();
            });
        }
    }

    // Poll stats every 2 seconds
    setInterval(updateStats, 2000);
    updateStats();

    // Auto-start conversational onboarding if triggered via ?onboarding=1
    try {
        const params = new URLSearchParams(window.location.search);
        if (params.get("onboarding") === "1" && promptInput && chatForm) {
            window.history.replaceState({}, document.title, window.location.pathname);
            promptInput.value = "Hallo! Lass uns kurz unser Kennenlern-Ritual (Onboarding) starten.";
            setTimeout(() => {
                if (typeof chatForm.requestSubmit === "function") chatForm.requestSubmit();
                else chatForm.dispatchEvent(new Event("submit", { cancelable: true }));
            }, 350);
        }
    } catch (e) {}
});
