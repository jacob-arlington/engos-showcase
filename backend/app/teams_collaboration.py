"""Privacy-preserving, project-scoped Microsoft Teams participation metrics."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable


TEAMS_COLLABORATION_MAPPING_METADATA_KEY = "_engos_teams_collaboration_mapping"
TEAMS_COLLABORATION_OBJECT_TYPE = "teams_collaboration_aggregate"
TEAMS_COLLABORATION_WINDOW_DAYS = 30
TEAMS_COLLABORATION_MIN_COHORT_SIZE = 5


def clean_teams_collaboration_mapping(raw: Any) -> dict[str, bool] | None:
    """Accept only an explicit privacy acknowledgement; false removes the mapping."""
    if raw is None:
        return None
    if (
        not isinstance(raw, dict)
        or set(raw) != {"privacy_acknowledged"}
        or type(raw.get("privacy_acknowledged")) is not bool
    ):
        raise ValueError("Teams collaboration mapping requires an explicit privacy acknowledgement.")
    if raw["privacy_acknowledged"] is not True:
        return None
    return {"privacy_acknowledged": True}


def teams_collaboration_mapping_fingerprint(team_id: str) -> str:
    if not isinstance(team_id, str) or not team_id.strip() or len(team_id) > 255:
        raise ValueError("A valid Microsoft Teams resource is required.")
    value = f"engos-teams-collaboration-v1\0{team_id.strip()}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _explicit_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _eligible_member_ids(members: Iterable[dict[str, Any]]) -> set[str]:
    eligible: set[str] = set()
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("Microsoft Teams returned an invalid member roster.")
        member_type = member.get("@odata.type")
        if isinstance(member_type, str) and "user" not in member_type.casefold():
            if "conversationmember" in member_type.casefold():
                continue
            raise ValueError("Microsoft Teams returned an unrecognized member type.")
        raw_id = member.get("userId")
        if not isinstance(raw_id, str) or not raw_id.strip() or len(raw_id) > 255:
            raise ValueError("Microsoft Teams returned an incomplete user roster.")
        eligible.add(raw_id.strip())
    return eligible


def aggregate_teams_participation(
    members: Iterable[dict[str, Any]],
    messages: Iterable[dict[str, Any]],
    measured_at: datetime,
) -> dict[str, Any] | None:
    """Return only a 30-day aggregate, or None when small cohorts must be suppressed.

    `messages` must contain only the minimal in-memory fields needed for calculation.
    Callers must not persist provider IDs, message bodies, member names, or channel data.
    """
    if not isinstance(measured_at, datetime) or measured_at.tzinfo is None or measured_at.utcoffset() is None:
        raise ValueError("The measurement timestamp must include a timezone.")
    measured_utc = measured_at.astimezone(timezone.utc)
    member_ids = _eligible_member_ids(members)
    if not member_ids:
        raise ValueError("Microsoft Teams returned no eligible user members.")

    cutoff = measured_utc - timedelta(days=TEAMS_COLLABORATION_WINDOW_DAYS)
    active_ids: set[str] = set()
    for message in messages:
        if not isinstance(message, dict):
            raise ValueError("Microsoft Teams returned an invalid message record.")
        if message.get("messageType") != "message" or message.get("deletedDateTime"):
            continue
        sender = message.get("from")
        sender_user = sender.get("user") if isinstance(sender, dict) else None
        sender_id = sender_user.get("id") if isinstance(sender_user, dict) else None
        if not isinstance(sender_id, str) or sender_id not in member_ids:
            continue
        created_at = _explicit_datetime(message.get("createdDateTime"))
        if created_at is None:
            raise ValueError("Microsoft Teams returned an invalid message timestamp.")
        if cutoff <= created_at <= measured_utc:
            active_ids.add(sender_id)

    eligible_count = len(member_ids)
    active_count = len(active_ids)
    inactive_count = eligible_count - active_count
    if (
        active_count < TEAMS_COLLABORATION_MIN_COHORT_SIZE
        or inactive_count < TEAMS_COLLABORATION_MIN_COHORT_SIZE
    ):
        return None

    return {
        "active_members": active_count,
        "eligible_members": eligible_count,
        "rate_percent": round(active_count * 100 / eligible_count, 2),
        "window_days": TEAMS_COLLABORATION_WINDOW_DAYS,
        "measured_at": measured_utc.isoformat(),
    }
