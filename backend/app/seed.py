"""Create a small, clearly synthetic EngOS dataset for local development."""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    AcceptanceCriterion,
    AuditEvent,
    ChatMessage,
    Conflict,
    Project,
    Requirement,
    RISession,
    TraceabilityLink,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.settings import APP_ENV


SEED_KEY = "engos-development-seed-v1"
SEED_USER_SUBJECT = "dev:engos seed"
SEED_USER_NAME = "EngOS Seed"
SEED_WORKSPACE_NAME = "EngOS Development Seed"
SEED_WORKSPACE_SLUG = "engos-development-seed"
SEED_PROJECT_NAME = "Subscription Management"
SEED_PROJECT_SLUG = "subscription-management"
SEED_ACTION = "development.seeded"


def get_or_create(
    db: Session,
    statement,
    factory,
    counts: dict[str, int],
    label: str,
):
    row = db.scalar(statement)
    if row is not None:
        counts[label] = counts.get(label, 0)
        return row

    row = factory()
    db.add(row)
    db.flush()
    counts[label] = counts.get(label, 0) + 1
    return row


def seed_development_data() -> dict[str, object]:
    if APP_ENV != "development":
        raise RuntimeError("Development seed data is disabled unless APP_ENV=development.")

    created: dict[str, int] = {}
    db = SessionLocal()
    try:
        user = get_or_create(
            db,
            select(User).where(User.subject == SEED_USER_SUBJECT),
            lambda: User(
                subject=SEED_USER_SUBJECT,
                display_name=SEED_USER_NAME,
                role="Admin",
                is_active=True,
            ),
            created,
            "users",
        )
        if user.display_name != SEED_USER_NAME:
            raise RuntimeError("The reserved seed identity exists with different data; refusing to modify it.")

        workspace = db.scalar(select(Workspace).where(Workspace.slug == SEED_WORKSPACE_SLUG))
        workspace_created = workspace is None
        if workspace is None:
            workspace = Workspace(name=SEED_WORKSPACE_NAME, slug=SEED_WORKSPACE_SLUG)
            db.add(workspace)
            db.flush()
            created["workspaces"] = created.get("workspaces", 0) + 1
        elif workspace.name != SEED_WORKSPACE_NAME:
            raise RuntimeError("The reserved seed workspace slug is already in use; refusing to modify it.")
        else:
            created["workspaces"] = 0

        seed_marker = db.scalar(select(AuditEvent).where(
            AuditEvent.action == SEED_ACTION,
            AuditEvent.entity_type == "workspace",
            AuditEvent.entity_id == workspace.id,
        ))
        if not workspace_created and seed_marker is None:
            raise RuntimeError("The target workspace has no seed marker; refusing to modify an existing workspace.")

        membership = db.scalar(select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == user.id,
        ))
        if membership is None:
            db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="Admin"))
            db.flush()
            created["workspace_memberships"] = 1
        else:
            created["workspace_memberships"] = 0

        project = get_or_create(
            db,
            select(Project).where(
                Project.workspace_id == workspace.id,
                Project.slug == SEED_PROJECT_SLUG,
            ),
            lambda: Project(
                workspace_id=workspace.id,
                name=SEED_PROJECT_NAME,
                slug=SEED_PROJECT_SLUG,
                description="Synthetic development seed data; not production or customer information.",
            ),
            created,
            "projects",
        )
        if project.name != SEED_PROJECT_NAME:
            raise RuntimeError("The reserved seed project slug is already in use; refusing to modify it.")

        requirement_specs = [
            {
                "external_key": "SEED-SUB-001",
                "title": "Seeded example: Cancel a subscription before renewal",
                "description": (
                    "Synthetic development scenario. An account owner can cancel an active subscription before renewal. "
                    "Clarify whether access ends immediately or remains available through the paid term, and ensure no "
                    "renewal charge is created after cancellation."
                ),
            },
            {
                "external_key": "SEED-SUB-002",
                "title": "Seeded example: Align cancellation and billing cutoff",
                "description": (
                    "Synthetic development scenario. The billing rule refers to a 24-hour renewal cutoff while the "
                    "cancellation flow refers to the end of the paid term. Define one consistent cutoff and access "
                    "expiration rule across both behaviors."
                ),
            },
        ]
        requirements: dict[str, Requirement] = {}
        for spec in requirement_specs:
            matches = db.scalars(select(Requirement).where(
                Requirement.external_key == spec["external_key"],
            )).all()
            if matches:
                requirement = matches[0]
                if (
                    requirement.project_id != project.id
                    or requirement.title != spec["title"]
                ):
                    raise RuntimeError(
                        f"Reserved requirement key {spec['external_key']} is already in use; refusing to modify it."
                    )
                created["requirements"] = created.get("requirements", 0)
            else:
                requirement = Requirement(
                    workspace_id=workspace.id,
                    project_id=project.id,
                    external_key=spec["external_key"],
                    title=spec["title"],
                    description=spec["description"],
                    status="draft",
                    created_by=user.id,
                )
                db.add(requirement)
                db.flush()
                created["requirements"] = created.get("requirements", 0) + 1
            requirements[spec["external_key"]] = requirement

        primary_requirement = requirements["SEED-SUB-001"]
        related_requirement = requirements["SEED-SUB-002"]
        session = get_or_create(
            db,
            select(RISession).where(RISession.requirement_id == primary_requirement.id),
            lambda: RISession(
                workspace_id=workspace.id,
                project_id=project.id,
                requirement_id=primary_requirement.id,
                created_by=user.id,
                title="Seeded example: Subscription cancellation requirements",
                status="active",
            ),
            created,
            "ri_sessions",
        )

        seed_message = (
            "Seeded development prompt: Should cancellation stop access immediately, or preserve access through the current paid term?"
        )
        get_or_create(
            db,
            select(ChatMessage).where(
                ChatMessage.session_id == session.id,
                ChatMessage.role == "user",
                ChatMessage.content == seed_message,
            ),
            lambda: ChatMessage(session_id=session.id, role="user", content=seed_message),
            created,
            "ri_chat_messages",
        )

        criteria_specs = [
            (
                "Seeded example: Given cancellation is confirmed before renewal, when the next billing cycle begins, then no renewal charge is created.",
                "high",
            ),
            (
                "Seeded example: Given cancellation is confirmed during a paid term, when the account owner reviews the confirmation, then the access end date is stated.",
                "medium",
            ),
        ]
        criteria: list[AcceptanceCriterion] = []
        for text, priority in criteria_specs:
            criterion = get_or_create(
                db,
                select(AcceptanceCriterion).where(
                    AcceptanceCriterion.requirement_id == primary_requirement.id,
                    AcceptanceCriterion.text == text,
                ),
                lambda text=text, priority=priority: AcceptanceCriterion(
                    requirement_id=primary_requirement.id,
                    text=text,
                    status="draft",
                    priority=priority,
                ),
                created,
                "acceptance_criteria",
            )
            criteria.append(criterion)

        conflict_summary = (
            "Seeded example: Billing cutoff and cancellation effective-time rules may contradict one another."
        )
        get_or_create(
            db,
            select(Conflict).where(
                Conflict.requirement_id == primary_requirement.id,
                Conflict.summary == conflict_summary,
            ),
            lambda: Conflict(
                requirement_id=primary_requirement.id,
                related_requirement_id=related_requirement.id,
                summary=conflict_summary,
                severity="medium",
                recommendation=(
                    "Align the renewal cutoff, user-facing confirmation, and access-expiration rule before implementation."
                ),
                status="open",
            ),
            created,
            "conflicts",
        )

        for criterion in criteria:
            get_or_create(
                db,
                select(TraceabilityLink).where(
                    TraceabilityLink.requirement_id == primary_requirement.id,
                    TraceabilityLink.acceptance_criterion_id == criterion.id,
                ),
                lambda criterion=criterion: TraceabilityLink(
                    requirement_id=primary_requirement.id,
                    acceptance_criterion_id=criterion.id,
                ),
                created,
                "traceability_links",
            )

        if seed_marker is None:
            db.add(AuditEvent(
                actor_user_id=user.id,
                actor_name=SEED_USER_NAME,
                action=SEED_ACTION,
                entity_type="workspace",
                entity_id=workspace.id,
                details={"seed_key": SEED_KEY, "synthetic": True},
            ))
            created["audit_events"] = 1
        else:
            created["audit_events"] = 0

        db.commit()
        return {"seed_key": SEED_KEY, "workspace": SEED_WORKSPACE_NAME, "created": created}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    try:
        result = seed_development_data()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
