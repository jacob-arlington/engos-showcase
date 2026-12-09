"""Persisted, assignment-scoped release approvals and accountable decisions."""

from datetime import datetime, timezone
import hashlib
import json
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.api import ensure_user, record_audit
from app.auth import current_principal
from app.authorization_policy import (
    RELEASE_GOVERNANCE_MANAGERS,
    ROLLBACK_EXERCISE_ROLES,
    ROLLBACK_VERIFIER_ROLES,
)
from app.database import get_db
from app.models import (
    Project,
    ReleaseApproval,
    ReleaseDecision,
    ReleaseRollbackExercise,
    ReleaseRollbackPlan,
    User,
    WorkspaceMembership,
)
from app.release_gate_evaluation import (
    MAX_RELEASE_GATE_POLICIES,
    evaluate_release_gate_policies,
    latest_release_gate_evaluations,
    normalize_release_gate_policies,
    release_deployment_input_options,
    release_gate_evaluation_view,
    release_gate_policy_fingerprint,
)
from app.schemas import Principal


router = APIRouter(prefix="/api")
APPROVER_ROLE_ALIASES = {
    "developer": "Developer",
    "lead developer": "Developer",
    "eng manager": "Eng Manager",
    "engineering manager": "Eng Manager",
    "ba / po": "BA / PO",
    "business analyst": "BA / PO",
    "product owner": "BA / PO",
    "qa lead": "QA Lead",
    "release manager": "Release Manager",
    "devsecops": "DevSecOps",
}
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ReleaseApprovalCreate(BaseModel):
    release_reference: str = Field(min_length=1, max_length=180)
    gate_name: str = Field(min_length=1, max_length=160)
    approver_user_id: str = Field(min_length=1, max_length=36)
    due_at: datetime
    request_note: str = Field(default="", max_length=4000)


class ReleaseApprovalDecisionInput(BaseModel):
    decision: str = Field(min_length=1, max_length=16)
    comment: str = Field(default="", max_length=2000)


class ReleaseDecisionCreate(BaseModel):
    release_reference: str = Field(min_length=1, max_length=180)
    decision: str = Field(min_length=1, max_length=12)
    rationale: str = Field(min_length=1, max_length=4000)


class ReleaseGatePolicyInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    family: str = Field(default="quality", min_length=1, max_length=16)
    source: str = Field(min_length=1, max_length=64)
    operator: str = Field(min_length=1, max_length=16)
    threshold: float = Field(ge=0, le=1_000_000, allow_inf_nan=False)


class ReleaseGatePoliciesInput(BaseModel):
    policies: list[ReleaseGatePolicyInput] = Field(max_length=MAX_RELEASE_GATE_POLICIES)


class ReleaseGateEvaluationInput(BaseModel):
    release_reference: str = Field(min_length=1, max_length=180)
    target_environment: str | None = Field(default=None, max_length=120)


class RollbackPlanInput(BaseModel):
    release_reference: str = Field(min_length=1, max_length=180)
    target_environment: str = Field(min_length=1, max_length=120)
    rollback_reference: str | None = Field(default=None, max_length=180)
    automation_provider: str | None = Field(default=None, max_length=16)
    automation_operation: str | None = Field(default=None, max_length=255)
    trigger_criteria: str = Field(min_length=1, max_length=4000)
    procedure_steps: list[str] = Field(min_length=1, max_length=20)
    success_criteria: str = Field(min_length=1, max_length=3000)
    status: str = Field(default="active", min_length=1, max_length=16)


class RollbackExerciseInput(BaseModel):
    outcome: str = Field(min_length=1, max_length=16)
    summary: str = Field(min_length=1, max_length=4000)


class RollbackVerificationInput(BaseModel):
    decision: str = Field(min_length=1, max_length=16)
    note: str = Field(min_length=1, max_length=3000)


def _clean_text(value: str, label: str, limit: int, *, required: bool = False) -> str:
    cleaned = " ".join(_CONTROL_CHARACTERS.sub(" ", value).split())[:limit]
    if required and not cleaned:
        raise HTTPException(status_code=422, detail=f"{label} must contain visible text.")
    return cleaned


def _project_member(
    db: Session,
    principal: Principal,
    project_id: str,
) -> tuple[User, Project, WorkspaceMembership]:
    user = ensure_user(db, principal)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == project.workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required for release governance.")
    return user, project, membership


def _require_manager(membership: WorkspaceMembership) -> None:
    if str(membership.role or "").strip().casefold() not in RELEASE_GOVERNANCE_MANAGERS:
        raise HTTPException(status_code=403, detail="Release governance management requires a Release Manager, Eng Manager, or Admin workspace role.")


SINGLE_OWNER_SELF_APPROVAL_LABEL = "Single-owner self-approval — no independent reviewer"


def _single_owner_self_approval_allowed(db: Session, workspace_id: str, user: User, membership: WorkspaceMembership) -> bool:
    """Self-approval is allowed only while the requester is the workspace's sole active member and a release manager."""
    if not user.is_active or str(membership.role or "").strip().casefold() not in RELEASE_GOVERNANCE_MANAGERS:
        return False
    active_member_ids = db.scalars(
        select(WorkspaceMembership.user_id)
        .join(User, User.id == WorkspaceMembership.user_id)
        .where(WorkspaceMembership.workspace_id == workspace_id, User.is_active.is_(True))
        .limit(2)
    ).all()
    return list(active_member_ids) == [user.id]


def _preferred_approver_role(project: Project) -> str | None:
    configuration = project.configuration if isinstance(project.configuration, dict) else {}
    configured = configuration.get("gateApprover")
    if not isinstance(configured, str):
        return None
    return APPROVER_ROLE_ALIASES.get(configured.strip().casefold())


def _saved_release_gate_policies(project: Project) -> list[dict]:
    configuration = project.configuration if isinstance(project.configuration, dict) else {}
    try:
        return normalize_release_gate_policies(configuration.get("release_gate_policies", []))
    except ValueError as error:
        raise HTTPException(status_code=409, detail="Saved release gate configuration is invalid; replace or clear it.") from error


def _approval_view(
    approval: ReleaseApproval,
    approver: User,
    approver_membership: WorkspaceMembership | None,
    requester: User | None,
    *,
    current_user_id: str,
) -> dict:
    return {
        "id": approval.id,
        "release_reference": approval.release_reference,
        "gate_name": approval.gate_name,
        "approver": approver.display_name if approver_membership and approver.is_active else "Inactive workspace member",
        "approver_role": approver_membership.role if approver_membership else None,
        "approver_active": bool(approver_membership and approver.is_active),
        "requested_by": requester.display_name if requester else "Former workspace member",
        "request_note": approval.request_note,
        "due_at": approval.due_at.isoformat() if approval.due_at else None,
        "status": approval.status,
        "decision_comment": approval.decision_comment,
        "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        "created_at": approval.created_at.isoformat() if approval.created_at else None,
        "self_approval_single_owner": approval.self_approval_single_owner is True,
        "approval_basis_label": SINGLE_OWNER_SELF_APPROVAL_LABEL if approval.self_approval_single_owner is True else None,
        "can_decide": (
            approval.status == "pending"
            and approval.approver_user_id == current_user_id
            and bool(approver_membership and approver.is_active)
        ),
    }


def _decision_view(db: Session, decision: ReleaseDecision) -> dict:
    actor = db.get(User, decision.recorded_by_user_id) if decision.recorded_by_user_id else None
    return {
        "id": decision.id,
        "release_reference": decision.release_reference,
        "decision": decision.decision,
        "rationale": decision.rationale,
        "recorded_by": actor.display_name if actor else "Former workspace member",
        "decided_at": decision.decided_at.isoformat() if decision.decided_at else None,
        "single_owner_self_approval": decision.single_owner_self_approval is True,
        "approval_basis_label": SINGLE_OWNER_SELF_APPROVAL_LABEL if decision.single_owner_self_approval is True else None,
    }


def _require_rollback_role(membership: WorkspaceMembership, allowed: set[str], action: str) -> None:
    role = str(membership.role or "").strip().casefold()
    if role not in allowed:
        raise HTTPException(status_code=403, detail=f"Workspace role is not permitted to {action} rollback evidence.")


def _rollback_plan_fields(payload: RollbackPlanInput) -> dict:
    release_reference = _clean_text(payload.release_reference, "Release reference", 180, required=True)
    target_environment = _clean_text(payload.target_environment, "Target environment", 120, required=True)
    rollback_reference = _clean_text(payload.rollback_reference or "", "Known-good rollback ref or SHA", 180)
    automation_provider = _clean_text(payload.automation_provider or "", "Rollback provider", 16).casefold()
    automation_operation = _clean_text(payload.automation_operation or "", "Provider task or job name", 255)
    telemetry_values = (rollback_reference, automation_provider, automation_operation)
    if any(telemetry_values) and not all(telemetry_values):
        raise HTTPException(
            status_code=422,
            detail="Provider rollback telemetry requires a rollback ref or SHA, provider, and exact task or job name together.",
        )
    if automation_provider and automation_provider not in {"github", "gitlab"}:
        raise HTTPException(status_code=422, detail="Rollback telemetry provider must be GitHub or GitLab.")
    trigger_criteria = _clean_text(payload.trigger_criteria, "Trigger criteria", 4000, required=True)
    success_criteria = _clean_text(payload.success_criteria, "Success criteria", 3000, required=True)
    if payload.status not in {"active", "retired"}:
        raise HTTPException(status_code=422, detail="Rollback plan status must be active or retired.")
    steps = [
        _clean_text(step, "Procedure step", 1000, required=True)
        for step in payload.procedure_steps
    ]
    if sum(map(len, steps)) > 8000:
        raise HTTPException(status_code=422, detail="Rollback procedure steps exceed the total text limit.")
    return {
        "release_reference": release_reference,
        "target_environment": target_environment,
        "rollback_reference": rollback_reference or None,
        "automation_provider": automation_provider or None,
        "automation_operation": automation_operation or None,
        "trigger_criteria": trigger_criteria,
        "procedure_steps": steps,
        "success_criteria": success_criteria,
        "status": payload.status,
    }


def _rollback_plan_fingerprint(fields: dict) -> str:
    # The revision salt prevents reverting to old text from reviving an earlier exercise.
    canonical = json.dumps({**fields, "revision": uuid4().hex}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _rollback_plan_view(
    plan: ReleaseRollbackPlan,
    exercises: list[ReleaseRollbackExercise],
    *,
    current_user_id: str,
) -> dict:
    return {
        "id": plan.id,
        "release_reference": plan.release_reference,
        "target_environment": plan.target_environment,
        "rollback_reference": plan.rollback_reference,
        "automation_provider": plan.automation_provider,
        "automation_operation": plan.automation_operation,
        "trigger_criteria": plan.trigger_criteria,
        "procedure_steps": plan.procedure_steps if isinstance(plan.procedure_steps, list) else [],
        "success_criteria": plan.success_criteria,
        "status": plan.status,
        "created_by": plan.created_by_user_id,
        "updated_by": plan.updated_by_user_id,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "updated_at": plan.updated_at.isoformat() if plan.updated_at else None,
        "exercises": [
            {
                "id": exercise.id,
                "outcome": exercise.outcome,
                "summary": exercise.summary,
                "tested_by": exercise.tested_by_user_id,
                "tested_at": exercise.tested_at.isoformat() if exercise.tested_at else None,
                "verification_status": exercise.verification_status,
                "verified_by": exercise.verified_by_user_id,
                "verified_at": exercise.verified_at.isoformat() if exercise.verified_at else None,
                "verification_note": exercise.verification_note,
                "plan_current": exercise.plan_fingerprint == plan.plan_fingerprint,
                "can_verify": (
                    exercise.verification_status == "pending"
                    and exercise.tested_by_user_id is not None
                    and exercise.tested_by_user_id != current_user_id
                ),
            }
            for exercise in exercises
        ],
    }


@router.get("/projects/{project_id}/release-governance")
def get_release_governance(
    project_id: str,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    approver_user = aliased(User)
    requester_user = aliased(User)
    approval_rows = db.execute(
        select(ReleaseApproval, approver_user, WorkspaceMembership, requester_user)
        .join(approver_user, approver_user.id == ReleaseApproval.approver_user_id)
        .outerjoin(
            WorkspaceMembership,
            (WorkspaceMembership.user_id == approver_user.id)
            & (WorkspaceMembership.workspace_id == project.workspace_id),
        )
        .outerjoin(requester_user, requester_user.id == ReleaseApproval.requested_by_user_id)
        .where(ReleaseApproval.project_id == project.id)
        .order_by(ReleaseApproval.created_at.desc(), ReleaseApproval.id)
        .limit(500)
    ).all()
    approvals = [
        _approval_view(
            approval, approver, approver_membership, requester,
            current_user_id=user.id,
        )
        for approval, approver, approver_membership, requester in approval_rows
    ]
    decisions = db.scalars(
        select(ReleaseDecision)
        .where(ReleaseDecision.project_id == project.id)
        .order_by(ReleaseDecision.decided_at.desc(), ReleaseDecision.id)
        .limit(100)
    ).all()
    can_manage = str(membership.role or "").strip().casefold() in RELEASE_GOVERNANCE_MANAGERS
    deployment_options = release_deployment_input_options(db, project)
    approvers = []
    if can_manage:
        approvers = [
            {"id": member.id, "display_name": member.display_name, "role": workspace_membership.role}
            for member, workspace_membership in db.execute(
                select(User, WorkspaceMembership)
                .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
                .where(
                    WorkspaceMembership.workspace_id == project.workspace_id,
                    User.is_active.is_(True),
                    User.id != user.id,
                )
                .order_by(User.display_name, User.id)
                .limit(500)
            ).all()
        ]
        if not approvers and _single_owner_self_approval_allowed(db, project.workspace_id, user, membership):
            approvers = [{
                "id": user.id, "display_name": user.display_name, "role": membership.role,
                "self_approval_single_owner": True, "label": SINGLE_OWNER_SELF_APPROVAL_LABEL,
            }]
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {
        "project_id": project.id,
        "can_manage": can_manage,
        "current_user_id": user.id,
        "preferred_approver_role": _preferred_approver_role(project),
        "gate_policies": _saved_release_gate_policies(project),
        "gate_evaluations": [
            release_gate_evaluation_view(event)
            for event in latest_release_gate_evaluations(db, project.id)
        ],
        "deployment_options": deployment_options,
        "approvers": approvers,
        "approvals": approvals,
        "decisions": [_decision_view(db, decision) for decision in decisions],
    }


@router.get("/projects/{project_id}/rollback-plans")
def get_rollback_plans(
    project_id: str,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    plans = db.scalars(
        select(ReleaseRollbackPlan)
        .where(ReleaseRollbackPlan.project_id == project.id)
        .order_by(ReleaseRollbackPlan.updated_at.desc(), ReleaseRollbackPlan.id)
        .limit(501)
    ).all()
    if len(plans) > 500:
        raise HTTPException(status_code=409, detail="Rollback plan history exceeds the supported project limit.")
    deployment_options = release_deployment_input_options(db, project)
    plan_ids = [plan.id for plan in plans]
    exercise_rows = db.scalars(
        select(ReleaseRollbackExercise)
        .where(ReleaseRollbackExercise.project_id == project.id)
        .order_by(ReleaseRollbackExercise.tested_at.desc(), ReleaseRollbackExercise.id.desc())
        .limit(5001)
    ).all() if plan_ids else []
    history_truncated = len(exercise_rows) > 5000
    by_plan: dict[str, list[ReleaseRollbackExercise]] = {}
    exercise_counts: dict[str, int] = {}
    for exercise in exercise_rows[:5000]:
        if exercise.plan_id in plan_ids:
            exercise_counts[exercise.plan_id] = exercise_counts.get(exercise.plan_id, 0) + 1
            records = by_plan.setdefault(exercise.plan_id, [])
            if len(records) < 20:
                records.append(exercise)
    history_truncated = history_truncated or any(count > 20 for count in exercise_counts.values())
    response.headers["Cache-Control"] = "no-store"
    role = str(membership.role or "").strip().casefold()
    return {
        "project_id": project.id,
        "can_manage": role in RELEASE_GOVERNANCE_MANAGERS,
        "can_test": role in ROLLBACK_EXERCISE_ROLES,
        "can_verify": role in ROLLBACK_VERIFIER_ROLES,
        "history_truncated": history_truncated,
        "deployment_options": deployment_options,
        "plans": [
            _rollback_plan_view(plan, by_plan.get(plan.id, []), current_user_id=user.id)
            for plan in plans
        ],
    }


@router.post("/projects/{project_id}/rollback-plans", status_code=status.HTTP_201_CREATED)
def create_rollback_plan(
    project_id: str,
    payload: RollbackPlanInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_rollback_role(membership, RELEASE_GOVERNANCE_MANAGERS, "manage")
    fields = _rollback_plan_fields(payload)
    plan = ReleaseRollbackPlan(
        workspace_id=project.workspace_id,
        project_id=project.id,
        **fields,
        plan_fingerprint=_rollback_plan_fingerprint(fields),
        created_by_user_id=user.id,
        updated_by_user_id=user.id,
    )
    db.add(plan)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="A rollback plan already exists for this release and target environment.") from error
    record_audit(db, user, "release.rollback_plan.created", "release_rollback_plan", plan.id, {
        "project_id": project.id,
        "release_reference": plan.release_reference,
        "target_environment": plan.target_environment,
        "rollback_telemetry_configured": plan.automation_provider is not None,
        "plan_fingerprint": plan.plan_fingerprint,
    })
    db.commit()
    db.refresh(plan)
    return _rollback_plan_view(plan, [], current_user_id=user.id)


@router.put("/projects/{project_id}/rollback-plans/{plan_id}")
def update_rollback_plan(
    project_id: str,
    plan_id: str,
    payload: RollbackPlanInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_rollback_role(membership, RELEASE_GOVERNANCE_MANAGERS, "manage")
    plan = db.scalar(select(ReleaseRollbackPlan).where(
        ReleaseRollbackPlan.id == plan_id,
        ReleaseRollbackPlan.project_id == project.id,
    ))
    if plan is None:
        raise HTTPException(status_code=404, detail="Rollback plan not found.")
    fields = _rollback_plan_fields(payload)
    previous = {
        "release_reference": plan.release_reference,
        "target_environment": plan.target_environment,
        "rollback_reference": plan.rollback_reference,
        "automation_provider": plan.automation_provider,
        "automation_operation": plan.automation_operation,
        "trigger_criteria": plan.trigger_criteria,
        "procedure_steps": plan.procedure_steps if isinstance(plan.procedure_steps, list) else [],
        "success_criteria": plan.success_criteria,
        "status": plan.status,
    }
    changed = previous != fields
    for name, value in fields.items():
        setattr(plan, name, value)
    if changed:
        plan.plan_fingerprint = _rollback_plan_fingerprint(fields)
        plan.updated_by_user_id = user.id
        record_audit(db, user, "release.rollback_plan.updated", "release_rollback_plan", plan.id, {
            "project_id": project.id,
        "release_reference": plan.release_reference,
        "target_environment": plan.target_environment,
        "rollback_telemetry_configured": plan.automation_provider is not None,
        "plan_fingerprint": plan.plan_fingerprint,
        })
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="A rollback plan already exists for this release and target environment.") from error
    db.refresh(plan)
    exercises = db.scalars(select(ReleaseRollbackExercise).where(
        ReleaseRollbackExercise.plan_id == plan.id,
    ).order_by(ReleaseRollbackExercise.tested_at.desc(), ReleaseRollbackExercise.id.desc()).limit(20)).all()
    return _rollback_plan_view(plan, exercises, current_user_id=user.id)


@router.post("/projects/{project_id}/rollback-plans/{plan_id}/exercises", status_code=status.HTTP_201_CREATED)
def record_rollback_exercise(
    project_id: str,
    plan_id: str,
    payload: RollbackExerciseInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_rollback_role(membership, ROLLBACK_EXERCISE_ROLES, "record a test")
    outcome = payload.outcome.strip().casefold()
    if outcome not in {"passed", "failed", "blocked"}:
        raise HTTPException(status_code=422, detail="Exercise outcome must be passed, failed, or blocked.")
    summary = _clean_text(payload.summary, "Exercise summary", 4000, required=True)
    plan = db.scalar(select(ReleaseRollbackPlan).where(
        ReleaseRollbackPlan.id == plan_id,
        ReleaseRollbackPlan.project_id == project.id,
    ))
    if plan is None:
        raise HTTPException(status_code=404, detail="Rollback plan not found.")
    if plan.status != "active":
        raise HTTPException(status_code=409, detail="A retired rollback plan cannot receive a new exercise record.")
    exercise = ReleaseRollbackExercise(
        workspace_id=project.workspace_id,
        project_id=project.id,
        plan_id=plan.id,
        plan_fingerprint=plan.plan_fingerprint,
        outcome=outcome,
        summary=summary,
        tested_by_user_id=user.id,
        verification_status="pending",
    )
    db.add(exercise)
    db.flush()
    record_audit(db, user, "release.rollback_exercise.recorded", "release_rollback_exercise", exercise.id, {
        "project_id": project.id,
        "plan_id": plan.id,
        "plan_fingerprint": plan.plan_fingerprint,
        "outcome": outcome,
    })
    db.commit()
    db.refresh(exercise)
    return _rollback_plan_view(plan, [exercise], current_user_id=user.id)["exercises"][0]


@router.post("/projects/{project_id}/rollback-plans/{plan_id}/exercises/{exercise_id}/verification")
def verify_rollback_exercise(
    project_id: str,
    plan_id: str,
    exercise_id: str,
    payload: RollbackVerificationInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_rollback_role(membership, ROLLBACK_VERIFIER_ROLES, "verify a test")
    decision = payload.decision.strip().casefold()
    if decision not in {"verified", "rejected"}:
        raise HTTPException(status_code=422, detail="Verification decision must be verified or rejected.")
    note = _clean_text(payload.note, "Verification note", 3000, required=True)
    exercise = db.scalar(select(ReleaseRollbackExercise).where(
        ReleaseRollbackExercise.id == exercise_id,
        ReleaseRollbackExercise.plan_id == plan_id,
        ReleaseRollbackExercise.project_id == project.id,
    ))
    if exercise is None:
        raise HTTPException(status_code=404, detail="Rollback exercise not found.")
    if exercise.tested_by_user_id is None:
        raise HTTPException(status_code=409, detail="The original tester is no longer an active workspace identity, so independent verification cannot be established.")
    if exercise.tested_by_user_id == user.id:
        raise HTTPException(status_code=409, detail="The person who recorded the exercise cannot independently verify it.")
    if exercise.verification_status != "pending":
        raise HTTPException(status_code=409, detail="This exercise already has a final verification decision; record a new exercise to replace it.")
    changed = db.execute(update(ReleaseRollbackExercise).where(
        ReleaseRollbackExercise.id == exercise.id,
        ReleaseRollbackExercise.verification_status == "pending",
    ).values(verification_status=decision, verified_by_user_id=user.id,
        verified_at=datetime.now(timezone.utc), verification_note=note)
        .execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="This exercise already has a final verification decision; record a new exercise to replace it.")
    db.refresh(exercise)
    record_audit(db, user, "release.rollback_exercise.verified", "release_rollback_exercise", exercise.id, {
        "project_id": project.id,
        "plan_id": plan_id,
        "decision": decision,
        "verified_at": exercise.verified_at.isoformat(),
    })
    db.commit()
    db.refresh(exercise)
    return {
        "id": exercise.id,
        "outcome": exercise.outcome,
        "verification_status": exercise.verification_status,
        "verified_by": exercise.verified_by_user_id,
        "verified_at": exercise.verified_at.isoformat() if exercise.verified_at else None,
        "verification_note": exercise.verification_note,
    }


@router.get("/projects/{project_id}/release-gate-policies")
def get_release_gate_policies(
    project_id: str,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _, project, membership = _project_member(db, principal, project_id)
    response.headers["Cache-Control"] = "no-store"
    return {
        "project_id": project.id,
        "can_manage": str(membership.role or "").strip().casefold() in RELEASE_GOVERNANCE_MANAGERS,
        "policies": _saved_release_gate_policies(project),
    }


@router.put("/projects/{project_id}/release-gate-policies")
def save_release_gate_policies(
    project_id: str,
    payload: ReleaseGatePoliciesInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_manager(membership)
    try:
        policies = normalize_release_gate_policies([
            item.model_dump() for item in payload.policies
        ])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    previous = _saved_release_gate_policies(project)
    if previous != policies:
        configuration = dict(project.configuration) if isinstance(project.configuration, dict) else {}
        configuration["release_gate_policies"] = policies
        project.configuration = configuration
        record_audit(db, user, "release.gate_policies.updated", "project", project.id, {
            "policy_count": len(policies),
            "policy_fingerprint": release_gate_policy_fingerprint(policies),
        })
        db.commit()
    return {"policies": policies}


@router.post("/projects/{project_id}/release-gate-evaluations", status_code=status.HTTP_201_CREATED)
def evaluate_release_gates(
    project_id: str,
    payload: ReleaseGateEvaluationInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_manager(membership)
    policies = _saved_release_gate_policies(project)
    if not policies:
        raise HTTPException(status_code=409, detail="Configure at least one evidence-backed release gate before evaluating.")
    release_reference = _clean_text(payload.release_reference, "Release reference", 180, required=True)
    target_environment = _clean_text(payload.target_environment or "", "Target environment", 120) or None
    evaluation = evaluate_release_gate_policies(
        db,
        project,
        user,
        policies,
        release_reference,
        target_environment,
    )
    evaluation["project_id"] = project.id
    record_audit(
        db,
        user,
        "release.gates.evaluated",
        "release_gate_evaluation",
        project.id,
        evaluation,
    )
    db.commit()
    latest = latest_release_gate_evaluations(db, project.id, limit=1)
    return release_gate_evaluation_view(latest[0]) if latest else evaluation


@router.post("/projects/{project_id}/release-approvals", status_code=status.HTTP_201_CREATED)
def create_release_approval(
    project_id: str,
    payload: ReleaseApprovalCreate,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_manager(membership)
    if payload.due_at.tzinfo is None or payload.due_at.utcoffset() is None:
        raise HTTPException(status_code=422, detail="Approval due dates must include a timezone.")
    release_reference = _clean_text(payload.release_reference, "Release reference", 180, required=True)
    gate_name = _clean_text(payload.gate_name, "Gate name", 160, required=True)
    request_note = _clean_text(payload.request_note, "Approval note", 4000)
    approver = db.get(User, payload.approver_user_id)
    approver_membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == project.workspace_id,
        WorkspaceMembership.user_id == payload.approver_user_id,
    ))
    if approver is None or not approver.is_active or approver_membership is None:
        raise HTTPException(status_code=422, detail="The approver must be an active member of this project workspace.")
    single_owner = approver.id == user.id
    if single_owner and not _single_owner_self_approval_allowed(db, project.workspace_id, user, membership):
        raise HTTPException(
            status_code=422,
            detail="The requester cannot approve their own release gate. Self-approval is allowed only while you are the workspace's sole active member with a release-manager role.",
        )
    duplicate = db.scalar(select(ReleaseApproval.id).where(
        ReleaseApproval.project_id == project.id,
        func.lower(ReleaseApproval.release_reference) == release_reference.casefold(),
        func.lower(ReleaseApproval.gate_name) == gate_name.casefold(),
        ReleaseApproval.approver_user_id == approver.id,
        ReleaseApproval.status == "pending",
    ))
    if duplicate:
        raise HTTPException(status_code=409, detail="A pending approval already exists for this release, gate, and approver.")
    approval = ReleaseApproval(
        workspace_id=project.workspace_id,
        project_id=project.id,
        release_reference=release_reference,
        gate_name=gate_name,
        approver_user_id=approver.id,
        requested_by_user_id=user.id,
        request_note=request_note,
        due_at=payload.due_at.astimezone(timezone.utc),
        status="pending",
        self_approval_single_owner=single_owner,
    )
    db.add(approval)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="A pending approval already exists for this release, gate, and approver.") from error
    record_audit(db, user, "release.approval.requested", "release_approval", approval.id, {
        "release_reference": release_reference,
        "gate_name": gate_name,
        "approver_user_id": approver.id,
        "due_at": approval.due_at.isoformat(),
        "self_approval_single_owner": single_owner,
    })
    db.commit()
    db.refresh(approval)
    return _approval_view(approval, approver, approver_membership, user, current_user_id=user.id)


@router.post("/release-approvals/{approval_id}/decision")
def decide_release_approval(
    approval_id: str,
    payload: ReleaseApprovalDecisionInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to decide a release approval.")
    decision = payload.decision.strip().casefold()
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="Approval decisions must be approved or rejected.")
    approval = db.get(ReleaseApproval, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Release approval not found.")
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == approval.workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is None or approval.approver_user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the assigned active workspace approver can decide this request.")
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail="This release approval has already been decided or canceled.")
    if approval.self_approval_single_owner and decision == "approved" and (
        approval.requested_by_user_id != user.id
        or not _single_owner_self_approval_allowed(db, approval.workspace_id, user, membership)
    ):
        raise HTTPException(
            status_code=409,
            detail="This single-owner self-approval is no longer allowed because the workspace has another active member; cancel it and request an independent approval.",
        )
    approver_membership = membership
    requester = db.get(User, approval.requested_by_user_id) if approval.requested_by_user_id else None
    comment = _clean_text(payload.comment, "Decision comment", 2000)
    changed = db.execute(update(ReleaseApproval).where(
        ReleaseApproval.id == approval.id,
        ReleaseApproval.approver_user_id == user.id,
        ReleaseApproval.status == "pending",
    ).values(status=decision, decision_comment=comment, decided_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="This release approval has already been decided or canceled.")
    db.refresh(approval)
    record_audit(db, user, "release.approval.decided", "release_approval", approval.id, {
        "release_reference": approval.release_reference,
        "gate_name": approval.gate_name,
        "decision": decision,
        "self_approval_single_owner": approval.self_approval_single_owner is True,
    })
    db.commit()
    db.refresh(approval)
    return _approval_view(approval, user, approver_membership, requester, current_user_id=user.id)


@router.post("/projects/{project_id}/release-decisions", status_code=status.HTTP_201_CREATED)
def create_release_decision(
    project_id: str,
    payload: ReleaseDecisionCreate,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    _require_manager(membership)
    release_reference = _clean_text(payload.release_reference, "Release reference", 180, required=True)
    rationale = _clean_text(payload.rationale, "Decision rationale", 4000, required=True)
    decision_value = payload.decision.strip().casefold()
    if decision_value not in {"go", "no_go", "hold"}:
        raise HTTPException(status_code=422, detail="Release decisions must be go, no_go, or hold.")
    if decision_value == "go":
        approvals = db.scalars(select(ReleaseApproval).where(
            ReleaseApproval.project_id == project.id,
            func.lower(ReleaseApproval.release_reference) == release_reference.casefold(),
            ReleaseApproval.status != "canceled",
        )).all()
        if not approvals or any(approval.status != "approved" for approval in approvals):
            raise HTTPException(status_code=409, detail="A GO decision requires at least one release approval request and every active request for this release to be approved.")
    single_owner = decision_value == "go" and any(approval.self_approval_single_owner is True for approval in approvals)
    decision = ReleaseDecision(
        workspace_id=project.workspace_id,
        project_id=project.id,
        release_reference=release_reference,
        decision=decision_value,
        rationale=rationale,
        recorded_by_user_id=user.id,
        decided_at=datetime.now(timezone.utc),
        single_owner_self_approval=single_owner,
    )
    db.add(decision)
    db.flush()
    record_audit(db, user, "release.decision.recorded", "release_decision", decision.id, {
        "release_reference": release_reference,
        "decision": decision_value,
        "single_owner_self_approval": single_owner,
    })
    db.commit()
    db.refresh(decision)
    return _decision_view(db, decision)
