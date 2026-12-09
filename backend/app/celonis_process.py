"""Privacy-preserving validation and aggregation for Celonis process events."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any


CASE_FIELD_TYPES = {"string", "text", "varchar", "integer", "int", "long", "numeric", "number"}
ACTIVITY_FIELD_TYPES = {"string", "text", "varchar"}
TIMESTAMP_FIELD_TYPES = {"date", "datetime", "timestamp", "time"}
MAX_ACTIVITY_NAMES = 100
MAX_ACTIVITY_NAME_LENGTH = 200
PROCESS_COMPARISON_WINDOW_DAYS = 30
PROCESS_COMPARISON_MIN_CASES_PER_WINDOW = 5


def _activity_names(value: Any, field_name: str, *, required: bool = True) -> list[str]:
    if not isinstance(value, list) or (required and not value) or len(value) > MAX_ACTIVITY_NAMES:
        count = f"one to {MAX_ACTIVITY_NAMES}" if required else f"zero to {MAX_ACTIVITY_NAMES}"
        raise ValueError(f"Map {count} exact values for {field_name}.")
    result: list[str] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, str):
            raise ValueError(f"Activity values for {field_name} must be text.")
        name = raw.strip()
        key = name.casefold()
        if not name or len(name) > MAX_ACTIVITY_NAME_LENGTH or key in seen:
            raise ValueError(f"Activity values for {field_name} must be unique, non-empty, and at most {MAX_ACTIVITY_NAME_LENGTH} characters.")
        seen.add(key)
        result.append(name)
    return result


def clean_process_mapping(value: Any, fields: Any) -> dict[str, Any]:
    """Validate user mappings against the discovered Celonis record schema."""
    if not isinstance(value, dict) or not isinstance(fields, list):
        raise ValueError("Choose a discovered Celonis record and map its case, activity, and timestamp fields.")
    field_by_id = {
        item.get("id"): item
        for item in fields
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    case_field_id = value.get("case_field_id")
    activity_field_id = value.get("activity_field_id")
    timestamp_field_id = value.get("timestamp_field_id")
    if any(not isinstance(item, str) or item not in field_by_id for item in (case_field_id, activity_field_id, timestamp_field_id)):
        raise ValueError("Choose case, activity, and timestamp fields from the discovered Celonis record schema.")
    if len({case_field_id, activity_field_id, timestamp_field_id}) != 3:
        raise ValueError("Case, activity, and timestamp mappings must use three different fields.")

    def field_type(field_id: str) -> str:
        return str(field_by_id[field_id].get("type") or "").strip().casefold()

    if field_type(case_field_id) not in CASE_FIELD_TYPES:
        raise ValueError("The selected Celonis case field must be a text or numeric identifier.")
    if field_type(activity_field_id) not in ACTIVITY_FIELD_TYPES:
        raise ValueError("The selected Celonis activity field must be text.")
    if field_type(timestamp_field_id) not in TIMESTAMP_FIELD_TYPES:
        raise ValueError("The selected Celonis timestamp field must be a date/time field.")

    starts = _activity_names(value.get("start_activities"), "start activity")
    completions = _activity_names(value.get("completion_activities"), "completion activity")
    active = _activity_names(value.get("active_activities"), "active activity")
    waiting = _activity_names(value.get("waiting_activities"), "waiting activity")
    manual_candidates = _activity_names(
        value.get("manual_candidate_activities", []),
        "manual candidate activity",
        required=False,
    )
    start_keys = {item.casefold() for item in starts}
    completion_keys = {item.casefold() for item in completions}
    active_keys = {item.casefold() for item in active}
    waiting_keys = {item.casefold() for item in waiting}
    manual_candidate_keys = {item.casefold() for item in manual_candidates}
    if start_keys & completion_keys:
        raise ValueError("Start and completion activities must be different.")
    if start_keys - active_keys:
        raise ValueError("Every mapped start activity must also be classified as active.")
    if active_keys & waiting_keys:
        raise ValueError("An activity cannot be classified as both active and waiting.")
    if manual_candidate_keys - active_keys:
        raise ValueError("Manual candidate activities must also be explicitly mapped as active activities.")

    return {
        "case_field_id": case_field_id,
        "activity_field_id": activity_field_id,
        "timestamp_field_id": timestamp_field_id,
        "start_activities": starts,
        "completion_activities": completions,
        "active_activities": active,
        "waiting_activities": waiting,
        "manual_candidate_activities": manual_candidates,
    }


def process_mapping_fingerprint(mapping: dict[str, Any]) -> str:
    canonical = json.dumps(mapping, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _event_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def aggregate_process_events(
    events: list[dict[str, Any]],
    mapping: dict[str, Any],
    *,
    inventory_complete: bool,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Aggregate in-memory event rows; case identifiers never leave this function."""
    if as_of is None:
        as_of = datetime.now(timezone.utc)
    elif as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("The process comparison timestamp must be timezone-aware.")
    else:
        as_of = as_of.astimezone(timezone.utc)
    current_period_start = as_of - timedelta(days=PROCESS_COMPARISON_WINDOW_DAYS)
    previous_period_start = as_of - timedelta(days=2 * PROCESS_COMPARISON_WINDOW_DAYS)

    def period_for(timestamp: datetime) -> str | None:
        if current_period_start <= timestamp < as_of:
            return "current"
        if previous_period_start <= timestamp < current_period_start:
            return "previous"
        return None

    active = {str(item).casefold() for item in mapping.get("active_activities", [])}
    waiting = {str(item).casefold() for item in mapping.get("waiting_activities", [])}
    starts = {str(item).casefold() for item in mapping.get("start_activities", [])}
    completions = {str(item).casefold() for item in mapping.get("completion_activities", [])}
    manual_candidates = mapping.get("manual_candidate_activities", [])
    manual_candidate_labels = {
        str(item).casefold(): str(item)
        for item in manual_candidates
        if isinstance(item, str) and item.strip()
    } if isinstance(manual_candidates, list) else {}
    candidate_totals = {
        key: {"event_count": 0, "case_count": 0, "active_seconds_total": 0.0}
        for key in manual_candidate_labels
    }
    by_case: dict[str, list[tuple[datetime, str]]] = {}
    invalid_event_count = 0
    for event in events:
        if not isinstance(event, dict):
            invalid_event_count += 1
            continue
        case_value = event.get("case")
        activity_value = event.get("activity")
        timestamp = event.get("timestamp")
        case_id = str(case_value).strip() if isinstance(case_value, (str, int, float)) and not isinstance(case_value, bool) else ""
        activity = activity_value.strip() if isinstance(activity_value, str) else ""
        if not case_id or not activity or not isinstance(timestamp, datetime) or timestamp.tzinfo is None:
            invalid_event_count += 1
            continue
        by_case.setdefault(case_id, []).append((timestamp.astimezone(timezone.utc), activity.casefold()))

    completed_cases = 0
    incomplete_cases = 0
    unclassified_cases = 0
    unclassified_current_cases = 0
    unclassified_previous_cases = 0
    current_period_cycles: list[float] = []
    previous_period_cycles: list[float] = []
    active_seconds_total = 0.0
    waiting_seconds_total = 0.0
    cycle_seconds_total = 0.0
    for case_events in by_case.values():
        case_events.sort(key=lambda item: item[0])
        timestamps = [item[0] for item in case_events]
        if len(timestamps) != len(set(timestamps)):
            # Same-time events have no reliable sequence; do not fabricate duration.
            unclassified_cases += 1
            affected_periods = {period for timestamp in timestamps if (period := period_for(timestamp)) is not None}
            unclassified_current_cases += int("current" in affected_periods)
            unclassified_previous_cases += int("previous" in affected_periods)
            continue
        start_index = next((index for index, (_, activity) in enumerate(case_events) if activity in starts), None)
        if start_index is None:
            incomplete_cases += 1
            completion_times = [timestamp for timestamp, activity in case_events if activity in completions]
            affected_periods = {period for timestamp in completion_times if (period := period_for(timestamp)) is not None}
            unclassified_current_cases += int("current" in affected_periods)
            unclassified_previous_cases += int("previous" in affected_periods)
            continue
        completion_index = next(
            (index for index in range(start_index + 1, len(case_events)) if case_events[index][1] in completions),
            None,
        )
        if completion_index is None:
            incomplete_cases += 1
            continue
        completed_cases += 1
        completion_at = case_events[completion_index][0]
        cycle_seconds = (completion_at - case_events[start_index][0]).total_seconds()
        if cycle_seconds <= 0:
            unclassified_cases += 1
            period = period_for(completion_at)
            unclassified_current_cases += int(period == "current")
            unclassified_previous_cases += int(period == "previous")
            continue
        case_active = 0.0
        case_waiting = 0.0
        case_candidates: dict[str, tuple[int, float]] = {}
        classified = True
        for index in range(start_index, completion_index):
            activity = case_events[index][1]
            duration = (case_events[index + 1][0] - case_events[index][0]).total_seconds()
            if duration < 0:
                classified = False
                break
            if activity in active:
                case_active += duration
                if activity in manual_candidate_labels:
                    candidate_count, candidate_seconds = case_candidates.get(activity, (0, 0.0))
                    case_candidates[activity] = (candidate_count + 1, candidate_seconds + duration)
            elif activity in waiting:
                case_waiting += duration
            else:
                classified = False
                break
        if not classified or abs((case_active + case_waiting) - cycle_seconds) > 0.001:
            unclassified_cases += 1
            period = period_for(completion_at)
            unclassified_current_cases += int(period == "current")
            unclassified_previous_cases += int(period == "previous")
            continue
        active_seconds_total += case_active
        waiting_seconds_total += case_waiting
        cycle_seconds_total += cycle_seconds
        period = period_for(completion_at)
        if period == "current":
            current_period_cycles.append(cycle_seconds)
        elif period == "previous":
            previous_period_cycles.append(cycle_seconds)
        for activity, (candidate_count, candidate_seconds) in case_candidates.items():
            totals = candidate_totals[activity]
            totals["event_count"] += candidate_count
            totals["case_count"] += 1
            totals["active_seconds_total"] += candidate_seconds

    metric_complete = (
        inventory_complete
        and invalid_event_count == 0
        and completed_cases > 0
        and unclassified_cases == 0
        and cycle_seconds_total > 0
    )
    current_median_cycle_seconds = median(current_period_cycles) if current_period_cycles else None
    previous_median_cycle_seconds = median(previous_period_cycles) if previous_period_cycles else None
    cycle_time_comparison = {
        "window_days": PROCESS_COMPARISON_WINDOW_DAYS,
        "minimum_cases_per_window": PROCESS_COMPARISON_MIN_CASES_PER_WINDOW,
        "current_case_count": len(current_period_cycles),
        "current_median_cycle_seconds": round(current_median_cycle_seconds, 3) if current_median_cycle_seconds is not None else None,
        "previous_case_count": len(previous_period_cycles),
        "previous_median_cycle_seconds": round(previous_median_cycle_seconds, 3) if previous_median_cycle_seconds is not None else None,
        "complete": (
            inventory_complete
            and invalid_event_count == 0
            and unclassified_current_cases == 0
            and unclassified_previous_cases == 0
            and len(current_period_cycles) >= PROCESS_COMPARISON_MIN_CASES_PER_WINDOW
            and len(previous_period_cycles) >= PROCESS_COMPARISON_MIN_CASES_PER_WINDOW
            and previous_median_cycle_seconds is not None
            and previous_median_cycle_seconds > 0
        ),
    }
    manual_activity_candidates = [
        {
            "activity": manual_candidate_labels[activity],
            "event_count": totals["event_count"],
            "case_count": totals["case_count"],
            "active_seconds_total": round(totals["active_seconds_total"], 3),
        }
        for activity, totals in candidate_totals.items()
    ]
    return {
        "inventory_complete": inventory_complete,
        "metric_complete": metric_complete,
        "event_count": len(events),
        "completed_case_count": completed_cases,
        "incomplete_case_count": incomplete_cases,
        "unclassified_case_count": unclassified_cases,
        "invalid_event_count": invalid_event_count,
        "active_seconds_total": round(active_seconds_total, 3),
        "waiting_seconds_total": round(waiting_seconds_total, 3),
        "cycle_seconds_total": round(cycle_seconds_total, 3),
        "cycle_time_comparison": cycle_time_comparison,
        "manual_activity_candidates": manual_activity_candidates,
        "efficiency_percent": round(100 * active_seconds_total / cycle_seconds_total, 3) if metric_complete else None,
        "average_cycle_seconds": round(cycle_seconds_total / completed_cases, 3) if metric_complete else None,
    }
