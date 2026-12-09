"""Manage explicit sprint QA criteria; no verdict is inferred from configuration."""
from hashlib import sha256
import json

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.database import get_db
from app.models import IntegrationConnection, IntegrationResource, SourceRecord, SprintQAPolicy
from app.project_card_metrics import _current_sprint_progress_inventory, _live_source_rows
from app.release_governance_api import _project_member
from app.schemas import Principal

router = APIRouter(prefix="/api")
MANAGERS = {"qa lead", "admin", "administrator", "super admin"}


class Criteria(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    max_blocked_items: StrictInt = Field(ge=0, le=100000)
    minimum_test_pass_percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    minimum_accepted_criteria_percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    max_open_security_findings: StrictInt = Field(ge=0, le=100000)
    require_uat_signoff: StrictBool
    require_compliance_evidence: StrictBool


class PolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: StrictInt = Field(ge=0)
    sprint_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    criteria: Criteria


def _candidates(db: Session, project):
    progress, reason, _ = _current_sprint_progress_inventory(db, project, _live_source_rows(db, project.id))
    if reason or progress is None:
        return [], reason or "Current sprint inventory is unavailable."
    candidates = []
    for scope in progress.get("sprint_scopes", []):
        if not scope.get("source_record_id"):
            continue
        identity = {key: scope[key] for key in ("source_record_id", "resource_id", "connection_id", "sprint_scope", "source", "name", "observed_at")}
        identity["items"] = sorted(({key: item[key] for key in ("id", "state", "blocked")} for item in scope["items"]), key=lambda item: item["id"])
        identity["done_mapping_available"] = scope["done_mapping_available"]
        identity["blocked_mapping_available"] = scope["blocked_mapping_available"]
        fingerprint = sha256(json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        candidates.append({"id": scope["source_record_id"], "provider": scope["source"], "name": scope["name"],
                           "observed_at": scope["observed_at"], "fingerprint": fingerprint})
    return candidates, None


def _policy_view(policy: SprintQAPolicy, candidate_ids: set[str]) -> dict:
    return {"sprint_record_id": policy.sprint_record_id, "criteria": policy.criteria, "version": policy.version,
            "updated_at": policy.updated_at.isoformat(), "current": policy.sprint_record_id in candidate_ids,
            "evaluation_available": False}


@router.get("/projects/{project_id}/sprint-qa-policies")
def list_sprint_qa_policies(project_id: str, response: Response,
                            principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    _, project, membership = _project_member(db, principal, project_id)
    candidates, reason = _candidates(db, project)
    policies = db.scalars(select(SprintQAPolicy).where(SprintQAPolicy.project_id == project.id,
        SprintQAPolicy.workspace_id == project.workspace_id).order_by(SprintQAPolicy.updated_at.desc()).limit(101)).all()
    response.headers["Cache-Control"] = "no-store"
    return {"project_id": project.id, "can_manage": str(membership.role or "").strip().casefold() in MANAGERS,
            "sprints": candidates[:100], "sprints_truncated": len(candidates) > 100, "sprint_reason": reason,
            "policies": [_policy_view(policy, {row["id"] for row in candidates}) for policy in policies[:100]],
            "policies_truncated": len(policies) > 100,
            "evaluation_available": False}


@router.put("/projects/{project_id}/sprint-qa-policies/{sprint_record_id}")
def save_sprint_qa_policy(project_id: str, sprint_record_id: str, payload: PolicyInput,
                          principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or "").strip().casefold() not in MANAGERS:
        raise HTTPException(403, "A QA Lead or workspace Admin is required to configure sprint QA criteria.")
    source = db.scalar(select(SourceRecord).where(SourceRecord.id == sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
        SourceRecord.object_type == "sprint_progress_snapshot"))
    if source is None:
        raise HTTPException(404, "Sprint not found in this project.")
    connection = db.scalar(select(IntegrationConnection).where(IntegrationConnection.id == source.connection_id,
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id).with_for_update())
    if connection is None:
        raise HTTPException(409, "The sprint connection is unavailable; refresh the evidence.")
    resource = db.scalar(select(IntegrationResource).where(IntegrationResource.id == source.resource_id,
        IntegrationResource.connection_id == connection.id).with_for_update())
    if resource is None or not resource.selected:
        raise HTTPException(409, "The sprint resource is no longer selected; refresh the evidence.")
    db.expire_all()
    candidates, reason = _candidates(db, project)
    candidate = next((row for row in candidates if row["id"] == sprint_record_id), None)
    if candidate is None or candidate["fingerprint"] != payload.sprint_fingerprint:
        raise HTTPException(409, reason or "The selected sprint evidence changed; refresh before saving.")
    policy = db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.project_id == project.id,
        SprintQAPolicy.workspace_id == project.workspace_id, SprintQAPolicy.sprint_record_id == sprint_record_id).with_for_update())
    if (policy.version if policy else 0) != payload.expected_version:
        raise HTTPException(409, "The sprint QA policy changed; refresh before saving.")
    if policy is None:
        policy = SprintQAPolicy(workspace_id=project.workspace_id, project_id=project.id,
            sprint_record_id=sprint_record_id, criteria=payload.criteria.model_dump(), version=1, updated_by=user.id)
        db.add(policy)
    else:
        policy.criteria = payload.criteria.model_dump()
        policy.version += 1
        policy.updated_by = user.id
    try:
        db.flush()
        record_audit(db, user, "sprint_qa.policy_updated", "sprint_qa_policy", policy.id,
                     {"project_id": project.id, "version": policy.version})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "The sprint QA policy changed; refresh before saving.") from None
    db.refresh(policy)
    return _policy_view(policy, {sprint_record_id})
