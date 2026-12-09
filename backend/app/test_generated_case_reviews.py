from __future__ import annotations

import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import router
from app.auth import current_principal
from app.database import Base, get_db
from app.models import (
    AcceptanceCriterion,
    AnalysisRun,
    AuditEvent,
    Conflict,
    GeneratedTestCase,
    GeneratedTestCaseAssignment,
    GeneratedTestCaseReview,
    Project,
    Requirement,
    RISession,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.schemas import Principal
from app.test_generation import TEST_GENERATION_VERSION, test_case_source_fingerprint


class GeneratedCaseReviewApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine, tables=[
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__, Conflict.__table__, AcceptanceCriterion.__table__,
            GeneratedTestCase.__table__, GeneratedTestCaseAssignment.__table__, GeneratedTestCaseReview.__table__, AuditEvent.__table__,
        ])
        self.db_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.principal = Principal(subject="case-reviewer", display_name="Case Reviewer", role="QA Engineer")
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[current_principal] = lambda: self.principal

        def override_db():
            with self.db_factory() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)
        self._seed()

    def tearDown(self) -> None:
        self.client.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _seed(self) -> None:
        with self.db_factory() as db:
            user = User(id="case-reviewer-id", subject="case-reviewer", display_name="Case Reviewer", role="QA Engineer")
            workspace = Workspace(id="case-review-workspace", name="Case Review", slug="case-review")
            project = Project(id="case-review-project", workspace_id=workspace.id, name="Case Review Project", slug="case-review-project")
            requirement = Requirement(
                id="case-review-requirement", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, title="Sign in", description="Users can authenticate with valid credentials.",
            )
            db.add_all([user, workspace, project, requirement])
            db.flush()
            session = RISession(
                id="case-review-session", workspace_id=workspace.id, project_id=project.id,
                requirement_id=requirement.id, created_by=user.id, title=requirement.title,
            )
            run = AnalysisRun(
                id="case-review-run", session_id=session.id, requirement_id=requirement.id, status="completed",
                result={"test_generation_version": TEST_GENERATION_VERSION, "generated_test_case_count": 1},
            )
            db.add_all([session, run, WorkspaceMembership(
                id="case-review-membership", workspace_id=workspace.id, user_id=user.id, role="QA Engineer",
            )])
            db.flush()
            criterion = AcceptanceCriterion(
                id="case-review-criterion", requirement_id=requirement.id, analysis_run_id=run.id,
                text="Given a valid user, when they sign in, then access is granted.", status="approved",
            )
            db.add(criterion)
            db.flush()
            db.add(GeneratedTestCase(
                id="case-review-test-case", workspace_id=workspace.id, project_id=project.id,
                requirement_id=requirement.id, acceptance_criterion_id=criterion.id, analysis_run_id=run.id,
                generation_version=TEST_GENERATION_VERSION, generation_model="test-model",
                source_fingerprint=test_case_source_fingerprint(requirement.title, requirement.description, criterion.text),
                title="Valid user can sign in", test_type="functional", steps_json=["Submit valid credentials"],
                expected_result="The user is authenticated.", status="draft",
            ))
            db.commit()

    def test_stale_archive_and_restore_require_lead_scope_and_preserve_review_history(self) -> None:
        review = self.client.post('/api/ri/test-cases/case-review-test-case/reviews', json={'decision':'needs_changes','comment':'Review later'})
        self.assertEqual(201, review.status_code)
        with self.db_factory() as db:
            requirement = db.get(Requirement, 'case-review-requirement')
            requirement.description = 'The requirement changed.'
            criterion = db.get(AcceptanceCriterion, 'case-review-criterion')
            fingerprint = test_case_source_fingerprint(requirement.title, requirement.description, criterion.text)
            db.commit()
        path = '/api/ri/test-cases/case-review-test-case'
        self.assertEqual(403, self.client.post(f'{path}/archive-stale', json={'source_fingerprint':fingerprint}).status_code)
        with self.db_factory() as db:
            db.get(WorkspaceMembership, 'case-review-membership').role = 'QA Lead'
            db.commit()
        listing = '/api/projects/case-review-project/ri/archived-stale-tests'
        self.assertTrue(self.client.get(listing).json()['can_manage'])
        self.assertEqual(409, self.client.post(f'{path}/archive-stale', json={'source_fingerprint':'0'*64}).status_code)
        archived = self.client.post(f'{path}/archive-stale', json={'source_fingerprint':fingerprint})
        self.assertEqual(200, archived.status_code)
        self.assertEqual('archived', archived.json()['status'])
        self.assertEqual(409, self.client.post(f'{path}/archive-stale', json={'source_fingerprint':fingerprint}).status_code)
        self.assertEqual(['case-review-test-case'], [item['id'] for item in self.client.get(listing).json()['items']])
        self.assertEqual(['case-review-test-case'], [item['id'] for item in self.client.get('/api/workspaces/case-review-workspace/ri/archived-stale-tests').json()['items']])
        restored = self.client.post(f'{path}/restore-stale')
        self.assertEqual(200, restored.status_code)
        self.assertEqual('draft', restored.json()['status'])
        self.assertEqual(409, self.client.post(f'{path}/restore-stale').status_code)
        self.assertEqual([], self.client.get(listing).json()['items'])
        with self.db_factory() as db:
            self.assertEqual(1, len(db.scalars(select(GeneratedTestCaseReview)).all()))
            events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == 'case-review-test-case')).all()
            actions = [event.action for event in events]
            self.assertIn('ri.generated_case.stale_archived', actions)
            self.assertIn('ri.generated_case.stale_restored', actions)
            self.assertNotIn(fingerprint, str([event.details for event in events]))
        self.principal = Principal(subject='outside-user',display_name='Outside',role='Admin')
        self.assertEqual(404, self.client.get(listing).status_code)
        self.assertEqual(404, self.client.post(f'{path}/archive-stale',json={'source_fingerprint':fingerprint}).status_code)

    def test_archive_rejects_current_or_broken_source(self) -> None:
        with self.db_factory() as db:
            db.get(WorkspaceMembership, 'case-review-membership').role = 'Admin'
            requirement = db.get(Requirement, 'case-review-requirement')
            criterion = db.get(AcceptanceCriterion, 'case-review-criterion')
            fingerprint = test_case_source_fingerprint(requirement.title, requirement.description, criterion.text)
            db.commit()
        path = '/api/ri/test-cases/case-review-test-case/archive-stale'
        self.assertEqual(409, self.client.post(path,json={'source_fingerprint':fingerprint}).status_code)
        self.assertEqual(422, self.client.post(path,json={'source_fingerprint':'invalid'}).status_code)
        with self.db_factory() as db:
            db.get(AnalysisRun,'case-review-run').status='failed'
            db.commit()
        self.assertEqual(409, self.client.post(path,json={'source_fingerprint':fingerprint}).status_code)

    def test_generated_case_reviews_are_role_checked_persisted_and_invalidated_by_source_drift(self) -> None:
        detail = self.client.get("/api/ri/sessions/case-review-session")
        self.assertEqual(200, detail.status_code)
        payload = detail.json()
        self.assertTrue(payload["can_review_generated_test_cases"])
        self.assertFalse(payload["can_approve_generated_test_cases"])
        case = payload["generated_test_cases"][0]
        self.assertEqual("Valid user can sign in", case["title"])
        self.assertFalse(case["stale"])
        self.assertIsNone(case["review"])

        project_queue = self.client.get("/api/projects/case-review-project/ri/test-cases")
        workspace_queue = self.client.get("/api/workspaces/case-review-workspace/ri/test-cases")
        self.assertEqual(200, project_queue.status_code)
        self.assertEqual(200, workspace_queue.status_code)
        self.assertEqual(["case-review-test-case"], [item["id"] for item in project_queue.json()["generated_test_cases"]])
        self.assertEqual(["case-review-test-case"], [item["id"] for item in workspace_queue.json()["generated_test_cases"]])
        self.assertEqual("Given a valid user, when they sign in, then access is granted.", project_queue.json()["generated_test_cases"][0]["acceptance_criterion_text"])

        forbidden = self.client.post(
            "/api/ri/test-cases/case-review-test-case/reviews",
            json={"decision": "approved", "comment": "Ready"},
        )
        self.assertEqual(403, forbidden.status_code)

        requested_changes = self.client.post(
            "/api/ri/test-cases/case-review-test-case/reviews",
            json={"decision": "needs_changes", "comment": "Add the invalid-password case."},
        )
        self.assertEqual(201, requested_changes.status_code)
        self.assertEqual("needs_changes", requested_changes.json()["review"]["decision"])
        self.assertTrue(requested_changes.json()["review"]["is_current"])

        with self.db_factory() as db:
            membership = db.get(WorkspaceMembership, "case-review-membership")
            membership.role = "QA Lead"
            db.commit()
        self.principal = Principal(subject="case-reviewer", display_name="Case Reviewer", role="QA Lead")

        approved = self.client.post(
            "/api/ri/test-cases/case-review-test-case/reviews",
            json={"decision": "approved", "comment": "Verified against the acceptance criterion."},
        )
        self.assertEqual(201, approved.status_code)
        self.assertEqual("approved", approved.json()["review"]["decision"])

        final_decision = self.client.post(
            "/api/ri/test-cases/case-review-test-case/reviews",
            json={"decision": "rejected", "comment": "Replace this case."},
        )
        self.assertEqual(409, final_decision.status_code)

        with self.db_factory() as db:
            requirement = db.get(Requirement, "case-review-requirement")
            requirement.description = "Users can authenticate with valid credentials and MFA."
            db.commit()

        changed_detail = self.client.get("/api/ri/sessions/case-review-session").json()
        stale_case = changed_detail["generated_test_cases"][0]
        self.assertTrue(stale_case["stale"])
        self.assertFalse(stale_case["review"]["is_current"])
        stale_review = self.client.post(
            "/api/ri/test-cases/case-review-test-case/reviews",
            json={"decision": "needs_changes", "comment": "Regenerate from the changed requirement."},
        )
        self.assertEqual(409, stale_review.status_code)

        with self.db_factory() as db:
            reviews = db.scalars(select(GeneratedTestCaseReview)).all()
            self.assertEqual({"needs_changes", "approved"}, {review.decision for review in reviews})
            audit = db.scalars(select(AuditEvent).where(AuditEvent.action == "ri.test_case.reviewed")).all()
            self.assertEqual(2, len(audit))

    def test_generated_case_assignments_are_qa_lead_gated_workspace_scoped_and_source_bound(self) -> None:
        queue = self.client.get("/api/projects/case-review-project/ri/test-cases")
        self.assertEqual(200, queue.status_code)
        self.assertFalse(queue.json()["can_assign_generated_test_cases"])
        self.assertEqual([], queue.json()["assignable_reviewers"])
        self.assertIsNone(queue.json()["generated_test_cases"][0]["assignment"])

        missing_assignee = self.client.post(
            "/api/ri/test-cases/case-review-test-case/assignments",
            json={},
        )
        self.assertEqual(422, missing_assignee.status_code)

        forbidden = self.client.post(
            "/api/ri/test-cases/case-review-test-case/assignments",
            json={"assigned_user_id": "case-review-qa-user"},
        )
        self.assertEqual(403, forbidden.status_code)

        with self.db_factory() as db:
            lead_membership = db.get(WorkspaceMembership, "case-review-membership")
            lead_membership.role = "QA Lead"
            qa_engineer = User(
                id="case-review-qa-user", subject="case-review-qa-user",
                display_name="Assigned QA Engineer", role="QA Engineer",
            )
            db.add(qa_engineer)
            db.flush()
            db.add(WorkspaceMembership(
                id="case-review-qa-membership", workspace_id="case-review-workspace",
                user_id=qa_engineer.id, role="QA Engineer",
            ))
            db.commit()
        self.principal = Principal(subject="case-reviewer", display_name="Case Reviewer", role="QA Lead")

        available = self.client.get("/api/projects/case-review-project/ri/test-cases").json()
        self.assertTrue(available["can_assign_generated_test_cases"])
        self.assertEqual(["case-review-qa-user", "case-reviewer-id"], [item["id"] for item in available["assignable_reviewers"]])

        assigned = self.client.post(
            "/api/ri/test-cases/case-review-test-case/assignments",
            json={"assigned_user_id": "case-review-qa-user"},
        )
        self.assertEqual(201, assigned.status_code)
        self.assertTrue(assigned.json()["assignment"]["is_current"])
        self.assertEqual("Assigned QA Engineer", assigned.json()["assignment"]["assigned_user_name"])

        refreshed = self.client.get("/api/projects/case-review-project/ri/test-cases").json()
        case = refreshed["generated_test_cases"][0]
        self.assertEqual("case-review-qa-user", case["assignment"]["assigned_user_id"])
        self.assertEqual("Assigned QA Engineer", case["assignment"]["assigned_user_name"])

        with self.db_factory() as db:
            db.get(WorkspaceMembership, "case-review-membership").role = "QA Engineer"
            db.commit()
        self.principal = Principal(subject="case-reviewer", display_name="Case Reviewer", role="QA Engineer")
        other_reviewer = self.client.post(
            "/api/ri/test-cases/case-review-test-case/reviews",
            json={"decision": "needs_changes", "comment": "Not assigned to me."},
        )
        self.assertEqual(403, other_reviewer.status_code)

        self.principal = Principal(subject="case-review-qa-user", display_name="Assigned QA Engineer", role="QA Engineer")
        assigned_reviewer_decision = self.client.post(
            "/api/ri/test-cases/case-review-test-case/reviews",
            json={"decision": "needs_changes", "comment": "The assigned reviewer checked this draft."},
        )
        self.assertEqual(201, assigned_reviewer_decision.status_code)

        with self.db_factory() as db:
            db.get(WorkspaceMembership, "case-review-membership").role = "QA Lead"
            db.commit()
        self.principal = Principal(subject="case-reviewer", display_name="Case Reviewer", role="QA Lead")

        unassigned = self.client.post(
            "/api/ri/test-cases/case-review-test-case/assignments",
            json={"assigned_user_id": None},
        )
        self.assertEqual(201, unassigned.status_code)
        self.assertEqual("unassigned", unassigned.json()["assignment"]["action"])
        self.assertIsNone(unassigned.json()["assignment"]["assigned_user_id"])

        invalid_reviewer = self.client.post(
            "/api/ri/test-cases/case-review-test-case/assignments",
            json={"assigned_user_id": "not-a-workspace-reviewer"},
        )
        self.assertEqual(404, invalid_reviewer.status_code)

        with self.db_factory() as db:
            requirement = db.get(Requirement, "case-review-requirement")
            requirement.description = "Users can authenticate with valid credentials and MFA."
            db.commit()
        stale_queue = self.client.get("/api/projects/case-review-project/ri/test-cases").json()
        self.assertTrue(stale_queue["generated_test_cases"][0]["stale"])
        self.assertFalse(stale_queue["generated_test_cases"][0]["assignment"]["is_current"])
        stale_assignment = self.client.post(
            "/api/ri/test-cases/case-review-test-case/assignments",
            json={"assigned_user_id": "case-review-qa-user"},
        )
        self.assertEqual(409, stale_assignment.status_code)

        with self.db_factory() as db:
            assignments = db.scalars(select(GeneratedTestCaseAssignment)).all()
            self.assertEqual(["assigned", "unassigned"], [item.action for item in assignments])
            audit = db.scalars(select(AuditEvent).where(AuditEvent.action == "ri.test_case.assigned")).all()
            self.assertEqual(1, len(audit))
            unassign_audit = db.scalars(select(AuditEvent).where(AuditEvent.action == "ri.test_case.unassigned")).all()
            self.assertEqual(1, len(unassign_audit))


if __name__ == "__main__":
    unittest.main()
