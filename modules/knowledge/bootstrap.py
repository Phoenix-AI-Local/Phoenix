from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List
from urllib.parse import urlparse

from modules.logger import logger
from modules.websearch.client import normalize_result_url, search_web

from . import programming_store as store


DEFAULT_BOOTSTRAP_QUERIES: List[str] = [
    "python sqlite best practices",
    "python flask api error handling",
    "python pathlib file operations",
    "python logging structured logs",
    "python requests timeout retry",
]

LANGUAGE_DOC_QUERIES: Dict[str, List[str]] = {
    "python": [
        "python docs tutorial site:docs.python.org",
        "python packaging guide site:packaging.python.org",
        "flask docs error handling site:flask.palletsprojects.com",
        "sqlalchemy docs tutorial site:docs.sqlalchemy.org",
        "pytest docs best practices site:docs.pytest.org",
    ],
    "javascript": [
        "javascript guide site:developer.mozilla.org",
        "javascript promises async await site:developer.mozilla.org",
        "node.js fs docs site:nodejs.org",
        "node.js streams docs site:nodejs.org",
        "fetch api guide site:developer.mozilla.org",
    ],
    "typescript": [
        "typescript handbook site:typescriptlang.org",
        "typescript generics handbook site:typescriptlang.org",
        "typescript tsconfig reference site:typescriptlang.org",
        "node.js typescript setup docs",
        "typescript utility types docs site:typescriptlang.org",
    ],
    "sql": [
        "sqlite documentation site:sqlite.org",
        "postgresql documentation tutorial site:postgresql.org",
        "sql index optimization docs",
        "sql transaction isolation docs",
        "sql joins guide documentation",
    ],
    "go": [
        "go documentation tutorial site:go.dev",
        "go modules docs site:go.dev",
        "go context package docs site:pkg.go.dev",
        "go net/http docs site:pkg.go.dev",
        "go testing package docs site:pkg.go.dev",
    ],
    "html_css": [
        "html reference site:developer.mozilla.org",
        "css reference site:developer.mozilla.org",
        "css layout flexbox grid docs site:developer.mozilla.org",
        "web accessibility docs wcag",
        "html forms best practices docs",
    ],
    "csharp": [
        "c# documentation site:learn.microsoft.com",
        ".net docs site:learn.microsoft.com",
        "asp.net core documentation site:learn.microsoft.com",
        "c# async await docs site:learn.microsoft.com",
        "entity framework core docs site:learn.microsoft.com",
    ],
    "cpp": [
        "c++ reference site:cppreference.com",
        "modern c++ best practices docs",
        "c++ memory management docs",
        "c++ standard library documentation",
        "cmake documentation",
    ],
    "java": [
        "java documentation site:docs.oracle.com",
        "openjdk docs",
        "spring framework documentation",
        "maven documentation",
        "junit documentation",
    ],
    "php": [
        "php documentation site:php.net",
        "laravel documentation",
        "symfony documentation",
        "composer documentation",
        "phpunit documentation",
    ],
    "rust": [
        "rust book site:doc.rust-lang.org",
        "rust std docs site:doc.rust-lang.org",
        "cargo book documentation",
        "tokio documentation",
        "serde documentation",
    ],
}

_DOC_SOURCES_CACHE: Dict[str, List[Dict[str, str]]] | None = None
_COMMUNITY_SOURCES_CACHE: Dict[str, List[Dict[str, str]]] | None = None


def _load_seed_sources_file(file_name: str, log_label: str) -> Dict[str, List[Dict[str, str]]]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), file_name)
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        languages = raw.get("languages") if isinstance(raw, dict) else {}
        if not isinstance(languages, dict):
            languages = {}
    except Exception as exc:
        logger.warning("[knowledge-bootstrap] %s load failed: %s", log_label, exc)
        languages = {}

    normalized: Dict[str, List[Dict[str, str]]] = {}
    for lang, items in languages.items():
        if not isinstance(items, list):
            continue
        out = []
        for it in items:
            if not isinstance(it, dict):
                continue
            title = str(it.get("title") or "").strip()
            url = str(it.get("url") or "").strip()
            summary = str(it.get("summary") or "").strip()
            if not title or not url:
                continue
            out.append({"title": title, "url": url, "summary": summary})
        if out:
            normalized[str(lang).strip().lower()] = out

    return normalized


def _load_doc_sources() -> Dict[str, List[Dict[str, str]]]:
    global _DOC_SOURCES_CACHE
    if _DOC_SOURCES_CACHE is not None:
        return _DOC_SOURCES_CACHE
    _DOC_SOURCES_CACHE = _load_seed_sources_file("doc_sources.json", "doc_sources")
    return _DOC_SOURCES_CACHE


def _load_community_sources() -> Dict[str, List[Dict[str, str]]]:
    global _COMMUNITY_SOURCES_CACHE
    if _COMMUNITY_SOURCES_CACHE is not None:
        return _COMMUNITY_SOURCES_CACHE
    _COMMUNITY_SOURCES_CACHE = _load_seed_sources_file("community_sources.json", "community_sources")
    return _COMMUNITY_SOURCES_CACHE


def _doc_seeds_for_language(language: str) -> List[Dict[str, str]]:
    seeds = _load_doc_sources()
    lang = (language or "").strip().lower()
    if lang and lang in seeds:
        return seeds[lang]
    return []


def _community_seeds_for_language(language: str) -> List[Dict[str, str]]:
    seeds = _load_community_sources()
    lang = (language or "").strip().lower()
    if lang and lang in seeds:
        return seeds[lang]
    return []


def _query_from_seed(language: str, seed: Dict[str, str]) -> str:
    lang = (language or "").strip().lower() or "programming"
    title = (seed.get("title") or "").strip()
    url = (seed.get("url") or "").strip()
    host = _domain(url)
    clean = re.sub(r"[^a-zA-Z0-9#+.\-/ ]+", " ", title).strip()
    clean = re.sub(r"\s+", " ", clean)
    if host:
        return f"{lang} {clean} site:{host}".strip()
    return f"{lang} {clean} documentation".strip()


def _queries_from_doc_seeds(language: str, *, limit: int = 5) -> List[str]:
    seeds = _doc_seeds_for_language(language)
    out: List[str] = []
    seen = set()
    for seed in seeds:
        q = _query_from_seed(language, seed).strip()
        k = q.lower()
        if not q or k in seen:
            continue
        seen.add(k)
        out.append(q)
        if len(out) >= max(1, int(limit)):
            break
    return out


def _trusted_prefixes_from_doc_seeds(language: str, *, limit: int = 12) -> tuple[str, ...]:
    prefixes: List[str] = []
    seen = set()
    for seed in _doc_seeds_for_language(language):
        url = (seed.get("url") or "").strip()
        if not url:
            continue
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            continue
        prefix = f"{parsed.scheme}://{parsed.netloc}"
        if prefix in seen:
            continue
        seen.add(prefix)
        prefixes.append(prefix)
        if len(prefixes) >= max(1, int(limit)):
            break
    return tuple(prefixes)


def initialize_doc_seeds_for_all(
    *,
    refresh_after_days: int = 365,
    force: bool = False,
    include_community: bool = False,
) -> Dict[str, Any]:
    store.ensure_schema()
    docs = _load_doc_sources()
    community = _load_community_sources() if include_community else {}
    if not docs and not community:
        return {"ok": False, "error": "no doc sources loaded", "languages": []}

    per_language = []
    total_inserted = 0
    total_skipped_fresh = 0
    total_sources = 0

    languages = sorted(set(list(docs.keys()) + list(community.keys())))
    for lang in languages:
        doc_seeds = docs.get(lang) or []
        community_seeds = community.get(lang) or []
        inserted_docs = 0
        inserted_community = 0
        skipped_fresh = 0
        total_sources += len(doc_seeds) + len(community_seeds)
        for seed in doc_seeds:
            title = (seed.get("title") or "").strip()
            url = (seed.get("url") or "").strip()
            summary = (seed.get("summary") or "").strip() or title
            if not title or not url:
                continue

            if not force:
                existing = store.get_item_by_source_url(url)
                if existing and not _is_stale(existing.get("updated_at") or "", int(refresh_after_days or 365)):
                    skipped_fresh += 1
                    continue

            up = store.upsert_item(
                topic=lang,
                title=title,
                content=summary,
                tags=f"seed_docs,init_all,{lang}",
                source="seed_docs",
                source_url=url,
                quality=0.80,
                status="trusted",
                trust_score=0.80,
            )
            if up.get("ok") and up.get("item"):
                inserted_docs += 1

        for seed in community_seeds:
            title = (seed.get("title") or "").strip()
            url = (seed.get("url") or "").strip()
            summary = (seed.get("summary") or "").strip() or title
            if not title or not url:
                continue

            if not force:
                existing = store.get_item_by_source_url(url)
                if existing and not _is_stale(existing.get("updated_at") or "", int(refresh_after_days or 365)):
                    skipped_fresh += 1
                    continue

            up = store.upsert_item(
                topic=lang,
                title=title,
                content=summary,
                tags=f"seed_community,init_all,{lang}",
                source="seed_community",
                source_url=url,
                quality=0.58,
                status="validated",
                trust_score=0.58,
            )
            if up.get("ok") and up.get("item"):
                inserted_community += 1

        inserted = inserted_docs + inserted_community
        total_inserted += inserted
        total_skipped_fresh += skipped_fresh
        per_language.append(
            {
                "language": lang,
                "sources": len(doc_seeds) + len(community_seeds),
                "doc_sources": len(doc_seeds),
                "community_sources": len(community_seeds),
                "inserted": inserted,
                "inserted_docs": inserted_docs,
                "inserted_community": inserted_community,
                "skipped_fresh": skipped_fresh,
            }
        )

    logger.info(
        "[knowledge-bootstrap] init_all_docs done | languages=%s sources=%s inserted=%s skipped_fresh=%s force=%s include_community=%s refresh_after_days=%s",
        len(per_language),
        total_sources,
        total_inserted,
        total_skipped_fresh,
        bool(force),
        bool(include_community),
        int(refresh_after_days or 365),
    )
    return {
        "ok": True,
        "languages_count": len(per_language),
        "sources_count": total_sources,
        "inserted": total_inserted,
        "skipped_fresh": total_skipped_fresh,
        "force": bool(force),
        "include_community": bool(include_community),
        "refresh_after_days": int(refresh_after_days or 365),
        "languages": per_language,
    }

GENERAL_DOC_QUERIES: List[str] = [
    "software architecture documentation best practices",
    "rest api design guide documentation",
    "secure coding guidelines documentation",
    "testing strategy documentation",
    "logging observability documentation",
]


BLOCKED_DOMAINS = {
    "youtube.com",
    "youtu.be",
    "pinterest.com",
    "facebook.com",
    "instagram.com",
}

LANGUAGE_HINTS: Dict[str, Dict[str, Any]] = {
    "python": {
        "keywords": {"python", "flask", "sqlalchemy", "pytest", "pydantic"},
        "trusted_prefixes": (
            "https://docs.python.org",
            "https://flask.palletsprojects.com",
            "https://docs.sqlalchemy.org",
            "https://docs.pytest.org",
            "https://packaging.python.org",
        ),
    },
    "typescript": {
        "keywords": {"typescript", "tsconfig", "type guard", "generics", "utility types"},
        "trusted_prefixes": (
            "https://www.typescriptlang.org",
            "https://nodejs.org",
            "https://developer.mozilla.org",
        ),
    },
    "javascript": {
        "keywords": {"javascript", "node.js", "nodejs", "async await", "promise"},
        "trusted_prefixes": (
            "https://developer.mozilla.org",
            "https://nodejs.org",
        ),
    },
    "html_css": {
        "keywords": {"html", "css", "flexbox", "grid", "accessibility", "wcag"},
        "trusted_prefixes": (
            "https://developer.mozilla.org",
            "https://www.w3.org",
            "https://web.dev",
        ),
    },
    "csharp": {
        "keywords": {"c#", ".net", "asp.net", "entity framework", "linq"},
        "trusted_prefixes": (
            "https://learn.microsoft.com",
            "https://devblogs.microsoft.com",
        ),
    },
    "cpp": {
        "keywords": {"c++", "cpp", "std::", "template", "cmake"},
        "trusted_prefixes": (
            "https://en.cppreference.com",
            "https://isocpp.org",
            "https://cmake.org",
        ),
    },
    "java": {
        "keywords": {"java", "jvm", "spring", "maven", "junit"},
        "trusted_prefixes": (
            "https://docs.oracle.com",
            "https://openjdk.org",
            "https://spring.io",
            "https://maven.apache.org",
        ),
    },
    "php": {
        "keywords": {"php", "composer", "laravel", "symfony", "phpunit"},
        "trusted_prefixes": (
            "https://www.php.net",
            "https://getcomposer.org",
            "https://laravel.com",
            "https://symfony.com",
        ),
    },
    "rust": {
        "keywords": {"rust", "cargo", "tokio", "serde", "ownership"},
        "trusted_prefixes": (
            "https://doc.rust-lang.org",
            "https://docs.rs",
            "https://tokio.rs",
        ),
    },
    "go": {
        "keywords": {"golang", "go", "goroutine", "context", "net/http"},
        "trusted_prefixes": (
            "https://go.dev",
            "https://pkg.go.dev",
        ),
    },
}


def _normalize_title(title: str) -> str:
    t = (title or "").lower()
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"[^a-z0-9 ]+", "", t)
    return t


def _domain(url: str) -> str:
    try:
        return (urlparse(url).netloc or "").lower()
    except Exception:
        return ""


def _is_candidate(title: str, snippet: str, url: str) -> bool:
    if len((title or "").strip()) < 10:
        return False
    dom = _domain(url)
    if any(dom.endswith(d) for d in BLOCKED_DOMAINS):
        return False
    text = f"{title} {snippet}".lower()
    if "http" in title.lower():
        return False
    if "sign in" in text or "login" in text:
        return False
    return True


def _score_result(title: str, snippet: str, url: str, language: str = "python", docs_only: bool = False) -> float:
    text = f"{title} {snippet}".lower()
    score = 0.35

    lang = (language or "python").strip().lower()
    hints = LANGUAGE_HINTS.get(lang) or {}
    kw = hints.get("keywords") or set()
    trusted_prefixes = tuple(hints.get("trusted_prefixes") or tuple()) + _trusted_prefixes_from_doc_seeds(lang)

    if kw and any(k in text for k in kw):
        score += 0.17
    if any(k in text for k in ("best practice", "error handling", "security", "performance", "testing", "documentation", "reference")):
        score += 0.15
    if trusted_prefixes and any(url.startswith(prefix) for prefix in trusted_prefixes):
        score += 0.23
    elif url.startswith("https://"):
        score += 0.10

    if docs_only and any(h in text for h in ("documentation", "docs", "reference", "handbook")):
        score += 0.08
    return max(0.0, min(1.0, score))


def _status_from_score(score: float) -> str:
    if score >= 0.75:
        return "trusted"
    if score >= 0.55:
        return "validated"
    return "raw"


def _build_queries(
    *,
    topic: str,
    language: str,
    docs_only: bool,
    queries: List[str] | None,
) -> List[str]:
    if queries:
        return [q.strip() for q in queries if (q or "").strip()]

    lang = (language or "python").strip().lower()
    if docs_only:
        return LANGUAGE_DOC_QUERIES.get(lang) or _queries_from_doc_seeds(lang, limit=5) or GENERAL_DOC_QUERIES

    base = list(DEFAULT_BOOTSTRAP_QUERIES)
    lang_docs = LANGUAGE_DOC_QUERIES.get(lang) or _queries_from_doc_seeds(lang, limit=5)
    topic_hint = (topic or "programming").strip()
    topic_queries = [
        f"{lang} {topic_hint} best practices",
        f"{lang} {topic_hint} error handling",
        f"{lang} {topic_hint} performance",
    ]
    merged = base + lang_docs[:3] + topic_queries
    # stable dedupe while keeping order
    seen = set()
    out = []
    for q in merged:
        k = q.strip().lower()
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(q.strip())
    return out


def _parse_iso_utc(ts: str) -> datetime | None:
    raw = (ts or "").strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _is_stale(updated_at: str, refresh_after_days: int) -> bool:
    if refresh_after_days <= 0:
        return True
    dt = _parse_iso_utc(updated_at)
    if dt is None:
        return True
    age_days = (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
    return age_days >= float(refresh_after_days)


def run_programming_bootstrap(
    *,
    topic: str = "programming",
    language: str = "python",
    docs_only: bool = False,
    include_community: bool = False,
    queries: List[str] | None = None,
    per_query_limit: int = 5,
    max_items: int = 30,
    refresh_after_days: int = 30,
) -> Dict[str, Any]:
    store.ensure_schema()
    lang = (language or "python").strip().lower() or "python"
    topic_raw = (topic or "").strip()
    effective_topic = lang if (not topic_raw or topic_raw.lower() == "programming") else topic_raw

    q_list = _build_queries(topic=effective_topic, language=lang, docs_only=docs_only, queries=queries)
    if not q_list:
        logger.warning(
            "[knowledge-bootstrap] no queries provided | topic=%s language=%s docs_only=%s",
            effective_topic,
            lang,
            docs_only,
        )
        return {"ok": False, "error": "no queries provided", "ingested_count": 0, "items": []}

    try:
        per_q_raw = int(per_query_limit)
    except Exception:
        per_q_raw = 5
    # 0 = no limit => use high practical cap per query
    lim = 20 if per_q_raw <= 0 else max(1, min(per_q_raw, 20))

    try:
        max_raw = int(max_items)
    except Exception:
        max_raw = 30
    # 0 = no limit => bounded by available query results with a safety cap
    max_total = 5000 if max_raw <= 0 else max(1, min(max_raw, 5000))

    ingested: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    skipped_low_quality = 0
    skipped_duplicate = 0
    skipped_fresh_source = 0
    seed_docs_inserted = 0
    seed_community_inserted = 0
    seen_keys = set()
    seen_error_signatures = set()

    # Docs-only mode: seed official docs first for stable baseline.
    if docs_only:
        seeds = _doc_seeds_for_language(lang)
        if seeds:
            logger.info(
                "[knowledge-bootstrap] docs_only seed-first | topic=%s language=%s seed_count=%s",
                effective_topic,
                lang,
                len(seeds),
            )
        for seed in seeds:
            if len(ingested) >= max_total:
                break
            title = (seed.get("title") or "").strip()
            url = (seed.get("url") or "").strip()
            summary = (seed.get("summary") or "").strip() or title
            if not title or not url:
                continue
            existing = store.get_item_by_source_url(url)
            if existing and not _is_stale(existing.get("updated_at") or "", int(refresh_after_days or 30)):
                skipped_fresh_source += 1
                continue
            up = store.upsert_item(
                topic=effective_topic,
                title=title,
                content=summary,
                tags=f"autobootstrap,seed_docs,{lang}",
                source="seed_docs",
                source_url=url,
                quality=0.80,
                status="trusted",
                trust_score=0.80,
            )
            if up.get("ok") and up.get("item"):
                ingested.append(up["item"])
                seed_docs_inserted += 1

    # Optional community/forum seeds (best for real-world errors and edge cases).
    if include_community:
        community_seeds = _community_seeds_for_language(lang)
        if community_seeds:
            logger.info(
                "[knowledge-bootstrap] community seed mode | topic=%s language=%s seed_count=%s",
                effective_topic,
                lang,
                len(community_seeds),
            )
        for seed in community_seeds:
            if len(ingested) >= max_total:
                break
            title = (seed.get("title") or "").strip()
            url = (seed.get("url") or "").strip()
            summary = (seed.get("summary") or "").strip() or title
            if not title or not url:
                continue
            existing = store.get_item_by_source_url(url)
            if existing and not _is_stale(existing.get("updated_at") or "", int(refresh_after_days or 30)):
                skipped_fresh_source += 1
                continue
            up = store.upsert_item(
                topic=effective_topic,
                title=title,
                content=summary,
                tags=f"autobootstrap,seed_community,{lang}",
                source="seed_community",
                source_url=url,
                quality=0.58,
                status="validated",
                trust_score=0.58,
            )
            if up.get("ok") and up.get("item"):
                ingested.append(up["item"])
                seed_community_inserted += 1

    if not docs_only:
        for query in q_list:
            if len(ingested) >= max_total:
                break
            web = search_web(query=query, limit=lim, timeout_s=12)
            if not web.get("ok"):
                err = str(web.get("error") or "search failed")
                errors.append({"query": query, "error": err})
                sig = (lang, query.strip().lower(), err.split(";")[0].strip())
                if sig not in seen_error_signatures:
                    seen_error_signatures.add(sig)
                    logger.warning(
                        "[knowledge-bootstrap] query failed | topic=%s language=%s query=%s error=%s",
                        effective_topic,
                        lang,
                        query,
                        err,
                    )
                continue

            for item in (web.get("items") or []):
                if len(ingested) >= max_total:
                    break
                title = (item.get("title") or "").strip() or "web result"
                url = normalize_result_url((item.get("url") or "").strip())
                snippet = (item.get("snippet") or "").strip()

                existing = store.get_item_by_source_url(url)
                if existing and not _is_stale(existing.get("updated_at") or "", int(refresh_after_days or 30)):
                    skipped_fresh_source += 1
                    continue

                if not _is_candidate(title=title, snippet=snippet, url=url):
                    skipped_low_quality += 1
                    continue

                dedupe_key = (url.lower(), _normalize_title(title))
                if dedupe_key in seen_keys:
                    skipped_duplicate += 1
                    continue
                seen_keys.add(dedupe_key)

                score = _score_result(title=title, snippet=snippet, url=url, language=lang, docs_only=docs_only)
                if score < 0.40:
                    skipped_low_quality += 1
                    continue
                status = _status_from_score(score)
                up = store.upsert_item(
                    topic=effective_topic,
                    title=title,
                    content=snippet or title,
                    tags=f"autobootstrap,websearch,{query}",
                    source="websearch",
                    source_url=url or None,
                    quality=score,
                    status=status,
                    trust_score=score,
                )
                if up.get("ok") and up.get("item"):
                    ingested.append(up["item"])

    # If docs-only still has no data, inject fallback seeds as safety net.
    if docs_only and not ingested:
        seeds = _doc_seeds_for_language(lang)
        fallback_inserted = 0
        for seed in seeds:
            if len(ingested) >= max_total:
                break
            title = (seed.get("title") or "").strip()
            url = (seed.get("url") or "").strip()
            summary = (seed.get("summary") or "").strip() or title
            if not title or not url:
                continue
            existing = store.get_item_by_source_url(url)
            if existing and not _is_stale(existing.get("updated_at") or "", int(refresh_after_days or 30)):
                skipped_fresh_source += 1
                continue
            up = store.upsert_item(
                topic=effective_topic,
                title=title,
                content=summary,
                tags=f"autobootstrap,seed_docs,{lang}",
                source="seed_docs",
                source_url=url,
                quality=0.75,
                status="trusted",
                trust_score=0.75,
            )
            if up.get("ok") and up.get("item"):
                ingested.append(up["item"])
                fallback_inserted += 1
                seed_docs_inserted += 1
        if fallback_inserted > 0:
            logger.warning(
                "[knowledge-bootstrap] docs_only fallback seeds used | topic=%s language=%s inserted=%s seed_count=%s",
                effective_topic,
                lang,
                fallback_inserted,
                len(seeds),
            )
        elif seeds:
            logger.info(
                "[knowledge-bootstrap] docs_only fallback skipped (fresh sources) | topic=%s language=%s",
                effective_topic,
                lang,
            )

    result = {
        "ok": True,
        "topic": effective_topic,
        "topic_requested": topic_raw or "programming",
        "language": lang,
        "docs_only": bool(docs_only),
        "include_community": bool(include_community),
        "query_count": len(q_list),
        "queries": q_list,
        "ingested_count": len(ingested),
        "items": ingested,
        "errors": errors,
        "skipped_low_quality": skipped_low_quality,
        "skipped_duplicate": skipped_duplicate,
        "skipped_fresh_source": skipped_fresh_source,
        "seed_docs_inserted": seed_docs_inserted,
        "seed_community_inserted": seed_community_inserted,
        "refresh_after_days": int(refresh_after_days or 30),
    }
    logger.info(
        "[knowledge-bootstrap] done | topic=%s language=%s docs_only=%s include_community=%s query_count=%s ingested=%s seed_docs_inserted=%s seed_community_inserted=%s skipped_low_quality=%s skipped_duplicate=%s skipped_fresh_source=%s errors=%s",
        result["topic"],
        result["language"],
        result["docs_only"],
        result["include_community"],
        result["query_count"],
        result["ingested_count"],
        result["seed_docs_inserted"],
        result["seed_community_inserted"],
        result["skipped_low_quality"],
        result["skipped_duplicate"],
        result["skipped_fresh_source"],
        len(result["errors"]),
    )
    return result
