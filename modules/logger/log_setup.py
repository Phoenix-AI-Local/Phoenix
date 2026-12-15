# modules/logger/logger.py

import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler

logger = logging.getLogger("phoenix_logger")
logger.setLevel(logging.DEBUG)
logger.propagate = False


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        request_id = "-"
        try:
            from flask import g, has_request_context

            if has_request_context():
                request_id = str(getattr(g, "request_id", "-") or "-")
        except Exception:
            request_id = "-"
        record.request_id = request_id
        return True


def _archive_current_log(log_file: str) -> None:
    if not os.path.exists(log_file):
        return
    if os.path.getsize(log_file) == 0:
        return

    log_dir = os.path.dirname(log_file)
    # Dateiname-safe Variante von: MM/DD/YYYY HH:MM
    ts = datetime.now().strftime("%m-%d-%Y_%H-%M")
    base_name = f"system_{ts}.log"
    archive_path = os.path.join(log_dir, base_name)

    # Kollisionen vermeiden (z. B. mehrere Starts in derselben Sekunde)
    if os.path.exists(archive_path):
        idx = 1
        while True:
            candidate = os.path.join(log_dir, f"system_{ts}_{idx}.log")
            if not os.path.exists(candidate):
                archive_path = candidate
                break
            idx += 1

    try:
        os.replace(log_file, archive_path)
    except PermissionError:
        # Wenn ein anderer Prozess die Datei noch hält, nicht hart abbrechen.
        # Beim nächsten sauberen Neustart wird archiviert.
        return

    # Archiv-Retention: maximal 5 Archivdateien behalten (system.log ausgeschlossen)
    archives = []
    for name in os.listdir(log_dir):
        if name == "system.log":
            continue
        if not (name.startswith("system_") and name.endswith(".log")):
            continue
        full = os.path.join(log_dir, name)
        if not os.path.isfile(full):
            continue
        try:
            mtime = os.path.getmtime(full)
        except OSError:
            continue
        archives.append((mtime, full))

    if len(archives) > 5:
        archives.sort(key=lambda x: x[0])  # oldest first
        to_delete = len(archives) - 5
        for _, path in archives[:to_delete]:
            try:
                os.remove(path)
            except OSError:
                pass

class _SafeRotatingFileHandler(RotatingFileHandler):
    """Windows-safe RotatingFileHandler that gracefully skips rollover when another process locks system.log."""

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except PermissionError:
            # Another local process (e.g. MCP server or reloader) holds a handle on system.log
            if self.stream is None or self.stream.closed:
                try:
                    self.stream = self._open()
                except OSError:
                    pass
        except OSError:
            pass


# Sicherstellen, dass keine doppelten Handler existieren
if not any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
    os.makedirs("logs", exist_ok=True)
    log_file = os.path.join("logs", "system.log")
    _archive_current_log(log_file)
    file_handler = _SafeRotatingFileHandler(log_file, maxBytes=1_048_576, backupCount=5, encoding="utf-8", delay=True)
    file_handler.setLevel(logging.DEBUG)
    file_handler.addFilter(_RequestIdFilter())
    formatter = logging.Formatter(
        "%(asctime)s - %(levelname)s - %(module)s - [req:%(request_id)s] - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
