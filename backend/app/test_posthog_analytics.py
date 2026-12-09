from __future__ import annotations

import unittest
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException

from app.integration_api import ResourceSelectionInput, select_integration_resources
from app.integration_catalog import PROVIDER_BY_ID
from app.integration_connectors import ConnectorError, posthog_project_analytics_metadata, verify_and_discover
from app.integration_ingestion import _posthog_feature_flag_counts, fetch_selected_records
from app.posthog_analytics import (
    POSTHOG_MAPPING_METADATA_KEY,
    clean_posthog_event_mapping,
    posthog_event_sql_literal,
    posthog_mapping_fingerprint,
)
from app.project_card_metrics import CARD_DATA_REQUIREMENTS, CARD_METRIC_RULES, _metric_value, _posthog_card_metric_value, _workspace_metric_value


EVENTS = [
    "evt_active_q91", "evt_eligible_q92", "evt_adopted_q93", "evt_engaged_q94",
    "evt_content_q95", "evt_dashboard_q96", "evt_view_q97", "evt_share_q98",
]
MAPPING = {
    "active_event": "evt_active_q91",
    "eligible_event": "evt_eligible_q92",
    "adoption_event": "evt_adopted_q93",
    "engagement_event": "evt_engaged_q94",
    "content_interaction_event": "evt_content_q95",
    "dashboard_view_event": "",
}
CONTENT_MAPPING = {
    **MAPPING,
    "content_view_event": "evt_view_q97",
    "content_share_event": "evt_share_q98",
    "content_id_property": "content_id",
    "content_privacy_acknowledged": True,
}


class PostHogMappingTests(unittest.TestCase):
    def test_mapping_accepts_only_exact_discovered_event_names(self) -> None:
        result = clean_posthog_event_mapping(MAPPING, EVENTS)
        self.assertEqual({
            **MAPPING,
            "content_view_event": "",
            "content_share_event": "",
            "content_id_property": "",
            "content_privacy_acknowledged": False,
        }, result)
        self.assertEqual("", clean_posthog_event_mapping({"active_event": ""}, EVENTS)["active_event"])
        legacy_mapping = {key: value for key, value in MAPPING.items() if key != "content_interaction_event"}
        self.assertEqual(
            posthog_mapping_fingerprint(legacy_mapping),
            posthog_mapping_fingerprint({**legacy_mapping, "content_interaction_event": ""}),
        )
        self.assertEqual(
            posthog_mapping_fingerprint(legacy_mapping),
            posthog_mapping_fingerprint({**legacy_mapping, "dashboard_view_event": ""}),
        )
        self.assertEqual(
            "evt_dashboard_q96",
            clean_posthog_event_mapping({"dashboard_view_event": "evt_dashboard_q96"}, EVENTS)["dashboard_view_event"],
        )

    def test_content_mapping_requires_discovered_events_property_and_consent(self) -> None:
        result = clean_posthog_event_mapping(CONTENT_MAPPING, EVENTS, ["content_id"])
        self.assertEqual("evt_view_q97", result["content_view_event"])
        self.assertEqual("evt_share_q98", result["content_share_event"])
        self.assertEqual("content_id", result["content_id_property"])
        self.assertTrue(result["content_privacy_acknowledged"])
        with self.assertRaises(ValueError):
            clean_posthog_event_mapping(CONTENT_MAPPING, EVENTS, ["email"])
        with self.assertRaises(ValueError):
            clean_posthog_event_mapping({**CONTENT_MAPPING, "content_view_event": "evt_content_q95"}, EVENTS, ["content_id"])

    def test_optional_content_fields_do_not_change_legacy_mapping_fingerprint(self) -> None:
        self.assertEqual(
            posthog_mapping_fingerprint(MAPPING),
            posthog_mapping_fingerprint({
                **MAPPING,
                "content_view_event": "",
                "content_share_event": "",
                "content_id_property": "",
                "content_privacy_acknowledged": False,
            }),
        )

    def test_rejects_unknown_fields_or_event_names(self) -> None:
        with self.assertRaises(ValueError):
            clean_posthog_event_mapping({"active_event": "missing"}, EVENTS)
        with self.assertRaises(ValueError):
            clean_posthog_event_mapping({"sql": "SELECT *"}, EVENTS)

    def test_event_literals_escape_clickhouse_quote_and_backslash(self) -> None:
        self.assertEqual("'it\\'s \\\\ live'", posthog_event_sql_literal("it's \\ live"))
        with self.assertRaises(ValueError):
            posthog_event_sql_literal("bad\nname")


class PostHogConnectorTests(unittest.TestCase):
    def test_oauth_connection_discovers_accessible_projects_without_event_inventory(self) -> None:
        access_token = "posthog-oauth-access-token"

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual(f"Bearer {access_token}", request.headers.get("authorization"))
            if request.url.path == "/oauth/userinfo/":
                return httpx.Response(200, json={"sub": "private-posthog-subject", "email": "private@example.invalid"})
            if request.url.path == "/api/projects/":
                return httpx.Response(200, json={
                    "count": 1,
                    "results": [{"id": 123, "name": "Selected product"}],
                })
            self.fail(f"Unexpected PostHog request: {request.url}")

        with patch("app.integration_connectors._client", return_value=httpx.Client(transport=httpx.MockTransport(respond))):
            verified = verify_and_discover("posthog", {
                "base_url": "https://us.posthog.com",
                "access_token": access_token,
            })

        self.assertEqual("PostHog US Cloud account", verified.name)
        self.assertTrue(verified.external_id.startswith("posthog-us-"))
        self.assertEqual(1, len(verified.resources))
        self.assertEqual("123", verified.resources[0].external_id)
        self.assertEqual("not_loaded", verified.resources[0].metadata["event_inventory_status"])
        self.assertEqual([], verified.resources[0].metadata["event_names"])
        self.assertNotIn("private-posthog-subject", repr(verified))
        self.assertNotIn("private@example.invalid", repr(verified))
        self.assertNotIn(access_token, repr(verified))

    def test_loads_event_and_property_names_only_for_the_selected_project(self) -> None:
        access_token = "posthog-oauth-access-token"
        requested = []

        def respond(request: httpx.Request) -> httpx.Response:
            requested.append(request.url.path)
            self.assertEqual(f"Bearer {access_token}", request.headers.get("authorization"))
            if request.url.path.endswith("/event_definitions/"):
                self.assertEqual("123", request.url.path.split("/")[3])
                return httpx.Response(200, json={"count": 1, "results": [{"name": "product_view"}]})
            if request.url.path.endswith("/property_definitions/"):
                return httpx.Response(200, json={
                    "count": 1,
                    "results": [{"name": "content_id", "sample_value": "private-value"}],
                })
            self.fail(f"Unexpected PostHog request: {request.url}")

        with patch("app.integration_connectors._client", return_value=httpx.Client(transport=httpx.MockTransport(respond))):
            metadata = posthog_project_analytics_metadata("https://us.posthog.com", "123", access_token)

        self.assertEqual(["product_view"], metadata["event_names"])
        self.assertEqual("complete", metadata["event_inventory_status"])
        self.assertEqual(["content_id"], metadata["event_property_names"])
        self.assertEqual("complete", metadata["event_property_inventory_status"])
        self.assertEqual([
            "/api/projects/123/event_definitions/",
            "/api/projects/123/property_definitions/",
        ], requested)
        self.assertNotIn("private-value", repr(metadata))

    def test_discovers_bounded_safe_event_inventory_without_credentials(self) -> None:
        secret = "posthog-temporary-test-key"

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("GET", request.method)
            self.assertEqual("Bearer " + secret, request.headers.get("authorization"))
            if request.url.path.endswith("/event_definitions/"):
                self.assertEqual("true", request.url.params.get("exclude_stale"))
                return httpx.Response(200, json={
                    "count": 2,
                    "count_is_capped": False,
                    "results": [{"name": "evt_active_q91", "secret": "discard"}, {"name": "evt_eligible_q92"}],
                })
            if request.url.path.endswith("/property_definitions/"):
                self.assertEqual("event", request.url.params.get("type"))
                return httpx.Response(200, json={
                    "count": 2,
                    "results": [
                        {"name": "content_id", "sample_value": "secret-content-value"},
                        {"name": "email", "sample_value": "person@example.invalid"},
                    ],
                })
            self.fail(f"Unexpected PostHog request: {request.url}")

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("posthog", {
                "base_url": "https://us.posthog.com",
                "project_id": "123",
                "personal_api_key": secret,
            })
        self.assertEqual("posthog_project", verified.resources[0].resource_type)
        self.assertEqual(["evt_active_q91", "evt_eligible_q92"], verified.resources[0].metadata["event_names"])
        self.assertTrue(verified.resources[0].metadata["event_inventory_complete"])
        self.assertEqual(["content_id"], verified.resources[0].metadata["event_property_names"])
        self.assertTrue(verified.resources[0].metadata["event_property_inventory_complete"])
        self.assertNotIn(secret, str(verified))
        self.assertNotIn("discard", str(verified))
        self.assertNotIn("secret-content-value", str(verified))
        self.assertNotIn("person@example.invalid", str(verified))
        self.assertEqual("read_only", PROVIDER_BY_ID["posthog"].access_mode)

    def test_rejects_nonofficial_region_and_non_numeric_project(self) -> None:
        with self.assertRaises(ConnectorError):
            verify_and_discover("posthog", {
                "base_url": "https://posthog.example.com",
                "project_id": "123",
                "personal_api_key": "temporary-test-key",
            })
        with self.assertRaises(ConnectorError):
            verify_and_discover("posthog", {
                "base_url": "https://us.posthog.com",
                "project_id": "123;DROP",
                "personal_api_key": "temporary-test-key",
            })
        with self.assertRaises(ConnectorError):
            verify_and_discover("posthog", {
                "base_url": "https://us.posthog.com:not-a-port",
                "project_id": "123",
                "personal_api_key": "temporary-test-key",
            })

    def test_missing_optional_property_scope_does_not_block_posthog_connection(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/event_definitions/"):
                return httpx.Response(200, json={"count": 1, "results": [{"name": "evt_view_q97"}]})
            if request.url.path.endswith("/property_definitions/"):
                return httpx.Response(403, json={"detail": "scope unavailable"})
            self.fail(f"Unexpected PostHog request: {request.url}")

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("posthog", {
                "base_url": "https://us.posthog.com",
                "project_id": "123",
                "personal_api_key": "temporary-test-key",
            })
        metadata = verified.resources[0].metadata
        self.assertEqual(["evt_view_q97"], metadata["event_names"])
        self.assertEqual([], metadata["event_property_names"])
        self.assertEqual("permission_unavailable", metadata["event_property_inventory_status"])


class PostHogOnboardingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = SimpleNamespace(id="posthog-connection", project_id="project-1", provider="posthog")
        self.resource = SimpleNamespace(
            id="posthog-resource",
            connection_id=self.connection.id,
            resource_type="posthog_project",
            selected=False,
            metadata_json={"project_id": "123", "event_names": EVENTS, "event_property_names": ["content_id"]},
        )
        self.db = Mock()
        self.db.get.return_value = self.connection
        self.db.scalars.return_value.all.return_value = [self.resource]

    def _save(self, mappings: dict[str, dict[str, str | bool | None]]) -> None:
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="user-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": self.connection.id}):
            select_integration_resources(
                self.connection.id,
                ResourceSelectionInput(resource_ids=[self.resource.id], posthog_analytics_mappings=mappings),
                SimpleNamespace(),
                self.db,
            )

    def test_saves_schema_valid_mapping_and_only_audit_counts(self) -> None:
        self._save({self.resource.id: MAPPING})
        self.assertEqual({
            **MAPPING,
            "content_view_event": "",
            "content_share_event": "",
            "content_id_property": "",
            "content_privacy_acknowledged": False,
        }, self.resource.metadata_json[POSTHOG_MAPPING_METADATA_KEY])
        self.db.commit.assert_called_once()

    def test_rejects_mapping_not_in_discovered_event_inventory(self) -> None:
        with self.assertRaises(HTTPException) as error:
            self._save({self.resource.id: {**MAPPING, "active_event": "sensitive_unknown_event"}})
        self.assertEqual(422, error.exception.status_code)

    def test_saves_privacy_acknowledged_content_mapping(self) -> None:
        self._save({self.resource.id: CONTENT_MAPPING})
        saved = self.resource.metadata_json[POSTHOG_MAPPING_METADATA_KEY]
        self.assertEqual("content_id", saved["content_id_property"])
        self.assertTrue(saved["content_privacy_acknowledged"])

    def test_rejects_content_property_not_in_discovered_inventory(self) -> None:
        with self.assertRaises(HTTPException) as error:
            self._save({self.resource.id: {**CONTENT_MAPPING, "content_id_property": "email"}})
        self.assertEqual(422, error.exception.status_code)


class PostHogIngestionTests(unittest.TestCase):
    def test_sync_queries_only_mapped_events_and_persists_aggregate_only_records(self) -> None:
        api_key = "posthog-temporary-ingestion-key"
        private_flag_key = "internal_flag_key_do_not_persist"
        private_email = "flag-owner@example.invalid"
        queries: list[str] = []
        results_by_name = {
            "EngOS content interactions current 30 days": 1350,
            "EngOS content interactions previous 30 days": 1200,
            "EngOS dashboard views 30 days": 84,
            "EngOS dashboard identified viewers · 30 days": 42,
            "EngOS active users · 30 days": 120,
            "EngOS eligible users · 30 days": 100,
            "EngOS adoption users · 30 days": 75,
            "EngOS engagement users · 30 days": 80,
        }

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("Bearer " + api_key, request.headers.get("authorization"))
            if request.url.path.endswith("/query/"):
                payload = request.read()
                data = json.loads(payload)
                query = data["query"]["query"]
                queries.append(query)
                self.assertEqual("HogQLQuery", data["query"]["kind"])
                return httpx.Response(200, json={"results": [[results_by_name[data["name"]]]]})
            if request.url.path.endswith("/feature_flags/"):
                self.assertEqual("false", request.url.params.get("archived"))
                return httpx.Response(200, json={"count": 2, "results": [
                    {"id": 1, "active": True, "archived": False, "deleted": False, "key": private_flag_key,
                     "filters": {"users": ["person-private"]}, "created_by": {"email": private_email}},
                    {"id": 2, "active": False, "archived": False, "deleted": False, "key": "other-private-key"},
                ]})
            self.fail(f"Unexpected PostHog request: {request.url}")

        connection = SimpleNamespace(
            provider="posthog",
            settings={"base_url": "https://us.posthog.com", "project_id": "123"},
        )
        resource = SimpleNamespace(
            id="posthog-resource",
            resource_type="posthog_project",
            external_id="123",
            name="PostHog project 123",
            metadata_json={
                "project_id": "123",
                "event_names": EVENTS,
                "event_property_names": ["content_id"],
                "event_inventory_complete": True,
                POSTHOG_MAPPING_METADATA_KEY: {**MAPPING, "dashboard_view_event": "evt_dashboard_q96"},
            },
        )
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {
                "base_url": "https://us.posthog.com",
                "personal_api_key": api_key,
            })[resource.id]

        self.assertEqual(8, len(queries))
        self.assertEqual(3, len(records))
        by_type = {record.object_type: record.payload for record in records}
        analytics = by_type["posthog_product_analytics"]
        self.assertEqual({
            "active_users": 120,
            "eligible_users": 100,
            "adoption_users": 75,
            "engagement_users": 80,
            "content_interactions_current": 1350,
            "content_interactions_previous": 1200,
            "dashboard_views": 84,
            "dashboard_viewers": 42,
        }, analytics["counts"])
        self.assertTrue(analytics["mapped_fields"]["content_interactions_current"])
        self.assertTrue(analytics["mapped_fields"]["content_interactions_previous"])
        self.assertTrue(analytics["mapped_fields"]["dashboard_views"])
        self.assertTrue(analytics["mapped_fields"]["dashboard_viewers"])
        self.assertTrue(any("timestamp >= now() - INTERVAL 30 DAY" in query for query in queries))
        self.assertTrue(any(
            "timestamp >= now() - INTERVAL 60 DAY" in query
            and "timestamp < now() - INTERVAL 30 DAY" in query
            for query in queries
        ))
        self.assertEqual({"total_flags": 2, "active_flags": 1, "inactive_flags": 1}, {
            key: by_type["posthog_feature_flags"][key]
            for key in ("total_flags", "active_flags", "inactive_flags")
        })
        all_persisted = str(records)
        for private_value in (api_key, private_flag_key, private_email, "person-private", *EVENTS):
            self.assertNotIn(private_value, all_persisted)

    def test_content_interaction_sync_uses_scoped_property_and_persists_aggregates_only(self) -> None:
        api_key = "posthog-content-test-key"
        private_content_id = "private-content-id-428"
        result_names = {
            "EngOS active users · 30 days": 120,
            "EngOS eligible users · 30 days": 100,
            "EngOS adoption users · 30 days": 75,
            "EngOS engagement users · 30 days": 80,
            "EngOS content interactions current 30 days": 1350,
            "EngOS content interactions previous 30 days": 1200,
            "EngOS content views with ID 30 days": 400,
            "EngOS distinct viewed content items 30 days": 4,
            "EngOS content viewers · 30 days": 100,
            "EngOS content interactors among viewers · 30 days": 75,
            "EngOS content sharers among viewers · 30 days": 15,
        }
        queries: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("Bearer " + api_key, request.headers.get("authorization"))
            if request.url.path.endswith("/property_definitions/"):
                self.assertEqual("evt_view_q97", request.url.params.get("event_names"))
                self.assertEqual("content_id", request.url.params.get("search"))
                return httpx.Response(200, json={"count": 1, "results": [{"name": "content_id", "sample_value": private_content_id}]})
            if request.url.path.endswith("/query/"):
                data = json.loads(request.read())
                query = data["query"]["query"]
                queries.append(query)
                name = data["name"]
                return httpx.Response(200, json={"results": [[result_names[name]]]})
            if request.url.path.endswith("/feature_flags/"):
                return httpx.Response(200, json={"count": 0, "results": []})
            self.fail(f"Unexpected PostHog request: {request.url}")

        connection = SimpleNamespace(
            provider="posthog",
            settings={"base_url": "https://us.posthog.com", "project_id": "123"},
        )
        resource = SimpleNamespace(
            id="posthog-content-resource",
            resource_type="posthog_project",
            external_id="123",
            name="PostHog project 123",
            metadata_json={
                "project_id": "123",
                "event_names": EVENTS,
                "event_property_names": ["content_id"],
                "event_inventory_complete": True,
                POSTHOG_MAPPING_METADATA_KEY: CONTENT_MAPPING,
            },
        )
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {
                "base_url": "https://us.posthog.com",
                "personal_api_key": api_key,
            })[resource.id]

        by_type = {record.object_type: record.payload for record in records}
        analytics = by_type["posthog_product_analytics"]
        self.assertEqual(400, analytics["counts"]["content_views"])
        self.assertEqual(4, analytics["counts"]["content_posts"])
        self.assertEqual(100, analytics["counts"]["content_viewers"])
        self.assertEqual(75, analytics["counts"]["content_interactors"])
        self.assertEqual(15, analytics["counts"]["content_sharers"])
        self.assertTrue(analytics["mapped_fields"]["content_interaction"])
        self.assertTrue(analytics["analytics_complete"])
        self.assertEqual("complete", analytics["content_mapping_status"])
        self.assertTrue(any("properties.content_id" in query for query in queries))
        serialized = str(records)
        for private_value in (api_key, private_content_id, "evt_view_q97", "evt_share_q98"):
            self.assertNotIn(private_value, serialized)

    def test_incomplete_flag_pagination_is_not_reported_as_a_complete_inventory(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"count": 2, "results": [
                {"id": 1, "active": True, "archived": False, "deleted": False},
            ]})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            counts, complete = _posthog_feature_flag_counts(
                client, "https://us.posthog.com", "123", {"Authorization": "Bearer test"},
            )
        self.assertEqual({"total_flags": 1, "active_flags": 1, "inactive_flags": 0}, counts)
        self.assertFalse(complete)


class PostHogCardMetricTests(unittest.TestCase):
    def _evaluate(
        self,
        metric_id: str,
        *,
        denominator: int = 100,
        completed_at: datetime | None = None,
        title: str = "User Adoption",
        label: str = "adoption among eligible people",
        content_current: int = 1350,
        content_previous: int = 1200,
        dashboard_event: str = "",
        dashboard_viewers: int = 42,
        dashboard_views: int = 84,
        content_mapping: bool = False,
        content_views: int = 400,
        content_posts: int = 4,
        content_viewers: int = 100,
        content_interactors: int = 75,
        content_sharers: int = 15,
        content_privacy_acknowledged: bool = True,
    ) -> dict:
        now = datetime.now(timezone.utc)
        mapping = dict(MAPPING)
        mapping["dashboard_view_event"] = dashboard_event
        if content_mapping:
            mapping.update({key: CONTENT_MAPPING[key] for key in (
                "content_view_event", "content_share_event", "content_id_property", "content_privacy_acknowledged",
            )})
            mapping["content_privacy_acknowledged"] = content_privacy_acknowledged
        fingerprint = posthog_mapping_fingerprint(mapping)
        metadata = {
            "project_id": "123", "event_names": EVENTS, "event_property_names": ["content_id"],
            POSTHOG_MAPPING_METADATA_KEY: mapping,
        }
        resource = SimpleNamespace(
            id="posthog-resource", connection_id="posthog-connection", external_id="123",
            name="PostHog project 123", selected=True, resource_type="posthog_project", metadata_json=metadata,
        )
        connection = SimpleNamespace(id="posthog-connection", status="connected")
        run = SimpleNamespace(status="completed", completed_at=completed_at or now)
        mapped_fields = {
            "active_users": True,
            "eligible_users": True,
            "adoption_users": True,
            "engagement_users": True,
            "content_interactions_current": True,
            "content_interactions_previous": True,
            "dashboard_viewers": bool(dashboard_event),
            "dashboard_views": bool(dashboard_event),
            "content_interaction": content_mapping,
        }
        for field in ("content_views", "content_posts", "content_viewers", "content_interactors", "content_sharers"):
            mapped_fields[field] = content_mapping
        analytics = {
            "source": "posthog", "project_id": "123", "mapping_fingerprint": fingerprint,
            "window_days": 30, "mapped_fields": mapped_fields, "analytics_complete": True,
            "content_mapping_status": "complete" if content_mapping else "unmapped",
            "counts": {
                "active_users": 120,
                "eligible_users": denominator,
                "adoption_users": 75,
                "engagement_users": 80,
                "content_interactions_current": content_current,
                "content_interactions_previous": content_previous,
                "dashboard_viewers": dashboard_viewers,
                "dashboard_views": dashboard_views,
                "content_views": content_views,
                "content_posts": content_posts,
                "content_viewers": content_viewers,
                "content_interactors": content_interactors,
                "content_sharers": content_sharers,
            },
            "measured_at": now.isoformat(),
        }
        flags = {
            "source": "posthog", "project_id": "123", "inventory_complete": True,
            "inventory_status": "complete", "total_flags": 2, "active_flags": 1,
            "inactive_flags": 1, "measured_at": now.isoformat(),
        }
        marker = {
            "source": "posthog", "status": "completed", "project_id": "123",
            "mapping_fingerprint": fingerprint, "analytics_complete": True,
            "mapped_fields": mapped_fields, "content_mapping_status": "complete" if content_mapping else "unmapped",
            "feature_flag_inventory_complete": True,
            "feature_flag_inventory_status": "complete", "measured_at": now.isoformat(),
        }
        records = [
            SimpleNamespace(resource_id=resource.id, object_type="posthog_product_analytics", external_id=resource.id, payload=analytics),
            SimpleNamespace(resource_id=resource.id, object_type="posthog_feature_flags", external_id=resource.id, payload=flags),
            SimpleNamespace(resource_id=resource.id, object_type="posthog_sync", external_id=resource.id, payload=marker),
        ]
        db = Mock()
        db.scalars.side_effect = [
            SimpleNamespace(all=lambda: [resource]),
            SimpleNamespace(all=lambda: records),
        ]
        db.get.return_value = connection
        db.scalar.return_value = run
        return _posthog_card_metric_value(
            db, title, metric_id,
            "mapped adoption users divided by mapped eligible users",
            "selected_posthog_eligible_and_adoption_event_aggregates", label,
            project_id="project-1",
        )

    def test_calculates_adoption_rate_and_feature_flag_inventory(self) -> None:
        adoption = self._evaluate("posthog_user_adoption")
        flags = self._evaluate("posthog_feature_flags")
        self.assertEqual("75.0%", adoption["metric"]["value"])
        self.assertEqual("mapped", adoption["provenance"]["mapping_status"])
        self.assertEqual("2", flags["metric"]["value"])
        self.assertEqual("1", flags["details"][0]["value"])

    def test_zero_denominator_and_stale_sync_return_na(self) -> None:
        zero = self._evaluate("posthog_user_adoption", denominator=0)
        stale = self._evaluate("posthog_user_adoption", completed_at=datetime.now(timezone.utc) - timedelta(days=2))
        self.assertEqual("N/A", zero["metric"]["value"])
        self.assertEqual("N/A", stale["metric"]["value"])

    def test_content_trend_uses_observed_event_counts_and_requires_a_baseline(self) -> None:
        trend = self._evaluate(
            "posthog_content_interaction_trend",
            title="Content Trend Analysis",
            label="change vs previous 30 days",
        )
        self.assertEqual("+12.5%", trend["metric"]["value"])
        self.assertEqual("change vs previous 30 days", trend["metric"]["label"])
        self.assertEqual("1,350", trend["details"][0]["value"])
        self.assertEqual("1,200", trend["details"][1]["value"])
        self.assertIn("not a prediction", trend["description"])
        zero_baseline = self._evaluate(
            "posthog_content_interaction_trend",
            title="Content Trend Analysis",
            label="change vs previous 30 days",
            content_previous=0,
        )
        self.assertEqual("N/A", zero_baseline["metric"]["value"])
        self.assertIn("baseline is zero or unavailable", zero_baseline["provenance"]["reason"])

    def test_dashboard_usage_reports_unique_identified_viewers_and_total_views(self) -> None:
        no_connection = _posthog_card_metric_value(
            None,
            "Dashboard Usage",
            *CARD_METRIC_RULES["dashboard usage"],
            project_id="project-1",
        )
        self.assertEqual("N/A", no_connection["metric"]["value"])
        self.assertEqual(
            [
                {"label": "Dashboard view events", "value": "N/A"},
                {"label": "Identified unique viewers", "value": "N/A"},
            ],
            no_connection["details"],
        )

        usage = self._evaluate(
            "posthog_dashboard_usage",
            title="Dashboard Usage",
            label="unique identified viewers in last 30 days",
            dashboard_event="evt_dashboard_q96",
            dashboard_viewers=42,
            dashboard_views=84,
        )
        self.assertEqual("42", usage["metric"]["value"])
        self.assertEqual("unique identified viewers in last 30 days", usage["metric"]["label"])
        self.assertEqual("84", usage["details"][0]["value"])
        self.assertEqual("42", usage["details"][1]["value"])
        self.assertIn("does not infer session duration", usage["description"])

        missing_mapping = self._evaluate("posthog_dashboard_usage", title="Dashboard Usage")
        self.assertEqual("N/A", missing_mapping["metric"]["value"])
        self.assertIn("Map an exact discovered dashboard-view event", missing_mapping["provenance"]["reason"])
        self.assertEqual(
            [
                {"label": "Dashboard view events", "value": "N/A"},
                {"label": "Identified unique viewers", "value": "N/A"},
            ],
            missing_mapping["details"],
        )

        inconsistent = self._evaluate(
            "posthog_dashboard_usage", title="Dashboard Usage",
            dashboard_event="evt_dashboard_q96", dashboard_viewers=85, dashboard_views=84,
        )
        self.assertEqual("N/A", inconsistent["metric"]["value"])

    def test_content_interaction_reports_observed_viewer_rates_and_views_per_post(self) -> None:
        metric = self._evaluate(
            "posthog_content_interaction",
            title="Content Interaction",
            label="identified viewers who interacted",
            content_mapping=True,
        )
        self.assertEqual("75.0%", metric["metric"]["value"])
        self.assertEqual("identified viewers who interacted", metric["metric"]["label"])
        self.assertEqual(
            [
                {"label": "Views per Post", "value": "100.0"},
                {"label": "Share Rate", "value": "15.0%"},
            ],
            metric["details"],
        )
        self.assertIn("identified viewers", metric["description"])
        self.assertIn("no content IDs", metric["description"])

        no_consent = self._evaluate(
            "posthog_content_interaction",
            title="Content Interaction",
            label="identified viewers who interacted",
            content_mapping=True,
            content_privacy_acknowledged=False,
        )
        self.assertEqual("N/A", no_consent["metric"]["value"])

    def test_project_and_workspace_title_dispatch_use_posthog_adapter(self) -> None:
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        workspace = SimpleNamespace(id="workspace-1")
        expected = {"metric": {"value": "mapped"}}
        with patch("app.project_card_metrics._posthog_card_metric_value", return_value=expected) as adapter:
            self.assertIs(expected, _metric_value(Mock(), project, "User Adoption", []))
            self.assertEqual("posthog_user_adoption", adapter.call_args.args[2])
            self.assertEqual("project-1", adapter.call_args.kwargs["project_id"])
            self.assertIs(expected, _workspace_metric_value(Mock(), workspace, "User Engagement"))
            self.assertEqual("posthog_user_engagement", adapter.call_args.args[2])
            self.assertEqual("workspace-1", adapter.call_args.kwargs["workspace_id"])
            self.assertIs(expected, _metric_value(Mock(), project, "Content Trend Analysis", []))
            self.assertEqual("posthog_content_interaction_trend", adapter.call_args.args[2])
            self.assertIs(expected, _metric_value(Mock(), project, "Content Interaction", []))
            self.assertEqual("posthog_content_interaction", adapter.call_args.args[2])
            self.assertIs(expected, _metric_value(Mock(), project, "Dashboard Usage", []))
            self.assertEqual("posthog_dashboard_usage", adapter.call_args.args[2])
            self.assertIn("content trend analysis", CARD_METRIC_RULES)
            self.assertNotIn("content trend analysis", CARD_DATA_REQUIREMENTS)
            self.assertIn("content interaction", CARD_METRIC_RULES)
            self.assertNotIn("content interaction", CARD_DATA_REQUIREMENTS)
            self.assertIn("dashboard usage", CARD_METRIC_RULES)
            self.assertNotIn("dashboard usage", CARD_DATA_REQUIREMENTS)


if __name__ == "__main__":
    unittest.main()
