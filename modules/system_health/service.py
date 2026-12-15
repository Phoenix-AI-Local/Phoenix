import os
import psutil
import platform
from typing import Dict, Any

from modules.logger import logger

def is_active() -> bool:
    return True

def get_system_health_report() -> Dict[str, Any]:
    """
    Generiert einen umfassenden Hardware- und Speicherdiagnose-Bericht für Phoenix.
    """
    try:
        # CPU
        cpu_percent = psutil.cpu_percent(interval=0.1)
        cpu_count = psutil.cpu_count(logical=True)
        
        # RAM
        ram = psutil.virtual_memory()
        
        # NVMe Disk Checks (F:\ und C:\)
        disks = {}
        for path, label in [("f:\\", "NVMe_Storage_F"), ("c:\\", "System_Disk_C")]:
            if os.path.exists(path):
                usage = psutil.disk_usage(path)
                disks[label] = {
                    "total_gb": round(usage.total / (1024 ** 3), 2),
                    "used_gb": round(usage.used / (1024 ** 3), 2),
                    "free_gb": round(usage.free / (1024 ** 3), 2),
                    "percent_used": usage.percent,
                }

        # Ollama Models Path Inspection
        ollama_models_path = r"F:\KI\ollama\models"
        ollama_status = {
            "path": ollama_models_path,
            "exists": os.path.exists(ollama_models_path),
            "size_gb": 0.0
        }
        if os.path.exists(ollama_models_path):
            total_size = 0
            for dirpath, _, filenames in os.walk(ollama_models_path):
                for f in filenames:
                    fp = os.path.join(dirpath, f)
                    if os.path.isfile(fp):
                        total_size += os.path.getsize(fp)
            ollama_status["size_gb"] = round(total_size / (1024 ** 3), 2)

        return {
            "status": "ok",
            "os": platform.system() + " " + platform.release(),
            "cpu": {
                "usage_percent": cpu_percent,
                "logical_cores": cpu_count,
            },
            "ram": {
                "total_gb": round(ram.total / (1024 ** 3), 2),
                "used_gb": round(ram.used / (1024 ** 3), 2),
                "available_gb": round(ram.available / (1024 ** 3), 2),
                "percent_used": ram.percent,
            },
            "disks": disks,
            "ollama_storage": ollama_status,
            "health_grade": "EXCELLENT" if ram.percent < 85 and cpu_percent < 90 else "WARNING",
        }
    except Exception as exc:
        logger.error(f"[system_health] Fehler beim Generieren des Berichts: {exc}")
        return {"status": "error", "error": str(exc)}

def run_health_check() -> Dict[str, Any]:
    report = get_system_health_report()
    is_ok = report.get("status") == "ok"
    return {
        "ok": is_ok,
        "grade": report.get("health_grade", "UNKNOWN"),
        "free_ram_gb": (report.get("ram") or {}).get("available_gb"),
        "nvme_free_gb": ((report.get("disks") or {}).get("NVMe_Storage_F") or {}).get("free_gb"),
    }
