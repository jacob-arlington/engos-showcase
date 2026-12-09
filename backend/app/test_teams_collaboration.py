from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.integration_api import ResourceSelectionInput
from app.integration_ingestion import _graph_records
from app.models import IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project, SourceRecord, User, Workspace
from app.project_card_metrics import _metric_value, _workspace_metric_value
from app.teams_collaboration import (
    aggregate_teams_participation,
    clean_teams_collaboration_mapping,
    teams_collaboration_mapping_fingerprint,
)


class TeamsCollaborationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.measured_at = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)
        self.members = [
            {"@odata.type": "#microsoft.graph.aadUserConversationMember", "userId": f"member-{index}"}
            for index in range(10)
        ]

    def test_aggregates_only_distinct_in_scope_members_in_the_rolling_window(self) -> None:
        messages = [
            {
                "messageType": "message",
                "createdDateTime": "2026-10-01T10:00:00Z",
                "from": {"user": {"id": f"member-{index}"}},
                "body": {"content": f"private message {index}"},
            }
            for index in range(5)
        ]
        messages.extend([
            {
                "messageType": "message",
                "createdDateTime": "2026-10-02T10:00:00Z",
                "from": {"user": {"id": "member-0"}},
            },
            {
                "messageType": "message",
                "createdDateTime": "2026-09-01T10:00:00Z",
                "from": {"user": {"id": "member-5"}},
            },
            {
                "messageType": "message",
                "createdDateTime": "2026-10-02T10:00:00Z",
                "from": {"user": {"id": "outside-team"}},
            },
            {
                "messageType": "systemEventMessage",
                "createdDateTime": "2026-10-02T10:00:00Z",
                "from": {"user": {"id": "member-6"}},
            },
        ])

        result = aggregate_teams_participation(self.members, messages, self.measured_at)

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(5, result["active_members"])
        self.assertEqual(10, result["eligible_members"])
        self.assertEqual(50.0, result["rate_percent"])
        self.assertEqual(30, result["window_days"])
        serialized = json.dumps(result)
        for private_value in ("member-0", "outside-team", "private message", "channel_id", "displayName"):
            self.assertNotIn(private_value, serialized)

    def test_suppresses_small_active_or_inactive_cohorts_without_persisting_counts(self) -> None:
        three_active = [
            {"messageType": "message", "createdDateTime": "2026-10-01T10:00:00Z", "from": {"user": {"id": f"member-{index}"}}}
            for index in range(3)
        ]
        mostly_active = [
            {"messageType": "message", "createdDateTime": "2026-10-01T10:00:00Z", "from": {"user": {"id": f"member-{index}"}}}
            for index in range(6)
        ]

        self.assertIsNone(aggregate_teams_participation(self.members, three_active, self.measured_at))
        self.assertIsNone(aggregate_teams_participation(self.members, mostly_active, self.measured_at))

    def test_rejects_invalid_measurement_timestamp_and_member_rows(self) -> None:
        with self.assertRaises(ValueError):
            aggregate_teams_participation(self.members, [], datetime(2026, 10, 7, 12, 0))
        with self.assertRaises(ValueError):
            aggregate_teams_participation([{"userId": ""}], [], self.measured_at)

    def test_mapping_requires_explicit_privacy_acknowledgement_and_is_team_scoped(self) -> None:
        self.assertIsNone(clean_teams_collaboration_mapping({"privacy_acknowledged": False}))
        self.assertEqual({"privacy_acknowledged": True}, clean_teams_collaboration_mapping({"privacy_acknowledged": True}))
        with self.assertRaises(ValueError):
            clean_teams_collaboration_mapping({"privacy_acknowledged": "yes"})
        with self.assertRaises(ValidationError):
            ResourceSelectionInput(
                resource_ids=["resource-1"],
                teams_collaboration_mappings={"resource-1": {"privacy_acknowledged": "yes"}},
            )
        self.assertNotEqual(
            teams_collaboration_mapping_fingerprint("team-a"),
            teams_collaboration_mapping_fingerprint("team-b"),
        )

    def test_opted_in_graph_sync_paginates_and_persists_only_the_aggregate(self) -> None:
        team_id = "team-private-id"
        channel_id = "channel-private-id"
        now = datetime.now(timezone.utc)
        messages = [
            {
                "messageType": "message",
                "createdDateTime": now.isoformat(),
                "lastModifiedDateTime": now.isoformat(),
                "from": {"user": {"id": f"member-{index}", "displayName": f"Person {index}"}},
                "body": {"content": f"private message body {index}"},
            }
            for index in range(5)
        ]
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            if request.url.path.endswith("/members"):
                return httpx.Response(200, json={"value": self.members})
            if request.url.path.endswith("/channels"):
                return httpx.Response(200, json={"value": [{"id": channel_id, "displayName": "Private channel"}]})
            if request.url.path.endswith("/messages") and request.url.params.get("$skiptoken") == "page-2":
                return httpx.Response(200, json={"value": messages[3:]})
            if request.url.path.endswith("/messages"):
                next_link = f"https://graph.microsoft.com/v1.0/teams/{team_id}/channels/{channel_id}/messages?$skiptoken=page-2"
                return httpx.Response(200, json={"value": messages[:3], "@odata.nextLink": next_link})
            return httpx.Response(404)

        resource = SimpleNamespace(
            external_id=team_id,
            metadata_json={"_engos_teams_collaboration_mapping": {"privacy_acknowledged": True}},
        )
        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            records = _graph_records(client, resource, {"access_token": "test-token"}, "microsoft_teams")

        self.assertEqual(2, len([path for path in calls if path.endswith("/messages")]))
        self.assertEqual(1, len(records))
        payload = records[0].payload
        self.assertEqual("teams_collaboration_aggregate", records[0].object_type)
        self.assertEqual(50.0, payload["rate_percent"])
        serialized = json.dumps({"external_id": records[0].external_id, "title": records[0].title, "payload": payload})
        for private_value in (team_id, channel_id, "member-0", "Person 0", "private message body"):
            self.assertNotIn(private_value, serialized)

    def test_teams_messages_are_not_fetched_without_opt_in(self) -> None:
        resource = SimpleNamespace(external_id="team-id", metadata_json={})

        def unexpected_request(_request: httpx.Request) -> httpx.Response:
            self.fail("Teams data must not be fetched before the privacy acknowledgement.")
            return httpx.Response(500)

        with httpx.Client(transport=httpx.MockTransport(unexpected_request)) as client:
            self.assertEqual([], _graph_records(client, resource, {"access_token": "test-token"}, "microsoft_teams"))

    def test_unsafe_graph_next_link_fails_closed_without_partial_counts(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/members"):
                return httpx.Response(200, json={"value": self.members, "@odata.nextLink": "https://attacker.example/steal"})
            self.fail("An untrusted Graph next link must not be followed.")
            return httpx.Response(500)

        resource = SimpleNamespace(
            external_id="team-id",
            metadata_json={"_engos_teams_collaboration_mapping": {"privacy_acknowledged": True}},
        )
        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            records = _graph_records(client, resource, {"access_token": "test-token"}, "microsoft_teams")
        self.assertEqual(1, len(records))
        self.assertFalse(records[0].payload["aggregate_complete"])
        self.assertNotIn("eligible_members", records[0].payload)

    def test_card_reads_only_a_fresh_complete_project_scoped_aggregate(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        now = datetime.now(timezone.utc)
        team_id = "private-team-resource-id"
        mapping_fingerprint = teams_collaboration_mapping_fingerprint(team_id)
        try:
            with Session(engine) as db:
                user = User(id="teams-card-user", subject="teams-card-user", display_name="Owner", role="Admin")
                workspace = Workspace(id="teams-card-workspace", name="Teams Card", slug="teams-card")
                project = Project(id="teams-card-project", workspace_id=workspace.id, name="Teams Card", slug="teams-card")
                connection = IntegrationConnection(
                    id="teams-card-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="microsoft_teams", external_account_id="tenant-id",
                    external_account_name="Test tenant", auth_type="oauth_access_token",
                    credential_ciphertext="encrypted-placeholder", settings={}, status="connected",
                    last_verified_at=now,
                )
                resource = IntegrationResource(
                    id="teams-card-resource", connection_id=connection.id, resource_type="team",
                    external_id=team_id, name="Private Team", selected=True,
                    metadata_json={"_engos_teams_collaboration_mapping": {"privacy_acknowledged": True}},
                )
                sync_run = IntegrationSyncRun(
                    id="teams-card-run", connection_id=connection.id, status="completed",
                    records_seen=1, records_saved=1, cursor={},
                    started_at=now - timedelta(seconds=1), completed_at=now,
                )
                payload = {
                    "source": "microsoft_teams", "metric": "collaboration_rate",
                    "privacy_acknowledged": True, "mapping_fingerprint": mapping_fingerprint,
                    "window_days": 30, "measured_at": now.isoformat(), "aggregate_complete": True,
                    "active_members": 5, "eligible_members": 10, "rate_percent": 50.0,
                }
                source_record = SourceRecord(
                    id="teams-card-aggregate", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="teams_collaboration_aggregate",
                    external_id=f"participation:{mapping_fingerprint}",
                    title="Teams 30-day participation aggregate", payload=payload,
                    source_created_at=now, source_updated_at=now, ingested_at=now,
                )
                db.add_all([user, workspace, project, connection, resource, sync_run, source_record])
                db.commit()

                result = _metric_value(db, project, "Collaboration Rate", [])
                self.assertEqual("50.00%", result["metric"]["value"])
                self.assertEqual("5", result["details"][0]["value"])
                self.assertEqual("10", result["details"][1]["value"])
                self.assertEqual("mapped", result["provenance"]["mapping_status"])

                sync_run.status = "failed"
                db.commit()
                stale = _metric_value(db, project, "Collaboration Rate", [])
                self.assertEqual("N/A", stale["metric"]["value"])
                self.assertIn("latest Microsoft Teams sync", stale["provenance"]["reason"])

                workspace_result = _workspace_metric_value(db, workspace, "Collaboration Rate")
                self.assertEqual("N/A", workspace_result["metric"]["value"])
                self.assertIn("deduplicated", workspace_result["provenance"]["reason"])
        finally:
            Base.metadata.drop_all(engine)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
