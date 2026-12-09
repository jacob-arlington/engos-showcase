import json
import logging
from dataclasses import dataclass
from time import monotonic, sleep
from typing import Any

import httpx

from app.settings import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from app.platform_credentials import resolve_platform_values
from app.provider_denials import provider_denial


logger = logging.getLogger(__name__)


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, usage: "ProviderUsage | None" = None, category: str = "unavailable") -> None:
        super().__init__(message)
        self.usage = usage
        self.category = category


@dataclass(frozen=True)
class ProviderUsage:
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    status: str

    @classmethod
    def from_payload(cls, payload: Any) -> "ProviderUsage":
        if not isinstance(payload, dict):
            return cls(None, None, None, "unavailable")

        def token_count(key: str) -> int | None:
            value = payload.get(key)
            return value if type(value) is int and value >= 0 else None

        prompt = token_count("prompt_tokens")
        completion = token_count("completion_tokens")
        total = token_count("total_tokens")
        if prompt is not None and completion is not None and total is not None:
            if prompt + completion != total:
                return cls(None, None, None, "invalid")
            return cls(prompt, completion, total, "reported")
        if prompt is not None or completion is not None or total is not None:
            return cls(prompt, completion, total, "partial")
        return cls(None, None, None, "unavailable")


@dataclass(frozen=True)
class ProviderCompletion:
    content: str
    usage: ProviderUsage


def complete_with_usage(
    messages: list[dict[str, str]], *, session_id: str, json_mode: bool = False,
    expected_route: tuple[str, str] | None = None,
) -> ProviderCompletion:
    config = resolve_platform_values("opencode", {
        "api_key": LLM_API_KEY,
        "base_url": LLM_BASE_URL,
        "model": LLM_MODEL,
    })
    api_key = config.get("api_key", "")
    base_url = config.get("base_url", "").rstrip("/")
    model = config.get("model", "")
    if expected_route is not None and expected_route != (base_url, model):
        raise ProviderError("The model route changed. Review and consent again.", category="route_changed")
    if not api_key or not base_url or not model:
        raise ProviderError("The server-side language model provider is not configured.")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "EngOS/1.0"}
    if base_url == "https://opencode.ai/zen/go/v1":
        headers["x-opencode-session"] = session_id
    payload: dict = {"model": model, "messages": messages, "temperature": 0.2}
    if base_url == "https://api.groq.com/openai/v1" and model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}:
        payload["reasoning_effort"] = "low"
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
        if "reasoning_effort" in payload:
            payload["reasoning_format"] = "hidden"
    else:
        payload["max_tokens"] = 4096
        if model.lower().startswith("deepseek-v4"):
            # Chat recaps must not inherit the provider's large default thinking budget.
            payload["thinking"] = {"type": "disabled"}
    deadline = monotonic() + 85
    attempts = 1 if json_mode else 2
    for attempt in range(attempts):
        remaining = deadline - monotonic()
        category, status, delay = "unavailable", None, 0.5
        try:
            response = httpx.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=httpx.Timeout(90.0, connect=10.0) if json_mode else
                    httpx.Timeout(max(1.0, min(40.0, remaining - 10)), connect=5.0, write=5.0, pool=5.0),
            )
            response.raise_for_status()
            data = response.json()
            usage = ProviderUsage.from_payload(data.get("usage") if isinstance(data, dict) else None)
            choice = data["choices"][0]
            answer = choice["message"]["content"]
            if choice.get("finish_reason") == "length":
                raise ProviderError("The language model response exceeded its output limit. Try a shorter question.", usage=usage, category="truncated")
            if not isinstance(answer, str) or not answer.strip():
                raise ProviderError("The language model provider returned an empty response. Please retry.", usage=usage, category="empty_response")
            return ProviderCompletion(content=answer.strip(), usage=usage)
        except ProviderError as exc:
            logger.warning("llm_request_failed category=%s attempt=%s", exc.category, attempt + 1)
            raise
        except httpx.TimeoutException:
            category = "timeout"
        except (httpx.NetworkError, httpx.RemoteProtocolError):
            category = "connection"
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            denial = provider_denial(exc.response)
            if denial:
                logger.warning("llm_request_failed category=%s status=%s attempt=%s", denial[0], status, attempt + 1)
                raise ProviderError(denial[1], category=denial[0]) from None
            category = "rate_limited" if status == 429 else "upstream_http"
            if status not in {408, 429, 502, 503, 504}:
                attempts = attempt + 1
            if "Retry-After" in exc.response.headers:
                try:
                    delay = max(0.5, float(exc.response.headers["Retry-After"]))
                except ValueError:
                    attempts = attempt + 1
                if not 0.5 <= delay <= 2:
                    attempts = attempt + 1
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, AttributeError):
            category = "invalid_response"
            attempts = attempt + 1
        # Never log exception text, upstream bodies, headers, prompts or credentials.
        logger.warning("llm_request_failed category=%s status=%s attempt=%s", category, status, attempt + 1)
        if attempt + 1 >= attempts or deadline - monotonic() < delay + 11:
            raise ProviderError(f"The language model request failed ({category}). Please retry.", category=category) from None
        sleep(delay)
    raise ProviderError("The language model request failed. Please retry.")


def complete(messages: list[dict[str, str]], *, session_id: str, json_mode: bool = False) -> str:
    return complete_with_usage(messages, session_id=session_id, json_mode=json_mode).content


def complete_json_with_usage(
    messages: list[dict[str, str]], *, session_id: str, expected_route: tuple[str, str] | None = None
) -> tuple[dict, ProviderUsage]:
    kwargs = {"expected_route": expected_route} if expected_route is not None else {}
    completion = complete_with_usage(messages, session_id=session_id, json_mode=True, **kwargs)
    raw = completion.content
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        raise ProviderError("The language model returned an invalid structured result.", usage=completion.usage) from None
    if not isinstance(value, dict):
        raise ProviderError("The language model returned an invalid structured result.", usage=completion.usage)
    return value, completion.usage


def complete_json(messages: list[dict[str, str]], *, session_id: str) -> dict:
    return complete_json_with_usage(messages, session_id=session_id)[0]
