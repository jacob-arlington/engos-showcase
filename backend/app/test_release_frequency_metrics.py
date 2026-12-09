import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord
from app.project_card_metrics import _metric_value


class ReleaseFrequencyMetricTests(unittest.TestCase):
    def setUp(self) -> None:
        self.project = SimpleNamespace(
            id="release-frequency-project",
            workspace_id="release-frequency-workspace",
            configuration={},
        )

    @staticmethod
    def _release(resource_id: str, identity: str, payload: dict) -> SimpleNamespace:
        return SimpleNamespace(
            object_type="release",
            external_id=identity,
            resource_id=resource_id,
            payload=payload,
            title=f"Release {identity}",
            source_created_at=None,
            source_updated_at=None,
            ingested_at=None,
        )

    @staticmethod
    def _sync(resource_id: str, source: str, release_ids: list[str], *, complete: bool = True) -> SimpleNamespace:
        return SimpleNamespace(
            object_type="release_sync",
            external_id=f"{source}-resource",
            resource_id=resource_id,
            payload={
                "source": source,
                "status": "completed" if complete else "partial",
                "inventory_complete": complete,
                "release_ids": release_ids,
                "records_seen": len(release_ids),
            },
            source_updated_at=datetime.now(timezone.utc),
            ingested_at=datetime.now(timezone.utc),
        )

    def _calculate(self, rows: list[SimpleNamespace]) -> dict:
        return _metric_value(None, self.project, "Release Frequency", rows)

    def test_counts_only_published_releases_inside_the_rolling_30_day_window(self) -> None:
        now = datetime.now(timezone.utc)
        releases = [
            self._release("github-resource", "101", {
                "source": "github", "draft": False, "published_at": (now - timedelta(days=3)).isoformat(),
            }),
            self._release("github-resource", "102", {
                "source": "github", "draft": False, "prerelease": True,
                "published_at": (now - timedelta(days=20)).isoformat(),
            }),
            self._release("github-resource", "103", {
                "source": "github", "draft": False, "published_at": (now - timedelta(days=31)).isoformat(),
            }),
            self._release("github-resource", "104", {
                "source": "github", "draft": True, "published_at": None,
            }),
        ]

        result = self._calculate([self._sync("github-resource", "github", [row.external_id for row in releases]), *releases])

        self.assertEqual("2", result["metric"]["value"])
        self.assertIn("30", result["metric"]["label"])
        self.assertEqual("selected_complete_provider_release_publications", result["provenance"]["source"])
        self.assertIn("prerelease", result["description"].casefold())

    def test_complete_empty_inventory_is_measured_zero(self) -> None:
        result = self._calculate([self._sync("github-resource", "github", [])])

        self.assertEqual("0", result["metric"]["value"])
        self.assertNotIn("reason", result["provenance"])

    def test_release_timeline_and_plan_exclude_removed_records(self) -> None:
        current = self._release("jira-resource", "201", {"source": "jira", "released": False, "archived": False, "planned_at": "2099-04-10T00:00:00+00:00"})
        removed = self._release("jira-resource", "202", {"source": "jira", "released": False, "archived": False, "planned_at": "2099-04-11T00:00:00+00:00"})
        rows = [self._sync("jira-resource", "jira", ["201"]), current, removed]
        for title in ("Release Timeline", "Upcoming Releases", "Release Plan"):
            with self.subTest(title=title):
                result = _metric_value(None, self.project, title, rows)
                self.assertEqual("1", result["metric"]["value"])
                self.assertNotIn("Release 202", str(result))

    def test_release_timeline_and_plan_withhold_partial_inventory(self) -> None:
        release = self._release("jira-resource", "201", {"source": "jira", "released": False, "planned_at": "2099-04-10T00:00:00+00:00"})
        rows = [self._sync("jira-resource", "jira", ["201"], complete=False), release]
        for title in ("Release Timeline", "Upcoming Releases", "Release Plan"):
            with self.subTest(title=title):
                result = _metric_value(None, self.project, title, rows)
                self.assertEqual("N/A", result["metric"]["value"])
                self.assertNotIn("Release 201", str(result))

    def test_partial_inventory_keeps_frequency_unavailable(self) -> None:
        release = self._release("github-resource", "105", {
            "source": "github", "draft": False,
            "published_at": datetime.now(timezone.utc).isoformat(),
        })

        result = self._calculate([self._sync("github-resource", "github", ["105"], complete=False), release])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("complete", result["provenance"]["reason"].casefold())

    def test_marker_must_match_exact_persisted_release_ids(self) -> None:
        result = self._calculate([self._sync("github-resource", "github", ["106"])])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("persisted", result["provenance"]["reason"].casefold())

    def test_released_jira_version_without_a_release_date_is_not_counted_as_zero(self) -> None:
        release = self._release("jira-resource", "107", {
            "source": "jira", "released": True,
        })

        result = self._calculate([self._sync("jira-resource", "jira", ["107"]), release])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("date", result["provenance"]["reason"].casefold())

    def test_database_path_checks_selected_resource_and_fresh_latest_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine, tables=[
            IntegrationConnection.__table__,
            IntegrationResource.__table__,
            IntegrationSyncRun.__table__,
            SourceRecord.__table__,
        ])
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            connection = IntegrationConnection(
                id="release-frequency-connection",
                workspace_id=self.project.workspace_id,
                project_id=self.project.id,
                created_by="release-frequency-user",
                provider="github",
                external_account_id="account-1",
                external_account_name="Example",
                auth_type="token",
                credential_ciphertext="encrypted-placeholder",
                settings={},
                status="connected",
            )
            resource = IntegrationResource(
                id="github-resource",
                connection_id=connection.id,
                resource_type="repository",
                external_id="example/project",
                name="example/project",
                selected=True,
                metadata_json={},
            )
            sync_run = IntegrationSyncRun(
                id="release-frequency-sync",
                connection_id=connection.id,
                status="completed",
                started_at=now - timedelta(minutes=2),
                completed_at=now - timedelta(minutes=1),
            )
            marker = SourceRecord(
                id="release-frequency-marker",
                workspace_id=self.project.workspace_id,
                project_id=self.project.id,
                connection_id=connection.id,
                resource_id=resource.id,
                object_type="release_sync",
                external_id="example/project",
                title="GitHub release inventory",
                payload={
                    "source": "github",
                    "status": "completed",
                    "inventory_complete": True,
                    "release_ids": ["123"],
                    "records_seen": 1,
                },
                source_updated_at=now - timedelta(seconds=30),
                ingested_at=now - timedelta(seconds=30),
            )
            release = SourceRecord(
                id="release-frequency-record",
                workspace_id=self.project.workspace_id,
                project_id=self.project.id,
                connection_id=connection.id,
                resource_id=resource.id,
                object_type="release",
                external_id="123",
                title="v1.2.3",
                payload={
                    "source": "github",
                    "draft": False,
                    "prerelease": False,
                    "published_at": (now - timedelta(days=4)).isoformat(),
                },
                source_updated_at=now - timedelta(days=4),
                ingested_at=now - timedelta(seconds=30),
            )
            db.add_all([connection, resource, sync_run, marker, release])
            db.flush()

            fresh = _metric_value(db, self.project, "Release Frequency", [marker, release])
            self.assertEqual("1", fresh["metric"]["value"])
            timeline = _metric_value(db, self.project, "Release Timeline", [marker, release])
            self.assertEqual("1", timeline["metric"]["value"])

            sync_run.started_at = now + timedelta(seconds=1)
            db.flush()
            stale = _metric_value(db, self.project, "Release Frequency", [marker, release])
            self.assertEqual("N/A", stale["metric"]["value"])
            self.assertIn("latest integration sync", stale["provenance"]["reason"].casefold())
            for title in ("Release Timeline", "Upcoming Releases", "Release Plan"):
                with self.subTest(title=title):
                    stale_card = _metric_value(db, self.project, title, [marker, release])
                    self.assertEqual("N/A", stale_card["metric"]["value"])
                    self.assertIn("latest integration sync", stale_card["provenance"]["reason"].casefold())


if __name__ == "__main__":
    unittest.main()
