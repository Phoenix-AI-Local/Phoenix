import json
from typing import Optional, List, Dict, Any

from modules.storage import sqlite_store


def remember(namespace: str, key: str, value: Any, tags: Optional[dict] = None, source: str = "manual") -> None:
    # value kann str/dict/list/... sein -> speichern als JSON-String, aber Strings bleiben Strings
    if isinstance(value, str):
        stored_value = value
    else:
        stored_value = json.dumps(value, ensure_ascii=False)

    stored_tags = json.dumps(tags, ensure_ascii=False) if tags is not None else None
    sqlite_store.upsert_memory(namespace=namespace, key=key, value=stored_value, tags=stored_tags, source=source)


def recall(namespace: str, key: str) -> Optional[Dict[str, Any]]:
    item = sqlite_store.get_memory(namespace, key)
    if not item:
        return None

    # value ggf. JSON
    item["value_parsed"] = _try_parse_json(item.get("value"))
    item["tags_parsed"] = _try_parse_json(item.get("tags")) if item.get("tags") else None
    return item


def forget(namespace: str, key: str) -> bool:
    return sqlite_store.delete_memory(namespace, key)


def list_items(namespace: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
    items = sqlite_store.list_memory(namespace=namespace, limit=limit)
    for it in items:
        it["value_parsed"] = _try_parse_json(it.get("value"))
        it["tags_parsed"] = _try_parse_json(it.get("tags")) if it.get("tags") else None
    return items


def search(query: str, namespace: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    items = sqlite_store.search_memory(query=query, namespace=namespace, limit=limit)
    for it in items:
        it["value_parsed"] = _try_parse_json(it.get("value"))
        it["tags_parsed"] = _try_parse_json(it.get("tags")) if it.get("tags") else None
    return items


def _try_parse_json(s: Optional[str]):
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        return s
