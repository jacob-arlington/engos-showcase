"""Metadata and encrypted runtime storage for EngOS-owned provider apps."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app import settings
from app.database import SessionLocal
from app.models import PlatformCredentialConfig


class PlatformCredentialError(RuntimeError):
    """Safe-to-report platform credential error; never includes secret values."""


class PlatformCredentialUnavailable(PlatformCredentialError):
    """The deployment cannot safely read or write the encrypted credential store."""


def _canonical_ai_base_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or (parsed.hostname, parsed.path.rstrip("/")) not in {
                ("opencode.ai", "/zen/go/v1"), ("api.groq.com", "/openai/v1")}
                or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.port not in (None, 443)):
            return None
        return f"https://{parsed.hostname}{parsed.path.rstrip('/')}"
    except ValueError:
        return None


@dataclass(frozen=True)
class CredentialField:
    key: str
    label: str
    secret: bool
    setting: str
    max_length: int = 8192


@dataclass(frozen=True)
class CredentialGroup:
    id: str
    title: str
    description: str
    services: tuple[str, ...]
    fields: tuple[CredentialField, ...]
    providers: tuple[str, ...] = ()
    setup_url: str = ""
    permissions: tuple[str, ...] = ()


def _field(key: str, label: str, secret: bool, setting: str, max_length: int = 8192) -> CredentialField:
    return CredentialField(key, label, secret, setting, max_length)


PLATFORM_CREDENTIAL_GROUPS: tuple[CredentialGroup, ...] = (
    CredentialGroup(
        "opencode", "AI model provider", "Shared server-side model route for EngOS AI workflows. Use the OpenCode Go or Groq API endpoint and its matching key.",
        ("RI chat", "Requirement analysis", "AI-assisted generation"),
        (
            _field("api_key", "OpenCode Go API key", True, "LLM_API_KEY"),
            _field("groq_api_key", "Groq API key", True, "GROQ_API_KEY"),
            _field("base_url", "API base URL", False, "LLM_BASE_URL", 300),
            _field("model", "Model ID", False, "LLM_MODEL", 160),
        ), setup_url="https://opencode.ai/zen",
    ),
    CredentialGroup(
        "atlassian", "Atlassian OAuth", "EngOS-owned OAuth app used when customers connect their own Jira accounts.",
        ("Jira Cloud",), (_field("client_id", "OAuth client ID", False, "ATLASSIAN_OAUTH_CLIENT_ID", 512),
                          _field("client_secret", "OAuth client secret", True, "ATLASSIAN_OAUTH_CLIENT_SECRET")),
        ("jira",), "https://developer.atlassian.com/console/myapps/",
        ("read:jira-user", "read:jira-work", "read:project:jira", "read:issue.changelog:jira", "read:board-scope:jira-software", "read:board-scope.admin:jira-software", "read:issue-details:jira", "read:jql:jira", "read:sprint:jira-software", "offline_access"),
    ),
    CredentialGroup(
        "microsoft", "Microsoft Entra OAuth", "One EngOS application serves the delegated Microsoft integrations.",
        ("Azure DevOps Boards", "Microsoft Teams", "Outlook"),
        (_field("client_id", "Application (client) ID", False, "MICROSOFT_OAUTH_CLIENT_ID", 512),
         _field("client_secret", "Client secret", True, "MICROSOFT_OAUTH_CLIENT_SECRET")),
        ("azure_devops", "microsoft_teams", "outlook"), "https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade",
        ("Azure DevOps: openid profile offline_access https://app.vssps.visualstudio.com/vso.profile https://app.vssps.visualstudio.com/vso.project https://app.vssps.visualstudio.com/vso.work https://app.vssps.visualstudio.com/vso.release https://app.vssps.visualstudio.com/vso.code",
         "Teams: User.Read Team.ReadBasic.All TeamMember.Read.All Channel.ReadBasic.All ChannelMessage.Read.All",
         "Outlook: User.Read Mail.Read"),
    ),
    CredentialGroup(
        "google", "Google OAuth", "One EngOS application serves Gmail and Google Meet; Meet may require provider verification.",
        ("Gmail", "Google Meet"),
        (_field("client_id", "OAuth client ID", False, "GOOGLE_OAUTH_CLIENT_ID", 512),
         _field("client_secret", "OAuth client secret", True, "GOOGLE_OAUTH_CLIENT_SECRET")),
        ("gmail", "google_meet"), "https://console.cloud.google.com/apis/credentials",
        ("Gmail: openid email https://www.googleapis.com/auth/gmail.metadata https://www.googleapis.com/auth/gmail.labels",
         "Meet: https://www.googleapis.com/auth/meetings.space.readonly"),
    ),
    CredentialGroup(
        "slack", "Slack OAuth", "EngOS Slack app; each customer signs in and approves their own workspace.",
        ("Slack",), (_field("client_id", "Client ID", False, "SLACK_OAUTH_CLIENT_ID", 512),
                      _field("client_secret", "Client Secret", True, "SLACK_OAUTH_CLIENT_SECRET")),
        ("slack",), "https://api.slack.com/apps",
        ("channels:read", "channels:history", "groups:read", "groups:history"),
    ),
    CredentialGroup(
        "gitlab", "GitLab OAuth", "Central GitLab.com OAuth application; self-managed GitLab is not covered by this app.",
        ("GitLab.com CI",), (_field("client_id", "Application ID", False, "GITLAB_OAUTH_CLIENT_ID", 512),
                              _field("client_secret", "Secret", True, "GITLAB_OAUTH_CLIENT_SECRET")),
        ("gitlab_ci",), "https://gitlab.com/-/user_settings/applications", ("read_api", "offline_access", "PKCE S256"),
    ),
    CredentialGroup(
        "figma", "Figma OAuth", "EngOS-owned OAuth application for customer-authorized Figma resources.",
        ("Figma",), (_field("client_id", "Client ID", False, "FIGMA_OAUTH_CLIENT_ID", 512),
                      _field("client_secret", "Client Secret", True, "FIGMA_OAUTH_CLIENT_SECRET")),
        ("figma",), "https://www.figma.com/developers/apps",
        ("current_user:read", "file_metadata:read", "file_content:read", "folders:read", "PKCE S256"),
    ),
    CredentialGroup(
        "surveymonkey", "SurveyMonkey OAuth", "Central OAuth application for user-approved survey aggregation.",
        ("SurveyMonkey Feedback",), (_field("client_id", "Client ID", False, "SURVEYMONKEY_OAUTH_CLIENT_ID", 512),
                                      _field("client_secret", "Client Secret", True, "SURVEYMONKEY_OAUTH_CLIENT_SECRET")),
        ("surveymonkey",), "https://api.surveymonkey.com/v3/docs", ("Read-only survey and response scopes configured in the app",),
    ),
    CredentialGroup(
        "zoom", "Zoom OAuth", "Central OAuth application for user-approved meeting metadata.",
        ("Zoom",), (_field("client_id", "Client ID", False, "ZOOM_OAUTH_CLIENT_ID", 512),
                     _field("client_secret", "Client Secret", True, "ZOOM_OAUTH_CLIENT_SECRET")),
        ("zoom",), "https://marketplace.zoom.us/develop/create", ("Read-only user and scheduled-meeting scopes configured in the app",),
    ),
    CredentialGroup(
        "bamboohr", "BambooHR OAuth", "Central OAuth application; customers provide only their company subdomain and approve access.",
        ("BambooHR Workforce",), (_field("client_id", "Client ID", False, "BAMBOOHR_OAUTH_CLIENT_ID", 512),
                                  _field("client_secret", "Client Secret", True, "BAMBOOHR_OAUTH_CLIENT_SECRET")),
        ("bamboohr",), "https://documentation.bamboohr.com/docs/getting-started", ("report", "offline_access"),
    ),
    CredentialGroup(
        "posthog_us", "PostHog US OAuth", "EngOS OAuth app registered in the US PostHog Cloud region.",
        ("PostHog US Cloud",), (_field("client_id", "Client ID", False, "POSTHOG_US_OAUTH_CLIENT_ID", 512),
                                _field("client_secret", "Client Secret", True, "POSTHOG_US_OAUTH_CLIENT_SECRET")),
        ("posthog",), "https://posthog.com/docs/api", ("openid", "project:read", "event_definition:read", "feature_flag:read", "query:read", "property_definition:read (optional)"),
    ),
    CredentialGroup(
        "posthog_eu", "PostHog EU OAuth", "EngOS OAuth app registered in the EU PostHog Cloud region.",
        ("PostHog EU Cloud",), (_field("client_id", "Client ID", False, "POSTHOG_EU_OAUTH_CLIENT_ID", 512),
                                _field("client_secret", "Client Secret", True, "POSTHOG_EU_OAUTH_CLIENT_SECRET")),
        ("posthog",), "https://posthog.com/docs/api", ("openid", "project:read", "event_definition:read", "feature_flag:read", "query:read", "property_definition:read (optional)"),
    ),
    CredentialGroup(
        "github_app", "GitHub App", "EngOS GitHub App identity; customers choose repositories during GitHub installation.",
        ("GitHub",), (_field("app_id", "App ID", False, "GITHUB_APP_ID", 32),
                       _field("slug", "App slug", False, "GITHUB_APP_SLUG", 100),
                       _field("private_key", "App private key (PEM)", True, "GITHUB_APP_PRIVATE_KEY", 65536),
                       _field("user_client_id", "User authorization client ID (optional)", False, "GITHUB_APP_CLIENT_ID", 128),
                       _field("user_client_secret", "User authorization client secret (optional)", True, "GITHUB_APP_CLIENT_SECRET")),
        ("github",), "https://github.com/settings/apps",
        ("Metadata: read", "Contents: read", "Issues: read", "Pull requests: read", "Actions: read", "Checks: read",
         "Commit statuses: read", "Deployments: read", "Environments: read", "Attestations: read",
         "Code scanning alerts: read", "Dependabot alerts: read"),
    ),
)

GROUP_BY_ID = {group.id: group for group in PLATFORM_CREDENTIAL_GROUPS}
FIELD_BY_GROUP = {group.id: {field.key: field for field in group.fields} for group in PLATFORM_CREDENTIAL_GROUPS}


def _fernet() -> Fernet:
    key = settings.PLATFORM_CREDENTIALS_ENCRYPTION_KEY
    if not key:
        raise PlatformCredentialUnavailable("Platform credential encryption is not configured on this server.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise PlatformCredentialUnavailable("Platform credential encryption is not configured on this server.") from None


def platform_encryption_ready() -> bool:
    try:
        _fernet()
    except PlatformCredentialError:
        return False
    return True


def _decode_row(row: PlatformCredentialConfig | None) -> dict[str, str]:
    if row is None:
        return {}
    try:
        decoded = _fernet().decrypt(row.encrypted_values.encode("ascii")).decode("utf-8")
        values = json.loads(decoded)
        if not isinstance(values, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in values.items()):
            raise ValueError("invalid stored payload")
        return values
    except (InvalidToken, UnicodeDecodeError, ValueError, TypeError):
        raise PlatformCredentialUnavailable("Stored platform credentials cannot be decrypted. Check the deployment encryption key before changing credentials.") from None


def get_platform_override(group_id: str, db: Session | None = None) -> dict[str, str]:
    if group_id not in GROUP_BY_ID:
        return {}
    if db is not None:
        return _decode_row(db.get(PlatformCredentialConfig, group_id))
    with SessionLocal() as session:
        return _decode_row(session.get(PlatformCredentialConfig, group_id))


def resolve_platform_values(
    group_id: str,
    fallback: Mapping[str, str],
    db: Session | None = None,
) -> dict[str, str]:
    """Overlay the encrypted EngOS override on the caller's live deployment defaults."""
    if group_id not in GROUP_BY_ID:
        raise PlatformCredentialError("Unknown platform credential group.")
    values = dict(fallback)
    if group_id == "opencode":
        values.setdefault("groq_api_key", settings.GROQ_API_KEY)
    values.update(get_platform_override(group_id, db))
    if group_id == "opencode":
        raw_base = values.get("base_url", "")
        canonical_base = _canonical_ai_base_url(raw_base)
        if canonical_base:
            values["base_url"] = canonical_base
    for field in GROUP_BY_ID[group_id].fields:
        if field.secret and _is_secret_placeholder(values.get(field.key, "")):
            values[field.key] = ""
    if group_id == "opencode" and values.get("base_url", "").rstrip("/") == "https://api.groq.com/openai/v1":
        values["api_key"] = values.get("groq_api_key", "")
    elif group_id == "opencode":
        try:
            if urlsplit(raw_base).hostname == "api.groq.com":
                values["api_key"] = ""
        except ValueError:
            values["api_key"] = ""
    return values


def effective_group_values(group_id: str, db: Session | None = None, fallback: Mapping[str, str] | None = None) -> dict[str, str]:
    if group_id not in GROUP_BY_ID:
        raise PlatformCredentialError("Unknown platform credential group.")
    group = GROUP_BY_ID[group_id]
    values = dict(fallback or {})
    for field in group.fields:
        configured = getattr(settings, field.setting, "")
        if isinstance(configured, str) and configured:
            values[field.key] = configured
    values.update(get_platform_override(group_id, db))
    if group_id == "opencode":
        canonical_base = _canonical_ai_base_url(values.get("base_url", ""))
        if canonical_base:
            values["base_url"] = canonical_base
    for field in group.fields:
        if field.secret and _is_secret_placeholder(values.get(field.key, "")):
            values[field.key] = ""
    return values


def _is_secret_placeholder(value: str) -> bool:
    return value.strip().lower() in {"<redacted>", "[redacted]"} or bool(re.fullmatch(r"[*\u2022\u25cf]+", value.strip()))


def validate_values(group_id: str, values: Mapping[str, str]) -> dict[str, str]:
    if group_id not in GROUP_BY_ID:
        raise PlatformCredentialError("Unknown platform credential group.")
    allowed = FIELD_BY_GROUP[group_id]
    if any(key not in allowed for key in values):
        raise PlatformCredentialError("The submitted configuration contains an unsupported field.")
    normalized: dict[str, str] = {}
    for key, raw in values.items():
        if not isinstance(raw, str):
            raise PlatformCredentialError("Credential fields must be text.")
        field = allowed[key]
        value = raw.replace("\\n", "\n").strip()
        if field.secret and _is_secret_placeholder(value):
            raise PlatformCredentialError(f"{field.label} contains a redacted placeholder, not a credential. Enter the actual value.")
        if len(value) > field.max_length or any(ord(char) < 32 and char not in "\n\r\t" for char in value):
            raise PlatformCredentialError(f"{field.label} is invalid or too long.")
        if value:
            normalized[key] = value
    if group_id == "opencode":
        base_url = normalized.get("base_url")
        if base_url:
            canonical_base = _canonical_ai_base_url(base_url)
            if not canonical_base:
                raise PlatformCredentialError("Choose an approved OpenCode Go or Groq API endpoint.")
            normalized["base_url"] = canonical_base
        model = normalized.get("model")
        if model and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", model) is None:
            raise PlatformCredentialError("Model ID contains unsupported characters.")
    if group_id == "github_app":
        app_id = normalized.get("app_id")
        if app_id and re.fullmatch(r"[1-9][0-9]{0,19}", app_id) is None:
            raise PlatformCredentialError("GitHub App ID must be a positive numeric ID.")
        slug = normalized.get("slug")
        if slug and re.fullmatch(r"[A-Za-z0-9-]{1,100}", slug) is None:
            raise PlatformCredentialError("GitHub App slug is invalid.")
        user_client_id = normalized.get("user_client_id")
        if user_client_id and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", user_client_id) is None:
            raise PlatformCredentialError("GitHub user authorization client ID is invalid.")
        private_key = normalized.get("private_key")
        if private_key and ("-----BEGIN RSA PRIVATE KEY-----" not in private_key and "-----BEGIN PRIVATE KEY-----" not in private_key):
            raise PlatformCredentialError("GitHub private key must be a PEM private key.")
    return normalized


def save_group_override(db: Session, group_id: str, values: Mapping[str, str], updated_by: str) -> PlatformCredentialConfig:
    normalized = validate_values(group_id, values)
    if not normalized:
        raise PlatformCredentialError("Enter at least one value to save; blank fields keep their current values.")
    previous = db.get(PlatformCredentialConfig, group_id)
    stored = _decode_row(previous)
    stored.update(normalized)
    try:
        ciphertext = _fernet().encrypt(json.dumps(stored, separators=(",", ":")).encode("utf-8")).decode("ascii")
    except PlatformCredentialError:
        raise
    except (TypeError, ValueError):
        raise PlatformCredentialError("Platform credentials could not be encrypted.") from None
    now = datetime.now(timezone.utc)
    if previous is None:
        previous = PlatformCredentialConfig(
            group_id=group_id, encrypted_values=ciphertext, updated_by=updated_by, version=1,
            created_at=now, updated_at=now,
        )
        db.add(previous)
    else:
        previous.encrypted_values = ciphertext
        previous.updated_by = updated_by
        previous.version += 1
        previous.updated_at = now
    db.flush()
    return previous


def remove_group_override(db: Session, group_id: str) -> bool:
    if group_id not in GROUP_BY_ID:
        raise PlatformCredentialError("Unknown platform credential group.")
    row = db.get(PlatformCredentialConfig, group_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


def _group_metadata(group: CredentialGroup, db: Session) -> dict[str, Any]:
    override = get_platform_override(group.id, db)
    effective = effective_group_values(group.id, db)
    fields = []
    for field in group.fields:
        value = effective.get(field.key, "")
        source = "engos_vault" if field.key in override else "deployment" if getattr(settings, field.setting, "") else "not_configured"
        item: dict[str, Any] = {
            "key": field.key,
            "label": field.label,
            "secret": field.secret,
            "configured": bool(value),
            "source": source,
        }
        if not field.secret:
            item["value"] = value
        fields.append(item)
    required = [field.key for field in group.fields]
    if group.id == "opencode":
        key = "groq_api_key" if effective.get("base_url", "").rstrip("/") == "https://api.groq.com/openai/v1" else "api_key"
        required = ["base_url", "model", key]
    elif group.id == "github_app":
        required = ["app_id", "slug", "private_key"]
    present = [field.key for field in group.fields if effective.get(field.key)]
    if not present:
        status = "not_configured"
    elif any(not effective.get(key) for key in required):
        status = "incomplete"
    elif group.id == "opencode":
        status = "configured"
    elif any(field["source"] == "engos_vault" for field in fields):
        status = "ready_to_connect"
    else:
        status = "configured_by_deployment"
    callbacks: dict[str, str] = {}
    if group.id == "github_app":
        from app.github_user_oauth import _valid_redirect_uri
        callback = f"{settings.FRONTEND_PUBLIC_URL}/api/integrations/github-user-oauth/callback"
        callbacks["github_user"] = callback if _valid_redirect_uri(callback) else ""
    if group.providers:
        from app.provider_oauth import callback_uri
        for provider in group.providers:
            if provider == "github":
                continue
            try:
                callbacks[provider] = callback_uri(provider)
            except Exception:
                callbacks[provider] = ""
    stored_row = db.get(PlatformCredentialConfig, group.id)
    return {
        "id": group.id,
        "title": group.title,
        "description": group.description,
        "services": list(group.services),
        "fields": fields,
        "provider_ids": list(group.providers),
        "setup_url": ("https://console.groq.com/keys" if group.id == "opencode" and effective.get("base_url", "").rstrip("/") == "https://api.groq.com/openai/v1" else group.setup_url),
        "permissions": list(group.permissions),
        "callback_urls": callbacks,
        "status": status,
        "version": stored_row.version if stored_row else 0,
    }


def platform_credential_snapshot(db: Session) -> dict[str, Any]:
    from app.credential_vault import credential_encryption_ready

    return {
        "groups": [_group_metadata(group, db) for group in PLATFORM_CREDENTIAL_GROUPS],
        "runtime": [
            {"name": "Database connection", "configured": bool(settings.DATABASE_URL), "source": "deployment", "value": "Credentials are not exposed"},
            {"name": "Redis connection", "configured": bool(settings.REDIS_URL), "source": "deployment", "value": "Credentials are not exposed"},
            {"name": "OIDC issuer URL", "configured": bool(settings.OIDC_ISSUER_URL), "source": "deployment", "value": settings.OIDC_ISSUER_URL},
            {"name": "OIDC JWKS URL", "configured": bool(settings.OIDC_JWKS_URL), "source": "deployment", "value": settings.OIDC_JWKS_URL},
            {"name": "OIDC bootstrap credentials", "source": "OIDC service", "value": "Status not exposed to the API", "status": "Managed by identity-provider deployment"},
            {"name": "OAuth callback origin", "configured": bool(settings.FRONTEND_PUBLIC_URL), "source": "deployment", "value": settings.FRONTEND_PUBLIC_URL},
            {"name": "Allowed integration hosts", "configured": bool(settings.INTEGRATION_ALLOWED_HOSTS), "source": "deployment", "value": f"{len(settings.INTEGRATION_ALLOWED_HOSTS)} entries; values are not exposed"},
            {"name": "Tenant-token encryption key", "configured": credential_encryption_ready(), "source": "deployment"},
            {"name": "Platform-vault encryption key", "configured": platform_encryption_ready(), "source": "deployment"},
        ],
    }
