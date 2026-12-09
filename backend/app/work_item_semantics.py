"""Shared, privacy-safe work-item type classification helpers."""

import hashlib
import re
from typing import Any


DEFECT_TYPE_ALIASES_METADATA_KEY = "_engos_defect_type_aliases"
DEFECT_LABEL_ALIASES_METADATA_KEY = "_engos_defect_label_aliases"
TEST_CASE_TYPE_ALIASES_METADATA_KEY = "_engos_test_case_type_aliases"
STORY_TYPE_ALIASES_METADATA_KEY = "_engos_story_type_aliases"
INCIDENT_TYPE_ALIASES_METADATA_KEY = "_engos_incident_type_aliases"
POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY = "_engos_post_incident_review_type_aliases"
INCIDENT_LIFECYCLE_STATE_MAPPING_METADATA_KEY = "_engos_incident_lifecycle_state_mapping"
INCIDENT_SERVICE_FIELD_METADATA_KEY = "_engos_incident_service_field"
CHANGE_REQUEST_TYPE_ALIASES_METADATA_KEY = "_engos_change_request_type_aliases"
RISK_TYPE_ALIASES_METADATA_KEY = "_engos_risk_type_aliases"
CHANGE_APPROVAL_STATE_MAPPING_METADATA_KEY = "_engos_change_approval_status_mapping"
WORKFLOW_PHASE_MAPPING_METADATA_KEY = "_engos_workflow_phase_mapping"
STATUS_ACTIVITY_MAPPING_METADATA_KEY = "_engos_status_activity_mapping"
DEFAULT_DEFECT_TYPES = frozenset({"bug", "defect"})
WORKFLOW_PHASE_KEYS = ("requirements", "development", "qa", "release", "handoff_ready", "done", "not_started", "blocked")
CHANGE_APPROVAL_STATE_KEYS = ("pending", "approved", "rejected")


def normalize_work_item_type(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE).split())


def normalize_work_item_label(value: Any) -> str:
    """Normalize label casing and whitespace while preserving punctuation for exact label matches."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.casefold().split())


def configured_defect_types(metadata: Any) -> frozenset[str]:
    names = set(DEFAULT_DEFECT_TYPES)
    if not isinstance(metadata, dict):
        return frozenset(names)
    aliases = metadata.get(DEFECT_TYPE_ALIASES_METADATA_KEY)
    if not isinstance(aliases, list):
        return frozenset(names)
    for alias in aliases:
        normalized = normalize_work_item_type(alias)
        if normalized and len(alias.strip()) <= 80:
            names.add(normalized)
    return frozenset(names)


def configured_defect_labels(metadata: Any) -> frozenset[str]:
    if not isinstance(metadata, dict):
        return frozenset()
    aliases = metadata.get(DEFECT_LABEL_ALIASES_METADATA_KEY)
    if not isinstance(aliases, list):
        return frozenset()
    labels = set()
    for alias in aliases:
        normalized = normalize_work_item_label(alias)
        if normalized and len(alias.strip()) <= 80:
            labels.add(normalized)
    return frozenset(labels)


def is_defect_work_item(issue_type: Any, metadata: Any = None, labels: Any = None) -> bool:
    normalized = normalize_work_item_type(issue_type)
    if normalized and normalized in configured_defect_types(metadata):
        return True
    configured_labels = configured_defect_labels(metadata)
    if not configured_labels or not isinstance(labels, (list, tuple)):
        return False
    return any(
        normalized_label in configured_labels
        for label in labels
        if (normalized_label := normalize_work_item_label(label))
    )


def configured_test_case_types(metadata: Any) -> frozenset[str]:
    if not isinstance(metadata, dict):
        return frozenset()
    aliases = metadata.get(TEST_CASE_TYPE_ALIASES_METADATA_KEY)
    if not isinstance(aliases, list):
        return frozenset()
    names = set()
    for alias in aliases:
        if isinstance(alias, str) and alias.strip() and len(alias.strip()) <= 80:
            normalized = normalize_work_item_type(alias)
            if normalized:
                names.add(normalized)
    return frozenset(names)


def is_test_case_work_item(issue_type: Any, metadata: Any = None) -> bool:
    normalized = normalize_work_item_type(issue_type)
    return bool(normalized and normalized in configured_test_case_types(metadata))


def test_case_type_classification_fingerprint(metadata: Any = None) -> str:
    canonical = "\x1f".join(sorted(configured_test_case_types(metadata)))
    return hashlib.sha256(f"engos-test-case-types-v1\x1f{canonical}".encode("utf-8")).hexdigest()


def configured_story_types(metadata: Any) -> frozenset[str]:
    return _configured_provider_types(metadata, STORY_TYPE_ALIASES_METADATA_KEY)


def story_classification_fingerprint(metadata: Any = None) -> str:
    """Fingerprint exact story-type and workflow-phase onboarding mappings."""
    story_types = "\x1f".join(sorted(configured_story_types(metadata)))
    raw_mapping = metadata.get(WORKFLOW_PHASE_MAPPING_METADATA_KEY) if isinstance(metadata, dict) else None
    phase_statuses: list[str] = []
    if isinstance(raw_mapping, dict):
        for phase, statuses in raw_mapping.items():
            if not isinstance(phase, str) or phase not in WORKFLOW_PHASE_KEYS or not isinstance(statuses, list):
                phase_statuses.append("!invalid")
                continue
            for status in statuses:
                normalized = re.sub(r"[^a-z0-9]+", " ", status.casefold()).strip() if isinstance(status, str) else ""
                phase_statuses.append(f"{phase}:{normalized}" if normalized else "!invalid")
    elif raw_mapping is not None:
        phase_statuses.append("!invalid")
    workflow = "\x1f".join(sorted(phase_statuses))
    canonical = f"stories:{story_types}\x1eworkflow:{workflow}"
    return hashlib.sha256(f"engos-story-classification-v1\x1f{canonical}".encode("utf-8")).hexdigest()


def configured_incident_types(metadata: Any) -> frozenset[str]:
    return _configured_provider_types(metadata, INCIDENT_TYPE_ALIASES_METADATA_KEY)


def is_incident_work_item(issue_type: Any, metadata: Any = None) -> bool:
    normalized = normalize_work_item_type(issue_type)
    return bool(normalized and normalized in configured_incident_types(metadata))


def clean_incident_service_field_key(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Incident service field keys must be text.")
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) > 128 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,127}", cleaned):
        raise ValueError("Enter an exact provider field key using letters, digits, dots, underscores, or hyphens.")
    return cleaned


def configured_incident_service_field(metadata: Any) -> str | None:
    if not isinstance(metadata, dict):
        return None
    raw_field = metadata.get(INCIDENT_SERVICE_FIELD_METADATA_KEY)
    if raw_field is None:
        return None
    try:
        return clean_incident_service_field_key(raw_field) or None
    except ValueError:
        return None


def clean_incident_service_identity(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 255 or any(ord(character) < 32 or ord(character) == 127 for character in cleaned):
        return None
    return cleaned


def incident_service_field_classification_fingerprint(metadata: Any = None) -> str:
    """Fingerprint the mapped incident types and exact provider field used for service joins."""
    incident_types = "\x1f".join(sorted(configured_incident_types(metadata)))
    field_key = configured_incident_service_field(metadata) or ""
    canonical = f"incidents:{incident_types}\x1efield:{field_key}"
    return hashlib.sha256(f"engos-incident-service-field-v1\x1f{canonical}".encode("utf-8")).hexdigest()


def configured_post_incident_review_types(metadata: Any) -> frozenset[str]:
    return _configured_provider_types(metadata, POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY)


def configured_incident_lifecycle_states(metadata: Any) -> dict[str, frozenset[str]]:
    """Return exact normalized incident start/restore states, failing closed on invalid metadata."""
    empty = {"started": frozenset(), "restored": frozenset()}
    raw = metadata.get(INCIDENT_LIFECYCLE_STATE_MAPPING_METADATA_KEY) if isinstance(metadata, dict) else None
    if not isinstance(raw, dict) or set(raw) - {"started", "restored"}:
        return empty

    normalized: dict[str, set[str]] = {"started": set(), "restored": set()}
    seen: set[str] = set()
    for category in ("started", "restored"):
        values = raw.get(category, [])
        if not isinstance(values, list):
            return empty
        for value in values:
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
                return empty
            status = re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()
            if not status or status in seen:
                return empty
            seen.add(status)
            normalized[category].add(status)
    return {category: frozenset(values) for category, values in normalized.items()}


def incident_lifecycle_classification_fingerprint(metadata: Any = None) -> str:
    incident_types = "\x1f".join(sorted(configured_incident_types(metadata)))
    states = configured_incident_lifecycle_states(metadata)
    started = "\x1f".join(sorted(states["started"]))
    restored = "\x1f".join(sorted(states["restored"]))
    canonical = f"incidents:{incident_types}\x1estarted:{started}\x1erestored:{restored}"
    return hashlib.sha256(f"engos-incident-lifecycle-v1\x1f{canonical}".encode("utf-8")).hexdigest()


def configured_change_request_types(metadata: Any) -> frozenset[str]:
    return _configured_provider_types(metadata, CHANGE_REQUEST_TYPE_ALIASES_METADATA_KEY)


def configured_risk_types(metadata: Any) -> frozenset[str]:
    """Return only exact work-item types explicitly identified as delivery risks."""
    return _configured_provider_types(metadata, RISK_TYPE_ALIASES_METADATA_KEY)


def risk_type_classification_fingerprint(metadata: Any = None) -> str:
    """Fingerprint exact onboarding-selected delivery-risk work-item types."""
    risk_types = "\x1f".join(sorted(configured_risk_types(metadata)))
    return hashlib.sha256(f"engos-risk-types-v1\x1f{risk_types}".encode("utf-8")).hexdigest()


def configured_change_approval_states(metadata: Any) -> dict[str, frozenset[str]]:
    raw = metadata.get(CHANGE_APPROVAL_STATE_MAPPING_METADATA_KEY) if isinstance(metadata, dict) else None
    empty = {state: frozenset() for state in CHANGE_APPROVAL_STATE_KEYS}
    if not isinstance(raw, dict) or set(raw) - set(CHANGE_APPROVAL_STATE_KEYS):
        return empty
    result: dict[str, frozenset[str]] = {}
    seen: set[str] = set()
    for category in CHANGE_APPROVAL_STATE_KEYS:
        statuses = raw.get(category, [])
        if not isinstance(statuses, list) or len(statuses) > 25:
            return empty
        normalized_statuses: set[str] = set()
        for status in statuses:
            normalized = normalize_work_item_type(status)
            if not normalized or len(status.strip()) > 80 or normalized in seen:
                return empty
            seen.add(normalized)
            normalized_statuses.add(normalized)
        result[category] = frozenset(normalized_statuses)
    return result


def _configured_provider_types(metadata: Any, key: str) -> frozenset[str]:
    if not isinstance(metadata, dict):
        return frozenset()
    aliases = metadata.get(key)
    if not isinstance(aliases, list):
        return frozenset()
    names = set()
    for alias in aliases:
        if isinstance(alias, str) and alias.strip() and len(alias.strip()) <= 80:
            normalized = normalize_work_item_type(alias)
            if normalized:
                names.add(normalized)
    return frozenset(names)


def incident_type_classification_fingerprint(metadata: Any = None) -> str:
    incident_types = "\x1f".join(sorted(configured_incident_types(metadata)))
    review_types = "\x1f".join(sorted(configured_post_incident_review_types(metadata)))
    canonical = f"incidents:{incident_types}\x1ereviews:{review_types}"
    return hashlib.sha256(f"engos-incident-types-v1\x1f{canonical}".encode("utf-8")).hexdigest()


def change_request_classification_fingerprint(metadata: Any = None) -> str:
    """Fingerprint exact change-request types, workflow phases, and mapped approval states."""
    change_types = "\x1f".join(sorted(configured_change_request_types(metadata)))
    raw_mapping = metadata.get(WORKFLOW_PHASE_MAPPING_METADATA_KEY) if isinstance(metadata, dict) else None
    phase_statuses: list[str] = []
    if isinstance(raw_mapping, dict):
        for phase, statuses in raw_mapping.items():
            if not isinstance(phase, str) or phase not in WORKFLOW_PHASE_KEYS or not isinstance(statuses, list):
                phase_statuses.append("!invalid")
                continue
            for status in statuses:
                normalized = re.sub(r"[^a-z0-9]+", " ", status.casefold()).strip() if isinstance(status, str) else ""
                phase_statuses.append(f"{phase}:{normalized}" if normalized else "!invalid")
    elif raw_mapping is not None:
        phase_statuses.append("!invalid")
    workflow = "\x1f".join(sorted(phase_statuses))
    raw_approval = metadata.get(CHANGE_APPROVAL_STATE_MAPPING_METADATA_KEY) if isinstance(metadata, dict) else None
    approval_statuses: list[str] = []
    if isinstance(raw_approval, dict):
        for category, statuses in raw_approval.items():
            if not isinstance(category, str) or category not in CHANGE_APPROVAL_STATE_KEYS or not isinstance(statuses, list):
                approval_statuses.append("!invalid")
                continue
            for status in statuses:
                normalized = normalize_work_item_type(status)
                approval_statuses.append(f"{category}:{normalized}" if normalized else "!invalid")
    elif raw_approval is not None:
        approval_statuses.append("!invalid")
    approval = "\x1f".join(sorted(approval_statuses))
    canonical = f"change-requests:{change_types}\x1eworkflow:{workflow}\x1eapproval:{approval}"
    return hashlib.sha256(f"engos-change-request-classification-v2\x1f{canonical}".encode("utf-8")).hexdigest()


def defect_type_classification_fingerprint(metadata: Any = None) -> str:
    types = "\x1f".join(sorted(configured_defect_types(metadata)))
    labels = "\x1f".join(sorted(configured_defect_labels(metadata)))
    if not labels:
        # Preserve fingerprints for existing Jira/Azure DevOps snapshots.
        return hashlib.sha256(f"engos-defect-types-v1\x1f{types}".encode("utf-8")).hexdigest()
    canonical = f"types:{types}\x1elabels:{labels}"
    return hashlib.sha256(f"engos-defect-classification-v2\x1f{canonical}".encode("utf-8")).hexdigest()


def stored_defect_type_classification_fingerprint(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    key = "type_classification_fingerprint"
    if key not in payload:
        # Historical snapshots predate configurable aliases and used only Bug/Defect.
        return defect_type_classification_fingerprint()
    value = payload.get(key)
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        return None
    return value
