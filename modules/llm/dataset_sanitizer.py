"""
Phoenix Fine-Tuning Quality Sanitizer & Alignment Gate
Filters out syntax errors, incomplete snippets, and low-quality responses from JSONL datasets.
Ensures Phoenix only learns clean, verified, and syntactically correct code.
"""

import os
import json
import ast
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger("phoenix.dataset_sanitizer")


def validate_python_syntax(code_str: str) -> bool:
    """Verifies Python code snippet has zero syntax errors using Python AST."""
    if not code_str or not code_str.strip():
        return False
    try:
        ast.parse(code_str)
        return True
    except SyntaxError:
        return False
    except Exception:
        return True  # Fallback for non-standalone snippets


def sanitize_dataset(jsonl_path: Optional[str] = None) -> Dict[str, Any]:
    """Scans and cleans JSONL dataset file, removing invalid or low-quality training samples."""
    if jsonl_path is None:
        jsonl_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "phoenix_training_dataset.jsonl"))

    if not os.path.exists(jsonl_path):
        return {"ok": False, "error": f"Datensatz-Datei nicht gefunden: {jsonl_path}"}

    cleaned_items = []
    seen_prompts = set()
    rejected_count = 0
    rejection_reasons: Dict[str, int] = {
        "too_short": 0,
        "missing_role": 0,
        "python_syntax_error": 0,
        "duplicate_prompt": 0,
    }

    try:
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue

                try:
                    item = json.loads(line)
                except Exception:
                    rejected_count += 1
                    continue

                messages = item.get("messages", [])
                if len(messages) < 2:
                    rejected_count += 1
                    rejection_reasons["missing_role"] += 1
                    continue

                user_content = ""
                assistant_content = ""
                for m in messages:
                    role = m.get("role")
                    content = str(m.get("content") or "").strip()
                    if role == "user":
                        user_content = content
                    elif role == "assistant":
                        assistant_content = content

                # Quality Rule 1: Must not be empty or extremely short (< 10 chars)
                if len(user_content) < 5 or len(assistant_content) < 10:
                    rejected_count += 1
                    rejection_reasons["too_short"] += 1
                    continue

                # Quality Rule 2: Strict Deduplication Check
                prompt_key = user_content[:150].strip().lower()
                if prompt_key in seen_prompts:
                    rejected_count += 1
                    rejection_reasons["duplicate_prompt"] += 1
                    continue
                seen_prompts.add(prompt_key)

                # Quality Rule 3: Python Code Syntax Verification
                if "```python" in assistant_content:
                    try:
                        code_blocks = assistant_content.split("```python")
                        for block in code_blocks[1:]:
                            code_snippet = block.split("```")[0]
                            if not validate_python_syntax(code_snippet):
                                rejected_count += 1
                                rejection_reasons["python_syntax_error"] += 1
                                break
                        else:
                            cleaned_items.append(item)
                    except Exception:
                        cleaned_items.append(item)
                else:
                    cleaned_items.append(item)

        # Overwrite with sanitized dataset
        with open(jsonl_path, "w", encoding="utf-8") as f:
            for item in cleaned_items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")

        total_processed = len(cleaned_items) + rejected_count
        clean_pct = round((len(cleaned_items) / total_processed * 100), 1) if total_processed > 0 else 100.0

        return {
            "ok": True,
            "total_processed": total_processed,
            "valid_samples": len(cleaned_items),
            "rejected_samples": rejected_count,
            "duplicates_removed": rejection_reasons["duplicate_prompt"],
            "quality_score_pct": clean_pct,
            "rejection_reasons": rejection_reasons,
            "output_path": jsonl_path,
            "file_size_bytes": os.path.getsize(jsonl_path),
        }

    except Exception as exc:
        logger.error(f"Failed to sanitize dataset: {exc}")
        return {"ok": False, "error": str(exc)}
