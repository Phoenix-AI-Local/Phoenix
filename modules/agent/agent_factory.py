import json
import os
import sqlite3
import time
import uuid
from typing import Any, Dict, List, Optional

from modules.logger import logger


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def ensure_factory_schema(db_path: Optional[str] = None) -> None:
    path = db_path or _db_path()
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS dynamic_agents (
                agent_id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL,
                system_prompt TEXT NOT NULL,
                capabilities TEXT NOT NULL DEFAULT '[]',
                allowed_tools TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'draft',
                trust_score REAL NOT NULL DEFAULT 0.5,
                benchmark_results TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        con.commit()
    finally:
        con.close()


def create_agent_definition(
    *,
    name: str,
    role: str,
    system_prompt: str,
    capabilities: Optional[List[str]] = None,
    allowed_tools: Optional[List[str]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_factory_schema(db_path)
    path = db_path or _db_path()
    agent_id = str(uuid.uuid4())
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    name_clean = str(name or "").strip().lower().replace(" ", "_")
    if not name_clean:
        return {"ok": False, "error": "Agent name is required"}
    
    caps = json.dumps(capabilities or ["general_reasoning"])
    tools = json.dumps(allowed_tools or ["view_file", "search_web"])
    
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            INSERT INTO dynamic_agents (
                agent_id, name, role, system_prompt, capabilities, allowed_tools,
                status, trust_score, benchmark_results, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'draft', 0.5, '{}', ?, ?);
            """,
            (agent_id, name_clean, str(role or "").strip(), str(system_prompt or "").strip(), caps, tools, now, now),
        )
        con.commit()
        logger.info("[agent_factory] Created dynamic agent draft | id=%s name=%s", agent_id, name_clean)
        return get_agent_definition(agent_id=agent_id, db_path=path)
    except sqlite3.IntegrityError:
        return {"ok": False, "error": f"Agent with name '{name_clean}' already exists"}
    finally:
        con.close()


def get_agent_definition(*, agent_id: Optional[str] = None, name: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    ensure_factory_schema(db_path)
    path = db_path or _db_path()
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        if agent_id:
            row = con.execute("SELECT * FROM dynamic_agents WHERE agent_id = ? LIMIT 1;", (agent_id,)).fetchone()
        elif name:
            row = con.execute("SELECT * FROM dynamic_agents WHERE name = ? LIMIT 1;", (str(name).strip().lower(),)).fetchone()
        else:
            return {"ok": False, "error": "agent_id or name required"}
        
        if not row:
            return {"ok": False, "error": "Agent definition not found"}
        
        data = dict(row)
        for key in ("capabilities", "allowed_tools", "benchmark_results"):
            if isinstance(data.get(key), str):
                try:
                    data[key] = json.loads(data[key])
                except Exception:
                    data[key] = [] if key != "benchmark_results" else {}
        return {"ok": True, "agent": data}
    finally:
        con.close()


def list_dynamic_agents(*, status: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    ensure_factory_schema(db_path)
    path = db_path or _db_path()
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        if status:
            rows = con.execute("SELECT * FROM dynamic_agents WHERE status = ? ORDER BY created_at DESC;", (status,)).fetchall()
        else:
            rows = con.execute("SELECT * FROM dynamic_agents ORDER BY created_at DESC;").fetchall()
        
        items = []
        for r in rows:
            d = dict(r)
            for key in ("capabilities", "allowed_tools", "benchmark_results"):
                if isinstance(d.get(key), str):
                    try:
                        d[key] = json.loads(d[key])
                    except Exception:
                        d[key] = [] if key != "benchmark_results" else {}
            items.append(d)
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def update_agent_status(*, agent_id: str, status: str, trust_score: Optional[float] = None, benchmark_results: Optional[dict] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    ensure_factory_schema(db_path)
    path = db_path or _db_path()
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    con = sqlite3.connect(path)
    try:
        updates = ["status = ?", "updated_at = ?"]
        params = [status, now]
        if trust_score is not None:
            updates.append("trust_score = ?")
            params.append(float(trust_score))
        if benchmark_results is not None:
            updates.append("benchmark_results = ?")
            params.append(json.dumps(benchmark_results))
        params.append(agent_id)
        
        con.execute(f"UPDATE dynamic_agents SET {', '.join(updates)} WHERE agent_id = ?;", tuple(params))
        con.commit()
        return get_agent_definition(agent_id=agent_id, db_path=path)
    finally:
        con.close()
