import hashlib
import json
import sqlite3
from datetime import datetime
from html import unescape
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from modules.storage.sqlite_store import get_db_path


def _utc_now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _db_conn():
    path = get_db_path()
    con = sqlite3.connect(path, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    return con


def _status_from_trust(trust: float) -> str:
    if trust >= 0.75:
        return "trusted"
    if trust >= 0.55:
        return "validated"
    return "raw"


def _content_hash(title: str, content: str, source_url: str) -> str:
    payload = f"{title}\n{content}\n{source_url}".encode("utf-8", errors="ignore")
    return hashlib.sha256(payload).hexdigest()


def _normalize_source_url(url: str) -> str:
    u = unescape((url or "").strip())
    if not u:
        return ""
    if u.startswith("//"):
        u = "https:" + u
    elif u.startswith("/"):
        u = "https://duckduckgo.com" + u
    try:
        parsed = urlparse(u)
        host = (parsed.netloc or "").lower()
        if host.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
            qs = parse_qs(parsed.query or "")
            uddg = (qs.get("uddg") or [""])[0].strip()
            if uddg:
                return unescape(uddg)
    except Exception:
        return u
    return u


def ensure_schema() -> None:
    con = _db_conn()
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS programming_knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                tags TEXT,
                source TEXT,
                source_url TEXT,
                quality REAL DEFAULT 0.5,
                status TEXT DEFAULT 'raw',
                trust_score REAL DEFAULT 0.3,
                usage_count INTEGER DEFAULT 0,
                last_validated_at TEXT,
                last_used_at TEXT,
                content_hash TEXT UNIQUE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        cols = {r[1] for r in con.execute("PRAGMA table_info(programming_knowledge);").fetchall()}
        if "status" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN status TEXT DEFAULT 'raw';")
        if "trust_score" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN trust_score REAL DEFAULT 0.3;")
        if "usage_count" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN usage_count INTEGER DEFAULT 0;")
        if "last_validated_at" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN last_validated_at TEXT;")
        if "last_used_at" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN last_used_at TEXT;")
        if "category" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN category TEXT DEFAULT 'external_doc';")
        if "language" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN language TEXT DEFAULT 'python';")
        if "verified_pass" not in cols:
            con.execute("ALTER TABLE programming_knowledge ADD COLUMN verified_pass INTEGER DEFAULT 0;")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pk_topic ON programming_knowledge(topic);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pk_updated ON programming_knowledge(updated_at DESC);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pk_status ON programming_knowledge(status);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pk_trust ON programming_knowledge(trust_score DESC);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pk_category ON programming_knowledge(category);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pk_language ON programming_knowledge(language);")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS programming_source_eval_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL,
                language TEXT NOT NULL,
                engine TEXT NOT NULL,
                passed INTEGER NOT NULL,
                delta REAL NOT NULL,
                details_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(item_id) REFERENCES programming_knowledge(id)
            );
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS programming_trust_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL,
                old_trust REAL NOT NULL,
                new_trust REAL NOT NULL,
                old_status TEXT NOT NULL,
                new_status TEXT NOT NULL,
                reason TEXT,
                details_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(item_id) REFERENCES programming_knowledge(id)
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_pser_item ON programming_source_eval_runs(item_id, created_at DESC);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pth_item ON programming_trust_history(item_id, created_at DESC);")
        con.commit()
    finally:
        con.close()


def upsert_item(
    *,
    topic: str,
    title: str,
    content: str,
    tags: Optional[str] = None,
    source: str = "manual",
    source_url: Optional[str] = None,
    quality: float = 0.5,
    status: str = "raw",
    trust_score: float = 0.3,
    category: str = "external_doc",
    language: str = "python",
    verified_pass: int = 0,
) -> Dict[str, Any]:
    ensure_schema()
    topic_v = (topic or "programming").strip() or "programming"
    title_v = (title or "").strip()
    content_v = (content or "").strip()
    source_url_v = _normalize_source_url((source_url or "").strip())
    tags_v = (tags or "").strip() or None
    source_v = (source or "manual").strip() or "manual"
    status_v = (status or "raw").strip().lower() or "raw"
    category_v = (category or "external_doc").strip().lower() or "external_doc"
    language_v = (language or "python").strip().lower() or "python"
    verified_v = 1 if bool(verified_pass) else 0
    now = _utc_now()

    if not title_v or not content_v:
        return {"ok": False, "error": "title and content are required"}

    try:
        q = float(quality)
    except Exception:
        q = 0.5
    q = max(0.0, min(1.0, q))
    try:
        ts = float(trust_score)
    except Exception:
        ts = 0.3
    ts = max(0.0, min(1.0, ts))
    h = _content_hash(title_v, content_v, source_url_v)

    con = _db_conn()
    try:
        con.execute(
            """
            INSERT INTO programming_knowledge(
                topic, title, content, tags, source, source_url, quality, status, trust_score,
                category, language, verified_pass, content_hash, created_at, updated_at, last_validated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(content_hash) DO UPDATE SET
                topic=excluded.topic,
                tags=excluded.tags,
                source=excluded.source,
                source_url=excluded.source_url,
                quality=excluded.quality,
                status=excluded.status,
                trust_score=excluded.trust_score,
                category=excluded.category,
                language=excluded.language,
                verified_pass=excluded.verified_pass,
                updated_at=excluded.updated_at;
            """,
            (
                topic_v, title_v, content_v, tags_v, source_v, source_url_v or None,
                q, status_v, ts, category_v, language_v, verified_v, h, now, now,
                now if status_v in {"validated", "trusted"} else None
            ),
        )
        con.commit()
        row = con.execute(
            """
            SELECT id, topic, title, content, tags, source, source_url, quality, status, trust_score, category, language, verified_pass, usage_count, created_at, updated_at
            FROM programming_knowledge
            WHERE content_hash = ?
            LIMIT 1;
            """,
            (h,),
        ).fetchone()
        return {"ok": True, "item": dict(row) if row else {}}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        con.close()


def get_items_by_category(
    *,
    category: Optional[str] = None,
    language: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    ensure_schema()
    con = _db_conn()
    try:
        conditions = []
        params = []
        if category and category.strip():
            conditions.append("category = ?")
            params.append(category.strip().lower())
        if language and language.strip() and language.strip().lower() != "all":
            conditions.append("(language = ? OR language = 'all')")
            params.append(language.strip().lower())
        if search and search.strip():
            s = f"%{search.strip()}%"
            conditions.append("(title LIKE ? OR content LIKE ? OR tags LIKE ?)")
            params.extend([s, s, s])

        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        sql = f"""
            SELECT id, topic, title, content, tags, source, source_url, quality, status, trust_score, category, language, verified_pass, usage_count, created_at, updated_at
            FROM programming_knowledge
            {where_clause}
            ORDER BY verified_pass DESC, trust_score DESC, updated_at DESC
            LIMIT ?;
        """
        params.append(max(1, min(int(limit or 50), 500)))

        rows = con.execute(sql, params).fetchall()
        items = [dict(r) for r in rows]
        return {"ok": True, "items": items, "count": len(items)}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "items": [], "count": 0}
    finally:
        con.close()


def delete_item(item_id: int) -> Dict[str, Any]:
    ensure_schema()
    con = _db_conn()
    try:
        con.execute("DELETE FROM programming_knowledge WHERE id = ?;", (item_id,))
        con.commit()
        return {"ok": True, "item_id": item_id}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        con.close()


def search_items(query: str, topic: Optional[str] = None, limit: int = 50) -> Dict[str, Any]:
    ensure_schema()
    q = (query or "").strip()
    lim = max(1, min(int(limit or 50), 500))
    topic_v = (topic or "").strip() or None
    like = f"%{q}%"

    con = _db_conn()
    try:
        if topic_v and q:
            rows = con.execute(
                """
                SELECT id, topic, title, content, tags, source, source_url, quality, status, trust_score, usage_count, created_at, updated_at
                FROM programming_knowledge
                WHERE topic = ?
                  AND (title LIKE ? OR content LIKE ? OR tags LIKE ?)
                ORDER BY trust_score DESC, updated_at DESC
                LIMIT ?;
                """,
                (topic_v, like, like, like, lim),
            ).fetchall()
        elif topic_v and not q:
            rows = con.execute(
                """
                SELECT id, topic, title, content, tags, source, source_url, quality, status, trust_score, usage_count, created_at, updated_at
                FROM programming_knowledge
                WHERE topic = ?
                ORDER BY trust_score DESC, updated_at DESC
                LIMIT ?;
                """,
                (topic_v, lim),
            ).fetchall()
        elif q:
            rows = con.execute(
                """
                SELECT id, topic, title, content, tags, source, source_url, quality, status, trust_score, usage_count, created_at, updated_at
                FROM programming_knowledge
                WHERE (topic LIKE ? OR title LIKE ? OR content LIKE ? OR tags LIKE ?)
                ORDER BY trust_score DESC, updated_at DESC
                LIMIT ?;
                """,
                (like, like, like, like, lim),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT id, topic, title, content, tags, source, source_url, quality, status, trust_score, usage_count, created_at, updated_at
                FROM programming_knowledge
                ORDER BY trust_score DESC, updated_at DESC
                LIMIT ?;
                """,
                (lim,),
            ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows], "count": len(rows)}
    finally:
        con.close()


def mark_used(item_id: int) -> Dict[str, Any]:
    ensure_schema()
    now = _utc_now()
    con = _db_conn()
    try:
        cur = con.execute(
            """
            UPDATE programming_knowledge
            SET usage_count = COALESCE(usage_count, 0) + 1,
                last_used_at = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (now, now, int(item_id)),
        )
        con.commit()
        return {"ok": cur.rowcount > 0}
    finally:
        con.close()


def list_recent(limit: int = 50) -> Dict[str, Any]:
    ensure_schema()
    lim = max(1, min(int(limit or 50), 500))
    con = _db_conn()
    try:
        rows = con.execute(
            """
            SELECT id, topic, title, source, source_url, status, trust_score, usage_count, created_at, updated_at
            FROM programming_knowledge
            ORDER BY updated_at DESC
            LIMIT ?;
            """,
            (lim,),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows], "count": len(rows)}
    finally:
        con.close()


def normalize_websearch_source_urls(limit: int = 2000) -> Dict[str, Any]:
    ensure_schema()
    lim = max(1, min(int(limit or 2000), 20000))
    con = _db_conn()
    try:
        rows = con.execute(
            """
            SELECT id, source_url
            FROM programming_knowledge
            WHERE source = 'websearch'
              AND source_url IS NOT NULL
              AND source_url != ''
            ORDER BY updated_at DESC
            LIMIT ?;
            """,
            (lim,),
        ).fetchall()

        checked = 0
        changed = 0
        for r in rows:
            checked += 1
            item_id = int(r["id"])
            old_url = (r["source_url"] or "").strip()
            new_url = _normalize_source_url(old_url)
            if not new_url or new_url == old_url:
                continue
            con.execute(
                """
                UPDATE programming_knowledge
                SET source_url = ?, updated_at = ?
                WHERE id = ?;
                """,
                (new_url, _utc_now(), item_id),
            )
            changed += 1

        con.commit()
        return {"ok": True, "checked": checked, "updated": changed}
    finally:
        con.close()


def get_item_by_source_url(source_url: str) -> Dict[str, Any] | None:
    ensure_schema()
    url = _normalize_source_url((source_url or "").strip())
    if not url:
        return None
    con = _db_conn()
    try:
        row = con.execute(
            """
            SELECT id, topic, title, source, source_url, status, trust_score, quality, usage_count, created_at, updated_at
            FROM programming_knowledge
            WHERE source_url = ?
            ORDER BY updated_at DESC
            LIMIT 1;
            """,
            (url,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def get_items_by_ids(item_ids: List[int]) -> Dict[str, Any]:
    ensure_schema()
    clean_ids = []
    for item_id in (item_ids or []):
        try:
            iv = int(item_id)
        except Exception:
            continue
        if iv > 0:
            clean_ids.append(iv)
    clean_ids = sorted(set(clean_ids))
    if not clean_ids:
        return {"ok": True, "items": [], "count": 0}

    placeholders = ",".join(["?"] * len(clean_ids))
    order_case = " ".join([f"WHEN ? THEN {idx}" for idx, _ in enumerate(clean_ids, start=1)])
    con = _db_conn()
    try:
        rows = con.execute(
            f"""
            SELECT id, topic, title, content, tags, source, source_url, quality, status, trust_score,
                   usage_count, last_validated_at, last_used_at, created_at, updated_at
            FROM programming_knowledge
            WHERE id IN ({placeholders})
            ORDER BY CASE id {order_case} ELSE 999999 END;
            """,
            tuple(clean_ids + clean_ids),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows], "count": len(rows)}
    finally:
        con.close()


def get_latest_sandbox_eval_map(
    *,
    item_ids: List[int],
    languages: List[str] | None = None,
) -> Dict[str, Any]:
    ensure_schema()
    clean_ids = []
    for item_id in (item_ids or []):
        try:
            iv = int(item_id)
        except Exception:
            continue
        if iv > 0:
            clean_ids.append(iv)
    clean_ids = sorted(set(clean_ids))
    if not clean_ids:
        return {"ok": True, "items": {}}

    langs = []
    for language in (languages or []):
        raw = str(language or "").strip().lower()
        if raw and raw not in langs:
            langs.append(raw)

    item_placeholders = ",".join(["?"] * len(clean_ids))
    params: list[Any] = list(clean_ids)
    lang_sql = ""
    if langs:
        lang_placeholders = ",".join(["?"] * len(langs))
        lang_sql = f" AND language IN ({lang_placeholders})"
        params.extend(langs)

    con = _db_conn()
    try:
        rows = con.execute(
            f"""
            SELECT r.item_id, r.language, r.engine, r.passed, r.delta, r.details_json, r.created_at
            FROM programming_source_eval_runs r
            JOIN (
                SELECT item_id, MAX(id) AS max_id
                FROM programming_source_eval_runs
                WHERE item_id IN ({item_placeholders}) {lang_sql}
                GROUP BY item_id
            ) latest ON latest.max_id = r.id
            ORDER BY r.item_id ASC;
            """,
            tuple(params),
        ).fetchall()
        out: Dict[int, Dict[str, Any]] = {}
        for r in rows:
            details = {}
            raw = r["details_json"]
            if isinstance(raw, str) and raw:
                try:
                    details = json.loads(raw)
                except Exception:
                    details = {}
            out[int(r["item_id"])] = {
                "item_id": int(r["item_id"]),
                "language": str(r["language"] or ""),
                "engine": str(r["engine"] or ""),
                "passed": bool(r["passed"]),
                "delta": float(r["delta"] or 0.0),
                "created_at": r["created_at"],
                "details": details if isinstance(details, dict) else {},
            }
        return {"ok": True, "items": out}
    finally:
        con.close()


def apply_feedback_to_items(item_ids: List[int], delta: float) -> Dict[str, Any]:
    ensure_schema()
    clean_ids = []
    for item_id in (item_ids or []):
        try:
            iv = int(item_id)
        except Exception:
            continue
        if iv > 0:
            clean_ids.append(iv)
    clean_ids = sorted(set(clean_ids))
    if not clean_ids:
        return {"ok": True, "updated": 0, "items": []}

    try:
        d = float(delta)
    except Exception:
        d = 0.0
    d = max(-0.5, min(0.5, d))

    now = _utc_now()
    placeholders = ",".join(["?"] * len(clean_ids))
    con = _db_conn()
    try:
        rows = con.execute(
            f"""
            SELECT id, trust_score, status
            FROM programming_knowledge
            WHERE id IN ({placeholders});
            """,
            tuple(clean_ids),
        ).fetchall()

        updates = []
        for r in rows:
            old_trust = float(r["trust_score"] or 0.0)
            new_trust = max(0.0, min(1.0, old_trust + d))
            if new_trust >= 0.75:
                new_status = "trusted"
            elif new_trust >= 0.55:
                new_status = "validated"
            else:
                new_status = "raw"

            con.execute(
                """
                UPDATE programming_knowledge
                SET trust_score = ?,
                    status = ?,
                    updated_at = ?,
                    last_validated_at = CASE
                        WHEN ? IN ('validated', 'trusted') THEN ?
                        ELSE last_validated_at
                    END
                WHERE id = ?;
                """,
                (new_trust, new_status, now, new_status, now, int(r["id"])),
            )
            updates.append(
                {
                    "id": int(r["id"]),
                    "old_trust": old_trust,
                    "new_trust": new_trust,
                    "old_status": str(r["status"] or "raw"),
                    "new_status": new_status,
                }
            )

        con.commit()
        return {"ok": True, "updated": len(updates), "items": updates}
    finally:
        con.close()


def apply_sandbox_eval_result(
    *,
    item_id: int,
    language: str,
    engine: str,
    passed: bool,
    delta: float,
    reason: str = "sandbox_eval",
    details: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    ensure_schema()
    now = _utc_now()
    iv = int(item_id or 0)
    if iv <= 0:
        return {"ok": False, "error": "invalid item_id"}

    try:
        d = float(delta)
    except Exception:
        d = 0.0
    d = max(-0.20, min(0.20, d))

    con = _db_conn()
    try:
        row = con.execute(
            """
            SELECT id, trust_score, status
            FROM programming_knowledge
            WHERE id = ?
            LIMIT 1;
            """,
            (iv,),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "item not found"}

        old_trust = float(row["trust_score"] or 0.0)
        old_status = str(row["status"] or "raw").lower()
        new_trust = max(0.0, min(1.0, old_trust + d))
        new_status = _status_from_trust(new_trust)
        details_json = json.dumps(details or {}, ensure_ascii=False)

        con.execute(
            """
            UPDATE programming_knowledge
            SET trust_score = ?,
                status = ?,
                updated_at = ?,
                last_validated_at = CASE
                    WHEN ? IN ('validated', 'trusted') THEN ?
                    ELSE last_validated_at
                END
            WHERE id = ?;
            """,
            (new_trust, new_status, now, new_status, now, iv),
        )
        con.execute(
            """
            INSERT INTO programming_source_eval_runs(item_id, language, engine, passed, delta, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                iv,
                (language or "").strip().lower() or "unknown",
                (engine or "").strip() or "sandbox",
                1 if passed else 0,
                d,
                details_json,
                now,
            ),
        )
        con.execute(
            """
            INSERT INTO programming_trust_history(item_id, old_trust, new_trust, old_status, new_status, reason, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (iv, old_trust, new_trust, old_status, new_status, (reason or "").strip() or "sandbox_eval", details_json, now),
        )
        con.commit()
        return {
            "ok": True,
            "item_id": iv,
            "old_trust": old_trust,
            "new_trust": new_trust,
            "old_status": old_status,
            "new_status": new_status,
            "delta": d,
            "passed": bool(passed),
        }
    finally:
        con.close()


def list_sandbox_eval_runs(
    *,
    language: str | None = None,
    item_id: int | None = None,
    limit: int = 100,
) -> Dict[str, Any]:
    ensure_schema()
    lim = max(1, min(int(limit or 100), 1000))
    where = []
    params: list[Any] = []

    lang = (language or "").strip().lower()
    if lang:
        where.append("r.language = ?")
        params.append(lang)

    if item_id is not None:
        try:
            iv = int(item_id)
        except Exception:
            return {"ok": False, "error": "item_id must be an integer"}
        if iv > 0:
            where.append("r.item_id = ?")
            params.append(iv)

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    con = _db_conn()
    try:
        rows = con.execute(
            f"""
            SELECT
                r.id, r.item_id, r.language, r.engine, r.passed, r.delta, r.details_json, r.created_at,
                k.title, k.topic, k.source, k.source_url, k.trust_score, k.status
            FROM programming_source_eval_runs r
            JOIN programming_knowledge k ON k.id = r.item_id
            {where_sql}
            ORDER BY r.id DESC
            LIMIT ?;
            """,
            tuple(params + [lim]),
        ).fetchall()

        out = []
        for r in rows:
            d = dict(r)
            raw = d.get("details_json")
            if isinstance(raw, str) and raw:
                try:
                    d["details"] = json.loads(raw)
                except Exception:
                    d["details"] = {}
            else:
                d["details"] = {}
            d.pop("details_json", None)
            d["failure_class"] = str((d.get("details") or {}).get("failure_class") or "")
            d["passed"] = bool(d.get("passed"))
            out.append(d)
        return {"ok": True, "items": out, "count": len(out)}
    finally:
        con.close()


def get_sandbox_eval_summary(*, limit: int = 20) -> Dict[str, Any]:
    ensure_schema()
    lim = max(1, min(int(limit or 20), 200))
    con = _db_conn()
    try:
        rows = con.execute(
            """
            SELECT
                language,
                COUNT(*) AS runs,
                SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) AS passed_runs,
                AVG(delta) AS avg_delta,
                MAX(created_at) AS last_run_at
            FROM programming_source_eval_runs
            GROUP BY language
            ORDER BY runs DESC, last_run_at DESC
            LIMIT ?;
            """,
            (lim,),
        ).fetchall()
        items = []
        for r in rows:
            runs = int(r["runs"] or 0)
            passed_runs = int(r["passed_runs"] or 0)
            pass_rate = (float(passed_runs) / float(runs)) if runs > 0 else 0.0
            lang = str(r["language"] or "")
            frows = con.execute(
                """
                SELECT details_json
                FROM programming_source_eval_runs
                WHERE language = ?
                ORDER BY id DESC
                LIMIT 50;
                """,
                (lang,),
            ).fetchall()
            failure_mix: Dict[str, int] = {}
            for fr in frows:
                raw = fr["details_json"]
                if not isinstance(raw, str) or not raw:
                    continue
                try:
                    details = json.loads(raw)
                except Exception:
                    details = {}
                cls = str(details.get("failure_class") or "").strip().lower()
                if cls:
                    failure_mix[cls] = int(failure_mix.get(cls) or 0) + 1
            items.append(
                {
                    "language": lang,
                    "runs": runs,
                    "passed_runs": passed_runs,
                    "pass_rate": pass_rate,
                    "avg_delta": float(r["avg_delta"] or 0.0),
                    "last_run_at": r["last_run_at"],
                    "failure_mix": failure_mix,
                }
            )
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def list_trust_history(*, item_id: int | None = None, limit: int = 100) -> Dict[str, Any]:
    ensure_schema()
    lim = max(1, min(int(limit or 100), 1000))
    where = []
    params: list[Any] = []
    if item_id is not None:
        try:
            iv = int(item_id)
        except Exception:
            return {"ok": False, "error": "item_id must be an integer"}
        if iv > 0:
            where.append("h.item_id = ?")
            params.append(iv)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    con = _db_conn()
    try:
        rows = con.execute(
            f"""
            SELECT
                h.id, h.item_id, h.old_trust, h.new_trust, h.old_status, h.new_status, h.reason, h.details_json, h.created_at,
                k.title, k.topic, k.source, k.source_url
            FROM programming_trust_history h
            JOIN programming_knowledge k ON k.id = h.item_id
            {where_sql}
            ORDER BY h.id DESC
            LIMIT ?;
            """,
            tuple(params + [lim]),
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            raw = d.get("details_json")
            if isinstance(raw, str) and raw:
                try:
                    d["details"] = json.loads(raw)
                except Exception:
                    d["details"] = {}
            else:
                d["details"] = {}
            d.pop("details_json", None)
            items.append(d)
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def reset_language_trust(
    *,
    language: str,
    floor: float = 0.5,
    clear_eval_runs: bool = False,
) -> Dict[str, Any]:
    ensure_schema()
    lang = (language or "").strip().lower()
    if not lang:
        return {"ok": False, "error": "language is required"}
    try:
        floor_v = float(floor)
    except Exception:
        floor_v = 0.5
    floor_v = max(0.0, min(1.0, floor_v))

    con = _db_conn()
    now = _utc_now()
    try:
        ids_rows = con.execute(
            """
            SELECT DISTINCT item_id
            FROM programming_source_eval_runs
            WHERE language = ?;
            """,
            (lang,),
        ).fetchall()
        item_ids = [int(r["item_id"]) for r in ids_rows if int(r["item_id"] or 0) > 0]

        # fallback: if no eval runs exist yet, use topic-language mapping
        if not item_ids:
            topic_rows = con.execute(
                """
                SELECT id
                FROM programming_knowledge
                WHERE lower(topic) = ?;
                """,
                (lang,),
            ).fetchall()
            item_ids = [int(r["id"]) for r in topic_rows if int(r["id"] or 0) > 0]

        item_ids = sorted(set(item_ids))
        if not item_ids:
            return {"ok": True, "language": lang, "updated": 0, "cleared_eval_runs": 0, "items": []}

        placeholders = ",".join(["?"] * len(item_ids))
        rows = con.execute(
            f"""
            SELECT id, trust_score, quality, status
            FROM programming_knowledge
            WHERE id IN ({placeholders});
            """,
            tuple(item_ids),
        ).fetchall()

        updates = []
        for r in rows:
            iv = int(r["id"])
            old_trust = float(r["trust_score"] or 0.0)
            quality = float(r["quality"] or 0.0)
            old_status = str(r["status"] or "raw").lower()
            new_trust = max(0.0, min(1.0, max(quality, floor_v)))
            new_status = _status_from_trust(new_trust)
            details_json = json.dumps(
                {
                    "language": lang,
                    "floor": floor_v,
                    "quality": quality,
                    "strategy": "max(quality, floor)",
                },
                ensure_ascii=False,
            )
            con.execute(
                """
                UPDATE programming_knowledge
                SET trust_score = ?,
                    status = ?,
                    updated_at = ?,
                    last_validated_at = CASE
                        WHEN ? IN ('validated', 'trusted') THEN ?
                        ELSE last_validated_at
                    END
                WHERE id = ?;
                """,
                (new_trust, new_status, now, new_status, now, iv),
            )
            con.execute(
                """
                INSERT INTO programming_trust_history(item_id, old_trust, new_trust, old_status, new_status, reason, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (iv, old_trust, new_trust, old_status, new_status, "language_trust_reset", details_json, now),
            )
            updates.append(
                {
                    "item_id": iv,
                    "old_trust": old_trust,
                    "new_trust": new_trust,
                    "old_status": old_status,
                    "new_status": new_status,
                }
            )

        cleared = 0
        if clear_eval_runs:
            cur = con.execute(
                """
                DELETE FROM programming_source_eval_runs
                WHERE language = ?;
                """,
                (lang,),
            )
            cleared = int(cur.rowcount or 0)

        con.commit()
        return {
            "ok": True,
            "language": lang,
            "updated": len(updates),
            "cleared_eval_runs": cleared,
            "floor": floor_v,
            "items": updates,
        }
    finally:
        con.close()
