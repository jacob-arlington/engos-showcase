"""Validation and source-presence checks for user-defined compliance mappings.

These checks report only whether mapped evidence was observed. They do not
assess control effectiveness or determine regulatory compliance.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable


COMPLIANCE_EVIDENCE_SOURCES: dict[str, dict[str, str]] = {
    "github_code_scanning": {
        "label": "GitHub Code Scanning",
        "record_type": "github_code_scanning_alert_sync",
        "provider_source": "github_code_scanning",
        "complete_key": "alert_inventory_complete",
    },
    "github_dependabot": {
        "label": "GitHub Dependabot",
        "record_type": "github_dependabot_alert_sync",
        "provider_source": "github_dependabot",
        "complete_key": "alert_inventory_complete",
    },
    "github_branch_protection": {
        "label": "GitHub branch inventory",
        "record_type": "repository_branch_sync",
        "provider_source": "github",
        "complete_key": "branch_inventory_complete",
    },
    "github_release_attestation": {
        "label": "GitHub release attestations",
        "record_type": "github_release_attestation_sync",
        "provider_source": "github_attestation",
        "complete_key": "verification_inventory_complete",
    },
    "sarif_report": {"label": "Validated SARIF report"},
    "sbom": {"label": "Validated CycloneDX/SPDX or GitHub dependency graph"},
}


def _plain_text(value: Any, field: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Each compliance mapping must include a plain-text {field}.")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError(f"Compliance mapping {field} cannot contain control characters.")
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > maximum:
        raise ValueError(f"Compliance mapping {field} must contain 1 to {maximum} characters.")
    return cleaned


def clean_compliance_control_mappings(
    value: Any,
    configured_frameworks: Any,
) -> list[dict[str, str]]:
    """Validate onboarding-supplied control references and evidence-source keys."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError("Compliance control mappings must be a list of at most 100 entries.")

    framework_names: dict[str, str] = {}
    if isinstance(configured_frameworks, list):
        for framework in configured_frameworks:
            if isinstance(framework, str) and framework.strip() and framework.strip().casefold() != "none":
                cleaned = " ".join(framework.split())
                framework_names[cleaned.casefold()] = cleaned

    cleaned_mappings: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for mapping in value:
        if not isinstance(mapping, dict):
            raise ValueError("Each compliance control mapping must be an object.")
        framework = _plain_text(mapping.get("framework"), "framework", 80)
        configured_framework = framework_names.get(framework.casefold())
        if configured_framework is None:
            raise ValueError("Each control mapping must use a framework selected for this project.")
        control_id = _plain_text(mapping.get("controlId"), "control reference", 80)
        title = _plain_text(mapping.get("title"), "control name", 160)
        evidence_source = _plain_text(mapping.get("evidenceSource"), "evidence source", 64)
        if evidence_source not in COMPLIANCE_EVIDENCE_SOURCES:
            raise ValueError("A compliance mapping uses an unsupported evidence source.")
        key = (configured_framework.casefold(), control_id.casefold())
        if key in seen:
            raise ValueError("A framework control can be mapped only once per project.")
        seen.add(key)
        cleaned_mappings.append({
            "framework": configured_framework,
            "controlId": control_id,
            "title": title,
            "evidenceSource": evidence_source,
        })
    return cleaned_mappings


def _record_datetime(record: Any) -> datetime | None:
    for attribute in ("source_updated_at", "source_created_at", "created_at", "ingested_at"):
        value = getattr(record, attribute, None)
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                value = None
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)
    return None


def _timestamp_value(record: Any) -> float:
    timestamp = _record_datetime(record)
    return timestamp.timestamp() if timestamp is not None else float("-inf")


def _latest_by_resource(records: Iterable[Any], record_type: str, provider_source: str) -> list[Any]:
    latest: dict[str, Any] = {}
    for record in records:
        if getattr(record, "object_type", None) != record_type:
            continue
        payload = getattr(record, "payload", None)
        if not isinstance(payload, dict) or str(payload.get("source") or "").casefold() != provider_source:
            continue
        resource_key = str(getattr(record, "resource_id", None) or getattr(record, "external_id", "unknown"))
        previous = latest.get(resource_key)
        if previous is None or _timestamp_value(record) >= _timestamp_value(previous):
            latest[resource_key] = record
    return list(latest.values())


def _format_observed(record: Any) -> str:
    timestamp = _record_datetime(record)
    return timestamp.isoformat(timespec="seconds") if timestamp is not None else "timestamp unavailable"


def compliance_source_evidence(
    source_key: str,
    source_records: Iterable[Any],
    evidence_artifacts: Iterable[Any],
) -> dict[str, Any]:
    """Summarize whether a mapped source has a valid persisted evidence record."""
    definition = COMPLIANCE_EVIDENCE_SOURCES.get(source_key)
    if definition is None:
        return {"available": False, "source_count": 0, "observed_at": None}

    records = list(source_records)
    artifacts = list(evidence_artifacts)
    if source_key in {"github_code_scanning", "github_dependabot", "github_branch_protection", "github_release_attestation"}:
        markers = _latest_by_resource(
            records,
            definition["record_type"],
            definition["provider_source"],
        )
        valid_markers: list[Any] = []
        for marker in markers:
            payload = marker.payload if isinstance(getattr(marker, "payload", None), dict) else {}
            if str(payload.get("status") or "").casefold() != "completed":
                continue
            if payload.get(definition["complete_key"]) is not True:
                continue
            if source_key == "github_branch_protection":
                branch_ids = payload.get("branch_ids")
                if (
                    type(payload.get("branches_seen")) is not int
                    or payload["branches_seen"] <= 0
                    or not isinstance(branch_ids, list)
                    or len(branch_ids) != payload["branches_seen"]
                    or not all(isinstance(item, str) and item for item in branch_ids)
                ):
                    continue
            if source_key == "github_release_attestation":
                verified_ids = payload.get("verified_release_ids")
                if not isinstance(verified_ids, list) or not any(isinstance(item, str) and item for item in verified_ids):
                    continue
            valid_markers.append(marker)
        if not valid_markers:
            return {"available": False, "source_count": 0, "observed_at": None}
        latest = max(valid_markers, key=_timestamp_value)
        return {
            "available": True,
            "source_count": len(valid_markers),
            "observed_at": _format_observed(latest),
        }

    if source_key == "sbom":
        valid_graphs = [
            record for record in records
            if getattr(record, "object_type", None) == "github_dependency_graph"
            and isinstance(getattr(record, "payload", None), dict)
            and record.payload.get("source") == "github"
            and record.payload.get("status") == "completed"
            and type(record.payload.get("component_count")) is int
            and record.payload["component_count"] >= 0
        ]
        valid_artifacts = [
            artifact for artifact in artifacts
            if getattr(artifact, "kind", None) == "sbom_component"
            and getattr(artifact, "artifact_format", None) in {"cyclonedx", "spdx"}
            and isinstance(getattr(artifact, "summary_json", None), dict)
            and type(artifact.summary_json.get("component_count")) is int
            and artifact.summary_json["component_count"] >= 0
        ]
    else:
        valid_graphs = []
        valid_artifacts = [
            artifact for artifact in artifacts
            if getattr(artifact, "kind", None) == "security_scan"
            and getattr(artifact, "artifact_format", None) == "sarif"
            and isinstance(getattr(artifact, "summary_json", None), dict)
            and type(artifact.summary_json.get("findings_total")) is int
            and artifact.summary_json["findings_total"] >= 0
        ]

    evidence_records = [*valid_graphs, *valid_artifacts]
    if not evidence_records:
        return {"available": False, "source_count": 0, "observed_at": None}
    latest = max(evidence_records, key=_timestamp_value)
    return {
        "available": True,
        "source_count": len(evidence_records),
        "observed_at": _format_observed(latest),
    }
