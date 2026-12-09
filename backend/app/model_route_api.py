"""Non-secret metadata for the server-managed AI route."""

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import current_principal
from app.database import get_db
from app.platform_credentials import PlatformCredentialUnavailable, resolve_platform_values
from app.schemas import Principal
from app.settings import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL


router = APIRouter(prefix="/api")


@router.get("/model-route")
def read_model_route(
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    del principal
    response.headers["Cache-Control"] = "no-store"
    try:
        config = resolve_platform_values("opencode", {
            "api_key": LLM_API_KEY, "base_url": LLM_BASE_URL, "model": LLM_MODEL,
        }, db)
    except (PlatformCredentialUnavailable, SQLAlchemyError):
        raise HTTPException(503, "Model route is unavailable. Contact an EngOS administrator.") from None

    model = config.get("model", "").strip()
    base = config.get("base_url", "").strip()
    try:
        parsed = urlparse(base)
        host = (parsed.hostname or "").casefold().rstrip(".")
    except ValueError:
        host = ""
    provider = {
        "api.groq.com": "Groq", "api.openai.com": "OpenAI",
        "api.deepseek.com": "DeepSeek API", "openrouter.ai": "OpenRouter",
        "api.openrouter.ai": "OpenRouter",
    }.get(host, "Custom provider" if host else None)
    if host == "opencode.ai":
        provider = "OpenCode Go" if parsed.path.rstrip("/").casefold().startswith("/zen/go") else "OpenCode"
    return {
        "provider": provider,
        "model": model or None,
        "configured": bool(model and host and config.get("api_key", "").strip()),
    }
