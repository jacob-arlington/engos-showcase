"""Evidence-derived Development Actions card regressions."""

import unittest
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    SourceRecord,
    User,
    Workspace,
)
from app.project_card_metrics import _metric_value, _workspace_metric_value


class DevelopmentActionMetricTests(unittest.TestCase):
    def _engine(self):
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(
            engine,
            tables=[
                User.__table__,
                Workspace.__table__,
                Project.__table__,
                IntegrationConnection.__table__,
                IntegrationResource.__table__,
                IntegrationSyncRun.__table__,
                SourceRecord.__table__,
            ],
        )
        return engine

    def _workspace_and_project(self, db: Session, workspace_id: str, project_id: str) -> Project:
        if db.get(Workspace, workspace_id) is None:
            db.add(Workspace(id=workspace_id, name=workspace_id, slug=workspace_id))
            db.flush()
        project = Project(
            id=project_id,
            workspace_id=workspace_id,
            name=project_id,
            slug=project_id,
        )
        db.add(project)
        db.flush()
        return project

    def _pipeline_source(
        self,
        db: Session,
        project: Project,
        *,
        suffix: str,
        run_ids: list[str],
        run_outcomes: dict[str, str] | None = None,
        complete: bool = True,
    ) -> None:
        now = datetime(2026, 10, 4, 2, 0, tzinfo=timezone.utc)
        connection_id = f"connection-{suffix}"
        resource_id = f"resource-{suffix}"
        external_resource_id = f"repository/{suffix}"
        db.add(User(id=f"user-{suffix}", subject=f"subject-{suffix}", display_name="Test User", role="Admin"))
        db.flush()
        db.add(IntegrationConnection(
            id=connection_id,
            workspace_id=project.workspace_id,
            project_id=project.id,
            created_by=f"user-{suffix}",
            provider="github_actions",
            external_account_id=f"account-{suffix}",
            auth_type="personal_access_token",
            credential_ciphertext="encrypted-test-secret",
            status="connected",
        ))
        db.flush()
        db.add(IntegrationResource(
            id=resource_id,
            connection_id=connection_id,
            resource_type="repository",
            external_id=external_resource_id,
            name=f"Repository {suffix}",
            selected=True,
        ))
        db.add(IntegrationSyncRun(
            id=f"sync-{suffix}",
            connection_id=connection_id,
            status="completed",
            started_at=now - timedelta(minutes=2),
            completed_at=now - timedelta(minutes=1),
        ))
        for run_id in run_ids:
            db.add(SourceRecord(
                id=f"run-{suffix}-{run_id}",
                workspace_id=project.workspace_id,
                project_id=project.id,
                connection_id=connection_id,
                resource_id=resource_id,
                object_type="pipeline_run",
                external_id=run_id,
                title=f"CI workflow {run_id}",
                payload={
                    "source": "github_actions",
                    "status": "completed",
                    "conclusion": (run_outcomes or {}).get(run_id, "success"),
                },
                source_updated_at=now - timedelta(seconds=30),
                ingested_at=now - timedelta(seconds=30),
            ))
        db.add(SourceRecord(
            id=f"marker-{suffix}",
            workspace_id=project.workspace_id,
            project_id=project.id,
            connection_id=connection_id,
            resource_id=resource_id,
            object_type="github_actions_run_sync",
            external_id=external_resource_id,
            title="GitHub Actions recent run inventory sync",
            payload={
                "source": "github_actions",
                "status": "completed",
                "run_ids": run_ids,
                "run_window_complete": complete,
                "run_history_complete": True,
                "runs_seen": len(run_ids),
                "provider_total_count": len(run_ids),
            },
            source_updated_at=now - timedelta(seconds=30),
            ingested_at=now - timedelta(seconds=30),
        ))

    def test_project_actions_come_only_from_current_complete_failed_runs(self) -> None:
        engine = self._engine()
        try:
            with Session(engine) as db:
                project = self._workspace_and_project(db, "workspace-actions", "project-actions")
                self._pipeline_source(
                    db,
                    project,
                    suffix="selected",
                    run_ids=["101"],
                    run_outcomes={"101": "failure"},
                )
                self._pipeline_source(
                    db,
                    project,
                    suffix="unselected-run",
                    run_ids=["102"],
                    run_outcomes={"102": "failure"},
                )
                # The second resource is intentionally deselected; its failure must not enter the card.
                db.query(IntegrationResource).filter_by(id="resource-unselected-run").one().selected = False
                db.flush()

                result = _metric_value(
                    db,
                    project,
                    "Development Actions",
                    [],
                )

            self.assertEqual("1", result["metric"]["value"])
            self.assertEqual("evidence-backed CI follow-ups", result["metric"]["label"])
            self.assertEqual(1, len(result["items"]))
            self.assertIn("CI workflow 101", result["items"][0]["title"])
            self.assertEqual("GitHub Actions", result["items"][0]["provider"])
        finally:
            engine.dispose()

    def test_incomplete_latest_pipeline_inventory_does_not_claim_zero_or_actions(self) -> None:
        engine = self._engine()
        try:
            with Session(engine) as db:
                project = self._workspace_and_project(db, "workspace-incomplete", "project-incomplete")
                self._pipeline_source(
                    db,
                    project,
                    suffix="incomplete",
                    run_ids=["201"],
                    run_outcomes={"201": "failure"},
                    complete=False,
                )
                result = _metric_value(db, project, "Development Actions", [])

            self.assertEqual("N/A", result["metric"]["value"])
            self.assertEqual([], result.get("items", []))
            self.assertIn("complete", result["description"].casefold())
        finally:
            engine.dispose()

    def test_complete_inventory_without_explicit_failures_is_a_measured_zero(self) -> None:
        engine = self._engine()
        try:
            with Session(engine) as db:
                project = self._workspace_and_project(db, "workspace-zero", "project-zero")
                self._pipeline_source(db, project, suffix="zero", run_ids=[])

                result = _metric_value(db, project, "Development Actions", [])

            self.assertEqual("0", result["metric"]["value"])
            self.assertEqual([], result["items"])
            self.assertIn("0 explicit provider failure", result["status_line"])
        finally:
            engine.dispose()

    def test_unsuccessful_latest_sync_withholds_previously_persisted_failure_actions(self) -> None:
        engine = self._engine()
        try:
            with Session(engine) as db:
                project = self._workspace_and_project(db, "workspace-stale", "project-stale")
                self._pipeline_source(
                    db,
                    project,
                    suffix="stale",
                    run_ids=["401"],
                    run_outcomes={"401": "failure"},
                )
                db.get(IntegrationSyncRun, "sync-stale").status = "failed"

                result = _metric_value(db, project, "Development Actions", [])

            self.assertEqual("N/A", result["metric"]["value"])
            self.assertEqual([], result.get("items", []))
            self.assertIn("latest provider sync did not complete", result["description"].casefold())
        finally:
            engine.dispose()

    def test_workspace_actions_aggregate_current_failures_only_from_its_projects(self) -> None:
        engine = self._engine()
        try:
            with Session(engine) as db:
                project = self._workspace_and_project(db, "workspace-actions-main", "project-main")
                foreign_project = self._workspace_and_project(db, "workspace-actions-foreign", "project-foreign")
                self._pipeline_source(
                    db,
                    project,
                    suffix="main",
                    run_ids=["301"],
                    run_outcomes={"301": "failure"},
                )
                self._pipeline_source(
                    db,
                    foreign_project,
                    suffix="foreign",
                    run_ids=["302"],
                    run_outcomes={"302": "failure"},
                )

                result = _workspace_metric_value(db, db.get(Workspace, "workspace-actions-main"), "Development Actions")

            self.assertEqual("1", result["metric"]["value"])
            self.assertEqual(1, len(result["items"]))
            self.assertIn("CI workflow 301", result["items"][0]["title"])
            self.assertNotIn("302", str(result["items"]))
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
