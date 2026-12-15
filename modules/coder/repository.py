import os
import sqlite3
from typing import Dict, List, Optional


def db_path(assistant_root: str) -> str:
    return os.path.join(assistant_root, "data", "phoenix.db")


def ensure_workflow_tables(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS coder_proposals (
                proposal_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                file_path TEXT NOT NULL,
                find_text TEXT NOT NULL,
                replace_text TEXT NOT NULL,
                expected_count INTEGER,
                replacements INTEGER,
                diff TEXT,
                created_at TEXT NOT NULL,
                created_by TEXT,
                note TEXT,
                approval_token_hash TEXT NOT NULL,
                approved_at TEXT,
                approved_by TEXT,
                applied_at TEXT,
                applied_by TEXT,
                apply_ok INTEGER,
                apply_error TEXT,
                verify_ok INTEGER,
                verify_report TEXT
            );
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS coder_audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                proposal_id TEXT,
                event_type TEXT NOT NULL,
                actor TEXT,
                payload TEXT
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_coder_proposals_status ON coder_proposals(status);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_coder_audit_proposal ON coder_audit_events(proposal_id);")
        con.commit()
    finally:
        con.close()


def insert_proposal(
    *,
    path: str,
    proposal_id: str,
    file_path: str,
    find_text: str,
    replace_text: str,
    expected_count: Optional[int],
    replacements: int,
    diff: str,
    created_at: str,
    created_by: str,
    note: str,
    approval_token_hash: str,
) -> None:
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            INSERT INTO coder_proposals(
                proposal_id, status, file_path, find_text, replace_text, expected_count,
                replacements, diff, created_at, created_by, note, approval_token_hash
            )
            VALUES (?, 'proposed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                proposal_id,
                file_path,
                find_text,
                replace_text,
                expected_count,
                replacements,
                diff,
                created_at,
                created_by,
                note,
                approval_token_hash,
            ),
        )
        con.commit()
    finally:
        con.close()


def load_proposal_row(path: str, proposal_id: str) -> Optional[Dict]:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            "SELECT * FROM coder_proposals WHERE proposal_id = ? LIMIT 1;",
            (proposal_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def list_proposals(path: str, status: Optional[str], limit: int) -> List[Dict]:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        if status:
            rows = con.execute(
                """
                SELECT proposal_id, status, file_path, replacements, created_at, created_by, approved_at, applied_at
                FROM coder_proposals
                WHERE status = ?
                ORDER BY created_at DESC
                LIMIT ?;
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT proposal_id, status, file_path, replacements, created_at, created_by, approved_at, applied_at
                FROM coder_proposals
                ORDER BY created_at DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def set_proposal_approved(path: str, proposal_id: str, approved_at: str, approved_by: str) -> None:
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            UPDATE coder_proposals
            SET status='approved', approved_at=?, approved_by=?
            WHERE proposal_id=?;
            """,
            (approved_at, approved_by, proposal_id),
        )
        con.commit()
    finally:
        con.close()


def set_proposal_applied(
    *,
    path: str,
    proposal_id: str,
    status: str,
    applied_at: str,
    applied_by: str,
    apply_ok: int,
    apply_error: Optional[str],
    verify_ok: int,
    verify_report_json: str,
) -> None:
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            UPDATE coder_proposals
            SET status=?, applied_at=?, applied_by=?, apply_ok=?, apply_error=?, verify_ok=?, verify_report=?
            WHERE proposal_id=?;
            """,
            (
                status,
                applied_at,
                applied_by,
                apply_ok,
                apply_error,
                verify_ok,
                verify_report_json,
                proposal_id,
            ),
        )
        con.commit()
    finally:
        con.close()


def list_audit_rows(path: str, proposal_id: Optional[str], limit: int) -> List[Dict]:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        if proposal_id:
            rows = con.execute(
                """
                SELECT id, ts, proposal_id, event_type, actor, payload
                FROM coder_audit_events
                WHERE proposal_id = ?
                ORDER BY id DESC
                LIMIT ?;
                """,
                (proposal_id, limit),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT id, ts, proposal_id, event_type, actor, payload
                FROM coder_audit_events
                ORDER BY id DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()
