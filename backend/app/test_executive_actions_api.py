from __future__ import annotations

import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import Base, get_db
from app.executive_actions_api import router
from app.models import (
    AcceptanceCriterion,
    AuditEvent,
    Conflict,
    ExecutiveActionWorkflowEvent,
    Project,
    Requirement,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.schemas import Principal


class ExecutiveActionApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, Conflict.__table__, AcceptanceCriterion.__table__,
            AuditEvent.__table__, ExecutiveActionWorkflowEvent.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=self.tables)
        self.db_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.principal = Principal(subject="action-manager", display_name="Action Manager", role="Eng Manager")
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
        Base.metadata.drop_all(self.engine, tables=self.tables)
        self.engine.dispose()

    def _seed(self) -> None:
        with self.db_factory() as db:
            manager = User(
                id="action-manager-user", subject="action-manager", display_name="Action Manager", role="Eng Manager",
            )
            owner = User(
                id="action-owner-user", subject="action-owner", display_name="Assigned Owner", role="Developer",
            )
            other = User(
                id="action-other-user", subject="action-other", display_name="Other Member", role="QA Engineer",
            )
            workspace = Workspace(id="action-workspace", name="Action Workspace", slug="action-workspace")
            project = Project(
                id="action-project", workspace_id=workspace.id, name="Action Project", slug="action-project",
            )
            other_project = Project(
                id="action-other-project", workspace_id=workspace.id, name="Other Project", slug="action-other-project",
            )
            requirement = Requirement(
                id="action-requirement", workspace_id=workspace.id, project_id=project.id,
                created_by=manager.id, title="Current requirement", description="A requirement with evidence.",
            )
            other_requirement = Requirement(
                id="other-requirement", workspace_id=workspace.id, project_id=other_project.id,
                created_by=manager.id, title="Other project requirement", description="Must remain project-scoped.",
            )
            db.add_all([manager, owner, other, workspace, project, other_project, requirement, other_requirement])
            db.flush()
            db.add_all([
                WorkspaceMembership(id="action-manager-membership", workspace_id=workspace.id, user_id=manager.id, role="Eng Manager"),
                WorkspaceMembership(id="action-owner-membership", workspace_id=workspace.id, user_id=owner.id, role="Developer"),
                WorkspaceMembership(id="action-other-membership", workspace_id=workspace.id, user_id=other.id, role="QA Engineer"),
                Conflict(
                    id="action-conflict", requirement_id=requirement.id, summary="Resolve the integration boundary.",
                    severity="high", recommendation="Confirm the owner of the external contract.", status="open",
                ),
                AcceptanceCriterion(
                    id="action-criterion", requirement_id=requirement.id,
                    text="Given the service is ready, when a request arrives, then it is accepted.",
                    status="pending", priority="medium",
                ),
                Conflict(
                    id="other-conflict", requirement_id=other_requirement.id,
                    summary="This belongs to another project.", severity="critical", status="open",
                ),
            ])
            db.commit()

    def _set_principal(self, subject: str, name: str, role: str) -> None:
        self.principal = Principal(subject=subject, display_name=name, role=role)

    def test_action_list_is_project_and_workspace_scoped_to_current_ri_evidence(self) -> None:
        project_response = self.client.get("/api/projects/action-project/executive-actions")
        self.assertEqual(200, project_response.status_code, project_response.text)
        project_data = project_response.json()
        self.assertTrue(project_data["can_assign"])
        self.assertEqual(
            {"conflict:action-conflict", "acceptance_criterion:action-criterion"},
            {item["id"] for item in project_data["actions"]},
        )
        self.assertIn("action-owner-user", {item["id"] for item in project_data["assignees"]})
        self.assertTrue(all(item["workflow"]["status"] == "open" for item in project_data["actions"]))

        workspace_response = self.client.get("/api/workspaces/action-workspace/executive-actions")
        self.assertEqual(200, workspace_response.status_code, workspace_response.text)
        workspace_data = workspace_response.json()
        self.assertEqual(3, len(workspace_data["actions"]))
        self.assertIn("Other Project", {item["project_name"] for item in workspace_data["actions"]})

        self._set_principal("action-owner", "Assigned Owner", "Developer")
        owner_response = self.client.get("/api/projects/action-project/executive-actions")
        self.assertEqual(200, owner_response.status_code)
        self.assertFalse(owner_response.json()["can_assign"])
        self.assertEqual([], owner_response.json()["assignees"])

    def test_manager_assigns_action_and_owner_updates_status_with_append_only_audit(self) -> None:
        initial = self.client.get("/api/projects/action-project/executive-actions").json()
        action = next(item for item in initial["actions"] if item["id"] == "conflict:action-conflict")
        path = f"/api/projects/action-project/executive-actions/{action['id']}/workflow"

        assigned = self.client.post(path, json={
            "source_fingerprint": action["source_fingerprint"],
            "assigned_user_id": "action-owner-user",
            "status": "in_progress",
        })
        self.assertEqual(201, assigned.status_code, assigned.text)
        self.assertEqual("action-owner-user", assigned.json()["action"]["workflow"]["assigned_user_id"])

        self._set_principal("action-owner", "Assigned Owner", "Developer")
        current = self.client.get("/api/projects/action-project/executive-actions").json()
        owned = next(item for item in current["actions"] if item["id"] == action["id"])
        self.assertTrue(owned["can_update_status"])
        update_status = self.client.post(path, json={
            "source_fingerprint": owned["source_fingerprint"],
            "assigned_user_id": "action-owner-user",
            "status": "blocked",
        })
        self.assertEqual(201, update_status.status_code, update_status.text)
        self.assertEqual("blocked", update_status.json()["action"]["workflow"]["status"])

        self._set_principal("action-other", "Other Member", "QA Engineer")
        forbidden = self.client.post(path, json={
            "source_fingerprint": owned["source_fingerprint"],
            "assigned_user_id": "action-other-user",
            "status": "done",
        })
        self.assertEqual(403, forbidden.status_code)

        with self.db_factory() as db:
            self.assertEqual(2, db.scalar(select(func.count()).select_from(ExecutiveActionWorkflowEvent)))
            self.assertEqual(2, db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.entity_type == "executive_action_workflow")))

    def test_source_change_stales_workflow_and_unknown_assignees_are_rejected(self) -> None:
        initial = self.client.get("/api/projects/action-project/executive-actions").json()
        action = next(item for item in initial["actions"] if item["id"] == "conflict:action-conflict")
        path = f"/api/projects/action-project/executive-actions/{action['id']}/workflow"
        invalid_assignee = self.client.post(path, json={
            "source_fingerprint": action["source_fingerprint"],
            "assigned_user_id": "not-a-workspace-member",
            "status": "open",
        })
        self.assertEqual(404, invalid_assignee.status_code)

        assigned = self.client.post(path, json={
            "source_fingerprint": action["source_fingerprint"],
            "assigned_user_id": "action-owner-user",
            "status": "in_progress",
        })
        self.assertEqual(201, assigned.status_code, assigned.text)
        with self.db_factory() as db:
            conflict = db.get(Conflict, "action-conflict")
            conflict.summary = "The source changed after assignment."
            db.commit()

        self._set_principal("action-owner", "Assigned Owner", "Developer")
        changed = self.client.get("/api/projects/action-project/executive-actions").json()
        stale_action = next(item for item in changed["actions"] if item["id"] == action["id"])
        self.assertTrue(stale_action["workflow"]["stale"])
        self.assertEqual("open", stale_action["workflow"]["status"])
        self.assertIsNone(stale_action["workflow"]["assigned_user_id"])
        stale_owner_update = self.client.post(path, json={
            "source_fingerprint": stale_action["source_fingerprint"],
            "assigned_user_id": None,
            "status": "done",
        })
        self.assertEqual(403, stale_owner_update.status_code)


if __name__ == "__main__":
    unittest.main()
