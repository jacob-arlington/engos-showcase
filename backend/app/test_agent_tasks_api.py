"""Workspace-scoped API and lifecycle tests for persisted EngOS AI task telemetry."""

import unittest
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.agent_task_tracking import claim_queued_agent_task, queue_agent_task, transition_agent_task
from app.agent_tasks_api import router
from app.auth import current_principal
from app.database import Base, get_db
from app.models import AgentTaskRun, Project, User, Workspace, WorkspaceMembership
from app.schemas import Principal


class AgentTaskApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine, tables=[
            User.__table__, Workspace.__table__, Project.__table__,
            WorkspaceMembership.__table__, AgentTaskRun.__table__,
        ])
        self.now = datetime.now(timezone.utc)
        with Session(self.engine) as db:
            user = User(id="agent-user", subject="dev:agent-user", display_name="Agent Owner", role="Admin")
            workspace = Workspace(id="agent-workspace", name="Agent Workspace", slug="agent-workspace")
            other_workspace = Workspace(id="other-workspace", name="Other Workspace", slug="other-workspace")
            db.add_all([user, workspace, other_workspace])
            db.flush()
            db.add_all([
                Project(id="agent-project", workspace_id=workspace.id, name="Agent Project", slug="agent-project"),
                Project(id="second-project", workspace_id=workspace.id, name="Second Project", slug="second-project"),
                Project(id="other-project", workspace_id=other_workspace.id, name="Other Project", slug="other-project"),
                WorkspaceMembership(id="agent-membership", workspace_id=workspace.id, user_id=user.id, role="Admin"),
            ])
            db.add_all([
                AgentTaskRun(
                    id="queued-task", workspace_id=workspace.id, project_id="agent-project",
                    requested_by_user_id=user.id, task_type="ri_analysis", source_id="source-queued",
                    status="queued", queued_at=self.now - timedelta(minutes=5),
                ),
                AgentTaskRun(
                    id="running-task", workspace_id=workspace.id, project_id="agent-project",
                    requested_by_user_id=user.id, task_type="automation_generation", source_id="source-running",
                    status="running", queued_at=self.now - timedelta(minutes=4),
                    started_at=self.now - timedelta(minutes=3),
                ),
                AgentTaskRun(
                    id="complete-task", workspace_id=workspace.id, project_id="agent-project",
                    requested_by_user_id=user.id, task_type="ri_analysis", source_id="source-complete",
                    status="completed", queued_at=self.now - timedelta(minutes=2),
                    started_at=self.now - timedelta(seconds=90), completed_at=self.now - timedelta(seconds=30), duration_ms=60_000,
                ),
                AgentTaskRun(
                    id="failed-task", workspace_id=workspace.id, project_id="agent-project",
                    requested_by_user_id=user.id, task_type="automation_generation", source_id="source-failed",
                    status="failed", queued_at=self.now - timedelta(minutes=1),
                    started_at=self.now - timedelta(seconds=50), completed_at=self.now - timedelta(seconds=10), duration_ms=40_000,
                ),
                AgentTaskRun(
                    id="other-scope-task", workspace_id=workspace.id, project_id="second-project",
                    requested_by_user_id=user.id, task_type="ri_analysis", source_id="source-other-scope",
                    status="completed", queued_at=self.now, started_at=self.now,
                    completed_at=self.now, duration_ms=1,
                ),
            ])
            db.commit()

        self.principal = Principal(subject="dev:agent-user", display_name="Agent Owner", role="Admin")
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[current_principal] = lambda: self.principal

        def override_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        self.engine.dispose()

    def test_project_scope_returns_only_persisted_project_tasks_and_measured_summary(self) -> None:
        response = self.client.get("/api/agent-tasks", params={
            "workspace_id": "agent-workspace", "project_id": "agent-project",
        })

        self.assertEqual(200, response.status_code, response.text)
        payload = response.json()
        self.assertEqual("persisted_engos_ai_task_runs", payload["source"])
        self.assertEqual({"queued": 1, "running": 1, "completed": 1, "failed": 1, "tracked": 4,
                          "median_duration_ms": 50000, "duration_sample_count": 2}, payload["summary"])
        self.assertEqual({"queued-task", "running-task", "complete-task", "failed-task"},
                         {task["id"] for task in payload["tasks"]})
        self.assertTrue(all(task["project_name"] == "Agent Project" for task in payload["tasks"]))
        self.assertNotIn("requested_by_user_id", str(payload))
        self.assertNotIn("Agent Owner", str(payload))
        self.assertEqual({"policy_inventory_available": False, "task_controls_available": False}, payload["capabilities"])

    def test_workspace_scope_and_authorization_are_enforced(self) -> None:
        workspace_response = self.client.get("/api/agent-tasks", params={"workspace_id": "agent-workspace"})
        self.assertEqual(200, workspace_response.status_code)
        self.assertEqual(5, workspace_response.json()["summary"]["tracked"])

        outsider = self.client.get("/api/agent-tasks", params={"workspace_id": "other-workspace"})
        self.assertEqual(404, outsider.status_code)
        mismatched_project = self.client.get("/api/agent-tasks", params={
            "workspace_id": "other-workspace", "project_id": "agent-project",
        })
        self.assertEqual(404, mismatched_project.status_code)
        missing_scope = self.client.get("/api/agent-tasks")
        self.assertEqual(422, missing_scope.status_code)

    def test_task_tracker_transitions_once_and_records_worker_duration(self) -> None:
        with Session(self.engine) as db:
            task = queue_agent_task(
                db,
                workspace_id="agent-workspace",
                project_id="agent-project",
                requested_by_user_id="agent-user",
                task_type="ri_analysis",
                source_id="source-transition",
            )
            task_id = task.id
            db.commit()

            claimed = claim_queued_agent_task(db, task_type="ri_analysis", source_id="source-transition")
            self.assertEqual(task_id, claimed)
            db.commit()
            task = db.get(AgentTaskRun, task_id)
            task.started_at = self.now - timedelta(seconds=3)
            transition_agent_task(db, task_id, "completed")
            db.commit()

            task = db.get(AgentTaskRun, task_id)
            self.assertEqual("completed", task.status)
            self.assertGreaterEqual(task.duration_ms, 3000)
            self.assertLess(task.duration_ms, 4000)
            self.assertIsNotNone(task.completed_at)
            transition_agent_task(db, task_id, "failed")
            db.commit()
            self.assertEqual("completed", db.get(AgentTaskRun, task_id).status)


if __name__ == "__main__":
    unittest.main()
