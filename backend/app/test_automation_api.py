from __future__ import annotations

import hashlib
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import router as ri_router
from app.auth import current_principal
from app.automation_api import router as automation_router
from app.database import Base, get_db
from app.generated_case_review import generated_test_case_review_fingerprint
from app.models import (
    AcceptanceCriterion,
    AgentTaskRun,
    AnalysisRun,
    AuditEvent,
    AutomationExecutionLink,
    EvidenceArtifact,
    GeneratedAutomationArtifact,
    GeneratedAutomationArtifactAssignment,
    GeneratedAutomationArtifactReview,
    GeneratedTestCase,
    GeneratedTestCaseAssignment,
    GeneratedTestCaseReview,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    LLMUsageEvent,
    PlatformCredentialConfig,
    Project,
    Requirement,
    RISession,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.provider import ProviderUsage
from app.project_card_metrics import _metric_value, _workspace_metric_value
from app.schemas import Principal
from app.test_generation import TEST_GENERATION_VERSION, test_case_source_fingerprint


class AutomationArtifactApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__, AcceptanceCriterion.__table__,
            GeneratedTestCase.__table__, GeneratedTestCaseAssignment.__table__, GeneratedTestCaseReview.__table__, GeneratedAutomationArtifact.__table__,
            GeneratedAutomationArtifactAssignment.__table__, GeneratedAutomationArtifactReview.__table__,
            EvidenceArtifact.__table__, AutomationExecutionLink.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
            AuditEvent.__table__, LLMUsageEvent.__table__, PlatformCredentialConfig.__table__,
            AgentTaskRun.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=self.tables)
        self.db_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.principal = Principal(subject="automation-qa-lead", display_name="Automation QA Lead", role="QA Lead")
        app = FastAPI()
        app.include_router(ri_router)
        app.include_router(automation_router)
        app.dependency_overrides[current_principal] = lambda: self.principal

        def override_db():
            with self.db_factory() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)
        self._seed()

    def tearDown(self) -> None:
        self.client.close()
        Base.metadata.drop_all(self.engine, tables=self.tables)
        self.engine.dispose()

    def _seed(self) -> None:
        with self.db_factory() as db:
            user = User(
                id="automation-user", subject=self.principal.subject, email="qa@example.test",
                display_name=self.principal.display_name, role=self.principal.role,
            )
            reviewer = User(
                id="automation-reviewer", subject="automation-reviewer", email="reviewer@example.test",
                display_name="Assigned QA Reviewer", role="QA Engineer", is_active=True,
            )
            other_reviewer = User(
                id="automation-other-reviewer", subject="automation-other-reviewer", email="other-reviewer@example.test",
                display_name="Other QA Reviewer", role="QA Engineer", is_active=True,
            )
            workspace = Workspace(id="automation-workspace", name="Automation", slug="automation")
            project = Project(
                id="automation-project", workspace_id=workspace.id, name="Automation Project", slug="automation-project",
                configuration={
                    "testFrameworks": ["Playwright"],
                    "testFrameworkLanguages": {"Playwright": "TypeScript"},
                },
            )
            requirement = Requirement(
                id="automation-requirement", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, title="Account sign-in", description="A user can sign in with an active account.",
            )
            db.add_all([user, reviewer, other_reviewer, workspace, project, requirement])
            db.flush()
            session = RISession(
                id="automation-session", workspace_id=workspace.id, project_id=project.id,
                requirement_id=requirement.id, created_by=user.id, title=requirement.title,
            )
            run = AnalysisRun(
                id="automation-run", session_id=session.id, requirement_id=requirement.id, status="completed",
                result={"test_generation_version": TEST_GENERATION_VERSION, "generated_test_case_count": 1},
            )
            membership = WorkspaceMembership(
                id="automation-membership", workspace_id=workspace.id, user_id=user.id, role="QA Lead",
            )
            reviewer_membership = WorkspaceMembership(
                id="automation-reviewer-membership", workspace_id=workspace.id,
                user_id=reviewer.id, role="QA Engineer",
            )
            other_reviewer_membership = WorkspaceMembership(
                id="automation-other-reviewer-membership", workspace_id=workspace.id,
                user_id=other_reviewer.id, role="QA Engineer",
            )
            db.add_all([session, run, membership, reviewer_membership, other_reviewer_membership])
            db.flush()
            criterion = AcceptanceCriterion(
                id="automation-criterion", requirement_id=requirement.id, analysis_run_id=run.id,
                text="Given an active account, when the user signs in, then access is granted.", status="approved",
            )
            db.add(criterion)
            db.flush()
            case = GeneratedTestCase(
                id="automation-test-case", workspace_id=workspace.id, project_id=project.id,
                requirement_id=requirement.id, acceptance_criterion_id=criterion.id, analysis_run_id=run.id,
                generation_version=TEST_GENERATION_VERSION, generation_model="configured-model",
                source_fingerprint=test_case_source_fingerprint(requirement.title, requirement.description, criterion.text),
                title="Active account signs in", test_type="functional", steps_json=["Submit active account credentials"],
                expected_result="The account is authenticated.", status="draft",
            )
            db.add(case)
            db.flush()
            case_fingerprint = generated_test_case_review_fingerprint(case, case.source_fingerprint)
            db.add(GeneratedTestCaseReview(
                workspace_id=workspace.id, project_id=project.id, test_case_id=case.id,
                reviewer_id=user.id, reviewer_name=user.display_name, review_fingerprint=case_fingerprint,
                decision="approved", comment="Reviewed against the current criterion.",
            ))
            self.case_key = hashlib.sha256(b"tests.auth\0test_sign_in").hexdigest()
            db.add(EvidenceArtifact(
                id="automation-junit", workspace_id=workspace.id, project_id=project.id, uploaded_by=user.id,
                artifact_format="junit", kind="test_result", file_name="run.xml", sha256="a" * 64,
                byte_size=300,
                summary_json={
                    "test_cases_truncated": 0,
                    "test_cases_recorded": 1,
                    "test_cases": [{
                        "case_key": self.case_key, "classname": "tests.auth", "name": "test_sign_in", "outcome": "passed",
                    }],
                },
            ))
            db.commit()

    def _queue_artifact(self) -> str:
        with patch("app.automation_api.generate_automation_artifact.delay") as dispatch:
            response = self.client.post(
                "/api/ri/test-cases/automation-test-case/automation-artifacts",
                json={"framework": "Playwright", "language": "TypeScript"},
            )
        self.assertEqual(202, response.status_code, response.text)
        dispatch.assert_called_once()
        return response.json()["id"]

    def _generate_draft(self) -> str:
        artifact_id = self._queue_artifact()
        from app.worker import generate_automation_artifact

        with (
            patch("app.worker.SessionLocal", self.db_factory),
            patch(
                "app.worker.complete_json_with_usage",
                return_value=(
                    {
                        "filename": "sign-in.ts",
                        "code": "test('sign in', async ({ page }) => { /* TODO */ });",
                        "missing_context": [],
                    },
                    ProviderUsage(12, 20, 32, "reported"),
                ),
            ),
        ):
            generated = generate_automation_artifact(artifact_id)
        self.assertEqual("draft", generated["status"])
        return artifact_id

    def test_automation_review_assignment_is_scoped_and_enforced(self) -> None:
        artifact_id = self._generate_draft()
        assigned = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/assignments",
            json={"assigned_user_id": "automation-reviewer"},
        )
        self.assertEqual(201, assigned.status_code, assigned.text)

        queue = self.client.get("/api/projects/automation-project/automation-artifacts")
        self.assertEqual(200, queue.status_code)
        queue_data = queue.json()
        self.assertTrue(queue_data["can_assign"])
        self.assertIn("automation-reviewer", {item["id"] for item in queue_data["reviewers"]})
        artifact = queue_data["automation_artifacts"][0]
        self.assertEqual("automation-reviewer", artifact["assignment"]["assigned_to_user_id"])
        self.assertTrue(artifact["assignment"]["is_current"])

        self.principal = Principal(
            subject="automation-other-reviewer", display_name="Other QA Reviewer", role="QA Engineer",
        )
        denied_assignment = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/assignments",
            json={"assigned_user_id": "automation-other-reviewer"},
        )
        self.assertEqual(403, denied_assignment.status_code)

        with self.db_factory() as db:
            project = db.get(Project, "automation-project")
            review_queue = _metric_value(db, project, "Script Review Queue", [])
            review_details = {item["label"]: item["value"] for item in review_queue["details"]}
            self.assertEqual("1", review_details["Scripts with an assigned reviewer"])
            self.assertEqual("0", review_details["Scripts without an assigned reviewer"])
            workspace_queue = _workspace_metric_value(db, db.get(Workspace, "automation-workspace"), "Script Review Queue")
            workspace_details = {item["label"]: item["value"] for item in workspace_queue["details"]}
            self.assertEqual("1", workspace_details["Scripts with an assigned reviewer"])
            self.assertEqual("0", workspace_details["Scripts without an assigned reviewer"])

        denied = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "needs_changes", "comment": "The assigned owner must perform this review."},
        )
        self.assertEqual(403, denied.status_code)

        self.principal = Principal(
            subject="automation-reviewer", display_name="Assigned QA Reviewer", role="QA Engineer",
        )
        needs_changes = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "needs_changes", "comment": "The script needs a more specific account fixture."},
        )
        self.assertEqual(201, needs_changes.status_code, needs_changes.text)

        self.principal = Principal(
            subject="automation-qa-lead", display_name="Automation QA Lead", role="QA Lead",
        )
        final = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "approved", "comment": "The revised script matches the criterion."},
        )
        self.assertEqual(201, final.status_code, final.text)
        reassignment = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/assignments",
            json={"assigned_user_id": None},
        )
        self.assertEqual(409, reassignment.status_code)

    def test_changed_automation_source_stales_assignment_and_returns_queue_to_unassigned(self) -> None:
        artifact_id = self._generate_draft()
        assigned = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/assignments",
            json={"assigned_user_id": "automation-reviewer"},
        )
        self.assertEqual(201, assigned.status_code, assigned.text)
        with self.db_factory() as db:
            artifact = db.get(GeneratedAutomationArtifact, artifact_id)
            artifact.source_code += "\n// changed source"
            db.commit()

        self.principal = Principal(
            subject="automation-other-reviewer", display_name="Other QA Reviewer", role="QA Engineer",
        )
        queue = self.client.get("/api/projects/automation-project/automation-artifacts")
        self.assertEqual(200, queue.status_code)
        current = queue.json()["automation_artifacts"][0]
        self.assertEqual("automation-project", current["project_id"])
        self.assertFalse(current["assignment"]["is_current"])
        with self.db_factory() as db:
            review_queue = _metric_value(db, db.get(Project, "automation-project"), "Script Review Queue", [])
            review_details = {item["label"]: item["value"] for item in review_queue["details"]}
            self.assertEqual("0", review_details["Scripts with an assigned reviewer"])
            self.assertEqual("1", review_details["Scripts without an assigned reviewer"])
        review = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "needs_changes", "comment": "The updated source needs an independent review."},
        )
        self.assertEqual(201, review.status_code, review.text)

    def test_generation_requires_current_case_approval_and_saved_framework_pair(self) -> None:
        with patch("app.automation_api.generate_automation_artifact.delay") as dispatch:
            missing_framework = self.client.post(
                "/api/ri/test-cases/automation-test-case/automation-artifacts",
                json={"framework": "Cypress", "language": "TypeScript"},
            )
        self.assertEqual(422, missing_framework.status_code)
        dispatch.assert_not_called()

        artifact_id = self._queue_artifact()
        with self.db_factory() as db:
            project = db.get(Project, "automation-project")
            generation_metric = _metric_value(db, project, "Script Generation Queue", [])
            self.assertEqual("1", generation_metric["metric"]["value"])
            self.assertIn("generation jobs", generation_metric["description"])
            self.assertIn({"label": "Queued", "value": "1"}, generation_metric["details"])
        queue = self.client.get("/api/projects/automation-project/automation-artifacts")
        self.assertEqual(200, queue.status_code)
        self.assertEqual(artifact_id, queue.json()["automation_artifacts"][0]["id"])
        self.assertEqual("queued", queue.json()["automation_artifacts"][0]["status"])
        self.assertEqual("Playwright", queue.json()["automation_artifacts"][0]["framework"])
        case_queue = self.client.get("/api/projects/automation-project/ri/test-cases").json()
        self.assertEqual(
            [{"framework": "Playwright", "language": "TypeScript"}],
            case_queue["generated_test_cases"][0]["automation_frameworks"],
        )
        evidence = self.client.get("/api/projects/automation-project/automation-evidence")
        self.assertEqual(200, evidence.status_code)
        self.assertEqual(self.case_key, evidence.json()["junit_reports"][0]["test_cases"][0]["case_key"])

    def test_worker_persists_draft_usage_and_never_executes_generated_code(self) -> None:
        artifact_id = self._queue_artifact()
        from app.worker import generate_automation_artifact

        structured = {
            "filename": "sign-in.ts",
            "code": "test('sign in', async ({ page }) => { /* reviewed TODO */ });",
            "missing_context": ["The base application URL is not configured."],
        }
        with (
            patch("app.worker.SessionLocal", self.db_factory),
            patch(
                "app.worker.complete_json_with_usage",
                autospec=True,
                return_value=(structured, ProviderUsage(20, 30, 50, "reported")),
            ) as provider,
        ):
            result = generate_automation_artifact(artifact_id)
        provider.assert_called_once()
        self.assertEqual('automation-session', provider.call_args.kwargs['session_id'])
        self.assertEqual("needs_context", result["status"])
        with self.db_factory() as db:
            artifact = db.get(GeneratedAutomationArtifact, artifact_id)
            usage = db.scalar(select(LLMUsageEvent).where(LLMUsageEvent.purpose == "automation_generation"))
            audit = db.scalar(select(AuditEvent).where(
                AuditEvent.entity_id == artifact_id,
                AuditEvent.action == "automation_artifact.generated",
            ))
            self.assertEqual("needs_context", artifact.status)
            self.assertTrue(artifact.file_name.endswith(".spec.ts"))
            self.assertEqual(1, len(artifact.missing_context_json))
            self.assertEqual(50, usage.total_tokens)
            self.assertNotIn("source_code", audit.details)
            self.assertIn("execut", audit.details.get("execution_status", "").casefold())
            self.assertIn("not executed", provider.call_args.args[0][0]["content"].casefold())

    def test_approved_artifact_links_only_a_unique_exact_junit_case(self) -> None:
        artifact_id = self._queue_artifact()
        from app.worker import generate_automation_artifact

        with (
            patch("app.worker.SessionLocal", self.db_factory),
            patch(
                "app.worker.complete_json_with_usage",
                return_value=({
                    "filename": "sign-in.ts",
                    "code": "test('sign in', async ({ page }) => { /* TODO */ });",
                    "missing_context": [],
                }, ProviderUsage(12, 20, 32, "reported")),
            ),
        ):
            generated = generate_automation_artifact(artifact_id)
        self.assertEqual("draft", generated["status"])
        with self.db_factory() as db:
            project = db.get(Project, "automation-project")
            review_queue = _metric_value(db, project, "Script Review Queue", [])
            coverage = _metric_value(db, project, "Automation Coverage", [])
            workspace_coverage = _workspace_metric_value(db, db.get(Workspace, "automation-workspace"), "Automation Coverage")
            self.assertEqual("1", review_queue["metric"]["value"])
            self.assertEqual("0%", coverage["metric"]["value"])
            self.assertEqual("0%", workspace_coverage["metric"]["value"])
        approved = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "approved", "comment": "Matches the reviewed acceptance criterion."},
        )
        self.assertEqual(201, approved.status_code, approved.text)

        linked = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/execution-links",
            json={
                "evidence_artifact_id": "automation-junit",
                "case_key": self.case_key,
                "link_reason": "The CI test name and suite match the approved generated sign-in scenario.",
            },
        )
        self.assertEqual(201, linked.status_code, linked.text)
        self.assertEqual("passed", linked.json()["outcome"])
        with self.db_factory() as db:
            self.assertEqual(1, len(db.scalars(select(AutomationExecutionLink)).all()))
            coverage = _metric_value(db, db.get(Project, "automation-project"), "Automation Coverage", [])
            coverage_map = _metric_value(db, db.get(Project, "automation-project"), "Automation Coverage Map", [])
            self.assertEqual("100%", coverage["metric"]["value"])
            self.assertIn("active account", str(coverage_map["details"]).casefold())

        duplicate = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/execution-links",
            json={
                "evidence_artifact_id": "automation-junit",
                "case_key": self.case_key,
                "link_reason": "The CI test name and suite match the approved generated sign-in scenario.",
            },
        )
        self.assertEqual(409, duplicate.status_code)

    def test_requirement_drift_invalidates_script_review_and_coverage_source(self) -> None:
        artifact_id = self._queue_artifact()
        from app.worker import generate_automation_artifact

        with (
            patch("app.worker.SessionLocal", self.db_factory),
            patch(
                "app.worker.complete_json_with_usage",
                return_value=({
                    "filename": "sign-in.ts",
                    "code": "test('sign in', async ({ page }) => { /* TODO */ });",
                    "missing_context": [],
                }, ProviderUsage(12, 20, 32, "reported")),
            ),
        ):
            generated = generate_automation_artifact(artifact_id)
        self.assertEqual("draft", generated["status"])
        with self.db_factory() as db:
            requirement = db.get(Requirement, "automation-requirement")
            requirement.description = "A user can sign in only when the account is active and verified."
            db.commit()

        stale_review = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "approved", "comment": "The code was reviewed."},
        )
        self.assertEqual(409, stale_review.status_code)
        queue = self.client.get("/api/projects/automation-project/automation-artifacts")
        item = queue.json()["automation_artifacts"][0]
        self.assertTrue(item["stale"])
        self.assertEqual("stale", item["status"])

    def test_truncated_junit_inventory_cannot_be_linked_as_execution_proof(self) -> None:
        artifact_id = self._queue_artifact()
        from app.worker import generate_automation_artifact

        with (
            patch("app.worker.SessionLocal", self.db_factory),
            patch(
                "app.worker.complete_json_with_usage",
                return_value=({
                    "filename": "sign-in.ts",
                    "code": "test('sign in', async ({ page }) => { /* TODO */ });",
                    "missing_context": [],
                }, ProviderUsage(12, 20, 32, "reported")),
            ),
        ):
            generated = generate_automation_artifact(artifact_id)
        self.assertEqual("draft", generated["status"])
        approved = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "approved", "comment": "Matches the reviewed acceptance criterion."},
        )
        self.assertEqual(201, approved.status_code, approved.text)
        with self.db_factory() as db:
            evidence = db.get(EvidenceArtifact, "automation-junit")
            evidence.summary_json = {**evidence.summary_json, "test_cases_truncated": 1}
            db.commit()
        response = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/execution-links",
            json={
                "evidence_artifact_id": "automation-junit",
                "case_key": self.case_key,
                "link_reason": "The CI test name and suite match the approved generated sign-in scenario.",
            },
        )
        self.assertEqual(409, response.status_code)

    def test_current_provider_case_result_can_be_linked_and_source_changes_make_it_stale(self) -> None:
        artifact_id = self._queue_artifact()
        from app.worker import generate_automation_artifact

        with (
            patch("app.worker.SessionLocal", self.db_factory),
            patch(
                "app.worker.complete_json_with_usage",
                return_value=({
                    "filename": "sign-in.ts",
                    "code": "test('sign in', async ({ page }) => { /* TODO */ });",
                    "missing_context": [],
                }, ProviderUsage(12, 20, 32, "reported")),
            ),
        ):
            generated = generate_automation_artifact(artifact_id)
        self.assertEqual("draft", generated["status"])
        approved = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/reviews",
            json={"decision": "approved", "comment": "Matches the reviewed acceptance criterion."},
        )
        self.assertEqual(201, approved.status_code, approved.text)

        now = datetime.now(timezone.utc)
        provider_case_key = hashlib.sha256(b"azure_pipelines\0azure-project-id\0run-301\0result-101").hexdigest()
        with self.db_factory() as db:
            connection = IntegrationConnection(
                id="provider-connection", workspace_id="automation-workspace", project_id="automation-project",
                created_by="automation-user", provider="azure_pipelines", external_account_id="example",
                external_account_name="Example Azure", auth_type="personal_access_token",
                credential_ciphertext="encrypted-placeholder", settings={}, status="connected",
                last_sync_at=now,
            )
            resource = IntegrationResource(
                id="provider-resource", connection_id=connection.id, resource_type="ado_project",
                external_id="azure-project-id", name="Azure project", selected=True,
            )
            sync = IntegrationSyncRun(
                id="provider-sync", connection_id=connection.id, status="completed",
                started_at=now, completed_at=now,
            )
            provider_result = SourceRecord(
                id="provider-case-result", workspace_id="automation-workspace", project_id="automation-project",
                connection_id=connection.id, resource_id=resource.id, object_type="test_case_result",
                external_id=provider_case_key, title="Active account signs in", source_updated_at=now,
                payload={
                    "source": "azure_pipelines", "run_id": "301", "state": "completed",
                    "outcome": "passed", "provider_outcome": "Passed",
                },
            )
            marker = SourceRecord(
                id="provider-case-marker", workspace_id="automation-workspace", project_id="automation-project",
                connection_id=connection.id, resource_id=resource.id,
                object_type="azure_pipeline_test_case_result_sync", external_id=resource.external_id,
                title="Azure per-test result inventory",
                payload={
                    "source": "azure_pipelines", "status": "completed",
                    "test_case_result_inventory_complete": True,
                    "test_case_result_ids": [provider_case_key], "test_case_result_run_ids": ["301"],
                    "test_case_results_seen": 1, "runs_checked": 1,
                },
            )
            db.add_all([connection, resource, sync, provider_result, marker])
            db.commit()

        evidence = self.client.get("/api/projects/automation-project/automation-evidence")
        self.assertEqual(200, evidence.status_code, evidence.text)
        self.assertEqual(1, len(evidence.json()["provider_results"]))
        listed_case = evidence.json()["provider_results"][0]
        self.assertEqual("Azure Pipelines", listed_case["provider"].replace("_", " ").title())
        self.assertEqual(provider_case_key, listed_case["case_key"])

        with self.db_factory() as db:
            resource = db.get(IntegrationResource, "provider-resource")
            resource.selected = False
            db.commit()
        unavailable = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/execution-links",
            json={
                "source_record_id": "provider-case-result",
                "case_key": provider_case_key,
                "link_reason": "The provider test name matches this approved automation scenario.",
            },
        )
        self.assertEqual(409, unavailable.status_code)
        with self.db_factory() as db:
            db.get(IntegrationResource, "provider-resource").selected = True
            db.commit()

        linked = self.client.post(
            f"/api/automation-artifacts/{artifact_id}/execution-links",
            json={
                "source_record_id": "provider-case-result",
                "case_key": provider_case_key,
                "link_reason": "The provider test name matches this approved automation scenario.",
            },
        )
        self.assertEqual(201, linked.status_code, linked.text)
        self.assertIsNone(linked.json()["evidence_artifact_id"])
        self.assertEqual("provider-case-result", linked.json()["source_record_id"])
        with self.db_factory() as db:
            coverage = _metric_value(db, db.get(Project, "automation-project"), "Automation Coverage", [])
            self.assertEqual("100%", coverage["metric"]["value"])
            result = db.get(SourceRecord, "provider-case-result")
            result.payload = {**result.payload, "outcome": "failed", "provider_outcome": "Failed"}
            db.commit()
            stale_coverage = _metric_value(db, db.get(Project, "automation-project"), "Automation Coverage", [])
            self.assertEqual("0%", stale_coverage["metric"]["value"])

        queue = self.client.get("/api/projects/automation-project/automation-artifacts")
        link_view = queue.json()["automation_artifacts"][0]["execution_links"][0]
        self.assertFalse(link_view["is_current"])


if __name__ == "__main__":
    unittest.main()
