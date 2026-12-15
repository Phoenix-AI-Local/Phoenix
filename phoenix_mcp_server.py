#!/usr/bin/env python3
"""
Phoenix AI Local MCP Server (Model Context Protocol, JSON-RPC 2.0 over stdio).

Zero external dependencies — runs directly with Phoenix's Python interpreter on
Windows & Linux so any MCP client (Antigravity, Claude Desktop, Cursor, etc.)
can talk directly to Phoenix, inspect its memory/metrics, test sub-agents,
teach new facts/decisions into its Memory Brain, and curate fine-tuning examples.

Environment variables:
    PHOENIX_URL  Base URL of running Phoenix server (default: http://127.0.0.1:5000)
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

PHOENIX_URL = os.environ.get("PHOENIX_URL", "http://127.0.0.1:5000").rstrip("/")
TRAINING_DATASET_PATH = os.path.join(ROOT_DIR, "data", "phoenix_training_dataset.jsonl")

SERVER_INFO = {
    "name": "phoenix-mcp",
    "version": "1.0.0",
}
SUPPORTED_PROTOCOL_VERSION = "2024-11-05"

_STEP_RE = re.compile(r"<!--STEP:(START|DONE|ERROR):([^:]+):(.*?)-->\n?")
_THINK_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL | re.IGNORECASE)


def _http_json(method: str, path: str, body: Optional[Dict[str, Any]] = None, timeout: float = 15.0) -> Dict[str, Any]:
    url = f"{PHOENIX_URL}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {"ok": True}
    except urllib.error.URLError as exc:
        return {"ok": False, "error": f"Phoenix Server nicht erreichbar unter {PHOENIX_URL}: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"HTTP-Fehler ({path}): {exc}"}


def _http_post_text(path: str, body: Dict[str, Any], timeout: float = 300.0) -> Dict[str, Any]:
    url = f"{PHOENIX_URL}{path}"
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "text/plain"},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        return {"ok": True, "raw": raw, "duration_ms": round((time.perf_counter() - t0) * 1000.0, 1)}
    except urllib.error.URLError as exc:
        return {"ok": False, "error": f"Phoenix Server nicht erreichbar unter {PHOENIX_URL}: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Chat-Fehler: {exc}"}


def _parse_phoenix_stream(raw: str) -> Dict[str, Any]:
    steps: List[Dict[str, str]] = []
    for match in _STEP_RE.finditer(raw):
        status, step_id, label = match.groups()
        if status in {"DONE", "ERROR"}:
            steps.append({"status": status, "id": step_id, "label": label.strip()})

    no_steps = _STEP_RE.sub("", raw)
    thoughts = [m.group(1).strip() for m in _THINK_RE.finditer(no_steps) if m.group(1).strip()]
    reply = _THINK_RE.sub("", no_steps).strip()
    return {
        "reply": reply,
        "steps": steps,
        "thinking_blocks": len(thoughts),
        "thinking_preview": ("\n---\n".join(thoughts))[:1000] if thoughts else "",
    }


# ---------------------------------------------------------------------------
# Tool Implementations
# ---------------------------------------------------------------------------

def _tool_phoenix_status(args: Dict[str, Any]) -> Dict[str, Any]:
    limit = max(1, min(int(args.get("metrics_limit") or 10), 50))
    llm = _http_json("GET", "/api/llm/status", timeout=5.0)
    metrics = _http_json("GET", f"/api/metrics/llm_tools?limit={limit}", timeout=5.0)
    return {
        "ok": bool(llm.get("ok")),
        "phoenix_url": PHOENIX_URL,
        "llm_status": llm,
        "metrics": metrics if metrics.get("ok") else {"note": metrics.get("error")},
    }


def _tool_phoenix_chat(args: Dict[str, Any]) -> Dict[str, Any]:
    message = str(args.get("message") or "").strip()
    if not message:
        return {"ok": False, "error": "Parameter 'message' darf nicht leer sein."}
    timeout = max(15.0, min(float(args.get("timeout_seconds") or 300.0), 600.0))
    res = _http_post_text("/chat", {"prompt": message}, timeout=timeout)
    if not res.get("ok"):
        return res
    parsed = _parse_phoenix_stream(res.get("raw") or "")
    return {
        "ok": True,
        "duration_ms": res.get("duration_ms"),
        "reply": parsed["reply"],
        "steps": parsed["steps"],
        "thinking_blocks": parsed["thinking_blocks"],
        "thinking_preview": parsed["thinking_preview"],
    }


def _tool_phoenix_teach_memory(args: Dict[str, Any]) -> Dict[str, Any]:
    namespace = str(args.get("namespace") or "facts").strip().lower()
    if namespace not in {"facts", "decisions", "session", "profile", "prefs"}:
        return {"ok": False, "error": f"Ungültiger Namespace '{namespace}'. Erlaubt: facts, decisions, session, profile, prefs."}
    key = str(args.get("key") or "").strip()
    value = str(args.get("value") or "").strip()
    if not key or not value:
        return {"ok": False, "error": "Parameter 'key' und 'value' sind erforderlich."}

    revalidate_when = str(args.get("revalidate_when") or "").strip()
    tags: Dict[str, Any] = {"taught_by": "mentor_mcp"}
    if revalidate_when:
        tags["revalidate_when"] = revalidate_when

    # Prefer Phoenix's native manage_memory tool so provenance (git_commit, TTL, status) is applied consistently
    try:
        from modules.llm.tool_calling import execute_phoenix_tool

        payload: Dict[str, Any] = {
            "action": "remember",
            "namespace": namespace,
            "key": key,
            "value": value,
        }
        if revalidate_when:
            payload["revalidate_when"] = revalidate_when
        return execute_phoenix_tool("manage_memory", payload, agent_role="mentor_mcp")
    except Exception:
        return _http_json(
            "POST",
            "/api/memory/set",
            body={"namespace": namespace, "key": key, "value": value, "tags": tags, "source": "mentor_mcp"},
            timeout=10.0,
        )


def _tool_phoenix_search_memory(args: Dict[str, Any]) -> Dict[str, Any]:
    query = str(args.get("query") or "").strip()
    namespace = str(args.get("namespace") or "").strip()
    limit = max(1, min(int(args.get("limit") or 20), 100))

    try:
        from modules.llm.tool_calling import execute_phoenix_tool

        action = "search" if query else "list"
        payload: Dict[str, Any] = {"action": action, "limit": limit}
        if query:
            payload["query"] = query
        if namespace:
            payload["namespace"] = namespace
        return execute_phoenix_tool("manage_memory", payload, agent_role="mentor_mcp")
    except Exception:
        qs = urllib.parse.urlencode({"q": query, "namespace": namespace, "limit": limit})
        return _http_json("GET", f"/api/memory/search?{qs}", timeout=10.0)


def _tool_phoenix_run_subagent(args: Dict[str, Any]) -> Dict[str, Any]:
    role = str(args.get("role") or "").strip()
    task = str(args.get("task") or "").strip()
    context_hint = str(args.get("context_hint") or "").strip()
    max_rounds = args.get("max_rounds")
    if not role or not task:
        return {"ok": False, "error": "Parameter 'role' und 'task' sind erforderlich."}
    try:
        from modules.agent.subagent_runner import run_subagent

        return run_subagent(
            role=role,
            task=task,
            context_hint=context_hint,
            max_rounds=int(max_rounds) if max_rounds is not None else None,
        )
    except Exception as exc:
        return {"ok": False, "error": f"Sub-Agent-Ausführung fehlgeschlagen: {exc}"}


def _tool_phoenix_save_training_example(args: Dict[str, Any]) -> Dict[str, Any]:
    user_prompt = str(args.get("user_prompt") or "").strip()
    ideal_assistant_reply = str(args.get("ideal_assistant_reply") or "").strip()
    system_prompt = str(args.get("system_prompt") or "Du bist Phoenix AI, ein persönlicher lokaler KI-Assistent.").strip()
    topic = str(args.get("topic") or "mentor_session").strip()

    if not user_prompt or not ideal_assistant_reply:
        return {"ok": False, "error": "Parameter 'user_prompt' und 'ideal_assistant_reply' sind erforderlich."}

    entry = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
            {"role": "assistant", "content": ideal_assistant_reply},
        ],
        "metadata": {
            "source": "mentor_mcp",
            "topic": topic,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
    }
    os.makedirs(os.path.dirname(TRAINING_DATASET_PATH), exist_ok=True)
    with open(TRAINING_DATASET_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    return {
        "ok": True,
        "saved_to": TRAINING_DATASET_PATH,
        "topic": topic,
    }


TOOLS: List[Dict[str, Any]] = [
    {
        "name": "phoenix_status",
        "description": "Prüft den Live-Status von Phoenix Server (:5000), llama-server (:8088), aktivem Modell, MTP-Stats und Tool-Metriken.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "metrics_limit": {"type": "integer", "description": "Anzahl letzter Runs für Metriken (1-50, Standard 10)."},
            },
        },
    },
    {
        "name": "phoenix_chat",
        "description": "Sendet eine Nachricht direkt an den laufenden Phoenix-Chat (/chat) und gibt die strukturierte Antwort inkl. ausgeführter Tool-Schritte zurück. Ideal zum Testen, Coachen und Anlernen von Phoenix.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Nachricht oder Übungsaufgabe an Phoenix."},
                "timeout_seconds": {"type": "number", "description": "Optionales Timeout in Sekunden (Standard 300)."},
            },
            "required": ["message"],
        },
    },
    {
        "name": "phoenix_teach_memory",
        "description": "Speichert geprüfte Fakten, Regeln oder Architektur-Entscheidungen (inkl. Git-Commit-Provenance) direkt in Phoenix' 3-Tier Memory Brain.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "namespace": {"type": "string", "description": "'facts' (dauerhafte Fakten), 'decisions' (Architektur-Entscheidungen) oder 'session' (temporär)."},
                "key": {"type": "string", "description": "Kurzer eindeutiger Schlüssel (z. B. 'tool_decorator_signature')."},
                "value": {"type": "string", "description": "Der zu merkende Inhalt."},
                "revalidate_when": {"type": "string", "description": "Optional bei 'decisions': Wann die Entscheidung erneut geprüft werden soll."},
            },
            "required": ["key", "value"],
        },
    },
    {
        "name": "phoenix_search_memory",
        "description": "Durchsucht oder listet Phoenix' Langzeitgedächtnis (Memory Brain), um zu prüfen, was Phoenix gelernt hat.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Suchbegriff (leer lassen, um alle Einträge zu listen)."},
                "namespace": {"type": "string", "description": "Optionaler Filter: 'facts', 'decisions', 'session', 'profile', 'prefs'."},
                "limit": {"type": "integer", "description": "Maximale Trefferanzahl (Standard 20)."},
            },
        },
    },
    {
        "name": "phoenix_run_subagent",
        "description": "Startet direkt einen isolierten Phoenix Sub-Agenten ('researcher', 'coder', 'reviewer' oder dynamischen Agenten) mit einer konkreten Aufgabe.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "role": {"type": "string", "description": "Sub-Agent-Rolle: 'researcher', 'coder' oder 'reviewer'."},
                "task": {"type": "string", "description": "Aufgabe für den Sub-Agenten."},
                "context_hint": {"type": "string", "description": "Optionaler Kontext-Hinweis."},
                "max_rounds": {"type": "integer", "description": "Optionales Runden-Limit (1-20)."},
            },
            "required": ["role", "task"],
        },
    },
    {
        "name": "phoenix_save_training_example",
        "description": "Speichert ein kuratiertes Lehr-Beispiel (User-Prompt + ideale Antwort) im ChatML-JSONL-Format in data/phoenix_training_dataset.jsonl für späteres Fine-Tuning.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_prompt": {"type": "string", "description": "Beispiel-Eingabe / Aufgabe."},
                "ideal_assistant_reply": {"type": "string", "description": "Die ideale Ziel-Antwort von Phoenix."},
                "system_prompt": {"type": "string", "description": "Optionaler System-Prompt."},
                "topic": {"type": "string", "description": "Kurzes Thema / Tag (z. B. 'tool_calling', 'coding')."},
            },
            "required": ["user_prompt", "ideal_assistant_reply"],
        },
    },
]

_TOOL_DISPATCH = {
    "phoenix_status": _tool_phoenix_status,
    "phoenix_chat": _tool_phoenix_chat,
    "phoenix_teach_memory": _tool_phoenix_teach_memory,
    "phoenix_search_memory": _tool_phoenix_search_memory,
    "phoenix_run_subagent": _tool_phoenix_run_subagent,
    "phoenix_save_training_example": _tool_phoenix_save_training_example,
}


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 MCP stdio loop
# ---------------------------------------------------------------------------

def _send_response(payload: Dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=False)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _handle_request(req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    req_id = req.get("id")
    method = str(req.get("method") or "")
    params = req.get("params") if isinstance(req.get("params"), dict) else {}

    # Notifications have no id and expect no response
    if method.startswith("notifications/"):
        return None

    if method == "initialize":
        client_proto = str(params.get("protocolVersion") or SUPPORTED_PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_proto,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = str(params.get("name") or "").strip()
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        handler = _TOOL_DISPATCH.get(name)
        if not handler:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": f"Unknown tool: {name}"})}],
                    "isError": True,
                },
            }
        try:
            result = handler(arguments)
            is_err = not bool(result.get("ok", True))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                    "isError": is_err,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)})}],
                    "isError": True,
                },
            }

    if req_id is None:
        return None

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception as exc:
            _send_response(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
            )
            continue

        if isinstance(req, dict):
            resp = _handle_request(req)
            if resp is not None:
                _send_response(resp)


if __name__ == "__main__":
    main()
