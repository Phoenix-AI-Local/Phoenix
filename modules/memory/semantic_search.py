"""
Zero-Dependency Local Semantic & Fuzzy Memory Search (CPU, < 2ms, 0 MB VRAM).

Combines:
1. German + English lightweight stemming & umlaut folding
2. Character 3-gram / 4-gram TF-IDF cosine similarity (handles German compound words & typos)
3. Bidirectional German/English concept & synonym expansion (Hardware, Coding, RPG, Memory, Remote)
4. Exact key/title match boost
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Callable, Dict, Iterable, List, Sequence, Set, Tuple

_STOPWORDS: Set[str] = {
    "und", "oder", "aber", "der", "die", "das", "ein", "eine", "einen", "einem", "einer", "eines",
    "ich", "du", "er", "sie", "es", "wir", "ihr", "mir", "dir", "dich", "mich", "sich", "uns",
    "ist", "sind", "war", "waren", "hat", "habe", "hast", "haben", "kann", "kannst", "soll",
    "mit", "von", "fuer", "fur", "auf", "aus", "bei", "nach", "ueber", "uber", "unter", "zum",
    "zur", "den", "dem", "des", "wie", "was", "wer", "wo", "wann", "warum", "bitte", "mal",
    "noch", "nochmal", "jetzt", "hier", "dort", "dann", "wenn", "weil", "dass", "auch", "nicht",
    "the", "and", "for", "with", "that", "this", "are", "you", "your", "from", "have", "has",
    "what", "when", "where", "why", "how", "can", "will", "just", "more", "some", "about",
}

# Concept groups: any token in a group expands lightly to the group's canonical concept tag
_CONCEPT_GROUPS: Dict[str, Tuple[str, ...]] = {
    "concept_pc": ("pc", "rechner", "computer", "desktop", "workstation", "hardware", "system", "maschine"),
    "concept_gpu": ("gpu", "grafikkarte", "vram", "radeon", "rx9060", "nvidia", "rtx", "vulkan", "cuda", "offload", "ncmoe"),
    "concept_cpu": ("cpu", "prozessor", "ryzen", "intel", "ram", "ddr4", "ddr5", "arbeitsspeicher"),
    "concept_llm": ("llm", "modell", "model", "gguf", "qwen", "gemma", "llama", "mistral", "deepseek", "llama-server", "kontext", "ctx", "token"),
    "concept_memory": ("gedaechtnis", "gedachtnis", "memory", "erinnerung", "erinnern", "merk", "fakt", "fakten", "verlauf", "historie", "chronik", "kompakt"),
    "concept_code": ("code", "programm", "skript", "script", "python", "flask", "html", "css", "javascript", "bug", "fehler", "fix", "patch", "refactor", "git", "repo", "github"),
    "concept_game": ("spiel", "game", "gamedev", "blender", "3d", "mesh", "textur", "sprite", "threejs", "canvas", "unity", "unreal"),
    "concept_remote": ("handy", "smartphone", "mobil", "mobile", "unterwegs", "wlan", "vpn", "tailscale", "wireguard", "fritzbox", "remote", "server"),
    "concept_weapon": ("schwert", "klinge", "waffe", "dolch", "bogen", "axt", "speer", "ruestung", "schild", "master", "teacher"),
    "concept_magic": ("magie", "zauber", "mana", "siegel", "aura", "fluch", "beschwoerung", "ritual", "energie", "skill", "faehigkeit"),
    "concept_dragon": ("drache", "drachen", "schuppen", "fluegel", "feuer", "atem", "riesig", "urgewalt", "monster", "bestie"),
    "concept_place": ("ort", "stadt", "dorf", "burg", "schloss", "taverne", "wald", "berg", "hoehle", "ruine", "tempel", "karte", "map", "welt", "raum", "gebaeude"),
    "concept_person": ("charakter", "npc", "begleiter", "freund", "feind", "gegner", "koenig", "gilde", "abenteurer", "gruppe", "party"),
}

_TOKEN_TO_CONCEPTS: Dict[str, List[str]] = {}
for _cid, _words in _CONCEPT_GROUPS.items():
    for _w in _words:
        _TOKEN_TO_CONCEPTS.setdefault(_w, []).append(_cid)


def _fold_text(text: str) -> str:
    s = str(text or "").lower()
    s = (
        s.replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
    )
    return s


def _light_stem(tok: str) -> str:
    if len(tok) <= 4:
        return tok
    for suf in ("ungen", "heiten", "keiten", "ieren", "ische", "ischen", "ischer", "ung", "heit", "keit", "tion", "ment", "ing", "ern", "est", "end", "ten", "en", "er", "es", "ed", "st", "te"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            return tok[: -len(suf)]
    return tok


def _extract_features(text: str) -> Tuple[Counter, Set[str]]:
    """Extracts weighted word stems + concept tags + char 3/4-grams for semantic/fuzzy matching."""
    folded = _fold_text(text)
    raw_tokens = re.findall(r"[a-z0-9]{2,}", folded)
    feats: Counter = Counter()
    raw_set: Set[str] = set()

    for tok in raw_tokens:
        if tok in _STOPWORDS or len(tok) < 2:
            continue
        raw_set.add(tok)
        stem = _light_stem(tok)
        feats[f"w:{tok}"] += 2.2
        if stem != tok:
            feats[f"s:{stem}"] += 1.6

        # Concept expansion (direct or prefix match for German compounds like "grafikkarte" -> "grafik")
        matched_concepts = _TOKEN_TO_CONCEPTS.get(tok) or _TOKEN_TO_CONCEPTS.get(stem)
        if matched_concepts:
            for cid in matched_concepts:
                feats[cid] += 2.2
        elif len(tok) >= 6:
            for c_word, c_ids in _TOKEN_TO_CONCEPTS.items():
                if len(c_word) >= 4 and c_word in tok:
                    for cid in c_ids:
                        feats[cid] += 1.8

        # Char n-grams for compound words & typo resilience
        if len(tok) >= 4:
            padded = f"^{tok}$"
            for i in range(len(padded) - 2):
                feats[f"g3:{padded[i:i+3]}"] += 0.35
            if len(tok) >= 5:
                for i in range(len(padded) - 3):
                    feats[f"g4:{padded[i:i+4]}"] += 0.45

    return feats, raw_set


def _cosine(a: Counter, b: Counter, idf: Dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for k, va in a.items():
        w = idf.get(k, 1.0)
        wa = va * w
        norm_a += wa * wa
        vb = b.get(k)
        if vb:
            dot += wa * (vb * w)
    if dot <= 0.0:
        return 0.0
    for k, vb in b.items():
        w = idf.get(k, 1.0)
        wb = vb * w
        norm_b += wb * wb
    denom = math.sqrt(norm_a * norm_b)
    return (dot / denom) if denom > 0.0 else 0.0


def rank_candidates(
    query: str,
    candidates: Sequence[Any],
    *,
    text_fn: Callable[[Any], str],
    title_fn: Callable[[Any], str] | None = None,
    limit: int = 12,
    min_score: float = 0.06,
) -> List[Tuple[float, Any]]:
    """Ranks arbitrary items by semantic/fuzzy similarity against `query` (0 VRAM, <2ms)."""
    q_feats, q_raw = _extract_features(query)
    if not q_feats or not candidates:
        return []

    doc_feats: List[Tuple[Any, Counter, Set[str], str]] = []
    df: Counter = Counter()
    for item in candidates:
        txt = text_fn(item) or ""
        ttl = (title_fn(item) or "") if title_fn else ""
        combined = f"{ttl} {ttl} {txt}".strip()
        f, rset = _extract_features(combined)
        if not f:
            continue
        doc_feats.append((item, f, rset, _fold_text(ttl)))
        for k in f.keys():
            df[k] += 1

    n_docs = max(1, len(doc_feats))
    idf: Dict[str, float] = {
        k: (math.log((n_docs + 1.0) / (cnt + 1.0)) + 1.0)
        for k, cnt in df.items()
    }

    scored: List[Tuple[float, Any]] = []
    for item, f, rset, ttl_low in doc_feats:
        sim = _cosine(q_feats, f, idf)
        # Mild boost for exact token / title hits
        exact_hits = len(q_raw & rset)
        title_hits = sum(1 for tok in q_raw if len(tok) >= 3 and tok in ttl_low)
        score = sim + (0.08 * min(exact_hits, 4)) + (0.14 * min(title_hits, 3))
        if score >= min_score:
            scored.append((round(score, 4), item))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[: max(1, int(limit))]
