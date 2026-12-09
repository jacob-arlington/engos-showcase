"""Safe framework-aware generation helpers for persisted automation drafts."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.automation_frameworks import normalize_test_framework_settings
from app.models import GeneratedAutomationArtifactAssignment, GeneratedAutomationArtifactReview


AUTOMATION_ARTIFACT_GENERATION_VERSION = "ri-automation-v1"
_FRAMEWORK_EXTENSIONS: dict[tuple[str, str], str] = {
    ("playwright", "javascript"): ".spec.js",
    ("playwright", "typescript"): ".spec.ts",
    ("playwright", "python"): "_test.py",
    ("playwright", "java"): "Test.java",
    ("playwright", "c#"): "Tests.cs",
    ("cypress", "javascript"): ".cy.js",
    ("cypress", "typescript"): ".cy.ts",
    ("jest", "javascript"): ".test.js",
    ("jest", "typescript"): ".test.ts",
    ("vitest", "javascript"): ".test.js",
    ("vitest", "typescript"): ".test.ts",
    ("pytest", "python"): "_test.py",
    ("junit", "java"): "Test.java",
    ("selenium", "javascript"): ".spec.js",
    ("selenium", "typescript"): ".spec.ts",
    ("selenium", "python"): "_test.py",
    ("selenium", "java"): "Test.java",
    ("selenium", "c#"): "Tests.cs",
    ("mocha", "javascript"): ".spec.js",
    ("mocha", "typescript"): ".spec.ts",
    ("k6", "javascript"): ".js",
    ("postman", "javascript"): ".js",
}


def configured_test_framework(configuration: dict[str, Any], framework: str, language: str) -> tuple[str, str]:
    """Require an exact, onboarding-saved framework/language pair."""
    if not isinstance(configuration, dict):
        raise ValueError("Configure a test framework in project onboarding before generating automation.")
    try:
        settings = normalize_test_framework_settings(
            {
                "testFrameworks": configuration.get("testFrameworks", []),
                "testFrameworkLanguages": configuration.get("testFrameworkLanguages", {}),
            }
        )
    except ValueError as exc:
        raise ValueError("Project test-framework settings are missing or invalid; update onboarding first.") from exc

    selected_framework = next(
        (item for item in settings["testFrameworks"] if item.casefold() == str(framework or "").strip().casefold()),
        None,
    )
    if selected_framework is None or selected_framework == "None":
        raise ValueError("Select a test framework already configured for this project in onboarding.")
    selected_language = settings["testFrameworkLanguages"].get(selected_framework)
    if not selected_language or selected_language.casefold() != str(language or "").strip().casefold():
        raise ValueError("Choose the language explicitly configured for this framework in project onboarding.")
    if (selected_framework.casefold(), selected_language.casefold()) not in _FRAMEWORK_EXTENSIONS:
        raise ValueError("Automation generation is not supported for this framework/language pair yet.")
    return selected_framework, selected_language


def automation_artifact_fingerprint(case_fingerprint: str, framework: str, language: str) -> str:
    payload = json.dumps(
        {
            "case_fingerprint": case_fingerprint,
            "framework": framework.strip(),
            "language": language.strip(),
            "generation_version": AUTOMATION_ARTIFACT_GENERATION_VERSION,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def automation_artifact_review_fingerprint(artifact: Any) -> str:
    payload = json.dumps(
        {
            "artifact_id": str(artifact.id),
            "source_fingerprint": str(artifact.source_fingerprint),
            "framework": str(artifact.framework),
            "language": str(artifact.language),
            "file_name": str(artifact.file_name),
            "source_sha256": hashlib.sha256(str(artifact.source_code or "").encode("utf-8")).hexdigest(),
            "generation_version": str(artifact.generation_version),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def latest_automation_artifact_reviews(
    db: Session,
    artifact_ids: set[str],
) -> dict[str, GeneratedAutomationArtifactReview]:
    if not artifact_ids:
        return {}
    ranked = (
        select(
            GeneratedAutomationArtifactReview.id.label("review_id"),
            func.row_number().over(
                partition_by=GeneratedAutomationArtifactReview.automation_artifact_id,
                order_by=(
                    GeneratedAutomationArtifactReview.created_at.desc(),
                    GeneratedAutomationArtifactReview.id.desc(),
                ),
            ).label("review_rank"),
        )
        .where(GeneratedAutomationArtifactReview.automation_artifact_id.in_(artifact_ids))
        .subquery()
    )
    records = db.scalars(
        select(GeneratedAutomationArtifactReview)
        .join(ranked, GeneratedAutomationArtifactReview.id == ranked.c.review_id)
        .where(ranked.c.review_rank == 1)
    ).all()
    return {str(review.automation_artifact_id): review for review in records}


def latest_automation_artifact_assignments(
    db: Session,
    artifact_ids: set[str],
) -> dict[str, GeneratedAutomationArtifactAssignment]:
    if not artifact_ids:
        return {}
    ranked = (
        select(
            GeneratedAutomationArtifactAssignment.id.label("assignment_id"),
            func.row_number().over(
                partition_by=GeneratedAutomationArtifactAssignment.automation_artifact_id,
                order_by=(
                    GeneratedAutomationArtifactAssignment.created_at.desc(),
                    GeneratedAutomationArtifactAssignment.id.desc(),
                ),
            ).label("assignment_rank"),
        )
        .where(GeneratedAutomationArtifactAssignment.automation_artifact_id.in_(artifact_ids))
        .subquery()
    )
    records = db.scalars(
        select(GeneratedAutomationArtifactAssignment)
        .join(ranked, GeneratedAutomationArtifactAssignment.id == ranked.c.assignment_id)
        .where(ranked.c.assignment_rank == 1)
    ).all()
    return {str(item.automation_artifact_id): item for item in records}


def automation_artifact_assignment_view(
    assignment: GeneratedAutomationArtifactAssignment | None,
    *,
    current_fingerprint: str | None,
) -> dict[str, Any] | None:
    if assignment is None:
        return None
    is_current = bool(current_fingerprint and assignment.assignment_fingerprint == current_fingerprint)
    is_assigned = assignment.action == "assigned"
    return {
        "id": assignment.id,
        "action": assignment.action if is_current else "stale",
        "assigned_to_user_id": assignment.assigned_to_user_id if is_current and is_assigned else None,
        "assigned_to_name": assignment.assigned_to_name if is_assigned else "",
        "assigned_by_name": assignment.assigned_by_name,
        "assigned_at": assignment.created_at.isoformat() if assignment.created_at else None,
        "is_current": is_current,
    }


def automation_artifact_review_view(
    review: GeneratedAutomationArtifactReview | None,
    *,
    current_fingerprint: str | None,
) -> dict[str, Any] | None:
    if review is None:
        return None
    is_current = bool(current_fingerprint and review.review_fingerprint == current_fingerprint)
    return {
        "id": review.id,
        "decision": review.decision,
        "comment": review.comment or "",
        "reviewer_name": review.reviewer_name,
        "reviewed_at": review.created_at.isoformat() if review.created_at else None,
        "is_current": is_current,
        "stale": not is_current,
    }


def clean_automation_generation_result(
    result: dict[str, Any],
    *,
    framework: str,
    language: str,
) -> dict[str, Any]:
    """Bound model output and force context gaps to remain visible instead of guessed."""
    if not isinstance(result, dict):
        result = {}
    suffix = _FRAMEWORK_EXTENSIONS.get((framework.casefold(), language.casefold()))
    if suffix is None:
        raise ValueError("Automation generation is not supported for this framework/language pair.")

    raw_filename = result.get("filename")
    filename = str(raw_filename or "test_automation").replace("\\", "/").rsplit("/", 1)[-1]
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-_")[:90] or "test-automation"
    safe_filename = f"{stem}{suffix}"

    source_code = result.get("code")
    source_code = source_code.strip() if isinstance(source_code, str) else ""
    if len(source_code) > 100_000:
        raise ValueError("Generated automation exceeded the 100 KB source limit.")

    raw_missing = result.get("missing_context", [])
    missing_context = []
    if isinstance(raw_missing, list):
        for item in raw_missing[:20]:
            if isinstance(item, str) and item.strip():
                cleaned = " ".join(item.split())[:500]
                if cleaned not in missing_context:
                    missing_context.append(cleaned)
    if not source_code and not missing_context:
        missing_context.append("The model returned no automation source code.")

    return {
        "file_name": safe_filename,
        "source_code": source_code,
        "missing_context": missing_context,
        "status": "draft" if source_code and not missing_context else "needs_context",
        "execution_status": "Not executed — generation creates a reviewable draft only.",
    }
