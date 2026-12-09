import os
from pathlib import Path


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


APP_ENV = env("APP_ENV", "development").lower()
DATABASE_URL = env("DATABASE_URL")
if not DATABASE_URL:
    from sqlalchemy import URL

    DATABASE_URL = URL.create(
        "postgresql+psycopg",
        username=env("POSTGRES_USER", "engos"),
        password=env("POSTGRES_PASSWORD", "engos-local-dev-only"),
        host=env("POSTGRES_HOST", "localhost"),
        port=int(env("POSTGRES_PORT", "5432")),
        database=env("POSTGRES_DB", "engos"),
    ).render_as_string(hide_password=False)

REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")


def load_llm_api_key() -> str:
    configured = env("OPENCODE_API_KEY")
    if configured:
        return "" if configured in {"not-configured", "replace-with-your-provider-key"} else configured
    secret_file = Path(env("OPENCODE_API_KEY_FILE", "/run/secrets/llm_api_key"))
    try:
        secret = secret_file.read_text(encoding="utf-8").strip()
        return "" if secret in {"not-configured", "replace-with-your-provider-key"} else secret
    except OSError:
        return ""


LLM_API_KEY = load_llm_api_key()
LLM_BASE_URL = env("LLM_BASE_URL", "https://opencode.ai/zen/go/v1").rstrip("/")
LLM_MODEL = env("LLM_MODEL", "deepseek-v4.1-flash")
GROQ_API_KEY = env("GROQ_API_KEY")


def load_integration_encryption_key() -> str:
    configured = env("INTEGRATION_ENCRYPTION_KEY")
    if configured:
        return configured
    secret_file = Path(env("INTEGRATION_ENCRYPTION_KEY_FILE", "/run/secrets/integration_encryption_key"))
    try:
        return secret_file.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


INTEGRATION_ENCRYPTION_KEY = load_integration_encryption_key()


def load_platform_credentials_encryption_key() -> str:
    configured = env("PLATFORM_CREDENTIALS_ENCRYPTION_KEY")
    if configured:
        return configured
    secret_file = Path(env(
        "PLATFORM_CREDENTIALS_ENCRYPTION_KEY_FILE",
        "/run/secrets/platform_credentials_encryption_key",
    ))
    try:
        return secret_file.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


PLATFORM_CREDENTIALS_ENCRYPTION_KEY = load_platform_credentials_encryption_key()
DEV_PLATFORM_ADMIN_USERS = frozenset(
    item.strip().casefold()
    for item in env("DEV_PLATFORM_ADMIN_USERS").split(",")
    if item.strip()
)
GITHUB_APP_ID = env("GITHUB_APP_ID")
GITHUB_APP_SLUG = env("GITHUB_APP_SLUG")
GITHUB_APP_CLIENT_ID = env("GITHUB_APP_CLIENT_ID")


def load_github_app_private_key() -> str:
    configured = env("GITHUB_APP_PRIVATE_KEY")
    if configured:
        return configured.replace("\\n", "\n")
    secret_file = Path(env("GITHUB_APP_PRIVATE_KEY_FILE", "/run/secrets/github_app_private_key"))
    try:
        return secret_file.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


GITHUB_APP_PRIVATE_KEY = load_github_app_private_key()
FRONTEND_PUBLIC_URL = env(
    "FRONTEND_PUBLIC_URL",
    "https://engos.projectdemo.space",
).rstrip("/") or "https://engos.projectdemo.space"


def load_oauth_secret(name: str) -> str:
    configured = env(name)
    if configured:
        return configured
    secret_file = Path(env(f"{name}_FILE", f"/run/secrets/{name.lower()}"))
    try:
        return secret_file.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


GITHUB_APP_CLIENT_SECRET = load_oauth_secret("GITHUB_APP_CLIENT_SECRET")
ATLASSIAN_OAUTH_CLIENT_ID = env("ATLASSIAN_OAUTH_CLIENT_ID")
ATLASSIAN_OAUTH_CLIENT_SECRET = load_oauth_secret("ATLASSIAN_OAUTH_CLIENT_SECRET")
GITLAB_OAUTH_CLIENT_ID = env("GITLAB_OAUTH_CLIENT_ID")
GITLAB_OAUTH_CLIENT_SECRET = load_oauth_secret("GITLAB_OAUTH_CLIENT_SECRET")
SLACK_OAUTH_CLIENT_ID = env("SLACK_OAUTH_CLIENT_ID")
SLACK_OAUTH_CLIENT_SECRET = load_oauth_secret("SLACK_OAUTH_CLIENT_SECRET")
MICROSOFT_OAUTH_CLIENT_ID = env("MICROSOFT_OAUTH_CLIENT_ID")
MICROSOFT_OAUTH_CLIENT_SECRET = load_oauth_secret("MICROSOFT_OAUTH_CLIENT_SECRET")
GOOGLE_OAUTH_CLIENT_ID = env("GOOGLE_OAUTH_CLIENT_ID")
GOOGLE_OAUTH_CLIENT_SECRET = load_oauth_secret("GOOGLE_OAUTH_CLIENT_SECRET")
FIGMA_OAUTH_CLIENT_ID = env("FIGMA_OAUTH_CLIENT_ID")
FIGMA_OAUTH_CLIENT_SECRET = load_oauth_secret("FIGMA_OAUTH_CLIENT_SECRET")
SURVEYMONKEY_OAUTH_CLIENT_ID = env("SURVEYMONKEY_OAUTH_CLIENT_ID")
SURVEYMONKEY_OAUTH_CLIENT_SECRET = load_oauth_secret("SURVEYMONKEY_OAUTH_CLIENT_SECRET")
ZOOM_OAUTH_CLIENT_ID = env("ZOOM_OAUTH_CLIENT_ID")
ZOOM_OAUTH_CLIENT_SECRET = load_oauth_secret("ZOOM_OAUTH_CLIENT_SECRET")
BAMBOOHR_OAUTH_CLIENT_ID = env("BAMBOOHR_OAUTH_CLIENT_ID")
BAMBOOHR_OAUTH_CLIENT_SECRET = load_oauth_secret("BAMBOOHR_OAUTH_CLIENT_SECRET")
POSTHOG_US_OAUTH_CLIENT_ID = env("POSTHOG_US_OAUTH_CLIENT_ID")
POSTHOG_US_OAUTH_CLIENT_SECRET = load_oauth_secret("POSTHOG_US_OAUTH_CLIENT_SECRET")
POSTHOG_EU_OAUTH_CLIENT_ID = env("POSTHOG_EU_OAUTH_CLIENT_ID")
POSTHOG_EU_OAUTH_CLIENT_SECRET = load_oauth_secret("POSTHOG_EU_OAUTH_CLIENT_SECRET")

INTEGRATION_ALLOWED_HOSTS = tuple(
    host.strip().lower().rstrip(".")
    for host in env("INTEGRATION_ALLOWED_HOSTS").split(",")
    if host.strip()
)
OIDC_ISSUER_URL = env(
    "OIDC_ISSUER_URL",
    "https://engos.projectdemo.space/auth/realms/engos",
)
OIDC_JWKS_URL = env(
    "OIDC_JWKS_URL",
    "http://oidc:8080/auth/realms/engos/protocol/openid-connect/certs",
)
DEV_AUTH_ENABLED = APP_ENV == "development"
OIDC_AUDIENCE = env("OIDC_AUDIENCE", "engos-api")
OIDC_BROWSER_CLIENT_ID = env("OIDC_BROWSER_CLIENT_ID", "engos-web")
OIDC_TOKEN_URL = env("OIDC_TOKEN_URL", OIDC_JWKS_URL.rsplit("/", 1)[0] + "/token")
# Browser sessions default to at most 15 minutes and never outlive the ID token they came from.
# Dev/test sites can opt in to long sliding sessions so work is not interrupted by sign-in prompts.
BROWSER_SESSION_EXTENDED = env("BROWSER_SESSION_EXTENDED").casefold() in {"1", "true", "yes", "on"}
BROWSER_SESSION_TTL_SECONDS = max(60, int(env(
    "BROWSER_SESSION_TTL_SECONDS", str(30 * 24 * 3600 if BROWSER_SESSION_EXTENDED else 900))))
DEV_AUTH_PLATFORM_ADMIN_PERSONAS_ENABLED = (
    DEV_AUTH_ENABLED
    and env("DEV_AUTH_PLATFORM_ADMIN_PERSONAS_ENABLED").casefold() in {"1", "true", "yes", "on"}
)
