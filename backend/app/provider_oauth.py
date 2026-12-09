"""Server-side OAuth flows for read-only project integrations."""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from app.settings import (
    ATLASSIAN_OAUTH_CLIENT_ID,
    ATLASSIAN_OAUTH_CLIENT_SECRET,
    BAMBOOHR_OAUTH_CLIENT_ID,
    BAMBOOHR_OAUTH_CLIENT_SECRET,
    FIGMA_OAUTH_CLIENT_ID,
    FIGMA_OAUTH_CLIENT_SECRET,
    GITLAB_OAUTH_CLIENT_ID,
    GITLAB_OAUTH_CLIENT_SECRET,
    FRONTEND_PUBLIC_URL,
    GOOGLE_OAUTH_CLIENT_ID,
    GOOGLE_OAUTH_CLIENT_SECRET,
    MICROSOFT_OAUTH_CLIENT_ID,
    MICROSOFT_OAUTH_CLIENT_SECRET,
    POSTHOG_EU_OAUTH_CLIENT_ID,
    POSTHOG_EU_OAUTH_CLIENT_SECRET,
    POSTHOG_US_OAUTH_CLIENT_ID,
    POSTHOG_US_OAUTH_CLIENT_SECRET,
    SLACK_OAUTH_CLIENT_ID,
    SLACK_OAUTH_CLIENT_SECRET,
    SURVEYMONKEY_OAUTH_CLIENT_ID,
    SURVEYMONKEY_OAUTH_CLIENT_SECRET,
    ZOOM_OAUTH_CLIENT_ID,
    ZOOM_OAUTH_CLIENT_SECRET,
)


class OAuthProviderError(Exception):
    def __init__(
        self,
        code: str,
        *,
        provider_error: str | None = None,
        provider_error_category: str | None = None,
        response_type: str | None = None,
        http_status: int | None = None,
    ):
        self.code = code
        self.provider_error = provider_error
        self.provider_error_category = provider_error_category
        self.response_type = response_type
        self.http_status = http_status
        super().__init__(code)


OAUTH_PROVIDERS = frozenset({
    "jira",
    "azure_devops",
    "gitlab_ci",
    "posthog",
    "bamboohr",
    "slack",
    "microsoft_teams",
    "gmail",
    "google_meet",
    "outlook",
    "figma",
    "surveymonkey",
    "zoom",
})

_MICROSOFT_GRAPH_SCOPES = {
    "microsoft_teams": (
        "openid profile offline_access User.Read Team.ReadBasic.All TeamMember.Read.All "
        "Channel.ReadBasic.All ChannelMessage.Read.All"
    ),
    "outlook": "openid profile offline_access User.Read Mail.Read",
}
_ADO_SCOPE = "openid profile offline_access " + " ".join(
    f"https://app.vssps.visualstudio.com/{scope}"
    for scope in ("vso.profile", "vso.project", "vso.work", "vso.release", "vso.code")
)
_GOOGLE_MEET_SCOPE = "openid email profile https://www.googleapis.com/auth/meetings.space.readonly"
_POSTHOG_REQUIRED_SCOPES = "openid project:read event_definition:read feature_flag:read query:read"
_POSTHOG_OPTIONAL_SCOPES = "property_definition:read"
_POSTHOG_SCOPES = f"{_POSTHOG_REQUIRED_SCOPES} {_POSTHOG_OPTIONAL_SCOPES}"
_SAFE_OAUTH_ERROR_CODES = frozenset({
    "invalid_client",
    "invalid_grant",
    "invalid_request",
    "invalid_scope",
    "unauthorized_client",
    "unsupported_grant_type",
})
_BAMBOOHR_SCOPES = "report offline_access"
_OAUTH_SCOPES = {
    "jira": "read:jira-user read:jira-work read:project:jira read:issue.changelog:jira "
            "read:board-scope:jira-software read:board-scope.admin:jira-software "
            "read:issue-details:jira read:jql:jira read:sprint:jira-software offline_access",
    "gitlab_ci": "read_api",
    "posthog": _POSTHOG_SCOPES,
    "bamboohr": _BAMBOOHR_SCOPES,
    "slack": "channels:read channels:history groups:read groups:history",
    "gmail": "openid email https://www.googleapis.com/auth/gmail.metadata "
             "https://www.googleapis.com/auth/gmail.labels",
    "google_meet": _GOOGLE_MEET_SCOPE,
    "figma": "current_user:read file_metadata:read file_content:read folders:read",
}
_CLIENT_CREDENTIALS = {
    "jira": (ATLASSIAN_OAUTH_CLIENT_ID, ATLASSIAN_OAUTH_CLIENT_SECRET),
    "gitlab_ci": (GITLAB_OAUTH_CLIENT_ID, GITLAB_OAUTH_CLIENT_SECRET),
    "azure_devops": (MICROSOFT_OAUTH_CLIENT_ID, MICROSOFT_OAUTH_CLIENT_SECRET),
    "microsoft_teams": (MICROSOFT_OAUTH_CLIENT_ID, MICROSOFT_OAUTH_CLIENT_SECRET),
    "outlook": (MICROSOFT_OAUTH_CLIENT_ID, MICROSOFT_OAUTH_CLIENT_SECRET),
    "slack": (SLACK_OAUTH_CLIENT_ID, SLACK_OAUTH_CLIENT_SECRET),
    "gmail": (GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET),
    "google_meet": (GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET),
    "figma": (FIGMA_OAUTH_CLIENT_ID, FIGMA_OAUTH_CLIENT_SECRET),
    "surveymonkey": (SURVEYMONKEY_OAUTH_CLIENT_ID, SURVEYMONKEY_OAUTH_CLIENT_SECRET),
    "zoom": (ZOOM_OAUTH_CLIENT_ID, ZOOM_OAUTH_CLIENT_SECRET),
    "bamboohr": (BAMBOOHR_OAUTH_CLIENT_ID, BAMBOOHR_OAUTH_CLIENT_SECRET),
}
_POSTHOG_CLIENT_CREDENTIALS = {
    "us.posthog.com": (POSTHOG_US_OAUTH_CLIENT_ID, POSTHOG_US_OAUTH_CLIENT_SECRET),
    "eu.posthog.com": (POSTHOG_EU_OAUTH_CLIENT_ID, POSTHOG_EU_OAUTH_CLIENT_SECRET),
}

_PLATFORM_CREDENTIAL_GROUPS = {
    "jira": "atlassian",
    "azure_devops": "microsoft",
    "microsoft_teams": "microsoft",
    "outlook": "microsoft",
    "gmail": "google",
    "google_meet": "google",
    "gitlab_ci": "gitlab",
    "slack": "slack",
    "figma": "figma",
    "surveymonkey": "surveymonkey",
    "zoom": "zoom",
    "bamboohr": "bamboohr",
}

_SLACK_ACCESS_TOKEN_PREFIXES = ("xoxb-", "xoxp-", "xoxa-", "xoxr-", "xoxc-", "xoxd-", "xapp-")


def slack_client_secret_looks_like_access_token(secret: str) -> bool:
    """Reject Slack access/app tokens accidentally configured as an OAuth client secret."""
    return secret.strip().casefold().startswith(_SLACK_ACCESS_TOKEN_PREFIXES)


def _resolved_pair(group_id: str, fallback: tuple[str, str]) -> tuple[str, str]:
    from app.platform_credentials import resolve_platform_values

    values = resolve_platform_values(group_id, {"client_id": fallback[0], "client_secret": fallback[1]})
    return values.get("client_id", ""), values.get("client_secret", "")


def configured_posthog_regions() -> tuple[str, ...]:
    """Return configured PostHog Cloud hosts without exposing client credentials."""
    return tuple(
        f"https://{host}"
        for host, fallback in _POSTHOG_CLIENT_CREDENTIALS.items()
        for client_id, client_secret in (_resolved_pair("posthog_us" if host.startswith("us.") else "posthog_eu", fallback),)
        if client_id and client_secret
    )


def provider_is_configured(provider: str, context: dict[str, str] | None = None) -> bool:
    if provider not in OAUTH_PROVIDERS:
        return False
    if provider == "posthog":
        if context is None:
            return bool(configured_posthog_regions())
        try:
            base_url = _posthog_base_url(context.get("base_url", ""))
        except OAuthProviderError:
            return False
        client_id, client_secret = _client_credentials(provider, context)
        return bool(client_id and client_secret)
    client_id, client_secret = _client_credentials(provider, context)
    if provider == "slack" and slack_client_secret_looks_like_access_token(client_secret):
        return False
    return bool(client_id and client_secret)


def _posthog_base_url(value: str) -> str:
    try:
        parsed = httpx.URL(value.strip())
    except Exception:
        raise OAuthProviderError("invalid_context") from None
    if (
        parsed.scheme != "https"
        or parsed.host not in _POSTHOG_CLIENT_CREDENTIALS
        or parsed.port not in (None, 443)
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise OAuthProviderError("invalid_context")
    return f"https://{parsed.host}"


def _bamboohr_company_domain(value: str) -> str:
    domain = value.strip().casefold().removesuffix(".bamboohr.com")
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", domain):
        raise OAuthProviderError("invalid_context")
    return domain


def _client_credentials(provider: str, context: dict[str, str] | None = None) -> tuple[str, str]:
    if provider == "posthog":
        values = context or {}
        base_url = _posthog_base_url(values.get("base_url", ""))
        host = httpx.URL(base_url).host
        group_id = "posthog_us" if host.startswith("us.") else "posthog_eu"
        return _resolved_pair(group_id, _POSTHOG_CLIENT_CREDENTIALS[host])
    fallback = _CLIENT_CREDENTIALS.get(provider, ("", ""))
    group_id = _PLATFORM_CREDENTIAL_GROUPS.get(provider)
    return _resolved_pair(group_id, fallback) if group_id else fallback


def callback_uri(provider: str) -> str:
    if provider not in OAUTH_PROVIDERS:
        raise OAuthProviderError("unsupported_provider")
    return f"{FRONTEND_PUBLIC_URL}/api/integrations/oauth/{provider}/callback"


def new_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _ado_authority(context: dict[str, str]) -> str:
    tenant_id = context.get("tenant_id", "").strip().lower()
    if tenant_id and not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", tenant_id):
        raise OAuthProviderError("invalid_context")
    return tenant_id or "organizations"


def authorization_url(
    provider: str,
    state: str,
    context: dict[str, str],
    code_challenge: str | None = None,
) -> str:
    if not provider_is_configured(provider, context):
        raise OAuthProviderError("not_configured")
    client_id, _ = _client_credentials(provider, context)
    if not client_id:
        raise OAuthProviderError("not_configured")
    redirect_uri = callback_uri(provider)
    if provider == "jira":
        params = {
            "audience": "api.atlassian.com",
            "client_id": client_id,
            "scope": _OAUTH_SCOPES[provider],
            "redirect_uri": redirect_uri,
            "state": state,
            "response_type": "code",
            "prompt": "consent",
        }
        endpoint = "https://auth.atlassian.com/authorize"
    elif provider == "slack":
        params = {
            "client_id": client_id,
            "scope": _OAUTH_SCOPES[provider],
            "redirect_uri": redirect_uri,
            "state": state,
        }
        endpoint = "https://slack.com/oauth/v2/authorize"
    elif provider == "gitlab_ci":
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": _OAUTH_SCOPES[provider],
            "state": state,
        }
        if code_challenge:
            params.update({"code_challenge": code_challenge, "code_challenge_method": "S256"})
        endpoint = "https://gitlab.com/oauth/authorize"
    elif provider == "posthog":
        base_url = _posthog_base_url(context.get("base_url", ""))
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": _OAUTH_SCOPES[provider],
            "state": state,
            "code_challenge": code_challenge or "",
            "code_challenge_method": "S256",
        }
        endpoint = f"{base_url}/oauth/authorize/"
    elif provider == "bamboohr":
        company_domain = _bamboohr_company_domain(context.get("company_domain", ""))
        params = {
            "request": "authorize",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": _OAUTH_SCOPES[provider],
            "state": state,
        }
        endpoint = f"https://{company_domain}.bamboohr.com/authorize.php"
    elif provider == "surveymonkey":
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "state": state,
        }
        endpoint = "https://api.surveymonkey.com/oauth/authorize"
    elif provider == "zoom":
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "state": state,
        }
        endpoint = "https://zoom.us/oauth/authorize"
    elif provider in {"microsoft_teams", "outlook", "azure_devops"}:
        authority = _ado_authority(context) if provider == "azure_devops" else "common"
        params = {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": _ADO_SCOPE if provider == "azure_devops" else _MICROSOFT_GRAPH_SCOPES[provider],
            "state": state,
            "prompt": "select_account",
        }
        if code_challenge:
            params.update({"code_challenge": code_challenge, "code_challenge_method": "S256"})
        endpoint = f"https://login.microsoftonline.com/{authority}/oauth2/v2.0/authorize"
    elif provider in {"gmail", "google_meet"}:
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": _OAUTH_SCOPES[provider],
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
        if code_challenge:
            params.update({"code_challenge": code_challenge, "code_challenge_method": "S256"})
        endpoint = "https://accounts.google.com/o/oauth2/v2/auth"
    else:
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": _OAUTH_SCOPES[provider],
            "state": state,
            "response_type": "code",
        }
        if code_challenge:
            params.update({"code_challenge": code_challenge, "code_challenge_method": "S256"})
        endpoint = "https://www.figma.com/oauth"
    if provider == "azure_devops":
        organization_url = context.get("organization_url", "").strip().rstrip("/")
        if not re.fullmatch(r"https://(?:dev\.azure\.com/[^/?#]+|[A-Za-z0-9-]+\.visualstudio\.com)", organization_url, re.I):
            raise OAuthProviderError("invalid_context")
    if provider == "figma":
        team_id = context.get("team_id", "").strip()
        if team_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", team_id):
            raise OAuthProviderError("invalid_context")
    return f"{endpoint}?{urlencode(params)}"


def provider_context(provider: str, context: dict[str, str]) -> dict[str, str]:
    if provider == "posthog":
        base_url = _posthog_base_url(context.get("base_url", ""))
        return {"base_url": base_url}
    if provider == "bamboohr":
        company_domain = _bamboohr_company_domain(context.get("company_domain", ""))
        return {"company_domain": company_domain}
    if provider == "azure_devops":
        organization_url = context.get("organization_url", "").strip().rstrip("/")
        if not re.fullmatch(r"https://(?:dev\.azure\.com/[^/?#]+|[A-Za-z0-9-]+\.visualstudio\.com)", organization_url, re.I):
            raise OAuthProviderError("invalid_context")
        authority = _ado_authority(context)
        return {"organization_url": organization_url, **({"tenant_id": authority} if authority != "organizations" else {})}
    if provider == "figma":
        team_id = context.get("team_id", "").strip()
        if team_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", team_id):
            raise OAuthProviderError("invalid_context")
        return {"team_id": team_id} if team_id else {}
    if context:
        raise OAuthProviderError("invalid_context")
    return {}


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False)


def resolve_authorization_context(provider: str, context: dict[str, str]) -> dict[str, str]:
    context = provider_context(provider, context)
    if provider != "azure_devops" or context.get("tenant_id"):
        return context
    organization = httpx.URL(context["organization_url"])
    # Only contact the organization itself; never follow routing/header URLs.
    if (organization.username or organization.password or organization.port not in (None, 443)
            or "\\" in organization.path or "%" in organization.raw_path.decode("ascii")
            or any(part in (".", "..") for part in organization.path.split("/"))):
        raise OAuthProviderError("invalid_context")
    try:
        with _client() as client, client.stream(
            "GET", f"{organization}/_apis/connectionData",
            timeout=httpx.Timeout(5.0, connect=3.0), follow_redirects=False,
        ) as response:
            if response.status_code not in (200, 301, 302, 303, 307, 308, 401, 403):
                return context
            tenant = response.headers.get("x-vss-resourcetenant", "").strip().lower()
    except httpx.HTTPError:
        return context
    if (re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", tenant)
            and tenant != "00000000-0000-0000-0000-000000000000"):
        context["tenant_id"] = tenant
    return context


def _oauth_error_category(body: Any) -> str:
    if not isinstance(body, dict):
        return "non_json"
    error = body.get("error")
    if error == "invalid_client" or error == "unauthorized_client":
        return "client_authentication"
    if error == "invalid_grant":
        return "authorization_code"
    if error == "invalid_scope":
        return "scope"
    if error == "unsupported_grant_type":
        return "grant_type"
    description = body.get("error_description")
    description = description.casefold() if isinstance(description, str) else ""
    if "redirect" in description:
        return "redirect_uri"
    if any(term in description for term in ("client", "secret", "credential", "authentication")):
        return "client_authentication"
    if any(term in description for term in ("authorization code", "grant", "code")):
        return "authorization_code"
    if "scope" in description:
        return "scope"
    return "unclassified"


def _token_response(response: httpx.Response) -> dict[str, Any]:
    if response.status_code < 200 or response.status_code >= 300:
        try:
            error_body = response.json()
        except ValueError:
            error_body = None
        provider_error = error_body.get("error") if isinstance(error_body, dict) else None
        if not isinstance(provider_error, str) or provider_error not in _SAFE_OAUTH_ERROR_CODES:
            provider_error = None
        response_type = response.headers.get("content-type", "").split(";", 1)[0].strip().casefold()
        if response_type not in {"application/json", "text/plain", "text/html"}:
            response_type = "other"
        raise OAuthProviderError(
            "token_rejected",
            provider_error=provider_error,
            provider_error_category=_oauth_error_category(error_body),
            response_type=response_type,
            http_status=response.status_code,
        )
    try:
        body = response.json()
    except ValueError:
        raise OAuthProviderError("invalid_response") from None
    if not isinstance(body, dict) or not isinstance(body.get("access_token"), str):
        raise OAuthProviderError("invalid_response")
    if not body["access_token"].strip() or len(body["access_token"]) > 8192:
        raise OAuthProviderError("invalid_response")
    return body


def _slack_token_response(response: httpx.Response) -> dict[str, Any]:
    """Parse Slack's {ok, error} envelope before requiring its access_token."""
    if response.status_code < 200 or response.status_code >= 300:
        raise OAuthProviderError("token_rejected")
    try:
        body = response.json()
    except ValueError:
        raise OAuthProviderError("invalid_response") from None
    if not isinstance(body, dict):
        raise OAuthProviderError("invalid_response")
    if body.get("ok") is not True:
        raise OAuthProviderError("token_rejected")
    if not isinstance(body.get("access_token"), str):
        raise OAuthProviderError("invalid_response")
    if not body["access_token"].strip() or len(body["access_token"]) > 8192:
        raise OAuthProviderError("invalid_response")
    return body


def revoke_slack_access_token(access_token: str) -> bool:
    """Revoke a Slack OAuth access token without exposing it in errors or logs."""
    token = access_token.strip() if isinstance(access_token, str) else ""
    if not token or len(token) > 8192 or not token.startswith(_SLACK_ACCESS_TOKEN_PREFIXES):
        raise OAuthProviderError("invalid_credentials")
    try:
        with _client() as client:
            response = client.post(
                "https://slack.com/api/auth.revoke",
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError:
        raise OAuthProviderError("provider_unavailable") from None
    if response.status_code < 200 or response.status_code >= 300:
        raise OAuthProviderError("token_rejected")
    try:
        body = response.json()
    except ValueError:
        raise OAuthProviderError("invalid_response") from None
    if not isinstance(body, dict) or body.get("ok") is not True:
        raise OAuthProviderError("token_rejected")
    return body.get("revoked") is True


def _expires_at(body: dict[str, Any]) -> str | None:
    expires_in = body.get("expires_in")
    if isinstance(expires_in, bool) or not isinstance(expires_in, (int, float)) or not 1 <= expires_in <= 31_536_000:
        return None
    return (datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))).isoformat()


def exchange_authorization_code(
    provider: str,
    code: str,
    context: dict[str, str],
    code_verifier: str | None,
) -> dict[str, str]:
    if provider not in OAUTH_PROVIDERS or not provider_is_configured(provider, context):
        raise OAuthProviderError("not_configured")
    if not code or len(code) > 8192:
        raise OAuthProviderError("invalid_response")
    client_id, client_secret = _client_credentials(provider, context)
    if not client_id or not client_secret:
        raise OAuthProviderError("not_configured")
    redirect_uri = callback_uri(provider)
    try:
        with _client() as client:
            if provider == "jira":
                response = client.post("https://auth.atlassian.com/oauth/token", json={
                    "grant_type": "authorization_code", "client_id": client_id,
                    "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri,
                })
            elif provider == "slack":
                response = client.post("https://slack.com/api/oauth.v2.access", data={
                    "code": code, "client_id": client_id, "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                })
            elif provider == "gitlab_ci":
                form = {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                }
                if code_verifier:
                    form["code_verifier"] = code_verifier
                response = client.post("https://gitlab.com/oauth/token", data=form)
            elif provider == "posthog":
                base_url = _posthog_base_url(context.get("base_url", ""))
                response = client.post(f"{base_url}/oauth/token/", data={
                    "grant_type": "authorization_code",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "code_verifier": code_verifier or "",
                })
            elif provider == "bamboohr":
                company_domain = _bamboohr_company_domain(context.get("company_domain", ""))
                response = client.post(
                    f"https://{company_domain}.bamboohr.com/token.php",
                    params={"request": "token"},
                    json={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": redirect_uri,
                    },
                )
            elif provider in {"microsoft_teams", "outlook", "azure_devops"}:
                authority = _ado_authority(context) if provider == "azure_devops" else "common"
                form = {
                    "client_id": client_id, "client_secret": client_secret,
                    "grant_type": "authorization_code", "code": code,
                    "redirect_uri": redirect_uri,
                    "scope": _ADO_SCOPE if provider == "azure_devops" else _MICROSOFT_GRAPH_SCOPES[provider],
                }
                if code_verifier:
                    form["code_verifier"] = code_verifier
                response = client.post(f"https://login.microsoftonline.com/{authority}/oauth2/v2.0/token", data=form)
            elif provider == "surveymonkey":
                response = client.post("https://api.surveymonkey.com/oauth/token", data={
                    "grant_type": "authorization_code", "client_id": client_id,
                    "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri,
                })
            elif provider == "zoom":
                response = client.post(
                    "https://zoom.us/oauth/token",
                    auth=(client_id, client_secret),
                    data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri},
                )
            elif provider in {"gmail", "google_meet"}:
                form = {
                    "client_id": client_id, "client_secret": client_secret,
                    "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                }
                if code_verifier:
                    form["code_verifier"] = code_verifier
                response = client.post("https://oauth2.googleapis.com/token", data=form)
            else:
                figma_form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
                if code_verifier:
                    figma_form["code_verifier"] = code_verifier
                response = client.post(
                    "https://api.figma.com/v1/oauth/token",
                    auth=(client_id, client_secret),
                    data=figma_form,
                )
            body = _slack_token_response(response) if provider == "slack" else _token_response(response)
    except httpx.HTTPError:
        raise OAuthProviderError("provider_unavailable") from None

    if provider == "posthog":
        granted_scopes = set(str(body.get("scope") or "").split())
        if not set(_POSTHOG_REQUIRED_SCOPES.split()).issubset(granted_scopes):
            raise OAuthProviderError("insufficient_scope")
        credentials = {
            "access_token": str(body["access_token"]).strip(),
            "base_url": _posthog_base_url(context.get("base_url", "")),
            "oauth_scope": " ".join(sorted(granted_scopes)),
        }
    elif provider == "bamboohr":
        granted_scopes = set(str(body.get("scope") or "").split())
        if "report" not in granted_scopes:
            raise OAuthProviderError("insufficient_scope")
        credentials = {
            "access_token": str(body["access_token"]).strip(),
            "company_domain": _bamboohr_company_domain(context.get("company_domain", "")),
            "oauth_scope": _OAUTH_SCOPES[provider],
        }
    elif provider == "slack":
        token = body.get("access_token")
        team = body.get("team") if isinstance(body.get("team"), dict) else {}
        if not isinstance(token, str) or not token.strip() or len(token) > 8192:
            raise OAuthProviderError("invalid_response")
        credentials = {"bot_token": token.strip(), "team_id": str(team.get("id") or "")[:255]}
        if team.get("name"):
            credentials["team_name"] = str(team["name"])[:255]
    elif provider == "surveymonkey":
        access_url = body.get("access_url")
        if not isinstance(access_url, str):
            raise OAuthProviderError("invalid_response")
        try:
            parsed_access_url = httpx.URL(access_url)
        except Exception:
            raise OAuthProviderError("invalid_response") from None
        if (
            parsed_access_url.scheme != "https"
            or parsed_access_url.host not in {"api.surveymonkey.com", "api.eu.surveymonkey.com", "api.surveymonkey.ca"}
            or parsed_access_url.port not in (None, 443)
            or parsed_access_url.path not in ("", "/", "/v3", "/v3/")
            or parsed_access_url.query
            or parsed_access_url.fragment
            or parsed_access_url.username
            or parsed_access_url.password
        ):
            raise OAuthProviderError("invalid_response")
        credentials = {
            "access_token": str(body["access_token"]).strip(),
            "base_url": f"https://{parsed_access_url.host}",
        }
    elif provider == "gitlab_ci":
        credentials = {
            "access_token": str(body["access_token"]).strip(),
            "base_url": "https://gitlab.com",
            "oauth_scope": _OAUTH_SCOPES[provider],
        }
    else:
        credentials = {"access_token": str(body["access_token"]).strip()}
    if body.get("refresh_token") and isinstance(body["refresh_token"], str) and len(body["refresh_token"]) <= 8192:
        credentials["refresh_token"] = body["refresh_token"]
    expires_at = _expires_at(body)
    if expires_at:
        credentials["token_expires_at"] = expires_at
    if provider == "azure_devops":
        credentials.update(context)
        credentials["oauth_scope"] = _ADO_SCOPE
        credentials["oauth_authority"] = _ado_authority(context)
    elif provider in {"microsoft_teams", "outlook"}:
        credentials["oauth_scope"] = _MICROSOFT_GRAPH_SCOPES[provider]
        credentials["oauth_authority"] = "common"
    elif provider == "figma":
        credentials.update(context)
    elif provider == "jira":
        credentials["oauth_scope"] = _OAUTH_SCOPES[provider]
    elif provider in {"posthog", "bamboohr"}:
        credentials["oauth_scope"] = _OAUTH_SCOPES[provider]
    elif provider in {"gmail", "google_meet"}:
        credentials["oauth_scope"] = _OAUTH_SCOPES[provider]
    return credentials


def jira_accessible_resources(access_token: str) -> list[dict[str, str]]:
    if not access_token or len(access_token) > 8192:
        raise OAuthProviderError("invalid_response")
    try:
        with _client() as client:
            response = client.get(
                "https://api.atlassian.com/oauth/token/accessible-resources",
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            )
            if response.status_code < 200 or response.status_code >= 300:
                raise OAuthProviderError("token_rejected")
            body = response.json()
    except httpx.HTTPError:
        raise OAuthProviderError("provider_unavailable") from None
    except ValueError:
        raise OAuthProviderError("invalid_response") from None
    if not isinstance(body, list):
        raise OAuthProviderError("invalid_response")
    resources: list[dict[str, str]] = []
    for item in body[:50]:
        if not isinstance(item, dict):
            continue
        cloud_id = str(item.get("id") or "")
        url = str(item.get("url") or "").rstrip("/")
        name = str(item.get("name") or "Jira site")[:255]
        if not re.fullmatch(r"[A-Fa-f0-9-]{16,80}", cloud_id):
            continue
        try:
            parsed = httpx.URL(url)
        except Exception:
            continue
        if parsed.scheme != "https" or not parsed.host or not parsed.host.lower().endswith(".atlassian.net"):
            continue
        if parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            continue
        resources.append({"cloud_id": cloud_id, "base_url": url, "name": name})
    if not resources:
        raise OAuthProviderError("no_accessible_site")
    return resources


def refresh_credentials(provider: str, credentials: dict[str, str]) -> dict[str, str]:
    """Refresh expiring OAuth credentials and return a copy with rotated tokens."""
    expires_raw = credentials.get("token_expires_at", "")
    if not expires_raw:
        return credentials
    try:
        expires_at = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
    except ValueError:
        raise OAuthProviderError("invalid_credentials") from None
    if expires_at > datetime.now(timezone.utc) + timedelta(minutes=2):
        return credentials
    refresh_token = credentials.get("refresh_token", "")
    if not refresh_token:
        raise OAuthProviderError("reauthorization_required")
    client_id, client_secret = _client_credentials(provider, credentials)
    if not client_id or not client_secret:
        raise OAuthProviderError("not_configured")
    try:
        with _client() as client:
            if provider == "jira":
                response = client.post("https://auth.atlassian.com/oauth/token", json={
                    "grant_type": "refresh_token", "client_id": client_id,
                    "client_secret": client_secret, "refresh_token": refresh_token,
                })
            elif provider == "slack":
                response = client.post("https://slack.com/api/oauth.v2.access", data={
                    "grant_type": "refresh_token", "client_id": client_id,
                    "client_secret": client_secret, "refresh_token": refresh_token,
                })
            elif provider == "gitlab_ci":
                response = client.post("https://gitlab.com/oauth/token", data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "redirect_uri": callback_uri(provider),
                })
            elif provider == "posthog":
                base_url = _posthog_base_url(credentials.get("base_url", ""))
                response = client.post(f"{base_url}/oauth/token/", data={
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                })
            elif provider == "bamboohr":
                company_domain = _bamboohr_company_domain(credentials.get("company_domain", ""))
                response = client.post(
                    f"https://{company_domain}.bamboohr.com/token.php",
                    params={"request": "token"},
                    json={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                        "redirect_uri": callback_uri(provider),
                    },
                )
            elif provider in {"microsoft_teams", "outlook", "azure_devops"}:
                authority = credentials.get("oauth_authority", "common")
                if authority not in {"common", "organizations"}:
                    if provider != "azure_devops":
                        raise OAuthProviderError("invalid_credentials")
                    try:
                        authority = _ado_authority({"tenant_id": authority})
                    except OAuthProviderError:
                        raise OAuthProviderError("invalid_credentials") from None
                form = {
                    "client_id": client_id, "client_secret": client_secret,
                    "grant_type": "refresh_token", "refresh_token": refresh_token,
                    "scope": credentials.get("oauth_scope", ""),
                }
                response = client.post(f"https://login.microsoftonline.com/{authority}/oauth2/v2.0/token", data=form)
            elif provider == "zoom":
                response = client.post(
                    "https://zoom.us/oauth/token",
                    auth=(client_id, client_secret),
                    data={"grant_type": "refresh_token", "refresh_token": refresh_token},
                )
            elif provider in {"gmail", "google_meet"}:
                response = client.post("https://oauth2.googleapis.com/token", data={
                    "client_id": client_id, "client_secret": client_secret,
                    "grant_type": "refresh_token", "refresh_token": refresh_token,
                })
            elif provider == "figma":
                response = client.post(
                    "https://api.figma.com/v1/oauth/token",
                    auth=(client_id, client_secret),
                    data={"grant_type": "refresh_token", "refresh_token": refresh_token},
                )
            else:
                raise OAuthProviderError("unsupported_provider")
            body = _slack_token_response(response) if provider == "slack" else _token_response(response)
    except httpx.HTTPError:
        raise OAuthProviderError("provider_unavailable") from None
    refreshed = dict(credentials)
    token_key = "bot_token" if provider == "slack" else "access_token"
    refreshed[token_key] = str(body["access_token"]).strip()
    if isinstance(body.get("refresh_token"), str) and body["refresh_token"].strip():
        refreshed["refresh_token"] = body["refresh_token"]
    if provider == "posthog" and isinstance(body.get("scope"), str):
        granted_scopes = set(body["scope"].split())
        if not set(_POSTHOG_REQUIRED_SCOPES.split()).issubset(granted_scopes):
            raise OAuthProviderError("insufficient_scope")
        refreshed["oauth_scope"] = " ".join(sorted(granted_scopes))
    expires_at = _expires_at(body)
    if expires_at:
        refreshed["token_expires_at"] = expires_at
    else:
        refreshed.pop("token_expires_at", None)
    return refreshed


def revoke_gitlab_access_token(access_token: str, refresh_token: str = "") -> bool:
    """Revoke GitLab.com access and refresh tokens without logging either value."""
    client_id, client_secret = _client_credentials("gitlab_ci")
    tokens = list(dict.fromkeys(
        token.strip() for token in (access_token, refresh_token)
        if isinstance(token, str) and token.strip() and len(token) <= 8192
    ))
    if not tokens or not client_id or not client_secret:
        raise OAuthProviderError("invalid_credentials")
    try:
        with _client() as client:
            for token in tokens:
                response = client.post("https://gitlab.com/oauth/revoke", data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "token": token,
                })
                if response.status_code < 200 or response.status_code >= 300:
                    raise OAuthProviderError("token_rejected")
    except httpx.HTTPError:
        raise OAuthProviderError("provider_unavailable") from None
    return True
