import json
import os
import sqlite3
import time
from typing import Any, Dict, List, Optional

from modules.logger import logger


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def ensure_negative_patterns_schema(db_path: Optional[str] = None) -> None:
    path = db_path or _db_path()
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS negative_patterns (
                pattern_id TEXT PRIMARY KEY,
                target_file TEXT NOT NULL,
                pattern_signature TEXT NOT NULL,
                error_class TEXT NOT NULL,
                rollback_reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_neg_pat_file ON negative_patterns(target_file);")
        con.commit()
    finally:
        con.close()


def record_negative_pattern(*, target_file: str, pattern_signature: str, error_class: str, rollback_reason: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    ensure_negative_patterns_schema(db_path)
    path = db_path or _db_path()
    import uuid
    pattern_id = str(uuid.uuid4())
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            INSERT INTO negative_patterns (pattern_id, target_file, pattern_signature, error_class, rollback_reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (pattern_id, str(target_file).strip(), str(pattern_signature).strip(), str(error_class).strip(), str(rollback_reason).strip(), now),
        )
        con.commit()
        logger.info("[negative_patterns] Recorded failure pattern | id=%s file=%s err=%s", pattern_id, target_file, error_class)
        return {"ok": True, "pattern_id": pattern_id, "target_file": target_file}
    finally:
        con.close()


def check_negative_patterns(*, target_file: str, proposed_code: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    ensure_negative_patterns_schema(db_path)
    path = db_path or _db_path()
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM negative_patterns WHERE target_file = ?;", (str(target_file).strip(),)).fetchall()
        matches = []
        for row in rows:
            sig = str(row["pattern_signature"] or "").strip()
            if sig and sig in proposed_code:
                matches.append(dict(row))
        
        has_match = len(matches) > 0
        if has_match:
            logger.warning("[negative_patterns] Blocked code proposal matching past failure | file=%s matches=%d", target_file, len(matches))
        return {"ok": True, "blocked": has_match, "match_count": len(matches), "matches": matches}
    finally:
        con.close()
