"""Explicit sprint QA evidence associations; associations are not evaluations."""
from hashlib import sha256
from datetime import datetime, timezone
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.database import get_db
from app.models import (EvidenceArtifact, IntegrationConnection, IntegrationResource, Project, Requirement,
                        SourceRecord, SprintQAComplianceDeclaration, SprintQAEvidenceLink, SprintQAPolicy, SprintQASecurityDeclaration, SprintQATestSetDeclaration, UATSession)
from app.release_governance_api import _project_member
from app.schemas import Principal
from app.sprint_qa_api import MANAGERS, _candidates
from app.sprint_qa_checks import blocked_observation, current_provider_security_observations, current_provider_test_observations, sprint_uat_observation, uat_observations, uploaded_test_observation
from app.sprint_qa_test_set import test_set_observation
from app.sprint_qa_security import security_set_observation
from app.sprint_qa_compliance import compliance_observation, current_provider_compliance_records, _hash as compliance_fingerprint

router = APIRouter(prefix="/api")
EvidenceKind = Literal["test_upload", "security_upload", "compliance_upload", "test_provider", "security_provider", "requirement", "uat"]
LIMIT = 100


class EvidenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_kind: EvidenceKind
    evidence_id: str = Field(min_length=1, max_length=36)
    evidence_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    sprint_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_policy_version: StrictInt = Field(ge=1)


class TestSetInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_policy_version: StrictInt = Field(ge=1)
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    complete_and_nonoverlapping: StrictBool


class SecuritySetInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_policy_version: StrictInt = Field(ge=1)
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    findings_relevant: StrictBool
    complete_scope: StrictBool = False


class ComplianceSetInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_policy_version: StrictInt = Field(ge=1)
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    control_keys: list[str] = Field(min_length=1, max_length=100)
    evidence_relevant: StrictBool


def _title(value) -> str:
    return " ".join("".join(c for c in str(value or "") if ord(c) >= 32 and ord(c) != 127).split())[:180] or "Untitled"


def _fingerprint(kind: str, item) -> str:
    identity = {"kind": kind, "id": str(item.id)}
    for name in ("created_at", "updated_at", "ingested_at", "source_updated_at", "sha256", "status", "artifact_format", "object_type"):
        value = getattr(item, name, None)
        identity[name] = value.isoformat() if hasattr(value, "isoformat") else value
    return sha256(json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _eligible(db: Session, project, kind: str, evidence_id: str, *, lock: bool = False):
    def find(query, model):
        return db.scalar(query.with_for_update(of=model) if lock else query)
    if kind in {"test_upload", "security_upload", "compliance_upload"}:
        item = find(select(EvidenceArtifact).where(EvidenceArtifact.id == evidence_id,
            EvidenceArtifact.project_id == project.id, EvidenceArtifact.workspace_id == project.workspace_id), EvidenceArtifact)
        if item is None or (kind == "test_upload" and (item.kind != "test_result" or item.artifact_format != "junit")) or (
            kind == "security_upload" and (item.kind != "security_scan" or item.artifact_format != "sarif")):
            return None
        return item
    if kind in {"test_provider", "security_provider"}:
        item = find(select(SourceRecord).join(IntegrationConnection, IntegrationConnection.id == SourceRecord.connection_id)
            .join(IntegrationResource, IntegrationResource.id == SourceRecord.resource_id)
            .where(SourceRecord.id == evidence_id, SourceRecord.project_id == project.id,
                   SourceRecord.workspace_id == project.workspace_id,
                   SourceRecord.object_type.in_(("test_result",) if kind == "test_provider" else ("security_scan", "security_finding", "github_dependency_graph")),
                   IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id,
                   IntegrationConnection.status == "connected", IntegrationResource.connection_id == IntegrationConnection.id,
                   IntegrationResource.selected.is_(True)), SourceRecord)
        if item is not None and item.object_type == 'security_finding' and str(item.id) not in current_provider_security_observations(db, project):
            return None
        if item is not None and item.object_type == 'github_dependency_graph' and str(item.id) not in current_provider_compliance_records(db, project):
            return None
        return item
    if kind == "requirement":
        return find(select(Requirement).where(Requirement.id == evidence_id, Requirement.project_id == project.id,
                                               Requirement.workspace_id == project.workspace_id), Requirement)
    if kind == "uat":
        return find(select(UATSession).where(UATSession.id == evidence_id, UATSession.project_id == project.id,
                                              UATSession.workspace_id == project.workspace_id), UATSession)
    return None


def _link_view(link: SprintQAEvidenceLink) -> dict:
    target = link.artifact_id or link.provider_record_id or link.requirement_id or link.uat_session_id
    return {"id": link.id, "evidence_kind": link.evidence_kind, "evidence_id": target,
            "created_at": link.created_at.isoformat(), "evaluation_status": "not_evaluated"}


def _policy(db: Session, project, sprint_record_id: str, *, lock: bool = False):
    query = select(SprintQAPolicy).where(SprintQAPolicy.project_id == project.id,
        SprintQAPolicy.workspace_id == project.workspace_id, SprintQAPolicy.sprint_record_id == sprint_record_id)
    return db.scalar(query.with_for_update() if lock else query)


@router.get("/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/evidence")
def list_sprint_qa_evidence(project_id: str, sprint_record_id: str, response: Response,
                            principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    _, project, membership = _project_member(db, principal, project_id)
    policy = _policy(db, project, sprint_record_id)
    if policy is None:
        raise HTTPException(404, "Sprint QA policy not found in this project.")
    sprint_candidates, reason = _candidates(db, project)
    sprint = next((row for row in sprint_candidates if row["id"] == sprint_record_id), None)
    links = db.scalars(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.project_id == project.id,
        SprintQAEvidenceLink.workspace_id == project.workspace_id, SprintQAEvidenceLink.policy_id == policy.id)
        .order_by(SprintQAEvidenceLink.created_at.desc(), SprintQAEvidenceLink.id).limit(LIMIT + 1)).all()
    artifacts = db.scalars(select(EvidenceArtifact).where(EvidenceArtifact.project_id == project.id,
        EvidenceArtifact.workspace_id == project.workspace_id).order_by(EvidenceArtifact.created_at.desc()).limit(LIMIT + 1)).all()
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id).order_by(Requirement.updated_at.desc()).limit(LIMIT + 1)).all()
    uat = db.scalars(select(UATSession).where(UATSession.project_id == project.id,
        UATSession.workspace_id == project.workspace_id).order_by(UATSession.updated_at.desc()).limit(LIMIT + 1)).all()
    provider_rows = db.scalars(select(SourceRecord).join(IntegrationConnection, IntegrationConnection.id == SourceRecord.connection_id)
        .join(IntegrationResource, IntegrationResource.id == SourceRecord.resource_id)
        .where(SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
               SourceRecord.object_type.in_(["test_result", "security_scan"]),
               IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id,
               IntegrationConnection.status == "connected", IntegrationResource.connection_id == IntegrationConnection.id,
               IntegrationResource.selected.is_(True)).order_by(SourceRecord.ingested_at.desc()).limit(LIMIT + 1)).all()
    security_observations = current_provider_security_observations(db, project)
    compliance_provider = current_provider_compliance_records(db, project)
    finding_ids = list(security_observations)
    finding_rows = db.scalars(select(SourceRecord).where(SourceRecord.id.in_(finding_ids),
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id)
        .order_by(SourceRecord.ingested_at.desc(), SourceRecord.id).limit(LIMIT + 1)).all() if finding_ids else []
    candidates = []
    def append(kind, item, title):
        observed = getattr(item, "ingested_at", None) or getattr(item, "updated_at", None) or getattr(item, "created_at", None)
        candidates.append({"evidence_kind": kind, "evidence_id": str(item.id), "title": _title(title),
                           "observed_at": observed.isoformat() if observed else None,
                           "fingerprint": _fingerprint(kind, item), "evaluation_status": "not_evaluated"})
    for item in artifacts[:LIMIT]:
        if item.kind == "test_result" and item.artifact_format == "junit": append("test_upload", item, item.file_name)
        if item.kind == "security_scan" and item.artifact_format == "sarif": append("security_upload", item, item.file_name)
        append("compliance_upload", item, item.file_name)
    for item in provider_rows[:LIMIT]:
        append("test_provider" if item.object_type == "test_result" else "security_provider", item, item.title)
    for item in finding_rows[:LIMIT]:
        observation = security_observations[str(item.id)]
        append('security_provider', item, f"{observation['resource_name']} · {item.title} · {observation['state']}")
    for item in list(compliance_provider.values())[:LIMIT]:
        append('security_provider', item, f"GitHub dependency graph · {item.title}")
    for item in requirements[:LIMIT]: append("requirement", item, item.title)
    for item in uat[:LIMIT]: append("uat", item, item.title)
    linked_artifact_ids = [link.artifact_id for link in links[:LIMIT] if link.evidence_kind == "test_upload" and link.artifact_id]
    linked_artifacts = {str(item.id): item for item in db.scalars(select(EvidenceArtifact).where(
        EvidenceArtifact.id.in_(linked_artifact_ids), EvidenceArtifact.project_id == project.id,
        EvidenceArtifact.workspace_id == project.workspace_id)).all()} if linked_artifact_ids else {}
    provider_observations = current_provider_test_observations(db, project) if any(
        link.evidence_kind == 'test_provider' for link in links[:LIMIT]) else {}
    uat = uat_observations(db, project, [link.uat_session_id for link in links[:LIMIT]
        if link.evidence_kind == 'uat' and link.uat_session_id])
    link_views = []
    for link in links[:LIMIT]:
        view = _link_view(link)
        if link.evidence_kind == "test_upload":
            view["test_observation"] = uploaded_test_observation(linked_artifacts.get(str(link.artifact_id)))
        elif link.evidence_kind == "test_provider":
            view["test_observation"] = provider_observations.get(str(link.provider_record_id), {
                "available": False, "reason": "This run is not in a complete latest selected-provider inventory."})
        elif link.evidence_kind == 'security_provider':
            graph = compliance_provider.get(str(link.provider_record_id))
            if graph is not None:
                view['compliance_provider_observation'] = {'available':True, 'source':'GitHub dependency graph',
                    'component_count':graph.payload.get('component_count'), 'report_created_at':graph.payload.get('report_created_at')}
            else:
                view['security_observation'] = security_observations.get(str(link.provider_record_id), {
                    'available': False, 'reason': 'This finding or dependency graph is not in a complete current selected-provider inventory, or is a scan report.'})
        elif link.evidence_kind == 'uat':
            view['uat_observation'] = uat.get(str(link.uat_session_id), {
                'available': False, 'reason': 'The associated UAT session is unavailable.'})
        link_views.append(view)
    response.headers["Cache-Control"] = "no-store"
    return {"project_id": project.id, "policy_version": policy.version, "sprint": sprint,
            "sprint_reason": reason if sprint is None else None,
            "can_manage": str(membership.role or "").strip().casefold() in MANAGERS,
            "links": link_views, "links_truncated": len(links) > LIMIT,
            "candidates": candidates, "candidates_truncated": any(len(rows) > LIMIT for rows in (artifacts, provider_rows, finding_rows, compliance_provider, requirements, uat)),
            "blocked_observation": blocked_observation(db, project, policy),
            "test_set": test_set_observation(db, project, policy),
            "uat_gate": sprint_uat_observation(db, project, policy),
            "security_set": security_set_observation(db, project, policy),
            "compliance_set": compliance_observation(db, project, policy),
            "evaluation_available": False,
            "notice": "Associations alone do not establish test coverage, security, compliance or release approval."}


@router.put('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/compliance-set')
def declare_compliance_set(project_id: str, sprint_record_id: str, payload: ComplianceSetInput,
                           principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to review sprint compliance evidence.')
    if not payload.evidence_relevant or len(payload.control_keys) != len(set(payload.control_keys)):
        raise HTTPException(422, 'Select unique controls and confirm that associated evidence is relevant.')
    sprint = db.scalar(select(SourceRecord).where(SourceRecord.id == sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
        SourceRecord.object_type == 'sprint_progress_snapshot'))
    if sprint is None:
        raise HTTPException(404, 'Sprint not found in this project.')
    connections = db.scalars(select(IntegrationConnection).where(IntegrationConnection.project_id == project.id,
        IntegrationConnection.workspace_id == project.workspace_id,
        ((IntegrationConnection.provider == 'github') | (IntegrationConnection.id == sprint.connection_id)))
        .order_by(IntegrationConnection.id).with_for_update()).all()
    connection_ids = [str(row.id) for row in connections]
    if str(sprint.connection_id) not in connection_ids:
        raise HTTPException(409, 'The sprint connection is unavailable; refresh the evidence.')
    resources = db.scalars(select(IntegrationResource).where(IntegrationResource.connection_id.in_(connection_ids))
        .order_by(IntegrationResource.id).with_for_update()).all()
    if not any(str(row.id) == str(sprint.resource_id) and row.selected for row in resources):
        raise HTTPException(409, 'The sprint resource is unavailable; refresh the evidence.')
    db.expire_all()
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None or policy.version != payload.expected_policy_version:
        raise HTTPException(409, 'The sprint QA policy changed; refresh before reviewing controls.')
    project = db.scalar(select(Project).where(Project.id == project.id, Project.workspace_id == project.workspace_id).with_for_update())
    observation = compliance_observation(db, project, policy)
    if not observation.get('available') or observation.get('fingerprint') != payload.fingerprint:
        raise HTTPException(409, observation.get('reason') or 'The sprint or compliance evidence changed; refresh before reviewing.')
    supported = {row['key'] for row in observation['controls'] if row['supported']}
    if not set(payload.control_keys).issubset(supported):
        raise HTTPException(422, 'Choose only current controls supported by associated upload evidence.')
    declaration = db.scalar(select(SprintQAComplianceDeclaration).where(SprintQAComplianceDeclaration.policy_id == policy.id,
        SprintQAComplianceDeclaration.project_id == project.id, SprintQAComplianceDeclaration.workspace_id == project.workspace_id).with_for_update())
    if declaration is None:
        declaration = SprintQAComplianceDeclaration(workspace_id=project.workspace_id, project_id=project.id, policy_id=policy.id)
        db.add(declaration)
    declaration.control_keys = sorted(payload.control_keys)
    declaration.fingerprint = compliance_fingerprint({'base':observation['fingerprint'], 'controls':declaration.control_keys})
    declaration.declared_by = user.id
    declaration.declared_at = datetime.now(timezone.utc)
    try:
        db.flush()
        record_audit(db, user, 'sprint_qa.compliance_scope_reviewed', 'sprint_qa_compliance_declaration', declaration.id,
            {'project_id':project.id, 'policy_id':policy.id, 'policy_version':policy.version, 'control_count':len(declaration.control_keys)})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'The compliance review changed; refresh and try again.') from None
    return {'declared':True, 'declared_at':declaration.declared_at.isoformat()}


@router.delete('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/compliance-set')
def withdraw_compliance_set(project_id: str, sprint_record_id: str,
                            principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to withdraw the compliance review.')
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None:
        raise HTTPException(404, 'Sprint QA policy not found in this project.')
    declaration = db.scalar(select(SprintQAComplianceDeclaration).where(SprintQAComplianceDeclaration.policy_id == policy.id,
        SprintQAComplianceDeclaration.project_id == project.id, SprintQAComplianceDeclaration.workspace_id == project.workspace_id).with_for_update())
    if declaration:
        record_audit(db, user, 'sprint_qa.compliance_scope_withdrawn', 'sprint_qa_compliance_declaration', declaration.id,
            {'project_id':project.id,'policy_id':policy.id})
        db.delete(declaration)
    db.commit()
    return {'deleted':True}


@router.put('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/security-set')
def declare_security_set(project_id: str, sprint_record_id: str, payload: SecuritySetInput,
                         principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to review sprint security findings.')
    if not payload.findings_relevant:
        raise HTTPException(422, 'Confirm that the associated findings are relevant to this sprint.')
    sprint = db.scalar(select(SourceRecord).where(SourceRecord.id == sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
        SourceRecord.object_type == 'sprint_progress_snapshot'))
    if sprint is None:
        raise HTTPException(404, 'Sprint not found in this project.')
    connections = db.scalars(select(IntegrationConnection).where(IntegrationConnection.project_id == project.id,
        IntegrationConnection.workspace_id == project.workspace_id,
        ((IntegrationConnection.provider == 'github') | (IntegrationConnection.id == sprint.connection_id)))
        .order_by(IntegrationConnection.id).with_for_update()).all()
    connection_ids = [str(row.id) for row in connections]
    resources = db.scalars(select(IntegrationResource).where(IntegrationResource.connection_id.in_(connection_ids))
        .order_by(IntegrationResource.id).with_for_update()).all()
    if not any(str(row.id) == str(sprint.resource_id) and row.selected for row in resources):
        raise HTTPException(409, 'The sprint resource is unavailable; refresh the evidence.')
    db.expire_all()
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None or policy.version != payload.expected_policy_version:
        raise HTTPException(409, 'The sprint QA policy changed; refresh before reviewing findings.')
    observation = security_set_observation(db, project, policy)
    if not observation.get('available') or observation.get('fingerprint') != payload.fingerprint:
        raise HTTPException(409, observation.get('reason') or 'The sprint or security findings changed; refresh before reviewing.')
    if payload.complete_scope and not observation.get('complete_scope_available'):
        raise HTTPException(409, 'Complete Code Scanning and Dependabot inventories are required for each selected repository.')
    declaration = db.scalar(select(SprintQASecurityDeclaration).where(SprintQASecurityDeclaration.policy_id == policy.id,
        SprintQASecurityDeclaration.project_id == project.id, SprintQASecurityDeclaration.workspace_id == project.workspace_id).with_for_update())
    if declaration is None:
        declaration = SprintQASecurityDeclaration(workspace_id=project.workspace_id, project_id=project.id, policy_id=policy.id)
        db.add(declaration)
    declaration.fingerprint = observation['fingerprint']
    declaration.complete_scope = payload.complete_scope
    declaration.declared_by = user.id
    declaration.declared_at = datetime.now(timezone.utc)
    try:
        db.flush()
        record_audit(db, user, 'sprint_qa.security_set_reviewed', 'sprint_qa_security_declaration', declaration.id,
            {'project_id': project.id, 'policy_id': policy.id, 'policy_version': policy.version})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'The security review changed; refresh and try again.') from None
    return {'declared': True, 'declared_at': declaration.declared_at.isoformat()}


@router.delete('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/security-set')
def withdraw_security_set(project_id: str, sprint_record_id: str,
                          principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to withdraw the security review.')
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None:
        raise HTTPException(404, 'Sprint QA policy not found in this project.')
    declaration = db.scalar(select(SprintQASecurityDeclaration).where(SprintQASecurityDeclaration.policy_id == policy.id,
        SprintQASecurityDeclaration.project_id == project.id, SprintQASecurityDeclaration.workspace_id == project.workspace_id).with_for_update())
    if declaration:
        record_audit(db, user, 'sprint_qa.security_set_withdrawn', 'sprint_qa_security_declaration', declaration.id,
                     {'project_id': project.id, 'policy_id': policy.id})
        db.delete(declaration)
    db.commit()
    return {'deleted': True}


@router.put('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/test-set')
def declare_test_set(project_id: str, sprint_record_id: str, payload: TestSetInput,
                     principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to declare the sprint test set.')
    if not payload.complete_and_nonoverlapping:
        raise HTTPException(422, 'Confirm that the associated reports are the complete non-overlapping test set for this policy.')
    sprint = db.scalar(select(SourceRecord).where(SourceRecord.id == sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
        SourceRecord.object_type == 'sprint_progress_snapshot'))
    if sprint is None:
        raise HTTPException(404, 'Sprint not found in this project.')
    existing = _policy(db, project, sprint_record_id)
    if existing is None:
        raise HTTPException(404, 'Sprint QA policy not found in this project.')
    links = db.scalars(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.policy_id == existing.id,
        SprintQAEvidenceLink.project_id == project.id, SprintQAEvidenceLink.workspace_id == project.workspace_id,
        SprintQAEvidenceLink.evidence_kind.in_(('test_provider', 'test_upload')))).all()
    expected_link_ids = {str(link.id) for link in links}
    provider_ids = [link.provider_record_id for link in links if link.evidence_kind == 'test_provider' and link.provider_record_id]
    provider_records = db.scalars(select(SourceRecord).where(SourceRecord.id.in_(provider_ids))).all() if provider_ids else []
    connection_ids = {str(sprint.connection_id), *(str(row.connection_id) for row in provider_records)}
    connections = db.scalars(select(IntegrationConnection).where(IntegrationConnection.id.in_(connection_ids),
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id)
        .order_by(IntegrationConnection.id).with_for_update()).all()
    if len(connections) != len(connection_ids):
        raise HTTPException(409, 'A source connection is unavailable; refresh before declaring the test set.')
    required_resource_ids = {str(sprint.resource_id), *(str(row.resource_id) for row in provider_records)}
    resources = db.scalars(select(IntegrationResource).where(IntegrationResource.connection_id.in_(connection_ids))
        .order_by(IntegrationResource.id).with_for_update()).all()
    selected_resource_ids = {str(row.id) for row in resources if row.selected}
    if not required_resource_ids.issubset(selected_resource_ids):
        raise HTTPException(409, 'A source resource is no longer selected; refresh before declaring the test set.')
    db.expire_all()
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None or policy.version != payload.expected_policy_version:
        raise HTTPException(409, 'The sprint QA policy changed; refresh before declaring the test set.')
    current_links = db.scalars(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.policy_id == policy.id,
        SprintQAEvidenceLink.project_id == project.id, SprintQAEvidenceLink.workspace_id == project.workspace_id,
        SprintQAEvidenceLink.evidence_kind.in_(('test_provider', 'test_upload')))).all()
    if {str(row.id) for row in current_links} != expected_link_ids:
        raise HTTPException(409, 'The associated test reports changed; refresh before declaring the test set.')
    observation = test_set_observation(db, project, policy)
    if not observation.get('available') or observation.get('fingerprint') != payload.fingerprint:
        raise HTTPException(409, observation.get('reason') or 'The sprint or test reports changed; refresh before declaring the test set.')
    declaration = db.scalar(select(SprintQATestSetDeclaration).where(SprintQATestSetDeclaration.policy_id == policy.id,
        SprintQATestSetDeclaration.project_id == project.id, SprintQATestSetDeclaration.workspace_id == project.workspace_id).with_for_update())
    if declaration is None:
        declaration = SprintQATestSetDeclaration(workspace_id=project.workspace_id, project_id=project.id, policy_id=policy.id)
        db.add(declaration)
    declaration.fingerprint = observation['fingerprint']
    declaration.declared_by = user.id
    declaration.declared_at = datetime.now(timezone.utc)
    try:
        db.flush()
        record_audit(db, user, 'sprint_qa.test_set_declared', 'sprint_qa_test_set', declaration.id,
                     {'project_id': project.id, 'policy_id': policy.id, 'policy_version': policy.version})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'The test-set declaration changed; refresh and try again.') from None
    return {'declared': True, 'declared_at': declaration.declared_at.isoformat()}


@router.delete('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/test-set')
def withdraw_test_set(project_id: str, sprint_record_id: str,
                      principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to withdraw the declaration.')
    policy = _policy(db, project, sprint_record_id, lock=True)
    declaration = db.scalar(select(SprintQATestSetDeclaration).where(SprintQATestSetDeclaration.policy_id == policy.id,
        SprintQATestSetDeclaration.project_id == project.id, SprintQATestSetDeclaration.workspace_id == project.workspace_id).with_for_update()) if policy else None
    if declaration is None:
        raise HTTPException(404, 'Test-set declaration not found.')
    record_audit(db, user, 'sprint_qa.test_set_withdrawn', 'sprint_qa_test_set', declaration.id,
                 {'project_id': project.id, 'policy_id': policy.id})
    db.delete(declaration)
    db.commit()
    return {'deleted': True}


@router.post("/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/evidence", status_code=201)
def link_sprint_qa_evidence(project_id: str, sprint_record_id: str, payload: EvidenceInput,
                            principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or "").strip().casefold() not in MANAGERS:
        raise HTTPException(403, "A QA Lead or workspace Admin is required to associate sprint QA evidence.")
    sprint_row = db.scalar(select(SourceRecord).where(SourceRecord.id == sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
        SourceRecord.object_type == "sprint_progress_snapshot"))
    evidence = _eligible(db, project, payload.evidence_kind, payload.evidence_id)
    if sprint_row is None or evidence is None:
        raise HTTPException(404, "Sprint or eligible evidence not found in this project.")
    connection_ids = {str(sprint_row.connection_id)}
    if isinstance(evidence, SourceRecord): connection_ids.add(str(evidence.connection_id))
    connections = db.scalars(select(IntegrationConnection).where(IntegrationConnection.id.in_(connection_ids),
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id)
        .order_by(IntegrationConnection.id).with_for_update()).all()
    if len(connections) != len(connection_ids):
        raise HTTPException(409, "A source connection is unavailable; refresh the evidence.")
    resource_ids = {str(sprint_row.resource_id)}
    if isinstance(evidence, SourceRecord): resource_ids.add(str(evidence.resource_id))
    resources = db.scalars(select(IntegrationResource).where(IntegrationResource.id.in_(resource_ids),
        IntegrationResource.connection_id.in_(connection_ids)).order_by(IntegrationResource.id).with_for_update()).all()
    if len(resources) != len(resource_ids) or any(not resource.selected for resource in resources):
        raise HTTPException(409, "A source resource is no longer selected; refresh the evidence.")
    db.expire_all()
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None:
        raise HTTPException(404, "Sprint QA policy not found in this project.")
    if policy.version != payload.expected_policy_version:
        raise HTTPException(409, "The sprint QA policy changed; refresh before linking evidence.")
    sprints, reason = _candidates(db, project)
    sprint = next((row for row in sprints if row["id"] == sprint_record_id), None)
    evidence = _eligible(db, project, payload.evidence_kind, payload.evidence_id, lock=True)
    if sprint is None or sprint["fingerprint"] != payload.sprint_fingerprint or evidence is None or _fingerprint(payload.evidence_kind, evidence) != payload.evidence_fingerprint:
        raise HTTPException(409, reason or "The sprint or evidence changed; refresh before linking.")
    count = len(db.scalars(select(SprintQAEvidenceLink.id).where(SprintQAEvidenceLink.policy_id == policy.id).limit(LIMIT)).all())
    if count >= LIMIT:
        raise HTTPException(409, "This sprint QA policy already has 100 evidence associations.")
    targets = {"artifact_id": None, "provider_record_id": None, "requirement_id": None, "uat_session_id": None}
    field = ("artifact_id" if payload.evidence_kind.endswith("_upload") else "provider_record_id" if payload.evidence_kind.endswith("_provider")
             else "requirement_id" if payload.evidence_kind == "requirement" else "uat_session_id")
    targets[field] = str(evidence.id)
    link = SprintQAEvidenceLink(workspace_id=project.workspace_id, project_id=project.id, policy_id=policy.id,
        evidence_kind=payload.evidence_kind, evidence_key=f"{payload.evidence_kind}:{evidence.id}", created_by=user.id, **targets)
    db.add(link)
    try:
        db.flush()
        record_audit(db, user, "sprint_qa.evidence_linked", "sprint_qa_evidence_link", link.id,
                     {"project_id": project.id, "policy_id": policy.id, "evidence_kind": payload.evidence_kind})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This evidence is already associated or changed; refresh and try again.") from None
    db.refresh(link)
    return _link_view(link)


@router.delete("/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/evidence/{link_id}")
def unlink_sprint_qa_evidence(project_id: str, sprint_record_id: str, link_id: str,
                              principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or "").strip().casefold() not in MANAGERS:
        raise HTTPException(403, "A QA Lead or workspace Admin is required to remove sprint QA evidence associations.")
    policy = _policy(db, project, sprint_record_id, lock=True)
    link = db.scalar(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.id == link_id,
        SprintQAEvidenceLink.project_id == project.id, SprintQAEvidenceLink.workspace_id == project.workspace_id,
        SprintQAEvidenceLink.policy_id == policy.id)) if policy else None
    if link is None:
        raise HTTPException(404, "Sprint QA evidence association not found.")
    record_audit(db, user, "sprint_qa.evidence_unlinked", "sprint_qa_evidence_link", link.id,
                 {"project_id": project.id, "policy_id": policy.id, "evidence_kind": link.evidence_kind})
    db.delete(link)
    db.commit()
    return {"deleted": True}
