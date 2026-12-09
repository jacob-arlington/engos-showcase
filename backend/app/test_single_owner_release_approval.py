"""Single-owner self-approval is explicit, server-enforced, and never shown as independent review."""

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
    AuditEvent,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    ReleaseApproval,
    ReleaseDecision,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.project_card_metrics import _metric_value
from app.release_governance_api import SINGLE_OWNER_SELF_APPROVAL_LABEL, router as release_governance_router
from app.schemas import Principal

LABEL = "Single-owner self-approval — no independent reviewer"


class SingleOwnerReleaseApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        self.tables = [
            User.__table__, Workspace.__table__, Project.__table__, WorkspaceMembership.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
            ReleaseApproval.__table__, ReleaseDecision.__table__, AuditEvent.__table__,
        ]
        for table in self.tables:
            table.create(self.engine)
        with Session(self.engine) as db:
            db.add_all([
                User(id="owner", subject="owner", email="owner@example.test", display_name="Solo Owner", role="Admin"),
                User(id="second", subject="second", email="second@example.test", display_name="Second Member", role="Stakeholder"),
                Workspace(id="solo-workspace", name="Solo", slug="solo-workspace"),
            ])
            db.flush()
            db.add_all([
                Project(id="solo-project", workspace_id="solo-workspace", name="Solo Project", slug="solo-project"),
                WorkspaceMembership(id="owner-member", workspace_id="solo-workspace", user_id="owner", role="Admin"),
            ])
            db.commit()
        self.principal = Principal(subject="owner", display_name="Solo Owner", email="owner@example.test", role="Admin")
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

    def _request(self, approver_id: str = "owner"):
        return self.client.post("/api/projects/solo-project/release-approvals", json={
            "release_reference": "b90e0e9c", "gate_name": "Release sign-off", "approver_user_id": approver_id,
            "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        })

    def _add_second_member(self, role: str = "Stakeholder") -> None:
        with Session(self.engine) as db:
            db.add(WorkspaceMembership(id="second-member", workspace_id="solo-workspace", user_id="second", role=role))
            db.commit()

    def test_sole_manager_can_self_approve_and_go_is_labelled(self) -> None:
        self.assertEqual(LABEL, SINGLE_OWNER_SELF_APPROVAL_LABEL)
        governance = self.client.get("/api/projects/solo-project/release-governance").json()
        self.assertEqual([{
            "id": "owner", "display_name": "Solo Owner", "role": "Admin",
            "self_approval_single_owner": True, "label": LABEL,
        }], governance["approvers"])

        created = self._request()
        self.assertEqual(201, created.status_code, created.text)
        approval = created.json()
        self.assertTrue(approval["self_approval_single_owner"])
        self.assertEqual(LABEL, approval["approval_basis_label"])
        self.assertTrue(approval["can_decide"])

        decided = self.client.post(f"/api/release-approvals/{approval['id']}/decision", json={"decision": "approved", "comment": "Checked CI"})
        self.assertEqual(200, decided.status_code, decided.text)
        self.assertTrue(decided.json()["self_approval_single_owner"])

        go = self.client.post("/api/projects/solo-project/release-decisions", json={
            "release_reference": "b90e0e9c", "decision": "go", "rationale": "All CI checks green.",
        })
        self.assertEqual(201, go.status_code, go.text)
        self.assertTrue(go.json()["single_owner_self_approval"])
        self.assertEqual(LABEL, go.json()["approval_basis_label"])

        history = self.client.get("/api/projects/solo-project/release-governance").json()
        self.assertTrue(history["approvals"][0]["self_approval_single_owner"])
        self.assertTrue(history["decisions"][0]["single_owner_self_approval"])

        with Session(self.engine) as db:
            project = db.get(Project, "solo-project")
            card = _metric_value(db, project, "Release Decision Status", [])
            self.assertEqual("GO", card["metric"]["value"])
            self.assertTrue(card["single_owner_self_approval"])
            self.assertTrue(card["provenance"]["single_owner_self_approval"])
            self.assertIn({"label": "Approval basis", "value": LABEL}, card["details"])
            self.assertIn("no independent reviewer", card["description"])
            queue = _metric_value(db, project, "Pending Approvals", [])
            self.assertTrue(any(row["label"] == LABEL for row in queue.get("details", [])), queue)
            audit = db.scalars(select(AuditEvent).where(AuditEvent.action == "release.approval.requested")).one()
            self.assertTrue(audit.details["self_approval_single_owner"])

    def test_self_approval_rejected_with_a_second_active_member(self) -> None:
        self._add_second_member()
        governance = self.client.get("/api/projects/solo-project/release-governance").json()
        self.assertEqual(["second"], [row["id"] for row in governance["approvers"]])
        self.assertNotIn("self_approval_single_owner", governance["approvers"][0])
        denied = self._request()
        self.assertEqual(422, denied.status_code)
        self.assertIn("sole active member", denied.json()["detail"])

    def test_self_approval_requires_a_release_manager_role(self) -> None:
        with Session(self.engine) as db:
            db.get(WorkspaceMembership, "owner-member").role = "Developer"
            db.commit()
        self.assertEqual(403, self._request().status_code)

    def test_pending_self_approval_cannot_be_approved_after_a_second_member_joins(self) -> None:
        approval = self._request().json()
        self._add_second_member()
        late = self.client.post(f"/api/release-approvals/{approval['id']}/decision", json={"decision": "approved"})
        self.assertEqual(409, late.status_code)
        self.assertIn("another active member", late.json()["detail"])
        rejected = self.client.post(f"/api/release-approvals/{approval['id']}/decision", json={"decision": "rejected"})
        self.assertEqual(200, rejected.status_code)

    def test_independent_approval_is_not_labelled(self) -> None:
        self._add_second_member()
        approval = self._request("second").json()
        self.assertFalse(approval["self_approval_single_owner"])
        self.assertIsNone(approval["approval_basis_label"])


if __name__ == "__main__":
    unittest.main()
