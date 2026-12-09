"""Validated release-gate policies and evidence snapshots backed by live card metrics."""

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditEvent, IntegrationConnection, IntegrationResource, Project, User
from app.project_card_metrics import KPI_SOURCE_OPTIONS, live_card_metrics


MAX_RELEASE_GATE_POLICIES = 12
MAX_RELEASE_DEPLOYMENT_RESOURCES = 100
MAX_RELEASE_DEPLOYMENT_OPTION_VALUES = 200
RELEASE_GATE_FAMILIES = {"quality", "team", "promotion", "security"}
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalize_release_gate_policies(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValueError("Release gate policies must be a list.")
    if len(raw) > MAX_RELEASE_GATE_POLICIES:
        raise ValueError(f"A project can configure at most {MAX_RELEASE_GATE_POLICIES} release gates.")

    cleaned: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Each release gate must be an object.")
        raw_name = item.get("name")
        name = " ".join(_CONTROL_CHARACTERS.sub(" ", raw_name).split())[:80] if isinstance(raw_name, str) else ""
        if not name:
            raise ValueError("Release gate names must contain visible text.")
        if name.casefold() in seen_names:
            raise ValueError("Release gate names must be unique within the project.")
        seen_names.add(name.casefold())

        source = item.get("source")
        option = KPI_SOURCE_OPTIONS.get(source) if isinstance(source, str) else None
        if option is None:
            raise ValueError("The selected release-gate evidence source is not supported.")

        family = item.get("family", "quality")
        if not isinstance(family, str) or family not in RELEASE_GATE_FAMILIES:
            raise ValueError("The selected release-gate family is not supported.")
        if (family == "security") != (source == "security_findings"):
            raise ValueError("Security-family gates must use open security findings; other gate families cannot use that source.")

        operator = item.get("operator")
        if operator not in {"at_least", "at_most"}:
            raise ValueError("Release gate rules must be at_least or at_most.")
        raw_threshold = item.get("threshold")
        if isinstance(raw_threshold, bool) or not isinstance(raw_threshold, (int, float)):
            raise ValueError("Release gate thresholds must be numeric.")
        threshold = float(raw_threshold)
        if not math.isfinite(threshold) or threshold < 0 or threshold > 1_000_000:
            raise ValueError("Release gate thresholds must be finite and non-negative.")
        if option["unit"] == "percent" and threshold > 100:
            raise ValueError("Percentage release-gate thresholds must be between 0 and 100.")
        if option["unit"] == "count" and not threshold.is_integer():
            raise ValueError("Count-based release-gate thresholds must be whole numbers.")

        cleaned.append({
            "name": name,
            "family": family,
            "source": source,
            "operator": operator,
            "threshold": int(threshold) if option["unit"] == "count" else threshold,
        })
    return cleaned


def release_gate_policy_fingerprint(policies: list[dict[str, Any]]) -> str:
    canonical = json.dumps(policies, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _safe_evidence_text(value: Any, limit: int = 300) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(_CONTROL_CHARACTERS.sub(" ", value).split())[:limit]


def _selected_release_deployment_attempts(
    db: Session,
    project: Project,
) -> tuple[list[Any], str | None, int]:
    """Read only current complete deployment windows for selected project resources."""
    selected_count = db.scalar(
        select(func.count(IntegrationResource.id))
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(
            IntegrationConnection.project_id == project.id,
            IntegrationConnection.status == "connected",
            IntegrationConnection.provider.in_(("github", "gitlab_ci")),
            IntegrationResource.selected.is_(True),
            IntegrationResource.resource_type.in_(("repository", "gitlab_project")),
        )
    ) or 0
    if selected_count > MAX_RELEASE_DEPLOYMENT_RESOURCES:
        return [], "The selected deployment-source count exceeds the release-evidence safety limit; narrow the selected resources.", int(selected_count)
    if not selected_count:
        return [], None, 0

    # Reuse the same complete-inventory validation used by deployment cards. This
    # keeps release-bound evidence aligned with the project's selected-resource
    # and latest-sync rules instead of reinterpreting raw provider records here.
    from app.project_card_metrics import (
        _current_provider_deployment_attempt_inventory,
        _live_source_rows,
    )

    source_rows = _live_source_rows(db, str(project.id))
    attempts: list[Any] = []
    for provider in ("github", "gitlab_ci"):
        provider_attempts, error, _resource_count = _current_provider_deployment_attempt_inventory(
            db,
            project,
            source_rows,
            provider=provider,
            require_outcomes=True,
        )
        if error:
            return [], error, int(selected_count)
        attempts.extend(provider_attempts)
    return attempts, None, int(selected_count)


def release_deployment_input_options(db: Session, project: Project) -> dict[str, Any]:
    """Return bounded suggestions from current selected deployment inventories."""
    attempts, error, resource_count = _selected_release_deployment_attempts(db, project)
    if error:
        return {
            "status": "unavailable",
            "reason": _safe_evidence_text(error),
            "release_references": [],
            "target_environments": [],
            "rollback_operations": [],
        }
    if resource_count == 0:
        return {
            "status": "not_configured",
            "reason": "Select a GitHub repository or GitLab project with deployment read access to use provider deployment evidence.",
            "release_references": [],
            "target_environments": [],
            "rollback_operations": [],
        }

    references: set[str] = set()
    environments: set[str] = set()
    rollback_operations: set[tuple[str, str, str]] = set()
    for record in attempts:
        payload = record.payload if isinstance(record.payload, dict) else {}
        provider = payload.get("source")
        operation_kind = payload.get("operation_kind")
        operation_name = payload.get("operation_name")
        if (
            provider in {"github", "gitlab"}
            and operation_kind == ("task" if provider == "github" else "job")
            and isinstance(operation_name, str)
            and operation_name.strip()
            and len(operation_name) <= 255
            and not _CONTROL_CHARACTERS.search(operation_name)
        ):
            rollback_operations.add((provider, operation_kind, operation_name.strip()))
        environment = payload.get("environment_name")
        if isinstance(environment, str) and environment.strip() and len(environment.strip()) <= 120:
            if not _CONTROL_CHARACTERS.search(environment):
                environments.add(environment.strip())
        for field in ("ref", "revision"):
            reference = payload.get(field)
            if isinstance(reference, str) and reference.strip() and len(reference.strip()) <= 180:
                if not _CONTROL_CHARACTERS.search(reference):
                    references.add(reference.strip())
    return {
        "status": "current",
        "reason": None,
        "release_references": sorted(references, key=str.casefold)[:MAX_RELEASE_DEPLOYMENT_OPTION_VALUES],
        "target_environments": sorted(environments, key=str.casefold)[:MAX_RELEASE_DEPLOYMENT_OPTION_VALUES],
        "rollback_operations": [
            {"provider": provider, "operation_kind": kind, "operation_name": operation}
            for provider, kind, operation in sorted(
                rollback_operations,
                key=lambda item: (item[0], item[2].casefold(), item[2]),
            )[:MAX_RELEASE_DEPLOYMENT_OPTION_VALUES]
        ],
    }


def evaluate_release_deployment_outcome(
    db: Session,
    project: Project,
    release_reference: str,
    target_environment: str | None,
) -> dict[str, Any]:
    """Summarize exact provider ref/revision and environment matches, not promotion readiness."""
    reference = release_reference.strip()
    environment = target_environment.strip() if isinstance(target_environment, str) else ""
    status = "needs_data"
    reason: str | None = None
    selected_resource_count = 0
    latest_by_resource: dict[tuple[str, str], tuple[datetime, Any, dict[str, Any]]] = {}
    if not reference:
        reason = "Enter an exact provider release ref or commit SHA to bind deployment outcomes."
    elif not environment:
        reason = "Choose or enter the exact target environment to bind deployment outcomes."
    else:
        records, inventory_error, selected_resource_count = _selected_release_deployment_attempts(db, project)
        if inventory_error:
            reason = _safe_evidence_text(inventory_error)
        elif selected_resource_count == 0:
            reason = "No selected GitHub or GitLab deployment source is configured for this project."
        else:
            resource_ids = {str(record.resource_id) for record in records if record.resource_id}
            resource_names = dict(db.execute(
                select(IntegrationResource.id, IntegrationResource.name)
                .where(IntegrationResource.id.in_(resource_ids))
            ).all()) if resource_ids else {}
            for record in records:
                payload = record.payload if isinstance(record.payload, dict) else {}
                values: dict[str, str | None] = {}
                for field in ("environment_name", "ref", "revision"):
                    value = payload.get(field)
                    if value is not None and (
                        not isinstance(value, str)
                        or len(value) > 255
                        or _CONTROL_CHARACTERS.search(value)
                    ):
                        reason = "A current selected deployment record has malformed release or environment identity data; resync before evaluating."
                        break
                    values[field] = value.strip() if isinstance(value, str) else None
                if reason:
                    break
                if (values["environment_name"] or "") != environment:
                    continue
                if reference not in {values["ref"], values["revision"]}:
                    continue
                deployed_at_raw = payload.get("deployed_at")
                try:
                    deployed_at = datetime.fromisoformat(str(deployed_at_raw).replace("Z", "+00:00"))
                    if deployed_at.tzinfo is None or deployed_at.utcoffset() is None:
                        raise ValueError
                    deployed_at = deployed_at.astimezone(timezone.utc)
                except (TypeError, ValueError):
                    reason = "A matching deployment record has no valid timezone-aware completion time; resync before evaluating."
                    break
                provider = str(payload.get("source") or "")
                normalized_status = str(payload.get("status") or "").strip().casefold()
                attempt = {
                    "provider": provider,
                    "resource_name": str(resource_names.get(record.resource_id) or "Selected deployment resource")[:255],
                    "resource_fingerprint": hashlib.sha256(str(record.resource_id or "").encode("utf-8")).hexdigest(),
                    "environment_name": values["environment_name"],
                    "ref": values["ref"],
                    "revision": values["revision"],
                    "status": normalized_status,
                    "deployed_at": deployed_at.isoformat(),
                }
                key = (provider, str(record.resource_id or ""))
                current = latest_by_resource.get(key)
                sort_key = (deployed_at, str(record.id))
                if current is None or sort_key > (current[0], str(current[1].id)):
                    latest_by_resource[key] = (deployed_at, record, attempt)
            if reason is None:
                matched_attempts = [item[2] for item in latest_by_resource.values()]
                matched_attempts.sort(key=lambda item: (item["provider"], item["resource_name"].casefold()))
                if not matched_attempts:
                    status = "not_observed"
                    reason = "No deployment in the current complete selected inventories matches this exact ref or commit SHA and environment."
                else:
                    statuses = [item["status"] for item in matched_attempts]
                    if any(item == "failed" for item in statuses):
                        status = "failed"
                    elif any(item == "running" for item in statuses):
                        status = "in_progress"
                    elif all(item == "success" for item in statuses):
                        status = "passed"
                    else:
                        status = "needs_data"
                        reason = "At least one matching deployment has no recognized successful or failed terminal outcome."
        if reason and selected_resource_count:
            latest_by_resource.clear()
    snapshot: dict[str, Any] = {
        "release_reference": reference,
        "target_environment": environment or None,
        "status": status,
        "attempt_count": len(latest_by_resource),
        "selected_resource_count": selected_resource_count,
        "attempts": [item[2] for item in sorted(
            latest_by_resource.values(),
            key=lambda item: (item[2]["provider"], item[2]["resource_name"].casefold()),
        )],
        "reason": reason,
    }
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    snapshot["source_fingerprint"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return snapshot


def latest_release_gate_evaluations(db: Session, project_id: str, *, limit: int = 20) -> list[AuditEvent]:
    return list(db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.entity_type == "release_gate_evaluation",
            AuditEvent.entity_id == project_id,
            AuditEvent.action == "release.gates.evaluated",
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(max(1, min(limit, 100)))
    ).all())


def release_gate_evaluation_view(event: AuditEvent) -> dict[str, Any]:
    details = event.details if isinstance(event.details, dict) else {}
    raw_deployment_outcome = details.get("deployment_outcome")
    deployment_outcome: dict[str, Any] | None = None
    if isinstance(raw_deployment_outcome, dict):
        valid_statuses = {"passed", "failed", "in_progress", "not_observed", "needs_data"}
        raw_attempts = raw_deployment_outcome.get("attempts")
        attempts = []
        if isinstance(raw_attempts, list):
            for item in raw_attempts[:MAX_RELEASE_DEPLOYMENT_RESOURCES]:
                if not isinstance(item, dict) or item.get("provider") not in {"github", "gitlab"}:
                    continue
                attempts.append({
                    key: item.get(key)
                    for key in ("provider", "resource_name", "environment_name", "ref", "revision", "status", "deployed_at")
                    if isinstance(item.get(key), str)
                })
        deployment_outcome = {
            "release_reference": raw_deployment_outcome.get("release_reference") if isinstance(raw_deployment_outcome.get("release_reference"), str) else "",
            "target_environment": raw_deployment_outcome.get("target_environment") if isinstance(raw_deployment_outcome.get("target_environment"), str) else None,
            "status": raw_deployment_outcome.get("status") if raw_deployment_outcome.get("status") in valid_statuses else "needs_data",
            "attempt_count": raw_deployment_outcome.get("attempt_count") if type(raw_deployment_outcome.get("attempt_count")) is int else 0,
            "selected_resource_count": raw_deployment_outcome.get("selected_resource_count") if type(raw_deployment_outcome.get("selected_resource_count")) is int else 0,
            "attempts": attempts,
            "reason": _safe_evidence_text(raw_deployment_outcome.get("reason")) or None,
        }
    return {
        "id": event.id,
        "release_reference": details.get("release_reference", ""),
        "target_environment": details.get("target_environment") if isinstance(details.get("target_environment"), str) else None,
        "status": details.get("status", "needs_data"),
        "effective_status": details.get('effective_status',details.get('status','needs_data')),
        "waived_gate_count": details.get('waived_gate_count',0),
        "evaluated_at": event.created_at.isoformat() if event.created_at else details.get("evaluated_at"),
        "deployment_outcome": deployment_outcome,
        "gates": [
            {
                key: gate.get(key)
                for key in ("name", "family", "source", "source_label", "unit", "operator", "threshold", "value", "status", "effective_status", "override_id", "override_expires_at")
                if key in gate
            }
            for gate in details.get("gates", [])
            if isinstance(gate, dict)
        ],
    }


def measure_release_gate_policies(
    db: Session,
    project: Project,
    user: User,
    policies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    titles_by_source = {
        source: KPI_SOURCE_OPTIONS[source]["card_title"]
        for source in dict.fromkeys(policy["source"] for policy in policies)
    }
    measured = live_card_metrics(
        db,
        project,
        list(titles_by_source.values()),
        principal_email=user.email,
        principal_user_id=user.id,
    )
    metric_by_source = {
        source: metric
        for source, metric in zip(titles_by_source, measured)
    }

    gates: list[dict[str, Any]] = []
    for policy in policies:
        option = KPI_SOURCE_OPTIONS[policy["source"]]
        result = metric_by_source.get(policy["source"], {})
        numeric_value = _release_gate_metric_value(policy["source"], result, option["unit"])
        status = "needs_data"
        if numeric_value is not None:
            if option["unit"] == "count" and not numeric_value.is_integer():
                numeric_value = None
            else:
                threshold = float(policy["threshold"])
                passes = numeric_value >= threshold if policy["operator"] == "at_least" else numeric_value <= threshold
                status = "passed" if passes else "failed"

        value: int | float | None = numeric_value
        if value is not None and option["unit"] == "count":
            value = int(value)
        gates.append({
            **policy,
            "source_label": option["label"],
            "source_title": option["card_title"],
            "unit": option["unit"],
            "value": value,
            "status": status,
            "source_fingerprint": _metric_evidence_fingerprint(result),
        })

    return gates


def evaluate_release_gate_policies(db, project, user, policies, release_reference, target_environment=None):
    gates = measure_release_gate_policies(db, project, user, policies)
    if any(gate["status"] == "failed" for gate in gates):
        overall_status = "failed"
    elif any(gate["status"] == "needs_data" for gate in gates):
        overall_status = "needs_data"
    else:
        overall_status = "passed"

    from app.gate_overrides import apply_gate_overrides
    gates, override_fingerprint = apply_gate_overrides(db, project, user, gates, release_reference, target_environment)
    effective = [gate['effective_status'] for gate in gates]
    effective_status = 'failed' if 'failed' in effective else 'needs_data' if 'needs_data' in effective else 'waived' if 'waived' in effective else 'passed'
    deployment_outcome = evaluate_release_deployment_outcome(
        db,
        project,
        release_reference,
        target_environment,
    )
    return {
        "release_reference": release_reference,
        "target_environment": target_environment,
        "deployment_outcome": deployment_outcome,
        "status": overall_status,
        "effective_status": effective_status,
        "waived_gate_count": sum(gate['effective_status']=='waived' for gate in gates),
        "override_fingerprint": override_fingerprint,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "policy_fingerprint": release_gate_policy_fingerprint(policies),
        "gates": gates,
    }


def is_release_gate_evaluation_current(
    db: Session,
    project: Project,
    user: User | None,
    event: AuditEvent,
) -> tuple[bool, dict[str, Any] | None]:
    configuration = project.configuration if isinstance(project.configuration, dict) else {}
    try:
        policies = normalize_release_gate_policies(configuration.get("release_gate_policies", []))
    except ValueError:
        return False, None
    details = event.details if isinstance(event.details, dict) else {}
    if not policies or details.get("policy_fingerprint") != release_gate_policy_fingerprint(policies):
        return False, None
    stored_deployment_outcome = details.get("deployment_outcome")
    if not isinstance(stored_deployment_outcome, dict) or not isinstance(stored_deployment_outcome.get("source_fingerprint"), str):
        return False, None
    if user is None:
        return False, None

    current = evaluate_release_gate_policies(
        db,
        project,
        user,
        policies,
        str(details.get("release_reference") or ""),
        str(details.get("target_environment")) if isinstance(details.get("target_environment"), str) else None,
    )
    if (details.get('override_fingerprint') is not None and details['override_fingerprint'] != current['override_fingerprint']) or (
        details.get('override_fingerprint') is None and current['waived_gate_count']):
        return False, current
    current_deployment_outcome = current.get("deployment_outcome")
    if (
        not isinstance(current_deployment_outcome, dict)
        or stored_deployment_outcome.get("source_fingerprint") != current_deployment_outcome.get("source_fingerprint")
    ):
        return False, current
    previous_gates = details.get("gates")
    if not isinstance(previous_gates, list) or len(previous_gates) != len(current["gates"]):
        return False, current
    for previous, measured in zip(previous_gates, current["gates"]):
        if not isinstance(previous, dict) or previous.get("source_fingerprint") != measured["source_fingerprint"]:
            return False, current
    return True, current


def _numeric_metric_value(value: Any, unit: str) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        normalized = value.strip() if isinstance(value, str) else value
        if isinstance(normalized, str) and unit == "percent" and normalized.endswith("%"):
            normalized = normalized[:-1].strip()
        number = float(normalized)
    except (ValueError, TypeError):
        return None
    return number if math.isfinite(number) else None


def _release_gate_metric_value(source: str, result: Any, unit: str) -> float | None:
    if source == "pipeline_success_rate":
        passing = _metric_detail_count(result, "Passing runs")
        failed = _metric_detail_count(result, "Failed runs")
        in_progress = _metric_detail_count(result, "In-progress runs")
        if passing is None or failed is None or in_progress is None or in_progress != 0:
            return None
        # Non-verdict outcomes must not silently become a passing release gate.
        if any(_metric_detail_count(result, label) != 0 for label in (
            "Cancelled runs", "Skipped runs", "Neutral runs", "Stale runs",
        )):
            return None
        completed = passing + failed
        return passing * 100 / completed if completed > 0 else None

    metric = result.get("metric") if isinstance(result, dict) else None
    raw_value = metric.get("value") if isinstance(metric, dict) else None
    return _numeric_metric_value(raw_value, unit)


def _metric_detail_count(result: Any, label: str) -> int | None:
    details = result.get("details") if isinstance(result, dict) else None
    if not isinstance(details, list):
        return None
    matches = [
        item.get("value")
        for item in details
        if isinstance(item, dict) and item.get("label") == label
    ]
    if len(matches) != 1:
        return None
    value = matches[0]
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
        return int(value.strip())
    return None


def _metric_evidence_fingerprint(result: Any) -> str:
    if not isinstance(result, dict):
        payload: Any = {"status": "unavailable"}
    else:
        provenance = result.get("provenance")
        stable_provenance = {
            key: value
            for key, value in provenance.items()
            if key != "calculated_at"
        } if isinstance(provenance, dict) else provenance
        payload = {
            "metric": result.get("metric"),
            "status_line": result.get("status_line"),
            "details": result.get("details"),
            "items": result.get("items"),
            "provenance": stable_provenance,
        }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
