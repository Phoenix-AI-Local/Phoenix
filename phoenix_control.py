"""
Phoenix AI Server Control Center (Native Desktop GUI).

Provides a clean dark-mode Windows/Linux desktop window using Python's built-in
Tkinter (0 external dependencies, 0 extra VRAM) to:
- Start, stop, and restart the Phoenix Flask server (`app.py`)
- Monitor live status of Phoenix (`:5000`) and `llama-server` (`:8088`) + loaded model
- Unload the local LLM from VRAM with one click (e.g. before gaming)
- View live color-coded console logs for both Phoenix (`app.py`) and `llama_server.log`
- Open Phoenix Web-UI or Metrics directly in the browser
"""

from __future__ import annotations

import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
PID_FILE = os.path.join(ROOT_DIR, "data", "phoenix_server.pid")
LLAMA_LOG_FILE = os.path.join(ROOT_DIR, "logs", "llama_server.log")
LLM_CONFIG_FILE = os.path.join(ROOT_DIR, "data", "llm_config.json")
PHOENIX_URL = "http://127.0.0.1:5000"
LLAMA_HEALTH_URL = "http://127.0.0.1:8088/health"

try:
    if ROOT_DIR not in sys.path:
        sys.path.insert(0, ROOT_DIR)
    from modules.llm import native_engine as _native_engine
except Exception:
    _native_engine = None

try:
    from modules.core import i18n as _i18n
except Exception:
    _i18n = None


def _tr(key: str, default: str) -> str:
    if _i18n is not None:
        val = _i18n.t(key)
        if val and val != key:
            return val
    return default

# Dark theme palette matching Phoenix Dashboard
BG_MAIN = "#0b1120"
BG_CARD = "#111827"
BG_CONSOLE = "#060a13"
BG_BTN = "#1e293b"
BG_BTN_HOVER = "#334155"
FG_TEXT = "#e2e8f0"
FG_MUTED = "#94a3b8"
ACCENT_ORANGE = "#f97316"
ACCENT_GREEN = "#22c55e"
ACCENT_RED = "#ef4444"
ACCENT_YELLOW = "#eab308"
ACCENT_BLUE = "#38bdf8"
BORDER_COLOR = "#1e293b"


def _resolve_python_exe() -> str:
    candidates = [
        os.path.join(ROOT_DIR, "venv", "Scripts", "python.exe"),
        os.path.join(ROOT_DIR, ".venv", "Scripts", "python.exe"),
        os.path.join(ROOT_DIR, "venv", "bin", "python"),
        os.path.join(ROOT_DIR, ".venv", "bin", "python"),
        sys.executable,
    ]
    for path in candidates:
        if path and os.path.isfile(path) and not path.lower().endswith("pythonw.exe"):
            return path
    # Fallback: swap pythonw.exe -> python.exe
    if sys.executable.lower().endswith("pythonw.exe"):
        alt = sys.executable[:-11] + "python.exe"
        if os.path.isfile(alt):
            return alt
    return sys.executable


def _http_get_json(url: str, timeout: float = 1.2) -> Optional[dict]:
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return json.loads(raw) if raw.strip() else {}
    except Exception:
        return None


def _http_post_json(url: str, timeout: float = 4.0) -> Optional[dict]:
    try:
        req = urllib.request.Request(
            url,
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return json.loads(raw) if raw.strip() else {}
    except Exception:
        return None


def _read_pid_file() -> Optional[int]:
    try:
        if os.path.isfile(PID_FILE):
            with open(PID_FILE, "r", encoding="utf-8") as f:
                val = int(f.read().strip())
                return val if val > 0 else None
    except Exception:
        return None
    return None


def _kill_pid(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=5,
            )
        else:
            os.kill(pid, signal.SIGTERM)
    except Exception:
        pass


class PhoenixControlApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Phoenix AI — Server Control Center")
        self.root.geometry("1040x680")
        self.root.minsize(820, 520)
        self.root.configure(bg=BG_MAIN)

        self.proc: Optional[subprocess.Popen] = None
        self.server_start_ts: Optional[float] = None
        self.log_queue: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self.auto_scroll = tk.BooleanVar(value=True)
        self.compact_llama = tk.BooleanVar(value=True)
        self._llama_log_offset = 0
        self._closing = False
        self._phoenix_online = False
        self._llama_online = False

        self._configure_styles()
        self._build_ui()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Start background pollers
        self._poll_log_queue()
        self._poll_llama_log()
        self._start_health_thread()

        self._append_console("phoenix", f"[Control] Arbeitsverzeichnis: {ROOT_DIR}\n", "info")
        self._append_console("phoenix", f"[Control] Python: {_resolve_python_exe()}\n", "info")
        self._append_console(
            "phoenix",
            "[Control] Bereit. Klicke auf 'Start' oder verbinde dich mit einem bereits laufenden Server.\n",
            "ok",
        )

    def _configure_styles(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TNotebook", background=BG_MAIN, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=BG_BTN,
            foreground=FG_MUTED,
            padding=(14, 6),
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", BG_CARD)],
            foreground=[("selected", ACCENT_ORANGE)],
        )

    def _make_btn(
        self,
        parent: tk.Widget,
        text: str,
        command,
        bg: str = BG_BTN,
        fg: str = FG_TEXT,
        active_bg: str = BG_BTN_HOVER,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=12,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )

    def _build_ui(self) -> None:
        # ── Top Header & Status Cards ──────────────────────────────────────
        header = tk.Frame(self.root, bg=BG_CARD, padx=16, pady=12, highlightbackground=BORDER_COLOR, highlightthickness=1)
        header.pack(fill="x", padx=12, pady=(12, 8))

        title_row = tk.Frame(header, bg=BG_CARD)
        title_row.pack(fill="x")

        tk.Label(
            title_row,
            text="🔥 PHOENIX AI",
            bg=BG_CARD,
            fg=ACCENT_ORANGE,
            font=("Segoe UI", 14, "bold"),
        ).pack(side="left")

        tk.Label(
            title_row,
            text="Server Control Center",
            bg=BG_CARD,
            fg=FG_MUTED,
            font=("Segoe UI", 11),
            padx=8,
        ).pack(side="left")

        self.uptime_label = tk.Label(
            title_row,
            text="Uptime: --:--:--",
            bg=BG_CARD,
            fg=FG_MUTED,
            font=("Consolas", 9),
        )
        self.uptime_label.pack(side="right")

        self._lang_btn = self._make_btn(
            title_row,
            ("DE | EN" if (_i18n is None or _i18n.get_language() == "de") else "EN | DE"),
            self._toggle_language,
            bg=BG_BTN,
            fg=ACCENT_BLUE,
        )
        self._lang_btn.pack(side="right", padx=(0, 10))

        # Status pills row
        status_row = tk.Frame(header, bg=BG_CARD)
        status_row.pack(fill="x", pady=(10, 0))

        self.phoenix_dot = tk.Label(status_row, text="●", bg=BG_CARD, fg=ACCENT_RED, font=("Segoe UI", 12))
        self.phoenix_dot.pack(side="left")
        self.phoenix_status_lbl = tk.Label(
            status_row,
            text="Phoenix Server (:5000): Prüfe...",
            bg=BG_CARD,
            fg=FG_TEXT,
            font=("Segoe UI", 9, "bold"),
            padx=6,
        )
        self.phoenix_status_lbl.pack(side="left")

        tk.Label(status_row, text="  |  ", bg=BG_CARD, fg=BORDER_COLOR).pack(side="left")

        self.llama_dot = tk.Label(status_row, text="●", bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 12))
        self.llama_dot.pack(side="left")
        self.llama_status_lbl = tk.Label(
            status_row,
            text="llama-server (:8088): Stand-by",
            bg=BG_CARD,
            fg=FG_TEXT,
            font=("Segoe UI", 9, "bold"),
            padx=6,
        )
        self.llama_status_lbl.pack(side="left")

        # ── Action Toolbar ─────────────────────────────────────────────────
        toolbar = tk.Frame(self.root, bg=BG_MAIN)
        toolbar.pack(fill="x", padx=12, pady=(0, 8))

        self.btn_start = self._make_btn(toolbar, _tr("ctrl.start", "Start"), self.start_server, bg="#15803d", active_bg="#16a34a")
        self.btn_start.pack(side="left", padx=(0, 6))

        self.btn_stop = self._make_btn(toolbar, _tr("ctrl.stop", "Stop"), self.stop_server, bg="#b91c1c", active_bg="#dc2626")
        self.btn_stop.pack(side="left", padx=(0, 6))

        self.btn_restart = self._make_btn(toolbar, _tr("ctrl.restart", "Neustart"), self.restart_server, bg="#c2410c", active_bg=ACCENT_ORANGE)
        self.btn_restart.pack(side="left", padx=(0, 14))

        self.btn_open_ui = self._make_btn(toolbar, _tr("ctrl.open_ui", "Web-UI öffnen"), lambda: webbrowser.open(PHOENIX_URL))
        self.btn_open_ui.pack(side="left", padx=(0, 6))
        self.btn_metrics = self._make_btn(toolbar, _tr("ctrl.metrics", "Metriken"), lambda: webbrowser.open(f"{PHOENIX_URL}/metrics_view"))
        self.btn_metrics.pack(side="left", padx=(0, 6))
        self.btn_unload = self._make_btn(toolbar, _tr("ctrl.unload_vram", "VRAM freigeben (LLM entladen)"), self.unload_llm, bg="#1e3a5f", active_bg="#2563eb")
        self.btn_unload.pack(side="left", padx=(0, 6))

        # Right-side console controls
        self.btn_clear = self._make_btn(toolbar, _tr("ctrl.clear", "Leeren"), self.clear_active_console)
        self.btn_clear.pack(side="right")
        tk.Checkbutton(
            toolbar,
            text="Auto-Scroll",
            variable=self.auto_scroll,
            bg=BG_MAIN,
            fg=FG_MUTED,
            selectcolor=BG_CARD,
            activebackground=BG_MAIN,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
        ).pack(side="right", padx=(0, 10))
        self.chk_compact = tk.Checkbutton(
            toolbar,
            text=_tr("ctrl.compact_log", "Kompakt-Log"),
            variable=self.compact_llama,
            command=self._reload_llama_console,
            bg=BG_MAIN,
            fg=ACCENT_BLUE,
            selectcolor=BG_CARD,
            activebackground=BG_MAIN,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9, "bold"),
        )
        self.chk_compact.pack(side="right", padx=(0, 10))

        # ── Tabbed Live Console ────────────────────────────────────────────
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.phoenix_console = self._create_console_tab(_tr("ctrl.tab_server", "Phoenix Server (app.py)"))
        self.llama_console = self._create_console_tab(_tr("ctrl.tab_llama", "llama-server.log (LLM / VRAM)"))
        self._create_llm_config_tab(_tr("ctrl.tab_config", "LLM-Konfiguration"))

    def _create_console_tab(self, title: str) -> tk.Text:
        frame = tk.Frame(self.notebook, bg=BG_CONSOLE)
        self.notebook.add(frame, text=title)

        scrollbar = tk.Scrollbar(frame, bg=BG_CARD, troughcolor=BG_CONSOLE)
        scrollbar.pack(side="right", fill="y")

        txt = tk.Text(
            frame,
            bg=BG_CONSOLE,
            fg=FG_TEXT,
            insertbackground=ACCENT_ORANGE,
            selectbackground="#334155",
            font=("Consolas", 9),
            wrap="word",
            state="disabled",
            bd=0,
            padx=10,
            pady=8,
            yscrollcommand=scrollbar.set,
        )
        txt.pack(fill="both", expand=True)
        scrollbar.config(command=txt.yview)

        txt.tag_config("error", foreground=ACCENT_RED)
        txt.tag_config("warn", foreground=ACCENT_YELLOW)
        txt.tag_config("ok", foreground=ACCENT_GREEN)
        txt.tag_config("info", foreground=ACCENT_BLUE)
        txt.tag_config("muted", foreground=FG_MUTED)
        return txt

    def _load_llm_cfg_dict(self) -> dict:
        if _native_engine is not None:
            try:
                return _native_engine.load_llm_config()
            except Exception:
                pass
        if os.path.isfile(LLM_CONFIG_FILE):
            try:
                with open(LLM_CONFIG_FILE, "r", encoding="utf-8") as fp:
                    return json.load(fp)
            except Exception:
                pass
        return {"global": {}, "categories": {}, "model_overrides": {}}

    def _save_llm_cfg_dict(self, cfg: dict) -> dict:
        if _native_engine is not None:
            return _native_engine.save_llm_config(cfg)
        os.makedirs(os.path.dirname(LLM_CONFIG_FILE), exist_ok=True)
        with open(LLM_CONFIG_FILE, "w", encoding="utf-8") as fp:
            json.dump(cfg, fp, ensure_ascii=False, indent=2)
        return cfg

    def _create_llm_config_tab(self, title: str) -> None:
        outer = tk.Frame(self.notebook, bg=BG_MAIN)
        self.notebook.add(outer, text=title)

        canvas = tk.Canvas(outer, bg=BG_MAIN, highlightthickness=0, bd=0)
        vbar = tk.Scrollbar(outer, orient="vertical", command=canvas.yview, bg=BG_CARD, troughcolor=BG_MAIN)
        body = tk.Frame(canvas, bg=BG_MAIN, padx=14, pady=12)
        body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))
        canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def _on_wheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", _on_wheel))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))

        def _entry(parent, var, width=10):
            return tk.Entry(
                parent,
                textvariable=var,
                width=width,
                bg=BG_CONSOLE,
                fg=FG_TEXT,
                insertbackground=ACCENT_ORANGE,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER_COLOR,
                highlightcolor=ACCENT_BLUE,
                font=("Consolas", 9),
            )

        def _chk(parent, text, var):
            return tk.Checkbutton(
                parent,
                text=text,
                variable=var,
                bg=BG_CARD,
                fg=FG_TEXT,
                selectcolor=BG_CONSOLE,
                activebackground=BG_CARD,
                activeforeground="#ffffff",
                font=("Segoe UI", 9),
            )

        # Header info
        tk.Label(
            body,
            text=f"Datei: {LLM_CONFIG_FILE}  (Änderungen gelten direkt ab dem nächsten Modell-Laden)",
            bg=BG_MAIN,
            fg=FG_MUTED,
            font=("Consolas", 8),
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        self._cfg_vars: dict = {}
        self._cfg_cat_vars: dict = {}
        self._cfg_raw_cache: dict = {}

        # ── Section 1: Global ──────────────────────────────────────────────
        sec1 = tk.Frame(body, bg=BG_CARD, padx=12, pady=10, highlightbackground=BORDER_COLOR, highlightthickness=1)
        sec1.pack(fill="x", pady=(0, 10))
        tk.Label(sec1, text="1. GLOBALE ENGINE-DEFAULTS (alle Modelle)", bg=BG_CARD, fg=ACCENT_BLUE, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, columnspan=8, sticky="w", pady=(0, 8))

        self._cfg_vars["n_gpu_layers"] = tk.StringVar()
        self._cfg_vars["cache_type_k"] = tk.StringVar()
        self._cfg_vars["cache_type_v"] = tk.StringVar()
        self._cfg_vars["reasoning_budget"] = tk.StringVar()
        self._cfg_vars["flash_attn"] = tk.BooleanVar(value=True)
        self._cfg_vars["mtp_enabled"] = tk.BooleanVar(value=True)
        self._cfg_vars["extra_args"] = tk.StringVar()

        fields_row1 = [
            ("GPU-Layer (-ngl):", "n_gpu_layers", 8),
            ("KV-Cache K:", "cache_type_k", 8),
            ("KV-Cache V:", "cache_type_v", 8),
            ("Reasoning-Budget:", "reasoning_budget", 8),
        ]
        for idx, (lbl, key, w) in enumerate(fields_row1):
            tk.Label(sec1, text=lbl, bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 9)).grid(row=1, column=idx * 2, sticky="w", padx=(0, 4), pady=3)
            if key in ("cache_type_k", "cache_type_v"):
                cb = ttk.Combobox(sec1, textvariable=self._cfg_vars[key], values=("f16", "q8_0", "q4_0"), width=7, state="readonly")
                cb.grid(row=1, column=idx * 2 + 1, sticky="w", padx=(0, 14), pady=3)
            else:
                _entry(sec1, self._cfg_vars[key], width=w).grid(row=1, column=idx * 2 + 1, sticky="w", padx=(0, 14), pady=3)

        _chk(sec1, "Flash Attention (-fa on)", self._cfg_vars["flash_attn"]).grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 2))
        _chk(sec1, "MTP Speculative Decoding (wenn im GGUF vorhanden)", self._cfg_vars["mtp_enabled"]).grid(row=2, column=3, columnspan=5, sticky="w", pady=(6, 2))

        tk.Label(sec1, text="Extra Flags:", bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w", pady=(6, 0))
        _entry(sec1, self._cfg_vars["extra_args"], width=70).grid(row=3, column=1, columnspan=7, sticky="ew", pady=(6, 0))

        # ── Section 2: Universal Categories ────────────────────────────────
        sec2 = tk.Frame(body, bg=BG_CARD, padx=12, pady=10, highlightbackground=BORDER_COLOR, highlightthickness=1)
        sec2.pack(fill="x", pady=(0, 10))
        tk.Label(sec2, text="2. UNIVERSELLE MODELL-KATEGORIEN (Auto-Erkennung für jedes GGUF)", bg=BG_CARD, fg=ACCENT_GREEN, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))

        headers = ["Kategorie", "Kontext (-c)", "Batch (-b)", "uBatch (-ub)", "CPU-MoE (-ncmoe)", "load-mode none"]
        for c_idx, h in enumerate(headers):
            tk.Label(sec2, text=h, bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 8, "bold")).grid(row=1, column=c_idx, sticky="w", padx=(0, 12), pady=(0, 4))

        self._cat_order = ["dense_small", "dense_medium", "dense_large", "moe_medium", "moe_large"]
        self._cat_desc_labels: dict = {}
        for r_idx, ck in enumerate(self._cat_order, start=2):
            v_ctx = tk.StringVar()
            v_b = tk.StringVar()
            v_ub = tk.StringVar()
            v_nc = tk.StringVar()
            v_lm = tk.BooleanVar(value=True)
            self._cfg_cat_vars[ck] = {"ctx": v_ctx, "batch_size": v_b, "ubatch_size": v_ub, "ncmoe": v_nc, "load_mode_none": v_lm}

            lbl_frame = tk.Frame(sec2, bg=BG_CARD)
            lbl_frame.grid(row=r_idx, column=0, sticky="w", padx=(0, 12), pady=3)
            tk.Label(lbl_frame, text=ck, bg=BG_CARD, fg=FG_TEXT, font=("Consolas", 9, "bold")).pack(anchor="w")
            dl = tk.Label(lbl_frame, text="", bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 7))
            dl.pack(anchor="w")
            self._cat_desc_labels[ck] = dl

            _entry(sec2, v_ctx, width=10).grid(row=r_idx, column=1, sticky="w", padx=(0, 12), pady=3)
            _entry(sec2, v_b, width=8).grid(row=r_idx, column=2, sticky="w", padx=(0, 12), pady=3)
            _entry(sec2, v_ub, width=8).grid(row=r_idx, column=3, sticky="w", padx=(0, 12), pady=3)
            nc_e = _entry(sec2, v_nc, width=8)
            if not ck.startswith("moe"):
                nc_e.configure(state="disabled", disabledbackground=BG_MAIN, disabledforeground=FG_MUTED)
            nc_e.grid(row=r_idx, column=4, sticky="w", padx=(0, 12), pady=3)
            _chk(sec2, "", v_lm).grid(row=r_idx, column=5, sticky="w", pady=3)

        # ── Section 3: Model Overrides ─────────────────────────────────────
        sec3 = tk.Frame(body, bg=BG_CARD, padx=12, pady=10, highlightbackground=BORDER_COLOR, highlightthickness=1)
        sec3.pack(fill="x", pady=(0, 10))
        tk.Label(sec3, text="3. MODELL-OVERRIDES (Feintuning für bekannte Modelle)", bg=BG_CARD, fg=ACCENT_ORANGE, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, columnspan=8, sticky="w", pady=(0, 8))

        self._cfg_vars["ov_qwen4_ncmoe"] = tk.StringVar()
        self._cfg_vars["ov_gemma4_ncmoe"] = tk.StringVar()
        self._cfg_vars["ov_qwen36_ncmoe"] = tk.StringVar()
        self._cfg_vars["ov_qwen4_engram"] = tk.BooleanVar(value=True)

        tk.Label(sec3, text="Qwen4 -ncmoe:", bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", padx=(0, 4))
        _entry(sec3, self._cfg_vars["ov_qwen4_ncmoe"], width=6).grid(row=1, column=1, sticky="w", padx=(0, 14))
        tk.Label(sec3, text="Gemma4 -ncmoe:", bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 9)).grid(row=1, column=2, sticky="w", padx=(0, 4))
        _entry(sec3, self._cfg_vars["ov_gemma4_ncmoe"], width=6).grid(row=1, column=3, sticky="w", padx=(0, 14))
        tk.Label(sec3, text="Qwen3.6 -ncmoe:", bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 9)).grid(row=1, column=4, sticky="w", padx=(0, 4))
        _entry(sec3, self._cfg_vars["ov_qwen36_ncmoe"], width=6).grid(row=1, column=5, sticky="w", padx=(0, 14))
        _chk(sec3, "Qwen4 Engram CPU-Offload", self._cfg_vars["ov_qwen4_engram"]).grid(row=1, column=6, sticky="w")

        # ── Action Bar ─────────────────────────────────────────────────────
        bar = tk.Frame(body, bg=BG_MAIN)
        bar.pack(fill="x", pady=(4, 0))
        self._make_btn(bar, "💾 Speichern", lambda: self._save_llm_config_ui(False), bg="#15803d", active_bg="#16a34a").pack(side="left", padx=(0, 6))
        self._make_btn(bar, "💾 Speichern & VRAM entladen", lambda: self._save_llm_config_ui(True), bg="#1e3a5f", active_bg="#2563eb").pack(side="left", padx=(0, 6))
        self._make_btn(bar, "🔄 Neu laden", self._reload_llm_config_ui).pack(side="left", padx=(0, 6))
        self._make_btn(bar, "📝 Datei öffnen", self._open_llm_config_file).pack(side="left", padx=(0, 6))
        self._make_btn(bar, "↺ Standardwerte", self._reset_llm_config_ui).pack(side="right")

        self._cfg_status_lbl = tk.Label(body, text="", bg=BG_MAIN, fg=ACCENT_GREEN, font=("Segoe UI", 9, "bold"), anchor="w")
        self._cfg_status_lbl.pack(fill="x", pady=(8, 0))

        self._reload_llm_config_ui()

    def _reload_llm_config_ui(self) -> None:
        cfg = self._load_llm_cfg_dict()
        self._cfg_raw_cache = json.loads(json.dumps(cfg))
        g = cfg.get("global") or {}
        cats = cfg.get("categories") or {}
        ov = cfg.get("model_overrides") or {}

        self._cfg_vars["n_gpu_layers"].set(str(g.get("n_gpu_layers", 99)))
        self._cfg_vars["cache_type_k"].set(str(g.get("cache_type_k", "q8_0")))
        self._cfg_vars["cache_type_v"].set(str(g.get("cache_type_v", "q4_0")))
        self._cfg_vars["reasoning_budget"].set(str(g.get("reasoning_budget", 256)))
        self._cfg_vars["flash_attn"].set(bool(g.get("flash_attn", True)))
        self._cfg_vars["mtp_enabled"].set(bool(g.get("mtp_enabled", True)))
        self._cfg_vars["extra_args"].set(str(g.get("extra_args", "")))

        for ck in self._cat_order:
            c = cats.get(ck) or {}
            cv = self._cfg_cat_vars[ck]
            cv["ctx"].set(str(c.get("ctx", 16384)))
            cv["batch_size"].set(str(c.get("batch_size", 1024)))
            cv["ubatch_size"].set(str(c.get("ubatch_size", 256)))
            cv["ncmoe"].set(str(c.get("ncmoe", 0)))
            cv["load_mode_none"].set(bool(c.get("load_mode_none", True)))
            self._cat_desc_labels[ck].configure(text=str(c.get("label") or ""))

        self._cfg_vars["ov_qwen4_ncmoe"].set(str((ov.get("qwen4") or {}).get("ncmoe", 22)))
        self._cfg_vars["ov_gemma4_ncmoe"].set(str((ov.get("gemma4") or {}).get("ncmoe", 6)))
        self._cfg_vars["ov_qwen36_ncmoe"].set(str((ov.get("qwen3.6") or {}).get("ncmoe", 12)))
        self._cfg_vars["ov_qwen4_engram"].set(bool((ov.get("qwen4") or {}).get("engram_cpu_offload", True)))
        self._cfg_status_lbl.configure(text="Konfiguration geladen.", fg=FG_MUTED)

    def _save_llm_config_ui(self, unload_after: bool = False) -> None:
        try:
            cfg = json.loads(json.dumps(self._cfg_raw_cache or {"global": {}, "categories": {}, "model_overrides": {}}))
            g = cfg.setdefault("global", {})
            g["n_gpu_layers"] = int(self._cfg_vars["n_gpu_layers"].get().strip() or 99)
            g["cache_type_k"] = self._cfg_vars["cache_type_k"].get().strip() or "q8_0"
            g["cache_type_v"] = self._cfg_vars["cache_type_v"].get().strip() or "q4_0"
            g["reasoning_budget"] = int(self._cfg_vars["reasoning_budget"].get().strip() or 256)
            g["flash_attn"] = bool(self._cfg_vars["flash_attn"].get())
            g["mtp_enabled"] = bool(self._cfg_vars["mtp_enabled"].get())
            g["extra_args"] = self._cfg_vars["extra_args"].get().strip()

            cats = cfg.setdefault("categories", {})
            for ck in self._cat_order:
                c = cats.setdefault(ck, {})
                cv = self._cfg_cat_vars[ck]
                c["ctx"] = int(cv["ctx"].get().strip() or 16384)
                c["batch_size"] = int(cv["batch_size"].get().strip() or 1024)
                c["ubatch_size"] = int(cv["ubatch_size"].get().strip() or 256)
                c["ncmoe"] = int(cv["ncmoe"].get().strip() or 0)
                c["load_mode_none"] = bool(cv["load_mode_none"].get())

            ov = cfg.setdefault("model_overrides", {})
            ov.setdefault("qwen4", {})["ncmoe"] = int(self._cfg_vars["ov_qwen4_ncmoe"].get().strip() or 22)
            ov["qwen4"]["engram_cpu_offload"] = bool(self._cfg_vars["ov_qwen4_engram"].get())
            ov.setdefault("gemma4", {})["ncmoe"] = int(self._cfg_vars["ov_gemma4_ncmoe"].get().strip() or 6)
            ov.setdefault("qwen3.6", {})["ncmoe"] = int(self._cfg_vars["ov_qwen36_ncmoe"].get().strip() or 12)

            self._save_llm_cfg_dict(cfg)
            self._reload_llm_config_ui()
            if unload_after:
                self.unload_llm()
                self._cfg_status_lbl.configure(text="✅ Gespeichert & LLM aus VRAM entladen (lädt beim nächsten Chat mit neuen Werten).", fg=ACCENT_GREEN)
            else:
                self._cfg_status_lbl.configure(text="✅ In data/llm_config.json gespeichert.", fg=ACCENT_GREEN)
            self._append_console("phoenix", "[Control] LLM-Konfiguration gespeichert (data/llm_config.json).\n", "ok")
        except Exception as exc:
            self._cfg_status_lbl.configure(text=f"❌ Fehler: {exc}", fg=ACCENT_RED)

    def _reset_llm_config_ui(self) -> None:
        if not messagebox.askyesno("Standardwerte", "LLM-Konfiguration auf Standardwerte zurücksetzen?"):
            return
        if _native_engine is not None:
            self._save_llm_cfg_dict(_native_engine.DEFAULT_LLM_CONFIG)
        self._reload_llm_config_ui()
        self._cfg_status_lbl.configure(text="↺ Standardwerte wiederhergestellt.", fg=ACCENT_BLUE)

    def _open_llm_config_file(self) -> None:
        self._load_llm_cfg_dict()
        try:
            if os.name == "nt":
                os.startfile(LLM_CONFIG_FILE)
            else:
                subprocess.Popen(["xdg-open", LLM_CONFIG_FILE])
        except Exception as exc:
            self._cfg_status_lbl.configure(text=f"Konnte Datei nicht öffnen: {exc}", fg=ACCENT_RED)

    def _toggle_language(self) -> None:
        if _i18n is None:
            return
        cur = _i18n.get_language()
        nxt = "en" if cur == "de" else "de"
        _i18n.set_language(nxt)
        self._lang_btn.configure(text=("DE | EN" if nxt == "de" else "EN | DE"))
        self.btn_start.configure(text=_tr("ctrl.start", "Start"))
        self.btn_stop.configure(text=_tr("ctrl.stop", "Stop"))
        self.btn_restart.configure(text=_tr("ctrl.restart", "Neustart"))
        self.btn_open_ui.configure(text=_tr("ctrl.open_ui", "Web-UI öffnen"))
        self.btn_metrics.configure(text=_tr("ctrl.metrics", "Metriken"))
        self.btn_unload.configure(text=_tr("ctrl.unload_vram", "VRAM freigeben"))
        self.btn_clear.configure(text=_tr("ctrl.clear", "Leeren"))
        self.chk_compact.configure(text=_tr("ctrl.compact_log", "Kompakt-Log"))
        self.notebook.tab(0, text=_tr("ctrl.tab_server", "Phoenix Server (app.py)"))
        self.notebook.tab(1, text=_tr("ctrl.tab_llama", "llama-server.log (LLM / VRAM)"))
        self.notebook.tab(2, text=_tr("ctrl.tab_config", "LLM-Konfiguration"))
        self._append_console("phoenix", f"[Control] Language switched to {nxt.upper()}.\n", "info")

    def _format_llama_line(self, line: str) -> Optional[str]:
        if not self.compact_llama.get():
            return line
        s = line.strip()
        if not s:
            return None
        if re.search(r"llama_server:\s*initializing", s, re.I):
            return "[START]  llama.cpp Engine wird initialisiert...\n"
        m = re.search(r"loading model '([^']+)'", s, re.I)
        if m:
            return f"[MODEL]  Lade Modell: {os.path.basename(m.group(1))}\n"
        m = re.search(r"llama threadpool init,\s*n_threads\s*=\s*(\d+)", s, re.I)
        if m:
            return f"[CPU]    Threadpool aktiv: {m.group(1)} Threads\n"
        if re.search(r"creating MTP draft context", s, re.I):
            return "[MTP]    Spekulative Multi-Token-Vorhersage aktiviert\n"
        m = re.search(r"n_slots\s*=\s*(\d+),\s*n_ctx_slot\s*=\s*(\d+)", s, re.I)
        if m:
            return f"[CTX]    Kontextfenster bereit: {int(m.group(2)):,} Tokens ({m.group(1)} Slot)\n".replace(",", ".")
        if re.search(r"server_run_i:\s*model loaded", s, re.I):
            return "[READY]  Modell vollstaendig geladen\n"
        m = re.search(r"listening on (http://[^\s]+)", s, re.I)
        if m:
            return f"[LISTEN] Server erreichbar unter {m.group(1)}\n"
        if re.search(r"launch_slot_.*processing task", s, re.I):
            return "[REQ]    Neue Anfrage gestartet\n"
        m = re.search(r"prompt processing,\s*n_tokens\s*=\s*(\d+),\s*progress\s*=\s*([\d.]+),\s*t\s*=\s*([\d.]+)\s*s\s*/\s*([\d.]+)\s*tokens", s, re.I)
        if m:
            pct = round(float(m.group(2)) * 100)
            toks = f"{int(m.group(1)):,}".replace(",", ".")
            return f"[PROMPT] Verlauf einlesen: {pct}% ({toks} Tokens | {float(m.group(4)):.1f} t/s | {float(m.group(3)):.1f}s)\n"
        m = re.search(r"n_gen\s*=\s*(\d+),\s*tg\s*=\s*([\d.]+)\s*t/s", s, re.I)
        if m:
            return f"[GEN]    Antwort generiert: {m.group(1)} Tokens ({float(m.group(2)):.1f} t/s)\n"
        m = re.search(r"prompt eval time\s*=\s*([\d.]+)\s*ms\s*/\s*(\d+)\s*tokens.*?([\d.]+)\s*tokens per second", s, re.I)
        if m:
            toks = f"{int(m.group(2)):,}".replace(",", ".")
            return f"[PROMPT] Eingelesen: {toks} Tokens in {float(m.group(1))/1000:.1f}s ({float(m.group(3)):.1f} t/s)\n"
        m = re.search(r"\beval time\s*=\s*([\d.]+)\s*ms\s*/\s*(\d+)\s*tokens.*?([\d.]+)\s*tokens per second", s, re.I)
        if m:
            toks = f"{int(m.group(2)):,}".replace(",", ".")
            return f"[GEN]    Ausgabe fertig: {toks} Tokens in {float(m.group(1))/1000:.1f}s ({float(m.group(3)):.1f} t/s)\n"
        m = re.search(r"total time\s*=\s*([\d.]+)\s*ms\s*/\s*(\d+)\s*tokens", s, re.I)
        if m:
            toks = f"{int(m.group(2)):,}".replace(",", ".")
            return f"[TIME]   Gesamtdauer: {float(m.group(1))/1000:.1f}s ({toks} Tokens gesamt)\n"
        m = re.search(r"draft acceptance\s*=\s*([\d.]+)\s*\(\s*(\d+)\s*accepted\s*/\s*(\d+)\s*generated", s, re.I)
        if m:
            pct = round(float(m.group(1)) * 100)
            return f"[MTP]    Trefferquote: {pct}% ({m.group(2)}/{m.group(3)} Draft-Tokens uebernommen)\n"
        m = re.search(r"stop processing:\s*n_tokens\s*=\s*(\d+)", s, re.I)
        if m:
            toks = f"{int(m.group(1)):,}".replace(",", ".")
            return f"[DONE]   Anfrage beendet ({toks} Tokens im KV-Cache)\n"
        if re.search(r"cancel task", s, re.I):
            return "[STOP]   Anfrage abgebrochen\n"
        if re.search(r"selected slot by LRU|graphs reused|graph reallocs|common_params_print_info|security: no API key|supports preserving reasoning|tensor overrides to CPU", s, re.I):
            return None
        return line

    def _reload_llama_console(self) -> None:
        self.llama_console.configure(state="normal")
        self.llama_console.delete("1.0", "end")
        self.llama_console.configure(state="disabled")
        self._llama_log_offset = 0
        self._poll_llama_log()

    def _classify_line_tag(self, line: str) -> str:
        low = line.lower()
        if "error" in low or "traceback" in low or "exception" in low or "critical" in low or "❌" in line:
            return "error"
        if "warn" in low or "[stop]" in low or "⚠️" in line:
            return "warn"
        if "running on" in low or "200 -" in low or "tool_ok" in low or "✅" in line or "model loaded" in low or "[ready]" in low or "[done]" in low or "[listen]" in low:
            return "ok"
        if "[control]" in low or "[phoenix boot]" in low or "[tool_calling]" in low or "[subagent_runner]" in low or "tokens per second" in low or "[prompt]" in low or "[gen]" in low or "[mtp]" in low or "[model]" in low:
            return "info"
        return ""

    def _append_console(self, target: str, text: str, explicit_tag: Optional[str] = None) -> None:
        widget = self.phoenix_console if target == "phoenix" else self.llama_console
        tag = explicit_tag if explicit_tag is not None else self._classify_line_tag(text)
        widget.configure(state="normal")
        if tag:
            widget.insert("end", text, tag)
        else:
            widget.insert("end", text)
        # Cap buffer at ~4000 lines so RAM stays tiny even after days
        line_count = int(widget.index("end-1c").split(".")[0])
        if line_count > 4000:
            widget.delete("1.0", f"{line_count - 3500}.0")
        widget.configure(state="disabled")
        if self.auto_scroll.get():
            widget.see("end")

    def clear_active_console(self) -> None:
        idx = self.notebook.index(self.notebook.select())
        if idx not in (0, 1):
            return
        widget = self.phoenix_console if idx == 0 else self.llama_console
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")

    def _reader_thread(self, proc: subprocess.Popen) -> None:
        try:
            assert proc.stdout is not None
            for raw_line in iter(proc.stdout.readline, ""):
                if not raw_line:
                    break
                self.log_queue.put(("phoenix", raw_line))
        except Exception as exc:
            self.log_queue.put(("phoenix", f"[Control] Log-Stream beendet: {exc}\n"))
        finally:
            code = proc.poll()
            self.log_queue.put(("phoenix", f"[Control] Phoenix Server Prozess beendet (ExitCode={code}).\n"))

    def start_server(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self._append_console("phoenix", "[Control] Phoenix Server läuft bereits über dieses Fenster.\n", "warn")
            return

        py_exe = _resolve_python_exe()
        app_py = os.path.join(ROOT_DIR, "app.py")
        if not os.path.isfile(app_py):
            messagebox.showerror("Fehler", f"app.py nicht gefunden:\n{app_py}")
            return

        self._append_console("phoenix", f"\n[Control] Starte Phoenix Server ({py_exe} app.py)...\n", "info")
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            self.proc = subprocess.Popen(
                [py_exe, "-u", app_py],
                cwd=ROOT_DIR,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=creationflags,
            )
            self.server_start_ts = time.time()
            threading.Thread(target=self._reader_thread, args=(self.proc,), daemon=True).start()
        except Exception as exc:
            self._append_console("phoenix", f"[Control] Fehler beim Starten: {exc}\n", "error")

    def stop_server(self) -> None:
        stopped_any = False
        if self.proc is not None and self.proc.poll() is None:
            pid = self.proc.pid
            self._append_console("phoenix", f"[Control] Stoppe Phoenix Server (PID {pid})...\n", "warn")
            _kill_pid(pid)
            try:
                self.proc.wait(timeout=3)
            except Exception:
                pass
            self.proc = None
            stopped_any = True

        # Also stop an externally started Phoenix instance via PID file
        ext_pid = _read_pid_file()
        if ext_pid:
            self._append_console("phoenix", f"[Control] Beende laufende Instanz aus PID-Datei (PID {ext_pid})...\n", "warn")
            _kill_pid(ext_pid)
            try:
                os.remove(PID_FILE)
            except Exception:
                pass
            stopped_any = True

        self.server_start_ts = None
        if stopped_any:
            self._append_console("phoenix", "[Control] Phoenix Server gestoppt.\n", "ok")
        else:
            self._append_console("phoenix", "[Control] Kein laufender Phoenix Server gefunden.\n", "muted")

    def restart_server(self) -> None:
        self._append_console("phoenix", "[Control] Starte Phoenix Server neu...\n", "info")
        self.stop_server()
        self.root.after(700, self.start_server)

    def unload_llm(self) -> None:
        def _worker():
            self.log_queue.put(("phoenix", "[Control] Entlade lokales LLM aus dem VRAM...\n"))
            res = _http_post_json(f"{PHOENIX_URL}/api/llm/native/unload", timeout=6.0)
            if res and res.get("ok"):
                self.log_queue.put(("phoenix", "[Control] ✅ LLM erfolgreich aus dem VRAM entladen.\n"))
            else:
                # Fallback: kill llama-server.exe directly if Flask server is stopped
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/IM", "llama-server.exe"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    self.log_queue.put(("phoenix", "[Control] llama-server.exe beendet (VRAM freigegeben).\n"))
                else:
                    subprocess.run(
                        ["pkill", "-f", "llama-server"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    self.log_queue.put(("phoenix", "[Control] llama-server Prozess beendet (VRAM freigegeben).\n"))

        threading.Thread(target=_worker, daemon=True).start()

    def _poll_log_queue(self) -> None:
        if self._closing:
            return
        try:
            for _ in range(120):
                target, line = self.log_queue.get_nowait()
                self._append_console(target, line)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_log_queue)

    def _poll_llama_log(self) -> None:
        if self._closing:
            return
        try:
            if os.path.isfile(LLAMA_LOG_FILE):
                size = os.path.getsize(LLAMA_LOG_FILE)
                if size < self._llama_log_offset:
                    self._llama_log_offset = 0
                if self._llama_log_offset == 0 and size > 12000:
                    self._llama_log_offset = size - 12000
                if size > self._llama_log_offset:
                    with open(LLAMA_LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
                        f.seek(self._llama_log_offset)
                        chunk = f.read()
                        self._llama_log_offset = f.tell()
                    if chunk:
                        for line in chunk.splitlines(keepends=True):
                            formatted = self._format_llama_line(line)
                            if formatted:
                                self._append_console("llama", formatted)
        except Exception:
            pass
        self.root.after(1000, self._poll_llama_log)

    def _start_health_thread(self) -> None:
        def _loop():
            while not self._closing:
                llm_status = _http_get_json(f"{PHOENIX_URL}/api/llm/status", timeout=1.2)
                phoenix_ok = llm_status is not None
                llama_ok = False
                model_name = ""

                if phoenix_ok and isinstance(llm_status, dict):
                    native = llm_status.get("native") or {}
                    llama_ok = bool(native.get("server_online"))
                    mpath = str(native.get("loaded_model_path") or "")
                    model_name = os.path.basename(mpath) if mpath else ""
                else:
                    health = _http_get_json(LLAMA_HEALTH_URL, timeout=0.8)
                    llama_ok = health is not None

                self._phoenix_online = phoenix_ok
                self._llama_online = llama_ok

                pid_info = ""
                if self.proc is not None and self.proc.poll() is None:
                    pid_info = f" (PID {self.proc.pid})"
                else:
                    ext_pid = _read_pid_file()
                    if phoenix_ok and ext_pid:
                        pid_info = f" (extern, PID {ext_pid})"

                def _apply_ui(p_ok=phoenix_ok, l_ok=llama_ok, m_name=model_name, p_info=pid_info):
                    if self._closing:
                        return
                    if p_ok:
                        self.phoenix_dot.configure(fg=ACCENT_GREEN)
                        self.phoenix_status_lbl.configure(text=f"Phoenix Server (:5000): Online{p_info}")
                    elif self.proc is not None and self.proc.poll() is None:
                        self.phoenix_dot.configure(fg=ACCENT_YELLOW)
                        self.phoenix_status_lbl.configure(text=f"Phoenix Server (:5000): Startet...{p_info}")
                    else:
                        self.phoenix_dot.configure(fg=ACCENT_RED)
                        self.phoenix_status_lbl.configure(text="Phoenix Server (:5000): Gestoppt")

                    if l_ok:
                        self.llama_dot.configure(fg=ACCENT_GREEN)
                        label = f"llama-server (:8088): Aktiv ({m_name})" if m_name else "llama-server (:8088): Aktiv"
                        self.llama_status_lbl.configure(text=label)
                    else:
                        self.llama_dot.configure(fg=FG_MUTED)
                        self.llama_status_lbl.configure(text="llama-server (:8088): Stand-by (0 GB VRAM)")

                    if self.server_start_ts and p_ok:
                        elapsed = int(time.time() - self.server_start_ts)
                        h, rem = divmod(elapsed, 3600)
                        m, s = divmod(rem, 60)
                        self.uptime_label.configure(text=f"Uptime: {h:02d}:{m:02d}:{s:02d}")
                    elif p_ok:
                        self.uptime_label.configure(text="Uptime: extern aktiv")
                    else:
                        self.uptime_label.configure(text="Uptime: --:--:--")

                try:
                    self.root.after(0, _apply_ui)
                except Exception:
                    break
                time.sleep(2.0)

        threading.Thread(target=_loop, daemon=True).start()

    def _on_close(self) -> None:
        running_here = self.proc is not None and self.proc.poll() is None
        if running_here:
            ans = messagebox.askyesnocancel(
                "Phoenix Control Center schließen",
                "Der Phoenix Server läuft noch über dieses Fenster.\n\n"
                "Ja = Server ebenfalls stoppen\n"
                "Nein = Fenster schließen, Server läuft weiter\n"
                "Abbrechen = Fenster offen lassen",
            )
            if ans is None:
                return
            if ans is True:
                self.stop_server()
        self._closing = True
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    PhoenixControlApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
