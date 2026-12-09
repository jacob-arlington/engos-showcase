import unittest
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.integration_api import (
    EvidenceLinkReviewInput,
    EvidenceRequirementLinkInput,
    LiveCardMetricsInput,
    create_project_provider_evidence_link,
    get_live_card_metrics,
    list_project_evidence,
    review_project_provider_evidence_link,
)
from app.models import (
    AcceptanceCriterion,
    AuditEvent,
    EvidenceArtifact,
    EvidenceRequirementLink,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    ProviderEvidenceLink,
    Requirement,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.provider_evidence import (
    current_provider_build_artifact_evidence,
    current_provider_deployment_evidence,
    current_provider_evidence,
    current_provider_pipeline_run_evidence,
    current_provider_test_evidence,
)
from app.schemas import Principal


class ProviderEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        self.tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, AcceptanceCriterion.__table__, EvidenceArtifact.__table__,
            EvidenceRequirementLink.__table__, ProviderEvidenceLink.__table__, AuditEvent.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=self.tables)
        self.now = datetime.now(timezone.utc)
        self.principal = Principal(
            subject="provider-evidence-admin",
            display_name="Provider Evidence Admin",
            email="provider-admin@example.test",
            role="Admin",
        )

    def tearDown(self) -> None:
        Base.metadata.drop_all(self.engine, tables=self.tables)
        self.engine.dispose()

    def _seed(self, db: Session) -> tuple[Project, Requirement, SourceRecord]:
        admin = User(
            id="provider-admin-id", subject=self.principal.subject,
            email=self.principal.email, display_name=self.principal.display_name, role="Admin",
        )
        qa = User(
            id="provider-qa-id", subject="provider-qa", email="provider-qa@example.test",
            display_name="Provider QA", role="QA Engineer",
        )
        workspace = Workspace(id="provider-workspace", name="Provider Workspace", slug="provider-workspace")
        db.add_all([admin, qa, workspace])
        db.flush()
        project = Project(
            id="provider-project", workspace_id=workspace.id, name="Provider Project", slug="provider-project",
        )
        requirement = Requirement(
            id="provider-requirement", workspace_id=workspace.id, project_id=project.id,
            title="A provider-backed requirement", description="Current requirement content",
            status="draft", created_by=admin.id,
        )
        db.add_all([project, requirement])
        db.flush()
        db.add_all([
            WorkspaceMembership(id="provider-admin-membership", workspace_id=workspace.id, user_id=admin.id, role="Admin"),
            WorkspaceMembership(id="provider-qa-membership", workspace_id=workspace.id, user_id=qa.id, role="QA Engineer"),
        ])
        connection = IntegrationConnection(
            id="provider-connection", workspace_id=workspace.id, project_id=project.id,
            created_by=admin.id, provider="azure_pipelines", external_account_id="org/project",
            external_account_name="Build system", auth_type="pat", credential_ciphertext="never-return-this",
            status="connected",
        )
        resource = IntegrationResource(
            id="provider-resource", connection_id=connection.id, resource_type="ado_project",
            external_id="project-guid", name="EngOS CI", url="https://dev.azure.com/example/EngOS",
            selected=True,
        )
        sync = IntegrationSyncRun(
            id="provider-sync", connection_id=connection.id, status="completed", records_seen=2,
            records_saved=2, started_at=self.now - timedelta(minutes=3), completed_at=self.now - timedelta(minutes=2),
        )
        marker = SourceRecord(
            id="provider-marker", workspace_id=workspace.id, project_id=project.id,
            connection_id=connection.id, resource_id=resource.id, object_type="azure_pipeline_sync",
            external_id="project-guid", title="Azure pipeline inventory", source_updated_at=self.now - timedelta(minutes=2),
            ingested_at=self.now - timedelta(minutes=2), payload={
                "source": "azure_pipelines", "status": "completed", "test_run_inventory_complete": True,
                "test_run_ids": ["run-101"], "test_runs_seen": 1,
                "build_ids": [], "build_inventory_complete": True, "build_window_complete": True,
                "build_count": 0, "builds_seen": 0,
            },
        )
        artifact_marker = SourceRecord(
            id="provider-artifact-marker", workspace_id=workspace.id, project_id=project.id,
            connection_id=connection.id, resource_id=resource.id, object_type="azure_pipeline_artifact_sync",
            external_id="project-guid", title="Azure artifact inventory", source_updated_at=self.now - timedelta(minutes=2),
            ingested_at=self.now - timedelta(minutes=2), payload={
                "source": "azure_pipelines", "status": "completed", "artifact_inventory_complete": True,
                "artifact_ids": [], "build_run_ids": [], "builds_checked": 0, "artifacts_seen": 0,
                "build_window_complete": True,
            },
        )
        run = SourceRecord(
            id="provider-run", workspace_id=workspace.id, project_id=project.id,
            connection_id=connection.id, resource_id=resource.id, object_type="test_result",
            external_id="run-101", title="Automated integration suite", external_url="https://dev.azure.com/example/run/101",
            source_created_at=self.now - timedelta(minutes=4), source_updated_at=self.now - timedelta(minutes=2),
            ingested_at=self.now - timedelta(minutes=2), payload={
                "source": "azure_pipelines", "state": "completed", "automated": True,
                "summary_complete": True, "tests": 5, "passed": 4, "failed": 1,
            },
        )
        db.add_all([connection, resource, sync, marker, artifact_marker, run])
        db.flush()
        return project, requirement, run

    def test_selected_current_provider_run_can_be_linked_and_reviewed_with_fingerprint_invalidation(self) -> None:
        with Session(self.engine) as db:
            project, requirement, source_record = self._seed(db)
            evidence, inventories = current_provider_test_evidence(db, [project])
            self.assertEqual([source_record.id], [item["source_record"].id for item in evidence])
            self.assertEqual("current", inventories[0]["status"])

            listed = list_project_evidence(project.id, self.principal, db)
            self.assertEqual(1, len(listed["provider_evidence"]))
            self.assertNotIn("never-return-this", str(listed))
            self.assertNotIn("run-101", str(listed))
            self.assertNotIn("payload", listed["provider_evidence"][0])

            link = create_project_provider_evidence_link(
                project.id, source_record.id,
                EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="tests"),
                self.principal, db,
            )
            self.assertEqual(requirement.id, link["requirement_id"])
            titles = ["Evidence Coverage", "Unlinked Evidence", "Review & Audit Coverage"]
            cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal, db,
            )["cards"]
            self.assertEqual(["100%", "0", "0%"], [card["metric"]["value"] for card in cards])
            workspace_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=None, workspace_id="provider-workspace", view="admin", role="Admin", card_titles=titles),
                self.principal, db,
            )["cards"]
            self.assertEqual(["100%", "0", "0%"], [card["metric"]["value"] for card in workspace_cards])

            qa = Principal(
                subject="provider-qa", display_name="Provider QA", email="provider-qa@example.test", role="QA Engineer",
            )
            with self.assertRaises(HTTPException) as qa_approval:
                review_project_provider_evidence_link(
                    project.id, source_record.id, link["id"], EvidenceLinkReviewInput(decision="approved"), qa, db,
                )
            self.assertEqual(403, qa_approval.exception.status_code)
            reviewed = review_project_provider_evidence_link(
                project.id, source_record.id, link["id"], EvidenceLinkReviewInput(decision="needs_changes"), qa, db,
            )
            self.assertTrue(reviewed["review"]["is_current"])
            current_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal, db,
            )["cards"]
            self.assertEqual("100%", current_cards[2]["metric"]["value"])

            source_record.payload = {**source_record.payload, "tests": 6, "passed": 5, "failed": 1}
            db.flush()
            stale_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal, db,
            )["cards"]
            self.assertEqual("0%", stale_cards[2]["metric"]["value"])
            refreshed = list_project_evidence(project.id, self.principal, db)
            self.assertTrue(refreshed["provider_evidence"][0]["links"][0]["review"]["stale"])
            re_reviewed = review_project_provider_evidence_link(
                project.id, source_record.id, link["id"],
                EvidenceLinkReviewInput(decision="approved"), self.principal, db,
            )
            self.assertTrue(re_reviewed["review"]["is_current"])
            re_reviewed_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal, db,
            )["cards"]
            self.assertEqual("100%", re_reviewed_cards[2]["metric"]["value"])

    def test_azure_and_github_actions_artifacts_link_review_and_fail_closed(self) -> None:
        self._assert_azure_and_github_artifacts("github_actions", "oauth")

    def test_managed_github_app_pipeline_and_artifact_evidence_fail_closed(self) -> None:
        self._assert_azure_and_github_artifacts("github", "github_app")

    def _assert_azure_and_github_artifacts(self, provider: str, auth_type: str) -> None:
        with Session(self.engine) as db:
            project, requirement, _test_run = self._seed(db)
            azure_marker = db.get(SourceRecord, "provider-marker")
            azure_artifact_marker = db.get(SourceRecord, "provider-artifact-marker")
            assert azure_marker is not None and azure_artifact_marker is not None
            azure_marker.payload = {
                **azure_marker.payload, "build_ids": ["201"], "build_window_complete": True,
                "build_count": 1, "builds_seen": 1,
            }
            azure_id = "project-guid#201#301"
            azure_artifact_marker.payload = {
                **azure_artifact_marker.payload, "artifact_ids": [azure_id],
                "build_run_ids": ["201"], "builds_checked": 1, "artifacts_seen": 1,
            }
            azure_run = SourceRecord(
                id="provider-pipeline-run", workspace_id=project.workspace_id, project_id=project.id,
                connection_id="provider-connection", resource_id="provider-resource", object_type="pipeline_run",
                external_id="201", title="Build 201", source_created_at=self.now - timedelta(minutes=4),
                source_updated_at=self.now - timedelta(minutes=2), ingested_at=self.now - timedelta(minutes=2),
                payload={"source": "azure_pipelines", "status": "completed"}, external_url="https://dev.azure.com/example/EngOS/_build/results?buildId=201&view=results",
            )
            azure_artifact = SourceRecord(
                id="provider-azure-artifact", workspace_id=project.workspace_id, project_id=project.id,
                connection_id="provider-connection", resource_id="provider-resource", object_type="pipeline_artifact",
                external_id=azure_id, title="Build 201 · pipeline-drop", source_updated_at=self.now - timedelta(minutes=2),
                ingested_at=self.now - timedelta(minutes=2), payload={
                    "source": "azure_pipelines", "run_id": "201", "artifact_id": "301",
                    "artifact_name": "pipeline-drop", "artifact_type": "Container", "size_bytes": None,
                    "expired": None, "branch": "main", "revision": None,
                },
            )

            github = IntegrationConnection(
                id="actions-connection", workspace_id=project.workspace_id, project_id=project.id,
                created_by="provider-admin-id", provider=provider, external_account_id="example/repo",
                external_account_name="GitHub Actions", auth_type=auth_type, credential_ciphertext="actions-secret",
                status="connected",
            )
            github_resource = IntegrationResource(
                id="actions-resource", connection_id=github.id, resource_type="repository",
                external_id="example/repo", name="example/repo", selected=True,
            )
            github_sync = IntegrationSyncRun(
                id="actions-sync", connection_id=github.id, status="completed",
                started_at=self.now - timedelta(minutes=3), completed_at=self.now - timedelta(minutes=2),
            )
            github_run_marker = SourceRecord(
                id="actions-run-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=github.id, resource_id=github_resource.id, object_type="github_actions_run_sync",
                external_id="example/repo", title="Actions run inventory", source_updated_at=self.now - timedelta(minutes=2),
                ingested_at=self.now - timedelta(minutes=2), payload={
                    "source": "github_actions", "status": "completed", "run_ids": ["401"],
                    "run_window_complete": True, "runs_seen": 1,
                },
            )
            github_id = "example/repo#401#501"
            github_artifact_marker = SourceRecord(
                id="actions-artifact-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=github.id, resource_id=github_resource.id, object_type="github_actions_artifact_sync",
                external_id="example/repo", title="Actions artifact inventory", source_updated_at=self.now - timedelta(minutes=2),
                ingested_at=self.now - timedelta(minutes=2), payload={
                    "source": "github_actions", "status": "completed", "artifact_inventory_complete": True,
                    "artifact_ids": [github_id], "build_run_ids": ["401"], "builds_checked": 1,
                    "artifacts_seen": 1, "run_window_complete": True,
                },
            )
            github_run = SourceRecord(
                id="actions-run", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=github.id, resource_id=github_resource.id, object_type="pipeline_run",
                external_id="401", title="Release workflow", source_created_at=self.now - timedelta(minutes=4),
                source_updated_at=self.now - timedelta(minutes=2), ingested_at=self.now - timedelta(minutes=2),
                payload={"source": "github_actions", "status": "completed"}, external_url="https://github.com/example/repo/actions/runs/401",
            )
            created_at = (self.now - timedelta(hours=1)).isoformat()
            github_artifact = SourceRecord(
                id="actions-artifact", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=github.id, resource_id=github_resource.id, object_type="pipeline_artifact",
                external_id=github_id, title="Release workflow · bundle", source_updated_at=self.now - timedelta(minutes=2),
                ingested_at=self.now - timedelta(minutes=2), payload={
                    "source": "github_actions", "run_id": "401", "artifact_id": "501",
                    "artifact_name": "bundle", "artifact_type": None, "size_bytes": 512,
                    "expired": False, "artifact_created_at": created_at, "artifact_updated_at": created_at,
                    "expires_at": None, "branch": "main", "revision": "a" * 40,
                },
            )
            db.add_all([
                azure_run, azure_artifact, github, github_resource, github_sync,
                github_run_marker, github_artifact_marker, github_run, github_artifact,
            ])
            db.flush()

            evidence, inventories = current_provider_build_artifact_evidence(db, [project])
            self.assertEqual({azure_artifact.id, github_artifact.id}, {item["source_record"].id for item in evidence})
            self.assertEqual(["current", "current"], [item["status"] for item in inventories])
            pipeline_runs, pipeline_inventories = current_provider_pipeline_run_evidence(db, [project])
            self.assertEqual({azure_run.id, github_run.id}, {item["source_record"].id for item in pipeline_runs})
            self.assertEqual(["current", "current"], [item["status"] for item in pipeline_inventories])
            azure_run.payload = {**azure_run.payload, "result":"succeeded"}
            github_run.payload = {**github_run.payload, "conclusion":"failure"}
            db.flush()
            telemetry = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="release", role="Admin", card_titles=["Workflow Execution Telemetry"]), self.principal, db)["cards"][0]
            self.assertEqual("2", telemetry["metric"]["value"])
            self.assertIn({"label":"Observed failure rate","value":"50.0% · 1 failed of 2 decisive observed runs"}, telemetry["details"])
            self.assertEqual(2, telemetry["workflow_runs"]["total"])
            links = {row["provider"]:row["url"] for row in telemetry["workflow_runs"]["items"]}
            self.assertEqual("https://github.com/example/repo/actions/runs/401", links["github_actions"])
            self.assertEqual("https://dev.azure.com/example/EngOS/_build/results?buildId=201&view=results", links["azure_pipelines"])
            actions = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="development", role="Admin", card_titles=["Development Actions"]), self.principal, db)["cards"][0]
            self.assertEqual("1", actions["metric"]["value"])
            self.assertEqual("github_actions", actions["items"][0]["provider_code"])
            self.assertEqual("example/repo", actions["items"][0]["source_resource"])
            self.assertEqual("https://github.com/example/repo/actions/runs/401", actions["items"][0]["url"])
            github_run.external_url = "https://github.com/other/repo/actions/runs/401"
            db.flush()
            untrusted = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="development", role="Admin", card_titles=["Development Actions"]), self.principal, db)["cards"][0]
            self.assertIsNone(untrusted["items"][0]["url"])
            self.assertEqual("Provider link unavailable", untrusted["items"][0]["cta"])
            github_run.external_url = "https://github.com/example/repo/actions/runs/401"
            github_run.payload = {**github_run.payload, "conclusion":"success"}
            azure_run.payload = {**azure_run.payload, "result":"failed"}
            db.flush()
            azure_actions = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="development", role="Admin", card_titles=["Development Actions"]), self.principal, db)["cards"][0]
            self.assertEqual("https://dev.azure.com/example/EngOS/_build/results?buildId=201&view=results", azure_actions["items"][0]["url"])
            github_run.payload = {**github_run.payload, "conclusion":"failure"}
            azure_run.payload = {**azure_run.payload, "result":"succeeded"}
            github_run_marker.payload = {**github_run_marker.payload, "run_window_complete":False}
            db.flush()
            incomplete_telemetry = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="release", role="Admin", card_titles=["Workflow Execution Telemetry"]), self.principal, db)["cards"][0]
            self.assertEqual("N/A", incomplete_telemetry["metric"]["value"])
            self.assertNotIn("workflow_runs", incomplete_telemetry)
            incomplete_actions = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="development", role="Admin", card_titles=["Development Actions"]), self.principal, db)["cards"][0]
            self.assertEqual("N/A", incomplete_actions["metric"]["value"])
            self.assertFalse(incomplete_actions.get("items"))
            github_run_marker.payload = {**github_run_marker.payload, "run_window_complete":True}
            azure_run.payload = {"source":"azure_pipelines", "status":"completed"}
            github_run.payload = {"source":"github_actions", "status":"completed"}
            db.flush()
            for source_record in (azure_artifact, github_artifact, azure_run, github_run):
                create_project_provider_evidence_link(
                    project.id, source_record.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="supports"),
                    self.principal, db,
                )

            listed = list_project_evidence(project.id, self.principal, db)
            self.assertEqual(2, sum(item["evidence_kind"] == "build_artifact" for item in listed["provider_evidence"]))
            self.assertEqual(2, sum(item["evidence_kind"] == "pipeline_run" for item in listed["provider_evidence"]))
            self.assertNotIn("actions-secret", str(listed))
            self.assertNotIn("external_id", str(listed))
            self.assertNotIn("payload", str(listed))
            titles = ["Evidence Coverage", "Unlinked Evidence"]
            cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal, db,
            )["cards"]
            if provider == "github":
                # Pipeline evidence is current, but this fixture has no GitHub
                # security/deployment inventory. Broad coverage must stay N/A.
                self.assertEqual(["N/A", "N/A"], [card["metric"]["value"] for card in cards])
                github_run_marker.payload = {**github_run_marker.payload, "run_window_complete": False}
                db.flush()
                _, pipeline_inventories = current_provider_pipeline_run_evidence(db, [project])
                self.assertEqual("unavailable", next(item for item in pipeline_inventories if item["provider"] == "github_actions")["status"])
                _, artifact_inventories = current_provider_build_artifact_evidence(db, [project])
                self.assertEqual("unavailable", next(item for item in artifact_inventories if item["provider"] == "github_actions")["status"])
                return
            self.assertEqual(["100%", "1"], [card["metric"]["value"] for card in cards])
            artifact_detail = next(
                detail for detail in cards[0]["details"] if detail["label"] == "Current provider build artifacts"
            )
            self.assertEqual("2", artifact_detail["value"])
            pipeline_run_detail = next(
                detail for detail in cards[0]["details"] if detail["label"] == "Current provider pipeline runs"
            )
            self.assertEqual("2", pipeline_run_detail["value"])

            github_link = next(item for item in listed["provider_evidence"] if item["id"] == github_artifact.id)["links"][0]
            reviewed = review_project_provider_evidence_link(
                project.id, github_artifact.id, github_link["id"],
                EvidenceLinkReviewInput(decision="approved"), self.principal, db,
            )
            self.assertTrue(reviewed["review"]["is_current"])
            github_artifact.payload = {**github_artifact.payload, "size_bytes": 513}
            db.flush()
            refreshed = list_project_evidence(project.id, self.principal, db)
            updated = next(item for item in refreshed["provider_evidence"] if item["id"] == github_artifact.id)
            self.assertTrue(updated["links"][0]["review"]["stale"])

            github_run_link = next(item for item in listed["provider_evidence"] if item["id"] == github_run.id)["links"][0]
            reviewed_run = review_project_provider_evidence_link(
                project.id, github_run.id, github_run_link["id"],
                EvidenceLinkReviewInput(decision="approved"), self.principal, db,
            )
            self.assertTrue(reviewed_run["review"]["is_current"])
            github_run.payload = {**github_run.payload, "conclusion": "failure"}
            db.flush()
            refreshed_runs = list_project_evidence(project.id, self.principal, db)
            updated_run = next(item for item in refreshed_runs["provider_evidence"] if item["id"] == github_run.id)
            self.assertTrue(updated_run["links"][0]["review"]["stale"])

            azure_marker.payload = {**azure_marker.payload, "build_window_complete": False}
            db.flush()
            current_runs, run_status = current_provider_pipeline_run_evidence(db, [project])
            self.assertEqual({github_run.id}, {item["source_record"].id for item in current_runs})
            azure_run_inventory = next(item for item in run_status if item["provider"] == "azure_pipelines")
            self.assertEqual("unavailable", azure_run_inventory["status"])

            azure_artifact_marker.payload = {**azure_artifact_marker.payload, "artifact_inventory_complete": False}
            db.flush()
            with self.assertRaises(HTTPException) as unavailable_link:
                create_project_provider_evidence_link(
                    project.id, azure_artifact.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement.id), self.principal, db,
                )
            self.assertEqual(409, unavailable_link.exception.status_code)
            unavailable_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal, db,
            )["cards"]
            self.assertEqual(["N/A", "N/A"], [card["metric"]["value"] for card in unavailable_cards])

    def test_current_gitlab_ci_pipeline_inventory_can_be_linked_as_provider_evidence(self) -> None:
        with Session(self.engine) as db:
            project, requirement, _test_run = self._seed(db)
            connection = IntegrationConnection(
                id="gitlab-ci-connection", workspace_id=project.workspace_id, project_id=project.id,
                created_by="provider-admin-id", provider="gitlab_ci", external_account_id="123",
                external_account_name="GitLab CI", auth_type="personal_access_token",
                credential_ciphertext="gitlab-secret", status="connected",
            )
            resource = IntegrationResource(
                id="gitlab-ci-resource", connection_id=connection.id, resource_type="gitlab_project",
                external_id="123", name="example/engos", url="https://gitlab.com/example/engos", selected=True,
            )
            sync = IntegrationSyncRun(
                id="gitlab-ci-sync", connection_id=connection.id, status="completed",
                started_at=self.now - timedelta(minutes=3), completed_at=self.now - timedelta(minutes=2),
            )
            marker = SourceRecord(
                id="gitlab-ci-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="gitlab_pipeline_sync",
                external_id="123", title="GitLab CI pipeline inventory",
                source_updated_at=self.now - timedelta(minutes=2), ingested_at=self.now - timedelta(minutes=2),
                payload={
                    "source": "gitlab_ci", "status": "completed", "pipeline_ids": ["501"],
                    "pipelines_seen": 1, "pipeline_inventory_complete": True,
                    "pipeline_sources_included": ["project", "parent_pipeline"],
                },
            )
            pipeline = SourceRecord(
                id="gitlab-ci-pipeline", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="pipeline_run",
                external_id="501", title="Pipeline 501", source_created_at=self.now - timedelta(minutes=4),
                source_updated_at=self.now - timedelta(minutes=2), ingested_at=self.now - timedelta(minutes=2),
                payload={"source": "gitlab_ci", "status": "success", "event": "push"}, external_url="https://gitlab.com/example/engos/-/pipelines/501",
            )
            db.add_all([connection, resource, sync, marker, pipeline])
            db.flush()

            evidence, inventories = current_provider_pipeline_run_evidence(db, [project])
            self.assertEqual([pipeline.id], [item["source_record"].id for item in evidence])
            self.assertEqual("current", next(item for item in inventories if item["provider"] == "gitlab_ci")["status"])
            azure_resource = db.get(IntegrationResource, "provider-resource")
            assert azure_resource is not None
            azure_resource.selected = False
            db.flush()
            telemetry = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="release", role="Admin", card_titles=["Workflow Execution Telemetry"]), self.principal, db)["cards"][0]
            self.assertEqual("1", telemetry["metric"]["value"])
            self.assertIn({"label":"Observed failure rate","value":"0.0% · 0 failed of 1 decisive observed runs"}, telemetry["details"])
            self.assertEqual("gitlab_ci", telemetry["workflow_runs"]["items"][0]["provider"])
            self.assertEqual("https://gitlab.com/example/engos/-/pipelines/501", telemetry["workflow_runs"]["items"][0]["url"])
            pipeline.payload = {**pipeline.payload, "status":"failed"}
            db.flush()
            actions = get_live_card_metrics(LiveCardMetricsInput(project_id=project.id, view="development", role="Admin", card_titles=["Development Actions"]), self.principal, db)["cards"][0]
            self.assertEqual("https://gitlab.com/example/engos/-/pipelines/501", actions["items"][0]["url"])
            pipeline.payload = {**pipeline.payload, "status":"success"}
            azure_resource.selected = True
            db.flush()

            link = create_project_provider_evidence_link(
                project.id, pipeline.id,
                EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="supports"),
                self.principal, db,
            )
            self.assertEqual(requirement.id, link["requirement_id"])
            reviewed = review_project_provider_evidence_link(
                project.id, pipeline.id, link["id"], EvidenceLinkReviewInput(decision="approved"),
                self.principal, db,
            )
            self.assertTrue(reviewed["review"]["is_current"])
            pipeline.payload = {**pipeline.payload, "sha": "changed-commit"}
            db.flush()
            listed = list_project_evidence(project.id, self.principal, db)
            self.assertIn(pipeline.id, {item["id"] for item in listed["provider_evidence"]})
            self.assertNotIn("gitlab-secret", str(listed))
            linked_pipeline = next(item for item in listed["provider_evidence"] if item["id"] == pipeline.id)
            self.assertTrue(linked_pipeline["links"][0]["review"]["stale"])

            cards = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=project.id, view="admin", role="Admin", card_titles=["Evidence Coverage"]
                ),
                self.principal, db,
            )["cards"]
            card = cards[0]
            pipeline_detail = next(item for item in card["details"] if item["label"] == "Current provider pipeline runs")
            self.assertEqual("1", pipeline_detail["value"])

            workspace_card = get_live_card_metrics(
                LiveCardMetricsInput(
                    workspace_id=project.workspace_id, view="admin", role="Admin", card_titles=["Evidence Coverage"]
                ),
                self.principal, db,
            )["cards"][0]
            self.assertEqual("100%", workspace_card["metric"]["value"])
            workspace_pipeline_detail = next(
                item for item in workspace_card["details"] if item["label"] == "Current provider pipeline runs"
            )
            self.assertEqual("1", workspace_pipeline_detail["value"])

            marker.payload = {**marker.payload, "pipeline_sources_included": ["project"]}
            db.flush()
            current_after_partial, inventory_after_partial = current_provider_pipeline_run_evidence(db, [project])
            self.assertNotIn(pipeline.id, {item["source_record"].id for item in current_after_partial})
            gitlab_inventory = next(item for item in inventory_after_partial if item["provider"] == "gitlab_ci")
            self.assertEqual("unavailable", gitlab_inventory["status"])
            with self.assertRaises(HTTPException) as incomplete_link:
                create_project_provider_evidence_link(
                    project.id, pipeline.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="supports"),
                    self.principal, db,
                )
            self.assertEqual(409, incomplete_link.exception.status_code)

    def test_in_progress_sync_reports_waiting_for_provider_evidence(self) -> None:
        with Session(self.engine) as db:
            project, _, _ = self._seed(db)
            run = IntegrationSyncRun(
                id="provider-pending-sync", connection_id="provider-connection", status="queued",
                started_at=self.now + timedelta(minutes=1),
            )
            db.add(run)
            for state in ("queued", "running"):
                run.status = state
                db.flush()
                checked = 0
                for collector in (current_provider_test_evidence, current_provider_pipeline_run_evidence,
                                  current_provider_build_artifact_evidence, current_provider_deployment_evidence):
                    evidence, inventories = collector(db, [project])
                    self.assertEqual([], evidence)
                    if not inventories:
                        continue
                    checked += 1
                    self.assertTrue(all(item["status"] == "unavailable" for item in inventories))
                    self.assertTrue(all("import is in progress; wait" in item["reason"] for item in inventories))
                self.assertEqual(3, checked)

    def test_newer_failed_sync_withholds_old_provider_evidence_and_metrics(self) -> None:
        with Session(self.engine) as db:
            project, requirement, source_record = self._seed(db)
            db.add(IntegrationSyncRun(
                id="provider-failed-sync", connection_id="provider-connection", status="failed",
                started_at=self.now - timedelta(minutes=1), completed_at=self.now,
            ))
            db.flush()

            evidence, inventories = current_provider_test_evidence(db, [project])
            self.assertEqual([], evidence)
            self.assertEqual("unavailable", inventories[0]["status"])
            with self.assertRaises(HTTPException) as stale_link:
                create_project_provider_evidence_link(
                    project.id, source_record.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement.id), self.principal, db,
                )
            self.assertEqual(409, stale_link.exception.status_code)
            cards = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=project.id, view="admin", role="Admin",
                    card_titles=["Evidence Coverage", "Unlinked Evidence"],
                ),
                self.principal, db,
            )["cards"]
            self.assertEqual(["N/A", "N/A"], [card["metric"]["value"] for card in cards])

    def test_testrail_run_requires_selected_complete_inventory_and_is_available_for_linking(self) -> None:
        with Session(self.engine) as db:
            project, requirement, _azure_run = self._seed(db)
            connection = IntegrationConnection(
                id="testrail-connection", workspace_id=project.workspace_id, project_id=project.id,
                created_by="provider-admin-id", provider="testrail", external_account_id="testrail.example.test",
                external_account_name="TestRail", auth_type="api_key", credential_ciphertext="testrail-secret",
                status="connected",
            )
            resource = IntegrationResource(
                id="testrail-resource", connection_id=connection.id, resource_type="testrail_project",
                external_id="42", name="Acceptance suite", selected=True,
            )
            sync = IntegrationSyncRun(
                id="testrail-sync", connection_id=connection.id, status="completed",
                started_at=self.now - timedelta(minutes=2), completed_at=self.now - timedelta(minutes=1),
            )
            marker = SourceRecord(
                id="testrail-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="testrail_test_run_sync",
                external_id="42", title="TestRail run inventory", source_updated_at=self.now - timedelta(minutes=1),
                ingested_at=self.now - timedelta(minutes=1), payload={
                    "source": "testrail", "status": "completed", "test_run_inventory_complete": True,
                    "test_run_ids": ["run-202"], "test_runs_seen": 1,
                },
            )
            run = SourceRecord(
                id="testrail-run", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="test_result",
                external_id="run-202", title="Manual acceptance run", source_updated_at=self.now - timedelta(minutes=1),
                ingested_at=self.now - timedelta(minutes=1), payload={
                    "source": "testrail", "state": "completed", "summary_complete": True,
                    "tests": 3, "passed": 2, "status_counts": {"passed": 2, "failed": 1},
                },
            )
            db.add_all([connection, resource, sync, marker, run])
            db.flush()

            evidence, inventories = current_provider_test_evidence(db, [project])
            self.assertEqual({"provider-run", "testrail-run"}, {item["source_record"].id for item in evidence})
            self.assertEqual(2, len(inventories))
            link = create_project_provider_evidence_link(
                project.id, run.id, EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="tests"),
                self.principal, db,
            )
            self.assertEqual(requirement.id, link["requirement_id"])

    def test_project_evidence_inventory_identifies_scope_and_discloses_upload_limit(self) -> None:
        with Session(self.engine) as db:
            project, _, _ = self._seed(db)
            for index in range(101):
                db.add(EvidenceArtifact(id=f"bounded-{index}", workspace_id=project.workspace_id, project_id=project.id,
                    uploaded_by="provider-admin-id", artifact_format="junit", kind="test_result", file_name=f"report-{index}.xml",
                    sha256=f"{index:064x}", byte_size=1, summary_json={}, created_at=self.now))
            db.flush()
            response = list_project_evidence(project.id, self.principal, db)
            self.assertEqual(project.id, response["project_id"])
            self.assertEqual(project.workspace_id, response["workspace_id"])
            self.assertTrue(response["artifacts_truncated"])
            self.assertEqual(100, len(response["artifacts"]))
            self.assertEqual(response["artifacts"][-1]["id"], response["artifact_next_cursor"])
            second = list_project_evidence(project.id, self.principal, db, before=response["artifact_next_cursor"])
            self.assertFalse(second["artifacts_truncated"])
            self.assertIsNone(second["artifact_next_cursor"])
            self.assertEqual(1, len(second["artifacts"]))
            self.assertTrue(set(item["id"] for item in response["artifacts"]).isdisjoint(item["id"] for item in second["artifacts"]))
            with self.assertRaises(HTTPException) as bad_cursor:
                list_project_evidence(project.id, self.principal, db, before="missing-or-foreign")
            self.assertEqual(404, bad_cursor.exception.status_code)
            db.add(Project(id="other-evidence-project", workspace_id=project.workspace_id, name="Other", slug="other-evidence-project"))
            db.flush()
            db.add(EvidenceArtifact(id="other-evidence", workspace_id=project.workspace_id, project_id="other-evidence-project", uploaded_by="provider-admin-id", artifact_format="junit", kind="test_result", file_name="other.xml", sha256="f" * 64, byte_size=1, summary_json={}, created_at=self.now))
            db.flush()
            with self.assertRaises(HTTPException) as foreign_cursor:
                list_project_evidence(project.id, self.principal, db, before="other-evidence")
            self.assertEqual(404, foreign_cursor.exception.status_code)

    def test_current_github_security_findings_can_be_linked_reviewed_and_fingerprinted(self) -> None:
        with Session(self.engine) as db:
            project, requirement, _azure_run = self._seed(db)
            connection = IntegrationConnection(
                id="github-evidence-connection", workspace_id=project.workspace_id, project_id=project.id,
                created_by="provider-admin-id", provider="github", external_account_id="org/github-admin",
                external_account_name="GitHub", auth_type="pat", credential_ciphertext="github-secret",
                status="connected",
            )
            resource = IntegrationResource(
                id="github-evidence-resource", connection_id=connection.id, resource_type="repository",
                external_id="example/engos", name="example/engos", selected=True,
            )
            sync = IntegrationSyncRun(
                id="github-evidence-sync", connection_id=connection.id, status="completed",
                started_at=self.now - timedelta(minutes=2), completed_at=self.now - timedelta(minutes=1),
            )
            code_marker = SourceRecord(
                id="github-code-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="github_code_scanning_alert_sync",
                external_id="example/engos", title="Code Scanning inventory",
                source_updated_at=self.now - timedelta(minutes=1), ingested_at=self.now - timedelta(minutes=1),
                payload={
                    "source": "github_code_scanning", "status": "completed", "alert_inventory_complete": True,
                    "alert_ids": ["17"], "alerts_seen": 1,
                },
            )
            code_finding = SourceRecord(
                id="github-code-finding", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                external_id="17", title="Unsafe input validation", source_updated_at=self.now - timedelta(minutes=1),
                ingested_at=self.now - timedelta(minutes=1), payload={
                    "source": "github_code_scanning", "state": "open", "severity": "high",
                    "rule_id": "py/unsafe-input", "tool_name": "CodeQL", "file_path": "app/handler.py",
                },
            )
            dependabot_marker = SourceRecord(
                id="github-dependabot-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="github_dependabot_alert_sync",
                external_id="example/engos", title="Dependabot inventory",
                source_updated_at=self.now - timedelta(minutes=1), ingested_at=self.now - timedelta(minutes=1),
                payload={
                    "source": "github_dependabot", "status": "completed", "alert_inventory_complete": True,
                    "alert_ids": ["dependabot:9"], "alerts_seen": 1,
                },
            )
            dependency_finding = SourceRecord(
                id="github-dependabot-finding", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                external_id="dependabot:9", title="Dependency advisory · sample-lib", source_updated_at=self.now - timedelta(minutes=1),
                ingested_at=self.now - timedelta(minutes=1), payload={
                    "source": "github_dependabot", "state": "open", "severity": "medium",
                    "package_name": "sample-lib", "package_ecosystem": "pip", "ghsa_id": "GHSA-test-0000",
                },
            )
            deployment_marker = SourceRecord(
                id="github-empty-deployment-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="github_deployment_sync",
                external_id="example/engos", title="GitHub deployment inventory",
                source_updated_at=self.now - timedelta(minutes=1), ingested_at=self.now - timedelta(minutes=1),
                payload={
                    "source": "github", "status": "completed", "deployment_inventory_complete": True,
                    "deployment_ids": [], "deployments_seen": 0,
                },
            )
            db.add_all([
                connection, resource, sync, code_marker, code_finding, dependabot_marker, dependency_finding,
                deployment_marker,
            ])
            db.flush()

            evidence, inventories = current_provider_evidence(db, [project])
            self.assertEqual(
                {"provider-run", "github-code-finding", "github-dependabot-finding"},
                {item["source_record"].id for item in evidence},
            )
            self.assertTrue(all(item["status"] == "current" for item in inventories))
            self.assertEqual(2, sum(item["record_count"] for item in inventories if item["provider"] == "github"))

            for state in ("queued", "running", "failed"):
                sync.status = state
                db.flush()
                _, pending_inventories = current_provider_evidence(db, [project])
                security = [item for item in pending_inventories if item["provider"] == "github" and item["evidence_kind"] in {"github_code_scanning", "github_dependabot"}]
                self.assertEqual(2, len(security))
                for item in security:
                    self.assertEqual("unavailable", item["status"])
                    self.assertIn("import is in progress; wait" if state != "failed" else "did not complete successfully", item["reason"])
                cards_pending = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=["Evidence Coverage"]), self.principal, db,
                )
                self.assertEqual(10 if state != "failed" else None, cards_pending["retry_after_seconds"])
                self.assertEqual(10 if state != "failed" else None, list_project_evidence(project.id, self.principal, db)["retry_after_seconds"])
            sync.status = "completed"
            db.flush()
            original_marker = code_marker.payload
            code_marker.payload = {"source": "github_code_scanning", "status": "unavailable", "alert_inventory_complete": False, "availability_reason": "permission_or_feature_unavailable"}
            db.flush()
            _, unavailable_inventories = current_provider_evidence(db, [project])
            unavailable_code = next(item for item in unavailable_inventories if item["evidence_kind"] == "github_code_scanning")
            self.assertIn("Code Scanning is unavailable", unavailable_code["reason"])
            self.assertIn("read permission", unavailable_code["reason"])
            self.assertNotIn("malformed", unavailable_code["reason"])
            code_marker.payload = original_marker
            db.flush()

            listed = list_project_evidence(project.id, self.principal, db)
            self.assertIsNone(listed["retry_after_seconds"])
            self.assertEqual(3, len(listed["provider_evidence"]))
            self.assertNotIn("github-secret", str(listed))
            self.assertNotIn("dependabot:9", str(listed))
            self.assertNotIn("payload", listed["provider_evidence"][0])

            link = create_project_provider_evidence_link(
                project.id, code_finding.id,
                EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="supports"),
                self.principal, db,
            )
            self.assertEqual(requirement.id, link["requirement_id"])
            cards = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=project.id, view="admin", role="Admin",
                    card_titles=["Evidence Coverage", "Unlinked Evidence"],
                ),
                self.principal, db,
            )["cards"]
            self.assertEqual(["100%", "2"], [card["metric"]["value"] for card in cards])
            workspace_cards = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=None, workspace_id=project.workspace_id, view="admin", role="Admin",
                    card_titles=["Evidence Coverage", "Unlinked Evidence"],
                ),
                self.principal, db,
            )["cards"]
            self.assertEqual(["100%", "2"], [card["metric"]["value"] for card in workspace_cards])

            reviewed = review_project_provider_evidence_link(
                project.id, code_finding.id, link["id"], EvidenceLinkReviewInput(decision="approved"),
                self.principal, db,
            )
            self.assertTrue(reviewed["review"]["is_current"])
            code_finding.payload = {**code_finding.payload, "severity": "critical"}
            db.flush()
            review = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=project.id, view="admin", role="Admin", card_titles=["Review & Audit Coverage"],
                ),
                self.principal, db,
            )["cards"][0]
            self.assertEqual("0%", review["metric"]["value"])
            stale_view = list_project_evidence(project.id, self.principal, db)
            stale_code_finding = next(item for item in stale_view["provider_evidence"] if item["id"] == code_finding.id)
            self.assertTrue(stale_code_finding["links"][0]["review"]["stale"])

            create_project_provider_evidence_link(
                project.id, dependency_finding.id,
                EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="references"),
                self.principal, db,
            )
            dependabot_marker.payload = {**dependabot_marker.payload, "alert_inventory_complete": False}
            db.flush()
            unavailable = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=project.id, view="admin", role="Admin",
                    card_titles=["Evidence Coverage", "Unlinked Evidence"],
                ),
                self.principal, db,
            )["cards"]
            self.assertEqual(["N/A", "N/A"], [card["metric"]["value"] for card in unavailable])
            stale_provider_view = list_project_evidence(project.id, self.principal, db)
            stale_dependency = next(item for item in stale_provider_view["provider_evidence"] if item["id"] == dependency_finding.id)
            self.assertEqual("stale", stale_dependency["status"])
            with self.assertRaises(HTTPException) as incomplete_source:
                create_project_provider_evidence_link(
                    project.id, dependency_finding.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement.id), self.principal, db,
                )
            self.assertEqual(409, incomplete_source.exception.status_code)

    def test_current_github_and_gitlab_deployments_can_be_linked_and_go_stale(self) -> None:
        with Session(self.engine) as db:
            project, requirement, _azure_run = self._seed(db)
            github = IntegrationConnection(
                id="github-deployment-connection", workspace_id=project.workspace_id, project_id=project.id,
                created_by="provider-admin-id", provider="github", external_account_id="org/github-admin",
                external_account_name="GitHub", auth_type="pat", credential_ciphertext="github-secret",
                status="connected",
            )
            github_resource = IntegrationResource(
                id="github-deployment-resource", connection_id=github.id, resource_type="repository",
                external_id="example/engos", name="example/engos", selected=True,
            )
            github_sync = IntegrationSyncRun(
                id="github-deployment-sync-run", connection_id=github.id, status="completed",
                started_at=self.now - timedelta(minutes=2), completed_at=self.now - timedelta(minutes=1),
            )
            code_marker = SourceRecord(
                id="github-deployment-code-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=github.id, resource_id=github_resource.id,
                object_type="github_code_scanning_alert_sync", external_id="example/engos",
                title="Code Scanning inventory", source_updated_at=self.now - timedelta(minutes=1),
                ingested_at=self.now - timedelta(minutes=1), payload={
                    "source": "github_code_scanning", "status": "completed",
                    "alert_inventory_complete": True, "alert_ids": [], "alerts_seen": 0,
                },
            )
            dependabot_marker = SourceRecord(
                id="github-deployment-dependabot-marker", workspace_id=project.workspace_id,
                project_id=project.id, connection_id=github.id, resource_id=github_resource.id,
                object_type="github_dependabot_alert_sync", external_id="example/engos",
                title="Dependabot inventory", source_updated_at=self.now - timedelta(minutes=1),
                ingested_at=self.now - timedelta(minutes=1), payload={
                    "source": "github_dependabot", "status": "completed",
                    "alert_inventory_complete": True, "alert_ids": [], "alerts_seen": 0,
                },
            )
            github_marker = SourceRecord(
                id="github-deployment-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=github.id, resource_id=github_resource.id, object_type="github_deployment_sync",
                external_id="example/engos", title="GitHub deployment inventory",
                source_updated_at=self.now - timedelta(minutes=1), ingested_at=self.now - timedelta(minutes=1),
                payload={
                    "source": "github", "status": "completed", "deployment_inventory_complete": True,
                    "deployment_ids": ["example/engos#81"], "deployments_seen": 1,
                },
            )
            github_attempt = SourceRecord(
                id="github-deployment-attempt", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=github.id, resource_id=github_resource.id,
                object_type="github_deployment_attempt", external_id="example/engos#81",
                title="Staging · main", source_created_at=self.now - timedelta(minutes=5),
                source_updated_at=self.now - timedelta(minutes=1), ingested_at=self.now - timedelta(minutes=1),
                payload={
                    "source": "github", "repository": "example/engos", "deployment_id": "81",
                    "status": "success", "provider_status": "success", "outcome_observed": True,
                    "environment_name": "staging", "ref": "main", "revision": "abc123",
                    "started_at": (self.now - timedelta(minutes=4)).isoformat(),
                    "finished_at": (self.now - timedelta(minutes=3)).isoformat(),
                    "production_environment": False, "transient_environment": False,
                    "deployed_at": (self.now - timedelta(minutes=3)).isoformat(),
                },
            )
            gitlab = IntegrationConnection(
                id="gitlab-deployment-connection", workspace_id=project.workspace_id, project_id=project.id,
                created_by="provider-admin-id", provider="gitlab", external_account_id="gitlab-org",
                external_account_name="GitLab", auth_type="pat", credential_ciphertext="gitlab-secret",
                status="connected",
            )
            gitlab_resource = IntegrationResource(
                id="gitlab-deployment-resource", connection_id=gitlab.id, resource_type="gitlab_project",
                external_id="1234", name="group/engos", selected=True,
            )
            gitlab_sync = IntegrationSyncRun(
                id="gitlab-deployment-sync-run", connection_id=gitlab.id, status="completed",
                started_at=self.now - timedelta(minutes=2), completed_at=self.now - timedelta(minutes=1),
            )
            gitlab_marker = SourceRecord(
                id="gitlab-deployment-marker", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=gitlab.id, resource_id=gitlab_resource.id, object_type="gitlab_deployment_sync",
                external_id="1234", title="GitLab deployment inventory",
                source_updated_at=self.now - timedelta(minutes=1), ingested_at=self.now - timedelta(minutes=1),
                payload={
                    "source": "gitlab", "status": "completed", "deployment_inventory_complete": True,
                    "deployment_ids": ["1234#82"], "deployments_seen": 1,
                },
            )
            gitlab_attempt = SourceRecord(
                id="gitlab-deployment-attempt", workspace_id=project.workspace_id, project_id=project.id,
                connection_id=gitlab.id, resource_id=gitlab_resource.id,
                object_type="gitlab_deployment_attempt", external_id="1234#82", title="Production · release-1",
                source_created_at=self.now - timedelta(minutes=5), source_updated_at=self.now - timedelta(minutes=1),
                ingested_at=self.now - timedelta(minutes=1), payload={
                    "source": "gitlab", "project_id": "1234", "deployment_id": "82", "status": "success",
                    "environment_name": "production", "ref": "main", "revision": "def456",
                    "started_at": (self.now - timedelta(minutes=4)).isoformat(),
                    "finished_at": (self.now - timedelta(minutes=3)).isoformat(),
                    "deployed_at": (self.now - timedelta(minutes=3)).isoformat(),
                },
            )
            db.add_all([
                github, github_resource, github_sync, code_marker, dependabot_marker, github_marker, github_attempt,
                gitlab, gitlab_resource, gitlab_sync, gitlab_marker, gitlab_attempt,
            ])
            db.flush()

            deployments, inventories = current_provider_deployment_evidence(db, [project])
            self.assertEqual({github_attempt.id, gitlab_attempt.id}, {item["source_record"].id for item in deployments})
            self.assertEqual({"github", "gitlab"}, {item["provider"] for item in inventories})
            for state in ("queued", "running"):
                github_sync.status = state
                db.flush()
                deployments, inventories = current_provider_deployment_evidence(db, [project])
                github_inventory = next(item for item in inventories if item["provider"] == "github")
                self.assertEqual("unavailable", github_inventory["status"])
                self.assertIn("import is in progress; wait", github_inventory["reason"])
                self.assertEqual({gitlab_attempt.id}, {item["source_record"].id for item in deployments})
            github_sync.status = "completed"
            db.flush()
            deployments, inventories = current_provider_deployment_evidence(db, [project])
            self.assertTrue(all(item["status"] == "current" for item in inventories))

            github_link = create_project_provider_evidence_link(
                project.id, github_attempt.id,
                EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="supports"),
                self.principal, db,
            )
            review_project_provider_evidence_link(
                project.id, github_attempt.id, github_link["id"], EvidenceLinkReviewInput(decision="approved"),
                self.principal, db,
            )
            gitlab_link = create_project_provider_evidence_link(
                project.id, gitlab_attempt.id,
                EvidenceRequirementLinkInput(requirement_id=requirement.id, relation_type="supports"),
                self.principal, db,
            )
            self.assertEqual(requirement.id, gitlab_link["requirement_id"])
            listed = list_project_evidence(project.id, self.principal, db)
            self.assertEqual(
                {github_attempt.id, gitlab_attempt.id},
                {item["id"] for item in listed["provider_evidence"] if item["evidence_kind"] == "deployment_attempt"},
            )
            self.assertNotIn("github-secret", str(listed))
            self.assertNotIn("gitlab-secret", str(listed))
            self.assertNotIn("example/engos#81", str(listed))
            self.assertNotIn("1234#82", str(listed))
            card_snapshot = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=project.id, view="admin", role="Admin",
                    card_titles=["Evidence Coverage", "Unlinked Evidence", "Review & Audit Coverage"],
                ),
                self.principal, db,
            )["cards"]
            self.assertEqual(["100%", "1", "50%"], [item["metric"]["value"] for item in card_snapshot])
            self.assertIn(
                {"label": "Current provider deployment attempts", "value": "2"},
                card_snapshot[0]["details"],
            )

            github_attempt.payload = {**github_attempt.payload, "revision": "changed-revision", "status": "failed"}
            gitlab_marker.payload = {**gitlab_marker.payload, "deployment_inventory_complete": False}
            db.flush()
            refreshed = list_project_evidence(project.id, self.principal, db)
            github_row = next(item for item in refreshed["provider_evidence"] if item["id"] == github_attempt.id)
            gitlab_row = next(item for item in refreshed["provider_evidence"] if item["id"] == gitlab_attempt.id)
            self.assertEqual("current", github_row["status"])
            self.assertTrue(github_row["links"][0]["review"]["stale"])
            self.assertEqual("stale", gitlab_row["status"])
            with self.assertRaises(HTTPException) as incomplete_inventory:
                create_project_provider_evidence_link(
                    project.id, gitlab_attempt.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement.id), self.principal, db,
                )
            self.assertEqual(409, incomplete_inventory.exception.status_code)


if __name__ == "__main__":
    unittest.main()
