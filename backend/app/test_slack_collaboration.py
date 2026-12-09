"""Slack thread activity is a bounded observation, never a team-quality score."""

import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.integration_connectors import ConnectorError
from app.integration_ingestion import _slack_records
from app.models import IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project, SourceRecord, User, Workspace
from app.project_card_metrics import _metric_value, _workspace_metric_value


class SlackCollaborationTests(unittest.TestCase):
    def ingest(self, messages, **extra):
        def handler(request):
            self.assertEqual("https://slack.com/api/conversations.history", str(request.url))
            self.assertIn(b"limit=15", request.content)
            return httpx.Response(200, json={"ok": True, "messages": messages, **extra})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return _slack_records(client, SimpleNamespace(external_id="C123"), {"bot_token": "private-token"})

    def test_import_uses_thread_metadata_only_and_labels_partial_history(self):
        messages = [
            {"type": "message", "ts": "1792040000.000001", "user": "private-user", "text": "private-body", "reply_count": 3},
            {"type": "message", "ts": "1792040001.000001", "reply_count": 0},
            {"type": "message", "ts": "1792040002.000001", "thread_ts": "1792040000.000001"},
            {"type": "message", "ts": "1792040003.000001", "subtype": "channel_join"},
            {"type": "message", "ts": "1792040004.000001", "bot_id": "private-bot", "reply_count": 20},
        ]
        records = self.ingest(messages, has_more=True)
        signals = [r for r in records if r.object_type == "communication_signal"]
        aggregate = next(r for r in records if r.object_type == "slack_thread_activity")
        self.assertEqual(5, len(signals))
        self.assertEqual((5, 2, 1, 3), tuple(aggregate.payload[k] for k in ("sampled_messages", "root_messages", "replied_threads", "reply_count")))
        self.assertTrue(aggregate.payload["has_more"])
        self.assertNotIn("private-", str(records))
        self.assertNotIn("user", json.dumps(aggregate.payload))
        self.assertEqual("C123", aggregate.external_id)

    def test_empty_history_is_measured_zero_not_missing(self):
        aggregate = next(r for r in self.ingest([]) if r.object_type == "slack_thread_activity")
        self.assertEqual(0, aggregate.payload["replied_threads"])
        self.assertEqual(0, aggregate.payload["sampled_messages"])

    def test_malformed_history_fails_closed(self):
        for messages in (None, {}, [None], [{"ts": "invalid"}], [{"ts": "1792040000.1", "reply_count": True}],
                         [{"ts": "1792040000.1", "reply_count": -1}], [{"ts": "1792040000.1", "reply_count": "3"}],
                         [{"ts": "1792040000.1"}] * 2):
            with self.subTest(messages=messages), self.assertRaises(ConnectorError):
                self.ingest(messages)

    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.now = datetime.now(timezone.utc)
        self.workspace = Workspace(id="slack-w", name="Slack", slug="slack")
        self.project = Project(id="slack-p", workspace_id="slack-w", name="Slack", slug="slack")
        self.connection = IntegrationConnection(id="slack-c", workspace_id="slack-w", project_id="slack-p", created_by="slack-u",
            provider="slack", external_account_id="T123", external_account_name="Test", auth_type="oauth", credential_ciphertext="placeholder", settings={}, status="connected")
        self.resource = IntegrationResource(id="slack-r", connection_id="slack-c", resource_type="channel", external_id="C123", name="Test", selected=True, metadata_json={})
        self.run = IntegrationSyncRun(id="slack-run", connection_id="slack-c", status="completed", records_seen=1, records_saved=1,
            cursor={}, started_at=self.now - timedelta(seconds=2), completed_at=self.now)
        self.row = SourceRecord(id="slack-s", workspace_id="slack-w", project_id="slack-p", connection_id="slack-c", resource_id="slack-r",
            object_type="slack_thread_activity", external_id="C123", title="Slack sampled thread activity",
            payload={"source": "slack", "sample_limit": 15, "sampled_messages": 4, "root_messages": 3,
                     "replied_threads": 1, "reply_count": 2, "has_more": True, "measured_at": self.now.isoformat()},
            source_updated_at=self.now, source_created_at=self.now, ingested_at=self.now)
        self.db.add_all([User(id="slack-u", subject="slack-u", display_name="Test", role="Admin"), self.workspace, self.project,
                         self.connection, self.resource, self.run, self.row])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def card(self):
        return _metric_value(self.db, self.project, "Team Collaboration", [])

    def test_project_and_workspace_use_real_aggregate(self):
        result = self.card()
        self.assertEqual("1", result["metric"]["value"])
        self.assertIn("sample", result["metric"]["label"])
        self.assertIn("not", result["description"])
        self.assertEqual(4, result["provenance"]["sampled_messages"])
        self.assertEqual("1", _workspace_metric_value(self.db, self.workspace, "Team Collaboration")["metric"]["value"])
        for card in (_metric_value(self.db, self.project, "Channel Monitoring", []),
                     _workspace_metric_value(self.db, self.workspace, "Channel Monitoring")):
            self.assertEqual(result['metric'], card['metric'])
            self.assertEqual(result['details'], card['details'])
            self.assertEqual('slack_thread_activity', card['provenance']['source'])

    def test_channel_monitoring_does_not_use_stale_or_unselected_signal_rows(self):
        self.run.status = 'running'
        self.db.commit()
        card = _metric_value(self.db, self.project, 'Channel Monitoring', [])
        self.assertEqual('N/A', card['metric']['value'])
        self.assertIn('latest sync', card['description'])
        self.run.status = 'completed'
        self.resource.selected = False
        self.db.commit()
        card = _metric_value(self.db, self.project, 'Channel Monitoring', [])
        self.assertEqual('N/A', card['metric']['value'])

    def test_measured_zero_remains_zero(self):
        self.row.payload = {**self.row.payload, "replied_threads": 0, "reply_count": 0}
        self.db.commit()
        self.assertEqual("0", self.card()["metric"]["value"])

    def test_workspace_deduplicates_channels_but_requires_all_selected_snapshots(self):
        other = Project(id="slack-p2", workspace_id=self.workspace.id, name="Other", slug="other")
        connection = IntegrationConnection(id="slack-c2", workspace_id=self.workspace.id, project_id=other.id, created_by="slack-u",
            provider="slack", external_account_id="T123", external_account_name="Test", auth_type="oauth", credential_ciphertext="placeholder", settings={}, status="connected")
        resource = IntegrationResource(id="slack-r2", connection_id=connection.id, resource_type="channel", external_id="C123", name="Test", selected=True, metadata_json={})
        run = IntegrationSyncRun(id="slack-run2", connection_id=connection.id, status="completed", records_seen=1, records_saved=1,
            cursor={}, started_at=self.now - timedelta(seconds=2), completed_at=self.now)
        row = SourceRecord(id="slack-s2", workspace_id=self.workspace.id, project_id=other.id, connection_id=connection.id, resource_id=resource.id,
            object_type="slack_thread_activity", external_id="C123", title="Slack sampled thread activity", payload=dict(self.row.payload),
            source_updated_at=self.now, source_created_at=self.now, ingested_at=self.now)
        self.db.add_all([other, connection, resource, run, row])
        self.db.commit()
        result = _workspace_metric_value(self.db, self.workspace, "Team Collaboration")
        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual(1, result["provenance"]["distinct_channel_count"])
        self.assertEqual(2, result["provenance"]["selected_resource_count"])
        resource.external_id = "C999"
        self.db.commit()
        self.assertEqual("N/A", _workspace_metric_value(self.db, self.workspace, "Team Collaboration")["metric"]["value"])
        self.assertEqual("1", self.card()["metric"]["value"])

    def test_unselected_disconnected_or_other_project_records_do_not_leak(self):
        for obj, key, value in ((self.resource, "selected", False), (self.connection, "status", "disconnected"),
                                (self.row, "project_id", "other-project"), (self.row, "workspace_id", "other-workspace")):
            original = getattr(obj, key)
            setattr(obj, key, value)
            self.db.commit()
            self.assertEqual("N/A", self.card()["metric"]["value"])
            setattr(obj, key, original)
            self.db.commit()

    def test_missing_failed_running_stale_and_invalid_evidence_stay_unavailable(self):
        for status in ("failed", "running", "queued"):
            self.run.status = status
            self.db.commit()
            self.assertEqual("N/A", self.card()["metric"]["value"])
        self.run.status = "completed"
        original = dict(self.row.payload)
        for change in ({"replied_threads": 99}, {"reply_count": True}, {"sample_limit": 100},
                       {"source": "other"}, {"measured_at": (self.now - timedelta(days=8)).isoformat()},
                       {"measured_at": (self.now + timedelta(days=1)).isoformat()}):
            self.row.payload = {**original, **change}
            self.db.commit()
            self.assertEqual("N/A", self.card()["metric"]["value"])
        self.row.payload = original
        self.row.source_updated_at = self.now - timedelta(minutes=5)
        self.db.commit()
        self.assertEqual("N/A", self.card()["metric"]["value"])
        self.db.delete(self.row)
        self.db.commit()
        self.assertEqual("N/A", self.card()["metric"]["value"])


if __name__ == "__main__":
    unittest.main()
