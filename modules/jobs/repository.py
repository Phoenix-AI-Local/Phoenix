import json
import sqlite3
from typing import Any, Dict, List, Optional


def _json_text(value: Any, fallback: str = "{}") -> str:
    try:
        return json.dumps(value if value is not None else json.loads(fallback), ensure_ascii=False)
    except Exception:
        return fallback


def _connect(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    try:
        con.execute("PRAGMA journal_mode=WAL;")
    except Exception:
        pass
    return con


def ensure_schema(*, db_path: str) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                job_type TEXT NOT NULL,
                module TEXT NOT NULL,
                ref_type TEXT,
                ref_id TEXT,
                status TEXT NOT NULL,
                priority INTEGER NOT NULL DEFAULT 50,
                payload TEXT NOT NULL DEFAULT '{}',
                result TEXT NOT NULL DEFAULT '{}',
                progress REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                last_error TEXT,
                retry_count INTEGER NOT NULL DEFAULT 0,
                max_retries INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        job_columns = {str(row[1]) for row in con.execute("PRAGMA table_info(jobs);").fetchall()}
        if "ref_type" not in job_columns:
            con.execute("ALTER TABLE jobs ADD COLUMN ref_type TEXT;")
        if "ref_id" not in job_columns:
            con.execute("ALTER TABLE jobs ADD COLUMN ref_id TEXT;")
        con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at DESC);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_module_status ON jobs(module, status, created_at DESC);")
        con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_ref ON jobs(ref_type, ref_id);")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS job_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                ts TEXT NOT NULL,
                level TEXT NOT NULL,
                message TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}'
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_job_events_job_ts ON job_events(job_id, ts DESC);")
        con.commit()
    finally:
        con.close()


def table_exists(*, db_path: str, table_name: str) -> bool:
    con = sqlite3.connect(db_path)
    try:
        row = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name = ? LIMIT 1;",
            (str(table_name or "").strip(),),
        ).fetchone()
        return bool(row)
    finally:
        con.close()


def count_rows(*, db_path: str, table_name: str) -> int:
    con = sqlite3.connect(db_path)
    try:
        row = con.execute(f"SELECT COUNT(*) FROM {table_name};").fetchone()
        return int((row or [0])[0] or 0)
    finally:
        con.close()


def count_jobs(
    *,
    db_path: str,
    status: Optional[str] = None,
    module: Optional[str] = None,
    job_type: Optional[str] = None,
    ref_type: Optional[str] = None,
) -> int:
    clauses = []
    params: List[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(str(status).strip().lower())
    if module:
        clauses.append("module = ?")
        params.append(str(module).strip().lower())
    if job_type:
        clauses.append("job_type = ?")
        params.append(str(job_type).strip().lower())
    if ref_type:
        clauses.append("ref_type = ?")
        params.append(str(ref_type).strip())
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    con = _connect(db_path)
    try:
        row = con.execute(f"SELECT COUNT(*) FROM jobs {where_sql};", tuple(params)).fetchone()
        return int((row or [0])[0] or 0)
    finally:
        con.close()


def insert_job(
    *,
    db_path: str,
    job_id: str,
    job_type: str,
    module: str,
    ref_type: Optional[str],
    ref_id: Optional[str],
    status: str,
    priority: int,
    payload: Any,
    result: Any,
    progress: float,
    created_at: str,
    started_at: Optional[str],
    finished_at: Optional[str],
    last_error: Optional[str],
    retry_count: int,
    max_retries: int,
) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO jobs (
                job_id, job_type, module, ref_type, ref_id, status, priority, payload, result, progress,
                created_at, started_at, finished_at, last_error, retry_count, max_retries
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                job_type,
                module,
                ref_type,
                ref_id,
                status,
                int(priority),
                _json_text(payload, "{}"),
                _json_text(result, "{}"),
                float(progress),
                created_at,
                started_at,
                finished_at,
                last_error,
                int(retry_count),
                int(max_retries),
            ),
        )
        con.commit()
    finally:
        con.close()


def get_job(*, db_path: str, job_id: str) -> Optional[Dict[str, Any]]:
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM jobs WHERE job_id = ? LIMIT 1;", (job_id,)).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def get_job_by_ref(*, db_path: str, ref_type: str, ref_id: str) -> Optional[Dict[str, Any]]:
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            """
            SELECT * FROM jobs
            WHERE ref_type = ? AND ref_id = ?
            ORDER BY created_at DESC
            LIMIT 1;
            """,
            (str(ref_type or "").strip(), str(ref_id or "").strip()),
        ).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def has_active_job_for_ref(*, db_path: str, ref_type: str, ref_id: str) -> bool:
    con = _connect(db_path)
    try:
        row = con.execute(
            """
            SELECT job_id
            FROM jobs
            WHERE ref_type = ?
              AND ref_id = ?
              AND status IN ('queued', 'running')
            LIMIT 1;
            """,
            (str(ref_type or "").strip(), str(ref_id or "").strip()),
        ).fetchone()
        return bool(row)
    finally:
        con.close()


def list_jobs(
    *,
    db_path: str,
    status: Optional[str],
    module: Optional[str],
    job_type: Optional[str],
    limit: int,
) -> List[Dict[str, Any]]:
    lim = max(1, min(int(limit or 50), 500))
    clauses = []
    params: List[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(str(status).strip().lower())
    if module:
        clauses.append("module = ?")
        params.append(str(module).strip().lower())
    if job_type:
        clauses.append("job_type = ?")
        params.append(str(job_type).strip().lower())
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            f"""
            SELECT * FROM jobs
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ?;
            """,
            tuple(params + [lim]),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def update_job_state(
    *,
    db_path: str,
    job_id: str,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    result: Any = None,
    started_at: Optional[str] = None,
    finished_at: Optional[str] = None,
    last_error: Optional[str] = None,
    retry_count: Optional[int] = None,
) -> bool:
    updates = []
    params: List[Any] = []
    if status is not None:
        updates.append("status = ?")
        params.append(str(status).strip().lower())
    if progress is not None:
        updates.append("progress = ?")
        params.append(float(progress))
    if result is not None:
        updates.append("result = ?")
        params.append(_json_text(result, "{}"))
    if started_at is not None:
        updates.append("started_at = ?")
        params.append(started_at)
    if finished_at is not None:
        updates.append("finished_at = ?")
        params.append(finished_at)
    if last_error is not None:
        updates.append("last_error = ?")
        params.append(last_error)
    if retry_count is not None:
        updates.append("retry_count = ?")
        params.append(int(retry_count))
    if not updates:
        return False
    params.append(job_id)
    con = _connect(db_path)
    try:
        cur = con.execute(
            f"""
            UPDATE jobs
            SET {", ".join(updates)}
            WHERE job_id = ?;
            """,
            tuple(params),
        )
        con.commit()
        return bool(cur.rowcount or 0)
    finally:
        con.close()


def claim_next_queued_job(*, db_path: str, now: str) -> Optional[Dict[str, Any]]:
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            """
            SELECT * FROM jobs
            WHERE status = 'queued'
            ORDER BY priority DESC, created_at ASC
            LIMIT 1;
            """
        ).fetchone()
        if not row:
            return None
        job_id = str(row["job_id"])
        con.execute(
            """
            UPDATE jobs
            SET status = 'running', started_at = COALESCE(started_at, ?), last_error = NULL
            WHERE job_id = ?;
            """,
            (now, job_id),
        )
        con.commit()
        refreshed = con.execute("SELECT * FROM jobs WHERE job_id = ? LIMIT 1;", (job_id,)).fetchone()
        return dict(refreshed) if refreshed else None
    finally:
        con.close()


def reset_job_for_retry(*, db_path: str, job_id: str, retry_count: int) -> bool:
    con = _connect(db_path)
    try:
        cur = con.execute(
            """
            UPDATE jobs
            SET status = 'queued',
                progress = 0,
                result = '{}',
                started_at = NULL,
                finished_at = NULL,
                last_error = NULL,
                retry_count = ?
            WHERE job_id = ?;
            """,
            (int(retry_count), job_id),
        )
        con.commit()
        return bool(cur.rowcount or 0)
    finally:
        con.close()


def append_job_event(
    *,
    db_path: str,
    job_id: str,
    ts: str,
    level: str,
    message: str,
    payload: Any = None,
) -> None:
    con = _connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO job_events (job_id, ts, level, message, payload)
            VALUES (?, ?, ?, ?, ?);
            """,
            (
                str(job_id or "").strip(),
                str(ts or "").strip(),
                str(level or "info").strip().lower(),
                str(message or "").strip(),
                _json_text(payload, "{}"),
            ),
        )
        con.commit()
    finally:
        con.close()


def list_job_events(*, db_path: str, job_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    lim = max(1, min(int(limit or 100), 1000))
    con = _connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT event_id, job_id, ts, level, message, payload
            FROM job_events
            WHERE job_id = ?
            ORDER BY ts DESC, event_id DESC
            LIMIT ?;
            """,
            (str(job_id or "").strip(), lim),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()
