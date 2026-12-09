"""Persist provider usage without retaining prompts, completions, or raw payloads."""

from sqlalchemy.orm import Session

from app.models import LLMUsageEvent
from app.provider import ProviderUsage
from app.settings import LLM_MODEL
from app.platform_credentials import resolve_platform_values


def record_llm_usage(
    db: Session,
    usage: ProviderUsage,
    *,
    purpose: str,
    user_id: str | None,
    workspace_id: str | None = None,
    project_id: str | None = None,
) -> LLMUsageEvent:
    if purpose not in {"general_chat", "ri_chat", "ri_analysis", "automation_generation", "meeting_extraction", "sprint_recommendations"}:
        raise ValueError("Unsupported language-model usage purpose.")
    if project_id and not workspace_id:
        raise ValueError("Project-scoped model usage must include its workspace.")

    event = LLMUsageEvent(
        workspace_id=workspace_id,
        project_id=project_id,
        user_id=user_id,
        purpose=purpose,
        model=resolve_platform_values("opencode", {"model": LLM_MODEL}, db).get("model", "").strip()[:255],
        usage_status=usage.status,
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        total_tokens=usage.total_tokens,
        # OpenCode Go does not currently provide a verified cost field. Never infer subscription spend.
        provider_reported_cost=None,
        provider_reported_currency=None,
    )
    db.add(event)
    return event
