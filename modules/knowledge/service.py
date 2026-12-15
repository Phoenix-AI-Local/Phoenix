import os
import json
import sqlite3
from datetime import datetime
from typing import Any, Dict

from modules.logger import logger
from modules.storage.sqlite_store import get_db_path
from modules.websearch.client import search_web

from . import bootstrap
from . import programming_store as store
from . import sandbox_eval


def init_db() -> None:
    store.ensure_schema()


def add_programming_knowledge(
    *,
    topic: str,
    title: str,
    content: str,
    tags: str | None = None,
    source: str = "manual",
    source_url: str | None = None,
    quality: float = 0.5,
    category: str = "external_doc",
    language: str = "python",
    verified_pass: int = 0,
) -> Dict[str, Any]:
    return store.upsert_item(
        topic=topic,
        title=title,
        content=content,
        tags=tags,
        source=source,
        source_url=source_url,
        quality=quality,
        category=category,
        language=language,
        verified_pass=verified_pass,
    )


def list_items(*, category: str | None = None, language: str | None = None, search: str | None = None, limit: int = 50) -> Dict[str, Any]:
    return store.get_items_by_category(category=category, language=language, search=search, limit=limit)


def save_item(
    *,
    title: str,
    content: str,
    category: str = "external_doc",
    language: str = "python",
    topic: str = "programming",
    tags: str | None = None,
    source: str = "manual",
    source_url: str | None = None,
    verified_pass: int = 0,
    trust_score: float = 0.5,
) -> Dict[str, Any]:
    return store.upsert_item(
        topic=topic,
        title=title,
        content=content,
        tags=tags,
        source=source,
        source_url=source_url,
        quality=0.7 if verified_pass else 0.5,
        status="validated" if verified_pass else "raw",
        trust_score=0.8 if verified_pass else trust_score,
        category=category,
        language=language,
        verified_pass=verified_pass,
    )


def delete_item(item_id: int) -> Dict[str, Any]:
    return store.delete_item(item_id=item_id)


def search_programming_knowledge(query: str, topic: str | None = None, limit: int = 50) -> Dict[str, Any]:
    return store.search_items(query=query, topic=topic, limit=limit)


def ingest_programming_knowledge_from_websearch(
    *,
    query: str,
    topic: str = "programming",
    limit: int = 5,
) -> Dict[str, Any]:
    res = search_web(query=query, limit=limit)
    if not res.get("ok"):
        logger.warning("[knowledge-service] websearch ingest failed | query=%s error=%s", query, res.get("error"))
        return {"ok": False, "error": res.get("error", "websearch failed"), "items": []}

    ingested = []
    for item in (res.get("items") or []):
        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        snippet = (item.get("snippet") or "").strip()
        content = snippet or title
        up = add_programming_knowledge(
            topic=topic,
            title=title or "websearch result",
            content=content,
            tags=f"websearch,{query}",
            source="websearch",
            source_url=url or None,
            quality=0.55,
        )
        if up.get("ok"):
            ingested.append(up.get("item"))

    return {
        "ok": True,
        "query": query,
        "topic": topic,
        "ingested_count": len(ingested),
        "items": ingested,
    }


def bootstrap_programming_knowledge(
    *,
    topic: str = "programming",
    language: str = "python",
    docs_only: bool = False,
    include_community: bool = False,
    queries: list[str] | None = None,
    per_query_limit: int = 5,
    max_items: int = 30,
    refresh_after_days: int = 30,
) -> Dict[str, Any]:
    return bootstrap.run_programming_bootstrap(
        topic=topic,
        language=language,
        docs_only=docs_only,
        include_community=include_community,
        queries=queries,
        per_query_limit=per_query_limit,
        max_items=max_items,
        refresh_after_days=refresh_after_days,
    )


def list_recent_programming_knowledge(limit: int = 50) -> Dict[str, Any]:
    return store.list_recent(limit=limit)


def mark_programming_knowledge_used(item_id: int) -> Dict[str, Any]:
    return store.mark_used(item_id=item_id)


def normalize_programming_source_urls(limit: int = 2000) -> Dict[str, Any]:
    return store.normalize_websearch_source_urls(limit=limit)


_LANGUAGE_KEYWORDS = {
    "python": {"python", "flask", "django", "fastapi", "sqlalchemy", "pytest", "pydantic"},
    "javascript": {"javascript", "node", "nodejs", "express", "npm", "fetch", "json"},
    "typescript": {"typescript", "ts", "tsx", "tsconfig", "nestjs"},
    "html_css": {"html", "css", "frontend", "ui", "template", "dashboard"},
    "bash": {"bash", "shell", "script", "linux", "wsl"},
    "powershell": {"powershell", "ps1", "windows"},
    "go": {"go", "golang"},
    "rust": {"rust", "cargo"},
    "java": {"java", "spring", "maven", "gradle"},
    "csharp": {"c#", "csharp", ".net", "dotnet"},
    "cpp": {"c++", "cpp", "cmake"},
    "c": {" c ", "clang", "gcc", "posix"},
    "php": {"php", "laravel", "composer"},
    "ruby": {"ruby", "rails", "gem"},
    "perl": {"perl", "cpan"},
    "lua": {"lua", "luarocks", "neovim"},
}

_MODULE_KEYWORDS = {
    "agent": {"agent", "goal", "queue", "task", "pipeline", "autodraft"},
    "coder": {"coder", "proposal", "patch", "diff", "apply", "verify"},
    "knowledge": {"knowledge", "trust", "sandbox", "docs", "community", "source"},
    "memory": {"memory", "context", "recall"},
    "storage": {"storage", "database", "db", "sqlite", "sync"},
    "filescanner": {"filescanner", "scan", "festplatte", "disk", "drive", "file index"},
    "remote": {"remote", "ssh", "rdp"},
    "stats": {"stats", "cpu", "gpu", "monitor"},
    "logger": {"log", "logger", "logging"},
    "websearch": {"websearch", "search", "docs search"},
    "ollama": {"ollama", "model", "llm"},
}

_VERIFY_HINTS = {
    "templates/": "templates",
    "static/": "static",
    "modules/agent/": "modules/agent",
    "modules/coder/": "modules/coder",
    "modules/knowledge/": "modules/knowledge",
    "modules/storage/": "modules/storage",
    "modules/filescanner/": "modules/filescanner",
    "modules/memory/": "modules/memory",
    "modules/remote/": "modules/remote",
    "modules/stats/": "modules/stats",
}


def _normalize_goal_text(text: str) -> str:
    return " " + " ".join((text or "").strip().lower().replace("_", " ").replace("-", " ").split()) + " "


def resolve_programming_goal_context(
    *,
    goal: str,
    file_path: str = "",
    verify_root: str = "",
) -> Dict[str, Any]:
    goal_raw = (goal or "").strip()
    file_v = (file_path or "").strip().replace("\\", "/")
    verify_v = (verify_root or "").strip().replace("\\", "/")
    normalized = _normalize_goal_text(" ".join([goal_raw, file_v, verify_v]))

    language_hints = []
    for language, keywords in _LANGUAGE_KEYWORDS.items():
        if any(f" {kw.lower()} " in normalized for kw in keywords):
            language_hints.append(language)

    module_hints = []
    for module_name, keywords in _MODULE_KEYWORDS.items():
        if any(f" {kw.lower()} " in normalized for kw in keywords):
            module_hints.append(module_name)

    topic_hints = []
    for language in language_hints:
        if language not in topic_hints:
            topic_hints.append(language)
    for module_name in module_hints:
        if module_name not in topic_hints:
            topic_hints.append(module_name)
    if "programming" not in topic_hints:
        topic_hints.append("programming")

    verify_hints = []
    if verify_v:
        verify_hints.append(verify_v)
    if file_v:
        for prefix, hint in _VERIFY_HINTS.items():
            if file_v.startswith(prefix) and hint not in verify_hints:
                verify_hints.append(hint)
        if file_v.startswith("modules/") and len(file_v.split("/")) >= 2:
            candidate = "/".join(file_v.split("/")[:2])
            if candidate not in verify_hints:
                verify_hints.append(candidate)
        if file_v.startswith("templates/") and "templates" not in verify_hints:
            verify_hints.append("templates")
        if file_v.startswith("static/") and "static" not in verify_hints:
            verify_hints.append("static")
    if not verify_hints:
        verify_hints.append(".")

    sandbox_languages = []
    for language in language_hints:
        if language == "html_css":
            for fallback in ("javascript", "typescript"):
                if fallback not in sandbox_languages:
                    sandbox_languages.append(fallback)
            continue
        if language == "powershell":
            continue
        if language not in sandbox_languages:
            sandbox_languages.append(language)

    require_verified_apply = bool(file_v.startswith(("modules/", "app.py")) or "apply" in normalized or "patch" in normalized)

    return {
        "ok": True,
        "goal": goal_raw,
        "file_path": file_v,
        "verify_root": verify_v,
        "language_hints": language_hints,
        "module_hints": module_hints,
        "topic_hints": topic_hints,
        "verify_hints": verify_hints,
        "sandbox_languages": sandbox_languages,
        "require_verified_apply": require_verified_apply,
    }


def get_programming_knowledge_items(*, item_ids: list[int]) -> Dict[str, Any]:
    return store.get_items_by_ids(item_ids=item_ids)


def retrieve_relevant_programming_knowledge(
    *,
    goal: str,
    file_path: str = "",
    topic: str = "programming",
    limit: int = 5,
    min_trust: float = 0.55,
    allowed_statuses: set[str] | None = None,
    strict_topic_filter: bool = False,
) -> Dict[str, Any]:
    lim = max(1, min(int(limit or 5), 20))
    goal_v = (goal or "").strip()
    file_v = (file_path or "").strip()
    goal_ctx = resolve_programming_goal_context(goal=goal_v, file_path=file_v, verify_root="")
    query_parts = []
    if goal_v:
        query_parts.append(goal_v)
    if file_v:
        query_parts.append(os.path.basename(file_v))
    for language in (goal_ctx.get("language_hints") or [])[:3]:
        query_parts.append(language)
    for module_name in (goal_ctx.get("module_hints") or [])[:2]:
        query_parts.append(module_name)
    query = " ".join(query_parts).strip()

    statuses = allowed_statuses or {"validated", "trusted"}
    try:
        min_trust_v = float(min_trust)
    except Exception:
        min_trust_v = 0.55
    min_trust_v = max(0.0, min(1.0, min_trust_v))
    def _filter(items, *, allowed, trust_min):
        out = []
        for it in (items or []):
            status = str(it.get("status") or "raw").lower()
            trust = float(it.get("trust_score") or 0.0)
            if status not in allowed:
                continue
            if trust < trust_min:
                continue
            out.append(it)
            if len(out) >= lim:
                break
        return out

    seen_ids = set()
    search_batches = []
    primary_topics = []
    for candidate_topic in [topic] + list(goal_ctx.get("topic_hints") or []):
        raw_topic = str(candidate_topic or "").strip()
        if raw_topic and raw_topic not in primary_topics:
            primary_topics.append(raw_topic)

    for candidate_topic in primary_topics:
        found = store.search_items(query=query, topic=candidate_topic, limit=max(lim * 8, 40))
        if found.get("ok"):
            search_batches.extend(found.get("items") or [])
    if not search_batches:
        found = store.search_items(query=query, topic=topic, limit=max(lim * 6, 30))
        if not found.get("ok"):
            return {"ok": False, "error": found.get("error", "search failed"), "items": [], "context": "", "resolver": goal_ctx}
        search_batches = found.get("items") or []

    merged = []
    for item in search_batches:
        item_id = int(item.get("id") or 0)
        if item_id <= 0 or item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        merged.append(item)

    filtered = _filter(merged, allowed=statuses, trust_min=min_trust_v)
    retrieval_mode = "strict"

    # 2) Fallback: no topic filter (optional)
    if (not filtered) and (not strict_topic_filter):
        found_global = store.search_items(query=query, topic=None, limit=max(lim * 6, 30))
        if found_global.get("ok"):
            filtered = _filter(found_global.get("items") or [], allowed=statuses, trust_min=min_trust_v)
            if filtered:
                retrieval_mode = "fallback_global_topic"

    # 3) Soft fallback: allow raw with lower trust
    if not filtered:
        found_soft = store.search_items(query=query, topic=topic, limit=max(lim * 8, 40))
        if found_soft.get("ok"):
            filtered = _filter(
                found_soft.get("items") or [],
                allowed={"trusted", "validated", "raw"},
                trust_min=max(0.35, min_trust_v - 0.20),
            )
            if filtered:
                retrieval_mode = "fallback_soft_raw"

    # 4) Last resort: top trusted items from topic, even without query match
    if (not filtered) and (not strict_topic_filter):
        found_top = store.search_items(query="", topic=topic, limit=max(lim * 4, 20))
        if found_top.get("ok"):
            filtered = _filter(
                found_top.get("items") or [],
                allowed={"trusted", "validated", "raw"},
                trust_min=0.35,
            )
            if filtered:
                retrieval_mode = "fallback_top_trusted"

    latest_eval_map = store.get_latest_sandbox_eval_map(
        item_ids=[int(it.get("id") or 0) for it in filtered if int(it.get("id") or 0) > 0],
        languages=goal_ctx.get("sandbox_languages") or [],
    ).get("items", {})

    ranked = []
    for item in filtered:
        item_id = int(item.get("id") or 0)
        sandbox = latest_eval_map.get(item_id) or {}
        sandbox_details = sandbox.get("details") if isinstance(sandbox.get("details"), dict) else {}
        trust = float(item.get("trust_score") or 0.0)
        status_v = str(item.get("status") or "raw").lower()
        source_v = str(item.get("source") or "").lower()
        topic_v = str(item.get("topic") or "").lower()
        score = trust * 100.0
        if status_v == "trusted":
            score += 18.0
        elif status_v == "validated":
            score += 10.0
        score += min(int(item.get("usage_count") or 0), 8)
        if topic_v in {str(t).lower() for t in (goal_ctx.get("topic_hints") or [])}:
            score += 8.0
        if any(token in (item.get("title") or "").lower() for token in (goal_ctx.get("language_hints") or [])):
            score += 6.0
        if source_v in {"docs", "documentation", "manual"}:
            score += 4.0
        if sandbox:
            if sandbox.get("passed"):
                score += 20.0
            else:
                score -= 14.0
            if str(sandbox_details.get("failure_class") or "") in {"infra_error", "dependency_missing"}:
                score -= 6.0
        enriched = dict(item)
        enriched["rank_score"] = round(score, 3)
        enriched["sandbox_latest"] = {
            "language": sandbox.get("language"),
            "engine": sandbox.get("engine"),
            "passed": bool(sandbox.get("passed")) if sandbox else None,
            "delta": sandbox.get("delta"),
            "created_at": sandbox.get("created_at"),
            "failure_class": sandbox_details.get("failure_class"),
            "infra_error": bool(sandbox_details.get("infra_error")) if sandbox else False,
        } if sandbox else None
        ranked.append(enriched)

    ranked.sort(
        key=lambda it: (
            float(it.get("rank_score") or 0.0),
            float(it.get("trust_score") or 0.0),
            int(it.get("usage_count") or 0),
        ),
        reverse=True,
    )
    ranked = ranked[:lim]

    lines = []
    for idx, it in enumerate(ranked, start=1):
        title = (it.get("title") or "").strip()
        content = (it.get("content") or "").strip()
        source_url = (it.get("source_url") or "").strip()
        trust = float(it.get("trust_score") or 0.0)
        if len(content) > 240:
            content = content[:240].rstrip() + "..."
        line = f"{idx}. [id={it.get('id')}] {title} (trust={trust:.2f})"
        sandbox = it.get("sandbox_latest") if isinstance(it.get("sandbox_latest"), dict) else {}
        if sandbox:
            line += f" | sandbox={sandbox.get('language') or '?'}:{'pass' if sandbox.get('passed') else 'fail'}"
            if sandbox.get("failure_class"):
                line += f":{sandbox.get('failure_class')}"
        if source_url:
            line += f" | {source_url}"
        if content:
            line += f"\n   summary: {content}"
        lines.append(line)

    context = ""
    if lines:
        context = "RELEVANT KNOWLEDGE:\n" + "\n".join(lines)

    return {
        "ok": True,
        "query": query,
        "topic": topic,
        "items": ranked,
        "count": len(ranked),
        "context": context,
        "retrieval_mode": retrieval_mode,
        "strict_topic_filter": bool(strict_topic_filter),
        "resolver": goal_ctx,
    }


def apply_programming_knowledge_feedback(
    *,
    item_ids: list[int],
    outcome: str,
) -> Dict[str, Any]:
    out = (outcome or "").strip().lower()
    if out in {"success", "done", "applied"}:
        delta = 0.07
    elif out in {"warning", "warnings", "partial", "done_with_warnings", "applied_with_errors"}:
        delta = -0.02
    elif out in {"failed", "error"}:
        delta = -0.10
    else:
        delta = 0.0

    res = store.apply_feedback_to_items(item_ids=item_ids, delta=delta)
    if not res.get("ok"):
        return res
    return {
        "ok": True,
        "outcome": out or "unknown",
        "delta": delta,
        "updated": res.get("updated", 0),
        "items": res.get("items", []),
    }


def initialize_all_doc_sources(
    *,
    refresh_after_days: int = 365,
    force: bool = False,
    include_community: bool = False,
) -> Dict[str, Any]:
    return bootstrap.initialize_doc_seeds_for_all(
        refresh_after_days=refresh_after_days,
        force=force,
        include_community=include_community,
    )


def run_language_sandbox_eval(
    *,
    language: str,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.run_language_sandbox(
        language=language,
        timeout_s=timeout_s,
        runner_mode=runner_mode,
        cpu_limit_s=cpu_limit_s,
        memory_limit_mb=memory_limit_mb,
    )


def evaluate_programming_sources_with_sandbox(
    *,
    language: str,
    topic: str | None = None,
    limit: int = 100,
    dry_run: bool = False,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.evaluate_sources_for_language(
        language=language,
        topic=topic,
        limit=limit,
        dry_run=dry_run,
        timeout_s=timeout_s,
        runner_mode=runner_mode,
        cpu_limit_s=cpu_limit_s,
        memory_limit_mb=memory_limit_mb,
    )


def evaluate_all_programming_sources_with_sandbox(
    *,
    topic_mode: str = "language",
    limit_per_language: int = 100,
    dry_run: bool = False,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.evaluate_all_supported_languages(
        topic_mode=topic_mode,
        limit_per_language=limit_per_language,
        dry_run=dry_run,
        timeout_s=timeout_s,
        runner_mode=runner_mode,
        cpu_limit_s=cpu_limit_s,
        memory_limit_mb=memory_limit_mb,
    )


def list_programming_sandbox_runs(
    *,
    language: str | None = None,
    item_id: int | None = None,
    limit: int = 100,
) -> Dict[str, Any]:
    return store.list_sandbox_eval_runs(language=language, item_id=item_id, limit=limit)


def get_programming_sandbox_summary(limit: int = 20) -> Dict[str, Any]:
    return store.get_sandbox_eval_summary(limit=limit)


def list_programming_trust_history(
    *,
    item_id: int | None = None,
    limit: int = 100,
) -> Dict[str, Any]:
    return store.list_trust_history(item_id=item_id, limit=limit)


def list_programming_sandbox_supported_languages() -> Dict[str, Any]:
    return sandbox_eval.list_supported_languages()


def get_programming_sandbox_tooling_status(
    *,
    languages: list[str] | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.get_tooling_status(languages=languages)


def get_programming_sandbox_runner_readiness(
    *,
    languages: list[str] | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.get_runner_readiness(languages=languages)


def get_programming_sandbox_wsl_install_plan(
    *,
    languages: list[str] | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.get_wsl_install_plan(languages=languages)


def get_programming_sandbox_cross_platform_install_plan(
    *,
    languages: list[str] | None = None,
    platform_target: str | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.get_cross_platform_install_plan(
        languages=languages,
        platform_target=platform_target,
    )


def start_programming_sandbox_tool_install_job(
    *,
    languages: list[str] | None = None,
    timeout_s: int = 1800,
) -> Dict[str, Any]:
    return sandbox_eval.start_tool_install_job(languages=languages, timeout_s=timeout_s)


def get_programming_sandbox_tool_install_job(job_id: str) -> Dict[str, Any]:
    return sandbox_eval.get_tool_install_job(job_id=job_id)


def start_programming_sandbox_evaluate_all_job(
    *,
    topic_mode: str = "language",
    limit_per_language: int = 100,
    dry_run: bool = False,
    timeout_s: int = 8,
    runner_mode: str = "native",
    cpu_limit_s: int | None = None,
    memory_limit_mb: int | None = None,
) -> Dict[str, Any]:
    return sandbox_eval.start_evaluate_all_job(
        topic_mode=topic_mode,
        limit_per_language=limit_per_language,
        dry_run=dry_run,
        timeout_s=timeout_s,
        runner_mode=runner_mode,
        cpu_limit_s=cpu_limit_s,
        memory_limit_mb=memory_limit_mb,
    )


def get_programming_sandbox_evaluate_all_job(job_id: str) -> Dict[str, Any]:
    return sandbox_eval.get_evaluate_all_job(job_id=job_id)


def list_programming_sandbox_evaluate_all_jobs(limit: int = 20) -> Dict[str, Any]:
    return sandbox_eval.list_evaluate_all_jobs(limit=limit)


def reset_programming_language_trust(
    *,
    language: str,
    floor: float = 0.5,
    clear_eval_runs: bool = False,
) -> Dict[str, Any]:
    return store.reset_language_trust(
        language=language,
        floor=floor,
        clear_eval_runs=clear_eval_runs,
    )


def _utc_now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _load_feedback_events(event_limit: int = 200) -> Dict[str, Any]:
    lim = max(1, min(int(event_limit or 200), 2000))
    db_path = get_db_path()
    con = sqlite3.connect(db_path, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    try:
        try:
            rows = con.execute(
                """
                SELECT id, task_id, ts, payload
                FROM agent_events
                WHERE event_type = 'task_knowledge_feedback'
                ORDER BY id DESC
                LIMIT ?;
                """,
                (lim,),
            ).fetchall()
        except sqlite3.OperationalError:
            logger.warning("[knowledge-service] agent_events table missing for feedback insights")
            return {"ok": True, "events": []}

        events = []
        for r in rows:
            payload_raw = r["payload"]
            payload = {}
            if payload_raw:
                try:
                    payload = json.loads(payload_raw)
                except Exception as exc:
                    logger.warning(
                        "[knowledge-service] invalid feedback payload JSON | event_id=%s error=%s",
                        r["id"],
                        exc,
                    )
                    payload = {}
            events.append(
                {
                    "id": int(r["id"]),
                    "task_id": r["task_id"],
                    "ts": r["ts"],
                    "payload": payload if isinstance(payload, dict) else {},
                }
            )
        return {"ok": True, "events": events}
    finally:
        con.close()


def get_programming_learning_insights(limit: int = 5, event_limit: int = 200) -> Dict[str, Any]:
    lim = max(1, min(int(limit or 5), 20))
    base = store.search_items(query="", topic="programming", limit=500)
    if not base.get("ok"):
        return {"ok": False, "error": base.get("error", "insights failed")}

    feedback = _load_feedback_events(event_limit=event_limit)
    events = feedback.get("events") or []

    by_id: Dict[int, Dict[str, Any]] = {}
    recent_runs = []
    for ev in events:
        p = ev.get("payload") or {}
        ids = p.get("knowledge_ids") or []
        outcome = str(p.get("outcome") or "unknown")
        for raw_id in ids:
            try:
                kid = int(raw_id)
            except Exception:
                continue
            cur = by_id.setdefault(
                kid,
                {"success_count": 0, "warning_count": 0, "failed_count": 0, "last_feedback_at": ev.get("ts")},
            )
            if outcome in {"success", "done"}:
                cur["success_count"] += 1
            elif outcome in {"done_with_warnings", "warning", "warnings", "partial"}:
                cur["warning_count"] += 1
            elif outcome in {"failed", "error"}:
                cur["failed_count"] += 1
            cur["last_feedback_at"] = ev.get("ts")

        if len(recent_runs) < lim:
            recent_runs.append(
                {
                    "task_id": ev.get("task_id"),
                    "ts": ev.get("ts"),
                    "outcome": outcome,
                    "knowledge_ids": ids,
                    "updated": p.get("updated"),
                    "delta": p.get("delta"),
                    "ok": p.get("ok"),
                }
            )

    items = base.get("items") or []
    for it in items:
        kid = int(it.get("id") or 0)
        stats = by_id.get(kid) or {}
        it["success_count"] = int(stats.get("success_count") or 0)
        it["warning_count"] = int(stats.get("warning_count") or 0)
        it["failed_count"] = int(stats.get("failed_count") or 0)
        it["last_feedback_at"] = stats.get("last_feedback_at")

    top_proven = sorted(
        [it for it in items if str(it.get("status") or "").lower() in {"trusted", "validated"}],
        key=lambda x: (
            float(x.get("trust_score") or 0.0),
            int(x.get("success_count") or 0),
            int(x.get("usage_count") or 0),
        ),
        reverse=True,
    )[:lim]

    frequent_failures = sorted(
        [it for it in items if int(it.get("failed_count") or 0) > 0 or str(it.get("status") or "").lower() == "raw"],
        key=lambda x: (
            int(x.get("failed_count") or 0),
            -float(x.get("trust_score") or 0.0),
            int(x.get("warning_count") or 0),
        ),
        reverse=True,
    )[:lim]

    return {
        "ok": True,
        "generated_at": _utc_now(),
        "top_proven": top_proven,
        "frequent_failures": frequent_failures,
        "recent_learning_runs": recent_runs,
        "feedback_events_count": len(events),
    }


def evaluate_sandbox_snippet(code: str, language: str = "python", timeout_s: int = 5, source_id: str | None = None) -> Dict[str, Any]:
    from . import trust_engine
    eval_res = sandbox_eval.evaluate_code_snippet(code=code, language=language, timeout_s=timeout_s)
    passed = bool(eval_res.get("ok"))
    
    trust_res = None
    if source_id:
        trust_res = trust_engine.record_verification_result(
            source_id=str(source_id),
            source_type="local_test_verified",
            topic=language,
            passed=passed,
        )

    return {
        **eval_res,
        "source_id": source_id,
        "trust_update": trust_res,
    }
