"""Persisted release approval and decision workflow contracts."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import get_db
from app.integration_api import _onboarding_configuration
from app.models import (
    AuditEvent,
    GateOverride, GateOverridePolicy, GateOverrideEvent,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    ReleaseApproval,
    ReleaseDecision,
    ReleaseRollbackExercise,
    ReleaseRollbackPlan,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.project_card_metrics import _live_source_rows, _metric_value, _workspace_metric_value
from app.release_governance_api import router as release_governance_router
from app.schemas import Principal


class ReleaseGovernanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.tables = [
            User.__table__, Workspace.__table__, Project.__table__, WorkspaceMembership.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
            ReleaseApproval.__table__, ReleaseDecision.__table__, AuditEvent.__table__,
            ReleaseRollbackPlan.__table__, ReleaseRollbackExercise.__table__,
            GateOverridePolicy.__table__, GateOverride.__table__, GateOverrideEvent.__table__,
        ]
        for table in self.tables:
            table.create(self.engine)
        with Session(self.engine) as db:
            db.add_all([
                User(id="release-manager", subject="release-manager", email="manager@example.test", display_name="Release Manager", role="Release Manager"),
                User(id="release-approver", subject="release-approver", email="approver@example.test", display_name="CAB Approver", role="Stakeholder"),
                User(id="release-approver-2", subject="release-approver-2", email="approver2@example.test", display_name="Security Approver", role="DevSecOps"),
                User(id="release-approver-3", subject="release-approver-3", email="approver3@example.test", display_name="Engineering Approver", role="Eng Manager"),
                User(id="release-outsider", subject="release-outsider", email="outsider@example.test", display_name="Outside Member", role="Stakeholder"),
                Workspace(id="release-workspace", name="Release Workspace", slug="release-workspace"),
                Workspace(id="outside-workspace", name="Outside Workspace", slug="outside-workspace"),
            ])
            db.flush()
            db.add_all([
                Project(id="release-project", workspace_id="release-workspace", name="Release Project", slug="release-project"),
                Project(id="other-release-project", workspace_id="release-workspace", name="Other Release Project", slug="other-release-project"),
                Project(id="outside-project", workspace_id="outside-workspace", name="Outside Project", slug="outside-project"),
                WorkspaceMembership(id="release-manager-member", workspace_id="release-workspace", user_id="release-manager", role="Release Manager"),
                WorkspaceMembership(id="release-approver-member", workspace_id="release-workspace", user_id="release-approver", role="Stakeholder"),
                WorkspaceMembership(id="release-approver-2-member", workspace_id="release-workspace", user_id="release-approver-2", role="DevSecOps"),
                WorkspaceMembership(id="release-approver-3-member", workspace_id="release-workspace", user_id="release-approver-3", role="Eng Manager"),
                WorkspaceMembership(id="release-outsider-member", workspace_id="outside-workspace", user_id="release-outsider", role="Stakeholder"),
            ])
            db.commit()

        self.principal = Principal(subject="release-manager", display_name="Release Manager", email="manager@example.test", role="Release Manager")
        app = FastAPI()
        app.include_router(release_governance_router)
        app.dependency_overrides[current_principal] = lambda: self.principal

        def override_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        for table in reversed(self.tables):
            table.drop(self.engine)
        self.engine.dispose()

    def _request(self, *, approver_id: str = "release-approver", gate: str = "CAB approval") -> dict:
        response = self.client.post(
            "/api/projects/release-project/release-approvals",
            json={
                "release_reference": "Release 2.4.0",
                "gate_name": gate,
                "approver_user_id": approver_id,
                "due_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
                "request_note": "Review deployment evidence and the change record.",
            },
        )
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def test_stale_approval_decision_cannot_overwrite_an_already_committed_decision(self) -> None:
        from fastapi import HTTPException
        from app.release_governance_api import decide_release_approval, ReleaseApprovalDecisionInput

        approval = self._request()
        actor = Principal(subject="release-approver", display_name="CAB Approver", email="approver@example.test", role="Stakeholder")
        with Session(self.engine) as stale, Session(self.engine) as writer:
            cached = stale.get(ReleaseApproval, approval["id"])
            self.assertEqual("pending", cached.status)
            decide_release_approval(approval["id"], ReleaseApprovalDecisionInput(decision="approved", comment="first"), principal=actor, db=writer)
            self.assertEqual("pending", cached.status)
            with self.assertRaises(HTTPException) as denied:
                decide_release_approval(approval["id"], ReleaseApprovalDecisionInput(decision="rejected", comment="late"), principal=actor, db=stale)
            self.assertEqual(409, denied.exception.status_code)
        with Session(self.engine) as db:
            saved = db.get(ReleaseApproval, approval["id"])
            self.assertEqual("approved", saved.status)
            self.assertEqual("first", saved.decision_comment)
            self.assertEqual(1, len(db.scalars(select(AuditEvent).where(AuditEvent.action == "release.approval.decided")).all()))

    def test_stale_rollback_verification_cannot_overwrite_an_independent_decision(self) -> None:
        from fastapi import HTTPException
        from app.release_governance_api import verify_rollback_exercise, RollbackVerificationInput

        plan = self.client.post('/api/projects/release-project/rollback-plans', json={
            'release_reference': 'test-only', 'target_environment': 'disposable',
            'trigger_criteria': 'test failure', 'procedure_steps': ['Simulate only'],
            'success_criteria': 'Record test observation', 'status': 'active'}).json()
        exercise = self.client.post(f'/api/projects/release-project/rollback-plans/{plan["id"]}/exercises',
            json={'outcome': 'passed', 'summary': 'Test-only human-run observation'}).json()
        actor = Principal(subject='release-approver-2', display_name='Security Approver', email='approver2@example.test', role='DevSecOps')
        with Session(self.engine) as stale, Session(self.engine) as writer:
            cached = stale.get(ReleaseRollbackExercise, exercise['id'])
            verify_rollback_exercise('release-project', plan['id'], exercise['id'], RollbackVerificationInput(decision='verified', note='first'), principal=actor, db=writer)
            self.assertEqual('pending', cached.verification_status)
            with self.assertRaises(HTTPException) as denied:
                verify_rollback_exercise('release-project', plan['id'], exercise['id'], RollbackVerificationInput(decision='rejected', note='late'), principal=actor, db=stale)
            self.assertEqual(409, denied.exception.status_code)
        with Session(self.engine) as db:
            self.assertEqual('verified', db.get(ReleaseRollbackExercise, exercise['id']).verification_status)
            self.assertEqual(1, len(db.scalars(select(AuditEvent).where(AuditEvent.action == 'release.rollback_exercise.verified')).all()))

    def _add_github_deployment_inventory(self, attempts: list[dict], *, outcomes_complete: bool = True) -> None:
        now = datetime.now(timezone.utc)
        connection = IntegrationConnection(
            id="release-deploy-connection",
            workspace_id="release-workspace",
            project_id="release-project",
            created_by="release-manager",
            provider="github",
            external_account_id="release-github-account",
            external_account_name="Release GitHub",
            auth_type="personal_access_token",
            credential_ciphertext="encrypted-test-credential",
            status="connected",
        )
        resource = IntegrationResource(
            id="release-deploy-resource",
            connection_id=connection.id,
            resource_type="repository",
            external_id="example/engos",
            name="EngOS",
            selected=True,
        )
        sync_run = IntegrationSyncRun(
            id="release-deploy-sync",
            connection_id=connection.id,
            status="completed",
            started_at=now - timedelta(minutes=5),
            completed_at=now,
        )
        deployment_ids = [f"example/engos#{item['id']}" for item in attempts]
        marker = SourceRecord(
            id="release-deploy-marker",
            workspace_id="release-workspace",
            project_id="release-project",
            connection_id=connection.id,
            resource_id=resource.id,
            object_type="github_deployment_sync",
            external_id="example/engos",
            title="GitHub deployment inventory",
            payload={
                "source": "github",
                "status": "completed",
                "deployment_inventory_complete": True,
                "outcomes_complete": outcomes_complete,
                "rollback_operation_metadata_version": 1,
                "rollback_operation_metadata_complete": all(
                    isinstance(item.get("operation_name"), str) and bool(item.get("operation_name", "").strip())
                    for item in attempts
                ),
                "deployment_ids": deployment_ids,
                "deployments_seen": len(deployment_ids),
                "pages_fetched": 1,
                "has_more": False,
            },
            source_created_at=now,
            source_updated_at=now,
            ingested_at=now,
        )
        records = [connection, resource, sync_run, marker]
        for item in attempts:
            deployment_id = str(item["id"])
            status = str(item["status"])
            deployed_at = item.get("deployed_at", now - timedelta(minutes=1))
            records.append(SourceRecord(
                id=f"release-deploy-attempt-{deployment_id}",
                workspace_id="release-workspace",
                project_id="release-project",
                connection_id=connection.id,
                resource_id=resource.id,
                object_type="github_deployment_attempt",
                external_id=f"example/engos#{deployment_id}",
                title=f"{item.get('environment_name', 'production')} deployment {deployment_id}",
                payload={
                    "source": "github",
                    "repository": "example/engos",
                    "deployment_id": deployment_id,
                    "status": status,
                    "provider_status": status,
                    "outcome_observed": True,
                    "environment_name": item.get("environment_name", "production"),
                    "ref": item.get("ref", "v2.4.0"),
                    "revision": item.get("revision", "a" * 40),
                    "operation_kind": "task" if item.get("operation_name") else None,
                    "operation_name": item.get("operation_name"),
                    "deployed_at": deployed_at.isoformat(),
                    "started_at": (deployed_at - timedelta(minutes=2)).isoformat(),
                    "finished_at": deployed_at.isoformat() if status in {"success", "failed"} else None,
                    "production_environment": item.get("environment_name", "production").casefold() == "production",
                    "transient_environment": False,
                },
                source_created_at=deployed_at - timedelta(minutes=2),
                source_updated_at=deployed_at,
                ingested_at=now,
            ))
        with Session(self.engine) as db:
            db.add_all(records)
            db.commit()

    def _add_gitlab_deployment_inventory(self, attempts: list[dict]) -> None:
        now = datetime.now(timezone.utc)
        connection = IntegrationConnection(
            id="release-gitlab-connection",
            workspace_id="release-workspace",
            project_id="release-project",
            created_by="release-manager",
            provider="gitlab_ci",
            external_account_id="release-gitlab-account",
            external_account_name="Release GitLab",
            auth_type="personal_access_token",
            credential_ciphertext="encrypted-test-credential",
            status="connected",
        )
        resource = IntegrationResource(
            id="release-gitlab-resource",
            connection_id=connection.id,
            resource_type="gitlab_project",
            external_id="1234",
            name="EngOS GitLab",
            selected=True,
        )
        sync_run = IntegrationSyncRun(
            id="release-gitlab-sync",
            connection_id=connection.id,
            status="completed",
            started_at=now - timedelta(minutes=5),
            completed_at=now,
        )
        deployment_ids = [f"1234#{item['id']}" for item in attempts]
        marker = SourceRecord(
            id="release-gitlab-marker",
            workspace_id="release-workspace",
            project_id="release-project",
            connection_id=connection.id,
            resource_id=resource.id,
            object_type="gitlab_deployment_sync",
            external_id="1234",
            title="GitLab deployment inventory",
            payload={
                "source": "gitlab",
                "status": "completed",
                "deployment_inventory_complete": True,
                "rollback_operation_metadata_version": 1,
                "rollback_operation_metadata_complete": all(
                    isinstance(item.get("operation_name"), str) and bool(item.get("operation_name", "").strip())
                    for item in attempts
                ),
                "deployment_ids": deployment_ids,
                "deployments_seen": len(deployment_ids),
                "pages_fetched": 1,
                "has_more": False,
            },
            source_created_at=now,
            source_updated_at=now,
            ingested_at=now,
        )
        records = [connection, resource, sync_run, marker]
        for item in attempts:
            deployment_id = str(item["id"])
            status = str(item["status"])
            deployed_at = item.get("deployed_at", now - timedelta(minutes=1))
            records.append(SourceRecord(
                id=f"release-gitlab-attempt-{deployment_id}",
                workspace_id="release-workspace",
                project_id="release-project",
                connection_id=connection.id,
                resource_id=resource.id,
                object_type="gitlab_deployment_attempt",
                external_id=f"1234#{deployment_id}",
                title=f"Production deployment {deployment_id}",
                payload={
                    "source": "gitlab",
                    "project_id": "1234",
                    "deployment_id": deployment_id,
                    "status": status,
                    "environment_name": item.get("environment_name", "Production"),
                    "ref": item.get("ref", "v3.1.0"),
                    "revision": item.get("revision", "c" * 40),
                    "operation_kind": "job" if item.get("operation_name") else None,
                    "operation_name": item.get("operation_name"),
                    "deployed_at": deployed_at.isoformat(),
                    "started_at": (deployed_at - timedelta(minutes=2)).isoformat(),
                    "finished_at": deployed_at.isoformat() if status in {"success", "failed"} else None,
                },
                source_created_at=deployed_at - timedelta(minutes=2),
                source_updated_at=deployed_at,
                ingested_at=now,
            ))
        with Session(self.engine) as db:
            db.add_all(records)
            db.commit()

    def test_release_gate_policy_configuration_is_manager_only_and_validated(self) -> None:
        policies = [{
            "name": "Requirements ready",
            "family": "quality",
            "source": "requirements_readiness",
            "operator": "at_least",
            "threshold": 80,
        }]
        saved = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": policies},
        )
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertEqual(policies, saved.json()["policies"])

        loaded = self.client.get("/api/projects/release-project/release-gate-policies")
        self.assertEqual(200, loaded.status_code, loaded.text)
        self.assertTrue(loaded.json()["can_manage"])
        self.assertEqual(policies, loaded.json()["policies"])

        duplicate_names = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [policies[0], {**policies[0], "source": "open_conflicts"}]},
        )
        self.assertEqual(422, duplicate_names.status_code)

        unsupported_source = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{**policies[0], "source": "ci_pipeline_status"}]},
        )
        self.assertEqual(422, unsupported_source.status_code)

        mismatched_security_source = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{
                "name": "Security gate",
                "family": "security",
                "source": "open_conflicts",
                "operator": "at_most",
                "threshold": 0,
            }]},
        )
        self.assertEqual(422, mismatched_security_source.status_code)

        security_source_in_quality_family = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{
                "name": "Misclassified security gate",
                "family": "quality",
                "source": "security_findings",
                "operator": "at_most",
                "threshold": 0,
            }]},
        )
        self.assertEqual(422, security_source_in_quality_family.status_code)

        self.principal = Principal(subject="release-approver", display_name="CAB Approver", email="approver@example.test", role="Stakeholder")
        denied = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": []},
        )
        self.assertEqual(403, denied.status_code)

    def test_onboarding_cannot_overwrite_manager_owned_gate_policies(self) -> None:
        saved_policies = [{
            "name": "Existing policy",
            "source": "requirements_readiness",
            "operator": "at_least",
            "threshold": 80,
        }]
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            project.configuration = {"release_gate_policies": saved_policies}
            db.commit()
            project = db.get(Project, "release-project")
            configuration = _onboarding_configuration({
                "release_gate_policies": [{
                    "name": "Injected policy",
                    "source": "open_defects",
                    "operator": "at_most",
                    "threshold": 0,
                }],
                "other_setting": "retained",
            }, project)
            self.assertEqual(saved_policies, configuration["release_gate_policies"])
            self.assertEqual("retained", configuration["other_setting"])
            new_project_configuration = _onboarding_configuration({
                "release_gate_policies": saved_policies,
            })
            self.assertNotIn("release_gate_policies", new_project_configuration)

    def test_release_gate_evaluation_persists_pass_and_missing_source_as_needs_data(self) -> None:
        saved = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [
                {"name": "Requirements ready", "source": "requirements_readiness", "operator": "at_least", "threshold": 80},
                {"name": "No open conflicts", "source": "open_conflicts", "operator": "at_most", "threshold": 0},
            ]},
        )
        self.assertEqual(200, saved.status_code, saved.text)
        metrics = [
            {
                "metric": {"value": "90%", "label": "Requirements readiness"},
                "status_line": "One current RI requirement snapshot",
                "details": [{"label": "Ready requirements", "value": "9 of 10"}],
                "provenance": {"source": "persisted_ri_readiness", "record_count": 10, "calculated_at": "2026-10-03T00:00:00+00:00"},
            },
            {
                "metric": {"value": "N/A", "label": "Open RI conflicts"},
                "status_line": "No measured value returned",
                "details": [],
                "provenance": {"source": "persisted_ri_conflicts", "record_count": 0, "reason": "No current RI evidence"},
            },
        ]
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=metrics):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, evaluated.status_code, evaluated.text)
        snapshot = evaluated.json()
        self.assertEqual("needs_data", snapshot["status"])
        self.assertEqual("passed", snapshot["gates"][0]["status"])
        self.assertIsNone(snapshot["gates"][1]["value"])
        self.assertEqual("needs_data", snapshot["gates"][1]["status"])

        history = self.client.get("/api/projects/release-project/release-governance")
        self.assertEqual(200, history.status_code, history.text)
        self.assertEqual("Release 2.4.0", history.json()["gate_evaluations"][0]["release_reference"])
        self.assertNotIn("source_fingerprint", history.text)
        with Session(self.engine) as db:
            audit = db.scalar(select(AuditEvent).where(
                AuditEvent.action == "release.gates.evaluated",
                AuditEvent.entity_id == "release-project",
            ))
            self.assertEqual("release-project", audit.details["project_id"])

    def test_release_deployment_outcome_requires_exact_release_ref_and_environment(self) -> None:
        self._add_github_deployment_inventory([
            {"id": 500, "status": "failed", "environment_name": "Production", "ref": "v2.4.0", "deployed_at": datetime.now(timezone.utc) - timedelta(minutes=10)},
            {"id": 501, "status": "success", "environment_name": "Production", "ref": "v2.4.0", "revision": "a" * 40},
            {"id": 502, "status": "failed", "environment_name": "Staging", "ref": "v2.4.0", "revision": "b" * 40},
        ])
        self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{
                "name": "Requirements ready",
                "source": "requirements_readiness",
                "operator": "at_least",
                "threshold": 80,
            }]},
        )
        metric = {
            "metric": {"value": "90%", "label": "Requirements readiness"},
            "status_line": "Current RI snapshot",
            "details": [{"label": "Ready requirements", "value": "9 of 10"}],
            "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
            production = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "v2.4.0", "target_environment": "Production"},
            )
            staging = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "v2.4.0", "target_environment": "Staging"},
            )
            partial_reference = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "v2.4", "target_environment": "Production"},
            )
            mismatched_environment_case = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "v2.4.0", "target_environment": "production"},
            )

        self.assertEqual(201, production.status_code, production.text)
        production_outcome = production.json()["deployment_outcome"]
        self.assertEqual("passed", production_outcome["status"], production_outcome)
        self.assertEqual("Production", production_outcome["target_environment"])
        self.assertEqual(1, production_outcome["attempt_count"])
        self.assertEqual("success", production_outcome["attempts"][0]["status"])
        self.assertNotIn("source_fingerprint", production.text)
        self.assertNotIn("credential_ciphertext", production.text)

        self.assertEqual(201, staging.status_code, staging.text)
        self.assertEqual("failed", staging.json()["deployment_outcome"]["status"])
        self.assertEqual(201, partial_reference.status_code, partial_reference.text)
        self.assertEqual("not_observed", partial_reference.json()["deployment_outcome"]["status"])
        self.assertEqual(201, mismatched_environment_case.status_code, mismatched_environment_case.text)
        self.assertEqual("not_observed", mismatched_environment_case.json()["deployment_outcome"]["status"])

        governance = self.client.get("/api/projects/release-project/release-governance")
        self.assertEqual(200, governance.status_code, governance.text)
        self.assertIn("v2.4.0", governance.json()["deployment_options"]["release_references"])
        self.assertIn("Production", governance.json()["deployment_options"]["target_environments"])
        self.assertNotIn("source_fingerprint", governance.text)
        self.assertNotIn("credential_ciphertext", governance.text)

    def test_gitlab_release_deployment_outcome_matches_current_environment_and_ref(self) -> None:
        self._add_gitlab_deployment_inventory([
            {"id": 701, "status": "success", "environment_name": "Production", "ref": "v3.1.0"},
        ])
        self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{
                "name": "Requirements ready",
                "family": "promotion",
                "source": "requirements_readiness",
                "operator": "at_least",
                "threshold": 80,
            }]},
        )
        metric = {
            "metric": {"value": "90%", "label": "Requirements readiness"},
            "status_line": "Current RI snapshot",
            "details": [{"label": "Ready requirements", "value": "9 of 10"}],
            "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "v3.1.0", "target_environment": "Production"},
            )
        self.assertEqual(201, evaluated.status_code, evaluated.text)
        outcome = evaluated.json()["deployment_outcome"]
        self.assertEqual("passed", outcome["status"])
        self.assertEqual("gitlab", outcome["attempts"][0]["provider"])

    def test_release_deployment_outcome_stays_unavailable_for_incomplete_status_inventory(self) -> None:
        self._add_github_deployment_inventory([
            {"id": 503, "status": "success", "environment_name": "Production", "ref": "v2.4.0"},
        ], outcomes_complete=False)
        self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{
                "name": "Requirements ready",
                "family": "promotion",
                "source": "requirements_readiness",
                "operator": "at_least",
                "threshold": 80,
            }]},
        )
        metric = {
            "metric": {"value": "90%", "label": "Requirements readiness"},
            "status_line": "Current RI snapshot",
            "details": [{"label": "Ready requirements", "value": "9 of 10"}],
            "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "v2.4.0", "target_environment": "Production"},
            )

        self.assertEqual(201, evaluated.status_code, evaluated.text)
        self.assertEqual("needs_data", evaluated.json()["deployment_outcome"]["status"])
        self.assertEqual(0, evaluated.json()["deployment_outcome"]["attempt_count"])

    def test_changed_exact_release_deployment_outcome_invalidates_gate_card(self) -> None:
        self._add_github_deployment_inventory([
            {"id": 504, "status": "success", "environment_name": "Production", "ref": "v2.4.0"},
        ])
        self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{
                "name": "Requirements ready",
                "family": "promotion",
                "source": "requirements_readiness",
                "operator": "at_least",
                "threshold": 80,
            }]},
        )
        metric = {
            "metric": {"value": "90%", "label": "Requirements readiness"},
            "status_line": "Current RI snapshot",
            "details": [{"label": "Ready requirements", "value": "9 of 10"}],
            "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "v2.4.0", "target_environment": "Production"},
            )
        self.assertEqual(201, evaluated.status_code, evaluated.text)
        self.assertEqual("passed", evaluated.json()["deployment_outcome"]["status"], evaluated.json()["deployment_outcome"])

        with Session(self.engine) as db:
            attempt = db.get(SourceRecord, "release-deploy-attempt-504")
            attempt.payload = {**attempt.payload, "status": "failed", "provider_status": "failure"}
            db.commit()
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
                current_card = _metric_value(
                    db, project, "Promotion Gate Status", [], principal_email=user.email, principal_user_id=user.id,
                )
        self.assertEqual("N/A", current_card["metric"]["value"])
        self.assertIn("no longer matches", current_card["description"])

    def test_ci_and_deployment_outcome_rates_are_release_gate_sources(self) -> None:
        policies = [
            {
                "name": "Recent CI runs pass",
                "family": "promotion",
                "source": "pipeline_success_rate",
                "operator": "at_least",
                "threshold": 95,
            },
            {
                "name": "Deployment success floor",
                "family": "promotion",
                "source": "deployment_success_rate",
                "operator": "at_least",
                "threshold": 95,
            },
        ]
        saved = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": policies},
        )
        self.assertEqual(200, saved.status_code, saved.text)

        ci_metric = {
            "metric": {"value": "10", "label": "pipeline runs"},
            "status_line": "Latest complete selected Azure Pipelines/GitHub Actions run windows",
            "details": [
                {"label": "Passing runs", "value": "10"},
                {"label": "Failed runs", "value": "0"},
                {"label": "In-progress runs", "value": "0"},
                {"label": "Cancelled runs", "value": "0"},
                {"label": "Skipped runs", "value": "0"},
                {"label": "Neutral runs", "value": "0"},
                {"label": "Stale runs", "value": "0"},
            ],
            "provenance": {"source": "current_selected_pipeline_run_inventory", "record_count": 10},
        }
        deployment_metric = {
            "metric": {"value": "96.0%", "label": "deployment success rate"},
            "status_line": "24 of 25 terminal selected deployment attempts succeeded",
            "details": [
                {"label": "Successful", "value": "24"},
                {"label": "Failed", "value": "1"},
                {"label": "Completed denominator", "value": "25"},
            ],
            "provenance": {"source": "selected_gitlab_and_github_deployment_attempts", "record_count": 25},
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[ci_metric, deployment_metric]):
            passing = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, passing.status_code, passing.text)
        self.assertEqual(["passed", "passed"], [gate["status"] for gate in passing.json()["gates"]])
        self.assertEqual([100, 96], [gate["value"] for gate in passing.json()["gates"]])

        for label in ("Cancelled runs", "Skipped runs", "Neutral runs", "Stale runs"):
            with self.subTest(unscored_outcome=label):
                unscored_ci = {**ci_metric, "details": [
                    {**item, "value": "1"} if item["label"] == label else item
                    for item in ci_metric["details"]
                ]}
                with patch("app.release_gate_evaluation.live_card_metrics", return_value=[unscored_ci, deployment_metric]):
                    unscored = self.client.post(
                        "/api/projects/release-project/release-gate-evaluations",
                        json={"release_reference": "Release 2.4.0"},
                    )
                self.assertEqual(201, unscored.status_code, unscored.text)
                self.assertEqual(["needs_data", "passed"], [gate["status"] for gate in unscored.json()["gates"]])
                self.assertEqual([None, 96], [gate["value"] for gate in unscored.json()["gates"]])

        failing_ci = {
            **ci_metric,
            "details": [
                {"label": "Passing runs", "value": "9"},
                {"label": "Failed runs", "value": "1"},
                {"label": "In-progress runs", "value": "0"},
                {"label": "Cancelled runs", "value": "0"},
                {"label": "Skipped runs", "value": "0"},
                {"label": "Neutral runs", "value": "0"},
                {"label": "Stale runs", "value": "0"},
            ],
        }
        failing_deployment = {**deployment_metric, "metric": {"value": "90.0%", "label": "deployment success rate"}}
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[failing_ci, failing_deployment]):
            failed = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, failed.status_code, failed.text)
        self.assertEqual(["failed", "failed"], [gate["status"] for gate in failed.json()["gates"]])
        self.assertEqual([90, 90], [gate["value"] for gate in failed.json()["gates"]])

        unsettled_ci = {
            **ci_metric,
            "details": [
                {"label": "Passing runs", "value": "9"},
                {"label": "Failed runs", "value": "0"},
                {"label": "In-progress runs", "value": "1"},
                {"label": "Cancelled runs", "value": "0"},
                {"label": "Skipped runs", "value": "0"},
                {"label": "Neutral runs", "value": "0"},
                {"label": "Stale runs", "value": "0"},
            ],
        }
        unavailable_deployment = {
            **deployment_metric,
            "metric": {"value": "N/A", "label": "deployment success rate"},
            "description": "A selected deployment inventory is incomplete.",
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[unsettled_ci, unavailable_deployment]):
            needs_data = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, needs_data.status_code, needs_data.text)
        self.assertEqual("needs_data", needs_data.json()["status"])
        self.assertEqual(["needs_data", "needs_data"], [gate["status"] for gate in needs_data.json()["gates"]])
        self.assertEqual([None, None], [gate["value"] for gate in needs_data.json()["gates"]])

    def test_promotion_gates_card_uses_only_current_promotion_family_evidence(self) -> None:
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            missing = _metric_value(db, project, "Promotion Gates", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("N/A", missing["metric"]["value"])
        self.assertIn("No promotion-family", missing["description"])

        saved = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [
                {"name": "Promotion readiness", "family": "promotion", "source": "requirements_readiness", "operator": "at_least", "threshold": 80},
                {"name": "Quality conflicts", "family": "quality", "source": "open_conflicts", "operator": "at_most", "threshold": 0},
            ]},
        )
        self.assertEqual(200, saved.status_code, saved.text)
        metrics = [
            {"metric": {"value": "90%", "label": "Requirements readiness"}, "status_line": "Ready", "details": [], "provenance": {"source": "persisted_ri_readiness", "record_count": 10}},
            {"metric": {"value": "2", "label": "Open conflicts"}, "status_line": "Conflicts", "details": [], "provenance": {"source": "persisted_ri_conflicts", "record_count": 2}},
        ]
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=metrics):
            evaluated = self.client.post("/api/projects/release-project/release-gate-evaluations", json={"release_reference": "E2E promotion"})
            self.assertEqual(201, evaluated.status_code, evaluated.text)
            with Session(self.engine) as db:
                project = db.get(Project, "release-project")
                user = db.get(User, "release-manager")
                card = _metric_value(db, project, "Promotion Gates", [], principal_email=user.email, principal_user_id=user.id)
                existing = _metric_value(db, project, "Promotion Gate Status", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("PASSED", card["metric"]["value"])
        self.assertEqual(existing["metric"], card["metric"])
        self.assertIn("Promotion readiness", [detail["label"] for detail in card["details"]])
        self.assertNotIn("Quality conflicts", [detail["label"] for detail in card["details"]])
        changed = [{**metrics[0], "status_line": "Changed evidence"}, metrics[1]]
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=changed):
            with Session(self.engine) as db:
                project = db.get(Project, "release-project")
                user = db.get(User, "release-manager")
                stale = _metric_value(db, project, "Promotion Gates", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("N/A", stale["metric"]["value"])
        self.assertIn("no longer matches", stale["description"])

    def test_release_checklist_matches_current_evaluation_reference_and_withholds_stale_evidence(self) -> None:
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            missing = _metric_value(db, project, "Release Checklist", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("N/A", missing["metric"]["value"])
        self.assertIn("No release-gate policies", missing["details"][0]["value"])
        independent = self.client.post("/api/projects/release-project/release-decisions", json={"release_reference": "Release without gate", "decision": "hold", "rationale": "Awaiting gate."})
        self.assertEqual(201, independent.status_code, independent.text)
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            independent_card = _metric_value(db, project, "Release Checklist", [], principal_email=user.email, principal_user_id=user.id)
        independent_details = {item["label"]: item["value"] for item in independent_card["details"]}
        self.assertEqual("HOLD", independent_details["Latest decision (independent)"])
        self.assertEqual("Release without gate", independent_details["Decision release reference"])
        self.assertIn("N/A", independent_details["Matching evidence"])

        saved = self.client.put("/api/projects/release-project/release-gate-policies", json={"policies": [{
            "name": "Readiness", "family": "promotion", "source": "requirements_readiness", "operator": "at_least", "threshold": 80,
        }]})
        self.assertEqual(200, saved.status_code, saved.text)
        metric = {"metric": {"value": "90%", "label": "Requirements readiness"}, "status_line": "Ready", "details": [], "provenance": {"source": "persisted_ri_readiness", "record_count": 10}}
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
            evaluation = self.client.post("/api/projects/release-project/release-gate-evaluations", json={"release_reference": "Release A"})
            self.assertEqual(201, evaluation.status_code, evaluation.text)
            other = self.client.post("/api/projects/release-project/release-decisions", json={"release_reference": "Release B", "decision": "hold", "rationale": "Other release."})
            self.assertEqual(201, other.status_code, other.text)
            with Session(self.engine) as db:
                project = db.get(Project, "release-project")
                user = db.get(User, "release-manager")
                card = _metric_value(db, project, "Release Checklist", [], principal_email=user.email, principal_user_id=user.id)
            self.assertEqual("PASSED", card["metric"]["value"])
            details = {item["label"]: item["value"] for item in card["details"]}
            self.assertEqual("Release A", details["Release reference"])
            self.assertIn("no recorded decision", details["Matching recorded decision"])
            matching = self.client.post("/api/projects/release-project/release-decisions", json={"release_reference": "release a", "decision": "hold", "rationale": "Awaiting review."})
            self.assertEqual(201, matching.status_code, matching.text)
            with Session(self.engine) as db:
                project = db.get(Project, "release-project")
                user = db.get(User, "release-manager")
                card = _metric_value(db, project, "Release Checklist", [], principal_email=user.email, principal_user_id=user.id)
            self.assertEqual("HOLD", {item["label"]: item["value"] for item in card["details"]}["Matching recorded decision"])
            request = self.client.post("/api/projects/release-project/release-approvals", json={
                "release_reference": "Release A", "gate_name": "CAB approval", "approver_user_id": "release-approver",
                "due_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            })
            self.assertEqual(201, request.status_code, request.text)
            with Session(self.engine) as db:
                project = db.get(Project, "release-project")
                user = db.get(User, "release-manager")
                card = _metric_value(db, project, "Release Checklist", [], principal_email=user.email, principal_user_id=user.id)
            details = {item["label"]: item["value"] for item in card["details"]}
            self.assertIn("1 pending", details["Matching approval requests"])
            self.assertIn("newer approval request", details["Matching recorded decision"])
        changed = {**metric, "status_line": "Changed evidence"}
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[changed]), Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            stale = _metric_value(db, project, "Release Checklist", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("N/A", stale["metric"]["value"])
        self.assertIn("no longer matches", stale["details"][0]["value"])

    def test_gate_card_requires_current_policy_and_evidence_fingerprints(self) -> None:
        self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{
                "name": "Requirements ready",
                "source": "requirements_readiness",
                "operator": "at_least",
                "threshold": 80,
            }]},
        )
        metric = {
            "metric": {"value": "90%", "label": "Requirements readiness"},
            "status_line": "Current RI snapshot A",
            "details": [{"label": "Ready requirements", "value": "9 of 10"}],
            "provenance": {"source": "persisted_ri_readiness", "record_count": 10, "calculated_at": "2026-10-03T00:00:00+00:00"},
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, evaluated.status_code, evaluated.text)

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            with patch("app.release_gate_evaluation.live_card_metrics", return_value=[metric]):
                current_metric = _metric_value(
                    db, project, "Gate Status", [], principal_email=user.email, principal_user_id=user.id,
                )
            self.assertEqual("PASSED", current_metric["metric"]["value"])
            self.assertEqual(
                evaluated.json()["evaluated_at"],
                next(detail["value"] for detail in current_metric["details"] if detail["label"] == "Evaluated at (UTC)"),
            )

            changed_metric = {**metric, "status_line": "Current RI snapshot B"}
            with patch("app.release_gate_evaluation.live_card_metrics", return_value=[changed_metric]):
                stale_metric = _metric_value(
                    db, project, "Quality Gates", [], principal_email=user.email, principal_user_id=user.id,
                )
            self.assertEqual("N/A", stale_metric["metric"]["value"])
            self.assertIn("no longer matches", stale_metric["description"])

    def test_quality_certificate_requires_a_current_fully_passing_quality_evaluation(self) -> None:
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            unconfigured = _metric_value(db, project, "Quality Certificate", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("N/A", unconfigured["metric"]["value"])
        self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [{"name": "Requirements ready", "family": "quality", "source": "requirements_readiness", "operator": "at_least", "threshold": 80}]},
        )
        passing = {
            "metric": {"value": "90%", "label": "Requirements readiness"},
            "status_line": "Current RI snapshot A",
            "details": [{"label": "Ready requirements", "value": "9 of 10"}],
            "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
        }
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[passing]):
            self.assertEqual(201, self.client.post("/api/projects/release-project/release-gate-evaluations", json={"release_reference": "Release 2.4.0"}).status_code)
        with Session(self.engine) as db, patch("app.release_gate_evaluation.live_card_metrics", return_value=[passing]):
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            card = _metric_value(db, project, "Quality Certificate", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("1", card["metric"]["value"])
        self.assertEqual("certified releases", card["metric"]["label"])
        self.assertEqual("Issued · Release 2.4.0", card["details"][0]["value"])

        failing = {**passing, "metric": {"value": "50%", "label": "Requirements readiness"}, "status_line": "Current RI snapshot B"}
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=[failing]):
            self.client.post("/api/projects/release-project/release-gate-evaluations", json={"release_reference": "Release 2.5.0"})
        with Session(self.engine) as db, patch("app.release_gate_evaluation.live_card_metrics", return_value=[failing]):
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            card = _metric_value(db, project, "Quality Certificates", [], principal_email=user.email, principal_user_id=user.id)
        self.assertEqual("0", card["metric"]["value"])
        self.assertIn("Not certified", card["status_line"])

    def test_go_live_readiness_reports_only_current_configured_gate_evidence(self) -> None:
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            unconfigured = _metric_value(
                db, project, "Go-Live Readiness", [], principal_email=user.email, principal_user_id=user.id,
            )
        self.assertEqual("N/A", unconfigured["metric"]["value"])
        self.assertIn("No release-gate policies are configured", unconfigured["description"])

        saved = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [
                {"name": "Requirements ready", "source": "requirements_readiness", "operator": "at_least", "threshold": 80},
                {"name": "No open conflicts", "source": "open_conflicts", "operator": "at_most", "threshold": 0},
                {"name": "Line coverage", "source": "test_coverage", "operator": "at_least", "threshold": 80},
            ]},
        )
        self.assertEqual(200, saved.status_code, saved.text)
        metrics = [
            {
                "metric": {"value": "90%", "label": "Requirements readiness"},
                "status_line": "Current RI readiness",
                "details": [{"label": "Ready requirements", "value": "9 of 10"}],
                "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
            },
            {
                "metric": {"value": "2", "label": "Open RI conflicts"},
                "status_line": "Current RI conflict inventory",
                "details": [{"label": "Open conflicts", "value": "2"}],
                "provenance": {"source": "persisted_ri_conflicts", "record_count": 2},
            },
            {
                "metric": {"value": "N/A", "label": "Line coverage"},
                "status_line": "No current coverage report",
                "details": [],
                "provenance": {"source": "selected_test_coverage", "record_count": 0, "reason": "No report"},
            },
        ]
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=metrics):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, evaluated.status_code, evaluated.text)
        self.assertEqual(["passed", "failed", "needs_data"], [gate["status"] for gate in evaluated.json()["gates"]])

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            workspace = db.get(Workspace, "release-workspace")
            with patch("app.release_gate_evaluation.live_card_metrics", return_value=metrics):
                card = _metric_value(
                    db, project, "Go-Live Readiness", [], principal_email=user.email, principal_user_id=user.id,
                )
            workspace_card = _workspace_metric_value(db, workspace, "Go-Live Readiness")

        self.assertEqual("1/3", card["metric"]["value"])
        self.assertEqual("configured gates passed", card["metric"]["label"])
        self.assertIn("1/3 configured gates passed", card["status_line"])
        self.assertIn("1 failed", card["status_line"])
        self.assertIn("1 need data", card["status_line"])
        self.assertIn("not an overall go-live readiness verdict", card["description"])
        self.assertEqual("N/A", workspace_card["metric"]["value"])
        self.assertIn("project-scoped", workspace_card["description"])

    def test_release_blockers_count_failed_gates_but_not_gates_needing_data(self) -> None:
        saved = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [
                {"name": "Requirements ready", "source": "requirements_readiness", "operator": "at_least", "threshold": 80},
                {"name": "No open conflicts", "source": "open_conflicts", "operator": "at_most", "threshold": 0},
            ]},
        )
        self.assertEqual(200, saved.status_code, saved.text)
        metrics = [
            {
                "metric": {"value": "70%", "label": "Requirements readiness"},
                "status_line": "Current RI readiness",
                "details": [{"label": "Ready requirements", "value": "7 of 10"}],
                "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
            },
            {
                "metric": {"value": "N/A", "label": "Open RI conflicts"},
                "status_line": "No current conflict evidence",
                "details": [],
                "provenance": {"source": "persisted_ri_conflicts", "record_count": 0, "reason": "No current inventory"},
            },
        ]
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=metrics):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, evaluated.status_code, evaluated.text)
        self.assertEqual(["failed", "needs_data"], [gate["status"] for gate in evaluated.json()["gates"]])

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            workspace = db.get(Workspace, "release-workspace")
            with patch("app.release_gate_evaluation.live_card_metrics", return_value=metrics):
                card = _metric_value(
                    db, project, "Release Blockers", [], principal_email=user.email, principal_user_id=user.id,
                )
                qa_card = _metric_value(
                    db, project, "QA Gate Blocker", [], principal_email=user.email, principal_user_id=user.id,
                )
            workspace_card = _workspace_metric_value(db, workspace, "Release Blockers")

        self.assertEqual("1", card["metric"]["value"])
        self.assertEqual("failed configured gates", card["metric"]["label"])
        self.assertIn({"label": "Confirmed failed configured gates", "value": "1"}, card["details"])
        self.assertIn({"label": "Configured gates needing data", "value": "1"}, card["details"])
        self.assertIn("not counted as confirmed blockers", card["description"])
        self.assertEqual("1", qa_card["metric"]["value"])
        self.assertEqual("confirmed QA gate blockers", qa_card["metric"]["label"])
        self.assertIn({"label": "Configured gates needing data", "value": "1"}, qa_card["details"])
        self.assertEqual("N/A", workspace_card["metric"]["value"])
        self.assertIn("project-scoped", workspace_card["description"])

    def test_security_gate_cards_are_isolated_and_missing_findings_cannot_pass(self) -> None:
        configured = self.client.put(
            "/api/projects/release-project/release-gate-policies",
            json={"policies": [
                {
                    "name": "Requirements ready",
                    "family": "quality",
                    "source": "requirements_readiness",
                    "operator": "at_least",
                    "threshold": 80,
                },
                {
                    "name": "No open findings",
                    "family": "security",
                    "source": "security_findings",
                    "operator": "at_most",
                    "threshold": 0,
                },
            ]},
        )
        self.assertEqual(200, configured.status_code, configured.text)

        requirements_metric = {
            "metric": {"value": "90%", "label": "Requirements readiness"},
            "status_line": "One current RI requirement snapshot",
            "details": [{"label": "Ready requirements", "value": "9 of 10"}],
            "provenance": {"source": "persisted_ri_readiness", "record_count": 10},
        }
        unavailable_security_metric = {
            "metric": {"value": "N/A", "label": "Open security findings"},
            "status_line": "No complete current selected security inventory",
            "description": "Connect a supported security source.",
            "details": [],
            "provenance": {"source": "security_finding_or_sarif", "record_count": 0, "reason": "No current inventory"},
        }
        measured = [requirements_metric, unavailable_security_metric]
        with patch("app.release_gate_evaluation.live_card_metrics", return_value=measured):
            evaluated = self.client.post(
                "/api/projects/release-project/release-gate-evaluations",
                json={"release_reference": "Release 2.4.0"},
            )
        self.assertEqual(201, evaluated.status_code, evaluated.text)
        self.assertEqual("needs_data", evaluated.json()["status"])
        self.assertEqual(["quality", "security"], [gate["family"] for gate in evaluated.json()["gates"]])
        self.assertEqual("needs_data", evaluated.json()["gates"][1]["status"])

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            user = db.get(User, "release-manager")
            with patch("app.release_gate_evaluation.live_card_metrics", return_value=measured):
                security_status = _metric_value(
                    db, project, "Security Gate Status", [], principal_email=user.email, principal_user_id=user.id,
                )
                security_release = _metric_value(
                    db, project, "Security Release Gate", [], principal_email=user.email, principal_user_id=user.id,
                )
                quality_status = _metric_value(
                    db, project, "Quality Gates", [], principal_email=user.email, principal_user_id=user.id,
                )
                qa_blockers = _metric_value(
                    db, project, "QA Gate Blocker", [], principal_email=user.email, principal_user_id=user.id,
                )

        self.assertEqual("NEEDS DATA", security_status["metric"]["value"])
        self.assertEqual("NEEDS DATA", security_release["metric"]["value"])
        self.assertIn("not a comprehensive security verdict", security_status["description"])
        self.assertEqual("PASSED", quality_status["metric"]["value"])
        self.assertEqual("0", qa_blockers["metric"]["value"])
        self.assertIn({"label": "Configured gates needing data", "value": "0"}, qa_blockers["details"])

    def test_onboarding_gate_approver_role_is_a_default_and_excludes_requester(self) -> None:
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            project.configuration = {"gateApprover": "Engineering Manager"}
            db.commit()

        response = self.client.get("/api/projects/release-project/release-governance")
        self.assertEqual(200, response.status_code, response.text)
        snapshot = response.json()
        self.assertEqual("Eng Manager", snapshot["preferred_approver_role"])
        self.assertNotIn("release-manager", {item["id"] for item in snapshot["approvers"]})
        self.assertIn("release-approver-3", {item["id"] for item in snapshot["approvers"]})
        self.assertNotIn("email", snapshot["approvers"][0])

    def test_assigned_approval_workflow_and_project_workspace_cards(self) -> None:
        created = self._request()
        approval_id = created["id"]
        self.assertEqual("pending", created["status"])

        duplicate = self.client.post(
            "/api/projects/release-project/release-approvals",
            json={
                "release_reference": "release 2.4.0", "gate_name": "cab APPROVAL",
                "approver_user_id": "release-approver",
                "due_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            },
        )
        self.assertEqual(409, duplicate.status_code)

        decision_before_approval = self.client.post(
            "/api/projects/release-project/release-decisions",
            json={"release_reference": "Release 2.4.0", "decision": "go", "rationale": "Release approved."},
        )
        self.assertEqual(409, decision_before_approval.status_code)

        snapshot = self.client.get("/api/projects/release-project/release-governance")
        self.assertEqual(200, snapshot.status_code, snapshot.text)
        self.assertEqual("no-store", snapshot.headers["cache-control"])
        self.assertTrue(snapshot.json()["can_manage"])
        self.assertEqual("CAB Approver", snapshot.json()["approvals"][0]["approver"])
        self.assertNotIn("approver@example.test", snapshot.text)

        outsider = self.client.post(
            "/api/projects/outside-project/release-approvals",
            json={
                "release_reference": "Release 2.4.0", "gate_name": "CAB approval",
                "approver_user_id": "release-approver",
                "due_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            },
        )
        self.assertEqual(404, outsider.status_code)

        self.principal = Principal(subject="release-approver", display_name="CAB Approver", email="approver@example.test", role="Stakeholder")
        denied = self.client.post(
            "/api/projects/release-project/release-approvals",
            json={
                "release_reference": "Release 2.4.0", "gate_name": "CAB approval",
                "approver_user_id": "release-approver",
                "due_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            },
        )
        self.assertEqual(403, denied.status_code)

        self.principal = Principal(subject="release-approver-2", display_name="Security Approver", email="approver2@example.test", role="DevSecOps")
        wrong_assignment = self.client.post(
            f"/api/release-approvals/{approval_id}/decision", json={"decision": "approved"},
        )
        self.assertEqual(403, wrong_assignment.status_code)
        self.principal = Principal(subject="release-approver", display_name="CAB Approver", email="approver@example.test", role="Stakeholder")
        approved = self.client.post(
            f"/api/release-approvals/{approval_id}/decision",
            json={"decision": "approved", "comment": "Change evidence reviewed."},
        )
        self.assertEqual(200, approved.status_code, approved.text)
        self.assertEqual("approved", approved.json()["status"])
        self.assertIsNotNone(approved.json()["decided_at"])
        duplicate_decision = self.client.post(
            f"/api/release-approvals/{approval_id}/decision", json={"decision": "rejected"},
        )
        self.assertEqual(409, duplicate_decision.status_code)

        self.principal = Principal(subject="release-manager", display_name="Release Manager", email="manager@example.test", role="Release Manager")
        recorded = self.client.post(
            "/api/projects/release-project/release-decisions",
            json={"release_reference": "Release 2.4.0", "decision": "go", "rationale": "CAB approved; release manager records GO."},
        )
        self.assertEqual(201, recorded.status_code, recorded.text)
        self.assertEqual("go", recorded.json()["decision"])

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            workspace = db.get(Workspace, "release-workspace")
            pending_project = _metric_value(db, project, "Pending Approvals", [])
            pending_workspace = _workspace_metric_value(db, workspace, "Pending Approvals")
            decision_project = _metric_value(db, project, "Go / No-Go Decision", [])
            decision_workspace = _workspace_metric_value(db, workspace, "Go / No-Go Decision")
            self.assertEqual("0", pending_project["metric"]["value"])
            self.assertEqual("0", pending_workspace["metric"]["value"])
            self.assertEqual("GO", decision_project["metric"]["value"])
            self.assertEqual("GO", decision_workspace["metric"]["value"])
            self.assertIn("does not certify automated gates", decision_project["description"])

        self._request(approver_id="release-approver-2", gate="Security review")
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            pending = _metric_value(db, project, "Pending Approvals", [])
            stale_decision = _metric_value(db, project, "Go / No-Go Decision", [])
            self.assertEqual("1", pending["metric"]["value"])
            self.assertIn({"label": "Overdue pending requests", "value": "0"}, pending["details"])
            self.assertEqual("N/A", stale_decision["metric"]["value"])
            self.assertIn("newer approval request", stale_decision["description"])
            audit_actions = set(db.scalars(select(AuditEvent.action)).all())
            self.assertTrue({"release.approval.requested", "release.approval.decided", "release.decision.recorded"}.issubset(audit_actions))
            self.assertEqual(2, len(db.scalars(select(ReleaseApproval)).all()))
            self.assertEqual(1, len(db.scalars(select(ReleaseDecision)).all()))

    def test_approval_assignment_timezone_and_go_decision_requirements(self) -> None:
        self_assignment = self.client.post(
            "/api/projects/release-project/release-approvals",
            json={
                "release_reference": "Release 2.4.0", "gate_name": "CAB approval",
                "approver_user_id": "release-manager", "due_at": "2026-10-10T12:00:00Z",
            },
        )
        self.assertEqual(422, self_assignment.status_code)
        naive_due_date = self.client.post(
            "/api/projects/release-project/release-approvals",
            json={
                "release_reference": "Release 2.4.0", "gate_name": "CAB approval",
                "approver_user_id": "release-approver", "due_at": "2026-10-10T12:00:00",
            },
        )
        self.assertEqual(422, naive_due_date.status_code)
        no_approval_go = self.client.post(
            "/api/projects/release-project/release-decisions",
            json={"release_reference": "Release 2.4.0", "decision": "go", "rationale": "Unapproved."},
        )
        self.assertEqual(409, no_approval_go.status_code)
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            empty_approval_metric = _metric_value(db, project, "Pending Approvals", [])
            empty_decision_metric = _metric_value(db, project, "Go / No-Go Decision", [])
            self.assertEqual("N/A", empty_approval_metric["metric"]["value"])
            self.assertEqual("N/A", empty_decision_metric["metric"]["value"])

    def test_rollback_plan_requires_current_pass_and_independent_verification(self) -> None:
        plan_payload = {
            "release_reference": "Release 2.4.0",
            "target_environment": "Production",
            "trigger_criteria": "Error budget burn exceeds the release threshold for five minutes.",
            "procedure_steps": ["Stop promotion", "Restore the prior signed artifact", "Confirm health checks"],
            "success_criteria": "Service health returns to baseline and the release owner confirms recovery.",
            "status": "active",
        }
        created = self.client.post("/api/projects/release-project/rollback-plans", json=plan_payload)
        self.assertEqual(201, created.status_code, created.text)
        plan_id = created.json()["id"]
        self.assertNotIn("plan_fingerprint", created.json())

        duplicate = self.client.post("/api/projects/release-project/rollback-plans", json=plan_payload)
        self.assertEqual(409, duplicate.status_code)

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            plan_count = _metric_value(db, project, "Rollback Plan", [])
            no_exercise = _metric_value(db, project, "Rollback Readiness", [])
        self.assertEqual("1", plan_count["metric"]["value"])
        self.assertEqual("0/1", no_exercise["metric"]["value"])
        self.assertIn("NOT TESTED", no_exercise["details"][0]["value"])

        self.principal = Principal(subject="release-approver-2", display_name="Security Approver", email="approver2@example.test", role="DevSecOps")
        exercise_response = self.client.post(
            f"/api/projects/release-project/rollback-plans/{plan_id}/exercises",
            json={"outcome": "passed", "summary": "Manual staging exercise completed; service health and rollback checkpoints recorded."},
        )
        self.assertEqual(201, exercise_response.status_code, exercise_response.text)
        exercise_id = exercise_response.json()["id"]
        self.assertFalse(exercise_response.json()["can_verify"])
        self_verification = self.client.post(
            f"/api/projects/release-project/rollback-plans/{plan_id}/exercises/{exercise_id}/verification",
            json={"decision": "verified", "note": "I tested this myself."},
        )
        self.assertEqual(409, self_verification.status_code)

        self.principal = Principal(subject="release-manager", display_name="Release Manager", email="manager@example.test", role="Release Manager")
        verified = self.client.post(
            f"/api/projects/release-project/rollback-plans/{plan_id}/exercises/{exercise_id}/verification",
            json={"decision": "verified", "note": "Reviewed the exercise record and attached health-check evidence."},
        )
        self.assertEqual(200, verified.status_code, verified.text)
        self.assertEqual("verified", verified.json()["verification_status"])

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            ready = _metric_value(db, project, "Rollback Readiness", [])
        self.assertEqual("1/1", ready["metric"]["value"])
        self.assertIn("does not prove production execution", ready["description"])

        self.principal = Principal(subject="release-approver-2", display_name="Security Approver", email="approver2@example.test", role="DevSecOps")
        failed_exercise = self.client.post(
            f"/api/projects/release-project/rollback-plans/{plan_id}/exercises",
            json={"outcome": "failed", "summary": "The health-check criterion did not recover within the documented window."},
        )
        self.assertEqual(201, failed_exercise.status_code, failed_exercise.text)
        self.principal = Principal(subject="release-manager", display_name="Release Manager", email="manager@example.test", role="Release Manager")
        failed_verification = self.client.post(
            f"/api/projects/release-project/rollback-plans/{plan_id}/exercises/{failed_exercise.json()['id']}/verification",
            json={"decision": "verified", "note": "Confirmed the failure against the stated success criteria."},
        )
        self.assertEqual(200, failed_verification.status_code, failed_verification.text)
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            latest_failed = _metric_value(db, project, "Rollback Readiness", [])
        self.assertEqual("0/1", latest_failed["metric"]["value"])
        self.assertIn("FAILED", latest_failed["details"][0]["value"])

        updated = self.client.put(
            f"/api/projects/release-project/rollback-plans/{plan_id}",
            json={**plan_payload, "success_criteria": "Health checks pass and the service owner confirms recovery."},
        )
        self.assertEqual(200, updated.status_code, updated.text)
        history = self.client.get("/api/projects/release-project/rollback-plans")
        self.assertEqual(200, history.status_code, history.text)
        exercise = history.json()["plans"][0]["exercises"][0]
        self.assertFalse(exercise["plan_current"])
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            stale = _metric_value(db, project, "Rollback Readiness", [])
            workspace = db.get(Workspace, "release-workspace")
            workspace_rollup = _workspace_metric_value(db, workspace, "Rollback Readiness")
            actions = set(db.scalars(select(AuditEvent.action)).all())
        self.assertEqual("0/1", stale["metric"]["value"])
        self.assertIn("STALE PLAN REVISION", stale["details"][0]["value"])
        self.assertEqual("N/A", workspace_rollup["metric"]["value"])
        self.assertTrue({
            "release.rollback_plan.created",
            "release.rollback_plan.updated",
            "release.rollback_exercise.recorded",
            "release.rollback_exercise.verified",
        }.issubset(actions))

    def test_auto_rollback_readiness_uses_exact_provider_operation_and_current_inventory(self) -> None:
        now = datetime.now(timezone.utc)
        failed_at = now - timedelta(minutes=8)
        rollback_at = now - timedelta(minutes=3)
        self._add_github_deployment_inventory([
            {
                "id": "9101", "status": "failed", "environment_name": "Production",
                "ref": "release-4.0", "revision": "f" * 40,
                "operation_name": "deploy-production", "deployed_at": failed_at,
            },
            {
                "id": "9102", "status": "success", "environment_name": "Production",
                "ref": "release-3.9", "revision": "e" * 40,
                "operation_name": "automatic-rollback", "deployed_at": rollback_at,
            },
        ])
        payload = {
            "release_reference": "release-4.0",
            "target_environment": "Production",
            "rollback_reference": "e" * 40,
            "automation_provider": "github",
            "automation_operation": "automatic-rollback",
            "trigger_criteria": "A sustained production error-budget breach is observed.",
            "procedure_steps": ["Restore the previous release"],
            "success_criteria": "Provider reports the rollback deployment as successful.",
            "status": "active",
        }
        partial = self.client.post(
            "/api/projects/release-project/rollback-plans",
            json={**payload, "automation_operation": None},
        )
        self.assertEqual(422, partial.status_code)

        created = self.client.post("/api/projects/release-project/rollback-plans", json=payload)
        self.assertEqual(201, created.status_code, created.text)
        self.assertEqual("e" * 40, created.json()["rollback_reference"])
        self.assertEqual("github", created.json()["automation_provider"])

        snapshot = self.client.get("/api/projects/release-project/rollback-plans")
        self.assertEqual(200, snapshot.status_code, snapshot.text)
        self.assertIn(
            {"provider": "github", "operation_kind": "task", "operation_name": "automatic-rollback"},
            snapshot.json()["deployment_options"]["rollback_operations"],
        )

        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            metric = _metric_value(db, project, "Auto-Rollback Readiness", _live_source_rows(db, project.id))
            workspace = db.get(Workspace, "release-workspace")
            workspace_metric = _workspace_metric_value(db, workspace, "Auto-Rollback Readiness")
        self.assertEqual("1/1", metric["metric"]["value"], metric)
        self.assertIn("does not prove that the trigger was automatic", metric["description"])
        self.assertIn("Provider-reported success", metric["details"][1]["value"])
        self.assertEqual("N/A", workspace_metric["metric"]["value"])

        with Session(self.engine) as db:
            record = db.get(SourceRecord, "release-deploy-attempt-9102")
            record.payload = {**record.payload, "operation_name": "Automatic-Rollback"}
            db.commit()
            project = db.get(Project, "release-project")
            mismatch = _metric_value(db, project, "Auto-Rollback Readiness", _live_source_rows(db, project.id))
        self.assertEqual("0/1", mismatch["metric"]["value"])
        self.assertIn("Not observed after failure", mismatch["details"][1]["value"])

        with Session(self.engine) as db:
            marker = db.get(SourceRecord, "release-deploy-marker")
            marker.payload = {**marker.payload, "rollback_operation_metadata_complete": False}
            db.commit()
            project = db.get(Project, "release-project")
            incomplete = _metric_value(db, project, "Auto-Rollback Readiness", _live_source_rows(db, project.id))
        self.assertEqual("N/A", incomplete["metric"]["value"])

    def test_auto_rollback_readiness_supports_gitlab_deployment_jobs(self) -> None:
        now = datetime.now(timezone.utc)
        failed_at = now - timedelta(minutes=8)
        rollback_at = now - timedelta(minutes=3)
        self._add_gitlab_deployment_inventory([
            {
                "id": "9201", "status": "failed", "environment_name": "Production",
                "ref": "release-5.0", "revision": "a" * 40,
                "operation_name": "deploy-production", "deployed_at": failed_at,
            },
            {
                "id": "9202", "status": "success", "environment_name": "Production",
                "ref": "release-4.9", "revision": "b" * 40,
                "operation_name": "rollback-production", "deployed_at": rollback_at,
            },
        ])
        payload = {
            "release_reference": "release-5.0",
            "target_environment": "Production",
            "rollback_reference": "b" * 40,
            "automation_provider": "gitlab",
            "automation_operation": "rollback-production",
            "trigger_criteria": "The release failure threshold is reached.",
            "procedure_steps": ["Restore the previous release"],
            "success_criteria": "Provider reports the rollback deployment as successful.",
            "status": "active",
        }
        created = self.client.post("/api/projects/release-project/rollback-plans", json=payload)
        self.assertEqual(201, created.status_code, created.text)
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            metric = _metric_value(db, project, "Auto-Rollback Readiness", _live_source_rows(db, project.id))
        self.assertEqual("1/1", metric["metric"]["value"], metric)

    def test_rollback_workflow_is_member_scoped_and_role_restricted(self) -> None:
        payload = {
            "release_reference": "Release 3.0",
            "target_environment": "Staging",
            "trigger_criteria": "Explicit failure threshold is reached.",
            "procedure_steps": ["Restore last known good build"],
            "success_criteria": "Health checks pass.",
        }
        self.principal = Principal(subject="release-approver", display_name="CAB Approver", email="approver@example.test", role="Stakeholder")
        denied = self.client.post("/api/projects/release-project/rollback-plans", json=payload)
        self.assertEqual(403, denied.status_code)
        denied_test = self.client.post(
            "/api/projects/release-project/rollback-plans/missing/exercises",
            json={"outcome": "passed", "summary": "No test."},
        )
        self.assertEqual(403, denied_test.status_code)

        self.principal = Principal(subject="release-manager", display_name="Release Manager", email="manager@example.test", role="Release Manager")
        with Session(self.engine) as db:
            project = db.get(Project, "release-project")
            empty_plans = _metric_value(db, project, "Rollback Plan", [])
            empty_readiness = _metric_value(db, project, "Rollback Readiness", [])
        self.assertEqual("0", empty_plans["metric"]["value"])
        self.assertEqual("N/A", empty_readiness["metric"]["value"])
        outside_project = self.client.post("/api/projects/outside-project/rollback-plans", json=payload)
        self.assertEqual(404, outside_project.status_code)
        invalid_status = self.client.post("/api/projects/release-project/rollback-plans", json={**payload, "status": "ready"})
        self.assertEqual(422, invalid_status.status_code)


if __name__ == "__main__":
    unittest.main()
