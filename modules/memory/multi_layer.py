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


MEMORY_LAYERS = {
    "short_term": "Temporärer Sitzungskontext und aktuelle Dialoghistorie.",
    "long_term": "Dauerhaftes Faktenwissen über System und Architektur.",
    "user_prefs": "Individuelle Arbeitsweise, UI-Präferenzen und Stil des Nutzers.",
    "project_context": "Projekt-spezifische Pfade, Konfigurationen und Abhängigkeiten.",
    "experience": "Historische Verifikationsergebnisse, Patches und Lessons Learned.",
    "agent_registry": "Katalog dynamisch erzeugter Agenten und deren Fähigkeiten.",
}


def ensure_multi_layer_schema(db_path: Optional[str] = None) -> None:
    path = db_path or _db_path()
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS multi_layer_memory (
                memory_id TEXT PRIMARY KEY,
                layer TEXT NOT NULL,
                key TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_mlm_layer ON multi_layer_memory(layer, key);")
        con.commit()
    finally:
        con.close()


def store_memory(*, layer: str, key: str, content: Any, metadata: Optional[Dict[str, Any]] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    ensure_multi_layer_schema(db_path)
    path = db_path or _db_path()
    layer_norm = str(layer or "short_term").strip().lower()
    if layer_norm not in MEMORY_LAYERS:
        return {"ok": False, "error": f"Invalid layer '{layer_norm}'. Must be one of {list(MEMORY_LAYERS.keys())}"}
    
    mid = str(uuid.uuid4())
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cnt_str = json.dumps(content) if isinstance(content, (dict, list)) else str(content)
    meta_str = json.dumps(metadata or {})
    
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            INSERT INTO multi_layer_memory (memory_id, layer, key, content, metadata, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (mid, layer_norm, str(key).strip(), cnt_str, meta_str, now, now),
        )
        con.commit()
        return {"ok": True, "memory_id": mid, "layer": layer_norm, "key": key}
    finally:
        con.close()


def query_memory(*, layer: Optional[str] = None, key: Optional[str] = None, limit: int = 50, db_path: Optional[str] = None) -> Dict[str, Any]:
    ensure_multi_layer_schema(db_path)
    path = db_path or _db_path()
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        clauses = []
        params: List[Any] = []
        if layer:
            clauses.append("layer = ?")
            params.append(str(layer).strip().lower())
        if key:
            clauses.append("key = ?")
            params.append(str(key).strip())
        
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = con.execute(f"SELECT * FROM multi_layer_memory {where_sql} ORDER BY created_at DESC LIMIT ?;", tuple(params + [limit])).fetchall()
        
        items = []
        for r in rows:
            d = dict(r)
            try:
                d["content"] = json.loads(d["content"])
            except Exception:
                pass
            try:
                d["metadata"] = json.loads(d["metadata"])
            except Exception:
                d["metadata"] = {}
            items.append(d)
        return {"ok": True, "items": items, "count": len(items), "layers": MEMORY_LAYERS}
    finally:
        con.close()
