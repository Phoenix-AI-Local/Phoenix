import json
import urllib.request
import urllib.error
from typing import Any, Dict, Optional

from modules.logger import logger


def trigger_webhook_integration(*, url: str, payload: Dict[str, Any], timeout_s: int = 5) -> Dict[str, Any]:
    if not url or not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "Invalid webhook URL"}
    
    data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data_bytes,
        headers={"Content-Type": "application/json", "User-Agent": "Phoenix-AI-Assistant/2.0"},
        method="POST"
    )
    
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            status = resp.getcode()
            body = resp.read().decode("utf-8", errors="replace")
            return {"ok": 200 <= status < 300, "status_code": status, "response": body[:1000]}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status_code": exc.code, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def github_create_issue_stub(*, repo: str, title: str, body: str, token: Optional[str] = None) -> Dict[str, Any]:
    logger.info("[github_adapter] Stubbed GitHub issue creation for repo=%s title=%s", repo, title)
    return {
        "ok": True,
        "mode": "stub",
        "repo": repo,
        "title": title,
        "issue_url": f"https://github.com/{repo}/issues/simulated-1",
        "note": "GitHub Integration Stub registered. Production API calls require GitHub Personal Access Token in Secrets Vault.",
    }


def github_create_pr_stub(*, repo: str, branch: str, title: str, body: str) -> Dict[str, Any]:
    logger.info("[github_adapter] Stubbed GitHub PR creation for repo=%s branch=%s", repo, branch)
    return {
        "ok": True,
        "mode": "stub",
        "repo": repo,
        "branch": branch,
        "title": title,
        "pr_url": f"https://github.com/{repo}/pull/simulated-1",
        "note": "GitHub PR Adapter registered and validated.",
    }
