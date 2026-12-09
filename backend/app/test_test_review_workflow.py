"""API, authorization, and card-metric tests for persisted test reviews."""

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.artifact_ingestion import _junit
from app.database import get_db
from app.models import (
    AuditEvent,
    EvidenceArtifact,
    IntegrationConnection,
    IntegrationResource,
    Project,
    SourceRecord,
    TestReviewRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.project_card_metrics import _metric_value, _workspace_metric_value
from app.schemas import Principal
from app.test_review_api import router as review_router


class TestReviewWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, WorkspaceMembership.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, SourceRecord.__table__,
            EvidenceArtifact.__table__, TestReviewRecord.__table__, AuditEvent.__table__,
        ]
        for table in tables:
            table.create(self.engine)
        with Session(self.engine) as db:
            db.add_all([
                User(id="review-lead", subject="dev:qa-lead", display_name="QA Lead", role="QA Lead"),
                User(id="review-engineer", subject="dev:qa-engineer", display_name="QA Engineer", role="QA Engineer"),
                User(id="review-stakeholder", subject="dev:stakeholder", display_name="Stakeholder", role="Stakeholder"),
                User(id="review-outsider", subject="dev:outsider", display_name="Outside User", role="Stakeholder"),
                Workspace(id="review-workspace", name="Review Workspace", slug="review-workspace"),
                Workspace(id="outside-workspace", name="Outside Workspace", slug="outside-workspace"),
            ])
            db.flush()
            db.add_all([
                Project(id="review-project", workspace_id="review-workspace", name="Review Project", slug="review-project"),
                Project(id="outside-project", workspace_id="outside-workspace", name="Outside Project", slug="outside-project"),
                WorkspaceMembership(id="membership-lead", workspace_id="review-workspace", user_id="review-lead", role="QA Lead"),
                WorkspaceMembership(id="membership-engineer", workspace_id="review-workspace", user_id="review-engineer", role="QA Engineer"),
                WorkspaceMembership(id="membership-stakeholder", workspace_id="review-workspace", user_id="review-stakeholder", role="Stakeholder"),
                WorkspaceMembership(id="membership-outsider", workspace_id="outside-workspace", user_id="review-outsider", role="Stakeholder"),
            ])
            db.flush()
            self.connection = IntegrationConnection(
                id="review-connection",
                workspace_id="review-workspace",
                project_id="review-project",
                created_by="review-lead",
                provider="azure_pipelines",
                external_account_id="account",
                auth_type="pat",
                credential_ciphertext="encrypted-placeholder",
                settings={},
                status="connected",
            )
            db.add(self.connection)
            db.flush()
            self.resource = IntegrationResource(
                id="review-resource",
                connection_id=self.connection.id,
                resource_type="azure_pipeline_project",
                external_id="project-1",
                name="Main CI",
                selected=True,
                metadata_json={},
            )
            db.add(self.resource)
            db.flush()
            self._add_pipeline_evidence(db)
            db.add(EvidenceArtifact(
                id="review-junit",
                workspace_id="review-workspace",
                project_id="review-project",
                uploaded_by="review-lead",
                artifact_format="junit",
                kind="test_result",
                file_name="junit.xml",
                sha256="a" * 64,
                byte_size=128,
                summary_json=_junit(b'<testsuite><testcase name="a"/><testcase name="b"/><testcase name="c"><failure/></testcase><testcase name="d"><error/></testcase></testsuite>'),
            ))
            db.commit()

        self.principal = Principal(subject="dev:qa-engineer", display_name="QA Engineer", role="QA Engineer")
        app = FastAPI()
        app.include_router(review_router)
        app.dependency_overrides[current_principal] = lambda: self.principal

        def override_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def _add_pipeline_evidence(self, db: Session, *, complete: bool = True) -> None:
        now = datetime.now(timezone.utc)
        db.add_all([
            SourceRecord(
                id="review-pipeline-run",
                workspace_id="review-workspace",
                project_id="review-project",
                connection_id="review-connection",
                resource_id="review-resource",
                object_type="test_result",
                external_id="42",
                title="Nightly test run",
                payload={
                    "source": "azure_pipelines", "state": "completed", "automated": True,
                    "summary_complete": True, "tests": 8, "passed": 6, "failed": 2,
                },
                source_updated_at=now,
                ingested_at=now,
            ),
            SourceRecord(
                id="review-pipeline-marker",
                workspace_id="review-workspace",
                project_id="review-project",
                connection_id="review-connection",
                resource_id="review-resource",
                object_type="azure_pipeline_sync",
                external_id="project-1",
                title="Main CI",
                payload={
                    "source": "azure_pipelines", "status": "completed",
                    "test_run_inventory_complete": complete, "test_run_ids": ["42"],
                },
                source_updated_at=now,
                ingested_at=now,
            ),
        ])

    def tearDown(self) -> None:
        self.client.close()
        self.engine.dispose()

    def test_github_junit_review_uses_complete_run_and_artifact_identity(self) -> None:
        completed = datetime(2026, 11, 6, tzinfo=timezone.utc)
        row = SimpleNamespace(resource_id='gh-resource', external_id='owner/repo#42',
                              payload={'repository': 'owner/repo', 'run_id': '42', 'failures': 1, 'errors': 0, 'skipped': 0})
        marker = SimpleNamespace(object_type='github_junit_sync', resource_id='gh-resource',
                                 payload={'artifact_ids': ['owner/repo#42#12']})
        with patch('app.project_card_metrics._live_source_rows', return_value=[marker]), \
             patch('app.project_card_metrics._github_junit_quality_runs', return_value=([(row, 2, 1, completed)], None)):
            queue = self.client.get('/api/projects/review-project/quality/test-reviews').json()['queue']
            github = next(item for item in queue if item['source_name'] == 'GitHub Actions JUnit')
            self.assertEqual((2, 1, 1, 0), (github['test_count'], github['passed_count'], github['failed_count'], github['error_count']))
            self.assertEqual(0, github['skipped_count'])
            self.assertEqual('gh-resource:owner/repo#42', github['evidence_id'])
            decision = self.client.post('/api/projects/review-project/quality/test-reviews', json={
                'evidence_kind': github['evidence_kind'], 'evidence_id': github['evidence_id'],
                'evidence_fingerprint': github['evidence_fingerprint'], 'decision': 'needs_changes',
                'comment': 'Check the disposable test result.',
            })
            self.assertEqual(201, decision.status_code, decision.text)
            history = self.client.get('/api/projects/review-project/quality/test-reviews').json()['history']
            self.assertEqual(0, history[0]['skipped_count'])
            marker.payload = {'artifact_ids': ['owner/repo#42#13']}
            changed = self.client.get('/api/projects/review-project/quality/test-reviews').json()['queue']
            changed_github = next(item for item in changed if item['source_name'] == 'GitHub Actions JUnit')
            self.assertNotEqual(github['evidence_fingerprint'], changed_github['evidence_fingerprint'])
            history = self.client.get('/api/projects/review-project/quality/test-reviews').json()['history']
            self.assertFalse(history[0]['is_current'])
            self.assertNotIn('skipped_count', history[0])
            marker.payload = {'artifact_ids': ['owner/repo#99#13']}
            queue = self.client.get('/api/projects/review-project/quality/test-reviews').json()['queue']
            self.assertNotIn('GitHub Actions JUnit', {item['source_name'] for item in queue})
        with patch('app.project_card_metrics._live_source_rows', return_value=[marker]), \
             patch('app.project_card_metrics._github_junit_quality_runs', return_value=([], 'Incomplete inventory')):
            queue = self.client.get('/api/projects/review-project/quality/test-reviews').json()['queue']
            self.assertNotIn('GitHub Actions JUnit', {item['source_name'] for item in queue})

    def test_junit_legacy_counts_and_incomplete_current_counts(self) -> None:
        with Session(self.engine) as db:
            artifact = db.get(EvidenceArtifact, 'review-junit')
            artifact.summary_json = {'summary': {'tests': 1, 'passed': 1, 'failures': 0, 'errors': 0, 'skipped': 0}}
            db.commit()
        queue = self.client.get('/api/projects/review-project/quality/test-reviews').json()['queue']
        self.assertIn('junit_report', {item['evidence_kind'] for item in queue})
        with Session(self.engine) as db:
            artifact = db.get(EvidenceArtifact, 'review-junit')
            artifact.summary_json = {'tests': 1, 'summary': {'tests': 1, 'passed': 1, 'failures': 0, 'errors': 0, 'skipped': 0}}
            db.commit()
        queue = self.client.get('/api/projects/review-project/quality/test-reviews').json()['queue']
        self.assertNotIn('junit_report', {item['evidence_kind'] for item in queue})

    def test_selected_current_pipeline_and_junit_are_reviewable_and_persisted(self) -> None:
        before = self.client.get("/api/projects/review-project/quality/test-reviews")
        self.assertEqual(200, before.status_code, before.text)
        queue = before.json()["queue"]
        self.assertEqual({"pipeline_test_run", "junit_report"}, {item["evidence_kind"] for item in queue})
        self.assertTrue(before.json()["can_review"])
        self.assertFalse(before.json()["can_approve"])
        workspace_queue = self.client.get("/api/workspaces/review-workspace/quality/test-reviews")
        self.assertEqual(200, workspace_queue.status_code, workspace_queue.text)
        self.assertEqual({"Review Project"}, {item["project_name"] for item in workspace_queue.json()["queue"]})

        pipeline = next(item for item in queue if item["evidence_kind"] == "pipeline_test_run")
        cannot_approve = self.client.post(
            "/api/projects/review-project/quality/test-reviews",
            json={**pipeline, "decision": "approved", "comment": "Should not pass role checks"},
        )
        self.assertEqual(403, cannot_approve.status_code)

        requested_changes = self.client.post(
            "/api/projects/review-project/quality/test-reviews",
            json={
                "evidence_kind": pipeline["evidence_kind"],
                "evidence_id": pipeline["evidence_id"],
                "evidence_fingerprint": pipeline["evidence_fingerprint"],
                "decision": "needs_changes",
                "comment": "Please rerun the flaky suite.",
            },
        )
        self.assertEqual(201, requested_changes.status_code, requested_changes.text)
        self.assertEqual("needs_changes", requested_changes.json()["decision"])

        self.principal = Principal(subject="dev:qa-lead", display_name="QA Lead", role="QA Lead")
        lead_queue = self.client.get("/api/projects/review-project/quality/test-reviews").json()
        self.assertTrue(lead_queue["can_approve"])
        refreshed_pipeline = next(item for item in lead_queue["queue"] if item["evidence_kind"] == "pipeline_test_run")
        approved = self.client.post(
            "/api/projects/review-project/quality/test-reviews",
            json={
                "evidence_kind": refreshed_pipeline["evidence_kind"],
                "evidence_id": refreshed_pipeline["evidence_id"],
                "evidence_fingerprint": refreshed_pipeline["evidence_fingerprint"],
                "decision": "approved",
                "comment": "Verified the evidence and linked rerun.",
            },
        )
        self.assertEqual(201, approved.status_code, approved.text)
        self.assertEqual("approved", approved.json()["decision"])

        after = self.client.get("/api/projects/review-project/quality/test-reviews").json()
        self.assertNotIn("pipeline_test_run", {item["evidence_kind"] for item in after["queue"]})
        self.assertEqual(2, len(after["history"]))
        self.assertEqual("approved", after["history"][0]["decision"])
        self.assertTrue(all(item["is_current"] for item in after["history"]))
        with Session(self.engine) as db:
            records = db.scalars(select(TestReviewRecord)).all()
            audit_events = db.scalars(select(AuditEvent)).all()
            self.assertEqual(2, len(records))
            self.assertEqual(2, len(audit_events))
            self.assertTrue(all("comment" not in event.details for event in audit_events))
            project_metric = _metric_value(db, db.get(Project, "review-project"), "Test Review Record", [])
            workspace_metric = _workspace_metric_value(db, db.get(Workspace, "review-workspace"), "Test Review Record")
            self.assertEqual("Approved", project_metric["metric"]["value"])
            self.assertIn("QA Lead", {detail["value"] for detail in project_metric["details"]})
            self.assertEqual("Approved", workspace_metric["metric"]["value"])
            self.assertEqual(
                "1 / 2 (50.0%)",
                {detail["label"]: detail["value"] for detail in workspace_metric["details"]}["Current review coverage"],
            )

    def test_review_coverage_uses_current_fingerprints_beyond_recent_history(self) -> None:
        queue = self.client.get("/api/projects/review-project/quality/test-reviews").json()["queue"]
        pipeline = next(item for item in queue if item["evidence_kind"] == "pipeline_test_run")
        decision = self.client.post(
            "/api/projects/review-project/quality/test-reviews",
            json={
                "evidence_kind": pipeline["evidence_kind"],
                "evidence_id": pipeline["evidence_id"],
                "evidence_fingerprint": pipeline["evidence_fingerprint"],
                "decision": "needs_changes",
            },
        )
        self.assertEqual(201, decision.status_code, decision.text)

        with Session(self.engine) as db:
            later = datetime.now(timezone.utc) + timedelta(days=1)
            db.add_all([
                TestReviewRecord(
                    id=f"review-history-noise-{index:04d}",
                    workspace_id="review-workspace",
                    project_id="review-project",
                    reviewer_id="review-lead",
                    reviewer_name="QA Lead",
                    evidence_kind="legacy_test_run",
                    evidence_id=f"historical-{index}",
                    evidence_fingerprint=f"{index:064x}",
                    evidence_title="Historical test evidence",
                    source_name="Historical source",
                    test_count=1,
                    passed_count=1,
                    failed_count=0,
                    error_count=0,
                    decision="approved",
                    comment="",
                    recorded_at=later + timedelta(minutes=index),
                )
                for index in range(501)
            ])
            db.flush()

            metric = _metric_value(db, db.get(Project, "review-project"), "Test Review Record", [])
            record_count = metric["provenance"]["record_count"]
            run = db.get(SourceRecord, "review-pipeline-run")
            run.payload = {**run.payload, "passed": 5, "failed": 3}
            db.flush()
            stale_evidence_metric = _metric_value(
                db,
                db.get(Project, "review-project"),
                "Test Review Record",
                [],
            )

        details = {item["label"]: item["value"] for item in metric["details"]}
        self.assertEqual("1 / 2 (50.0%)", details["Current review coverage"])
        self.assertEqual("2", details["Open review items"])
        self.assertEqual(502, record_count)
        stale_details = {item["label"]: item["value"] for item in stale_evidence_metric["details"]}
        self.assertEqual("0 / 2 (0.0%)", stale_details["Current review coverage"])
        self.assertEqual("2", stale_details["Open review items"])

    def test_incomplete_inventory_stale_evidence_and_workspace_authorization_fail_closed(self) -> None:
        with Session(self.engine) as db:
            marker = db.get(SourceRecord, "review-pipeline-marker")
            marker.payload = {**marker.payload, "test_run_inventory_complete": False}
            resource = db.get(IntegrationResource, "review-resource")
            resource.selected = False
            db.commit()
        incomplete = self.client.get("/api/projects/review-project/quality/test-reviews").json()
        self.assertNotIn("pipeline_test_run", {item["evidence_kind"] for item in incomplete["queue"]})
        self.assertIn("junit_report", {item["evidence_kind"] for item in incomplete["queue"]})

        with Session(self.engine) as db:
            marker = db.get(SourceRecord, "review-pipeline-marker")
            marker.payload = {**marker.payload, "test_run_inventory_complete": True}
            resource = db.get(IntegrationResource, "review-resource")
            resource.selected = True
            db.commit()
        candidate = next(
            item for item in self.client.get("/api/projects/review-project/quality/test-reviews").json()["queue"]
            if item["evidence_kind"] == "pipeline_test_run"
        )
        with Session(self.engine) as db:
            run = db.get(SourceRecord, "review-pipeline-run")
            run.payload = {**run.payload, "passed": 5, "failed": 3}
            db.commit()
        stale = self.client.post(
            "/api/projects/review-project/quality/test-reviews",
            json={
                "evidence_kind": candidate["evidence_kind"],
                "evidence_id": candidate["evidence_id"],
                "evidence_fingerprint": candidate["evidence_fingerprint"],
                "decision": "needs_changes",
            },
        )
        self.assertEqual(409, stale.status_code)

        self.principal = Principal(subject="dev:outsider", display_name="Outside User", role="Stakeholder")
        not_member = self.client.get("/api/workspaces/review-workspace/quality/test-reviews")
        self.assertEqual(404, not_member.status_code)

    def test_no_sources_and_non_reviewer_cannot_submit_decisions(self) -> None:
        with Session(self.engine) as db:
            metric = _metric_value(db, db.get(Project, "outside-project"), "Test Review Record", [])
            self.assertEqual("N/A", metric["metric"]["value"])
            self.assertEqual(
                "N/A · no current reviewable evidence",
                {detail["label"]: detail["value"] for detail in metric["details"]}["Current review coverage"],
            )
        self.principal = Principal(subject="dev:stakeholder", display_name="Stakeholder", role="Stakeholder")
        listed = self.client.get("/api/projects/review-project/quality/test-reviews").json()
        self.assertFalse(listed["can_review"])
        item = listed["queue"][0]
        denied = self.client.post(
            "/api/projects/review-project/quality/test-reviews",
            json={
                "evidence_kind": item["evidence_kind"],
                "evidence_id": item["evidence_id"],
                "evidence_fingerprint": item["evidence_fingerprint"],
                "decision": "needs_changes",
            },
        )
        self.assertEqual(403, denied.status_code)


if __name__ == "__main__":
    unittest.main()
