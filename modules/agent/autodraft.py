import json
import os
import re
import threading
from typing import Dict, Optional

import requests

try:
    from modules.logger import logger
except Exception:
    import logging
    logger = logging.getLogger("agent_autodraft")


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _extract_json_object(text: str) -> Optional[Dict]:
    raw = (text or "").replace("\ufeff", "").strip()
    if not raw:
        return None

    fenced = re.search(r"```(?:json)?\s*(.*?)```", raw, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        raw = fenced.group(1).strip()

    if raw.lower().startswith("json\n"):
        raw = raw[5:].strip()

    candidates = [raw]

    balanced = _extract_balanced_json_candidate(raw)
    if balanced and balanced not in candidates:
        candidates.append(balanced)

    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        snippet = raw[start : end + 1]
        if snippet not in candidates:
            candidates.append(snippet)

    for candidate in candidates:
        parsed = _try_parse_json_object(candidate)
        if parsed is not None:
            return parsed
    return None


def _extract_balanced_json_candidate(text: str) -> str:
    in_string = False
    escaped = False
    depth = 0
    start = -1
    for idx, ch in enumerate(text or ""):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            if depth == 0:
                start = idx
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    return text[start : idx + 1]
    return ""


def _try_parse_json_object(raw: str) -> Optional[Dict]:
    text = (raw or "").strip()
    if not text:
        return None
    variants = [text]
    normalized_quotes = (
        text.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )
    if normalized_quotes != text:
        variants.append(normalized_quotes)
    no_trailing_commas = re.sub(r",(\\s*[}\]])", r"\1", normalized_quotes)
    if no_trailing_commas not in variants:
        variants.append(no_trailing_commas)
    py_literalish = re.sub(r"\bNone\b", "null", no_trailing_commas)
    py_literalish = re.sub(r"\bTrue\b", "true", py_literalish)
    py_literalish = re.sub(r"\bFalse\b", "false", py_literalish)
    if py_literalish not in variants:
        variants.append(py_literalish)
    decoder = json.JSONDecoder()
    for variant in variants:
        try:
            obj = json.loads(variant)
        except Exception:
            obj = None
        if isinstance(obj, dict):
            return obj
        try:
            decoded, end = decoder.raw_decode(variant)
        except Exception:
            continue
        if isinstance(decoded, dict) and end > 0:
            return decoded
    return None


def _extract_focus_text(text: str, focus_markers: list[str], max_chars: int) -> str:
    raw = str(text or "")
    markers = [str(x or "").strip() for x in (focus_markers or []) if str(x or "").strip()]
    if not raw or not markers:
        return ""
    windows: list[tuple[int, int]] = []
    for marker in markers:
        patterns = [
            rf"^def\s+{re.escape(marker)}\s*\(",
            rf"^async\s+def\s+{re.escape(marker)}\s*\(",
            re.escape(marker),
        ]
        for pattern in patterns:
            match = re.search(pattern, raw, flags=re.MULTILINE)
            if not match:
                continue
            start = max(0, match.start() - 300)
            end = min(len(raw), match.end() + 3500)
            windows.append((start, end))
            break
    if not windows:
        return ""
    windows.sort()
    merged: list[tuple[int, int]] = []
    for start, end in windows:
        if not merged or start > merged[-1][1] + 80:
            merged.append((start, end))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
    parts = []
    used = 0
    for idx, (start, end) in enumerate(merged):
        chunk = raw[start:end].strip()
        if not chunk:
            continue
        prefix = "" if idx == 0 else "\n\n# ... NEXT FOCUS WINDOW ...\n\n"
        addition = prefix + chunk
        if used + len(addition) > max_chars:
            remaining = max_chars - used
            if remaining <= 200:
                break
            addition = addition[:remaining]
        parts.append(addition)
        used += len(addition)
        if used >= max_chars:
            break
    return "".join(parts).strip()


def _read_task_file_text(file_path: str, max_chars: int = 12000, focus_markers: Optional[list[str]] = None) -> Dict:
    root = _assistant_root()
    rel = (file_path or "").strip()
    abs_path = os.path.abspath(os.path.join(root, rel))

    if os.path.commonpath([abs_path, root]) != root:
        return {"ok": False, "error": "file_path outside workspace"}
    if not os.path.isfile(abs_path):
        return {"ok": False, "error": f"file not found: {rel}"}

    try:
        with open(abs_path, "r", encoding="utf-8") as f:
            text = f.read()
    except Exception as exc:
        logger.error("[agent-autodraft] read task file failed | file=%s error=%s", rel, exc, exc_info=True)
        return {"ok": False, "error": str(exc)}

    focus_text = _extract_focus_text(text, focus_markers or [], max_chars=max(2000, max_chars))
    if focus_text:
        return {"ok": True, "text": focus_text, "truncated": len(focus_text) < len(text), "focused": True}

    if len(text) <= max_chars:
        return {"ok": True, "text": text, "truncated": False, "focused": False}

    half = max_chars // 2
    clipped = text[:half] + "\n\n# ... TRUNCATED ...\n\n" + text[-half:]
    return {"ok": True, "text": clipped, "truncated": True, "focused": False}


def _candidate_ollama_urls(url: str) -> list[str]:
    raw = str(url or "").strip()
    if not raw:
        return []
    base = raw.rstrip("/")
    chat_url = raw
    if "/api/" in raw:
        base = raw.split("/api/", 1)[0].rstrip("/")
        chat_url = raw
    elif "/v1/" in raw:
        base = raw.split("/v1/", 1)[0].rstrip("/")
        chat_url = base + "/api/chat"
    else:
        chat_url = base + "/api/chat"
    targets = [
        {"url": chat_url, "mode": "chat"},
        {"url": base + "/api/generate", "mode": "generate"},
        {"url": base + "/v1/chat/completions", "mode": "openai_chat"},
    ]
    deduped = []
    seen = set()
    for item in targets:
        url_value = str(item.get("url") or "").strip()
        if not url_value or url_value in seen:
            continue
        seen.add(url_value)
        deduped.append(item)
    return deduped


def _load_constitution_rules() -> str:
    try:
        c_path = os.path.join(_assistant_root(), "CONSTITUTION.md")
        if os.path.isfile(c_path):
            with open(c_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    return f"PHOENIX CONSTITUTION & SAFETY RULES:\n{content[:1500]}\n\n"
    except Exception:
        pass
    return ""


def _build_autodraft_prompt(
    goal: str,
    file_path: str,
    file_text: str,
    knowledge_context: str = "",
    strict_find: bool = False,
    error_feedback: Optional[Dict] = None,
) -> str:
    constitution_block = _load_constitution_rules()
    context_block = ""
    if (knowledge_context or "").strip():
        context_block = f"{knowledge_context.strip()}\n\n"
    strict_block = ""
    if strict_find:
        strict_block = (
            "STRICT FIND MODE:\n"
            "- find_text MUSS ein exakter, zusammenhaengender Originalauszug aus INHALT sein.\n"
            "- Keine Umformulierung in find_text.\n"
            "- Bevorzuge 3-20 Zeilen als stabilen Block.\n"
            "- Wenn unsicher: waehle einen kleineren, garantiert vorhandenen Block.\n\n"
        )
    feedback_block = ""
    if error_feedback and isinstance(error_feedback, dict):
        err_msg = (
            error_feedback.get("error")
            or error_feedback.get("stderr")
            or error_feedback.get("stdout")
            or "Unbekannter Fehler / Abweichung"
        )
        prev_find = error_feedback.get("previous_find") or ""
        prev_replace = error_feedback.get("previous_replace") or ""
        feedback_block = (
            "====================================================\n"
            "ACHTUNG - VORHERIGER VERSUCH SCHLUG FEHL (AUTO-FIX FEEDBACK):\n"
            f"Fehler / Simulations-Output:\n{err_msg}\n"
        )
        if prev_find or prev_replace:
            feedback_block += (
                f"Vorheriger Patch find_text:\n{prev_find}\n"
                f"Vorheriger Patch replace_text:\n{prev_replace}\n"
            )
        feedback_block += (
            "Analysiere den Fehler genau und erstelle einen KORRIGIERTEN Patch, der diesen spezifischen Fehler behebt.\n"
            "====================================================\n\n"
        )

    example_block = (
        "BEISPIELE:\n"
        "- Gueltig: find_text ist ein echter Block aus derselben Funktion, replace_text aendert lokal die Logik.\n"
        "- Ungueltig: find_text ist nur ein halber Ausdruck oder nur eine einzelne Zeichenkette.\n"
        "- Ungueltig: replace_text loescht eine Funktionssignatur oder setzt nur Prompt-/Status-Strings leer.\n"
        "- Ungueltig: ein Self-Improvement-Fix aendert Queue-State oder Status-Strings, obwohl das Ziel Guard/JSON/Ollama-Logik ist.\n\n"
    )
    return (
        "Du bist ein Patch-Generator fuer Python/HTML/CSS/JS Dateien.\n"
        "Antworte ausschliesslich als JSON Objekt mit diesen Feldern:\n"
        "{\n"
        '  "find_text": "...",\n'
        '  "replace_text": "...",\n'
        '  "expected_count": 1,\n'
        '  "note": "..."\n'
        "}\n"
        "Regeln:\n"
        "1) find_text muss exakt im Dateiinhalt vorkommen.\n"
        "2) Kleine, sichere Aenderung. Keine grossen Refactorings.\n"
        "3) expected_count nur Zahl >0 oder null.\n"
        "4) Keine Erklaerung ausser JSON.\n\n"
        "5) Bevorzuge bekannte, bewaehrte Muster aus den bestbewerteten Wissensquellen.\n"
        "6) Bevorzuge Quellen mit validated/trusted und erfolgreichem Sandbox-Signal.\n"
        "7) Wenn LEARNED PATTERNS vorhanden sind, nutze diese bevorzugt als Stil- und Sicherheitsvorlage.\n"
        "8) Nutze keine grossen Umstrukturierungen, wenn das Ziel auch lokal geloest werden kann.\n"
        "9) note soll kurz erklaeren, welche sichere Teil-Aenderung du machst und warum.\n\n"
        "10) Ein Fehler gilt NICHT als geloest, wenn du nur Aktiv-/Enabled-/Status-Flags auf false setzt oder ein Modul deaktivierst.\n"
        "11) Aendere keine _system_active/_ACTIVE/enabled-Flags oder Rueckgabewerte nur, um Warnungen oder Fehler zu unterdruecken.\n\n"
        "12) Reine String-Aenderungen an MODULE_STATUS wie active -> initialized/stopped/disabled sind kein valider Fix.\n"
        "13) Fuer Self-Improvement liefere nur Aenderungen, die echte Logik, Fehlerbehandlung, Verify-Pfade oder Kontextauflösung verbessern.\n\n"
        "14) Wenn ein Funktions- oder Fehlerhinweis im Kontext genannt ist, muss der Patch genau diese Funktion oder einen direkt zugehoerigen Helper treffen.\n"
        "15) Aendere keine Prompt-Texte, wenn das eigentliche Ziel Parser-/Endpoint-/Guard-Logik ist.\n"
        "16) Bevorzuge kleine lokale Patches in existierenden Hilfsfunktionen statt globale Nebenwirkungen.\n\n"
        "Nutze die Abschnitte LEARNED PATTERNS und RELEVANT KNOWLEDGE nur falls passend zur Aufgabe.\n"
        "Wenn Wissen und Dateiinhalt konfligieren, hat Dateiinhalt Prioritaet.\n"
        "Wenn RELEVANT KNOWLEDGE Sandbox-Fehler oder schwaches Vertrauen andeutet, nimm diese Quelle nur als Nebenhinweis.\n\n"
        f"{feedback_block}"
        f"{strict_block}"
        f"{example_block}"
        f"{context_block}"
        f"GOAL:\n{goal}\n\n"
        f"DATEI:\n{file_path}\n\n"
        f"INHALT:\n{file_text}\n"
    )


def _build_find_only_prompt(
    goal: str,
    file_path: str,
    file_text: str,
    knowledge_context: str = "",
    strict_find: bool = False,
) -> str:
    context_block = ""
    if (knowledge_context or "").strip():
        context_block = f"{knowledge_context.strip()}\n\n"
    strict_block = ""
    if strict_find:
        strict_block = (
            "STRICT FIND MODE:\n"
            "- find_text MUSS exakt im INHALT vorkommen.\n"
            "- Waehle einen stabilen zusammenhaengenden Block aus 3-20 Zeilen.\n"
            "- Keine Umformulierung, keine Platzhalter.\n\n"
        )
    return (
        "Du bist ein Patch-Lokalisierer.\n"
        "Antworte ausschliesslich als JSON Objekt mit diesen Feldern:\n"
        "{\n"
        '  "find_text": "...",\n'
        '  "expected_count": 1,\n'
        '  "note": "..."\n'
        "}\n"
        "Regeln:\n"
        "1) find_text muss exakt im Dateiinhalt vorkommen.\n"
        "2) Waehle den kleinsten stabilen Block, der die beabsichtigte Aenderung wirklich traegt.\n"
        "3) expected_count nur Zahl >0 oder null.\n"
        "4) Keine Erklaerung ausser JSON.\n"
        "5) Fuer Self-Improvement muss der Block die genannte Root-Cause-Funktion oder einen direkten Helper treffen.\n\n"
        f"{strict_block}"
        f"{context_block}"
        f"GOAL:\n{goal}\n\n"
        f"DATEI:\n{file_path}\n\n"
        f"INHALT:\n{file_text}\n"
    )


def _build_replace_only_prompt(
    goal: str,
    file_path: str,
    file_text: str,
    find_text: str,
    knowledge_context: str = "",
) -> str:
    context_block = ""
    if (knowledge_context or "").strip():
        context_block = f"{knowledge_context.strip()}\n\n"
    return (
        "Du bist ein Patch-Generator.\n"
        "Antworte ausschliesslich als JSON Objekt mit diesen Feldern:\n"
        "{\n"
        '  "replace_text": "...",\n'
        '  "note": "..."\n'
        "}\n"
        "Regeln:\n"
        "1) replace_text ersetzt GENAU den angegebenen ORIGINALBLOCK.\n"
        "2) Gleiche Einrueckung und Struktur beibehalten.\n"
        "3) Kleine, lokale, sichere Aenderung. Keine grossen Refactorings.\n"
        "4) Keine leeren Strings, keine halben Ausdruecke, keine kaputten Signaturen.\n"
        "5) Keine Erklaerung ausser JSON.\n\n"
        f"{context_block}"
        f"GOAL:\n{goal}\n\n"
        f"DATEI:\n{file_path}\n\n"
        f"ORIGINALBLOCK:\n{find_text}\n\n"
        f"DATEI-INHALT ZUR ORIENTIERUNG:\n{file_text}\n"
    )


def _request_model_json_direct(
    *,
    model: str,
    ollama_url: str,
    system_text: str,
    user_text: str,
    timeout_s: int,
    file_path: str,
) -> Dict:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_text},
            {"role": "user", "content": user_text},
        ],
        "stream": False,
        "format": "json",
    }
    generate_payload = {
        "model": model,
        "system": system_text,
        "prompt": user_text,
        "stream": False,
        "format": "json",
    }

    # Attempt native GGUF engine generation first if available
    try:
        from modules.llm.provider_manager import get_active_provider_info
        from modules.llm.native_engine import generate_stream
        info = get_active_provider_info()
        if info.get("effective_provider") == "native" or info.get("native", {}).get("is_model_loaded"):
            full_prompt = f"<|im_start|>system\n{system_text}<|im_end|>\n<|im_start|>user\n{user_text}<|im_end|>\n<|im_start|>assistant\n"
            raw_text = "".join(list(generate_stream(full_prompt)))
            obj = _extract_json_object(raw_text)
            if obj:
                return {"ok": True, "obj": obj, "raw": raw_text, "response_mode": "native"}
    except Exception as _native_exc:
        logger.debug("[agent-autodraft] Native engine fallback: %s", _native_exc)

    data = None
    last_exc = None
    response_mode = "chat"
    for target in _candidate_ollama_urls(ollama_url):
        target_url = str(target.get("url") or "").strip()
        mode = str(target.get("mode") or "").strip()
        is_generate = mode == "generate"
        base_payload = generate_payload if is_generate else payload
        if mode == "openai_chat":
            base_payload = {
                "model": model,
                "messages": payload.get("messages") or [],
                "stream": False,
                "response_format": {"type": "json_object"},
            }
        for attempt_payload in (base_payload, {k: v for k, v in base_payload.items() if k != "format"}):
            try:
                r = requests.post(target_url, json=attempt_payload, timeout=timeout_s)
                r.raise_for_status()
                data = r.json()
                response_mode = mode or ("generate" if is_generate else "chat")
                break
            except Exception as exc:
                last_exc = exc
                if "format" not in attempt_payload:
                    break
        if data is not None:
            break
    if data is None:
        logger.error(
            "[agent-autodraft] ollama request failed | model=%s file=%s error=%s",
            model,
            file_path,
            last_exc,
            exc_info=True,
        )
        return {"ok": False, "error": f"ollama request failed: {last_exc}"}

    if response_mode == "generate":
        content = str(data.get("response") or "")
    elif response_mode == "openai_chat":
        choice = ((data.get("choices") or [None])[0]) or {}
        message = choice.get("message") if isinstance(choice, dict) else {}
        content = str((message or {}).get("content") or "")
    else:
        content = ((data.get("message") or {}).get("content")) or ""
    obj = _extract_json_object(content)
    if not obj:
        logger.warning("[agent-autodraft] invalid JSON output | model=%s file=%s", model, file_path)
        return {"ok": False, "error": "model output is not valid JSON", "raw": content}
    return {"ok": True, "obj": obj, "raw": content, "response_mode": response_mode}


def _request_model_json(
    *,
    model: str,
    ollama_url: str,
    system_text: str,
    user_text: str,
    timeout_s: int,
    file_path: str,
) -> Dict:
    result_box: dict[str, Dict] = {}

    def _worker() -> None:
        result_box["result"] = _request_model_json_direct(
            model=model,
            ollama_url=ollama_url,
            system_text=system_text,
            user_text=user_text,
            timeout_s=timeout_s,
            file_path=file_path,
        )

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join(timeout=max(1, int(timeout_s)) + 2)
    if thread.is_alive():
        logger.warning(
            "[agent-autodraft] wall clock timeout reached | model=%s file=%s timeout=%ss",
            model,
            file_path,
            timeout_s,
        )
        return {"ok": False, "error": f"ollama wall clock timeout after {timeout_s}s"}
    return result_box.get("result") or {"ok": False, "error": "ollama request produced no result"}


def _normalize_expected_count(expected: object, *, model: str, file_path: str, raw: str) -> Dict:
    value = expected
    if value is not None:
        try:
            value = int(value)
        except Exception:
            logger.warning("[agent-autodraft] invalid expected_count in model output | model=%s file=%s", model, file_path)
            return {"ok": False, "error": "expected_count must be integer or null", "raw": raw}
        if value <= 0:
            value = None
    return {"ok": True, "expected_count": value}


def _preflight_find_block(*, find_text: object, expected: object, file_text: str, model: str, file_path: str, raw: str) -> Dict:
    if not isinstance(find_text, str) or not find_text.strip():
        logger.warning("[agent-autodraft] missing find_text in model output | model=%s file=%s", model, file_path)
        return {"ok": False, "error": "model JSON missing find_text", "raw": raw}
    expected_res = _normalize_expected_count(expected, model=model, file_path=file_path, raw=raw)
    if not expected_res.get("ok"):
        return expected_res
    normalized_expected = expected_res.get("expected_count")
    exact_matches = file_text.count(find_text)
    if exact_matches <= 0:
        logger.warning("[agent-autodraft] find_text not found in file | model=%s file=%s", model, file_path)
        return {"ok": False, "error": "model JSON find_text not found in file", "raw": raw}
    if normalized_expected is not None and exact_matches != normalized_expected:
        logger.warning(
            "[agent-autodraft] expected_count mismatch | model=%s file=%s expected=%s found=%s",
            model,
            file_path,
            normalized_expected,
            exact_matches,
        )
        return {"ok": False, "error": f"model JSON expected_count mismatch: found {exact_matches}", "raw": raw}
    return {"ok": True, "find_text": find_text, "expected_count": normalized_expected}


def _two_stage_autodraft(
    *,
    goal: str,
    file_path: str,
    file_text: str,
    model: str,
    ollama_url: str,
    knowledge_context: str,
    strict_find: bool,
    timeout_s: int,
) -> Dict:
    locate_prompt = _build_find_only_prompt(
        goal=goal,
        file_path=file_path,
        file_text=file_text,
        knowledge_context=knowledge_context,
        strict_find=strict_find,
    )
    locate_res = _request_model_json(
        model=model,
        ollama_url=ollama_url,
        system_text="Du lokalisierst exakte Originalbloecke fuer kleine sichere Patches als JSON.",
        user_text=locate_prompt,
        timeout_s=timeout_s,
        file_path=file_path,
    )
    if not locate_res.get("ok"):
        return {
            "ok": False,
            "error": locate_res.get("error"),
            "raw": locate_res.get("raw"),
            "strategy": "two_stage_find",
        }
    locate_obj = locate_res.get("obj") or {}
    find_preflight = _preflight_find_block(
        find_text=locate_obj.get("find_text"),
        expected=locate_obj.get("expected_count"),
        file_text=file_text,
        model=model,
        file_path=file_path,
        raw=str(locate_res.get("raw") or ""),
    )
    if not find_preflight.get("ok"):
        out = dict(find_preflight)
        out["strategy"] = "two_stage_find"
        return out

    replace_prompt = _build_replace_only_prompt(
        goal=goal,
        file_path=file_path,
        file_text=file_text,
        find_text=str(find_preflight.get("find_text") or ""),
        knowledge_context=knowledge_context,
    )
    replace_res = _request_model_json(
        model=model,
        ollama_url=ollama_url,
        system_text="Du erzeugst nur den neuen Ersatzblock fuer einen gegebenen Originalblock als JSON.",
        user_text=replace_prompt,
        timeout_s=timeout_s,
        file_path=file_path,
    )
    if not replace_res.get("ok"):
        return {
            "ok": False,
            "error": replace_res.get("error"),
            "raw": replace_res.get("raw"),
            "strategy": "two_stage_replace",
            "find_text": find_preflight.get("find_text"),
            "expected_count": find_preflight.get("expected_count"),
        }
    replace_obj = replace_res.get("obj") or {}
    replace_text = replace_obj.get("replace_text")
    if not isinstance(replace_text, str):
        logger.warning("[agent-autodraft] missing replace_text in second stage | model=%s file=%s", model, file_path)
        return {
            "ok": False,
            "error": "model JSON missing replace_text",
            "raw": replace_res.get("raw"),
            "strategy": "two_stage_replace",
            "find_text": find_preflight.get("find_text"),
            "expected_count": find_preflight.get("expected_count"),
        }
    return {
        "ok": True,
        "find_text": str(find_preflight.get("find_text") or ""),
        "replace_text": replace_text,
        "expected_count": find_preflight.get("expected_count"),
        "note": str(replace_obj.get("note") or locate_obj.get("note") or ""),
        "raw": str(replace_res.get("raw") or ""),
        "strategy": "two_stage",
    }


def ollama_autodraft(
    *,
    goal: str,
    file_path: str,
    model: str,
    ollama_url: str,
    knowledge_context: str = "",
    strict_find: bool = False,
    timeout_s: int = 300,
    prefer_two_stage: bool = False,
    focus_markers: Optional[list[str]] = None,
    max_file_chars: int = 12000,
    error_feedback: Optional[Dict] = None,
) -> Dict:
    read_res = _read_task_file_text(
        file_path=file_path,
        max_chars=max(1200, int(max_file_chars or 12000)),
        focus_markers=focus_markers,
    )
    if not read_res.get("ok"):
        return read_res

    file_text = str(read_res.get("text") or "")
    if prefer_two_stage:
        staged = _two_stage_autodraft(
            goal=goal,
            file_path=file_path,
            file_text=file_text,
            model=model,
            ollama_url=ollama_url,
            knowledge_context=knowledge_context,
            strict_find=strict_find,
            timeout_s=timeout_s,
        )
        if staged.get("ok"):
            staged["truncated_file"] = bool(read_res.get("truncated"))
            return staged
        if "ollama request failed:" in str(staged.get("error") or "").lower():
            return staged
        staged["truncated_file"] = bool(read_res.get("truncated"))
        return staged

    prompt = _build_autodraft_prompt(
        goal=goal,
        file_path=file_path,
        file_text=file_text,
        knowledge_context=knowledge_context,
        strict_find=strict_find,
        error_feedback=error_feedback,
    )
    full_res = _request_model_json(
        model=model,
        ollama_url=ollama_url,
        system_text="Du erzeugst sichere, kleine Code-Patches als JSON.",
        user_text=prompt,
        timeout_s=timeout_s,
        file_path=file_path,
    )
    if not full_res.get("ok"):
        if "ollama request failed:" in str(full_res.get("error") or "").lower():
            return full_res
        fallback_res = _two_stage_autodraft(
            goal=goal,
            file_path=file_path,
            file_text=file_text,
            model=model,
            ollama_url=ollama_url,
            knowledge_context=knowledge_context,
            strict_find=strict_find,
            timeout_s=timeout_s,
        )
        if fallback_res.get("ok"):
            fallback_res["truncated_file"] = bool(read_res.get("truncated"))
            return fallback_res
        return fallback_res

    obj = full_res.get("obj") or {}
    raw = str(full_res.get("raw") or "")
    find_preflight = _preflight_find_block(
        find_text=obj.get("find_text"),
        expected=obj.get("expected_count"),
        file_text=file_text,
        model=model,
        file_path=file_path,
        raw=raw,
    )
    replace_text = obj.get("replace_text")
    note = obj.get("note") or ""

    if find_preflight.get("ok") and isinstance(replace_text, str) and replace_text.strip():
        return {
            "ok": True,
            "find_text": str(find_preflight.get("find_text") or ""),
            "replace_text": replace_text,
            "expected_count": find_preflight.get("expected_count"),
            "note": str(note),
            "truncated_file": bool(read_res.get("truncated")),
            "raw": raw,
            "strategy": "single_stage",
        }

    fallback_res = _two_stage_autodraft(
        goal=goal,
        file_path=file_path,
        file_text=file_text,
        model=model,
        ollama_url=ollama_url,
        knowledge_context=knowledge_context,
        strict_find=strict_find,
        timeout_s=timeout_s,
    )
    if fallback_res.get("ok"):
        fallback_res["truncated_file"] = bool(read_res.get("truncated"))
        fallback_res["fallback_from"] = (
            find_preflight.get("error")
            if not find_preflight.get("ok")
            else "missing or empty replace_text in single-stage draft"
        )
        return fallback_res

    if not find_preflight.get("ok"):
        return fallback_res
    if not isinstance(replace_text, str):
        logger.warning("[agent-autodraft] missing replace_text in model output | model=%s file=%s", model, file_path)
        return {"ok": False, "error": "model JSON missing replace_text", "raw": raw}
    logger.warning("[agent-autodraft] empty replace_text after fallback | model=%s file=%s", model, file_path)
    return {"ok": False, "error": "model JSON replace_text empty after two-stage fallback", "raw": raw}
