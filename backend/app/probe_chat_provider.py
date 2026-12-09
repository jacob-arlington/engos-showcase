"""Bounded live diagnostic: print transport metadata, never prompts or credentials."""
import json
import sys
from time import monotonic
from unittest.mock import patch

from app.provider import complete_with_usage
import app.provider as provider


snapshot = "Synthetic card: Team Velocity. Synthetic project: Transport Probe. Persona: Eng Manager. Primary metric: 5.0 SP/sprint. Current sprint: N/A. No source actions."
messages = [{"role": "system", "content": "Use only this synthetic test snapshot, never invent values."}]
messages += [{"role": "user", "content": ("Synthetic long-history padding. " * 80) + snapshot} for _ in range(5)]
messages += [{"role": "user", "content": snapshot + " Recap card, project, persona and exact metric in under 70 words."}]
kwargs = {"session_id": "synthetic-transport-probe"}

original_post = provider.httpx.post
injected = False
def measured_post(*args, **kwargs):
    global injected
    if "--fail-first" in sys.argv and not injected:
        injected = True
        print(json.dumps({"injected_test_http_status": 503}), flush=True)
        return provider.httpx.Response(503, request=provider.httpx.Request('POST', args[0]))
    if "--bounded-chat" in sys.argv:
        kwargs["json"] = {**kwargs["json"], "thinking": {"type": "disabled"}, "max_tokens": 4096}
    started = monotonic()
    try:
        response = original_post(*args, **kwargs)
        metadata = {"http_status": response.status_code, "elapsed_seconds": round(monotonic()-started, 2)}
        if response.is_success:
            value = response.json()
            choice = value.get("choices", [{}])[0]
            message = choice.get("message", {})
            metadata.update(finish_reason=choice.get("finish_reason"),
                            answer_chars=len(message.get("content") or ""),
                            reasoning_chars=len(message.get("reasoning_content") or ""))
        print(json.dumps(metadata), flush=True)
        return response
    except provider.httpx.HTTPError as exc:
        print(json.dumps({"transport_error": type(exc).__name__, "elapsed_seconds": round(monotonic()-started, 2)}), flush=True)
        raise

print(json.dumps({"message_count": len(messages), "input_chars": sum(len(x['content']) for x in messages)}), flush=True)
for attempt in range(2):
    with patch("app.provider.httpx.post", side_effect=measured_post):
        try:
            result = complete_with_usage(messages, **kwargs)
            print(json.dumps({"probe": attempt+1, "success": True, "answer_chars": len(result.content)}), flush=True)
        except provider.ProviderError:
            print(json.dumps({"probe": attempt+1, "success": False}), flush=True)
