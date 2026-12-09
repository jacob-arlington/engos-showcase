"""Platform-operator-only API for EngOS-owned provider credentials."""

from __future__ import annotations

import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
import jwt
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_principal
from app.database import get_db
from app.models import AuditEvent, PlatformCredentialConfig, User
from app.platform_credentials import (
    GROUP_BY_ID,
    PlatformCredentialError,
    PlatformCredentialUnavailable,
    effective_group_values,
    platform_credential_snapshot,
    platform_encryption_ready,
    remove_group_override,
    save_group_override,
)
from app.schemas import Principal
from app.settings import LLM_BASE_URL, LLM_MODEL
from app.provider_denials import provider_denial


router = APIRouter(prefix="/api/admin/platform-credentials", tags=["platform-credentials"])


class PlatformCredentialUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, str] = Field(min_length=1, max_length=8)


def require_platform_admin(principal: Principal) -> None:
    if not principal.is_platform_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="EngOS platform administrator access is required.")


def _audit(db: Session, principal: Principal, group_id: str, action: str, *, version: int = 0, result: str | None = None) -> None:
    user_id = db.scalar(select(User.id).where(User.subject == principal.subject))
    details: dict[str, Any] = {"provider_group": group_id, "version": version}
    if result:
        details["result"] = result
    db.add(AuditEvent(
        actor_user_id=user_id,
        actor_name=principal.display_name[:160],
        action=action,
        entity_type="platform_credential",
        entity_id=group_id,
        details=details,
    ))


def _configured(values: dict[str, str], group_id: str) -> bool:
    if group_id == "opencode":
        key = "groq_api_key" if values.get("base_url", "").rstrip("/") == "https://api.groq.com/openai/v1" else "api_key"
        return all(values.get(field, "") for field in ("base_url", "model", key))
    return all(values.get(field.key, "") for field in GROUP_BY_ID[group_id].fields)


def _test_opencode(values: dict[str, str]) -> tuple[str, str]:
    base_url = values.get("base_url", LLM_BASE_URL).rstrip("/")
    model = values.get("model", LLM_MODEL)
    api_key = values.get("groq_api_key", "") if base_url == "https://api.groq.com/openai/v1" else values.get("api_key", "")
    provider_name = "Groq" if base_url == "https://api.groq.com/openai/v1" else "OpenCode Go"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "EngOS/1.0"}
    if base_url == "https://opencode.ai/zen/go/v1":
        headers["x-opencode-session"] = "engos-platform-validation"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply only with OK."}],
        "max_tokens": 64,
        "temperature": 0,
    }
    if model.lower().startswith("deepseek-v4"):
        payload["thinking"] = {"type": "disabled"}
    try:
        response = httpx.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=httpx.Timeout(20.0, connect=5.0),
            follow_redirects=False,
        )
        response.raise_for_status()
        payload = response.json()
        answer = payload["choices"][0]["message"]["content"]
        if not isinstance(answer, str) or not answer.strip():
            return "failed", "The model endpoint responded but did not return a completion."
        return "verified", f"{provider_name} accepted the configured key and model."
    except httpx.HTTPStatusError as exc:
        denial = provider_denial(exc.response)
        return "failed", denial[1] if denial else f"{provider_name} validation failed. Check the model route and key, then try again."
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return "failed", f"{provider_name} validation failed. Check the model route and key, then try again."


def _test_github_app(values: dict[str, str]) -> tuple[str, str]:
    try:
        app_id = values["app_id"]
        now = int(time.time())
        token = jwt.encode(
            {"iat": now - 30, "exp": now + 300, "iss": str(app_id)},
            values["private_key"],
            algorithm="RS256",
        )
        response = httpx.get(
            "https://api.github.com/app",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "EngOS-Platform-Setup/1.0",
                "X-GitHub-Api-Version": "2026-03-10",
            },
            timeout=httpx.Timeout(15.0, connect=5.0),
            follow_redirects=False,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or str(payload.get("id", "")) != app_id:
            return "failed", "GitHub responded, but the App ID did not match the configured key."
        return "verified", "GitHub accepted the App ID and private key."
    except Exception:
        return "failed", "GitHub App validation failed. Check the App ID and PEM private key."


def _validate_group(group_id: str, values: dict[str, str]) -> tuple[str, str]:
    if not _configured(values, group_id):
        return "incomplete", "Complete all fields for this provider before testing it."
    if group_id == "opencode":
        return _test_opencode(values)
    if group_id == "github_app":
        return _test_github_app(values)
    if group_id == "slack":
        from app.provider_oauth import slack_client_secret_looks_like_access_token
        if slack_client_secret_looks_like_access_token(values.get("client_secret", "")):
            return "failed", "The Slack value looks like an access token. Enter the OAuth Client Secret instead."
    # OAuth client credentials cannot be authoritatively verified without a user consent code.
    # The provider verifies them during the first authorization-code exchange.
    return "ready_to_connect", "Configuration is complete. The provider verifies it during the first user sign-in."


@router.get("")
def list_platform_credentials(
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_platform_admin(principal)
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    try:
        return platform_credential_snapshot(db)
    except PlatformCredentialUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.put("/{group_id}")
def update_platform_credentials(
    group_id: str,
    payload: PlatformCredentialUpdate,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_platform_admin(principal)
    if group_id not in GROUP_BY_ID:
        raise HTTPException(status_code=404, detail="Platform credential group not found.")
    if not platform_encryption_ready():
        raise HTTPException(status_code=503, detail="Platform credential encryption is not configured on this server.")
    try:
        row = save_group_override(db, group_id, payload.values, principal.subject[:255])
    except PlatformCredentialUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except PlatformCredentialError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    _audit(db, principal, group_id, "platform_credential.updated", version=row.version)
    db.commit()
    response.headers["Cache-Control"] = "no-store, private"
    try:
        return platform_credential_snapshot(db)
    except PlatformCredentialUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.delete("/{group_id}")
def clear_platform_credentials(
    group_id: str,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_platform_admin(principal)
    if group_id not in GROUP_BY_ID:
        raise HTTPException(status_code=404, detail="Platform credential group not found.")
    try:
        removed = remove_group_override(db, group_id)
    except PlatformCredentialUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    _audit(db, principal, group_id, "platform_credential.cleared", result="override_removed" if removed else "no_override")
    db.commit()
    response.headers["Cache-Control"] = "no-store, private"
    try:
        return platform_credential_snapshot(db)
    except PlatformCredentialUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.post("/{group_id}/validate")
def validate_platform_credentials(
    group_id: str,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    require_platform_admin(principal)
    if group_id not in GROUP_BY_ID:
        raise HTTPException(status_code=404, detail="Platform credential group not found.")
    try:
        values = effective_group_values(group_id, db)
        result, message = _validate_group(group_id, values)
    except PlatformCredentialUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except PlatformCredentialError as error:
        result, message = "failed", str(error)
    _audit(db, principal, group_id, "platform_credential.validated", result=result)
    db.commit()
    response.headers["Cache-Control"] = "no-store, private"
    return {"status": result, "message": message}
