"""Privacy-safe PostHog event mappings and metric primitives."""

import hashlib
import json
import re
from typing import Any


POSTHOG_EVENT_MAPPING_KEYS = (
    "active_event",
    "eligible_event",
    "adoption_event",
    "engagement_event",
    "content_interaction_event",
    "dashboard_view_event",
    "content_view_event",
    "content_share_event",
)
POSTHOG_CONTENT_PROPERTY_MAPPING_KEY = "content_id_property"
POSTHOG_CONTENT_PRIVACY_ACK_KEY = "content_privacy_acknowledged"
POSTHOG_OPTIONAL_EVENT_MAPPING_KEYS = frozenset({
    "content_interaction_event",
    "dashboard_view_event",
    "content_view_event",
    "content_share_event",
})
_POSTHOG_CONTENT_PROPERTY_PATTERN = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,99}\Z")
_POSTHOG_SENSITIVE_PROPERTY_PATTERN = re.compile(
    r"(?:email|phone|first.?name|last.?name|full.?name|address|user.?id|person.?id|distinct.?id|ip.?address|token|secret|password)",
    re.IGNORECASE,
)
POSTHOG_MAPPING_METADATA_KEY = "_engos_posthog_analytics_mapping"


def clean_posthog_event_mapping(
    raw_mapping: Any,
    discovered_events: Any,
    discovered_event_properties: Any = None,
) -> dict[str, str | bool]:
    if raw_mapping is None:
        raw_mapping = {}
    allowed_keys = {*POSTHOG_EVENT_MAPPING_KEYS, POSTHOG_CONTENT_PROPERTY_MAPPING_KEY, POSTHOG_CONTENT_PRIVACY_ACK_KEY}
    if not isinstance(raw_mapping, dict) or set(raw_mapping) - allowed_keys:
        raise ValueError("Choose PostHog events only from the discovered event list.")
    if not isinstance(discovered_events, list):
        raise ValueError("PostHog event inventory is unavailable; reconnect and rediscover events.")
    allowed = {
        event for event in discovered_events
        if isinstance(event, str) and event and len(event) <= 200
        and not any(ord(char) < 32 for char in event)
    }
    result: dict[str, str | bool] = {}
    for key in POSTHOG_EVENT_MAPPING_KEYS:
        value = raw_mapping.get(key)
        if value in (None, ""):
            result[key] = ""
            continue
        if not isinstance(value, str) or len(value) > 200 or any(ord(char) < 32 for char in value):
            raise ValueError("Choose PostHog events only from the discovered event list.")
        if value not in allowed:
            raise ValueError("A mapped PostHog event is no longer in the discovered event list. Rediscover events and map again.")
        result[key] = value

    raw_property = raw_mapping.get(POSTHOG_CONTENT_PROPERTY_MAPPING_KEY)
    if raw_property in (None, ""):
        result[POSTHOG_CONTENT_PROPERTY_MAPPING_KEY] = ""
    else:
        if (
            not isinstance(raw_property, str)
            or not _POSTHOG_CONTENT_PROPERTY_PATTERN.fullmatch(raw_property)
            or _POSTHOG_SENSITIVE_PROPERTY_PATTERN.search(raw_property)
        ):
            raise ValueError("Map a privacy-safe PostHog content identifier property, not a person identifier or sensitive property.")
        if not isinstance(discovered_event_properties, list):
            raise ValueError("PostHog event-property inventory is unavailable; rediscover properties and grant property_definition:read.")
        discovered_properties = {
            prop for prop in discovered_event_properties
            if isinstance(prop, str)
            and _POSTHOG_CONTENT_PROPERTY_PATTERN.fullmatch(prop)
            and not _POSTHOG_SENSITIVE_PROPERTY_PATTERN.search(prop)
        }
        if raw_property not in discovered_properties:
            raise ValueError("Choose a privacy-safe PostHog content identifier property from the discovered property inventory.")
        result[POSTHOG_CONTENT_PROPERTY_MAPPING_KEY] = raw_property

    privacy_acknowledged = raw_mapping.get(POSTHOG_CONTENT_PRIVACY_ACK_KEY, False)
    if not isinstance(privacy_acknowledged, bool):
        raise ValueError("Confirm the privacy and consent requirements for content analytics.")
    result[POSTHOG_CONTENT_PRIVACY_ACK_KEY] = privacy_acknowledged

    content_events = [
        result[key]
        for key in ("content_view_event", "content_interaction_event", "content_share_event")
        if result[key]
    ]
    if len(content_events) != len(set(content_events)):
        raise ValueError("Content views, interactions, and shares must use distinct discovered PostHog events.")
    return result


def posthog_mapping_fingerprint(mapping: dict[str, str | bool]) -> str:
    normalized = {
        key: mapping.get(key, "")
        for key in POSTHOG_EVENT_MAPPING_KEYS
        if key not in POSTHOG_OPTIONAL_EVENT_MAPPING_KEYS or mapping.get(key, "")
    }
    content_property = mapping.get(POSTHOG_CONTENT_PROPERTY_MAPPING_KEY, "")
    if content_property:
        normalized[POSTHOG_CONTENT_PROPERTY_MAPPING_KEY] = content_property
    if mapping.get(POSTHOG_CONTENT_PRIVACY_ACK_KEY) is True:
        normalized[POSTHOG_CONTENT_PRIVACY_ACK_KEY] = True
    return hashlib.sha256(
        json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode("utf-8"),
    ).hexdigest()


def posthog_event_sql_literal(value: str) -> str:
    """Escape an exact, schema-validated event name as a ClickHouse string literal."""
    if not isinstance(value, str) or not value or len(value) > 200 or re.search(r"[\x00-\x1f\x7f]", value):
        raise ValueError("Invalid PostHog event name.")
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def posthog_content_property_sql_expression(value: str) -> str:
    """Return a safe HogQL event-property expression for a discovered content identifier."""
    if (
        not isinstance(value, str)
        or not _POSTHOG_CONTENT_PROPERTY_PATTERN.fullmatch(value)
        or _POSTHOG_SENSITIVE_PROPERTY_PATTERN.search(value)
    ):
        raise ValueError("Invalid PostHog content identifier property.")
    return f"properties.{value}"
