"""Read bounded GitHub CI evidence for one current pull-request head."""

import re
from datetime import datetime, timezone
from typing import Any

import httpx


class GitHubPullRequestCIError(Exception):
    pass


def _get(client: httpx.Client, path: str, token: str, *, params: dict[str, Any] | None = None) -> httpx.Response | None:
    try:
        response = client.get(
            f"https://api.github.com{path}", params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"},
        )
    except httpx.HTTPError:
        return None
    return response if response.status_code == 200 else None


def _head(response: httpx.Response | None, repo: str, number: int) -> str:
    if response is None:
        raise GitHubPullRequestCIError("GitHub could not return the current pull request. Check its access and retry.")
    try:
        body = response.json()
        sha = body["head"]["sha"]
        base_repo = body["base"]["repo"]["full_name"]
    except (ValueError, KeyError, TypeError):
        raise GitHubPullRequestCIError("GitHub returned incomplete pull-request metadata. Retry shortly.") from None
    if (not isinstance(body, dict) or type(body.get("number")) is not int or body.get("number") != number or body.get("state") != "open"
            or not isinstance(base_repo, str) or base_repo.casefold() != repo.casefold()
            or not isinstance(sha, str) or re.fullmatch(r"[0-9a-fA-F]{40}", sha) is None):
        raise GitHubPullRequestCIError("The selected pull request is no longer an open request in this repository. Refresh the review queue.")
    return sha.lower()


def read_pull_request_ci(client: httpx.Client, repo: str, number: int, token: str) -> dict[str, Any]:
    if not isinstance(repo, str) or re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", repo) is None:
        raise GitHubPullRequestCIError("The selected repository is invalid.")
    if type(number) is not int or number < 1 or not isinstance(token, str) or not token:
        raise GitHubPullRequestCIError("The selected pull request is invalid.")
    prefix = f"/repos/{repo}"
    pull_path = f"{prefix}/pulls/{number}"
    sha = _head(_get(client, pull_path, token), repo, number)
    check_response = _get(client, f"{prefix}/commits/{sha}/check-runs", token, params={"per_page": 100, "page": 1, "filter": "latest"})
    status_response = _get(client, f"{prefix}/commits/{sha}/statuses", token, params={"per_page": 100, "page": 1})
    checks: list[dict[str, str | None]] = []
    check_reason: str | None = None
    try:
        if check_response is None:
            raise ValueError
        body = check_response.json()
        rows, total = body["check_runs"], body["total_count"]
        if (not isinstance(rows, list) or type(total) is not int or total < 0 or total != len(rows) or total > 100
                or 'rel="next"' in check_response.headers.get("link", "")):
            raise ValueError
        for row in rows:
            name, state, conclusion, row_sha = row["name"], row["status"], row.get("conclusion"), row["head_sha"]
            if (not isinstance(name, str) or not name.strip() or len(name) > 255 or any(ord(c) < 32 for c in name)
                    or state not in {"queued", "in_progress", "completed", "waiting", "requested", "pending"}
                    or (conclusion is not None and conclusion not in {"success", "failure", "neutral", "cancelled", "skipped", "timed_out", "action_required", "stale", "startup_failure"})
                    or ((state == "completed") != (conclusion is not None))
                    or not isinstance(row_sha, str) or row_sha.lower() != sha):
                raise ValueError
            checks.append({"name": name.strip(), "status": state, "conclusion": conclusion})
    except (ValueError, TypeError, KeyError):
        checks = []
        check_reason = "Check-run inventory is unavailable or incomplete; verify GitHub Checks: read access and retry."

    statuses: list[dict[str, str]] = []
    status_reason: str | None = None
    try:
        if status_response is None:
            raise ValueError
        rows = status_response.json()
        if not isinstance(rows, list) or len(rows) > 100 or 'rel="next"' in status_response.headers.get("link", ""):
            raise ValueError
        seen: set[str] = set()
        for row in rows:
            name, state = row["context"], row["state"]
            if (not isinstance(name, str) or not name.strip() or len(name) > 255 or any(ord(c) < 32 for c in name)
                    or state not in {"pending", "success", "failure", "error"}):
                raise ValueError
            # GitHub returns the newest status first; preserve only the newest per context.
            name = name.strip()
            if name.casefold() not in seen:
                statuses.append({"name": name, "state": state})
                seen.add(name.casefold())
    except (ValueError, TypeError, KeyError):
        statuses = []
        status_reason = "Commit-status inventory is unavailable or incomplete; verify GitHub Commit statuses: read access and retry."

    if _head(_get(client, pull_path, token), repo, number) != sha:
        raise GitHubPullRequestCIError("The pull-request head changed while checks were loading. Refresh and retry.")
    return {"repository": repo, "number": number, "head_sha": sha, "observed_at": datetime.now(timezone.utc).isoformat(),
            "checks": checks, "check_reason": check_reason, "statuses": statuses, "status_reason": status_reason}
