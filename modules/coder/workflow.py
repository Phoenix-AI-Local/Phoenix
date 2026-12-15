import hashlib
import json
import secrets
import uuid
from typing import Dict, Optional

from . import repository


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_proposal_record(
    *,
    db_path: str,
    utc_now: str,
    proposal_patch: Dict,
    find_text: str,
    replace_text: str,
    expected_count: Optional[int],
    created_by: str,
    note: str,
) -> Dict:
    proposal_id = str(uuid.uuid4())
    approval_token = secrets.token_urlsafe(24)
    token_hash = hash_token(approval_token)
    created_at = utc_now

    repository.insert_proposal(
        path=db_path,
        proposal_id=proposal_id,
        file_path=proposal_patch["file"],
        find_text=find_text,
        replace_text=replace_text,
        expected_count=expected_count,
        replacements=proposal_patch["replacements"],
        diff=proposal_patch["diff"],
        created_at=created_at,
        created_by=created_by,
        note=note,
        approval_token_hash=token_hash,
    )

    return {
        "proposal_id": proposal_id,
        "approval_token": approval_token,
        "created_at": created_at,
    }


def approve_proposal_record(*, db_path: str, proposal_id: str, approved_at: str, approved_by: str) -> None:
    repository.set_proposal_approved(
        path=db_path,
        proposal_id=proposal_id,
        approved_at=approved_at,
        approved_by=approved_by,
    )


def apply_proposal_record(
    *,
    db_path: str,
    proposal_id: str,
    status: str,
    applied_at: str,
    applied_by: str,
    apply_ok: int,
    apply_error: Optional[str],
    verify_ok: int,
    verify_report: Dict,
) -> None:
    repository.set_proposal_applied(
        path=db_path,
        proposal_id=proposal_id,
        status=status,
        applied_at=applied_at,
        applied_by=applied_by,
        apply_ok=apply_ok,
        apply_error=apply_error,
        verify_ok=verify_ok,
        verify_report_json=json.dumps(verify_report or {}, ensure_ascii=False),
    )
