from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import httpx

from app.celonis_process import aggregate_process_events, clean_process_mapping
from app.integration_catalog import PROVIDER_BY_ID
from app.integration_connectors import verify_and_discover
from app.integration_ingestion import fetch_selected_records
from app.integration_api import ResourceSelectionInput, select_integration_resources
from app.project_card_metrics import CARD_DATA_REQUIREMENTS, CARD_METRIC_RULES, _celonis_process_efficiency_metric_value, _metric_value
from app.celonis_process import process_mapping_fingerprint


class CelonisProcessMappingTests(unittest.TestCase):
    fields = [
        {"id": "CASE_ID", "name": "Case ID", "type": "string"},
        {"id": "ACTIVITY", "name": "Activity", "type": "string"},
        {"id": "EVENT_TIME", "name": "Event time", "type": "date"},
    ]

    def test_accepts_only_schema_bound_mapping_with_explicit_activity_buckets(self) -> None:
        result = clean_process_mapping({
            "case_field_id": "CASE_ID",
            "activity_field_id": "ACTIVITY",
            "timestamp_field_id": "EVENT_TIME",
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started", "Approved"],
            "waiting_activities": ["Waiting"],
            "manual_candidate_activities": ["Approved"],
        }, self.fields)

        self.assertEqual("CASE_ID", result["case_field_id"])
        self.assertEqual(["Waiting"], result["waiting_activities"])
        self.assertEqual(["Approved"], result["manual_candidate_activities"])

    def test_manual_candidate_mapping_must_be_an_explicit_active_activity(self) -> None:
        mapping = {
            "case_field_id": "CASE_ID",
            "activity_field_id": "ACTIVITY",
            "timestamp_field_id": "EVENT_TIME",
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started", "Approved"],
            "waiting_activities": ["Waiting"],
            "manual_candidate_activities": ["Waiting"],
        }
        with self.assertRaisesRegex(ValueError, "mapped as active"):
            clean_process_mapping(mapping, self.fields)

    def test_rejects_unknown_or_incompatible_fields(self) -> None:
        raw = {
            "case_field_id": "CASE_ID",
            "activity_field_id": "ACTIVITY",
            "timestamp_field_id": "ACTIVITY",
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started"],
            "waiting_activities": ["Waiting"],
        }
        with self.assertRaises(ValueError):
            clean_process_mapping(raw, CelonisProcessMappingTests.fields)


class CelonisConnectorTests(unittest.TestCase):
    def test_provider_uses_oauth_scope_and_discovers_only_safe_schema(self) -> None:
        secret = "celonis-client-secret-for-test"
        access_token = "celonis-temporary-access-token"

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/oauth2/token":
                self.assertIn("intelligence.knowledge-models:read", request.content.decode())
                self.assertIn(secret, request.content.decode())
                return httpx.Response(200, json={"access_token": access_token, "token_type": "Bearer"})
            self.assertEqual(f"Bearer {access_token}", request.headers.get("authorization"))
            if request.url.path.endswith("/knowledge-models"):
                return httpx.Response(200, json={"page": 0, "pageSize": 100, "total": 1, "content": [{"id": "procurement", "name": "Procurement"}]})
            if request.url.path.endswith("/knowledge-models/procurement/records"):
                return httpx.Response(200, json={"page": 0, "pageSize": 100, "total": 1, "content": [{"id": "events", "name": "Event Log"}]})
            if request.url.path.endswith("/knowledge-models/procurement/records/events"):
                return httpx.Response(200, json={"attributes": [
                    {"id": "CASE_ID", "name": "Case ID", "type": "string", "internal": "discard"},
                    {"id": "ACTIVITY", "name": "Activity", "type": "string"},
                    {"id": "EVENT_TIME", "name": "Timestamp", "type": "date"},
                ]})
            self.fail(f"Unexpected Celonis discovery request: {request.url}")

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("celonis", {
                "base_url": "https://team.eu-3.celonis.cloud",
                "client_id": "engos-client",
                "client_secret": secret,
            })

        self.assertEqual("read_only", PROVIDER_BY_ID["celonis"].access_mode)
        self.assertEqual("celonis_process_record", verified.resources[0].resource_type)
        self.assertEqual("procurement:events", verified.resources[0].external_id)
        self.assertEqual([
            {"id": "CASE_ID", "name": "Case ID", "type": "string"},
            {"id": "ACTIVITY", "name": "Activity", "type": "string"},
            {"id": "EVENT_TIME", "name": "Timestamp", "type": "date"},
        ], verified.resources[0].metadata["fields"])
        self.assertEqual("complete", verified.safe_settings["process_discovery_status"])
        self.assertNotIn(secret, str(verified))
        self.assertNotIn(access_token, str(verified))

    def test_sync_reads_selected_fields_and_persists_aggregates_only(self) -> None:
        secret = "celonis-client-secret-for-ingestion-test"
        case_id = "sensitive-customer-case-2026"
        activities = ["Started", "Waiting", "Approved", "Completed"]
        timestamps = [
            "2026-10-05T00:00:00Z",
            "2026-10-05T02:00:00Z",
            "2026-10-05T05:00:00Z",
            "2026-10-05T07:00:00Z",
        ]

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/oauth2/token":
                return httpx.Response(200, json={"access_token": "sync-token", "token_type": "Bearer"})
            self.assertEqual("Bearer sync-token", request.headers.get("authorization"))
            self.assertEqual("CASE_ID,ACTIVITY,EVENT_TIME", request.url.params["fields"])
            self.assertEqual("4", request.url.params["pageSize"])
            data = [
                {"CASE_ID": case_id, "ACTIVITY": activity, "EVENT_TIME": timestamp}
                for activity, timestamp in zip(activities, timestamps)
            ]
            return httpx.Response(200, json={"page": 0, "pageSize": 4, "total": len(data), "content": {
                "headers": [
                    {"id": "CASE_ID", "name": "Case", "type": "string"},
                    {"id": "ACTIVITY", "name": "Activity", "type": "string"},
                    {"id": "EVENT_TIME", "name": "Timestamp", "type": "date"},
                ],
                "data": data,
            }})

        connection = type("Connection", (), {
            "provider": "celonis",
            "settings": {"base_url": "https://team.eu-3.celonis.cloud"},
        })()
        resource = type("Resource", (), {
            "id": "resource-id",
            "resource_type": "celonis_process_record",
            "external_id": "procurement:events",
            "name": "Procurement / Event Log",
            "metadata_json": {
                "knowledge_model_id": "procurement",
                "record_id": "events",
                "fields": [
                    {"id": "CASE_ID", "name": "Case ID", "type": "string"},
                    {"id": "ACTIVITY", "name": "Activity", "type": "string"},
                    {"id": "EVENT_TIME", "name": "Timestamp", "type": "date"},
                ],
                "_engos_celonis_process_mapping": {
                    "case_field_id": "CASE_ID",
                    "activity_field_id": "ACTIVITY",
                    "timestamp_field_id": "EVENT_TIME",
                    "start_activities": ["Started"],
                    "completion_activities": ["Completed"],
                    "active_activities": ["Started", "Approved"],
                    "waiting_activities": ["Waiting"],
                    "manual_candidate_activities": ["Approved"],
                },
            },
        })()
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client), \
             patch("app.integration_ingestion.MAX_CELONIS_PROCESS_EVENTS_PER_RESOURCE", 4), \
             patch("app.integration_ingestion.CELONIS_PROCESS_PAGE_SIZE", 4), \
             patch("app.integration_ingestion.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 10, 6, tzinfo=timezone.utc)
            records = fetch_selected_records(connection, [resource], {
                "base_url": "https://team.eu-3.celonis.cloud",
                "client_id": "engos-client",
                "client_secret": secret,
            })[resource.id]

        self.assertEqual(["celonis_process_efficiency", "celonis_process_efficiency_sync"], [record.object_type for record in records])
        snapshot, marker = records
        self.assertTrue(snapshot.payload["metric_complete"])
        self.assertAlmostEqual(400 / 7, snapshot.payload["efficiency_percent"], places=3)
        self.assertEqual(25200, snapshot.payload["average_cycle_seconds"])
        self.assertEqual(1, snapshot.payload["cycle_time_comparison"]["current_case_count"])
        self.assertEqual(0, snapshot.payload["cycle_time_comparison"]["previous_case_count"])
        self.assertFalse(snapshot.payload["cycle_time_comparison"]["complete"])
        self.assertEqual(snapshot.payload["cycle_time_comparison"], marker.payload["cycle_time_comparison"])
        self.assertEqual([{
            "activity": "Approved",
            "event_count": 1,
            "case_count": 1,
            "active_seconds_total": 7200,
        }], snapshot.payload["manual_activity_candidates"])
        self.assertTrue(marker.payload["inventory_complete"])
        self.assertNotIn(case_id, str(records))
        self.assertNotIn(secret, str(records))
        self.assertNotIn("Started", str(records))


class CelonisOnboardingTests(unittest.TestCase):
    def test_selected_record_mapping_is_schema_validated_and_persisted(self) -> None:
        connection = type("Connection", (), {
            "id": "celonis-connection",
            "project_id": "project-1",
            "provider": "celonis",
        })()
        resource = type("Resource", (), {
            "id": "celonis-resource",
            "connection_id": connection.id,
            "resource_type": "celonis_process_record",
            "selected": False,
            "metadata_json": {"fields": CelonisProcessMappingTests.fields},
        })()
        mapping = {
            "case_field_id": "CASE_ID",
            "activity_field_id": "ACTIVITY",
            "timestamp_field_id": "EVENT_TIME",
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started", "Approved"],
            "waiting_activities": ["Waiting"],
            "manual_candidate_activities": ["Approved"],
        }
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        with patch("app.integration_api._project_access", return_value=(type("User", (), {"id": "user-1"})(), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(resource_ids=[resource.id], celonis_process_mappings={resource.id: mapping}),
                type("Principal", (), {})(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual(mapping, resource.metadata_json["_engos_celonis_process_mapping"])
        db.commit.assert_called_once()


class CelonisCardMetricTests(unittest.TestCase):
    def test_metric_requires_current_selected_complete_aggregate_and_keeps_automation_na(self) -> None:
        mapping = {
            "case_field_id": "CASE_ID",
            "activity_field_id": "ACTIVITY",
            "timestamp_field_id": "EVENT_TIME",
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started", "Approved"],
            "waiting_activities": ["Waiting"],
        }
        fields = CelonisProcessMappingTests.fields
        metadata = {
            "knowledge_model_id": "procurement",
            "record_id": "events",
            "fields": fields,
            "_engos_celonis_process_mapping": mapping,
        }
        now = datetime.now(timezone.utc)
        fingerprint = process_mapping_fingerprint(mapping)
        snapshot_payload = {
            "source": "celonis",
            "knowledge_model_id": "procurement",
            "record_id": "events",
            "mapping_fingerprint": fingerprint,
            "inventory_complete": True,
            "metric_complete": True,
            "event_count": 4,
            "completed_case_count": 1,
            "efficiency_percent": 400 / 7,
            "average_cycle_seconds": 25200,
            "active_seconds_total": 14400,
            "waiting_seconds_total": 10800,
            "cycle_seconds_total": 25200,
            "manual_activity_candidates": [{
                "activity": "Approved",
                "event_count": 1,
                "case_count": 1,
                "active_seconds_total": 7200,
            }],
            "cycle_time_comparison": {
                "window_days": 30,
                "minimum_cases_per_window": 5,
                "current_case_count": 5,
                "current_median_cycle_seconds": 3600,
                "previous_case_count": 5,
                "previous_median_cycle_seconds": 7200,
                "complete": True,
            },
            "measured_at": now.isoformat(),
        }
        marker_payload = {
            "source": "celonis",
            "status": "completed",
            "knowledge_model_id": "procurement",
            "record_id": "events",
            "mapping_fingerprint": fingerprint,
            "inventory_complete": True,
            "metric_complete": True,
            "cycle_time_comparison": snapshot_payload["cycle_time_comparison"],
            "measured_at": now.isoformat(),
        }
        resource = type("Resource", (), {
            "id": "celonis-resource",
            "connection_id": "celonis-connection",
            "external_id": "procurement:events",
            "name": "Procurement / Event Log",
            "selected": True,
            "resource_type": "celonis_process_record",
            "metadata_json": metadata,
        })()
        connection = type("Connection", (), {"id": "celonis-connection", "status": "connected"})()
        run = type("Run", (), {"status": "completed", "completed_at": now})()
        records = [
            type("Record", (), {"resource_id": resource.id, "object_type": "celonis_process_efficiency", "external_id": resource.id, "payload": snapshot_payload})(),
            type("Record", (), {"resource_id": resource.id, "object_type": "celonis_process_efficiency_sync", "external_id": resource.id, "payload": marker_payload})(),
        ]
        db = Mock()
        db.scalars.side_effect = [
            type("Result", (), {"all": lambda self: [resource]})(),
            type("Result", (), {"all": lambda self: [connection]})(),
            type("Result", (), {"all": lambda self: records})(),
        ]
        db.scalar.return_value = run

        result = _celonis_process_efficiency_metric_value(
            db, "Process Efficiency", "celonis_process_efficiency",
            "active event intervals divided by completed-case cycle time",
            "selected_celonis_process_event_aggregates", "flow efficiency", project_id="project-1",
        )

        self.assertEqual("57.1%", result["metric"]["value"])
        self.assertEqual({"label": "Avg Processing Time", "value": "4.0 hours"}, result["details"][0])
        self.assertEqual({"label": "Automation Rate", "value": "N/A"}, result["details"][1])
        self.assertEqual("mapped", result["provenance"]["mapping_status"])

        db.scalars.side_effect = [
            type("Result", (), {"all": lambda self: [resource]})(),
            type("Result", (), {"all": lambda self: [connection]})(),
            type("Result", (), {"all": lambda self: records})(),
        ]
        application = _celonis_process_efficiency_metric_value(
            db, "Application Processing", "celonis_application_processing",
            "mean completed-case cycle duration from mapped start through mapped completion",
            "selected_celonis_process_event_aggregates", "average processing time", project_id="project-1",
        )
        self.assertEqual("57.1%", application["metric"]["value"])
        self.assertEqual("processing efficiency", application["metric"]["label"])
        self.assertEqual(
            [
                {"label": "Avg Processing Time", "value": "7.0 hours"},
                {"label": "Auto-approval Rate", "value": "N/A"},
            ],
            application["details"],
        )
        self.assertEqual("N/A", application["details"][1]["value"])
        self.assertIn("does not prove automation or auto-approval", application["description"])
        self.assertIn("application processing", CARD_METRIC_RULES)

        db.scalars.side_effect = [
            type("Result", (), {"all": lambda self: [resource]})(),
            type("Result", (), {"all": lambda self: [connection]})(),
            type("Result", (), {"all": lambda self: records})(),
        ]
        gains = _celonis_process_efficiency_metric_value(
            db, "Process Efficiency Gains", "celonis_process_efficiency_gains",
            "percent reduction in current 30-day median completion-cycle time versus the prior 30-day median",
            "selected_celonis_process_event_aggregates", "median cycle-time change", project_id="project-1",
        )
        self.assertEqual("+50.0%", gains["metric"]["value"])
        self.assertEqual("median cycle-time change", gains["metric"]["label"])
        self.assertEqual("5 cases", gains["details"][0]["value"])
        self.assertEqual("1.0 hours", gains["details"][1]["value"])
        self.assertEqual("5 cases", gains["details"][2]["value"])
        self.assertEqual("2.0 hours", gains["details"][3]["value"])
        self.assertIn("descriptive", gains["description"])
        self.assertIn("process efficiency gains", CARD_METRIC_RULES)
        self.assertNotIn("process efficiency gains", CARD_DATA_REQUIREMENTS)

        db.scalars.side_effect = [
            type("Result", (), {"all": lambda self: [resource]})(),
            type("Result", (), {"all": lambda self: [connection]})(),
            type("Result", (), {"all": lambda self: records})(),
        ]
        workspace_gains = _celonis_process_efficiency_metric_value(
            db, "Process Efficiency Gains", "celonis_process_efficiency_gains",
            "period comparison", "selected_celonis_process_event_period_aggregates", "median cycle-time change",
            workspace_id="workspace-1",
        )
        self.assertEqual("+50.0%", workspace_gains["metric"]["value"])
        self.assertEqual("workspace_live_data", workspace_gains["source"])
        self.assertEqual("workspace-1", workspace_gains["provenance"]["workspace_id"])

        snapshot_payload["cycle_time_comparison"]["current_case_count"] = 4
        db.scalars.side_effect = [
            type("Result", (), {"all": lambda self: [resource]})(),
            type("Result", (), {"all": lambda self: [connection]})(),
            type("Result", (), {"all": lambda self: records})(),
        ]
        insufficient_sample = _celonis_process_efficiency_metric_value(
            db, "Process Efficiency Gains", "celonis_process_efficiency_gains",
            "period comparison", "selected_celonis_process_event_aggregates", "median cycle-time change",
            project_id="project-1",
        )
        self.assertEqual("N/A", insufficient_sample["metric"]["value"])
        self.assertIn("at least 5", insufficient_sample["description"])

        mapping["manual_candidate_activities"] = ["Approved"]
        metadata["_engos_celonis_process_mapping"] = mapping
        fingerprint = process_mapping_fingerprint(clean_process_mapping(mapping, fields))
        snapshot_payload["mapping_fingerprint"] = fingerprint
        marker_payload["mapping_fingerprint"] = fingerprint
        db.scalars.side_effect = [
            type("Result", (), {"all": lambda self: [resource]})(),
            type("Result", (), {"all": lambda self: [connection]})(),
            type("Result", (), {"all": lambda self: records})(),
        ]
        opportunities = _celonis_process_efficiency_metric_value(
            db, "Automation Opportunities", "celonis_automation_opportunities",
            "count explicit manual-step candidates with observed event activity; do not estimate savings",
            "selected_celonis_process_event_aggregates", "observed manual steps to assess", project_id="project-1",
        )
        self.assertEqual("1", opportunities["metric"]["value"])
        self.assertEqual("observed manual steps to assess", opportunities["metric"]["label"])
        self.assertIn("Approved", str(opportunities["details"]))
        self.assertIn("savings are not estimated", opportunities["description"])
        self.assertIn("automation opportunities", CARD_METRIC_RULES)
        self.assertNotIn("automation opportunities", CARD_DATA_REQUIREMENTS)

        unavailable = _metric_value(None, type("Project", (), {"id": "project-1"})(), "Application Processing", [])
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertEqual("mapped", unavailable["provenance"]["mapping_status"])
        automation_unavailable = _metric_value(
            None, type("Project", (), {"id": "project-1"})(), "Automation Opportunities", [],
        )
        self.assertEqual("N/A", automation_unavailable["metric"]["value"])
        self.assertEqual("mapped", automation_unavailable["provenance"]["mapping_status"])
        gains_unavailable = _metric_value(
            None, type("Project", (), {"id": "project-1"})(), "Process Efficiency Gains", [],
        )
        self.assertEqual("N/A", gains_unavailable["metric"]["value"])
        self.assertEqual("mapped", gains_unavailable["provenance"]["mapping_status"])

    def test_rejects_overlapping_or_unclassified_activity_mappings(self) -> None:
        raw = {
            "case_field_id": "CASE_ID",
            "activity_field_id": "ACTIVITY",
            "timestamp_field_id": "EVENT_TIME",
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started", "Waiting"],
            "waiting_activities": ["Waiting"],
        }
        with self.assertRaises(ValueError):
            clean_process_mapping(raw, CelonisProcessMappingTests.fields)


class CelonisProcessAggregationTests(unittest.TestCase):
    def test_calculates_weighted_active_time_ratio_and_cycle_time_without_case_ids(self) -> None:
        base = datetime(2026, 10, 5, tzinfo=timezone.utc)
        events = [
            {"case": "private-case-123", "activity": "Started", "timestamp": base},
            {"case": "private-case-123", "activity": "Waiting", "timestamp": base.replace(hour=2)},
            {"case": "private-case-123", "activity": "Approved", "timestamp": base.replace(hour=5)},
            {"case": "private-case-123", "activity": "Completed", "timestamp": base.replace(hour=7)},
        ]
        mapping = {
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started", "Approved"],
            "waiting_activities": ["Waiting"],
            "manual_candidate_activities": ["Approved"],
        }

        result = aggregate_process_events(events, mapping, inventory_complete=True)

        self.assertTrue(result["metric_complete"])
        self.assertEqual(1, result["completed_case_count"])
        self.assertEqual(14400, result["active_seconds_total"])
        self.assertEqual(10800, result["waiting_seconds_total"])
        self.assertEqual(25200, result["cycle_seconds_total"])
        self.assertAlmostEqual(400 / 7, result["efficiency_percent"], places=3)
        self.assertEqual(25200, result["average_cycle_seconds"])
        self.assertEqual([{
            "activity": "Approved",
            "event_count": 1,
            "case_count": 1,
            "active_seconds_total": 7200,
        }], result["manual_activity_candidates"])
        self.assertNotIn("private-case-123", str(result))

    def test_calculates_private_period_medians_from_complete_case_events(self) -> None:
        as_of = datetime(2026, 10, 6, tzinfo=timezone.utc)
        events = []
        for prefix, completion_at, duration_hours in (
            ("current", datetime(2026, 10, 1, tzinfo=timezone.utc), 2),
            ("previous", datetime(2026, 8, 20, tzinfo=timezone.utc), 4),
        ):
            for index in range(5):
                case = f"private-{prefix}-{index}"
                completed = completion_at + timedelta(minutes=index)
                events.extend((
                    {"case": case, "activity": "Started", "timestamp": completed - timedelta(hours=duration_hours)},
                    {"case": case, "activity": "Completed", "timestamp": completed},
                ))
        mapping = {
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started"],
            "waiting_activities": ["Waiting"],
        }

        result = aggregate_process_events(events, mapping, inventory_complete=True, as_of=as_of)

        self.assertTrue(result["metric_complete"])
        self.assertEqual({
            "window_days": 30,
            "minimum_cases_per_window": 5,
            "current_case_count": 5,
            "current_median_cycle_seconds": 7200,
            "previous_case_count": 5,
            "previous_median_cycle_seconds": 14400,
            "complete": True,
        }, result["cycle_time_comparison"])
        self.assertNotIn("private-current-0", str(result["cycle_time_comparison"]))

    def test_cycle_time_comparison_is_incomplete_for_partial_inventory(self) -> None:
        as_of = datetime(2026, 10, 6, tzinfo=timezone.utc)
        result = aggregate_process_events([], {
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started"],
            "waiting_activities": ["Waiting"],
        }, inventory_complete=False, as_of=as_of)
        self.assertFalse(result["cycle_time_comparison"]["complete"])

    def test_withholds_metric_when_completed_case_has_unmapped_activity(self) -> None:
        base = datetime(2026, 10, 5, tzinfo=timezone.utc)
        events = [
            {"case": "private-case", "activity": "Started", "timestamp": base},
            {"case": "private-case", "activity": "Not classified", "timestamp": base.replace(hour=1)},
            {"case": "private-case", "activity": "Completed", "timestamp": base.replace(hour=2)},
        ]
        result = aggregate_process_events(events, {
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started"],
            "waiting_activities": ["Waiting"],
        }, inventory_complete=True)

        self.assertFalse(result["metric_complete"])
        self.assertEqual(1, result["unclassified_case_count"])
        self.assertIsNone(result["efficiency_percent"])

    def test_incomplete_api_inventory_never_produces_a_metric(self) -> None:
        base = datetime(2026, 10, 5, tzinfo=timezone.utc)
        events = [
            {"case": "case", "activity": "Started", "timestamp": base},
            {"case": "case", "activity": "Completed", "timestamp": base.replace(hour=1)},
        ]
        result = aggregate_process_events(events, {
            "start_activities": ["Started"],
            "completion_activities": ["Completed"],
            "active_activities": ["Started"],
            "waiting_activities": ["Waiting"],
        }, inventory_complete=False)

        self.assertFalse(result["metric_complete"])
        self.assertIsNone(result["efficiency_percent"])


if __name__ == "__main__":
    unittest.main()
