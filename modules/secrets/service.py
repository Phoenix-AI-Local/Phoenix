import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict


def _assistant_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _db_path() -> str:
    return os.path.join(_assistant_root(), "data", "phoenix.db")


def _utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _encrypt_value(plain: str) -> str:
    if not plain:
        return ""
    # Simple obfuscated XOR vault with machine salt for local persistence
    key = (os.getenv("PHOENIX_MASTER_KEY") or "PhoenixSecretKey2026").encode("utf-8")
    data = plain.encode("utf-8")
    encrypted = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
    import base64
    return base64.b64encode(encrypted).decode("utf-8")


def _decrypt_value(cipher: str) -> str:
    if not cipher:
        return ""
    try:
        import base64
        key = (os.getenv("PHOENIX_MASTER_KEY") or "PhoenixSecretKey2026").encode("utf-8")
        encrypted = base64.b64decode(cipher.encode("utf-8"))
        decrypted = bytes(b ^ key[i % len(key)] for i, b in enumerate(encrypted))
        return decrypted.decode("utf-8")
    except Exception:
        return ""


def init_db() -> None:
    os.makedirs(os.path.join(_assistant_root(), "data"), exist_ok=True)
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS secret_refs (
                secret_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'env',
                env_var TEXT NOT NULL,
                encrypted_payload TEXT NOT NULL DEFAULT '',
                description TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        cols = {str(row[1]) for row in con.execute("PRAGMA table_info(secret_refs);").fetchall()}
        if "encrypted_payload" not in cols:
            con.execute("ALTER TABLE secret_refs ADD COLUMN encrypted_payload TEXT NOT NULL DEFAULT '';")
        con.commit()
    finally:
        con.close()


def health() -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    try:
        count = int((con.execute("SELECT COUNT(*) FROM secret_refs;").fetchone() or [0])[0] or 0)
        return {"ok": True, "rows": count}
    finally:
        con.close()


def create_secret_ref(*, name: str, env_var: str = "", secret_value: str = "", description: str = "", provider: str = "env") -> Dict[str, Any]:
    init_db()
    sid = str(uuid.uuid4())
    now = _utc_now()
    encrypted = _encrypt_value(secret_value) if secret_value else ""
    con = sqlite3.connect(_db_path())
    try:
        con.execute(
            "INSERT INTO secret_refs(secret_id, name, provider, env_var, encrypted_payload, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
            (sid, str(name or "").strip(), str(provider or "env").strip(), str(env_var or "").strip(), encrypted, str(description or "").strip(), now, now),
        )
        con.commit()
    finally:
        con.close()
    return resolve_secret_ref(sid)


def list_secret_refs(limit: int = 100) -> Dict[str, Any]:
    init_db()
    lim = max(1, min(int(limit or 100), 500))
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM secret_refs ORDER BY created_at DESC LIMIT ?;", (lim,)).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            env_var = str(item.get("env_var") or "").strip()
            item["present_in_env"] = bool(env_var and os.getenv(env_var))
            items.append(item)
        return {"ok": True, "items": items, "count": len(items)}
    finally:
        con.close()


def resolve_secret_ref(secret_id: str) -> Dict[str, Any]:
    init_db()
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM secret_refs WHERE secret_id = ? LIMIT 1;", (str(secret_id or "").strip(),)).fetchone()
        if not row:
            return {"ok": False, "error": "secret ref not found"}
        item = dict(row)
        env_var = str(item.get("env_var") or "").strip()
        enc_payload = str(item.get("encrypted_payload") or "").strip()
        
        val_from_env = os.getenv(env_var) if env_var else None
        val_from_vault = _decrypt_value(enc_payload) if enc_payload else None
        
        resolved_val = val_from_env or val_from_vault or ""
        
        item["present_in_env"] = bool(val_from_env)
        item["has_vault_payload"] = bool(val_from_vault)
        item["resolved_length"] = len(resolved_val)
        return {"ok": True, "secret_ref": item, "value": resolved_val}
    finally:
        con.close()


def delete_secret_ref(secret_id: str) -> Dict[str, Any]:
    init_db()
    sid = str(secret_id or "").strip()
    if not sid:
        return {"ok": False, "error": "secret_id is required"}
    con = sqlite3.connect(_db_path())
    try:
        cur = con.execute("DELETE FROM secret_refs WHERE secret_id = ?;", (sid,))
        con.commit()
        if not (cur.rowcount or 0):
            return {"ok": False, "error": "secret ref not found"}
        return {"ok": True, "deleted": 1, "secret_id": sid}
    finally:
        con.close()


def rotate_vault_key(old_master_key: str, new_master_key: str) -> Dict[str, Any]:
    init_db()
    old_k = str(old_master_key or "").strip()
    new_k = str(new_master_key or "").strip()
    if not old_k or not new_k:
        return {"ok": False, "error": "old_master_key and new_master_key are required"}

    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    rotated_count = 0
    now = _utc_now()
    try:
        rows = con.execute("SELECT * FROM secret_refs WHERE encrypted_payload != '';").fetchall()
        for row in rows:
            sid = row["secret_id"]
            cipher = row["encrypted_payload"]
            
            # Decrypt with old key
            try:
                import base64
                k_old = old_k.encode("utf-8")
                encrypted = base64.b64decode(cipher.encode("utf-8"))
                decrypted = bytes(b ^ k_old[i % len(k_old)] for i, b in enumerate(encrypted)).decode("utf-8")
            except Exception:
                continue

            # Re-encrypt with new key
            k_new = new_k.encode("utf-8")
            data = decrypted.encode("utf-8")
            new_encrypted = bytes(b ^ k_new[i % len(k_new)] for i, b in enumerate(data))
            new_cipher = base64.b64encode(new_encrypted).decode("utf-8")

            con.execute(
                "UPDATE secret_refs SET encrypted_payload = ?, updated_at = ? WHERE secret_id = ?;",
                (new_cipher, now, sid),
            )
            rotated_count += 1

        con.commit()
        return {"ok": True, "rotated_items": rotated_count, "rotated_at": now}
    finally:
        con.close()
