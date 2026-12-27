"""
Phoenix Fine-Tuning Dataset Collector
Extracts approved coder proposals, positive memory interactions, and agent task logs from SQLite
and formats them into Qwen2.5-Coder JSONL dataset files for local LoRA fine-tuning.
"""

import os
import json
import sqlite3
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger("phoenix.dataset_collector")

_DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "data", "phoenix.db")


def _get_db_connection() -> sqlite3.Connection:
    abs_path = os.path.abspath(_DB_PATH)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    conn = sqlite3.connect(abs_path)
    conn.row_factory = sqlite3.Row
    return conn


def export_fine_tuning_dataset(output_path: Optional[str] = None) -> Dict[str, Any]:
    """Extracts high-quality training pairs from SQLite and writes to JSONL."""
    if output_path is None:
        output_path = os.path.join(os.path.dirname(__file__), "..", "..", "data", "phoenix_training_dataset.jsonl")

    output_path = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    dataset_items = []
    
    try:
        conn = _get_db_connection()
        cur = conn.cursor()

        # 1. Export Approved Coder Proposals
        try:
            cur.execute("SELECT proposal_id, file_path, find_text, replace_text, diff, note FROM coder_proposals WHERE status IN ('approved', 'applied')")
            rows = cur.fetchall()
            for r in rows:
                system_prompt = "Du bist Phoenix, eine KI-Assistenz-Engine. Generiere präzise Code-Anpassungen im JSON-Format."
                user_msg = f"Fixe die Datei `{r['file_path']}`. Hinweis: {r['note'] or 'Code-Verbesserung'}"
                patch_payload = {
                    "file_path": r["file_path"],
                    "find_text": r["find_text"],
                    "replace_text": r["replace_text"],
                    "diff": r["diff"],
                }
                assistant_msg = json.dumps(patch_payload, ensure_ascii=False, indent=2)

                dataset_items.append({
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_msg},
                        {"role": "assistant", "content": assistant_msg},
                    ],
                    "metadata": {
                        "source": "approved_coder_proposal",
                        "proposal_id": r["proposal_id"],
                    }
                })
        except Exception as exc:
            logger.warning(f"Error querying coder_proposals for dataset: {exc}")

        # 2. Export Memory Interactions
        try:
            cur.execute("SELECT id, layer, content, created_at FROM memory_records LIMIT 500")
            rows = cur.fetchall()
            for r in rows:
                content_str = str(r["content"] or "")
                if "USER:" in content_str and "ASSISTANT:" in content_str:
                    try:
                        parts = content_str.split("ASSISTANT:", 1)
                        u_part = parts[0].replace("USER:", "").strip()
                        a_part = parts[1].strip()
                        if u_part and a_part:
                            dataset_items.append({
                                "messages": [
                                    {"role": "system", "content": "Du bist Phoenix, ein präziser lokaler KI-Assistent."},
                                    {"role": "user", "content": u_part},
                                    {"role": "assistant", "content": a_part},
                                ],
                                "metadata": {
                                    "source": "multi_layer_memory",
                                    "memory_id": r["id"],
                                }
                            })
                    except Exception:
                        continue
        except Exception as exc:
            logger.warning(f"Error querying memory_records for dataset: {exc}")

        conn.close()

        # Write to JSONL
        with open(output_path, "w", encoding="utf-8") as f:
            for item in dataset_items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")

        return {
            "ok": True,
            "count": len(dataset_items),
            "output_path": output_path,
            "file_size_bytes": os.path.getsize(output_path) if os.path.exists(output_path) else 0,
        }

    except Exception as exc:
        logger.error(f"Failed to export fine-tuning dataset: {exc}")
        return {"ok": False, "error": str(exc)}


_DOWNLOAD_PROGRESS = {
    "status": "idle",
    "percent": 0,
    "current": 0,
    "total": 0,
    "message": "Bereit",
}


def get_dataset_download_progress() -> Dict[str, Any]:
    """Returns current dataset download progress telemetry."""
    return dict(_DOWNLOAD_PROGRESS)


def download_online_code_dataset(limit: int = 2000, dataset_type: str = "mixed") -> Dict[str, Any]:
    """Downloads multi-domain datasets (Code, General Knowledge, German Reasoning) without artificial caps."""
    import urllib.request
    import threading

    global _DOWNLOAD_PROGRESS
    if _DOWNLOAD_PROGRESS["status"] == "running":
        return {"ok": False, "error": "Ein Download läuft bereits im Hintergrund."}

    target_limit = max(10, limit)
    _DOWNLOAD_PROGRESS = {
        "status": "running",
        "percent": 0,
        "current": 0,
        "total": target_limit,
        "message": f"Verbinde mit Hugging Face ({dataset_type.upper()} Multi-Source)...",
    }

    def _worker():
        global _DOWNLOAD_PROGRESS
        output_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "phoenix_training_dataset.jsonl"))
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        # Count existing samples per source to determine dynamic start offsets
        existing_source_counts: Dict[str, int] = {}
        existing_prompts = set()
        if os.path.exists(output_path):
            try:
                with open(output_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            parsed = json.loads(line)
                            src_name = parsed.get("metadata", {}).get("source", "unknown")
                            existing_source_counts[src_name] = existing_source_counts.get(src_name, 0) + 1
                            
                            msgs = parsed.get("messages", [])
                            if len(msgs) >= 2:
                                existing_prompts.add(msgs[1].get("content", "").strip()[:100])
                        except Exception:
                            pass
            except Exception as exc:
                logger.warning(f"Failed reading existing dataset for offset calculation: {exc}")

        # Multi-Source Datasets
        sources = []
        if dataset_type in {"code", "mixed"}:
            sources.append({
                "name": "python_code_instructions_18k_alpaca",
                "url": "https://datasets-server.huggingface.co/rows?dataset=iamtarun/python_code_instructions_18k_alpaca&config=default&split=train",
                "system": "Du bist Phoenix, ein hochpräziser KI-Coding-Assistent.",
                "type": "code",
            })
        if dataset_type in {"general", "mixed", "german"}:
            sources.append({
                "name": "databricks-dolly-15k",
                "url": "https://datasets-server.huggingface.co/rows?dataset=databricks/databricks-dolly-15k&config=default&split=train",
                "system": "Du bist Phoenix, ein intelligenter KI-Assistent für Allgemeinwissen, Logik und Analysen.",
                "type": "general",
            })

        added_count = 0
        fetched_so_far = 0
        chunk_size = 50

        try:
            for source in sources:
                source_name = source["name"]
                start_offset = existing_source_counts.get(source_name, 0)
                source_fetched = 0
                source_target = target_limit // len(sources)

                while source_fetched < source_target and fetched_so_far < target_limit:
                    current_offset = start_offset + source_fetched
                    current_chunk = min(chunk_size, source_target - source_fetched)
                    hf_api_url = f"{source['url']}&offset={current_offset}&length={current_chunk}"
                    
                    # Retry loop with rate-limit backoff
                    for attempt in range(3):
                        try:
                            req = urllib.request.Request(hf_api_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Phoenix/1.0"})
                            with urllib.request.urlopen(req, timeout=25) as resp:
                                if resp.status == 200:
                                    raw_json = json.loads(resp.read().decode("utf-8"))
                                    rows = raw_json.get("rows", [])
                                    if not rows:
                                        break

                                    with open(output_path, "a", encoding="utf-8") as f:
                                        for row_wrap in rows:
                                            row_data = row_wrap.get("row", {})
                                            instruction = str(row_data.get("instruction") or row_data.get("prompt") or "").strip()
                                            input_ctx = str(row_data.get("input") or "").strip()
                                            output_code = str(row_data.get("output") or row_data.get("response") or "").strip()

                                            if not instruction or not output_code:
                                                continue

                                            user_prompt = f"{instruction}\n\nKontext:\n{input_ctx}" if input_ctx else instruction
                                            
                                            # Deduplication Check
                                            prompt_key = user_prompt[:100]
                                            if prompt_key in existing_prompts:
                                                continue
                                            existing_prompts.add(prompt_key)

                                            item = {
                                                "messages": [
                                                    {"role": "system", "content": source["system"]},
                                                    {"role": "user", "content": user_prompt},
                                                    {"role": "assistant", "content": output_code},
                                                ],
                                                "metadata": {
                                                    "source": source["name"],
                                                    "category": source["type"],
                                                }
                                            }
                                            f.write(json.dumps(item, ensure_ascii=False) + "\n")
                                            added_count += 1
                                    break
                        except Exception as req_err:
                            if "429" in str(req_err) and attempt < 2:
                                time.sleep(2.0 * (attempt + 1))  # Exponential backoff
                            else:
                                raise req_err

                            source_fetched += len(rows)
                            fetched_so_far += len(rows)
                            pct = int((fetched_so_far / target_limit) * 100)
                            _DOWNLOAD_PROGRESS.update({
                                "percent": min(100, pct),
                                "current": fetched_so_far,
                                "message": f"Geladen ({source['type'].upper()}): {fetched_so_far} / {target_limit} Samples ({pct}%)",
                            })

            total_lines = 0
            if os.path.exists(output_path):
                with open(output_path, "r", encoding="utf-8") as f:
                    total_lines = sum(1 for _ in f)

            _DOWNLOAD_PROGRESS.update({
                "status": "completed",
                "percent": 100,
                "current": fetched_so_far,
                "message": f"Multi-Source Download abgeschlossen! {added_count} neue Samples hinzugefügt. (Gesamt: {total_lines})",
            })

        except Exception as exc:
            logger.error(f"Dataset download failed: {exc}")
            _DOWNLOAD_PROGRESS.update({
                "status": "error",
                "message": f"Download-Fehler: {exc}",
            })

    t = threading.Thread(target=_worker, daemon=True)
    t.start()

    return {
        "ok": True,
        "message": f"Multi-Source Download von {target_limit} Samples gestartet.",
        "progress": _DOWNLOAD_PROGRESS,
    }


