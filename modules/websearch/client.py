# modules/websearch/client.py
"""
Phoenix Autonomous Web Search Engine
Bietet schnelle, bot-sichere und zuverlässige Websuchen über offizielle JSON-APIs
(DuckDuckGo Instant Answer, Wikipedia OpenSearch + Extracts, PyPI) mit Fallbacks.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Optional

import requests

try:
    from modules.logger import logger
except Exception:
    import logging
    logger = logging.getLogger("websearch_client")


USER_AGENT = "PhoenixAI/2.0 (local assistant; Windows NT 10.0; Win64; x64)"
DEFAULT_TIMEOUT = 8


def normalize_result_url(url: str) -> str:
    """Normalisiert eine URL, entfernt Tracking-Parameter und Fragmente."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlparse(raw)
        scheme = parsed.scheme or "https"
        netloc = parsed.netloc.lower()
        path = parsed.path or "/"
        return urllib.parse.urlunparse((scheme, netloc, path, "", "", ""))
    except Exception:
        return raw


def search_duckduckgo_instant(query: str) -> Optional[Dict[str, Any]]:
    """Fragt die offizielle DuckDuckGo Instant Answer API ab."""
    try:
        url = "https://api.duckduckgo.com/"
        params = {
            "q": query,
            "format": "json",
            "no_html": "1",
            "skip_disambig": "1",
        }
        r = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=DEFAULT_TIMEOUT)
        if r.status_code != 200:
            return None

        data = r.json()
        heading = data.get("Heading", "").strip()
        abstract = data.get("AbstractText", "").strip()
        source_url = data.get("AbstractURL", "").strip()

        items = []
        if abstract:
            items.append({
                "title": heading or query,
                "url": source_url or "https://duckduckgo.com",
                "snippet": abstract,
            })

        # Related Topics
        for topic in data.get("RelatedTopics", [])[:4]:
            if isinstance(topic, dict) and "Text" in topic and "FirstURL" in topic:
                items.append({
                    "title": topic.get("Text", "").split(" - ")[0][:60],
                    "url": topic.get("FirstURL", ""),
                    "snippet": topic.get("Text", "")[:250],
                })

        if items:
            return {
                "ok": True,
                "source": "DuckDuckGo",
                "query": query,
                "count": len(items),
                "items": items,
            }
        return None
    except Exception as exc:
        logger.debug("[websearch] duckduckgo instant failed: %s", exc)
        return None


def search_wikipedia(query: str, lang: str = "de", limit: int = 3) -> Optional[Dict[str, Any]]:
    """Sucht in der deutsch- oder englischsprachigen Wikipedia nach Enzyklopädie-Artikeln."""
    try:
        url = f"https://{lang}.wikipedia.org/w/api.php"
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": str(limit),
            "prop": "extracts|info",
            "exintro": "1",
            "explaintext": "1",
            "inprop": "url",
            "format": "json",
        }
        r = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=DEFAULT_TIMEOUT)
        if r.status_code != 200:
            return None

        data = r.json()
        pages = data.get("query", {}).get("pages", {})
        if not pages:
            return None

        items = []
        for pid, p in pages.items():
            title = p.get("title", "").strip()
            fullurl = p.get("fullurl", "")
            extract = p.get("extract", "").strip()
            if title and extract:
                items.append({
                    "title": title,
                    "url": fullurl,
                    "snippet": extract[:400],
                })

        if items:
            return {
                "ok": True,
                "source": f"Wikipedia ({lang.upper()})",
                "query": query,
                "count": len(items),
                "items": items,
            }
        return None
    except Exception as exc:
        logger.debug("[websearch] wikipedia (%s) failed: %s", lang, exc)
        return None


def search_pypi(package_name: str) -> Optional[Dict[str, Any]]:
    """Sucht nach Python-Bibliotheken auf PyPI."""
    clean_pkg = re.sub(r"[^a-zA-Z0-9_\-]", "", package_name.strip().lower())
    if not clean_pkg:
        return None
    try:
        url = f"https://pypi.org/pypi/{clean_pkg}/json"
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=DEFAULT_TIMEOUT)
        if r.status_code != 200:
            return None

        data = r.json()
        info = data.get("info", {})
        summary = info.get("summary", "")
        version = info.get("version", "")
        home_page = info.get("project_url") or info.get("home_page") or f"https://pypi.org/project/{clean_pkg}/"

        if summary:
            return {
                "ok": True,
                "source": "PyPI",
                "query": package_name,
                "count": 1,
                "items": [{
                    "title": f"{info.get('name', clean_pkg)} v{version}",
                    "url": home_page,
                    "snippet": f"Python Paket: {summary} (Aktuelle Version: {version}, Lizenz: {info.get('license', 'N/A')})",
                }]
            }
        return None
    except Exception as exc:
        logger.debug("[websearch] pypi failed: %s", exc)
        return None


def search_web(query: str, limit: int = 4, timeout_s: int = 10) -> Dict[str, Any]:
    """
    Universelle Phoenix-Websuche:
    Kombiniert Wikipedia (DE), DuckDuckGo und PyPI für maximale Relevanz ohne Captchas oder Bot-Sperren.
    """
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "Suchbegriff ist erforderlich.", "items": []}

    logger.info("[websearch] searching web | query=%r", q)
    all_items: List[Dict[str, Any]] = []
    used_sources: List[str] = []

    # 1. PyPI Check, falls nach einer Bibliothek gesucht wird
    if any(term in q.lower() for term in ["python", "pip", "bibliothek", "library", "paket", "package", "modul"]):
        words = [w for w in q.split() if w.lower() not in {"python", "pip", "bibliothek", "library", "paket", "modul", "was", "ist", "wie", "nutzt", "man"}]
        for w in words[:2]:
            pypi_res = search_pypi(w)
            if pypi_res and pypi_res.get("items"):
                all_items.extend(pypi_res["items"])
                used_sources.append("PyPI")
                break

    # 2. Wikipedia (Deutsch)
    wiki_de = search_wikipedia(q, lang="de", limit=limit)
    if wiki_de and wiki_de.get("items"):
        all_items.extend(wiki_de["items"])
        used_sources.append(wiki_de["source"])

    # 3. DuckDuckGo Instant Answer
    if len(all_items) < limit:
        ddg = search_duckduckgo_instant(q)
        if ddg and ddg.get("items"):
            all_items.extend(ddg["items"])
            used_sources.append("DuckDuckGo")

    # 4. Wikipedia (Englisch als Ergänzung, falls noch nicht genug)
    if len(all_items) < limit:
        wiki_en = search_wikipedia(q, lang="en", limit=2)
        if wiki_en and wiki_en.get("items"):
            all_items.extend(wiki_en["items"])
            used_sources.append(wiki_en["source"])

    # Deduplizieren nach URL
    unique_items: List[Dict[str, Any]] = []
    seen_urls = set()
    for it in all_items:
        u = it.get("url", "").lower()
        if u not in seen_urls:
            seen_urls.add(u)
            unique_items.append(it)
        if len(unique_items) >= limit:
            break

    if unique_items:
        source_str = ", ".join(dict.fromkeys(used_sources))
        logger.info("[websearch] found %d results via %s for %r", len(unique_items), source_str, q)
        return {
            "ok": True,
            "query": q,
            "count": len(unique_items),
            "items": unique_items,
            "source": source_str,
        }

    return {
        "ok": False,
        "query": q,
        "count": 0,
        "error": "Keine relevanten Webquellen gefunden.",
        "items": [],
    }
