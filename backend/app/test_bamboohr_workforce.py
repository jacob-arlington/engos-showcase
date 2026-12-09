from __future__ import annotations

import base64
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx

from app.bamboohr_workforce import aggregate_employee_roster
from app.integration_catalog import PROVIDER_BY_ID
from app.integration_connectors import ConnectorError, verify_and_discover
from app.integration_ingestion import fetch_selected_records
from app.project_card_metrics import (
    CARD_METRIC_RULES,
    _bamboohr_active_headcount_metric_value,
    _metric_value,
    _workspace_metric_value,
)


API_KEY = "bamboohr-temporary-test-api-key"
CONNECTION_SETTINGS = {"company_domain": "exampleco"}


class BambooHRConnectorTests(unittest.TestCase):
    def test_verifies_oauth_employee_dataset_with_bearer_and_no_customer_secret(self) -> None:
        access_token = "bamboohr-oauth-access-token"

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual(f"Bearer {access_token}", request.headers.get("authorization"))
            self.assertEqual("exampleco.bamboohr.com", request.url.host)
            if request.url.path == "/api/v1_2/datasets/employee/fields":
                return httpx.Response(200, json={
                    "fields": [{"name": "eeid"}, {"name": "status"}],
                    "meta": {"page": 1, "pageSize": 1000, "totalPages": 1},
                })
            self.assertEqual("POST", request.method)
            self.assertEqual({"fields": ["eeid", "status"], "page": 1, "pageSize": 1}, json.loads(request.content))
            return httpx.Response(200, json={
                "data": [{"fields": {"eeid": "employee-42", "status": "Active"}, "_restrictedFields": []}],
                "meta": {"page": 1, "pageSize": 1, "totalPages": 1, "totalItems": 1},
            })

        with patch("app.integration_connectors._client", return_value=httpx.Client(transport=httpx.MockTransport(respond))):
            verified = verify_and_discover("bamboohr", {
                "company_domain": "ExampleCo",
                "access_token": access_token,
            })

        self.assertEqual({"company_domain": "exampleco"}, verified.safe_settings)
        self.assertNotIn(access_token, repr(verified))
        self.assertNotIn("employee-42", repr(verified))

    def test_verifies_minimal_employee_dataset_access_without_retaining_rows_or_key(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("Basic " + base64.b64encode(f"{API_KEY}:x".encode()).decode(), request.headers["authorization"])
            self.assertEqual("exampleco.bamboohr.com", request.url.host)
            if request.url.path == "/api/v1_2/datasets/employee/fields":
                self.assertEqual("1000", request.url.params["page_size"])
                return httpx.Response(200, json={
                    "fields": [{"name": "eeid"}, {"name": "status"}, {"name": "dateOfBirth"}],
                    "meta": {"page": 1, "pageSize": 1000, "totalPages": 1},
                })
            self.assertEqual("POST", request.method)
            self.assertEqual("/api/v2/datasets/employee/data", request.url.path)
            query = json.loads(request.read())
            self.assertEqual(["eeid", "status"], query["fields"])
            self.assertEqual(1, query["pageSize"])
            return httpx.Response(200, json={
                "data": [{"fields": {"eeid": "42", "status": "Active"}, "_restrictedFields": []}],
                "meta": {"page": 1, "pageSize": 1, "totalPages": 1, "totalItems": 1},
            })

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("bamboohr", {
                "company_domain": "ExampleCo",
                "api_key": API_KEY,
            })
        self.assertEqual("read_only", PROVIDER_BY_ID["bamboohr"].access_mode)
        self.assertEqual(1, len(verified.resources))
        self.assertEqual("bamboohr_employee_roster", verified.resources[0].resource_type)
        self.assertEqual("employee", verified.resources[0].external_id)
        self.assertEqual({"company_domain": "exampleco"}, verified.safe_settings)
        self.assertNotIn(API_KEY, str(verified))
        self.assertNotIn("42", str(verified))
        self.assertNotIn("dateOfBirth", str(verified))

    def test_rejects_untrusted_tenant_domains_before_network_access(self) -> None:
        requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(500)

        for domain in ("evil.example", "exampleco.bamboohr.com.evil", "https://exampleco.bamboohr.com", "bad..name"):
            with self.subTest(domain=domain), patch(
                "app.integration_connectors._client",
                side_effect=lambda: httpx.Client(transport=httpx.MockTransport(respond)),
            ):
                with self.assertRaises(ConnectorError):
                    verify_and_discover("bamboohr", {"company_domain": domain, "api_key": API_KEY})
        self.assertEqual([], requests)

    def test_missing_minimal_fields_or_restricted_sample_is_not_accepted(self) -> None:
        def missing_fields(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"fields": [{"name": "status"}], "meta": {"page": 1, "totalPages": 1}})

        with patch("app.integration_connectors._client", return_value=httpx.Client(transport=httpx.MockTransport(missing_fields))):
            with self.assertRaises(ConnectorError):
                verify_and_discover("bamboohr", {"company_domain": "exampleco", "api_key": API_KEY})

        def restricted_sample(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/fields"):
                return httpx.Response(200, json={"fields": [{"name": "eeid"}, {"name": "status"}], "meta": {"page": 1, "totalPages": 1}})
            return httpx.Response(200, json={
                "data": [{"fields": {"eeid": "employee-42", "status": ""}, "_restrictedFields": ["employee_status"]}],
                "meta": {"page": 1, "pageSize": 1, "totalPages": 1, "totalItems": 1},
            })

        with patch("app.integration_connectors._client", return_value=httpx.Client(transport=httpx.MockTransport(restricted_sample))):
            with self.assertRaises(ConnectorError):
                verify_and_discover("bamboohr", {"company_domain": "exampleco", "api_key": API_KEY})


class BambooHRWorkforceAggregationTests(unittest.TestCase):
    def test_aggregates_only_complete_active_and_inactive_roster_counts(self) -> None:
        result = aggregate_employee_roster([
            {"fields": {"eeid": "1", "status": "Active"}, "_restrictedFields": []},
            {"fields": {"eeid": "2", "status": "Inactive"}, "_restrictedFields": []},
            {"fields": {"eeid": "3", "status": "active"}, "_restrictedFields": []},
        ], expected_total=3)
        self.assertTrue(result["inventory_complete"])
        self.assertEqual(3, result["employee_count"])
        self.assertEqual(2, result["active_employee_count"])
        self.assertEqual(1, result["inactive_employee_count"])
        self.assertNotIn("employee-1", str(result))

    def test_duplicate_identity_unknown_status_restriction_and_count_mismatch_withhold_completeness(self) -> None:
        duplicate = aggregate_employee_roster([
            {"fields": {"eeid": "1", "status": "Active"}},
            {"fields": {"eeid": "1", "status": "Active"}},
        ], expected_total=2)
        unknown_status = aggregate_employee_roster([
            {"fields": {"eeid": "1", "status": "On leave"}},
        ], expected_total=1)
        restricted = aggregate_employee_roster([
            {"fields": {"eeid": "1", "status": ""}, "_restrictedFields": ["employee_status"]},
        ], expected_total=1)
        mismatch = aggregate_employee_roster([
            {"fields": {"eeid": "1", "status": "Active"}},
        ], expected_total=2)
        for result in (duplicate, unknown_status, restricted, mismatch):
            self.assertFalse(result["inventory_complete"])

    def test_ingestion_paginates_bounded_fields_and_persists_aggregate_only(self) -> None:
        private_employee_ids = ("1001", "1002", "1003")

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("POST", request.method)
            self.assertEqual("Basic " + base64.b64encode(f"{API_KEY}:x".encode()).decode(), request.headers["authorization"])
            self.assertEqual("exampleco.bamboohr.com", request.url.host)
            payload = json.loads(request.read())
            self.assertEqual(["eeid", "status"], payload["fields"])
            self.assertNotIn("firstName", payload["fields"])
            page = payload["page"]
            values = [
                {"fields": {"eeid": private_employee_ids[0], "status": "Active"}, "firstName": "Sensitive"},
                {"fields": {"eeid": private_employee_ids[1], "status": "Inactive"}},
            ] if page == 1 else [
                {"fields": {"eeid": private_employee_ids[2], "status": "Active"}, "email": "private@example.invalid"},
            ]
            return httpx.Response(200, json={
                "data": values,
                "links": {"next": "page-2"} if page == 1 else {},
                "meta": {"page": page, "pageSize": 2, "totalPages": 2, "totalItems": 3},
            })

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.BAMBOOHR_WORKFORCE_PAGE_SIZE", 2), patch(
            "app.integration_ingestion.httpx.Client", return_value=client,
        ):
            records = fetch_selected_records(
                SimpleNamespace(provider="bamboohr", settings=CONNECTION_SETTINGS),
                [SimpleNamespace(id="hr-roster-resource", resource_type="bamboohr_employee_roster", external_id="employee", name="BambooHR employee roster")],
                {"company_domain": "exampleco", "api_key": API_KEY},
            )["hr-roster-resource"]
        self.assertEqual(2, len(records))
        by_type = {record.object_type: record.payload for record in records}
        snapshot = by_type["bamboohr_workforce_snapshot"]
        self.assertTrue(snapshot["inventory_complete"])
        self.assertEqual(3, snapshot["employee_count"])
        self.assertEqual(2, snapshot["active_employee_count"])
        self.assertEqual(1, snapshot["inactive_employee_count"])
        serialized = str(records)
        for value in (API_KEY, *private_employee_ids, "Sensitive", "private@example.invalid"):
            self.assertNotIn(value, serialized)


class BambooHRHeadcountMetricTests(unittest.TestCase):
    def _evaluate(self, *, complete: bool = True, completed_at: datetime | None = None, resource_count: int = 1) -> dict:
        now = datetime.now(timezone.utc)
        resource = SimpleNamespace(
            id="hr-roster-resource", connection_id="hr-connection", external_id="employee",
            name="BambooHR employee roster", selected=True, resource_type="bamboohr_employee_roster",
            metadata_json={"company_domain": "exampleco", "dataset": "employee"},
        )
        connection = SimpleNamespace(id="hr-connection", status="connected", settings=CONNECTION_SETTINGS)
        run = SimpleNamespace(status="completed", completed_at=completed_at or now)
        snapshot_payload = {
            "source": "bamboohr", "company_domain": "exampleco", "status": "completed" if complete else "partial",
            "measured_at": now.isoformat(), "inventory_complete": complete, "employee_count": 3,
            "active_employee_count": 2, "inactive_employee_count": 1, "unknown_status_count": 0,
            "restricted_status_count": 0, "source_total_items": 3, "observed_records": 3,
        }
        marker_payload = {
            **snapshot_payload,
            "page_count": 1,
            "source_page_count": 1,
            "pagination_complete": True,
            "dataset": "employee",
        }
        records = [
            SimpleNamespace(resource_id=resource.id, object_type="bamboohr_workforce_snapshot", external_id=resource.id, payload=snapshot_payload),
            SimpleNamespace(resource_id=resource.id, object_type="bamboohr_workforce_sync", external_id=resource.id, payload=marker_payload),
        ]
        db = Mock()
        db.scalars.side_effect = [
            SimpleNamespace(all=lambda: [resource] * resource_count),
            SimpleNamespace(all=lambda: records),
        ]
        db.get.return_value = connection
        db.scalar.return_value = run
        return _bamboohr_active_headcount_metric_value(
            db, "Headcount & Capacity", "bamboohr_active_headcount",
            "count active employees from a complete fresh BambooHR employee roster",
            "selected_bamboohr_active_employee_roster", "active employees", project_id="project-1",
        )

    def test_metric_rule_and_complete_current_metric(self) -> None:
        self.assertEqual("bamboohr_active_headcount", CARD_METRIC_RULES["headcount & capacity"][0])
        result = self._evaluate()
        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("mapped", result["provenance"]["mapping_status"])
        self.assertTrue(any(
            "capacity" in detail["label"].casefold() or "capacity" in detail["value"].casefold()
            for detail in result["details"]
        ))

    def test_stale_incomplete_and_ambiguous_rosters_return_na(self) -> None:
        stale = self._evaluate(completed_at=datetime.now(timezone.utc) - timedelta(days=2))
        incomplete = self._evaluate(complete=False)
        ambiguous = self._evaluate(resource_count=2)
        for result in (stale, incomplete, ambiguous):
            self.assertEqual("N/A", result["metric"]["value"])
            self.assertEqual("mapped", result["provenance"]["mapping_status"])

    def test_project_and_workspace_dispatch_use_bamboohr_metric_adapter(self) -> None:
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        workspace = SimpleNamespace(id="workspace-1")
        expected = {"metric": {"value": "mapped"}}
        with patch("app.project_card_metrics._bamboohr_active_headcount_metric_value", return_value=expected) as adapter:
            self.assertIs(expected, _metric_value(Mock(), project, "Headcount & Capacity", []))
            self.assertEqual("project-1", adapter.call_args.kwargs["project_id"])
            self.assertIs(expected, _workspace_metric_value(Mock(), workspace, "Headcount & Capacity"))
            self.assertEqual("workspace-1", adapter.call_args.kwargs["workspace_id"])


if __name__ == "__main__":
    unittest.main()
