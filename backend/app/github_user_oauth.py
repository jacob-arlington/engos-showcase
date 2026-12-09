"""Verify a GitHub App user separately from its repository installation."""

from __future__ import annotations

import re
from urllib.parse import urlencode, urlsplit

import httpx

from app.github_app import GitHubAppError, _client, _request_json, _valid_installation_id


def _valid_redirect_uri(redirect_uri: str) -> bool:
    try:
        redirect = urlsplit(redirect_uri)
        return (redirect.scheme == "https" and bool(redirect.hostname) and not redirect.username
                and not redirect.password and not redirect.query and not redirect.fragment
                and redirect.port in (None, 443))
    except ValueError:
        return False


def user_authorization_url(client_id: str, redirect_uri: str, state: str, challenge: str) -> str:
    if (re.fullmatch(r"[A-Za-z0-9._-]{1,128}", client_id or "") is None or not _valid_redirect_uri(redirect_uri)
            or re.fullmatch(r"[A-Za-z0-9_-]{32,128}", state or "") is None
            or re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge or "") is None):
        raise GitHubAppError("github_user_oauth_invalid", "GitHub user authorization is not configured correctly.")
    return "https://github.com/login/oauth/authorize?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
    })


def exchange_user_code(client_id: str, client_secret: str, code: str, redirect_uri: str, verifier: str) -> str:
    if (re.fullmatch(r"[A-Za-z0-9._-]{1,128}", client_id or "") is None or not client_secret
            or not _valid_redirect_uri(redirect_uri) or not code or len(code) > 8192
            or re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier or "") is None):
        raise GitHubAppError("github_user_oauth_invalid", "GitHub user authorization could not be completed.")
    try:
        with _client() as client:
            response = client.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"},
                                   data={"client_id": client_id, "client_secret": client_secret, "code": code,
                                         "redirect_uri": redirect_uri, "code_verifier": verifier})
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        raise GitHubAppError("github_user_oauth_failed", "GitHub user authorization could not be completed.") from None
    token = payload.get("access_token") if isinstance(payload, dict) else None
    token_type = payload.get("token_type") if isinstance(payload, dict) else None
    if (response.status_code != 200 or not isinstance(token, str)
            or re.fullmatch(r"[A-Za-z0-9_]{1,8192}", token) is None
            or not isinstance(token_type, str) or token_type.casefold() != "bearer"):
        raise GitHubAppError("github_user_oauth_failed", "GitHub user authorization could not be completed.")
    return token


def verify_user_installation(token: str, installation_id: str) -> tuple[int, list[str]]:
    """Return the user ID and complete repository scope for this installation."""
    if not isinstance(token, str) or re.fullmatch(r"[A-Za-z0-9_]{1,8192}", token) is None:
        raise GitHubAppError("github_user_invalid", "GitHub user authorization could not be verified.")
    installation_id = _valid_installation_id(installation_id)
    with _client() as client:
        user = _request_json(client, "GET", "/user", token=token)
        user_id = user.get("id")
        if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id < 1:
            raise GitHubAppError("github_user_invalid", "GitHub did not return a valid user identity.")
        installation_found = False
        for page in range(1, 11):
            result = _request_json(client, "GET", "/user/installations", token=token,
                                   params={"per_page": 100, "page": page})
            installations = result.get("installations")
            if not isinstance(installations, list) or len(installations) > 100:
                raise GitHubAppError("github_user_invalid", "GitHub returned an invalid installation list.")
            for item in installations:
                identity = item.get("id") if isinstance(item, dict) else None
                if not isinstance(identity, int) or isinstance(identity, bool) or identity < 1:
                    raise GitHubAppError("github_user_invalid", "GitHub returned an invalid installation list.")
                if str(identity) == installation_id:
                    installation_found = True
                    break
            if installation_found:
                break
            if len(installations) < 100:
                raise GitHubAppError("github_user_installation_unavailable", "This GitHub user cannot access the selected app installation.")
        if not installation_found:
            raise GitHubAppError("github_user_installation_incomplete", "GitHub returned too many installations to verify access.")
        repositories = []
        for page in range(1, 11):
            result = _request_json(client, "GET", f"/user/installations/{installation_id}/repositories", token=token,
                                   params={"per_page": 100, "page": page})
            rows = result.get("repositories")
            if not isinstance(rows, list) or len(rows) > 100:
                raise GitHubAppError("github_user_invalid", "GitHub returned an invalid repository list.")
            for item in rows:
                identity = item.get("id") if isinstance(item, dict) else None
                if not isinstance(identity, int) or isinstance(identity, bool) or identity < 1:
                    raise GitHubAppError("github_user_invalid", "GitHub returned an invalid repository list.")
                repositories.append(str(identity))
            if len(rows) < 100:
                if len(set(repositories)) != len(repositories):
                    raise GitHubAppError("github_user_invalid", "GitHub returned duplicate repositories.")
                return user_id, repositories
        raise GitHubAppError("github_user_repository_incomplete", "GitHub returned too many repositories to verify access.")
