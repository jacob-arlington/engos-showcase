"""API and card-metric contract tests for persisted UAT sessions."""

import unittest
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import get_db
from app.models import (
    AcceptanceCriterion,
    AuditEvent,
    Project,
    Requirement,
    UATAssignment,
    UATSession,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.project_card_metrics import _metric_value, _workspace_metric_value
from app.schemas import Principal
from app.uat_api import router as uat_router


class UATWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, WorkspaceMembership.__table__,
            Requirement.__table__, AcceptanceCriterion.__table__, UATSession.__table__, UATAssignment.__table__, AuditEvent.__table__,
        ]
        for table in tables:
            table.create(self.engine)
        with Session(self.engine) as db:
            db.add_all([
                User(id="uat-qa-user", subject="dev:qa-lead", display_name="QA Lead", role="QA Lead"),
                User(id="uat-participant", subject="dev:business-user", display_name="Business Sponsor", role="Stakeholder"),
                User(id="uat-outsider", subject="dev:outsider", display_name="Outside User", role="Stakeholder"),
                User(id="uat-unassigned", subject="dev:unassigned", display_name="Unassigned Member", role="Stakeholder"),
                Workspace(id="uat-workspace", name="UAT Workspace", slug="uat-workspace"),
                Workspace(id="uat-outside-workspace", name="Outside Workspace", slug="uat-outside-workspace"),
            ])
            db.flush()
            db.add_all([
                Project(id="uat-project", workspace_id="uat-workspace", name="UAT Project", slug="uat-project"),
                Project(id="uat-other-project", workspace_id="uat-outside-workspace", name="Other Project", slug="other-project"),
                WorkspaceMembership(id="uat-membership-qa", workspace_id="uat-workspace", user_id="uat-qa-user", role="QA Lead"),
                WorkspaceMembership(id="uat-membership-participant", workspace_id="uat-workspace", user_id="uat-participant", role="Stakeholder"),
                WorkspaceMembership(id="uat-membership-unassigned", workspace_id="uat-workspace", user_id="uat-unassigned", role="Stakeholder"),
                WorkspaceMembership(id="uat-membership-outsider", workspace_id="uat-outside-workspace", user_id="uat-outsider", role="Stakeholder"),
            ])
            db.commit()

        self.principal = Principal(subject="dev:qa-lead", display_name="QA Lead", role="QA Lead")
        app = FastAPI()
        app.include_router(uat_router)
        app.dependency_overrides[current_principal] = lambda: self.principal

        def override_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        self.engine.dispose()

    def _create_session(
        self,
        *,
        assignee_ids: list[str] | None = None,
        requirement_id: str | None = None,
        due_on: str | None = "2026-10-15",
    ) -> dict:
        response = self.client.post(
            "/api/projects/uat-project/uat/sessions",
            json={
                "title": "Payment journey UAT",
                "due_on": due_on,
                "requirement_id": requirement_id,
                "assignee_user_ids": assignee_ids if assignee_ids is not None else ["uat-participant"],
            },
        )
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def test_workspace_administrator_roles_manage_uat_without_persona_escalation(self):
        for role in ('Administrator', 'Super Admin'):
            with Session(self.engine) as db:
                db.get(WorkspaceMembership, 'uat-membership-qa').role = role
                db.commit()
            self.assertTrue(self.client.get('/api/projects/uat-project/uat/members').json()['can_manage'])
            self._create_session()
        with Session(self.engine) as db:
            db.get(WorkspaceMembership, 'uat-membership-qa').role = 'QA Engineer'
            db.commit()
        self.principal = Principal(subject='dev:qa-lead', display_name='QA Lead', role='Super Admin')
        response = self.client.post('/api/projects/uat-project/uat/sessions', json={
            'title': 'Denied test', 'assignee_user_ids': []})
        self.assertEqual(403, response.status_code)

    def test_uat_readiness_uses_explicit_persisted_setup_evidence_in_project_and_workspace(self) -> None:
        with Session(self.engine) as db:
            requirement = Requirement(
                id="uat-readiness-ready-requirement",
                workspace_id="uat-workspace",
                project_id="uat-project",
                title="Ready requirement",
                description="Persisted acceptance criteria are approved.",
                created_by="uat-qa-user",
            )
            incomplete_requirement = Requirement(
                id="uat-readiness-incomplete-requirement",
                workspace_id="uat-workspace",
                project_id="uat-project",
                title="Incomplete requirement",
                description="No approved acceptance criteria exist.",
                created_by="uat-qa-user",
            )
            db.add_all([
                requirement,
                incomplete_requirement,
                AcceptanceCriterion(
                    id="uat-readiness-approved-ac",
                    requirement_id=requirement.id,
                    text="A valid payment is accepted.",
                    status="approved",
                    approved_at=datetime.now(timezone.utc),
                ),
            ])
            db.commit()

        with Session(self.engine) as db:
            no_sessions = _metric_value(db, db.get(Project, "uat-project"), "UAT Readiness", [])
            self.assertEqual("N/A", no_sessions["metric"]["value"])

        self._create_session(requirement_id="uat-readiness-ready-requirement")
        incomplete = self.client.post(
            "/api/projects/uat-project/uat/sessions",
            json={
                "title": "Incomplete UAT setup",
                "requirement_id": "uat-readiness-incomplete-requirement",
                "due_on": None,
                "assignee_user_ids": [],
            },
        )
        self.assertEqual(201, incomplete.status_code, incomplete.text)

        with Session(self.engine) as db:
            project_metric = _metric_value(db, db.get(Project, "uat-project"), "UAT Readiness", [])
            workspace_metric = _workspace_metric_value(db, db.get(Workspace, "uat-workspace"), "UAT Readiness")

        self.assertEqual("50%", project_metric["metric"]["value"])
        self.assertEqual(project_metric["metric"], workspace_metric["metric"])
        self.assertEqual("persisted_uat_session_setup_evidence", project_metric["provenance"]["source"])
        self.assertIn({"label": "Active sessions meeting setup checks", "value": "1 / 2"}, project_metric["details"])
        self.assertIn({"label": "Sessions missing approved criteria", "value": "1"}, project_metric["details"])
        self.assertIn({"label": "Sessions without assigned participants", "value": "1"}, project_metric["details"])
        self.assertIn({"label": "Sessions missing a due date", "value": "1"}, project_metric["details"])
        self.assertIn("does not measure scenario generation, participant training, or execution", project_metric["description"])

    def test_assigned_participant_records_result_and_signoff_and_cards_use_it(self) -> None:
        with Session(self.engine) as db:
            no_sessions = _metric_value(db, db.get(Project, "uat-project"), "UAT Sessions", [])
            self.assertEqual("N/A", no_sessions["metric"]["value"])
            self.assertIn("No persisted UAT sessions", no_sessions["description"])

        created = self._create_session()
        session_id = created["id"]
        assignment = created["assignments"][0]
        assignment_id = assignment["id"]
        self.assertEqual("active", created["status"])
        self.assertEqual("not_started", assignment["execution_status"])
        self.assertTrue(created["can_manage"])

        with Session(self.engine) as db:
            project = db.get(Project, "uat-project")
            workspace = db.get(Workspace, "uat-workspace")
            project_sessions = _metric_value(db, project, "UAT Sessions", [])
            workspace_sessions = _workspace_metric_value(db, workspace, "UAT Sessions")
            project_signoffs = _metric_value(db, project, "UAT Results & Sign-off", [])
            self.assertEqual("1", project_sessions["metric"]["value"])
            self.assertEqual("1", workspace_sessions["metric"]["value"])
            self.assertIn({"label": "Users assigned", "value": "1"}, project_sessions["details"])
            self.assertEqual(session_id, project_sessions["uat_sessions"][0]["id"])
            self.assertEqual(1, project_sessions["uat_sessions"][0]["assignment_count"])
            self.assertEqual("0", project_signoffs["metric"]["value"])
            self.assertIn({"label": "Pending", "value": "1"}, project_signoffs["details"])

        self.principal = Principal(subject="dev:business-user", display_name="Business Sponsor", role="Stakeholder")
        premature_signoff = self.client.post(
            f"/api/uat/assignments/{assignment_id}/sign-off",
            json={"decision": "approved", "comment": "Reviewed"},
        )
        self.assertEqual(409, premature_signoff.status_code)

        execution = self.client.patch(
            f"/api/uat/assignments/{assignment_id}/execution",
            json={"execution_status": "passed", "notes": "Verified the linked UAT scenarios."},
        )
        self.assertEqual(200, execution.status_code, execution.text)
        self.assertEqual("passed", execution.json()["execution_status"])
        self.assertIn("Verified the linked UAT scenarios.", execution.json()["execution_notes"])

        signed_off = self.client.post(
            f"/api/uat/assignments/{assignment_id}/sign-off",
            json={"decision": "approved", "comment": "Business acceptance recorded."},
        )
        self.assertEqual(200, signed_off.status_code, signed_off.text)
        self.assertEqual("completed", signed_off.json()["status"])
        self.assertEqual("approved", signed_off.json()["assignments"][0]["signoff_decision"])
        self.assertIsNotNone(signed_off.json()["assignments"][0]["signed_off_at"])

        with Session(self.engine) as db:
            project = db.get(Project, "uat-project")
            workspace = db.get(Workspace, "uat-workspace")
            signoffs = _metric_value(db, project, "UAT Results & Sign-off", [])
            workspace_signoffs = _workspace_metric_value(db, workspace, "UAT Results & Sign-off")
            self.assertEqual("1", signoffs["metric"]["value"])
            self.assertEqual("1", workspace_signoffs["metric"]["value"])
            self.assertIn({"label": "Approved", "value": "1"}, signoffs["details"])
            self.assertIn({"label": "Rejected", "value": "0"}, signoffs["details"])
            self.assertIn({"label": "Sign-off progress", "value": "100%"}, signoffs["details"])
            self.assertIn({"label": "Approver", "value": "Business Sponsor"}, signoffs["details"])
            self.assertEqual("completed", db.scalar(select(UATSession).where(UATSession.id == session_id)).status)
            audit_actions = set(db.scalars(select(AuditEvent.action)).all())
            self.assertTrue({"uat.session.created", "uat.assignment.execution_recorded", "uat.assignment.signed_off", "uat.session.completed"}.issubset(audit_actions))

    def test_uat_management_assignment_and_signoff_authorization_fail_closed(self) -> None:
        self.principal = Principal(subject="dev:business-user", display_name="Business Sponsor", role="Stakeholder")
        denied_create = self.client.post(
            "/api/projects/uat-project/uat/sessions",
            json={"title": "Unauthorized UAT", "assignee_user_ids": []},
        )
        self.assertEqual(403, denied_create.status_code)

        self.principal = Principal(subject="dev:qa-lead", display_name="QA Lead", role="QA Lead")
        invalid_participant = self.client.post(
            "/api/projects/uat-project/uat/sessions",
            json={"title": "Invalid participant", "assignee_user_ids": ["uat-outsider"]},
        )
        self.assertEqual(422, invalid_participant.status_code)

        created = self._create_session()
        assignment_id = created["assignments"][0]["id"]
        self.principal = Principal(subject="dev:unassigned", display_name="Unassigned Member", role="Stakeholder")
        denied_result = self.client.patch(
            f"/api/uat/assignments/{assignment_id}/execution",
            json={"execution_status": "failed", "notes": "Not assigned"},
        )
        denied_signoff = self.client.post(
            f"/api/uat/assignments/{assignment_id}/sign-off",
            json={"decision": "rejected"},
        )
        self.assertEqual(403, denied_result.status_code)
        self.assertEqual(403, denied_signoff.status_code)

        self.principal = Principal(subject="dev:business-user", display_name="Business Sponsor", role="Stakeholder")
        failed = self.client.patch(
            f"/api/uat/assignments/{assignment_id}/execution",
            json={"execution_status": "failed", "notes": "One acceptance scenario failed."},
        )
        self.assertEqual(200, failed.status_code)
        cannot_approve = self.client.post(
            f"/api/uat/assignments/{assignment_id}/sign-off",
            json={"decision": "approved"},
        )
        self.assertEqual(409, cannot_approve.status_code)
        rejected = self.client.post(
            f"/api/uat/assignments/{assignment_id}/sign-off",
            json={"decision": "rejected", "comment": "Acceptance condition did not pass."},
        )
        self.assertEqual(200, rejected.status_code, rejected.text)
        self.assertEqual("rejected", rejected.json()["assignments"][0]["signoff_decision"])

    def test_business_validation_uses_latest_requirement_linked_uat_in_project_and_workspace(self) -> None:
        now = datetime.now(timezone.utc)
        with Session(self.engine) as db:
            requirements = [
                Requirement(
                    id="uat-validation-req-one", workspace_id="uat-workspace", project_id="uat-project",
                    title="First validated requirement", description="", created_by="uat-qa-user",
                ),
                Requirement(
                    id="uat-validation-req-two", workspace_id="uat-workspace", project_id="uat-project",
                    title="Requirement awaiting UAT", description="", created_by="uat-qa-user",
                ),
                Requirement(
                    id="uat-validation-outside-req", workspace_id="uat-outside-workspace", project_id="uat-other-project",
                    title="Outside requirement", description="", created_by="uat-outsider",
                ),
            ]
            db.add_all(requirements)
            db.flush()
            db.add_all([
                UATSession(
                    id="uat-validation-first-session", workspace_id="uat-workspace", project_id="uat-project",
                    requirement_id="uat-validation-req-one", title="First attempt", status="completed",
                    created_by="uat-qa-user", created_at=now - timedelta(days=1),
                ),
                UATAssignment(
                    id="uat-validation-first-assignment", session_id="uat-validation-first-session",
                    user_id="uat-participant", assigned_by="uat-qa-user", execution_status="passed",
                    signoff_decision="approved", executed_at=now - timedelta(days=1), signed_off_at=now - timedelta(days=1),
                ),
                UATSession(
                    id="uat-validation-outside-session", workspace_id="uat-outside-workspace", project_id="uat-other-project",
                    requirement_id="uat-validation-outside-req", title="Outside attempt", status="completed",
                    created_by="uat-outsider", created_at=now,
                ),
                UATAssignment(
                    id="uat-validation-outside-assignment", session_id="uat-validation-outside-session",
                    user_id="uat-outsider", assigned_by="uat-outsider", execution_status="passed",
                    signoff_decision="approved", executed_at=now, signed_off_at=now,
                ),
            ])
            db.commit()

            project_card = _metric_value(db, db.get(Project, "uat-project"), "Business Validation", [])
            workspace_card = _workspace_metric_value(db, db.get(Workspace, "uat-workspace"), "Business Validation")
            self.assertEqual("50%", project_card["metric"]["value"])
            self.assertEqual("50%", workspace_card["metric"]["value"])
            self.assertEqual("1 of 2 requirements validated by UAT", project_card["metric"]["label"])
            self.assertIn({"label": "Requirements without linked UAT", "value": "1"}, project_card["details"])
            self.assertEqual("requirement_linked_uat_sessions_and_approved_participant_results", project_card["provenance"]["source"])
            self.assertEqual("workspace_requirement_linked_uat_sessions_and_approved_participant_results", workspace_card["provenance"]["source"])

            db.add_all([
                UATSession(
                    id="uat-validation-latest-session", workspace_id="uat-workspace", project_id="uat-project",
                    requirement_id="uat-validation-req-one", title="Latest rejected attempt", status="completed",
                    created_by="uat-qa-user", created_at=now + timedelta(seconds=1),
                ),
                UATAssignment(
                    id="uat-validation-latest-assignment", session_id="uat-validation-latest-session",
                    user_id="uat-participant", assigned_by="uat-qa-user", execution_status="passed",
                    signoff_decision="rejected", executed_at=now + timedelta(seconds=1), signed_off_at=now + timedelta(seconds=1),
                ),
            ])
            db.commit()
            latest_attempt_card = _metric_value(db, db.get(Project, "uat-project"), "Business Validation", [])

        self.assertEqual("0%", latest_attempt_card["metric"]["value"])
        self.assertIn({"label": "Requirements with failed, blocked, or rejected UAT", "value": "1"}, latest_attempt_card["details"])

    def test_uat_member_listing_is_project_scoped_and_does_not_return_emails(self) -> None:
        self.principal = Principal(subject="dev:qa-lead", display_name="QA Lead", email="qa@example.invalid", role="QA Lead")
        response = self.client.get("/api/projects/uat-project/uat/members")
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.json()["can_manage"])
        members = response.json()["members"]
        self.assertEqual({"uat-participant", "uat-qa-user", "uat-unassigned"}, {member["id"] for member in members})
        self.assertNotIn("email", str(members).casefold())
        self.assertNotIn("example.invalid", str(members))

        self.principal = Principal(subject="dev:outsider", display_name="Outside User", role="Stakeholder")
        hidden_project = self.client.get("/api/projects/uat-project/uat/members")
        self.assertEqual(404, hidden_project.status_code)


if __name__ == "__main__":
    unittest.main()
