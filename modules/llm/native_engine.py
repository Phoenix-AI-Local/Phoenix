"""
Phoenix Native Embedded LLM Engine
Loads and executes GGUF models directly in-process via bundled high-performance llama.cpp Vulkan server,
eliminating any dependency on external services or network ports.
"""

import os
import re
import shlex
import sys
import time
import json
import threading
import subprocess
import logging
import urllib.request
import urllib.parse
from typing import Generator, Dict, List, Optional, Any

logger = logging.getLogger("phoenix.native_engine")

DEFAULT_LLM_CONFIG: Dict[str, Any] = {
    "global": {
        "n_gpu_layers": 99,
        "flash_attn": True,
        "cache_type_k": "q8_0",
        "cache_type_v": "q4_0",
        "reasoning_budget": 256,
        "mtp_enabled": True,
        "extra_args": "",
    },
    "categories": {
        "dense_small": {
            "label": "Dense Klein (<= 6.5 GB, z. B. 3B-9B)",
            "ctx": 24576,
            "batch_size": 1024,
            "ubatch_size": 256,
            "ncmoe": 0,
            "load_mode_none": True,
        },
        "dense_medium": {
            "label": "Dense Mittel (6.5-12.5 GB, z. B. 12B-14B)",
            "ctx": 10240,
            "batch_size": 512,
            "ubatch_size": 256,
            "ncmoe": 0,
            "load_mode_none": True,
        },
        "dense_large": {
            "label": "Dense Gross (> 12.5 GB, z. B. 24B-32B+)",
            "ctx": 8192,
            "batch_size": 512,
            "ubatch_size": 256,
            "ncmoe": 0,
            "load_mode_none": False,
        },
        "moe_medium": {
            "label": "MoE Mittel (<= 18 GB, z. B. 16B-30B Q3/Q4)",
            "ctx": 32768,
            "batch_size": 1024,
            "ubatch_size": 512,
            "ncmoe": 12,
            "load_mode_none": True,
        },
        "moe_large": {
            "label": "MoE Gross (> 18 GB, z. B. 35B+ Q4/Q5)",
            "ctx": 32768,
            "batch_size": 1024,
            "ubatch_size": 512,
            "ncmoe": 22,
            "load_mode_none": True,
        },
    },
    "model_overrides": {
        "qwen4": {"ncmoe": 22, "engram_cpu_offload": True, "mtp_draft_max": 3},
        "gemma4": {"ncmoe": 6, "engram_cpu_offload": False},
        "qwen3.6": {"ncmoe": 12, "mtp_draft_max": 2},
    },
}


def get_llm_config_path() -> str:
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    return os.path.join(base, "data", "llm_config.json")


def _merge_llm_config(raw: Any) -> Dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_LLM_CONFIG))
    if not isinstance(raw, dict):
        return cfg
    # Backward compatibility with older "defaults"/"profiles" keys
    raw_global = raw.get("global") if isinstance(raw.get("global"), dict) else (raw.get("defaults") if isinstance(raw.get("defaults"), dict) else {})
    for k, v in raw_global.items():
        if k in cfg["global"]:
            cfg["global"][k] = v
    if isinstance(raw.get("categories"), dict):
        for ck, cv in raw["categories"].items():
            if isinstance(cv, dict):
                base_c = dict(cfg["categories"].get(ck) or {})
                base_c.update(cv)
                cfg["categories"][str(ck)] = base_c
    raw_ov = raw.get("model_overrides") if isinstance(raw.get("model_overrides"), dict) else (raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {})
    for pk, pv in raw_ov.items():
        if isinstance(pv, dict) and pk not in ("default_moe", "default_moe_q4"):
            base_p = dict(cfg["model_overrides"].get(pk) or {})
            base_p.update(pv)
            cfg["model_overrides"][str(pk)] = base_p
    return cfg


def load_llm_config() -> Dict[str, Any]:
    """Loads data/llm_config.json (auto-creating/upgrading it with universal categories on first run)."""
    path = get_llm_config_path()
    if not os.path.isfile(path):
        try:
            save_llm_config(DEFAULT_LLM_CONFIG)
        except Exception:
            pass
        return json.loads(json.dumps(DEFAULT_LLM_CONFIG))
    try:
        with open(path, "r", encoding="utf-8") as fp:
            raw = json.load(fp)
        merged = _merge_llm_config(raw)
        if "categories" not in raw:
            save_llm_config(merged)
        return merged
    except Exception as exc:
        logger.warning(f"Failed to read {path}, using defaults: {exc}")
        return json.loads(json.dumps(DEFAULT_LLM_CONFIG))


def save_llm_config(raw_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Validates and atomically writes data/llm_config.json."""
    cfg = _merge_llm_config(raw_cfg)
    g = cfg["global"]
    g["n_gpu_layers"] = max(0, min(999, int(g.get("n_gpu_layers", 99))))
    g["flash_attn"] = bool(g.get("flash_attn", True))
    g["cache_type_k"] = str(g.get("cache_type_k") or "q8_0").strip()
    g["cache_type_v"] = str(g.get("cache_type_v") or "q4_0").strip()
    g["reasoning_budget"] = max(-1, min(8192, int(g.get("reasoning_budget", 256))))
    g["mtp_enabled"] = bool(g.get("mtp_enabled", True))
    g["extra_args"] = str(g.get("extra_args") or "").strip()[:400]

    for ck, cv in cfg["categories"].items():
        cv["ctx"] = max(1024, min(131072, int(cv.get("ctx", 16384))))
        cv["batch_size"] = max(64, min(8192, int(cv.get("batch_size", 1024))))
        cv["ubatch_size"] = max(64, min(4096, int(cv.get("ubatch_size", 256))))
        cv["ncmoe"] = max(0, min(128, int(cv.get("ncmoe", 0))))
        cv["load_mode_none"] = bool(cv.get("load_mode_none", True))

    for pk, pv in cfg["model_overrides"].items():
        if "ncmoe" in pv:
            pv["ncmoe"] = max(0, min(128, int(pv["ncmoe"])))
        if "ctx" in pv:
            pv["ctx"] = max(1024, min(131072, int(pv["ctx"])))
        if "engram_cpu_offload" in pv:
            pv["engram_cpu_offload"] = bool(pv["engram_cpu_offload"])
        if "mtp_draft_max" in pv:
            pv["mtp_draft_max"] = max(1, min(16, int(pv["mtp_draft_max"])))

    path = get_llm_config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(cfg, fp, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return cfg


def _total_gguf_size_gb(model_path: str) -> float:
    try:
        total = os.path.getsize(model_path)
        low = os.path.basename(model_path).lower()
        m = re.search(r"-00001-of-(\d+)\.gguf$", low)
        if m:
            parts = int(m.group(1))
            for idx in range(2, parts + 1):
                p_next = re.sub(r"-00001-of-(\d+)\.gguf$", f"-{idx:05d}-of-\\1.gguf", model_path, flags=re.IGNORECASE)
                if os.path.isfile(p_next):
                    total += os.path.getsize(p_next)
        return round(total / (1024 ** 3), 2)
    except Exception:
        return 8.0


def resolve_effective_model_profile(model_path: str, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Auto-classifies ANY GGUF model into a universal category + applies optional model_overrides."""
    llm_cfg = cfg if isinstance(cfg, dict) else load_llm_config()
    g = llm_cfg.get("global") or {}
    cats = llm_cfg.get("categories") or {}
    overrides = llm_cfg.get("model_overrides") or {}

    name_low = os.path.basename(model_path or "").lower()
    name_norm = re.sub(r"[-_\s]+", "", name_low)
    size_gb = _total_gguf_size_gb(model_path) if model_path and os.path.isfile(model_path) else 8.0

    is_moe = (
        bool(re.search(r"(^|[-_.\s])a\d+(\.\d+)?b($|[-_.\s])", name_low))
        or bool(re.search(r"(^|[-_.\s])\d+x\d+(\.\d+)?b($|[-_.\s])", name_low))
        or any(
            tag in name_low
            for tag in ("moe", "mixtral", "deepseek-v2", "deepseek-v3", "scout", "maverick", "gpt-oss")
        )
    )
    if is_moe:
        cat_key = "moe_large" if size_gb > 18.0 else "moe_medium"
    else:
        if size_gb <= 6.5:
            cat_key = "dense_small"
        elif size_gb <= 12.5:
            cat_key = "dense_medium"
        else:
            cat_key = "dense_large"

    effective = dict(g)
    effective.update(cats.get(cat_key) or {})
    matched_override = None
    for ov_key, ov_vals in overrides.items():
        if not ov_key or not isinstance(ov_vals, dict):
            continue
        ov_low = ov_key.lower()
        ov_norm = re.sub(r"[-_\s]+", "", ov_low)
        if ov_low in name_low or (ov_norm and ov_norm in name_norm):
            effective.update(ov_vals)
            matched_override = ov_key
            break

    effective["category"] = cat_key
    effective["is_moe"] = is_moe
    effective["size_gb"] = size_gb
    effective["matched_override"] = matched_override
    return effective

import shutil

_IS_WINDOWS = sys.platform == "win32"
_EXE_EXT = ".exe" if _IS_WINDOWS else ""

_BIN_VULKAN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "bin_vulkan"))
_BIN_DEFAULT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "bin"))


def _resolve_llama_binary(name: str) -> str:
    """Resolves llama.cpp binary cross-platform (Windows .exe, Linux/macOS bundled or system PATH)."""
    env_override = os.getenv(f"PHOENIX_{name.upper().replace('-', '_')}_BIN", "").strip()
    if env_override and os.path.exists(env_override):
        return env_override
    filename = f"{name}{_EXE_EXT}"
    for directory in (_BIN_VULKAN_DIR, _BIN_DEFAULT_DIR):
        candidate = os.path.join(directory, filename)
        if os.path.exists(candidate):
            return candidate
    from_path = shutil.which(filename) or shutil.which(name)
    if from_path:
        return from_path
    return os.path.join(_BIN_DEFAULT_DIR, filename)


_LLAMA_SERVER_BIN = _resolve_llama_binary("llama-server")
_LLAMA_CLI_BIN = _resolve_llama_binary("llama-cli")

_LLAMA_CPP_AVAILABLE = os.path.exists(_LLAMA_SERVER_BIN) or os.path.exists(_LLAMA_CLI_BIN)

_DEFAULT_MODEL_PATH: str = os.getenv(
    "PHOENIX_DEFAULT_MODEL",
    r"C:\LLM Modelle\Qwen4-35B-A3B-Q4\Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf" if _IS_WINDOWS else "",
)
_LOADED_MODEL_PATH: Optional[str] = None
_SERVER_PORT: int = 8088
_SERVER_PROCESS: Optional[subprocess.Popen] = None
_LAST_ACTIVITY_TIME: float = time.time()
_IDLE_TIMEOUT_SECONDS: int = 1800  # 30 minutes idle auto-unload

_MTP_ENABLED: bool = True
_MTP_DRAFT_N_MAX: int = 3
_LAST_MTP_STATS: Dict[str, Any] = {
    "enabled": _MTP_ENABLED,
    "draft_n_max": _MTP_DRAFT_N_MAX,
    "last_drafted": 0,
    "last_accepted": 0,
    "last_acceptance_pct": None,
    "total_drafted": 0,
    "total_accepted": 0,
    "total_acceptance_pct": None,
    "predicted_per_second": None,
}

SAMPLING_PRESETS: Dict[str, Dict[str, Any]] = {
    "general_thinking": {
        "temperature": 0.7,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0.0,
        "presence_penalty": 0.5,
        "repeat_penalty": 1.0,
    },
    "precise_coding": {
        "temperature": 0.6,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0.0,
        "presence_penalty": 0.0,
        "repeat_penalty": 1.0,
    },
}


def _start_vram_watchdog():
    """Background thread that automatically unloads GGUF model from VRAM after 5 minutes of inactivity."""
    import threading

    def _watchdog_loop():
        global _LOADED_MODEL_PATH, _LAST_ACTIVITY_TIME
        while True:
            time.sleep(15)
            if _LOADED_MODEL_PATH is not None:
                idle_seconds = time.time() - _LAST_ACTIVITY_TIME
                if idle_seconds > _IDLE_TIMEOUT_SECONDS:
                    logger.info(f"Idle timeout ({int(idle_seconds)}s) reached. Automatically unloading GGUF model from VRAM.")
                    unload_model()

    t = threading.Thread(target=_watchdog_loop, daemon=True)
    t.start()

_start_vram_watchdog()


def touch_activity():
    """Updates last activity timestamp to prevent idle unload."""
    global _LAST_ACTIVITY_TIME
    _LAST_ACTIVITY_TIME = time.time()


def is_native_engine_available() -> bool:
    """Returns True if native llama.cpp binaries are available."""
    return os.path.exists(_LLAMA_SERVER_BIN) or os.path.exists(_LLAMA_CLI_BIN)


def get_default_models_dirs() -> List[str]:
    """Returns list of candidate directories where .gguf models are stored (Windows & Linux)."""
    home = os.path.expanduser("~")
    candidates: List[str] = []
    env_dir = os.getenv("PHOENIX_MODELS_DIR", "").strip()
    if env_dir:
        candidates.append(env_dir)
    if _IS_WINDOWS:
        candidates.append(r"C:\LLM Modelle")
        candidates.append(r"F:\KI\models")
    candidates.extend([
        os.path.join(os.path.dirname(__file__), "..", "..", "models"),
        os.path.join(home, ".phoenix", "models"),
        os.path.join(home, "models"),
        os.path.join(home, ".ollama", "models", "blobs"),
    ])
    if _IS_WINDOWS:
        candidates.append(os.path.join(home, "AppData", "Local", "nomic.ai", "GPT4All"))

    existing: List[str] = []
    seen = set()
    for d in candidates:
        abs_d = os.path.abspath(d)
        if abs_d not in seen and os.path.exists(abs_d) and os.path.isdir(abs_d):
            seen.add(abs_d)
            existing.append(abs_d)
    return existing


def find_mmproj_for_model(model_path: str) -> Optional[str]:
    """Finds a matching multimodal projector (*mmproj*.gguf) for a GGUF model."""
    if not model_path or not os.path.isfile(model_path):
        return None
    mdir = os.path.dirname(model_path)
    base_low = os.path.basename(model_path).lower()
    if "mmproj" in base_low:
        return None
    try:
        candidates = [
            fn for fn in os.listdir(mdir)
            if fn.lower().endswith(".gguf") and "mmproj" in fn.lower()
        ]
    except Exception:
        return None
    if not candidates:
        return None
    # Extract model family tokens (e.g. 'qwen3.5-9b', 'gemma4-26b') to avoid cross-matching in shared root folders
    tokens = [t for t in re.split(r"[^a-z0-9.]+", base_low) if len(t) >= 2 and t not in ("gguf", "ud", "q4", "q5", "q6", "q8", "xl", "km", "qat", "uncensored", "balanced", "00001", "of", "00002")]
    scored = []
    for fn in candidates:
        fn_low = fn.lower()
        hits = sum(1 for tok in tokens[:4] if tok in fn_low)
        scored.append((hits, fn))
    scored.sort(key=lambda x: (-x[0], x[1]))
    best_hits, best_fn = scored[0]
    # In a shared root models directory, require at least 2 matching tokens (e.g. 'qwen3.5' + '9b')
    default_roots = {os.path.abspath(d).lower() for d in get_default_models_dirs()}
    in_shared_root = os.path.abspath(mdir).lower() in default_roots
    if in_shared_root and best_hits < 2:
        return None
    return os.path.join(mdir, best_fn)


def list_local_gguf_models() -> List[Dict[str, Any]]:
    """Scans candidate directories for available .gguf model files, cleanly grouping multi-part split GGUFs."""
    models = []
    cfg = load_llm_config()
    dirs = get_default_models_dirs()
    for d in dirs:
        try:
            for root, dirnames, files in os.walk(d):
                # Skip private/dedicated model folders prefixed with '_' (e.g. _characters)
                dirnames[:] = [dn for dn in dirnames if not dn.startswith("_")]
                for f in files:
                    if f.lower().endswith(".gguf"):
                        if "mmproj" in f.lower():
                            continue
                        # Skip secondary split parts (-00002-of-00002 etc.) to present a clean single entry
                        if "-of-" in f.lower() and not f.lower().endswith("-00001-of-00002.gguf") and not f.lower().endswith("-00001-of-00003.gguf"):
                            if "-00001-of-" not in f.lower():
                                continue

                        full_path = os.path.join(root, f)
                        size_gb = _total_gguf_size_gb(full_path)
                        prof = resolve_effective_model_profile(full_path, cfg)

                        display_name = f
                        if "-00001-of-" in f.lower():
                            display_name = f.split("-00001-of-")[0] + ".gguf (Multi-Part Gesamt)"

                        models.append({
                            "name": display_name,
                            "raw_filename": f,
                            "path": full_path,
                            "size_gb": size_gb,
                            "directory": d,
                            "vision_capable": bool(find_mmproj_for_model(full_path)),
                            "category": prof.get("category"),
                            "category_label": prof.get("label") or prof.get("category"),
                            "matched_override": prof.get("matched_override"),
                            "effective_ctx": prof.get("ctx"),
                            "effective_ncmoe": prof.get("ncmoe") if prof.get("is_moe") else 0,
                        })
        except Exception as exc:
            logger.warning(f"Error scanning directory {d}: {exc}")
    return models


def get_preferred_model_path() -> Optional[str]:
    """Returns the preferred default GGUF model path if it exists, preferring Qwen3.5 else the first available model."""
    if _DEFAULT_MODEL_PATH and os.path.exists(_DEFAULT_MODEL_PATH):
        return _DEFAULT_MODEL_PATH
    models = list_local_gguf_models()
    for pref in ("qwen4", "qwen3.5"):
        for m in models:
            if pref in str(m.get("raw_filename", "")).lower():
                return m["path"]
    return models[0]["path"] if models else None


def _kill_all_llama_processes():
    """Force terminates any existing llama-cli or llama-server processes (Windows & Linux/macOS)."""
    global _SERVER_PROCESS
    if _SERVER_PROCESS is not None:
        try:
            _SERVER_PROCESS.terminate()
            _SERVER_PROCESS.wait(timeout=3)
        except Exception:
            try:
                _SERVER_PROCESS.kill()
            except Exception:
                pass
        _SERVER_PROCESS = None
    try:
        if _IS_WINDOWS:
            subprocess.run(
                ["taskkill", "/F", "/IM", "llama-cli.exe", "/IM", "llama-server.exe"],
                capture_output=True,
                creationflags=0x08000000,
            )
        else:
            for proc_name in ("llama-server", "llama-cli"):
                subprocess.run(["pkill", "-f", proc_name], capture_output=True)
    except Exception as exc:
        logger.warning(f"Error killing llama processes: {exc}")


def _is_server_healthy() -> bool:
    """Checks if native llama-server HTTP endpoint is online and healthy."""
    for ep in ["/health", "/v1/models"]:
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{_SERVER_PORT}{ep}")
            with urllib.request.urlopen(req, timeout=2) as res:
                if res.status == 200:
                    return True
        except Exception:
            pass
    return False


_SERVER_LOCK = threading.Lock()
_LOG_TELEMETRY_OFFSET: int = 0
_TASK_CHECKPOINT_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "data", "last_task_checkpoint.json")
)


def _save_task_checkpoint(task_prompt: str, inspected_paths: List[str], tool_summaries: List[str], reason: str = "in_progress") -> None:
    """Saves a lightweight JSON checkpoint for multi-step tasks (0 extra LLM tokens)."""
    try:
        os.makedirs(os.path.dirname(_TASK_CHECKPOINT_PATH), exist_ok=True)
        payload = {
            "updated_at": time.time(),
            "reason": reason,
            "task": (task_prompt or "")[:300],
            "inspected_paths": inspected_paths[-30:],
            "tool_summaries": tool_summaries[-20:],
        }
        tmp = _TASK_CHECKPOINT_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
        os.replace(tmp, _TASK_CHECKPOINT_PATH)
    except Exception:
        pass


def _load_recent_task_checkpoint(max_age_minutes: int = 90) -> str:
    """Returns a compact prompt note if an unfinished task checkpoint exists within max_age_minutes."""
    try:
        if not os.path.isfile(_TASK_CHECKPOINT_PATH):
            return ""
        with open(_TASK_CHECKPOINT_PATH, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        age_s = time.time() - float(data.get("updated_at") or 0)
        if age_s < 0 or age_s > max_age_minutes * 60:
            return ""
        paths = data.get("inspected_paths") or []
        summaries = data.get("tool_summaries") or []
        if not paths and not summaries:
            return ""
        age_min = max(1, int(age_s // 60))
        lines = [
            f"=== LETZTER TASK-CHECKPOINT (vor {age_min} Min, Grund: {data.get('reason', 'paused')}) ===",
            f"Aufgabe: {data.get('task', '-')}",
        ]
        if paths:
            lines.append("Bereits geprüfte Dateien/Ordner (nicht blind nochmal scannen): " + ", ".join(paths[-18:]))
        if summaries:
            lines.append("Letzte Tool-Schritte: " + " | ".join(summaries[-10:]))
        return "\n".join(lines)
    except Exception:
        return ""


def _clear_task_checkpoint() -> None:
    """Clears the temporary task checkpoint once a task finishes cleanly."""
    try:
        if os.path.isfile(_TASK_CHECKPOINT_PATH):
            os.remove(_TASK_CHECKPOINT_PATH)
    except Exception:
        pass


def reset_live_telemetry() -> None:
    """Advances the llama_server.log telemetry offset to EOF so context/phase displays reset to 0 immediately."""
    global _LOG_TELEMETRY_OFFSET
    try:
        log_file = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "logs", "llama_server.log"))
        if os.path.isfile(log_file):
            _LOG_TELEMETRY_OFFSET = os.path.getsize(log_file)
    except Exception:
        pass


def _gguf_has_mtp_tensors(model_path: str) -> bool:
    """Quick 1ms GGUF header check for embedded Multi-Token Prediction (MTP) tensors."""
    try:
        with open(model_path, "rb") as fp:
            head = fp.read(2 * 1024 * 1024)
        return (b"mtp." in head) or (b"nextn" in head)
    except Exception:
        return False


def ensure_native_server_running(model_path: str) -> bool:
    """Ensures native llama-server is running on port 8088 with the target GGUF model offloaded to AMD GPU VRAM."""
    global _SERVER_PROCESS, _LOADED_MODEL_PATH
    touch_activity()

    with _SERVER_LOCK:
        if _is_server_healthy() and _LOADED_MODEL_PATH == model_path:
            touch_activity()
            return True

        logger.info(f"Launching Native Vulkan llama-server for model: {model_path}")
        _LOADED_MODEL_PATH = None
        _kill_all_llama_processes()
        reset_live_telemetry()
        time.sleep(0.5)

        prof = resolve_effective_model_profile(model_path)
        model_lower = os.path.basename(model_path).lower()
        is_moe_model = bool(prof.get("is_moe"))
        is_12b_dense = (not is_moe_model) and (prof.get("category") == "dense_medium")
        is_thinking_model = any(tag in model_lower for tag in ("qwen3", "qwen4", "gemma4", "gemma-4", "r1", "think"))

        logger.info(
            f"Model profile resolved: category={prof.get('category')} size={prof.get('size_gb')}GB "
            f"override={prof.get('matched_override')} ctx={prof.get('ctx')} ncmoe={prof.get('ncmoe')}"
        )

        creationflags = 0x08000000 if sys.platform == "win32" else 0
        cmd = [
            _LLAMA_SERVER_BIN,
            "-m", model_path,
            "-ngl", str(int(prof.get("n_gpu_layers", 99))),
            "--port", str(_SERVER_PORT),
            "--host", "127.0.0.1",
            "-c", str(int(prof.get("ctx", 16384))),
            "-np", "1",
            "-b", str(int(prof.get("batch_size", 1024))),
            "-ub", str(int(prof.get("ubatch_size", 256))),
            "-fa", "on" if prof.get("flash_attn", True) else "off",
            "-ctk", str(prof.get("cache_type_k") or "q8_0"),
            "-ctv", str(prof.get("cache_type_v") or "q4_0"),
            "--metrics",
        ]
        if is_thinking_model:
            cmd.extend(["--reasoning-budget", str(int(prof.get("reasoning_budget", 256)))])
        if "nemo" in model_lower:
            cmd.extend([
                "--chat-template",
                "{{ bos_token }}{% for message in messages %}{% if message['role'] == 'user' %}[INST] {{ message['content'] }} [/INST]{% elif message['role'] == 'assistant' %}{{ message['content'] }}</s>{% endif %}{% endfor %}",
            ])
        if prof.get("engram_cpu_offload"):
            cmd.extend(["-ot", "per_layer_token_embd.weight=CPU"])

        ncmoe_val = int(prof.get("ncmoe", 0))
        if is_moe_model and ncmoe_val > 0:
            batch_threads = min(10, max(6, (os.cpu_count() or 8) - 2))
            cmd.extend(["-ncmoe", str(ncmoe_val), "-tb", str(batch_threads)])
            if prof.get("load_mode_none", True):
                cmd.extend(["--load-mode", "none"])
        elif prof.get("load_mode_none", True):
            cmd.extend(["--load-mode", "none", "--lazy-mode", "off"])

        mmproj_path = find_mmproj_for_model(model_path)
        if mmproj_path:
            cmd.extend(["--mmproj", mmproj_path])
            logger.info(f"Attaching Vision mmproj to llama-server: {os.path.basename(mmproj_path)}")

        has_mtp = _gguf_has_mtp_tensors(model_path)
        use_mtp = bool(prof.get("mtp_enabled", _MTP_ENABLED)) and has_mtp
        effective_draft_max = int(prof.get("mtp_draft_max") or _MTP_DRAFT_N_MAX)
        if use_mtp:
            cmd.extend([
                "--spec-type", "draft-mtp",
                "--spec-draft-n-max", str(effective_draft_max),
                "--spec-draft-sampling", "greedy",
            ])
        elif is_12b_dense:
            cmd.extend([
                "--spec-type", "ngram-simple",
                "--spec-draft-n-max", "8",
            ])

        extra_args_str = str(prof.get("extra_args") or "").strip()
        if extra_args_str:
            try:
                cmd.extend(shlex.split(extra_args_str))
            except Exception as exc:
                logger.warning(f"Ignoring invalid extra_args in llm_config.json: {exc}")
        _LAST_MTP_STATS["enabled"] = use_mtp
        _LAST_MTP_STATS["draft_n_max"] = effective_draft_max if use_mtp else 0
        _LAST_MTP_STATS["last_acceptance_pct"] = None
        _LAST_MTP_STATS["last_drafted"] = 0
        _LAST_MTP_STATS["last_accepted"] = 0

        try:
            log_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "logs"))
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, "llama_server.log")
            server_log_fp = open(log_file, "a", encoding="utf-8", errors="ignore")

            _SERVER_PROCESS = subprocess.Popen(
                cmd,
                stdout=server_log_fp,
                stderr=server_log_fp,
                creationflags=creationflags,
            )

            # Wait for server to finish model GPU loading (up to 90s timeout for large GGUF files)
            start_t = time.time()
            while time.time() - start_t < 90:
                if _SERVER_PROCESS.poll() is not None:
                    logger.error(f"Native Vulkan llama-server exited early with code {_SERVER_PROCESS.returncode} for {model_path}")
                    _LOADED_MODEL_PATH = None
                    return False
                if _is_server_healthy():
                    _LOADED_MODEL_PATH = model_path
                    touch_activity()
                    logger.info(f"Native Vulkan llama-server is ready and healthy ({os.path.basename(model_path)}, mtp={use_mtp}).")
                    return True
                time.sleep(0.5)

            logger.error("Native Vulkan llama-server startup timed out.")
            _LOADED_MODEL_PATH = None
            return False
        except Exception as exc:
            logger.error(f"Failed to launch llama-server: {exc}")
            _LOADED_MODEL_PATH = None
            return False


def load_model(model_path: str, n_ctx: int = 8192, n_gpu_layers: int = -1) -> Dict[str, Any]:
    """Loads and verifies a GGUF model for native execution."""
    global _LOADED_MODEL_PATH

    if not is_native_engine_available():
        return {
            "ok": False,
            "error": "Native llama.cpp engine binaries not found.",
            "available": False,
        }

    if not os.path.exists(model_path):
        return {"ok": False, "error": f"Model file not found: {model_path}"}

    success = ensure_native_server_running(model_path)
    if not success:
        return {"ok": False, "error": "Failed to start native llama-server."}

    _LOADED_MODEL_PATH = model_path
    logger.info(f"Loaded GGUF model path: {model_path}")

    return {
        "ok": True,
        "model_path": model_path,
        "load_time_s": 0.5,
        "n_ctx": n_ctx,
        "n_gpu_layers": n_gpu_layers,
    }


def unload_model() -> Dict[str, Any]:
    """Unloads the currently loaded GGUF model and frees VRAM/RAM immediately."""
    global _LOADED_MODEL_PATH, _SERVER_PROCESS
    _LOADED_MODEL_PATH = None
    _SERVER_PROCESS = None
    _kill_all_llama_processes()
    reset_live_telemetry()
    logger.info("Unloaded GGUF model and freed VRAM/RAM.")
    return {"ok": True, "message": "Modell erfolgreich aus VRAM & RAM entladen."}


def generate_stream(
    prompt: str,
    max_tokens: int = 16384,
    temperature: Optional[float] = None,
    stop: Optional[List[str]] = None,
    preset: str = "general_thinking",
) -> Generator[str, None, None]:
    """Generates streaming text response from native GGUF model via llama-server HTTP API."""
    global _LOADED_MODEL_PATH

    if not _LOADED_MODEL_PATH or not os.path.exists(_LOADED_MODEL_PATH):
        preferred = get_preferred_model_path()
        if preferred:
            _LOADED_MODEL_PATH = preferred
        else:
            yield "❌ Fehler: Kein .gguf Modell in F:\\KI\\models\\ gefunden."
            return

    if not ensure_native_server_running(_LOADED_MODEL_PATH):
        yield "❌ Native llama-server konnte nicht gestartet werden."
        return

    url = f"http://127.0.0.1:{_SERVER_PORT}/v1/chat/completions"
    
    default_stop = ["USER:", "\nUSER:", "\nUSER", "USER :", "<|im_end|>", "<|endoftext|>"]
    stop_tokens = list(set((stop or []) + default_stop))

    sampling = dict(SAMPLING_PRESETS.get(preset) or SAMPLING_PRESETS["general_thinking"])
    if temperature is not None:
        sampling["temperature"] = temperature

    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": sampling["temperature"],
        "top_p": sampling["top_p"],
        "top_k": sampling["top_k"],
        "min_p": sampling["min_p"],
        "presence_penalty": sampling["presence_penalty"],
        "repeat_penalty": sampling["repeat_penalty"],
        "stream": True,
        "stop": stop_tokens,
    }

    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        in_reasoning = False
        with urllib.request.urlopen(req, timeout=180) as res:
            for raw_line in res:
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        if in_reasoning:
                            yield "</think>\n"
                            in_reasoning = False
                        break
                    try:
                        chunk_json = json.loads(data_str)
                        if chunk_json.get("timings"):
                            _update_mtp_stats_from_timings(chunk_json.get("timings"))
                        choices = chunk_json.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta") or {}
                            reasoning = delta.get("reasoning_content") or ""
                            content = delta.get("content") or ""
                            if reasoning:
                                if not in_reasoning:
                                    yield "<think>"
                                    in_reasoning = True
                                yield reasoning
                            if content:
                                if in_reasoning:
                                    yield "</think>\n"
                                    in_reasoning = False
                                yield content
                    except Exception:
                        pass
    except Exception as exc:
        logger.error(f"Native stream generation HTTP error: {exc}")
        yield f"❌ Native Generation Error: {exc}"


def _extract_fallback_xml_tool_calls(text: str) -> List[Dict[str, Any]]:
    """
    Fallback parser for Qwen 3.5 XML tool calls (<tool_call><function=name><parameter=k>v</parameter></function></tool_call>)
    when llama-server emits them inside reasoning_content or content instead of structured delta.tool_calls.
    """
    import re

    if not text or "<function=" not in text:
        return []

    calls: List[Dict[str, Any]] = []
    fn_pattern = re.compile(r"<function=([a-zA-Z0-9_\-]+)>([\s\S]*?)</function>", re.IGNORECASE)
    param_pattern = re.compile(r"<parameter=([a-zA-Z0-9_\-]+)>([\s\S]*?)</parameter>", re.IGNORECASE)

    for idx, m in enumerate(fn_pattern.finditer(text)):
        fn_name = m.group(1).strip()
        body = m.group(2)
        args_dict: Dict[str, Any] = {}
        for pm in param_pattern.finditer(body):
            key = pm.group(1).strip()
            raw_val = pm.group(2).strip()
            # Try JSON parsing for ints/bools/lists, otherwise keep as string
            try:
                args_dict[key] = json.loads(raw_val)
            except Exception:
                args_dict[key] = raw_val
        calls.append({
            "id": f"xml_call_{idx}",
            "type": "function",
            "function": {
                "name": fn_name,
                "arguments": json.dumps(args_dict, ensure_ascii=False),
            },
        })
    return calls


_TOOL_INTENT_HINTS = (
    "aufrufen", "rufe", "verwende", "verwenden", "nutze", "nutzen", "benutze",
    "ausführen", "führe", "starte", "prüfe", "call", "invoke", "execute", "run",
    "werde", "muss", "soll", "will",
)


def _detect_missed_tool_intent(reasoning_text: str, content_text: str, available_tool_names: set) -> Optional[str]:
    """
    Detects when the model explicitly planned to call a registered tool inside <think>
    but emitted 0 tool_calls after </think> (hallucinating the answer instead).
    Returns the first planned tool name if detected, else None.
    """
    if not available_tool_names or not reasoning_text:
        return None
    r_low = reasoning_text.lower()
    if not any(hint in r_low for hint in _TOOL_INTENT_HINTS):
        return None
    for tname in sorted(available_tool_names):
        if re.search(rf"\b{re.escape(tname.lower())}\b", r_low):
            return tname
    return None


def generate_stream_with_tools(
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]] = None,
    tool_executor: Optional[Any] = None,
    max_tokens: int = 16384,
    temperature: Optional[float] = None,
    preset: str = "general_thinking",
    max_tool_rounds: int = 100,
    step_emitter: Optional[Any] = None,
) -> Generator[str, None, None]:
    """
    Streams chat responses from llama-server using native OpenAI-compatible messages & tool_calls.
    Executes requested Phoenix tools deterministically and feeds real tool outputs back to the model.
    """
    global _LOADED_MODEL_PATH

    if not _LOADED_MODEL_PATH or not os.path.exists(_LOADED_MODEL_PATH):
        preferred = get_preferred_model_path()
        if preferred:
            _LOADED_MODEL_PATH = preferred
        else:
            yield "❌ Fehler: Kein .gguf Modell in F:\\KI\\models\\ gefunden."
            return

    if not ensure_native_server_running(_LOADED_MODEL_PATH):
        yield "❌ Native llama-server konnte nicht gestartet werden."
        return

    url = f"http://127.0.0.1:{_SERVER_PORT}/v1/chat/completions"
    sampling = dict(SAMPLING_PRESETS.get(preset) or SAMPLING_PRESETS["general_thinking"])
    if temperature is not None:
        sampling["temperature"] = temperature

    conv_messages: List[Dict[str, Any]] = [dict(m) for m in messages]
    empty_nudges = 0
    tool_intent_retries = 0
    force_tool_choice: Optional[str] = None
    available_tool_names = {
        str(t.get("function", {}).get("name") or "").strip()
        for t in (tools or [])
        if isinstance(t, dict) and isinstance(t.get("function"), dict) and t.get("function", {}).get("name")
    }

    def _msg_char_len(m: Dict[str, Any]) -> int:
        n = len(str(m.get("content") or ""))
        for tc in (m.get("tool_calls") or []):
            fn = tc.get("function") if isinstance(tc, dict) else None
            if isinstance(fn, dict):
                n += len(str(fn.get("arguments") or "")) + len(str(fn.get("name") or ""))
        return n

    def _compact_tool_history_if_needed(msgs: List[Dict[str, Any]], max_chars: int = 20000, keep_recent: int = 3) -> None:
        """Keeps long multi-step tool runs safely inside the 16K VRAM context window (including tool_calls arguments)."""
        total_chars = sum(_msg_char_len(m) for m in msgs)
        if total_chars <= max_chars:
            return
        cutoff = max(1, len(msgs) - keep_recent)
        # Pass 1: compact old tool outputs AND old assistant tool_call arguments (e.g. large edit/create payloads)
        for m in msgs[:cutoff]:
            if m.get("role") == "tool" and isinstance(m.get("content"), str) and len(m["content"]) > 260:
                m["content"] = m["content"][:240] + "... [älteres Tool-Ergebnis gekürzt]"
            elif m.get("role") == "assistant":
                if isinstance(m.get("content"), str) and len(m["content"]) > 300:
                    m["content"] = m["content"][:280] + "... [gekürzt]"
                for tc in (m.get("tool_calls") or []):
                    fn = tc.get("function") if isinstance(tc, dict) else None
                    if isinstance(fn, dict) and len(str(fn.get("arguments") or "")) > 240:
                        fn["arguments"] = json.dumps({"_compacted": True, "summary": str(fn["arguments"])[:160]}, ensure_ascii=False)
            total_chars = sum(_msg_char_len(x) for x in msgs)
            if total_chars <= max_chars:
                return
        # Pass 2: trim even recent tool results if still over budget
        for m in msgs[1:]:
            if m.get("role") == "tool" and isinstance(m.get("content"), str) and len(m["content"]) > 1000:
                m["content"] = m["content"][:950] + "... [Tool-Ergebnis für 16K-Kontext gekürzt]"
                total_chars = sum(_msg_char_len(x) for x in msgs)
                if total_chars <= max_chars:
                    return

    def _normalize_messages_for_chat_template(msgs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Merges all system messages into a single index-0 system message (required by strict Jinja templates like Qwen3.5)."""
        sys_parts: List[str] = []
        other: List[Dict[str, Any]] = []
        for m in msgs:
            if not isinstance(m, dict):
                continue
            if m.get("role") == "system":
                c = str(m.get("content") or "").strip()
                if c:
                    sys_parts.append(c)
            else:
                other.append(m)
        if sys_parts:
            return [{"role": "system", "content": "\n\n".join(sys_parts)}] + other
        return other

    http400_retries = 0
    total_tool_calls = 0
    loop_blocks = 0
    force_final_answer = False
    target_call_counts: Dict[str, int] = {}
    inspected_paths: List[str] = []
    tool_summaries: List[str] = []

    # Extract latest user prompt for checkpoint metadata
    latest_user_prompt = ""
    for _m in reversed(conv_messages):
        if isinstance(_m, dict) and _m.get("role") == "user":
            latest_user_prompt = str(_m.get("content") or "").strip()
            break

    # Inject compact checkpoint hint if a previous multi-step run was interrupted/braked
    cp_hint = _load_recent_task_checkpoint()
    if cp_hint:
        conv_messages.insert(0, {"role": "system", "content": cp_hint})

    for round_idx in range(max_tool_rounds + 1):
        _compact_tool_history_if_needed(conv_messages)

        # Proactive 80% Context Brake: force clean final answer before hitting 16K HTTP 500
        est_chars = sum(_msg_char_len(m) for m in conv_messages)
        live_ctx_pct = get_live_inference_telemetry().get("ctx_pct", 0.0) if round_idx >= 2 else 0.0
        context_brake_hit = round_idx >= 2 and (est_chars >= 42000 or live_ctx_pct >= 82.0 or force_final_answer)
        if context_brake_hit and tools and tool_executor:
            if total_tool_calls >= 3:
                _save_task_checkpoint(latest_user_prompt, inspected_paths, tool_summaries, reason="context_or_loop_brake")
            if step_emitter:
                yield step_emitter("DONE", f"brake_{round_idx}", "🛑 Kontext-/Loop-Notbremse: Erstelle finale Antwort (Checkpoint gespeichert)")
            conv_messages.append({
                "role": "user",
                "content": (
                    "NOTBREMSE (Kontext-/Loop-Schutz): Rufe KEINE weiteren Tools auf. "
                    "Dein bisheriger Fortschritt wurde automatisch als Checkpoint gespeichert. "
                    "Formuliere jetzt sofort eine klare, strukturierte Antwort aus deinen bisherigen Erkenntnissen."
                ),
            })
            allow_tools = False
        else:
            allow_tools = bool(tools and tool_executor and round_idx < max_tool_rounds)
        payload: Dict[str, Any] = {
            "messages": _normalize_messages_for_chat_template(conv_messages),
            "max_tokens": max_tokens,
            "temperature": sampling["temperature"],
            "top_p": sampling["top_p"],
            "top_k": sampling["top_k"],
            "min_p": sampling["min_p"],
            "presence_penalty": sampling["presence_penalty"],
            "repeat_penalty": sampling["repeat_penalty"],
            "stream": True,
        }
        if allow_tools:
            payload["tools"] = tools
            payload["tool_choice"] = force_tool_choice or "auto"
            used_forced_choice = bool(force_tool_choice)
            force_tool_choice = None
        else:
            used_forced_choice = False

        in_reasoning = False
        collected_content: List[str] = []
        collected_reasoning: List[str] = []
        tool_calls_by_idx: Dict[int, Dict[str, Any]] = {}

        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=600) as res:
                for raw_line in res:
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line.startswith("data: "):
                        continue
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        if in_reasoning:
                            yield "</think>\n"
                            in_reasoning = False
                        break
                    try:
                        chunk_json = json.loads(data_str)
                        if chunk_json.get("timings"):
                            _update_mtp_stats_from_timings(chunk_json.get("timings"))
                        choices = chunk_json.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}

                        reasoning = delta.get("reasoning_content") or ""
                        if reasoning:
                            collected_reasoning.append(reasoning)
                            if not in_reasoning:
                                yield "<think>"
                                in_reasoning = True
                            yield reasoning

                        content = delta.get("content") or ""
                        if content:
                            if in_reasoning:
                                yield "</think>\n"
                                in_reasoning = False
                            collected_content.append(content)
                            yield content

                        delta_tcs = delta.get("tool_calls") or []
                        for tc in delta_tcs:
                            idx = int(tc.get("index", 0))
                            entry = tool_calls_by_idx.setdefault(
                                idx,
                                {
                                    "id": "",
                                    "type": "function",
                                    "function": {"name": "", "arguments": ""},
                                },
                            )
                            if tc.get("id"):
                                entry["id"] = str(tc["id"])
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                entry["function"]["name"] += str(fn["name"])
                            if fn.get("arguments"):
                                entry["function"]["arguments"] += str(fn["arguments"])
                    except Exception:
                        pass
        except urllib.error.HTTPError as exc:
            if exc.code == 400 and used_forced_choice:
                logger.warning("HTTP 400 with tool_choice='required', retrying with tool_choice='auto'...")
                force_tool_choice = None
                continue
            if exc.code in (400, 500) and http400_retries < 2:
                http400_retries += 1
                logger.warning(f"HTTP {exc.code} during tool-calling stream, applying emergency compaction (retry {http400_retries})...")
                _compact_tool_history_if_needed(conv_messages, max_chars=12000, keep_recent=2)
                continue
            if total_tool_calls >= 3:
                _save_task_checkpoint(latest_user_prompt, inspected_paths, tool_summaries, reason=f"http_{exc.code}")
            logger.error(f"Native tool-calling stream HTTP error: {exc}")
            yield f"❌ Native Generation Error: {exc}"
            return
        except Exception as exc:
            if total_tool_calls >= 3:
                _save_task_checkpoint(latest_user_prompt, inspected_paths, tool_summaries, reason="exception")
            logger.error(f"Native tool-calling stream HTTP error: {exc}")
            yield f"❌ Native Generation Error: {exc}"
            return

        if in_reasoning:
            yield "</think>\n"
            in_reasoning = False

        if not allow_tools:
            if not context_brake_hit:
                _clear_task_checkpoint()
            return

        ordered_calls: List[Dict[str, Any]] = []
        if tool_calls_by_idx:
            ordered_calls = [tool_calls_by_idx[k] for k in sorted(tool_calls_by_idx.keys())]
        else:
            # Fallback: recover Qwen 3.5 XML tool calls if llama-server leaked them into reasoning_content/content
            combined_raw = "".join(collected_reasoning) + "\n" + "".join(collected_content)
            ordered_calls = _extract_fallback_xml_tool_calls(combined_raw)

        if not ordered_calls:
            reasoning_str = "".join(collected_reasoning)
            content_str = "".join(collected_content)

            # Tool-Intent-Guard: if model planned a registered tool in <think> on round 0
            # but skipped emitting a real function call, enforce 1 corrective retry.
            if (
                round_idx == 0
                and tool_intent_retries < 1
                and round_idx < max_tool_rounds
                and available_tool_names
            ):
                missed_tool = _detect_missed_tool_intent(reasoning_str, content_str, available_tool_names)
                if missed_tool:
                    tool_intent_retries += 1
                    logger.warning(
                        "[native_engine] Tool-Intent-Guard triggered: planned '%s' in <think> but emitted 0 tool_calls. Retrying with tool_choice='required'.",
                        missed_tool,
                    )
                    if step_emitter:
                        yield step_emitter("DONE", "tool_guard", f"🛡️ Tool-Intent-Guard: Erzwinge echten Aufruf ({missed_tool})")
                    conv_messages.append({"role": "assistant", "content": content_str})
                    conv_messages.append({
                        "role": "user",
                        "content": (
                            f"STOPP (Tool-Intent-Guard): Du hast in deinen Gedanken geplant, das Tool `{missed_tool}` "
                            "aufzurufen, aber KEINEN echten Function-Call gesendet! Rufe JETZT sofort das benötigte Tool "
                            "echt auf (nichts schätzen oder erfinden) und antworte danach neu auf Basis der echten Tool-Ausgabe."
                        ),
                    })
                    force_tool_choice = "required"
                    continue

            # Auto-nudge if model only emitted <think> reasoning and stopped without answer or tool_call
            if not content_str.strip() and empty_nudges < 2 and round_idx < max_tool_rounds:
                empty_nudges += 1
                conv_messages.append({
                    "role": "user",
                    "content": "Du hast eben nur nachgedacht, aber noch kein Tool aufgerufen und keine Antwort geschrieben. Rufe jetzt direkt das nächste benötigte Tool auf (z. B. edit_workspace_file oder get_recent_logs) oder gib deine finale Antwort an den Nutzer.",
                })
                continue
            _clear_task_checkpoint()
            return

        for i, call in enumerate(ordered_calls):
            if not call.get("id"):
                call["id"] = f"call_{round_idx}_{i}"

        conv_messages.append({
            "role": "assistant",
            "content": "".join(collected_content),
            "tool_calls": ordered_calls,
        })

        def _format_tool_detail(raw_args: Any) -> str:
            try:
                parsed = json.loads(raw_args) if isinstance(raw_args, str) and raw_args.strip() else (raw_args if isinstance(raw_args, dict) else {})
            except Exception:
                return ""
            if not isinstance(parsed, dict) or not parsed:
                return ""
            parts_d: List[str] = []
            for k in ("action", "mode", "path", "file_path", "query", "key", "section", "branch_name", "goal"):
                val = parsed.get(k)
                if val is not None and str(val).strip():
                    s = str(val).strip().replace("-->", "").replace("\n", " ")
                    if len(s) > 48:
                        s = "…" + s[-45:]
                    parts_d.append(s)
                if len(parts_d) >= 2:
                    break
            return ": ".join(parts_d) if parts_d else ""

        for i, call in enumerate(ordered_calls):
            fn_name = call["function"]["name"].strip()
            fn_args = call["function"]["arguments"]
            step_id = f"tool_{round_idx}_{i}"
            detail = _format_tool_detail(fn_args)
            detail_str = f" ({detail})" if detail else ""

            # Track target for Loop-Breaker & Auto-Checkpointing
            parsed_arg_dict = {}
            try:
                parsed_arg_dict = json.loads(fn_args) if isinstance(fn_args, str) and fn_args.strip() else (fn_args if isinstance(fn_args, dict) else {})
            except Exception:
                parsed_arg_dict = {}
            target_path = str(parsed_arg_dict.get("path") or parsed_arg_dict.get("file_path") or "").strip()
            loop_key = f"{fn_name}::{target_path.lower()}" if target_path else f"{fn_name}::{detail.lower()[:40]}"
            target_call_counts[loop_key] = target_call_counts.get(loop_key, 0) + 1

            # Loop-Breaker: stop endless repeated searches/reads on the exact same file (>4x)
            if fn_name in {"search_in_file", "read_file", "list_directory"} and target_call_counts[loop_key] > 4:
                loop_blocks += 1
                if loop_blocks >= 3:
                    force_final_answer = True
                result = {
                    "ok": False,
                    "loop_blocked": True,
                    "error": (
                        f"LOOP-BREAKER: Du hast `{fn_name}` bereits >4× auf '{target_path or detail}' aufgerufen. "
                        "Stoppe weitere Wiederholungen auf diesem Ziel und nutze deine bisherigen Erkenntnisse!"
                    ),
                }
                if step_emitter:
                    yield step_emitter("DONE", step_id, f"🛑 Loop-Breaker: {fn_name}{detail_str} gestoppt")
            else:
                if step_emitter:
                    yield step_emitter("START", step_id, f"🔧 {fn_name}{detail_str}...")

                result = tool_executor(fn_name, fn_args)
                total_tool_calls += 1
                dur = result.get("duration_ms")
                dur_str = f" · {dur:.0f} ms" if isinstance(dur, (int, float)) else ""

                if target_path and result.get("ok") and target_path not in inspected_paths:
                    inspected_paths.append(target_path)
                tool_summaries.append(f"{fn_name}({detail[:35]}):{'ok' if result.get('ok') else 'err'}")

                if step_emitter:
                    if result.get("ok"):
                        yield step_emitter("DONE", step_id, f"🔧 {fn_name}{detail_str}{dur_str}")
                    elif result.get("policy_blocked"):
                        yield step_emitter("DONE", step_id, f"🛡️ Blockiert: {fn_name}{detail_str} (Security-Policy)")
                    elif result.get("rolled_back"):
                        yield step_emitter("DONE", step_id, f"↩️ Rollback: {fn_name}{detail_str} (Test fehlgeschlagen)")
                    else:
                        yield step_emitter("DONE", step_id, f"⚠️ Fehler: {fn_name}{detail_str}")

            tool_json_str = json.dumps(result, ensure_ascii=False)
            if len(tool_json_str) > 4500:
                tool_json_str = tool_json_str[:4400] + '... [gekürzt]"}'
            conv_messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "name": fn_name,
                "content": tool_json_str,
            })

        if total_tool_calls >= 4:
            _save_task_checkpoint(latest_user_prompt, inspected_paths, tool_summaries, reason="in_progress")


def _update_mtp_stats_from_timings(timings: Optional[Dict[str, Any]]) -> None:
    """Updates live MTP speculative decoding acceptance telemetry from llama-server timings."""
    if not isinstance(timings, dict):
        return
    if timings.get("predicted_per_second") is not None:
        try:
            _LAST_MTP_STATS["predicted_per_second"] = round(float(timings["predicted_per_second"]), 2)
        except Exception:
            pass
    drafted = timings.get("draft_n")
    accepted = timings.get("draft_n_accepted")
    if drafted is not None and accepted is not None:
        try:
            d = int(drafted)
            a = int(accepted)
            if d > 0:
                _LAST_MTP_STATS["last_drafted"] = d
                _LAST_MTP_STATS["last_accepted"] = a
                _LAST_MTP_STATS["last_acceptance_pct"] = round((a / d) * 100.0, 1)
                _LAST_MTP_STATS["total_drafted"] = int(_LAST_MTP_STATS.get("total_drafted") or 0) + d
                _LAST_MTP_STATS["total_accepted"] = int(_LAST_MTP_STATS.get("total_accepted") or 0) + a
                td = _LAST_MTP_STATS["total_drafted"]
                ta = _LAST_MTP_STATS["total_accepted"]
                if td > 0:
                    _LAST_MTP_STATS["total_acceptance_pct"] = round((ta / td) * 100.0, 1)
        except Exception:
            pass


def _refresh_mtp_stats_from_log_fallback() -> None:
    """Parses latest llama_server.log speculative acceptance line if timings were not in stream chunks."""
    if _LAST_MTP_STATS.get("last_acceptance_pct") is not None:
        return
    try:
        import re
        log_file = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "logs", "llama_server.log"))
        if not os.path.isfile(log_file):
            return
        with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()[-120:]
        for line in reversed(lines):
            # Matches e.g.: drafted = 120, accepted = 84 (70.00%) or accept = 70.0%
            m = re.search(r"drafted\s*=\s*(\d+).*?accepted\s*=\s*(\d+)", line, re.IGNORECASE)
            if m:
                d, a = int(m.group(1)), int(m.group(2))
                if d > 0:
                    _LAST_MTP_STATS["last_drafted"] = d
                    _LAST_MTP_STATS["last_accepted"] = a
                    _LAST_MTP_STATS["last_acceptance_pct"] = round((a / d) * 100.0, 1)
                    return
            m2 = re.search(r"accept(?:ance)?\s*(?:rate)?\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)\s*%", line, re.IGNORECASE)
            if m2:
                _LAST_MTP_STATS["last_acceptance_pct"] = round(float(m2.group(1)), 1)
                return
    except Exception:
        pass


def get_live_inference_telemetry() -> Dict[str, Any]:
    """Reads the tail of logs/llama_server.log (<1 ms) for live context fill & prompt-processing progress."""
    info: Dict[str, Any] = {
        "phase": "idle",
        "ctx_used": 0,
        "ctx_max": 16384,
        "ctx_pct": 0.0,
        "prompt_progress_pct": 0.0,
        "prompt_tps": None,
        "gen_tps": None,
        "gen_tokens": 0,
    }
    try:
        log_file = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "logs", "llama_server.log"))
        if not os.path.isfile(log_file):
            return info
        size = os.path.getsize(log_file)
        start_pos = max(0, size - 16000, _LOG_TELEMETRY_OFFSET)
        if start_pos >= size:
            return info
        with open(log_file, "rb") as f:
            f.seek(start_pos)
            chunk = f.read().decode("utf-8", errors="ignore")
        # Ignore entries from previous llama-server sessions after a model switch/restart
        init_idx = chunk.rfind("srv  llama_server: initializing")
        if init_idx != -1:
            chunk = chunk[init_idx:]
        lines = chunk.splitlines()

        last_state = "idle"
        for line in lines:
            m_ctx = re.search(r"n_ctx_slot\s*=\s*(\d+)", line)
            if m_ctx:
                info["ctx_max"] = int(m_ctx.group(1))

            if "launch_slot_" in line and "processing task" in line:
                last_state = "prompt"
                info["prompt_progress_pct"] = 0.0
                info["gen_tokens"] = 0

            m_pp = re.search(
                r"prompt processing,\s*n_tokens\s*=\s*(\d+),\s*progress\s*=\s*([0-9.]+).*?/\s*([0-9.]+)\s*tokens per second",
                line,
            )
            if m_pp:
                last_state = "prompt"
                info["prompt_progress_pct"] = round(min(100.0, float(m_pp.group(2)) * 100.0), 1)
                info["prompt_tps"] = round(float(m_pp.group(3)), 1)
                n_tok = int(m_pp.group(1))
                if n_tok > info["ctx_used"]:
                    info["ctx_used"] = n_tok

            m_gen = re.search(r"n_(?:gen|decoded)\s*=\s*(\d+),\s*tg\s*=\s*([0-9.]+)\s*t/s", line)
            if m_gen:
                last_state = "generating"
                info["gen_tokens"] = int(m_gen.group(1))
                info["gen_tps"] = round(float(m_gen.group(2)), 1)

            m_eval = re.search(r"eval time\s*=.*?,\s*([0-9.]+)\s*tokens per second", line)
            if m_eval and "prompt eval" not in line:
                info["gen_tps"] = round(float(m_eval.group(1)), 1)

            m_peval = re.search(r"prompt eval time\s*=.*?,\s*([0-9.]+)\s*tokens per second", line)
            if m_peval:
                info["prompt_tps"] = round(float(m_peval.group(1)), 1)

            m_rel = re.search(r"stop processing:\s*n_tokens\s*=\s*(\d+)", line)
            if m_rel:
                last_state = "idle"
                info["ctx_used"] = int(m_rel.group(1))
                info["prompt_progress_pct"] = 100.0

        info["phase"] = last_state
        if info["ctx_max"] > 0:
            info["ctx_pct"] = round(min(100.0, (info["ctx_used"] / info["ctx_max"]) * 100.0), 1)
    except Exception:
        pass
    return info


def get_native_engine_status() -> Dict[str, Any]:
    """Returns telemetry status of the Native LLM Engine."""
    global _LOADED_MODEL_PATH
    models = list_local_gguf_models()
    server_online = _is_server_healthy()
    if server_online and not _LOADED_MODEL_PATH:
        _LOADED_MODEL_PATH = get_preferred_model_path()

    _refresh_mtp_stats_from_log_fallback()
    live_info = get_live_inference_telemetry() if server_online else {
        "phase": "offline",
        "ctx_used": 0,
        "ctx_max": 16384,
        "ctx_pct": 0.0,
        "prompt_progress_pct": 0.0,
        "prompt_tps": None,
        "gen_tps": None,
        "gen_tokens": 0,
    }

    return {
        "ok": True,
        "available": is_native_engine_available(),
        "loaded_model_path": _LOADED_MODEL_PATH,
        "is_model_loaded": server_online and _LOADED_MODEL_PATH is not None,
        "server_online": server_online,
        "available_models_count": len(models),
        "available_models": models,
        "mtp": dict(_LAST_MTP_STATS),
        "live": live_info,
    }


