"""Server-side GitHub App authentication and bounded repository discovery."""

from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from app.integration_connectors import ConnectorError, DiscoveredResource, VerifiedAccount
from app.platform_credentials import resolve_platform_values
from app.settings import GITHUB_APP_ID, GITHUB_APP_PRIVATE_KEY, GITHUB_APP_SLUG

GITHUB_API = "https://api.github.com"
GITHUB_API_VERSION = "2026-03-10"
MAX_REPOSITORY_DISCOVERY = 1000
MAX_SCOPED_REPOSITORIES = 500


class GitHubAppError(ConnectorError):
    def __init__(self, code: str, message: str):
        super().__init__(code, message)


def installation_authorization_url(app_slug: str, state: str, account_login: str | None = None) -> str:
    query = {"state": state}
    path = f"https://github.com/apps/{app_slug}/installations/new"
    if account_login:
        if re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", account_login) is None:
            raise GitHubAppError("github_account_not_found", "Enter a GitHub account or organization name, not a URL.")
        # This public lookup carries no installation token or tenant credentials.
        try:
            with _client() as client:
                response = client.get(f"{GITHUB_API}/users/{account_login}", follow_redirects=False)
        except httpx.HTTPError:
            raise GitHubAppError("github_unavailable", "GitHub is temporarily unavailable. Try again shortly.") from None
        if response.status_code == 404:
            raise GitHubAppError("github_account_not_found", "That GitHub account or organization was not found.")
        if response.status_code != 200:
            raise GitHubAppError("github_unavailable", "GitHub is temporarily unavailable. Try again shortly.")
        try:
            account_id = response.json().get("id")
        except (ValueError, AttributeError):
            account_id = None
        if not isinstance(account_id, int) or isinstance(account_id, bool) or account_id < 1:
            raise GitHubAppError("github_invalid_response", "GitHub returned an invalid account response.")
        path += "/permissions"
        query["suggested_target_id"] = str(account_id)
    return f"{path}?{urlencode(query)}"


def _app_config() -> dict[str, str]:
    return resolve_platform_values("github_app", {
        "app_id": GITHUB_APP_ID,
        "slug": GITHUB_APP_SLUG,
        "private_key": GITHUB_APP_PRIVATE_KEY,
    })


def github_app_is_configured(*, require_slug: bool = False) -> bool:
    config = _app_config()
    return bool(
        re.fullmatch(r"[1-9][0-9]{0,19}", config.get("app_id", "")) is not None
        and config.get("private_key", "").strip()
        and (not require_slug or re.fullmatch(r"[A-Za-z0-9-]{1,100}", config.get("slug", "")) is not None)
    )


def require_github_app_configuration(*, require_slug: bool = False) -> None:
    if not github_app_is_configured(require_slug=require_slug):
        raise GitHubAppError(
            "github_app_not_configured",
            "GitHub App sign-in is not configured for this EngOS deployment.",
        )


def create_app_jwt(now_seconds: int | None = None) -> str:
    require_github_app_configuration()
    config = _app_config()
    now = int(time.time()) if now_seconds is None else int(now_seconds)
    try:
        return jwt.encode(
            {"iat": now - 30, "exp": now + 540, "iss": str(config["app_id"])},
            config["private_key"],
            algorithm="RS256",
        )
    except Exception:
        raise GitHubAppError("github_app_not_configured", "GitHub App signing configuration is invalid.") from None


def _client() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(15.0, connect=5.0),
        follow_redirects=False,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "EngOS-Integration/1.0",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
        },
    )


def _request_json(
    client: httpx.Client,
    method: str,
    path: str,
    *,
    token: str,
    params: dict[str, int] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        response = client.request(
            method,
            f"{GITHUB_API}{path}",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            json=body,
        )
    except httpx.HTTPError:
        raise GitHubAppError("github_unavailable", "GitHub could not be reached. Try again shortly.") from None
    if response.status_code in {401, 403}:
        raise GitHubAppError(
            "github_app_permissions",
            "GitHub denied the request. Check that the EngOS GitHub App has the required read permissions.",
        )
    if response.status_code == 404:
        raise GitHubAppError("github_installation_not_found", "The GitHub App installation is unavailable.")
    if response.status_code == 429 or response.status_code >= 500:
        raise GitHubAppError("github_unavailable", "GitHub is temporarily unavailable. Try again shortly.")
    if response.status_code < 200 or response.status_code >= 300:
        raise GitHubAppError("github_request_failed", "GitHub rejected the EngOS App request.")
    try:
        payload = response.json()
    except ValueError:
        raise GitHubAppError("github_invalid_response", "GitHub returned an invalid response.") from None
    if not isinstance(payload, dict):
        raise GitHubAppError("github_invalid_response", "GitHub returned an invalid response.")
    return payload


def _valid_installation_id(installation_id: Any) -> str:
    value = str(installation_id or "")
    if re.fullmatch(r"[1-9][0-9]{0,19}", value) is None:
        raise GitHubAppError("github_installation_not_found", "The GitHub App installation is unavailable.")
    return value


def get_installation(installation_id: str) -> dict[str, Any]:
    installation_id = _valid_installation_id(installation_id)
    with _client() as client:
        installation = _request_json(
            client,
            "GET",
            f"/app/installations/{installation_id}",
            token=create_app_jwt(),
        )
    try:
        expected_app_id = int(_app_config()["app_id"])
        actual_app_id = int(installation.get("app_id"))
    except (TypeError, ValueError):
        raise GitHubAppError("github_installation_not_found", "The GitHub App installation is unavailable.") from None
    account = installation.get("account")
    if (
        expected_app_id != actual_app_id
        or not isinstance(account, dict)
        or not isinstance(account.get("id"), int)
        or isinstance(account.get("id"), bool)
        or not isinstance(account.get("login"), str)
        or not account["login"].strip()
        or installation.get("suspended_at")
    ):
        raise GitHubAppError("github_installation_not_found", "The GitHub App installation is unavailable.")
    return installation


def mint_installation_access_token(
    installation_id: str,
    repositories: list[str] | None = None,
) -> str:
    installation_id = _valid_installation_id(installation_id)
    body: dict[str, Any] = {}
    if repositories is not None:
        normalized = sorted(set(name.strip() for name in repositories if isinstance(name, str) and name.strip()))
        if not normalized or len(normalized) > MAX_SCOPED_REPOSITORIES:
            raise GitHubAppError("github_repository_scope_invalid", "Select a valid set of repositories before syncing.")
        if any(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", name) is None for name in normalized):
            raise GitHubAppError("github_repository_scope_invalid", "A selected repository has an invalid identifier.")
        installation = get_installation(installation_id)
        owner = str(installation.get("account", {}).get("login", ""))
        if not owner or any(name.split("/", 1)[0].casefold() != owner.casefold() for name in normalized):
            raise GitHubAppError("github_repository_scope_invalid", "A selected repository does not belong to this installation.")
        body["repositories"] = [name.split("/", 1)[1] for name in normalized]
    with _client() as client:
        payload = _request_json(
            client,
            "POST",
            f"/app/installations/{installation_id}/access_tokens",
            token=create_app_jwt(),
            body=body,
        )
    access_token = payload.get("token")
    if not isinstance(access_token, str) or not access_token.strip():
        raise GitHubAppError("github_invalid_response", "GitHub did not issue an installation access token.")
    return access_token


def list_installation_repositories(access_token: str) -> tuple[tuple[DiscoveredResource, ...], bool]:
    resources: list[DiscoveredResource] = []
    truncated = False
    with _client() as client:
        for page in range(1, MAX_REPOSITORY_DISCOVERY // 100 + 1):
            payload = _request_json(
                client,
                "GET",
                "/installation/repositories",
                token=access_token,
                params={"per_page": 100, "page": page},
            )
            items = payload.get("repositories")
            if not isinstance(items, list) or len(items) > 100:
                raise GitHubAppError("github_invalid_response", "GitHub returned an invalid repository inventory.")
            for item in items:
                if not isinstance(item, dict):
                    truncated = True
                    continue
                full_name = item.get("full_name")
                repository_id = item.get("id")
                owner = item.get("owner")
                if (
                    not isinstance(full_name, str)
                    or re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", full_name) is None
                    or not isinstance(repository_id, int)
                    or isinstance(repository_id, bool)
                    or repository_id < 1
                    or not isinstance(owner, dict)
                    or not isinstance(owner.get("login"), str)
                ):
                    truncated = True
                    continue
                name = str(item.get("name") or full_name.split("/", 1)[1])[:255]
                html_url = item.get("html_url")
                default_branch = item.get("default_branch")
                resources.append(DiscoveredResource(
                    resource_type="repository",
                    external_id=full_name,
                    name=name,
                    url=html_url if isinstance(html_url, str) and html_url.startswith("https://github.com/") else None,
                    metadata={
                        "repository_id": repository_id,
                        "owner": owner["login"][:100],
                        "default_branch": default_branch[:255] if isinstance(default_branch, str) else "",
                    },
                ))
            total_count = payload.get("total_count")
            if isinstance(total_count, int) and total_count > MAX_REPOSITORY_DISCOVERY:
                truncated = True
            if len(items) < 100 or len(resources) >= MAX_REPOSITORY_DISCOVERY:
                break
        else:
            truncated = True
    return tuple(resources[:MAX_REPOSITORY_DISCOVERY]), truncated


def discover_installation(installation_id: str) -> VerifiedAccount:
    installation = get_installation(installation_id)
    access_token = mint_installation_access_token(installation_id)
    resources, truncated = list_installation_repositories(access_token)
    account = installation["account"]
    account_name = str(account["login"])[:200]
    target_type = str(installation.get("target_type") or account.get("type") or "GitHub account")[:40]
    from app.github_projects import discover_github_projects

    with _client() as client:
        projects, project_discovery_status = discover_github_projects(client, access_token, account_name, target_type)
    permissions = installation.get("permissions")
    safe_permissions = sorted(
        f"{key}: {value}"
        for key, value in permissions.items()
        if isinstance(key, str) and isinstance(value, str)
    ) if isinstance(permissions, dict) else []
    return VerifiedAccount(
        external_id=_valid_installation_id(installation_id),
        name=f"{account_name} ({target_type})",
        resources=resources + projects,
        safe_settings={
            "installation_id": _valid_installation_id(installation_id),
            "account_login": account_name,
            "account_type": target_type,
            "repository_selection": installation.get("repository_selection")
            if installation.get("repository_selection") in {"all", "selected"}
            else "unknown",
            "granted_permissions": safe_permissions,
            "repository_count": len(resources),
            "repository_inventory_truncated": truncated,
            "project_count": len(projects),
            "project_discovery_status": project_discovery_status,
        },
    )


def credentials_for_selected_repositories(
    credentials: dict[str, Any],
    repositories: list[str],
    *,
    include_projects: bool = False,
) -> dict[str, Any]:
    if credentials.get("auth_type") != "github_app":
        return credentials
    installation_id = _valid_installation_id(credentials.get("installation_id"))
    access_token = mint_installation_access_token(installation_id, repositories) if repositories else ""
    # The short-lived installation tokens exist only in this returned in-memory sync payload.
    scoped = {**credentials, "personal_access_token": access_token}
    if include_projects:
        # Projects are owner-level; a repository-scoped token would redact items from other repositories.
        scoped["github_projects_token"] = mint_installation_access_token(installation_id)
    return scoped
