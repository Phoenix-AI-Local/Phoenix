import psutil
import time
import requests
import subprocess
import re
import platform
import shutil
import locale

try:
    from modules.logger import logger
except Exception:
    import logging
    logger = logging.getLogger("system_monitor")

_ACTIVE = True
_last_log_ts = {}
_last_gpu_poll_ts = 0.0
_last_gpu_load = 0.0
_last_gpu_temp = 0.0
_GPU_POLL_INTERVAL_S = 3.0


def set_active(state: bool = True) -> None:
    global _ACTIVE
    _ACTIVE = bool(state)


def is_active() -> bool:
    return bool(_ACTIVE)


def _log_throttled(level: str, key: str, message: str, min_interval_s: int = 60) -> None:
    now = time.time()
    last = float(_last_log_ts.get(key) or 0.0)
    if (now - last) < float(min_interval_s):
        return
    _last_log_ts[key] = now
    if level == "error":
        logger.error(message)
    else:
        logger.warning(message)


# ============================
# OLLAMA STATUS CHECK
# ============================

def ollama_running():
    try:
        r = requests.get("http://localhost:11434", timeout=1)
        return r.status_code == 200
    except requests.RequestException:
        return False


# ============================
# AMD GPU USAGE (Windows)
# ============================

def _parse_number(value: str):
    if value is None:
        return None
    v = value.strip().strip('"')
    if not v:
        return None
    # Lokale Dezimaltrennzeichen abfangen (z. B. 12,34)
    v = v.replace(",", ".")
    try:
        return float(v)
    except Exception as exc:
        _log_throttled("warning", "parse_number", f"[stats] failed to parse numeric value: {exc}", 120)
        return None


def _decode_subprocess_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if not isinstance(value, (bytes, bytearray)):
        return str(value)
    encodings = []
    preferred = str(locale.getpreferredencoding(False) or "").strip()
    if preferred:
        encodings.append(preferred)
    encodings.extend(["utf-8", "utf-8-sig", "cp850", "cp1252", "latin-1"])
    seen = set()
    for encoding in encodings:
        enc = encoding.lower()
        if enc in seen:
            continue
        seen.add(enc)
        try:
            return bytes(value).decode(encoding)
        except Exception:
            continue
    return bytes(value).decode("utf-8", errors="replace")


_ADL_LOCK = None
_ADL_LIB = None
_ADL_CTX = None
_ADL_INIT_FAILED = False
_ADL_ALLOCS = []


def _read_amd_adl_gpu_metrics():
    """
    Reads real AMD GPU utilization (%) and edge temperature (°C) directly from
    Windows AMD Adrenalin `atiadlxx.dll` (no admin rights, <1 ms, 0 subprocesses).
    Returns (load_pct, temp_c) or None if unavailable.
    """
    global _ADL_LOCK, _ADL_LIB, _ADL_CTX, _ADL_INIT_FAILED
    if _ADL_INIT_FAILED:
        return None
    try:
        import ctypes
        import threading

        if _ADL_LOCK is None:
            _ADL_LOCK = threading.Lock()

        class _ADLSingleSensorData(ctypes.Structure):
            _fields_ = [("supported", ctypes.c_int), ("value", ctypes.c_int)]

        class _ADLPMLogDataOutput(ctypes.Structure):
            _fields_ = [("size", ctypes.c_int), ("sensors", _ADLSingleSensorData * 256)]

        with _ADL_LOCK:
            if _ADL_LIB is None:
                adl = ctypes.CDLL("atiadlxx.dll")
                malloc_cb_type = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_int)

                def _malloc(size):
                    buf = ctypes.create_string_buffer(size)
                    _ADL_ALLOCS.append(buf)
                    return ctypes.addressof(buf)

                cb = malloc_cb_type(_malloc)
                _ADL_ALLOCS.append(cb)

                ctx = ctypes.c_void_p()
                adl.ADL2_Main_Control_Create.argtypes = [malloc_cb_type, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
                adl.ADL2_Main_Control_Create.restype = ctypes.c_int
                if adl.ADL2_Main_Control_Create(cb, 1, ctypes.byref(ctx)) != 0:
                    _ADL_INIT_FAILED = True
                    return None

                adl.ADL2_New_QueryPMLogData_Get.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_int,
                    ctypes.POINTER(_ADLPMLogDataOutput),
                ]
                adl.ADL2_New_QueryPMLogData_Get.restype = ctypes.c_int
                _ADL_LIB = adl
                _ADL_CTX = ctx

            pm = _ADLPMLogDataOutput()
            pm.size = ctypes.sizeof(pm)
            rc = _ADL_LIB.ADL2_New_QueryPMLogData_Get(_ADL_CTX, 0, ctypes.byref(pm))
            if rc != 0:
                return None

            # Official AMD ADL PMLOG_SENSORS indices:
            # 8 = PMLOG_TEMPERATURE_EDGE, 27 = PMLOG_TEMPERATURE_HOTSPOT, 19 = PMLOG_INFO_ACTIVITY_GFX
            temp_c = None
            if pm.sensors[8].supported and 0 < pm.sensors[8].value < 130:
                temp_c = float(pm.sensors[8].value)
            elif pm.sensors[27].supported and 0 < pm.sensors[27].value < 130:
                temp_c = float(pm.sensors[27].value)

            load_pct = None
            if pm.sensors[19].supported and 0 <= pm.sensors[19].value <= 100:
                load_pct = float(pm.sensors[19].value)

            if temp_c is None and load_pct is None:
                return None
            return (
                round(load_pct, 1) if load_pct is not None else 0.0,
                round(temp_c, 1) if temp_c is not None else 0.0,
            )
    except Exception:
        _ADL_INIT_FAILED = True
        return None


def get_amd_gpu_usage():
    global _last_gpu_poll_ts, _last_gpu_load, _last_gpu_temp

    system_name = platform.system().lower()
    if not system_name.startswith("win"):
        # Non-Windows: keep quiet and return cached/default values.
        # Optional Linux fallback for NVIDIA via nvidia-smi.
        nvidia = shutil.which("nvidia-smi")
        if nvidia:
            try:
                cp = subprocess.run(
                    [nvidia, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                    capture_output=True,
                    text=False,
                    timeout=3,
                    check=False,
                )
                raw = _decode_subprocess_text(cp.stdout).strip().splitlines()
                vals = []
                for line in raw:
                    v = _parse_number(line)
                    if v is not None:
                        vals.append(v)
                if vals:
                    _last_gpu_load = round(max(0.0, min(100.0, max(vals))), 1)
            except Exception:
                pass
        return _last_gpu_load, _last_gpu_temp

    now = time.time()
    if (now - float(_last_gpu_poll_ts)) < _GPU_POLL_INTERVAL_S:
        return _last_gpu_load, _last_gpu_temp

    # Primär: Direkte AMD Adrenalin ADL-DLL (<1 ms, echte GPU-Auslastung + Temperatur in °C!)
    adl_metrics = _read_amd_adl_gpu_metrics()
    if adl_metrics is not None:
        _last_gpu_load, _last_gpu_temp = adl_metrics
        _last_gpu_poll_ts = now
        return _last_gpu_load, _last_gpu_temp

    # Fallback 1: Get-Counter (liefert "CookedValue" stabiler als typeperf-CSV Parsing)
    try:
        ps_cmd = (
            "$samples = Get-Counter '\\GPU Engine(*)\\Utilization Percentage' "
            "| Select-Object -ExpandProperty CounterSamples; "
            "if (-not $samples) { '0' } "
            "else { ($samples | Measure-Object -Property CookedValue -Maximum).Maximum }"
        )
        cp = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=False,
            timeout=6,
            check=False,
        )
        raw = _decode_subprocess_text(cp.stdout).strip() or _decode_subprocess_text(cp.stderr).strip()
        value = _parse_number(raw)
        if value is not None:
            _last_gpu_load = round(max(0.0, min(100.0, value)), 1)
            _last_gpu_temp = 0
            _last_gpu_poll_ts = now
            return _last_gpu_load, _last_gpu_temp  # temp derzeit nicht verfügbar
    except Exception as exc:
        _log_throttled("warning", "gpu_get_counter", f"[stats] Get-Counter failed: {exc}", 300)

    # Fallback: typeperf (für Systeme, wo Get-Counter fehlschlägt)
    try:
        cp = subprocess.run(
            ["typeperf", "\\GPU Engine(*)\\Utilization Percentage", "-sc", "1"],
            capture_output=True,
            text=False,
            timeout=6,
            check=False,
        )
        raw = _decode_subprocess_text(cp.stdout)
        if not raw:
            raise RuntimeError("typeperf returned empty output")
        lines = raw.splitlines()
        values = []

        for line in lines:
            # Zahlen in Quotes extrahieren (Zeitstempel ist das erste Feld)
            quoted = re.findall(r'"([^"]+)"', line)
            if len(quoted) <= 1:
                continue
            for part in quoted[1:]:
                num = _parse_number(part)
                if num is not None:
                    values.append(num)

        if values:
            _last_gpu_load = round(max(0.0, min(100.0, max(values))), 1)
            _last_gpu_temp = 0
            _last_gpu_poll_ts = now
            return _last_gpu_load, _last_gpu_temp
    except Exception as exc:
        _log_throttled("warning", "gpu_typeperf", f"[stats] typeperf fallback failed: {exc}", 300)

    # Bei Fehlern letzten bekannten Wert nutzen statt hart auf 0 zu springen.
    return _last_gpu_load, _last_gpu_temp


# ============================
# SYSTEM STATS
# ============================

def get_system_stats():
    if not is_active():
        return {
            "status": "disabled",
            "cpu": 0.0,
            "ram": 0.0,
            "read_speed": 0.0,
            "write_speed": 0.0,
            "gpu_load": 0.0,
            "gpu_temp": 0.0,
            "ollama": False,
        }

    # Kleines Messfenster für stabile Werte (None liefert je nach Call-Kontext oft 0.0)
    cpu = psutil.cpu_percent(interval=0.1)
    ram = psutil.virtual_memory().percent

    # Disk Speed (MB/s), non-blocking via delta since last call
    global _last_disk_counters, _last_disk_ts
    now = time.time()
    disk_now = psutil.disk_io_counters()
    read_speed = 0.0
    write_speed = 0.0

    if _last_disk_counters is not None and _last_disk_ts is not None:
        dt = now - _last_disk_ts
        if dt > 0:
            read_speed = (disk_now.read_bytes - _last_disk_counters.read_bytes) / dt / 1024 / 1024
            write_speed = (disk_now.write_bytes - _last_disk_counters.write_bytes) / dt / 1024 / 1024

    _last_disk_counters = disk_now
    _last_disk_ts = now

    gpu_load, gpu_temp = get_amd_gpu_usage()

    return {
        "cpu": cpu,
        "ram": ram,
        "read_speed": round(read_speed, 2),
        "write_speed": round(write_speed, 2),
        "gpu_load": gpu_load,
        "gpu_temp": gpu_temp,
        "ollama": ollama_running()
    }


_last_disk_counters = None
_last_disk_ts = None
