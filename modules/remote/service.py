from __future__ import annotations

import json
import os
import ipaddress
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from typing import Any, Dict, List

from modules.logger import logger

_LOCK = threading.Lock()
_ACTIVE = True

_BASE_DIR = os.path.join("data", "remote")
_PROFILES_FILE = os.path.join(_BASE_DIR, "profiles.json")
_ALLOWLIST_FILE = os.path.join(_BASE_DIR, "allowlist.json")
_AUDIT_FILE = os.path.join(_BASE_DIR, "audit.log.jsonl")

_DENY_PATTERNS = [
    r"[;&|`]",
    r"\$\(",
    r"\b(rm|mkfs|shutdown|reboot|poweroff)\b",
]


def is_active() -> bool:
    return bool(_ACTIVE)


def set_active(state: bool = True) -> None:
    global _ACTIVE
    _ACTIVE = bool(state)


def _ensure_storage() -> None:
    os.makedirs(_BASE_DIR, exist_ok=True)
    if not os.path.exists(_PROFILES_FILE):
        with open(_PROFILES_FILE, "w", encoding="utf-8") as f:
            json.dump({"profiles": []}, f, ensure_ascii=False, indent=2)
    if not os.path.exists(_ALLOWLIST_FILE):
        with open(_ALLOWLIST_FILE, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "enabled": False,
                    "entries": ["localhost", "127.0.0.1", "::1"],
                    "updated_at": time.time(),
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
    if not os.path.exists(_AUDIT_FILE):
        with open(_AUDIT_FILE, "a", encoding="utf-8"):
            pass


def _load_profiles() -> List[Dict[str, Any]]:
    _ensure_storage()
    with _LOCK:
        try:
            with open(_PROFILES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return []
    items = data.get("profiles") if isinstance(data, dict) else []
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        if isinstance(it, dict):
            out.append(it)
    return out


def _save_profiles(items: List[Dict[str, Any]]) -> None:
    _ensure_storage()
    payload = {"profiles": items}
    with _LOCK:
        with open(_PROFILES_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)


def _load_allowlist() -> Dict[str, Any]:
    _ensure_storage()
    with _LOCK:
        try:
            with open(_ALLOWLIST_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
    enabled = bool(data.get("enabled", False))
    entries_raw = data.get("entries", [])
    entries: List[str] = []
    if isinstance(entries_raw, list):
        for it in entries_raw:
            txt = str(it or "").strip()
            if txt:
                entries.append(txt)
    return {
        "enabled": enabled,
        "entries": entries,
        "updated_at": float(data.get("updated_at") or 0.0),
    }


def _save_allowlist(enabled: bool, entries: List[str]) -> Dict[str, Any]:
    _ensure_storage()
    cleaned: List[str] = []
    seen = set()
    for raw in entries:
        v = str(raw or "").strip()
        if not v:
            continue
        key = v.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(v)
    payload = {
        "enabled": bool(enabled),
        "entries": cleaned,
        "updated_at": time.time(),
    }
    with _LOCK:
        with open(_ALLOWLIST_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    return payload


def _append_audit(event: Dict[str, Any]) -> None:
    _ensure_storage()
    row = dict(event)
    row["ts"] = time.time()
    with _LOCK:
        with open(_AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _host_allowed(host: str, allow: Dict[str, Any]) -> bool:
    if not bool(allow.get("enabled", False)):
        return True
    target = (host or "").strip()
    if not target:
        return False
    entries = [str(e or "").strip() for e in (allow.get("entries") or []) if str(e or "").strip()]
    if not entries:
        return False
    lower_target = target.lower()
    try:
        target_ip = ipaddress.ip_address(target)
    except ValueError:
        target_ip = None

    resolved_ips: List[ipaddress._BaseAddress] = []
    if target_ip is None:
        try:
            for info in socket.getaddrinfo(target, None):
                ip_txt = str(info[4][0])
                try:
                    resolved_ips.append(ipaddress.ip_address(ip_txt))
                except ValueError:
                    continue
        except Exception:
            resolved_ips = []

    for raw in entries:
        entry = raw.strip()
        if not entry:
            continue
        low = entry.lower()
        if low == lower_target:
            return True
        try:
            if "/" in entry:
                net = ipaddress.ip_network(entry, strict=False)
                if target_ip and target_ip in net:
                    return True
                for ip in resolved_ips:
                    if ip in net:
                        return True
                continue
            ent_ip = ipaddress.ip_address(entry)
            if target_ip and target_ip == ent_ip:
                return True
            for ip in resolved_ips:
                if ip == ent_ip:
                    return True
        except ValueError:
            # Hostname wildcard support: *.example.com
            if low.startswith("*."):
                suffix = low[1:]
                if lower_target.endswith(suffix):
                    return True
    return False


def _validate_remote_command(command: str) -> str | None:
    cmd = (command or "").strip()
    if not cmd:
        return "command is required"
    if len(cmd) > 400:
        return "command is too long (max 400 chars)"
    for pattern in _DENY_PATTERNS:
        if re.search(pattern, cmd, flags=re.IGNORECASE):
            return f"command blocked by policy ({pattern})"
    return None


def _normalize_type(value: str) -> str:
    v = (value or "").strip().lower()
    if v in {"ssh", "rdp"}:
        return v
    return ""


def list_profiles() -> Dict[str, Any]:
    items = _load_profiles()
    return {"ok": True, "items": items, "count": len(items)}


def get_allowlist() -> Dict[str, Any]:
    data = _load_allowlist()
    return {"ok": True, **data}


def set_allowlist(*, enabled: bool | None = None, entries: List[str] | None = None) -> Dict[str, Any]:
    current = _load_allowlist()
    new_enabled = current["enabled"] if enabled is None else bool(enabled)
    new_entries = current["entries"] if entries is None else list(entries)
    saved = _save_allowlist(new_enabled, new_entries)
    logger.info(
        "[remote] allowlist updated | enabled=%s entries=%s",
        saved["enabled"],
        len(saved["entries"]),
    )
    return {"ok": True, **saved}


def list_audit(*, limit: int = 100) -> Dict[str, Any]:
    _ensure_storage()
    lim = max(1, min(int(limit or 100), 2000))
    rows: List[Dict[str, Any]] = []
    with _LOCK:
        try:
            with open(_AUDIT_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except Exception:
            lines = []
    for ln in lines[-lim:]:
        txt = ln.strip()
        if not txt:
            continue
        try:
            rows.append(json.loads(txt))
        except Exception:
            continue
    rows.reverse()
    return {"ok": True, "items": rows, "count": len(rows)}


def upsert_profile(
    *,
    profile_type: str,
    name: str,
    host: str,
    port: int | None = None,
    username: str | None = None,
    key_path: str | None = None,
    tags: List[str] | None = None,
    profile_id: str | None = None,
) -> Dict[str, Any]:
    ptype = _normalize_type(profile_type)
    if not ptype:
        return {"ok": False, "error": "profile_type must be ssh or rdp"}
    nm = (name or "").strip()
    h = (host or "").strip()
    if not nm:
        return {"ok": False, "error": "name is required"}
    if not h:
        return {"ok": False, "error": "host is required"}

    if port is None:
        p = 22 if ptype == "ssh" else 3389
    else:
        try:
            p = int(port)
        except Exception:
            return {"ok": False, "error": "port must be an integer"}
        if p <= 0 or p > 65535:
            return {"ok": False, "error": "port must be between 1 and 65535"}

    item = {
        "id": (profile_id or str(uuid.uuid4())).strip(),
        "type": ptype,
        "name": nm,
        "host": h,
        "port": p,
        "username": (username or "").strip(),
        "key_path": (key_path or "").strip(),
        "tags": [str(t).strip() for t in (tags or []) if str(t).strip()],
        "updated_at": time.time(),
    }

    items = _load_profiles()
    replaced = False
    for i, old in enumerate(items):
        if str(old.get("id") or "") == item["id"]:
            item["created_at"] = old.get("created_at") or time.time()
            items[i] = item
            replaced = True
            break
    if not replaced:
        item["created_at"] = time.time()
        items.append(item)
    _save_profiles(items)
    return {"ok": True, "item": item, "replaced": replaced}


def delete_profile(profile_id: str) -> Dict[str, Any]:
    pid = (profile_id or "").strip()
    if not pid:
        return {"ok": False, "error": "profile_id is required"}
    items = _load_profiles()
    kept = [it for it in items if str(it.get("id") or "") != pid]
    removed = len(items) - len(kept)
    _save_profiles(kept)
    return {"ok": True, "removed": removed}


def tools_status() -> Dict[str, Any]:
    ssh_bin = shutil.which("ssh")
    if os.name == "nt":
        rdp_bin = shutil.which("mstsc")
    else:
        rdp_bin = shutil.which("xfreerdp") or shutil.which("rdesktop")
    return {
        "ok": True,
        "ssh": {"ok": bool(ssh_bin), "path": ssh_bin},
        "rdp": {"ok": bool(rdp_bin), "path": rdp_bin},
        "platform": "windows" if os.name == "nt" else "posix",
    }


def ssh_test(
    *,
    host: str,
    port: int = 22,
    timeout_s: int = 5,
    username: str | None = None,
    key_path: str | None = None,
) -> Dict[str, Any]:
    h = (host or "").strip()
    if not h:
        return {"ok": False, "error": "host is required"}
    try:
        p = int(port)
    except Exception:
        return {"ok": False, "error": "port must be an integer"}
    p = max(1, min(p, 65535))
    to = max(1, min(int(timeout_s or 5), 30))

    start = time.perf_counter()
    banner = ""
    tcp_ok = False
    try:
        with socket.create_connection((h, p), timeout=to) as s:
            tcp_ok = True
            s.settimeout(1.5)
            try:
                raw = s.recv(256)
                banner = (raw or b"").decode("utf-8", errors="replace").strip()[:200]
            except Exception:
                banner = ""
    except Exception as exc:
        return {
            "ok": False,
            "host": h,
            "port": p,
            "tcp_ok": False,
            "error": str(exc),
            "duration_ms": int((time.perf_counter() - start) * 1000),
        }

    # Optional ssh binary probe for quick auth-less handshake semantics
    ssh_bin = shutil.which("ssh")
    cmd_probe = None
    cmd_probe_ok = None
    cmd_probe_error = ""
    if ssh_bin:
        target = f"{(username or '').strip()+'@' if (username or '').strip() else ''}{h}"
        cmd = [
            ssh_bin,
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            f"ConnectTimeout={to}",
            "-p",
            str(p),
        ]
        if (key_path or "").strip():
            cmd.extend(["-i", (key_path or "").strip()])
        cmd.extend([target, "exit"])
        cmd_probe = cmd
        try:
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=to + 2, check=False)
            # For connectivity, returncode 0 or 255 can both mean remote reachable (255 often auth denied).
            cmd_probe_ok = cp.returncode in {0, 255}
            if cp.returncode not in {0, 255}:
                cmd_probe_error = ((cp.stderr or "") + "\n" + (cp.stdout or "")).strip()[:260]
        except Exception as exc:
            cmd_probe_ok = False
            cmd_probe_error = str(exc)

    result = {
        "ok": True,
        "host": h,
        "port": p,
        "tcp_ok": tcp_ok,
        "banner": banner,
        "ssh_bin_found": bool(ssh_bin),
        "ssh_probe_ok": cmd_probe_ok,
        "ssh_probe_error": cmd_probe_error,
        "duration_ms": int((time.perf_counter() - start) * 1000),
    }
    logger.info(
        "[remote] ssh test | host=%s port=%s tcp_ok=%s ssh_probe_ok=%s",
        h,
        p,
        tcp_ok,
        cmd_probe_ok,
    )
    if cmd_probe:
        result["ssh_probe_cmd"] = cmd_probe
    return result


def ssh_exec(
    *,
    host: str,
    command: str,
    port: int = 22,
    timeout_s: int = 12,
    username: str | None = None,
    key_path: str | None = None,
    actor: str = "ui",
) -> Dict[str, Any]:
    h = (host or "").strip()
    if not h:
        return {"ok": False, "error": "host is required"}
    try:
        p = int(port)
    except Exception:
        return {"ok": False, "error": "port must be an integer"}
    p = max(1, min(p, 65535))
    to = max(2, min(int(timeout_s or 12), 120))
    user = (username or "").strip()
    key = (key_path or "").strip()
    cmd_txt = (command or "").strip()

    policy_error = _validate_remote_command(cmd_txt)
    if policy_error:
        _append_audit(
            {
                "kind": "ssh_exec",
                "actor": actor,
                "host": h,
                "port": p,
                "ok": False,
                "error": policy_error,
            }
        )
        return {"ok": False, "error": policy_error}

    allow = _load_allowlist()
    if not _host_allowed(h, allow):
        msg = "host not allowed by remote allowlist"
        _append_audit(
            {
                "kind": "ssh_exec",
                "actor": actor,
                "host": h,
                "port": p,
                "ok": False,
                "error": msg,
                "allowlist_enabled": allow.get("enabled"),
            }
        )
        return {"ok": False, "error": msg, "allowlist_enabled": allow.get("enabled", False)}

    ssh_bin = shutil.which("ssh")
    if not ssh_bin:
        return {"ok": False, "error": "ssh binary not found in PATH"}

    target = f"{user + '@' if user else ''}{h}"
    cmd = [
        ssh_bin,
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        f"ConnectTimeout={min(to, 30)}",
        "-p",
        str(p),
    ]
    if key:
        cmd.extend(["-i", key])
    cmd.extend([target, cmd_txt])

    start = time.perf_counter()
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=to, check=False)
        duration_ms = int((time.perf_counter() - start) * 1000)
        out = (cp.stdout or "")[:8000]
        err = (cp.stderr or "")[:4000]
        ok = cp.returncode == 0
        result = {
            "ok": ok,
            "host": h,
            "port": p,
            "returncode": cp.returncode,
            "stdout": out,
            "stderr": err,
            "duration_ms": duration_ms,
        }
        _append_audit(
            {
                "kind": "ssh_exec",
                "actor": actor,
                "host": h,
                "port": p,
                "ok": ok,
                "returncode": cp.returncode,
                "duration_ms": duration_ms,
                "command": cmd_txt,
            }
        )
        logger.info(
            "[remote] ssh exec | host=%s port=%s rc=%s duration_ms=%s",
            h,
            p,
            cp.returncode,
            duration_ms,
        )
        return result
    except subprocess.TimeoutExpired:
        duration_ms = int((time.perf_counter() - start) * 1000)
        msg = f"ssh command timed out after {to}s"
        _append_audit(
            {
                "kind": "ssh_exec",
                "actor": actor,
                "host": h,
                "port": p,
                "ok": False,
                "error": msg,
                "command": cmd_txt,
                "duration_ms": duration_ms,
            }
        )
        return {"ok": False, "error": msg, "duration_ms": duration_ms}
    except Exception as exc:
        _append_audit(
            {
                "kind": "ssh_exec",
                "actor": actor,
                "host": h,
                "port": p,
                "ok": False,
                "error": str(exc),
                "command": cmd_txt,
            }
        )
        return {"ok": False, "error": str(exc)}


def rdp_launch(*, host: str, port: int = 3389, username: str | None = None) -> Dict[str, Any]:
    h = (host or "").strip()
    if not h:
        return {"ok": False, "error": "host is required"}
    try:
        p = int(port)
    except Exception:
        return {"ok": False, "error": "port must be an integer"}
    p = max(1, min(p, 65535))
    user = (username or "").strip()

    if os.name == "nt":
        bin_path = shutil.which("mstsc")
        if not bin_path:
            return {"ok": False, "error": "mstsc not found in PATH"}
        target = f"{h}:{p}" if p != 3389 else h
        cmd = [bin_path, f"/v:{target}"]
    else:
        bin_path = shutil.which("xfreerdp") or shutil.which("rdesktop")
        if not bin_path:
            return {"ok": False, "error": "xfreerdp/rdesktop not found in PATH"}
        if os.path.basename(bin_path).lower().startswith("xfreerdp"):
            cmd = [bin_path, f"/v:{h}:{p}"]
            if user:
                cmd.append(f"/u:{user}")
        else:
            cmd = [bin_path, f"{h}:{p}"]

    try:
        subprocess.Popen(cmd)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    logger.info("[remote] rdp launch | host=%s port=%s user=%s", h, p, user or "-")
    return {"ok": True, "launched": True, "cmd": cmd}


def _run_powershell(script: str, timeout_s: int = 25) -> Dict[str, Any]:
    try:
        cp = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            timeout=max(5, min(int(timeout_s), 120)),
            check=False,
        )
        return {
            "ok": cp.returncode == 0,
            "returncode": cp.returncode,
            "stdout": (cp.stdout or "").strip(),
            "stderr": (cp.stderr or "").strip(),
        }
    except Exception as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": str(exc)}


def local_ssh_status() -> Dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "error": "local ssh setup is only available on Windows"}

    service_info = _run_powershell(
        "$svc = Get-Service -Name sshd -ErrorAction SilentlyContinue; "
        "if ($null -eq $svc) { '{\"exists\":false}' } "
        "else { "
        "$obj = [PSCustomObject]@{exists=$true; status=$svc.Status.ToString(); start_type=$svc.StartType.ToString()}; "
        "$obj | ConvertTo-Json -Compress }",
        timeout_s=12,
    )
    fw_info = _run_powershell(
        "$r = Get-NetFirewallRule -Name sshd -ErrorAction SilentlyContinue; "
        "if ($null -eq $r) { '{\"exists\":false}' } "
        "else { "
        "$obj = [PSCustomObject]@{exists=$true; enabled=$r.Enabled.ToString(); direction=$r.Direction.ToString()}; "
        "$obj | ConvertTo-Json -Compress }",
        timeout_s=12,
    )

    service_parsed: Dict[str, Any] = {"exists": False}
    firewall_parsed: Dict[str, Any] = {"exists": False}
    try:
        if service_info.get("stdout"):
            service_parsed = json.loads(service_info["stdout"])
    except Exception:
        service_parsed = {"exists": False}
    try:
        if fw_info.get("stdout"):
            firewall_parsed = json.loads(fw_info["stdout"])
    except Exception:
        firewall_parsed = {"exists": False}

    return {
        "ok": True,
        "platform": "windows",
        "service": service_parsed,
        "firewall": firewall_parsed,
        "notes": {
            "service_check_ok": bool(service_info.get("ok")),
            "firewall_check_ok": bool(fw_info.get("ok")),
        },
    }


def local_ssh_setup(actor: str = "ui") -> Dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "error": "local ssh setup is only available on Windows"}

    steps: List[Dict[str, Any]] = []

    cmd_install = (
        "$cap = Get-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0; "
        "if ($cap.State -ne 'Installed') { "
        "Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0 | Out-Null; "
        "}; Write-Output 'capability_ok'"
    )
    res_install = _run_powershell(cmd_install, timeout_s=120)
    steps.append({"step": "install_capability", **res_install})
    if not res_install.get("ok"):
        err = res_install.get("stderr") or res_install.get("stdout") or "install failed"
        _append_audit({"kind": "local_ssh_setup", "actor": actor, "ok": False, "error": err})
        return {
            "ok": False,
            "error": "OpenSSH Server installation failed (run app as Administrator)",
            "detail": err,
            "steps": steps,
        }

    res_service = _run_powershell(
        "Set-Service -Name sshd -StartupType Automatic; Start-Service sshd; Write-Output 'service_ok'",
        timeout_s=30,
    )
    steps.append({"step": "enable_start_service", **res_service})
    if not res_service.get("ok"):
        err = res_service.get("stderr") or res_service.get("stdout") or "service start failed"
        _append_audit({"kind": "local_ssh_setup", "actor": actor, "ok": False, "error": err})
        return {
            "ok": False,
            "error": "Could not start/enable sshd service (run app as Administrator)",
            "detail": err,
            "steps": steps,
        }

    res_fw = _run_powershell(
        "$r = Get-NetFirewallRule -Name sshd -ErrorAction SilentlyContinue; "
        "if ($null -eq $r) { "
        "New-NetFirewallRule -Name sshd -DisplayName 'OpenSSH Server (sshd)' -Enabled True "
        "-Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null "
        "}; Write-Output 'firewall_ok'",
        timeout_s=30,
    )
    steps.append({"step": "firewall_rule", **res_fw})
    if not res_fw.get("ok"):
        err = res_fw.get("stderr") or res_fw.get("stdout") or "firewall rule failed"
        _append_audit({"kind": "local_ssh_setup", "actor": actor, "ok": False, "error": err})
        return {
            "ok": False,
            "error": "Could not configure firewall rule (run app as Administrator)",
            "detail": err,
            "steps": steps,
        }

    status = local_ssh_status()
    _append_audit({"kind": "local_ssh_setup", "actor": actor, "ok": True})
    logger.info("[remote] local ssh setup done | actor=%s", actor)
    return {"ok": True, "steps": steps, "status": status}
