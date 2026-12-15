import sqlite3
from typing import Dict, List, Optional


def create_planned_tasks(
    *,
    db_path: str,
    goal: str,
    suggestions: List[Dict],
    created_by: str,
    now: str,
    make_task_id,
) -> List[Dict]:
    created_items: List[Dict] = []
    con = sqlite3.connect(db_path)
    try:
        for s in suggestions:
            task_id = make_task_id()
            file_path = (s.get("file_path") or "").strip()
            verify_root = (s.get("verify_root") or ".").strip() or "."
            note = (s.get("why") or "").strip()

            con.execute(
                """
                INSERT INTO agent_tasks(
                    task_id, status, goal, file_path, find_text, replace_text, expected_count, note, verify_root,
                    proposal_id, proposal_token, created_by, created_at, updated_at
                )
                VALUES (?, 'planned', ?, ?, '', '', NULL, ?, ?, NULL, NULL, ?, ?, ?);
                """,
                (
                    task_id,
                    goal,
                    file_path,
                    note,
                    verify_root,
                    created_by,
                    now,
                    now,
                ),
            )

            created_items.append(
                {
                    "task_id": task_id,
                    "status": "planned",
                    "file_path": file_path,
                    "verify_root": verify_root,
                }
            )
        con.commit()
        return created_items
    finally:
        con.close()


def get_task_row(*, db_path: str, task_id: str) -> Optional[Dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM agent_tasks WHERE task_id = ? LIMIT 1;", (task_id,)).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def update_task_after_autodraft(
    *,
    db_path: str,
    task_id: str,
    find_text: str,
    replace_text: str,
    expected_count: Optional[int],
    note: str,
    proposal_id: str,
    proposal_token: str,
    now: str,
) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            UPDATE agent_tasks
            SET status = 'waiting_approval',
                find_text = ?,
                replace_text = ?,
                expected_count = ?,
                note = ?,
                proposal_id = ?,
                proposal_token = ?,
                last_error = NULL,
                updated_at = ?
            WHERE task_id = ?;
            """,
            (
                find_text,
                replace_text,
                expected_count,
                note,
                proposal_id,
                proposal_token,
                now,
                task_id,
            ),
        )
        con.commit()
    finally:
        con.close()


def insert_task_waiting_approval(
    *,
    db_path: str,
    task_id: str,
    goal: str,
    file_path: str,
    find_text: str,
    replace_text: str,
    expected_count: Optional[int],
    note: str,
    verify_root: str,
    proposal_id: str,
    proposal_token: str,
    created_by: str,
    now: str,
) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO agent_tasks(
                task_id, status, goal, file_path, find_text, replace_text, expected_count, note, verify_root,
                proposal_id, proposal_token, created_by, created_at, updated_at
            )
            VALUES (?, 'waiting_approval', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                task_id,
                goal,
                file_path,
                find_text,
                replace_text,
                expected_count,
                note,
                verify_root,
                proposal_id,
                proposal_token,
                created_by,
                now,
                now,
            ),
        )
        con.commit()
    finally:
        con.close()


def get_coder_proposal_row(*, db_path: str, proposal_id: str) -> Optional[Dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            "SELECT * FROM coder_proposals WHERE proposal_id = ? LIMIT 1;",
            (proposal_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def get_latest_task_for_proposal(*, db_path: str, proposal_id: str):
    con = sqlite3.connect(db_path)
    try:
        return con.execute(
            """
            SELECT task_id, status
            FROM agent_tasks
            WHERE proposal_id = ?
            ORDER BY created_at DESC
            LIMIT 1;
            """,
            (proposal_id,),
        ).fetchone()
    finally:
        con.close()


def insert_task_from_proposal(
    *,
    db_path: str,
    task_id: str,
    task_status: str,
    goal: str,
    file_path: str,
    find_text: str,
    replace_text: str,
    expected_count: Optional[int],
    note: str,
    verify_root: str,
    proposal_id: str,
    proposal_token: Optional[str],
    created_by: str,
    now: str,
) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO agent_tasks(
                task_id, status, goal, file_path, find_text, replace_text, expected_count, note, verify_root,
                proposal_id, proposal_token, created_by, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                task_id,
                task_status,
                goal,
                file_path,
                find_text,
                replace_text,
                expected_count,
                note,
                verify_root,
                proposal_id,
                proposal_token,
                created_by,
                now,
                now,
            ),
        )
        con.commit()
    finally:
        con.close()


def list_tasks(*, db_path: str, status: Optional[str], limit: int) -> List[Dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        if status:
            rows = con.execute(
                """
                SELECT task_id, status, goal, file_path, proposal_id, created_by, created_at, updated_at
                FROM agent_tasks
                WHERE status = ?
                ORDER BY created_at DESC
                LIMIT ?;
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT task_id, status, goal, file_path, proposal_id, created_by, created_at, updated_at
                FROM agent_tasks
                ORDER BY created_at DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def delete_tasks(
    *,
    db_path: str,
    statuses: List[str],
    created_by_prefixes: List[str],
    older_than_ts: Optional[str],
) -> int:
    wanted_statuses = [str(x or "").strip().lower() for x in (statuses or []) if str(x or "").strip()]
    wanted_statuses = [x for x in wanted_statuses if x in {"planned", "running", "waiting_approval", "approved", "done", "done_with_warnings", "failed", "blocked", "applied_with_errors"}]
    prefixes = [str(x or "").strip() for x in (created_by_prefixes or []) if str(x or "").strip()]
    where = []
    params: List[str] = []
    if wanted_statuses:
        where.append("status IN (" + ",".join("?" for _ in wanted_statuses) + ")")
        params.extend(wanted_statuses)
    if prefixes:
        prefix_sql = []
        for prefix in prefixes:
            prefix_sql.append("created_by LIKE ?")
            params.append(prefix + "%")
        where.append("(" + " OR ".join(prefix_sql) + ")")
    if older_than_ts:
        where.append("updated_at <= ?")
        params.append(older_than_ts)
    if not where:
        return 0
    con = sqlite3.connect(db_path)
    try:
        cur = con.execute(
            f"""
            DELETE FROM agent_tasks
            WHERE {" AND ".join(where)};
            """,
            tuple(params),
        )
        con.commit()
        return int(cur.rowcount or 0)
    finally:
        con.close()


def set_task_status(
    *,
    db_path: str,
    task_id: str,
    status: str,
    approved_by: Optional[str],
    applied_by: Optional[str],
    error: Optional[str],
    updated_at: str,
) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            UPDATE agent_tasks
            SET status = ?,
                approved_by = COALESCE(?, approved_by),
                applied_by = COALESCE(?, applied_by),
                last_error = ?,
                updated_at = ?
            WHERE task_id = ?;
            """,
            (status, approved_by, applied_by, error, updated_at, task_id),
        )
        con.commit()
    finally:
        con.close()


def update_task_verify_root(
    *,
    db_path: str,
    task_id: str,
    verify_root: str,
    updated_at: str,
) -> bool:
    con = sqlite3.connect(db_path)
    try:
        cur = con.execute(
            """
            UPDATE agent_tasks
            SET verify_root = ?, updated_at = ?
            WHERE task_id = ?;
            """,
            (verify_root, updated_at, task_id),
        )
        con.commit()
        return bool(cur.rowcount or 0)
    finally:
        con.close()


def insert_goal_queue_items(*, db_path: str, items: List[Dict]) -> int:
    if not items:
        return 0
    con = sqlite3.connect(db_path)
    try:
        con.executemany(
            """
            INSERT INTO agent_goal_queue(
                queue_id, goal, phase, status, max_attempts, attempts, last_error, task_id,
                created_by, created_at, started_at, finished_at, updated_at
            )
            VALUES (?, ?, ?, 'queued', ?, 0, NULL, NULL, ?, ?, NULL, NULL, ?);
            """,
            [
                (
                    str(it.get("queue_id") or ""),
                    str(it.get("goal") or ""),
                    str(it.get("phase") or "ship"),
                    int(it.get("max_attempts") or 1),
                    str(it.get("created_by") or "system"),
                    str(it.get("created_at") or ""),
                    str(it.get("updated_at") or ""),
                )
                for it in items
            ],
        )
        con.commit()
        return len(items)
    finally:
        con.close()


def list_goal_queue_items(*, db_path: str, status: Optional[str], limit: int) -> List[Dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        if status:
            rows = con.execute(
                """
                SELECT queue_id, goal, phase, status, max_attempts, attempts, last_error, task_id,
                       created_by, created_at, started_at, finished_at, updated_at
                FROM agent_goal_queue
                WHERE status = ?
                ORDER BY created_at DESC
                LIMIT ?;
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT queue_id, goal, phase, status, max_attempts, attempts, last_error, task_id,
                       created_by, created_at, started_at, finished_at, updated_at
                FROM agent_goal_queue
                ORDER BY created_at DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def claim_next_goal_queue_item(*, db_path: str, now: str) -> Optional[Dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            """
            SELECT queue_id
            FROM agent_goal_queue
            WHERE status = 'queued'
              AND attempts < max_attempts
            ORDER BY created_at ASC
            LIMIT 1;
            """
        ).fetchone()
        if not row:
            return None

        queue_id = str(row["queue_id"])
        cur = con.execute(
            """
            UPDATE agent_goal_queue
            SET status = 'running',
                attempts = attempts + 1,
                started_at = COALESCE(started_at, ?),
                updated_at = ?,
                last_error = NULL
            WHERE queue_id = ? AND status = 'queued';
            """,
            (now, now, queue_id),
        )
        if (cur.rowcount or 0) <= 0:
            con.commit()
            return None

        updated = con.execute(
            """
            SELECT queue_id, goal, phase, status, max_attempts, attempts, last_error, task_id,
                   created_by, created_at, started_at, finished_at, updated_at
            FROM agent_goal_queue
            WHERE queue_id = ?
            LIMIT 1;
            """,
            (queue_id,),
        ).fetchone()
        con.commit()
        return dict(updated) if updated else None
    finally:
        con.close()


def update_goal_queue_item_result(
    *,
    db_path: str,
    queue_id: str,
    status: str,
    now: str,
    task_id: Optional[str] = None,
    error: Optional[str] = None,
) -> None:
    con = sqlite3.connect(db_path)
    try:
        finished_at = now if status in {"done", "failed", "canceled"} else None
        con.execute(
            """
            UPDATE agent_goal_queue
            SET status = ?,
                task_id = COALESCE(?, task_id),
                last_error = ?,
                finished_at = COALESCE(?, finished_at),
                updated_at = ?
            WHERE queue_id = ?;
            """,
            (status, task_id, error, finished_at, now, queue_id),
        )
        con.commit()
    finally:
        con.close()


def requeue_goal_item(*, db_path: str, queue_id: str, now: str, error: Optional[str]) -> bool:
    con = sqlite3.connect(db_path)
    try:
        cur = con.execute(
            """
            UPDATE agent_goal_queue
            SET status = 'queued',
                attempts = 0,
                last_error = ?,
                started_at = NULL,
                finished_at = NULL,
                updated_at = ?
            WHERE queue_id = ? AND status IN ('running', 'failed', 'canceled');
            """,
            (error, now, queue_id),
        )
        con.commit()
        return (cur.rowcount or 0) > 0
    finally:
        con.close()


def cancel_queued_goal_items(*, db_path: str, now: str) -> int:
    con = sqlite3.connect(db_path)
    try:
        cur = con.execute(
            """
            UPDATE agent_goal_queue
            SET status = 'canceled',
                finished_at = COALESCE(finished_at, ?),
                updated_at = ?
            WHERE status = 'queued';
            """,
            (now, now),
        )
        con.commit()
        return int(cur.rowcount or 0)
    finally:
        con.close()


def delete_goal_queue_items_by_statuses(*, db_path: str, statuses: List[str]) -> int:
    wanted = [str(x or "").strip().lower() for x in (statuses or []) if str(x or "").strip()]
    wanted = [x for x in wanted if x in {"queued", "running", "done", "failed", "canceled"}]
    if not wanted:
        return 0
    placeholders = ",".join("?" for _ in wanted)
    con = sqlite3.connect(db_path)
    try:
        cur = con.execute(
            f"""
            DELETE FROM agent_goal_queue
            WHERE status IN ({placeholders});
            """,
            tuple(wanted),
        )
        con.commit()
        return int(cur.rowcount or 0)
    finally:
        con.close()


def recover_stale_running_goal_items(*, db_path: str, now: str, reason: str) -> int:
    con = sqlite3.connect(db_path)
    try:
        cur = con.execute(
            """
            UPDATE agent_goal_queue
            SET status = 'queued',
                last_error = ?,
                updated_at = ?
            WHERE status = 'running';
            """,
            (reason, now),
        )
        con.commit()
        return int(cur.rowcount or 0)
    finally:
        con.close()
