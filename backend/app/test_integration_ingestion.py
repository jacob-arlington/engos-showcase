import hashlib
import hashlib
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base
from app.integration_connectors import ConnectorError, verify_and_discover
from app.integration_catalog import PROVIDER_BY_ID
from app.github_release_semantics import GITHUB_HOTFIX_TASKS_METADATA_KEY, clean_github_hotfix_task_names
from app.integration_api import (
    ProviderIdentityMappingInput,
    ResourceSelectionInput,
    _upsert_resources,
    list_provider_assignee_identities,
    map_provider_assignee_identity,
    select_integration_resources,
    unmap_provider_assignee_identity,
)
from app.integration_ingestion import IngestedRecord, _ado_linked_work_item_ids, _ado_member_remaining_capacities, _ado_records, _argocd_records, _circleci_records, _github_records, _github_release_inventory_records, _gitlab_records, _harness_records, _jira_linked_work_item_ids, _jira_records, _prometheus_records, _slack_records, build_defect_inventory_records, fetch_selected_records
from app.work_item_semantics import (
    change_request_classification_fingerprint as calculate_change_request_fingerprint,
    defect_type_classification_fingerprint as calculate_defect_type_fingerprint,
    incident_type_classification_fingerprint as calculate_incident_type_fingerprint,
    incident_lifecycle_classification_fingerprint as calculate_incident_lifecycle_fingerprint,
    incident_service_field_classification_fingerprint as calculate_incident_service_field_fingerprint,
    is_defect_work_item,
    risk_type_classification_fingerprint as calculate_risk_type_fingerprint,
    story_classification_fingerprint as calculate_story_classification_fingerprint,
    test_case_type_classification_fingerprint as calculate_test_case_type_fingerprint,
)
from app.credential_vault import decrypt_credentials, encrypt_credentials
from app.main import app
from app.models import (
    AuditEvent,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    ProviderIdentityMapping,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.project_card_metrics import _metric_value, _selected_schedule_resources, _workspace_metric_value
from app.schemas import Principal


class HarnessIngestionTests(unittest.TestCase):
    def test_jira_due_date_history_normalizes_only_valid_date_only_midnight_values(self) -> None:
        from app.integration_ingestion import _jira_due_date_text

        for value in ("2026-09-05 00:00:00", "2026-09-05 00:00:00.0", "2026-09-05 00:00:00.000"):
            with self.subTest(value=value):
                self.assertEqual("2026-09-05", _jira_due_date_text(value))
        for value in (None, "2026-09-05", "2026-02-30 00:00:00.0", "2026-09-05 12:00:00.0",
                      "2026-09-05T12:00:00+02:00", "invalid"):
            with self.subTest(value=value):
                self.assertEqual(value, _jira_due_date_text(value))

    def test_legacy_actions_catalog_points_users_to_managed_github_app(self) -> None:
        self.assertIn("Connect GitHub", PROVIDER_BY_ID["github_actions"].unavailable_reason)
        self.assertIn("no personal access token is required", PROVIDER_BY_ID["github_actions"].unavailable_reason)

    def test_managed_github_app_imports_actions_without_a_pat_connector(self) -> None:
        resource = SimpleNamespace(id="repo", resource_type="repository", external_id="sample/engos", name="engos")
        repository = IngestedRecord("repository_branch", "main", "main", None, {"source": "github"})
        workflow = IngestedRecord("pipeline_definition", "ci", "CI", None, {"source": "github_actions"})
        with patch("app.integration_ingestion._github_records", side_effect=[[repository], [workflow]]) as fetch:
            records = fetch_selected_records(SimpleNamespace(provider="github", auth_type="github_app"), [resource], {"personal_access_token": "test-token"})["repo"]
        self.assertEqual([repository, workflow], records)
        self.assertFalse(fetch.call_args_list[0].kwargs["actions"])
        self.assertTrue(fetch.call_args_list[1].kwargs["actions"])

    def test_managed_github_actions_denial_preserves_repository_data_and_marks_unavailable(self) -> None:
        resource = SimpleNamespace(id="repo", resource_type="repository", external_id="sample/engos", name="engos")
        repository = IngestedRecord("repository_branch", "main", "main", None, {"source": "github"})
        with patch("app.integration_ingestion._github_records", side_effect=[[repository], ConnectorError("provider_forbidden", "denied")]):
            records = fetch_selected_records(SimpleNamespace(provider="github", auth_type="github_app"), [resource], {"personal_access_token": "test-token"})["repo"]
        self.assertEqual(repository, records[0])
        self.assertEqual(4, len(records))
        self.assertTrue(all(r.payload["status"] == "unavailable" for r in records[1:]))

    def test_github_onboarding_discloses_release_cycle_time_commit_permission(self) -> None:
        github = PROVIDER_BY_ID["github"]
        self.assertIn("Contents: read", github.note)
        self.assertIn("Release Cycle Time", github.note)
        self.assertIn("exact SHA", github.note)

    def test_github_release_inventory_uses_bounded_second_page_sentinel_at_cap(self) -> None:
        page_two_has_release = False
        requested_pages: list[str] = []

        def release_item(identity: int) -> dict:
            return {
                "id": identity,
                "name": f"Release {identity}",
                "tag_name": f"v{identity}",
                "draft": False,
                "prerelease": False,
                "created_at": "2026-09-01T00:00:00Z",
                "published_at": "2026-09-01T00:00:00Z",
                "updated_at": "2026-09-01T00:00:00Z",
            }

        def respond(request: httpx.Request) -> httpx.Response:
            page = request.url.params.get("page", "1")
            requested_pages.append(page)
            if page == "2":
                return httpx.Response(200, json=[release_item(101)] if page_two_has_release else [])
            return httpx.Response(200, json=[release_item(identity) for identity in range(1, 101)])

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            releases, records, complete_marker = _github_release_inventory_records(
                client,
                "example/project",
                {"Accept": "application/vnd.github+json"},
            )
            page_two_has_release = True
            _more_releases, _more_records, partial_marker = _github_release_inventory_records(
                client,
                "example/project",
                {"Accept": "application/vnd.github+json"},
            )

        self.assertEqual(["1", "2", "1", "2"], requested_pages)
        self.assertEqual(100, len(releases))
        self.assertEqual(100, len(records))
        self.assertTrue(complete_marker.payload["inventory_complete"])
        self.assertEqual(100, complete_marker.payload["records_seen"])
        self.assertEqual([str(identity) for identity in range(1, 101)], complete_marker.payload["release_ids"])
        self.assertEqual("partial", partial_marker.payload["status"])
        self.assertFalse(partial_marker.payload["inventory_complete"])

    def test_testrail_project_discovery_preserves_api_route_and_never_returns_credentials(self) -> None:
        observed: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            observed.append(request)
            query = request.url.query.decode("utf-8")
            self.assertIn("/api/v2/get_projects", query)
            self.assertIn("is_completed=0", query)
            self.assertTrue(request.headers.get("authorization", "").startswith("Basic "))
            self.assertNotIn("test-only-api-key", str(request.url))
            return httpx.Response(200, json={
                "projects": [{"id": 7, "name": "Example Tests", "suite_mode": 1}],
                "_links": {"next": None},
            })

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("testrail", {
                "base_url": "https://example.testrail.io",
                "email": "connector@example.test",
                "api_key": "test-only-api-key",
            })

        self.assertEqual("example.testrail.io", verified.name)
        self.assertEqual("complete", verified.safe_settings["project_discovery_status"])
        self.assertEqual("testrail_project", verified.resources[0].resource_type)
        self.assertEqual("7", verified.resources[0].external_id)
        self.assertNotIn("test-only-api-key", str(verified))
        self.assertEqual(1, len(observed))
        client.close()

    def test_testrail_selected_project_sync_is_privacy_safe_and_not_generic_record_truncated(self) -> None:
        from app.integration_ingestion import MAX_RECORDS_PER_RESOURCE

        test_count = MAX_RECORDS_PER_RESOURCE + 5
        tests = [
            {
                "id": 7000 + index,
                "case_id": 5000 + index,
                "status_id": 1,
                "assignedto_id": 71,
                "title": f"TestRail case {index}",
                "updated_on": "2026-10-01T12:00:00Z",
                "custom_comment": "must not be persisted",
            }
            for index in range(test_count)
        ]

        def respond(request: httpx.Request) -> httpx.Response:
            query = request.url.query.decode("utf-8")
            if "/api/v2/get_statuses" in query:
                return httpx.Response(200, json={"statuses": [
                    {"id": 1, "name": "Passed", "is_final": True},
                    {"id": 2, "name": "Blocked", "is_final": True},
                    {"id": 3, "name": "Untested", "is_final": False},
                    {"id": 4, "name": "Retest", "is_final": False},
                    {"id": 5, "name": "Failed", "is_final": True},
                    {"id": 6, "name": "custom_status1", "is_final": False},
                ]})
            if "/api/v2/get_runs/7" in query:
                self.assertIn("include_plan_runs=1", query)
                if "is_completed=1" in query:
                    return httpx.Response(200, json={"runs": [{
                    "id": 9001,
                        "suite_id": 701,
                        "name": "private run name must not persist",
                        "description": "private description must not persist",
                        "refs": "SECRET-42",
                        "created_by": 72,
                        "is_completed": True,
                        "completed_on": "2026-10-01T12:05:00Z",
                        "passed_count": 2,
                        "blocked_count": 1,
                        "untested_count": 0,
                        "retest_count": 1,
                        "failed_count": 0,
                        "custom_status1_count": 1,
                    }], "_links": {"next": None}})
                return httpx.Response(200, json={"runs": [{"id": 55, "suite_id": 701, "is_completed": False, "is_archived": False}]})
            if "/api/v2/get_tests/55" in query:
                return httpx.Response(200, json={"tests": tests})
            if "/api/v2/get_tests/9001" in query:
                status_ids = [1, 1, 2, 4, 6]
                return httpx.Response(200, json={"tests": [
                    {
                        "id": 9100 + index,
                        "case_id": 8100 + index,
                        "status_id": status_id,
                        "title": f"Completed TestRail case {index}",
                    }
                    for index, status_id in enumerate(status_ids)
                ], "_links": {"next": None}})
            if "/api/v2/get_results_for_run/9001" in query:
                status_ids = [1, 1, 2, 4, 6]
                return httpx.Response(200, json={"results": [
                    {
                        "id": 9200 + index,
                        "test_id": 9100 + index,
                        "case_id": 8100 + index,
                        "status_id": status_id,
                        "created_on": 1790856300 + index,
                        "comment": "private result comment must not persist",
                        "defects": "PRIVATE-123",
                    }
                    for index, status_id in enumerate(status_ids)
                ], "_links": {"next": None}})
            if "/api/v2/get_users/7" in query:
                return httpx.Response(200, json={"users": [{"id": 71, "name": "Private QA Name", "email": "private@example.test"}]})
            self.fail(f"Unexpected TestRail request: {request.url}")

        connection = SimpleNamespace(provider="testrail")
        resource = SimpleNamespace(
            id="testrail-project-resource", resource_type="testrail_project", external_id="7",
            name="TestRail Project", url="https://example.testrail.io/index.php?/projects/7",
            metadata_json={"_engos_regression_suite_ids": ["701"]},
        )
        credentials = {
            "base_url": "https://example.testrail.io", "email": "connector@example.test",
            "api_key": "test-only-api-key",
        }
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            result = fetch_selected_records(connection, [resource], credentials)

        records = result[resource.id]
        cases = [record for record in records if record.object_type == "test_case"]
        marker = next(record for record in records if record.object_type == "testrail_test_case_sync")
        completed_runs = [record for record in records if record.object_type == "test_result"]
        run_marker = next(record for record in records if record.object_type == "testrail_test_run_sync")
        case_results = [record for record in records if record.object_type == "test_case_result"]
        case_result_marker = next(record for record in records if record.object_type == "testrail_test_case_result_sync")
        self.assertEqual(test_count, len(cases))
        self.assertTrue(marker.payload["test_case_inventory_complete"])
        self.assertEqual(test_count, len(marker.payload["test_case_ids"]))
        self.assertEqual("testrail", cases[0].payload["source"])
        self.assertRegex(cases[0].payload["assignee_provider_identity_hash"], r"^[0-9a-f]{64}$")
        self.assertEqual(1, len(completed_runs))
        self.assertTrue(run_marker.payload["test_run_inventory_complete"])
        self.assertEqual(["9001"], run_marker.payload["test_run_ids"])
        self.assertEqual(5, completed_runs[0].payload["tests"])
        self.assertEqual("701", completed_runs[0].payload["suite_id"])
        self.assertEqual(2, completed_runs[0].payload["passed"])
        self.assertEqual(0, completed_runs[0].payload["failed"])
        self.assertEqual({"passed": 2, "blocked": 1, "untested": 0, "retest": 1, "failed": 0, "custom_status1": 1}, completed_runs[0].payload["status_counts"])
        self.assertEqual(5, len(case_results))
        self.assertTrue(case_result_marker.payload["test_case_result_inventory_complete"])
        regression_runs = [record for record in records if record.object_type == "testrail_regression_run"]
        regression_marker = next(record for record in records if record.object_type == "testrail_regression_run_sync")
        self.assertEqual({"55", "9001"}, {record.external_id for record in regression_runs})
        active_regression_run = next(record for record in regression_runs if record.external_id == "55")
        self.assertEqual({"passed": test_count}, active_regression_run.payload["status_counts"])
        self.assertTrue(regression_marker.payload["inventory_complete"])
        self.assertTrue(regression_marker.payload["suite_identity_complete"])
        self.assertEqual(["701"], regression_marker.payload["suite_ids"])
        self.assertEqual(["passed", "passed", "blocked", "retest", "custom"], [item.payload["outcome"] for item in case_results])
        self.assertTrue(all(len(item.external_id) == 64 for item in case_results))
        persisted = json.dumps([
            {"external_id": record.external_id, "title": record.title, "external_url": record.external_url, "payload": record.payload}
            for record in records
        ])
        self.assertNotIn("private@example.test", persisted)
        self.assertNotIn("test-only-api-key", persisted)
        self.assertNotIn("must not be persisted", persisted)
        self.assertNotIn("SECRET-42", persisted)
        self.assertNotIn("created_by", persisted)
        self.assertNotIn("private result comment", persisted)
        self.assertNotIn("PRIVATE-123", persisted)
        client.close()

    def test_testrail_inventory_overflow_is_marked_incomplete(self) -> None:
        from app.integration_ingestion import MAX_TESTRAIL_ACTIVE_TESTS_PER_PROJECT, _testrail_records

        def respond(request: httpx.Request) -> httpx.Response:
            query = request.url.query.decode("utf-8")
            if "/api/v2/get_statuses" in query:
                return httpx.Response(200, json={"statuses": [{"id": 1, "name": "Untested", "is_final": False}]})
            if "/api/v2/get_runs/7" in query:
                if "is_completed=1" in query:
                    return httpx.Response(200, json={"runs": [], "_links": {"next": None}})
                return httpx.Response(200, json={"runs": [
                    {"id": 55, "is_completed": False}, {"id": 56, "is_completed": False},
                ]})
            if "/api/v2/get_tests/55" in query or "/api/v2/get_tests/56" in query:
                run_id = 55 if "/api/v2/get_tests/55" in query else 56
                return httpx.Response(200, json={"tests": [{
                    "id": run_id * 100, "case_id": run_id, "status_id": 1,
                    "assignedto_id": None, "title": f"Case {run_id}",
                }], "_links": {"next": None}})
            if "/api/v2/get_users/7" in query:
                return httpx.Response(200, json={"users": []})
            self.fail(f"Unexpected TestRail request: {request.url}")

        resource = SimpleNamespace(
            external_id="7", name="TestRail Project", url="https://example.testrail.io/index.php?/projects/7",
        )
        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.MAX_TESTRAIL_ACTIVE_TESTS_PER_PROJECT", 1),
        ):
            records = _testrail_records(client, resource, {
                "base_url": "https://example.testrail.io", "email": "connector@example.test", "api_key": "test-only-api-key",
            })

        marker = next(record for record in records if record.object_type == "testrail_test_case_sync")
        self.assertEqual(MAX_TESTRAIL_ACTIVE_TESTS_PER_PROJECT, 5000)
        self.assertFalse(marker.payload["test_case_inventory_complete"])
        self.assertEqual("partial", marker.payload["status"])
        self.assertEqual(1, marker.payload["test_cases_seen"])

    def test_gitlab_defect_labels_require_an_explicit_case_insensitive_exact_mapping(self) -> None:
        metadata = {"_engos_defect_label_aliases": ["security:bug"]}

        self.assertTrue(is_defect_work_item("issue", metadata, ["Security:Bug"]))
        self.assertFalse(is_defect_work_item("issue", metadata, ["security bug"]))
        self.assertFalse(is_defect_work_item("issue", {}, ["bug"]))
        self.assertNotEqual(calculate_defect_type_fingerprint(metadata), calculate_defect_type_fingerprint({}))

    def test_provider_work_item_links_are_normalized_and_missing_link_fields_fail_closed(self) -> None:
        jira_ids, jira_complete = _jira_linked_work_item_ids([
            {"inwardIssue": {"key": "ENG-12"}, "type": {"name": "Relates"}},
            {"outwardIssue": {"key": "ENG-13"}, "type": {"name": "Relates"}},
        ])
        self.assertEqual(["ENG-12", "ENG-13"], jira_ids)
        self.assertTrue(jira_complete)
        self.assertEqual(([], False), _jira_linked_work_item_ids(None))

        ado_ids, ado_complete = _ado_linked_work_item_ids([
            {"rel": "System.LinkTypes.Related", "url": "https://dev.azure.com/example/project/_apis/wit/workitems/42?api-version=7.1"},
            {"rel": "Hyperlink", "url": "https://example.test/runbook"},
        ])
        self.assertEqual(["42"], ado_ids)
        self.assertTrue(ado_complete)
        self.assertEqual(([], False), _ado_linked_work_item_ids(None))
        self.assertEqual(([], False), _ado_linked_work_item_ids([{"rel": "System.LinkTypes.Related", "url": "not-an-ado-work-item"}]))

    def test_github_dependency_graph_uses_async_sbom_and_never_forwards_token_to_download(self) -> None:
        from app.integration_ingestion import _github_dependency_graph_record

        report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"
        download_url = "https://dgpproduction.blob.core.windows.net/engos/report.spdx?signature=temporary-secret"
        sbom = {
            "spdxVersion": "SPDX-2.3",
            "SPDXID": "SPDXRef-DOCUMENT",
            "name": "example/engos",
            "creationInfo": {"created": "2026-09-30T12:00:00Z", "creators": ["Tool: GitHub.com-Dependency-Graph"]},
            "packages": [
                {"SPDXID": "SPDXRef-App", "name": "engos-app", "versionInfo": "1.0.0", "externalRefs": [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl", "referenceLocator": "pkg:npm/engos-app@1.0.0"}]},
                {"SPDXID": "SPDXRef-Runtime", "name": "runtime", "versionInfo": "2.0.0", "externalRefs": [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl", "referenceLocator": "pkg:npm/runtime@2.0.0"}]},
            ],
            "relationships": [{"relationshipType": "DEPENDS_ON", "spdxElementId": "SPDXRef-App", "relatedSpdxElement": "SPDXRef-Runtime"}],
        }
        observed: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            observed.append(request)
            if request.url.path.endswith("/dependency-graph/sbom/generate-report"):
                self.assertEqual("/repos/example/engos/dependency-graph/sbom/generate-report", request.url.path)
                self.assertEqual("GET", request.method)
                self.assertEqual("Bearer test-only-token", request.headers.get("authorization"))
                return httpx.Response(201, json={"sbom_url": f"https://api.github.com/repos/example/engos/dependency-graph/sbom/fetch-report/{report_id}"})
            if request.url.host == "api.github.com":
                self.assertEqual(f"/repos/example/engos/dependency-graph/sbom/fetch-report/{report_id}", request.url.path)
                self.assertEqual("Bearer test-only-token", request.headers.get("authorization"))
                return httpx.Response(302, headers={"Location": download_url})
            self.assertEqual("dgpproduction.blob.core.windows.net", request.url.host)
            self.assertNotIn("authorization", request.headers)
            return httpx.Response(200, json=sbom)

        headers = {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"}
        with httpx.Client(transport=httpx.MockTransport(respond), headers={"Authorization": "Bearer test-only-token"}, follow_redirects=False) as client:
            record = _github_dependency_graph_record(client, "example/engos", headers)

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual("github_dependency_graph", record.object_type)
        self.assertEqual("completed", record.payload["status"])
        graph = record.payload["dependency_graph"]
        self.assertEqual(2, graph["node_count"])
        self.assertEqual(1, graph["edge_count"])
        persisted_record = json.dumps(record.payload) + (record.external_url or "") + record.title
        self.assertNotIn("SPDXRef-App", persisted_record)
        self.assertNotIn("test-only-token", persisted_record)
        self.assertNotIn("temporary-secret", persisted_record)
        self.assertEqual(3, len(observed))

    def test_dependabot_cursor_pagination_and_invalid_links_fail_closed(self) -> None:
        from app.integration_ingestion import _github_dependabot_records

        def alert(number, state="open"):
            return {"number": number, "state": state, "security_vulnerability": {
                "package": {"name": "example", "ecosystem": "npm"}, "severity": "high",
            }}

        calls = []
        def respond(request):
            calls.append(request)
            self.assertNotIn("page", request.url.params)
            self.assertEqual("open,fixed,dismissed,auto_dismissed", request.url.params["state"])
            if request.url.params.get("after") is None:
                return httpx.Response(200, json=[alert(1)], headers={"Link": '<https://api.github.com/repos/example/engos/dependabot/alerts?after=cursor-1>; rel="next"'})
            self.assertEqual("cursor-1", request.url.params["after"])
            return httpx.Response(200, json=[alert(2, "auto_dismissed")])
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _github_dependabot_records(client, "example/engos", {})
        self.assertEqual(2, len(calls))
        self.assertTrue(records[-1].payload["alert_inventory_complete"])
        self.assertEqual(["dependabot:1", "dependabot:2"], records[-1].payload["alert_ids"])
        for next_url in ("https://evil.example/alerts?after=abc", "https://api.github.com/repos/example/engos/dependabot/alerts?page=2"):
            observed = []
            def invalid(request):
                observed.append(request)
                return httpx.Response(200, json=[alert(1)], headers={"Link": f'<{next_url}>; rel="next"'})
            with httpx.Client(transport=httpx.MockTransport(invalid)) as client:
                incomplete = _github_dependabot_records(client, "example/engos", {})
            self.assertEqual(1, len(observed))
            self.assertFalse(incomplete[-1].payload["alert_inventory_complete"])
            self.assertEqual("partial", incomplete[-1].payload["status"])

    def test_github_dependency_graph_persists_pending_job_for_next_sync(self) -> None:
        from app.integration_ingestion import _github_dependency_graph_record

        report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"
        observed: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            observed.append(request.method)
            self.assertEqual(f"/repos/example/engos/dependency-graph/sbom/fetch-report/{report_id}", request.url.path)
            return httpx.Response(202)

        with patch("app.integration_ingestion.time.sleep") as sleep, httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=False) as client:
            record = _github_dependency_graph_record(
                client,
                "example/engos",
                {"Authorization": "Bearer test-only-token"},
                pending_report_id=report_id,
            )

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(["GET"] * 5, observed)
        self.assertEqual(4, sleep.call_count)
        self.assertEqual("pending", record.payload["status"])
        self.assertEqual(report_id, record.payload["report_id"])

    def test_github_dependency_graph_finishes_pending_report_without_manual_sync(self) -> None:
        from app.integration_ingestion import _github_dependency_graph_record

        report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"
        calls = []
        def respond(request):
            calls.append(request.url.path)
            self.assertTrue(request.url.path.endswith(report_id))
            if len(calls) < 3:
                return httpx.Response(202)
            return httpx.Response(200, json={
                "spdxVersion": "SPDX-2.3", "SPDXID": "SPDXRef-DOCUMENT", "name": "test",
                "packages": [{"SPDXID": "SPDXRef-Package", "name": "example", "versionInfo": "1",
                    "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:npm/example@1"}]}],
            })
        with patch("app.integration_ingestion.time.sleep") as sleep, httpx.Client(transport=httpx.MockTransport(respond)) as client:
            record = _github_dependency_graph_record(client, "example/engos", {}, pending_report_id=report_id)
        self.assertEqual("completed", record.payload["status"])
        self.assertEqual(1, record.payload["component_count"])
        self.assertEqual(3, len(calls))
        self.assertEqual(2, sleep.call_count)

    def test_github_dependency_graph_retry_is_bounded_on_network_failure(self) -> None:
        from app.integration_ingestion import _github_dependency_graph_record

        requests = []
        def respond(request):
            requests.append(request)
            raise httpx.ConnectError("test-only failure", request=request)
        with patch("app.integration_ingestion.time.sleep") as sleep, httpx.Client(transport=httpx.MockTransport(respond)) as client:
            record = _github_dependency_graph_record(client, "example/engos", {},
                pending_report_id="4bab1a7e-da63-4828-9488-44e0e01a7c1b")
        self.assertEqual("pending", record.payload["status"])
        self.assertEqual(5, len(requests))
        self.assertEqual(4, sleep.call_count)

    def test_github_dependency_graph_rejects_non_provider_download_redirects(self) -> None:
        from app.integration_ingestion import _github_dependency_graph_record

        report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"
        observed: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            observed.append(request)
            if request.url.path.endswith("/dependency-graph/sbom/generate-report"):
                return httpx.Response(201, json={"sbom_url": f"https://api.github.com/repos/example/engos/dependency-graph/sbom/fetch-report/{report_id}"})
            if request.url.host == "api.github.com":
                return httpx.Response(302, headers={"Location": "http://127.0.0.1:8000/private"})
            self.fail("EngOS must reject an unsafe report download redirect without requesting it.")

        with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=False) as client:
            record = _github_dependency_graph_record(client, "example/engos", {"Authorization": "Bearer test-only-token"})

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual("unavailable", record.payload["status"])
        self.assertEqual(2, len(observed))
        self.assertNotIn("127.0.0.1", json.dumps(record.payload))

    def test_argocd_sync_persists_only_explicit_destination_identity(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("/api/v1/applications/engos-api", request.url.path)
            return httpx.Response(200, json={
                "metadata": {"name": "engos-api"},
                "spec": {"destination": {
                    "name": "prod-cluster",
                    "server": "https://cluster.internal.example/path?token=must-not-persist",
                    "namespace": "payments",
                }},
                "status": {
                    "sync": {"status": "Synced", "revision": "abc123"},
                    "health": {"status": "Healthy"},
                    "history": [
                        {
                            "id": 7,
                            "revision": "older-revision",
                            "deployStartedAt": "2026-09-29T09:00:00Z",
                            "deployedAt": "2026-09-29T09:02:00Z",
                            "initiatedBy": {"username": "private-operator"},
                            "source": {"repoURL": "https://private.example/secret-repo"},
                        },
                        {
                            "id": 8,
                            "revision": "abc123",
                            "deployStartedAt": "2026-09-30T08:28:00Z",
                            "deployedAt": "2026-09-30T08:30:00Z",
                            "initiatedBy": {"username": "another-private-operator"},
                        },
                    ],
                },
            })

        resource = SimpleNamespace(external_id="engos-api")
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _argocd_records(client, resource, {
                "base_url": "http://localhost:8001",
                "auth_token": "test-only-token",
            })

        self.assertEqual(4, len(records))
        deployment = next(record for record in records if record.object_type == "deployment")
        self.assertEqual("deployment", deployment.object_type)
        self.assertEqual("prod-cluster", deployment.payload["destination_cluster"])
        self.assertEqual("payments", deployment.payload["destination_namespace"])
        self.assertEqual("Synced", deployment.payload["sync_status"])
        self.assertNotIn("cluster.internal.example", json.dumps(deployment.payload))
        self.assertNotIn("must-not-persist", json.dumps(deployment.payload))
        self.assertNotIn("test-only-token", json.dumps(deployment.payload))

        history = [record for record in records if record.object_type == "argocd_deployment_event"]
        self.assertEqual(2, len(history))
        self.assertEqual({"older-revision", "abc123"}, {record.payload["revision"] for record in history})
        self.assertTrue(all(record.payload["source"] == "argocd" for record in history))
        self.assertTrue(all(record.source_created_at and record.source_updated_at for record in history))
        serialized_records = json.dumps([record.payload for record in records])
        self.assertNotIn("private-operator", serialized_records)
        self.assertNotIn("private.example", serialized_records)
        history_sync = next(record for record in records if record.object_type == "argocd_deployment_history_sync")
        self.assertTrue(history_sync.payload["inventory_complete"])
        self.assertEqual(2, history_sync.payload["history_entries_seen"])
        self.assertEqual(2, len(history_sync.payload["event_ids"]))

    def test_argocd_missing_history_is_not_recorded_as_a_measured_zero(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={
                "spec": {"destination": {"name": "cluster", "namespace": "default"}},
                "status": {"sync": {"status": "Synced"}, "health": {"status": "Healthy"}},
            })

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _argocd_records(
                client,
                SimpleNamespace(external_id="engos-api"),
                {"base_url": "http://localhost:8001", "auth_token": "test-only-token"},
            )

        marker = next(record for record in records if record.object_type == "argocd_deployment_history_sync")
        self.assertFalse(marker.payload["inventory_complete"])
        self.assertEqual([], marker.payload["event_ids"])

    def test_circleci_pipeline_sync_keeps_only_the_trigger_type(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            self.assertTrue(request.url.path.endswith("/project/gh/example/engos/pipeline"))
            return httpx.Response(200, json={"items": [{
                "id": "pipeline-1", "number": 42, "state": "created", "created_at": "2026-09-29T09:00:00Z",
                "trigger": {
                    "type": "schedule", "received_at": "2026-09-29T09:00:00Z",
                    "actor": {"id": "private-user-1", "name": "Private CircleCI User"},
                },
            }]})

        resource = SimpleNamespace(external_id="gh/example/engos", name="engos")
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _circleci_records(client, resource, {"personal_access_token": "test-only-token"})

        pipeline = records[0]
        self.assertEqual("schedule", pipeline.payload["event"])
        self.assertNotIn("trigger", pipeline.payload)
        self.assertNotIn("Private CircleCI User", json.dumps(pipeline.payload))
        self.assertNotIn("private-user-1", json.dumps(pipeline.payload))

    def test_gitlab_deployment_environment_inventory_paginates_and_discards_private_metadata(self) -> None:
        from app.integration_ingestion import _gitlab_deployment_environment_records

        requested_pages: list[str] = []
        secret = "gitlab-test-token"

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("GET", request.method)
            self.assertEqual(secret, request.headers.get("PRIVATE-TOKEN"))
            requested_pages.append(request.url.params.get("page", ""))
            item = {
                "id": 701 if request.url.params.get("page") == "1" else 702,
                "name": "Staging" if request.url.params.get("page") == "1" else "Production",
                "state": "available",
                "tier": "production",
                "external_url": "https://private.example.test/deployment",
                "description": "private environment description",
                "logs_api_path": "/private/logs",
                "kubernetes_namespace": "private-namespace",
                "flux_resource_path": "private-flux-path",
            }
            page = request.url.params.get("page")
            headers = {"X-Total-Pages": "2", "X-Next-Page": "2" if page == "1" else ""}
            return httpx.Response(200, json=[item], headers=headers)

        resource_url = "https://gitlab.com/api/v4/projects/123"
        with patch("app.integration_ingestion.GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PAGE", 1):
            with httpx.Client(transport=httpx.MockTransport(respond)) as client:
                records, marker = _gitlab_deployment_environment_records(
                    client, resource_url, "123", {"PRIVATE-TOKEN": secret}
                )

        self.assertEqual(["1", "2"], requested_pages)
        self.assertEqual(["123#701", "123#702"], [record.external_id for record in records])
        self.assertTrue(marker.payload["environment_inventory_complete"])
        self.assertEqual("completed", marker.payload["status"])
        self.assertEqual(["Staging", "Production"], [record.title for record in records])
        self.assertTrue(all(record.external_url is None for record in records))
        persisted = json.dumps([record.payload for record in records] + [marker.payload])
        for private_value in (
            "private.example.test", "private environment description", "/private/logs",
            "private-namespace", "private-flux-path", secret,
        ):
            self.assertNotIn(private_value, persisted)
        self.assertEqual(
            {"source", "project_id", "environment_name"},
            set(records[0].payload),
        )

    def test_gitlab_deployment_inventory_paginates_with_explicit_outcomes_and_minimal_fields(self) -> None:
        from app.integration_ingestion import _gitlab_deployment_records

        requested_pages: list[str] = []
        secret = "gitlab-deployment-test-token"

        def deployment(identity: int, status: str, env: str) -> dict[str, object]:
            return {
                "id": identity,
                "status": "created",
                "ref": "main",
                "sha": f"sha-{identity}",
                "created_at": "2026-09-29T09:00:00Z",
                "updated_at": "2026-09-29T09:05:00Z",
                "user": {"id": 900, "username": "private-operator"},
                "environment": {"id": 12, "name": env, "external_url": "https://private.example.test"},
                "deployable": {
                    "id": identity + 1000,
                    "name": "rollback-production",
                    "status": status,
                    "started_at": "2026-09-29T09:01:00Z",
                    "finished_at": "2026-09-29T09:04:00Z",
                    "commit": {"message": "private commit message", "author_email": "private@example.test"},
                },
            }

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("/api/v4/projects/123/deployments", request.url.path)
            self.assertEqual(secret, request.headers.get("PRIVATE-TOKEN"))
            self.assertEqual("id", request.url.params.get("order_by"))
            self.assertEqual("desc", request.url.params.get("sort"))
            page = request.url.params.get("page", "")
            requested_pages.append(page)
            headers = {"X-Total-Pages": "2", "X-Next-Page": "2" if page == "1" else ""}
            if page == "1":
                return httpx.Response(200, json=[deployment(701, "success", "Staging")], headers=headers)
            return httpx.Response(200, json=[deployment(702, "failed", "Production")], headers=headers)

        with patch("app.integration_ingestion.GITLAB_DEPLOYMENTS_PER_PAGE", 1), patch(
            "app.integration_ingestion.MAX_GITLAB_DEPLOYMENTS_PER_PROJECT", 2
        ):
            with httpx.Client(transport=httpx.MockTransport(respond)) as client:
                records, marker = _gitlab_deployment_records(
                    client, "https://gitlab.com/api/v4/projects/123", "123", {"PRIVATE-TOKEN": secret}
                )

        self.assertEqual(["1", "2"], requested_pages)
        self.assertEqual(["123#701", "123#702"], [record.external_id for record in records])
        self.assertTrue(marker.payload["deployment_inventory_complete"])
        self.assertEqual("completed", marker.payload["status"])
        self.assertEqual(["success", "failed"], [record.payload["status"] for record in records])
        self.assertEqual(["Staging", "Production"], [record.payload["environment_name"] for record in records])
        self.assertEqual(["rollback-production", "rollback-production"], [record.payload["operation_name"] for record in records])
        self.assertEqual(["job", "job"], [record.payload["operation_kind"] for record in records])
        self.assertTrue(marker.payload["rollback_operation_metadata_complete"])
        self.assertEqual("2026-09-29T09:04:00+00:00", records[0].payload["deployed_at"])
        self.assertEqual("2026-09-29T09:01:00+00:00", records[0].payload["started_at"])
        self.assertEqual("2026-09-29T09:04:00+00:00", records[0].payload["finished_at"])
        persisted = json.dumps([record.payload for record in records] + [marker.payload])
        for private_value in ("private-operator", "private.example.test", "private commit message", "private@example.test", secret):
            self.assertNotIn(private_value, persisted)

    def test_gitlab_deployment_inventory_marks_empty_denied_and_overflow_states(self) -> None:
        from app.integration_ingestion import _gitlab_deployment_records

        with httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=[], headers={"X-Next-Page": ""})
        )) as client:
            empty_records, empty_marker = _gitlab_deployment_records(
                client, "https://gitlab.com/api/v4/projects/123", "123", {"PRIVATE-TOKEN": "test-only-token"}
            )
        self.assertEqual([], empty_records)
        self.assertTrue(empty_marker.payload["deployment_inventory_complete"])

        with httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(403, json={"message": "insufficient_scope"})
        )) as client:
            denied_records, denied_marker = _gitlab_deployment_records(
                client, "https://gitlab.com/api/v4/projects/123", "123", {"PRIVATE-TOKEN": "test-only-token"}
            )
        self.assertEqual([], denied_records)
        self.assertEqual("unavailable", denied_marker.payload["status"])
        self.assertFalse(denied_marker.payload["deployment_inventory_complete"])

        with patch("app.integration_ingestion.GITLAB_DEPLOYMENTS_PER_PAGE", 1), patch(
            "app.integration_ingestion.MAX_GITLAB_DEPLOYMENTS_PER_PROJECT", 1
        ):
            with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
                200,
                json=[{
                    "id": 701, "status": "success", "created_at": "2026-09-29T09:00:00Z",
                    "updated_at": "2026-09-29T09:04:00Z", "deployable": {"status": "success"},
                }],
                headers={"X-Total-Pages": "2", "X-Next-Page": "2"},
            ))) as client:
                overflow_records, overflow_marker = _gitlab_deployment_records(
                    client, "https://gitlab.com/api/v4/projects/123", "123", {"PRIVATE-TOKEN": "test-only-token"}
                )
        self.assertEqual(1, len(overflow_records))
        self.assertFalse(overflow_marker.payload["deployment_inventory_complete"])
        self.assertTrue(overflow_marker.payload["has_more"])

    def test_gitlab_environment_inventory_marks_empty_complete_and_permission_failure_unavailable(self) -> None:
        from app.integration_ingestion import _gitlab_deployment_environment_records

        def empty_response(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[], headers={"X-Next-Page": ""})

        with httpx.Client(transport=httpx.MockTransport(empty_response)) as client:
            empty_records, empty_marker = _gitlab_deployment_environment_records(
                client, "https://gitlab.com/api/v4/projects/123", "123", {"PRIVATE-TOKEN": "test-only-token"}
            )
        self.assertEqual([], empty_records)
        self.assertTrue(empty_marker.payload["environment_inventory_complete"])
        self.assertEqual([], empty_marker.payload["environment_ids"])
        self.assertEqual(1, empty_marker.payload["pages_fetched"])

        def denied_response(request: httpx.Request) -> httpx.Response:
            return httpx.Response(403, json={"message": "insufficient_scope"})

        with httpx.Client(transport=httpx.MockTransport(denied_response)) as client:
            denied_records, denied_marker = _gitlab_deployment_environment_records(
                client, "https://gitlab.com/api/v4/projects/123", "123", {"PRIVATE-TOKEN": "test-only-token"}
            )
        self.assertEqual([], denied_records)
        self.assertEqual("unavailable", denied_marker.payload["status"])
        self.assertFalse(denied_marker.payload["environment_inventory_complete"])
        self.assertIn("read access", denied_marker.payload["availability_reason"])

    def test_gitlab_pipeline_sync_normalizes_provider_start_and_finish_duration(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/milestones"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/issues"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/merge_requests"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/pulls"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/pipelines"):
                if request.url.params.get("source") == "parent_pipeline":
                    return httpx.Response(200, json=[], headers={"X-Total-Pages": "1", "X-Next-Page": ""})
                return httpx.Response(200, json=[{
                    "id": 501, "status": "success", "source": "schedule", "ref": "main", "sha": "abc123",
                    "started_at": "2026-09-29T09:00:00Z", "finished_at": "2026-09-29T09:05:00Z",
                    "created_at": "2026-09-29T08:59:00Z", "updated_at": "2026-09-29T09:05:00Z",
                    "web_url": "https://gitlab.com/example/engos/-/pipelines/501",
                }], headers={"X-Total-Pages": "1", "X-Next-Page": ""})
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        pipeline = next(record for record in records if record.object_type == "pipeline_run")
        pipeline_marker = next(record for record in records if record.object_type == "gitlab_pipeline_sync")
        environment_marker = next(record for record in records if record.object_type == "gitlab_deployment_environment_sync")
        deployment_marker = next(record for record in records if record.object_type == "gitlab_deployment_sync")
        self.assertEqual(300, pipeline.payload["duration_seconds"])
        self.assertEqual("completed", pipeline_marker.payload["status"])
        self.assertTrue(pipeline_marker.payload["pipeline_inventory_complete"])
        self.assertEqual(["501"], pipeline_marker.payload["pipeline_ids"])
        self.assertEqual(1, pipeline_marker.payload["pipelines_seen"])
        self.assertEqual(["project", "parent_pipeline"], pipeline_marker.payload["pipeline_sources_included"])
        self.assertTrue(environment_marker.payload["environment_inventory_complete"])
        self.assertEqual([], environment_marker.payload["environment_ids"])
        self.assertTrue(deployment_marker.payload["deployment_inventory_complete"])
        self.assertEqual([], deployment_marker.payload["deployment_ids"])
        self.assertNotIn("test-only-token", json.dumps(pipeline.payload))

    def test_gitlab_pipeline_inventory_paginates_and_fails_closed_at_limit(self) -> None:
        requested_pages: list[tuple[str, str]] = []

        def pipeline(identity: int) -> dict[str, object]:
            return {
                "id": identity, "status": "success", "source": "push", "ref": "main", "sha": f"sha-{identity}",
                "created_at": "2026-10-01T09:00:00Z", "updated_at": "2026-10-01T09:01:00Z",
                "web_url": f"https://gitlab.com/example/engos/-/pipelines/{identity}",
            }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith(("/issues", "/milestones", "/merge_requests", "/environments", "/deployments")):
                return httpx.Response(200, json=[])
            if not request.url.path.endswith("/pipelines"):
                self.fail(f"Unexpected GitLab request: {request.url}")
            page = request.url.params.get("page", "")
            source = request.url.params.get("source") or "project"
            requested_pages.append((source, page))
            if source == "parent_pipeline":
                return httpx.Response(200, json=[pipeline(603)], headers={"X-Total-Pages": "1", "X-Next-Page": ""})
            if page == "1":
                return httpx.Response(200, json=[pipeline(601)], headers={"X-Total-Pages": "2", "X-Next-Page": "2"})
            return httpx.Response(200, json=[pipeline(602)], headers={"X-Total-Pages": "2", "X-Next-Page": ""})

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with patch("app.integration_ingestion.GITLAB_PIPELINES_PER_PAGE", 1), patch(
            "app.integration_ingestion.MAX_GITLAB_PIPELINES_PER_PROJECT", 4
        ):
            with httpx.Client(transport=httpx.MockTransport(respond)) as client:
                records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        marker = next(record for record in records if record.object_type == "gitlab_pipeline_sync")
        self.assertEqual([("project", "1"), ("project", "2"), ("parent_pipeline", "1")], requested_pages)
        self.assertTrue(marker.payload["pipeline_inventory_complete"])
        self.assertEqual(["601", "602", "603"], marker.payload["pipeline_ids"])
        self.assertEqual(3, marker.payload["pipelines_seen"])

        requested_pages.clear()

        def capped_respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith(("/issues", "/milestones", "/merge_requests", "/environments", "/deployments")):
                return httpx.Response(200, json=[])
            if not request.url.path.endswith("/pipelines"):
                self.fail(f"Unexpected GitLab request: {request.url}")
            page = request.url.params.get("page", "")
            requested_pages.append((request.url.params.get("source") or "project", page))
            if request.url.params.get("source") == "parent_pipeline":
                return httpx.Response(200, json=[pipeline(603)], headers={"X-Total-Pages": "1", "X-Next-Page": ""})
            if page == "1":
                return httpx.Response(200, json=[pipeline(601)], headers={"X-Total-Pages": "2", "X-Next-Page": "2"})
            return httpx.Response(200, json=[pipeline(602)], headers={"X-Total-Pages": "2", "X-Next-Page": ""})

        with patch("app.integration_ingestion.GITLAB_PIPELINES_PER_PAGE", 1), patch(
            "app.integration_ingestion.MAX_GITLAB_PIPELINES_PER_PROJECT", 2
        ):
            with httpx.Client(transport=httpx.MockTransport(capped_respond)) as client:
                capped_records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        capped_marker = next(record for record in capped_records if record.object_type == "gitlab_pipeline_sync")
        self.assertEqual([("project", "1")], requested_pages)
        self.assertFalse(capped_marker.payload["pipeline_inventory_complete"])
        self.assertEqual("partial", capped_marker.payload["status"])

    def test_gitlab_issues_paginate_with_privacy_safe_multi_assignee_identities(self) -> None:
        requested_pages: list[str] = []

        def issue(identity: int, assignees: list[dict[str, object]]) -> dict[str, object]:
            return {
                "id": identity,
                "iid": identity - 9000,
                "project_id": 123 if identity == 9001 else 124,
                "title": f"GitLab issue {identity}",
                "state": "opened",
                "assignees": assignees,
                "author": {"username": "private-author"},
                "labels": ["backend"],
                "description": "Private issue detail",
                "web_url": f"https://gitlab.com/example/engos/-/issues/{identity - 9000}",
                "created_at": "2026-09-29T10:00:00Z",
                "updated_at": "2026-09-30T10:00:00Z",
                "start_date": "2026-09-29",
                "due_date": "2026-10-15",
            }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/milestones"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/issues"):
                page = request.url.params.get("page", "")
                requested_pages.append(page)
                if page == "1":
                    return httpx.Response(200, json=[issue(9001, [
                        {"id": 2701, "name": "Private GitLab Person A", "username": "private-user-a"},
                        {"id": 2702, "name": "Private GitLab Person B", "username": "private-user-b"},
                    ])], headers={"X-Total-Pages": "2", "X-Next-Page": "2"})
                return httpx.Response(200, json=[issue(9002, [{"id": 2701, "name": "Private GitLab Person A"}])], headers={"X-Total-Pages": "2", "X-Next-Page": ""})
            if request.url.path.endswith("/merge_requests"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        issues = [record for record in records if record.object_type == "work_item"]
        inventory = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual(["1", "2"], requested_pages)
        self.assertEqual(["9001", "9002"], inventory.payload["work_item_ids"])
        self.assertTrue(inventory.payload["work_item_inventory_complete"])
        self.assertEqual("completed", inventory.payload["status"])
        self.assertEqual(2, inventory.payload["pages_fetched"])
        self.assertEqual([hashlib.sha256(b"gitlab-user:2701").hexdigest(), hashlib.sha256(b"gitlab-user:2702").hexdigest()], issues[0].payload["assignee_provider_identity_hashes"])
        self.assertEqual(["Private GitLab Person A", "Private GitLab Person B"], issues[0].payload["assignee_names"])
        self.assertEqual("2026-09-29", issues[0].payload["start_date"])
        self.assertEqual("2026-10-15", issues[0].payload["due_date"])
        self.assertEqual(('1', '123'), (issues[0].payload['issue_iid'], issues[0].payload['issue_project_id']))
        self.assertNotIn('issue_iid', issues[1].payload)
        persisted = json.dumps([record.payload for record in records])
        for private_value in ("2701", "2702", "private-user-a", "private-user-b", "test-only-token"):
            self.assertNotIn(private_value, persisted)

    def test_gitlab_issue_assignment_identity_gaps_are_explicit(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/milestones"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/issues"):
                return httpx.Response(200, json=[{
                    "id": 9003, "title": "Issue with incomplete assignee data", "state": "opened",
                    "assignees": [{"name": "Unknown identity"}],
                }], headers={"X-Total-Pages": "1"})
            if request.url.path.endswith("/merge_requests"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        issue = next(record for record in records if record.object_type == "work_item")
        marker = next(record for record in records if record.object_type == "work_item_sync")
        self.assertTrue(marker.payload["work_item_inventory_complete"])
        self.assertTrue(issue.payload["assignee_identity_unavailable"])
        self.assertEqual([None], issue.payload["assignee_provider_identity_hashes"])
        self.assertNotIn("Unknown identity", json.dumps(issue.payload))

    def test_gitlab_project_milestones_paginate_and_record_explicit_schedule_dates(self) -> None:
        requested_pages: list[str] = []

        def milestone(identity: int, iid: int, due_date: str) -> dict[str, object]:
            return {
                "id": identity,
                "iid": iid,
                "title": f"Release milestone {iid}",
                "state": "active",
                "start_date": "2026-10-01",
                "due_date": due_date,
                "description": "This private description must not be persisted.",
                "web_url": f"https://gitlab.com/example/engos/-/milestones/{iid}",
                "created_at": "2026-09-29T10:00:00Z",
                "updated_at": "2026-09-30T10:00:00Z",
            }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/issues"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/milestones"):
                page = request.url.params.get("page", "")
                requested_pages.append(page)
                if page == "1":
                    return httpx.Response(
                        200, json=[milestone(3101, 1, "2026-10-31")],
                        headers={"X-Total-Pages": "2", "X-Next-Page": "2"},
                    )
                return httpx.Response(
                    200, json=[milestone(3102, 2, "2026-11-30")],
                    headers={"X-Total-Pages": "2", "X-Next-Page": ""},
                )
            if request.url.path.endswith("/merge_requests"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        milestones = [record for record in records if record.object_type == "milestone"]
        inventory = next(record for record in records if record.object_type == "gitlab_milestone_sync")
        self.assertEqual(["1", "2"], requested_pages)
        self.assertEqual(["3101", "3102"], inventory.payload["milestone_ids"])
        self.assertTrue(inventory.payload["milestone_inventory_complete"])
        self.assertEqual("2026-10-01", milestones[0].payload["start_date"])
        self.assertEqual("2026-10-31", milestones[0].payload["due_date"])
        self.assertEqual("active", milestones[0].payload["state"])
        persisted = json.dumps([record.payload for record in records])
        self.assertNotIn("private description", persisted)
        self.assertNotIn("test-only-token", persisted)

    def test_gitlab_milestone_read_failure_preserves_issue_inventory(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/issues"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/milestones"):
                return httpx.Response(403, json={"message": "insufficient_scope"})
            if request.url.path.endswith("/merge_requests"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        issue_inventory = next(record for record in records if record.object_type == "work_item_sync")
        milestone_inventory = next(record for record in records if record.object_type == "gitlab_milestone_sync")
        self.assertTrue(issue_inventory.payload["work_item_inventory_complete"])
        self.assertEqual("unavailable", milestone_inventory.payload["status"])
        self.assertFalse(milestone_inventory.payload["milestone_inventory_complete"])
        self.assertIn("read access", milestone_inventory.payload["availability_reason"])

    def test_gitlab_milestone_invalid_dates_make_inventory_incomplete(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/issues"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/milestones"):
                return httpx.Response(200, json=[{
                    "id": 3103, "iid": 3, "title": "Invalid date milestone", "state": "active",
                    "start_date": "2026-10-01", "due_date": "2026-02-31",
                }], headers={"X-Total-Pages": "1"})
            if request.url.path.endswith("/merge_requests"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        inventory = next(record for record in records if record.object_type == "gitlab_milestone_sync")
        self.assertEqual("incomplete", inventory.payload["status"])
        self.assertFalse(inventory.payload["milestone_inventory_complete"])
        self.assertEqual([], inventory.payload["milestone_ids"])
        self.assertFalse(any(record.object_type == "milestone" for record in records))

    def test_gitlab_merge_request_inventory_paginates_and_keeps_bounded_approval_counts(self) -> None:
        approval_requests: list[str] = []

        def merge_request(identity: int, iid: int, updated_at: str) -> dict[str, object]:
            return {
                "id": identity,
                "iid": iid,
                "title": f"Review change {iid}",
                "state": "opened",
                "draft": False,
                "author": {"id": 9000 + iid, "name": "Private GitLab author"},
                "web_url": f"https://gitlab.com/example/engos/-/merge_requests/{iid}",
                "created_at": updated_at,
                "updated_at": updated_at,
                "merged_at": None,
            }

        first_page = [
            merge_request(10000 + iid, iid, f"2026-09-{30 - (iid % 20):02d}T10:00:00Z")
            for iid in range(100, 0, -1)
        ]

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/milestones"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/merge_requests"):
                if request.url.params.get("page") == "1":
                    return httpx.Response(
                        200,
                        json=first_page,
                        headers={
                            "Link": '<https://gitlab.com/api/v4/projects/123/merge_requests?page=2>; rel="next"',
                            "X-Next-Page": "2",
                        },
                    )
                self.assertEqual("2", request.url.params.get("page"))
                return httpx.Response(200, json=[merge_request(10101, 101, "2026-09-01T10:00:00Z")], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/approvals"):
                iid = request.url.path.split("/")[-2]
                approval_requests.append(iid)
                return httpx.Response(200, json={
                    "approved": False,
                    "approvals_required": 2,
                    "approvals_left": 1,
                    "approved_by": [{"user": {"id": 777, "name": "Private approver"}}],
                })
            if request.url.path.endswith("/issues") or request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        merge_requests = [row for row in records if row.object_type == "pull_request"]
        marker = next(row for row in records if row.object_type == "gitlab_merge_request_sync")
        self.assertEqual(101, len(merge_requests))
        self.assertTrue(marker.payload["merge_request_inventory_complete"])
        self.assertEqual(2, marker.payload["pages_fetched"])
        self.assertEqual(101, len(marker.payload["merge_request_ids"]))
        self.assertEqual(5, len(approval_requests))
        reviewed = [row for row in merge_requests if row.payload.get("approval_inventory_complete") is True]
        self.assertEqual(5, len(reviewed))
        self.assertEqual(2, reviewed[0].payload["approvals_required"])
        self.assertEqual(1, reviewed[0].payload["approvals_left"])
        persisted = json.dumps([row.payload for row in records])
        self.assertNotIn("Private GitLab author", persisted)
        self.assertNotIn("Private approver", persisted)
        self.assertNotIn("test-only-token", persisted)

    def test_gitlab_merge_request_approval_failure_keeps_inventory_complete(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/milestones"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/merge_requests"):
                return httpx.Response(200, json=[{
                    "id": 12345, "iid": 7, "title": "Review change", "state": "opened", "draft": False,
                    "web_url": "https://gitlab.com/example/engos/-/merge_requests/7",
                    "created_at": "2026-09-29T10:00:00Z", "updated_at": "2026-09-30T10:00:00Z", "merged_at": None,
                }], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/approvals"):
                return httpx.Response(403, json={"message": "permission denied"})
            if request.url.path.endswith("/issues") or request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        marker = next(row for row in records if row.object_type == "gitlab_merge_request_sync")
        merge_request = next(row for row in records if row.object_type == "pull_request")
        self.assertTrue(marker.payload["merge_request_inventory_complete"])
        self.assertEqual([merge_request.external_id], marker.payload["merge_request_ids"])
        self.assertFalse(merge_request.payload["approval_inventory_complete"])
        self.assertIn("unavailable", merge_request.payload["approval_availability_reason"].casefold())

    def test_gitlab_merge_request_inventory_marks_safety_cap_overflow_incomplete(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/milestones"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/merge_requests"):
                page = int(request.url.params.get("page", "1"))
                rows = [{
                    "id": page * 1000 + index, "iid": page * 100 + index, "title": f"MR {page}-{index}",
                    "state": "opened", "draft": False, "web_url": f"https://gitlab.com/example/engos/-/merge_requests/{page * 100 + index}",
                    "created_at": "2026-09-29T10:00:00Z", "updated_at": "2026-09-30T10:00:00Z", "merged_at": None,
                } for index in range(1, 101)]
                headers = {"X-Next-Page": str(page + 1) if page < 10 else "11"}
                return httpx.Response(200, json=rows, headers=headers)
            if request.url.path.endswith("/approvals"):
                return httpx.Response(403, json={"message": "permission denied"})
            if request.url.path.endswith("/issues") or request.url.path.endswith("/pipelines"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[], headers={"X-Next-Page": ""})
            self.fail(f"Unexpected GitLab request: {request.url}")

        resource = SimpleNamespace(external_id="123", name="EngOS", url=None)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _gitlab_records(client, resource, {"personal_access_token": "test-only-token"})

        marker = next(row for row in records if row.object_type == "gitlab_merge_request_sync")
        self.assertFalse(marker.payload["merge_request_inventory_complete"])
        self.assertTrue(marker.payload["has_more"])
        self.assertEqual(10, marker.payload["pages_fetched"])

    def test_defect_history_snapshot_persists_only_aggregates_from_a_complete_inventory(self) -> None:
        resource = SimpleNamespace(id="defect-resource-id", resource_type="board_project", external_id="ENG", name="EngOS", url=None)
        records = [
            IngestedRecord("work_item", "ENG-1", "Private open defect title", None, {
                "source": "jira", "issue_type": "Bug", "status": "In Progress",
            }),
            IngestedRecord("work_item", "ENG-2", "Private resolved defect title", None, {
                "source": "jira", "issue_type": "Defect", "status": "Resolved",
            }),
            IngestedRecord("work_item", "ENG-3", "Private story title", None, {
                "source": "jira", "issue_type": "Story", "status": "To Do",
            }),
            IngestedRecord("work_item_sync", "ENG", "Work item inventory", None, {
                "source": "jira", "status": "completed", "work_item_ids": ["ENG-1", "ENG-2", "ENG-3"],
                "work_item_inventory_complete": True,
            }),
        ]

        snapshots = build_defect_inventory_records("jira", resource, "sync-run-1", records)

        self.assertEqual(["defect_inventory_snapshot", "defect_inventory_sync"], [row.object_type for row in snapshots])
        snapshot, marker = snapshots
        self.assertEqual("sync-run-1", snapshot.payload["sync_run_id"])
        self.assertEqual(3, snapshot.payload["work_item_count"])
        self.assertEqual(2, snapshot.payload["defect_count"])
        self.assertEqual(1, snapshot.payload["open_defect_count"])
        self.assertEqual(1, snapshot.payload["closed_defect_count"])
        self.assertTrue(marker.payload["inventory_complete"])
        self.assertEqual(snapshot.external_id, marker.payload["snapshot_id"])
        self.assertNotIn("Private", str(snapshots))
        self.assertNotIn("ENG-1", str(snapshots))

    def test_defect_history_snapshot_includes_explicitly_mapped_provider_issue_types(self) -> None:
        resource = SimpleNamespace(
            id="defect-custom-resource", resource_type="board_project", external_id="ENG", name="EngOS", url=None,
            metadata_json={"_engos_defect_type_aliases": ["Customer Incident"]},
        )
        records = [
            IngestedRecord("work_item", "ENG-1", "Private incident title", None, {
                "source": "jira", "issue_type": "Customer Incident", "status": "In Progress",
            }),
            IngestedRecord("work_item", "ENG-2", "Private bug title", None, {
                "source": "jira", "issue_type": "Bug", "status": "Resolved",
            }),
            IngestedRecord("work_item", "ENG-3", "Private story title", None, {
                "source": "jira", "issue_type": "Story", "status": "To Do",
            }),
            IngestedRecord("work_item_sync", "ENG", "Work item inventory", None, {
                "source": "jira", "status": "completed", "work_item_ids": ["ENG-1", "ENG-2", "ENG-3"],
                "work_item_inventory_complete": True,
            }),
        ]

        snapshot, marker = build_defect_inventory_records("jira", resource, "custom-sync", records)

        self.assertEqual(2, snapshot.payload["defect_count"])
        self.assertEqual(1, snapshot.payload["open_defect_count"])
        self.assertEqual(1, snapshot.payload["closed_defect_count"])
        self.assertRegex(snapshot.payload["type_classification_fingerprint"], r"^[0-9a-f]{64}$")
        self.assertEqual(snapshot.payload["type_classification_fingerprint"], marker.payload["type_classification_fingerprint"])

    def test_gitlab_defect_history_snapshot_counts_only_mapped_labels(self) -> None:
        resource = SimpleNamespace(
            id="gitlab-defect-resource", resource_type="gitlab_project", external_id="123",
            name="EngOS GitLab", url=None,
            metadata_json={"_engos_defect_label_aliases": ["security:bug"]},
        )
        records = [
            IngestedRecord("work_item", "123#1", "Private mapped issue", None, {
                "source": "gitlab", "issue_type": "issue", "status": "opened", "labels": ["Security:Bug"],
            }),
            IngestedRecord("work_item", "123#2", "Private unrelated issue", None, {
                "source": "gitlab", "issue_type": "issue", "status": "opened", "labels": ["security bug"],
            }),
            IngestedRecord("work_item_sync", "123", "GitLab work-item inventory", None, {
                "source": "gitlab", "status": "completed", "work_item_ids": ["123#1", "123#2"],
                "work_item_inventory_complete": True,
            }),
        ]

        snapshot, marker = build_defect_inventory_records("gitlab_ci", resource, "gitlab-sync-1", records)

        self.assertEqual("gitlab", snapshot.payload["source"])
        self.assertEqual(1, snapshot.payload["defect_count"])
        self.assertEqual(1, snapshot.payload["open_defect_count"])
        self.assertTrue(marker.payload["inventory_complete"])
        self.assertNotIn("Private", str([snapshot, marker]))

    def test_open_defects_counts_an_explicitly_mapped_gitlab_label(self) -> None:
        resource = SimpleNamespace(
            id="gitlab-mapped-defect-resource",
            metadata_json={"_engos_defect_label_aliases": ["customer-impact"]},
        )
        issue = SimpleNamespace(
            id="gitlab-mapped-issue", resource_id=resource.id, project_id="gitlab-defect-project", workspace_id="test-workspace",
            external_id="123#12", title="Private GitLab issue",
            payload={"source": "gitlab", "issue_type": "issue", "status": "opened", "labels": ["Customer-Impact"]},
        )
        db = Mock()
        db.scalars.return_value.all.return_value = [resource]
        project = SimpleNamespace(id="gitlab-defect-project", name="GitLab Defect Project")

        with patch("app.project_card_metrics._current_work_item_inventory", return_value=([issue], None, 1)):
            result = _metric_value(db, project, "Open Defects", [])

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("123#12", result["defects"][0]["id"])

    def test_open_defects_counts_explicitly_mapped_provider_issue_types(self) -> None:
        resource = SimpleNamespace(
            id="mapped-defect-resource", metadata_json={"_engos_defect_type_aliases": ["Customer Incident"]},
        )
        incident = SimpleNamespace(
            id="mapped-incident", resource_id=resource.id, project_id="mapped-defect-project", workspace_id="test-workspace",
            external_id="ENG-INC-1", title="Private incident title",
            payload={"source": "jira", "issue_type": "Customer Incident", "status": "In Progress", "priority": "High"},
        )
        db = Mock()
        db.scalars.return_value.all.return_value = [resource]
        project = SimpleNamespace(id="mapped-defect-project", name="Mapped Defect Project")

        with patch("app.project_card_metrics._current_work_item_inventory", return_value=([incident], None, 1)):
            result = _metric_value(db, project, "Open Defects", [])

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("ENG-INC-1", result["defects"][0]["id"])
        self.assertNotIn("Private incident title", str(result["details"]))

    def test_defect_history_snapshot_is_withheld_for_partial_inventory_or_unclassifiable_bug(self) -> None:
        resource = SimpleNamespace(id="defect-resource-id", resource_type="board_project", external_id="ENG", name="EngOS", url=None)
        partial_inventory = [IngestedRecord("work_item_sync", "ENG", "Work item inventory", None, {
            "source": "jira", "status": "partial", "work_item_ids": ["ENG-1"],
            "work_item_inventory_complete": False,
        })]
        partial_result = build_defect_inventory_records("jira", resource, "sync-run-partial", partial_inventory)
        self.assertEqual(["defect_inventory_sync"], [row.object_type for row in partial_result])
        self.assertFalse(partial_result[0].payload["inventory_complete"])

        missing_state = [
            IngestedRecord("work_item", "ENG-1", "Private defect", None, {
                "source": "jira", "issue_type": "Bug", "status": None,
            }),
            IngestedRecord("work_item_sync", "ENG", "Work item inventory", None, {
                "source": "jira", "status": "completed", "work_item_ids": ["ENG-1"],
                "work_item_inventory_complete": True,
            }),
        ]
        missing_state_result = build_defect_inventory_records("jira", resource, "sync-run-no-state", missing_state)
        self.assertEqual(["defect_inventory_sync"], [row.object_type for row in missing_state_result])
        self.assertFalse(missing_state_result[0].payload["inventory_complete"])
        self.assertNotIn("Private defect", str(missing_state_result))

    def test_integration_worker_persists_defect_aggregate_with_the_completed_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        test_sessions = sessionmaker(bind=engine, expire_on_commit=False)
        try:
            with test_sessions() as db:
                db.add(User(id="worker-defect-user", subject="worker-defect-user", display_name="Worker Test", role="Admin"))
                db.add(Workspace(id="worker-defect-workspace", name="Worker Test", slug="worker-defect-workspace"))
                db.flush()
                project = Project(id="worker-defect-project", workspace_id="worker-defect-workspace", name="Worker Test", slug="worker-defect-project")
                connection = IntegrationConnection(
                    id="worker-defect-connection", workspace_id="worker-defect-workspace", project_id=project.id,
                    created_by="worker-defect-user", provider="jira", external_account_id="worker-jira",
                    auth_type="oauth_authorization_code", credential_ciphertext="encrypted-test-value", status="connected",
                )
                db.add_all([project, connection])
                db.flush()
                resource = IntegrationResource(
                    id="worker-defect-resource", connection_id=connection.id, resource_type="board_project",
                    external_id="ENG", name="Worker Test Project", selected=True,
                )
                run = IntegrationSyncRun(id="worker-defect-run", connection_id=connection.id, status="queued")
                db.add_all([resource, run])
                db.commit()

            fetched_records = [
                IngestedRecord("work_item", "ENG-1", "Private worker defect", None, {
                    "source": "jira", "issue_type": "Bug", "status": "Open",
                }),
                IngestedRecord("work_item_sync", "ENG", "Work item inventory", None, {
                    "source": "jira", "status": "completed", "work_item_ids": ["ENG-1"],
                    "work_item_inventory_complete": True,
                }),
            ]
            with (
                patch("app.worker.SessionLocal", test_sessions),
                patch("app.credential_vault.decrypt_credentials", return_value="{}"),
                patch("app.integration_catalog.connection_unavailable_reason", return_value=None),
                patch("app.provider_oauth.refresh_credentials", return_value={}),
                patch("app.integration_ingestion.fetch_selected_records", return_value={resource.id: fetched_records}),
            ):
                from app.worker import sync_integration

                result = sync_integration(run.id)

                # Re-observing identical provider data must refresh its import
                # timestamp without duplicating the source record.
                with test_sessions() as db:
                    unchanged = db.scalar(select(SourceRecord).where(SourceRecord.object_type == "work_item"))
                    original_id = unchanged.id
                    unchanged.ingested_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
                    repeat = IntegrationSyncRun(id="worker-defect-repeat", connection_id=connection.id, status="queued")
                    db.add(repeat)
                    db.commit()
                self.assertEqual("completed", sync_integration(repeat.id)["status"])
                with test_sessions() as db:
                    unchanged_rows = db.scalars(select(SourceRecord).where(SourceRecord.object_type == "work_item")).all()
                    self.assertEqual(1, len(unchanged_rows))
                    self.assertEqual(original_id, unchanged_rows[0].id)
                    self.assertGreaterEqual(
                        unchanged_rows[0].ingested_at.replace(tzinfo=timezone.utc),
                        db.get(IntegrationSyncRun, repeat.id).started_at.replace(tzinfo=timezone.utc),
                    )

            self.assertEqual("completed", result["status"])
            self.assertEqual(4, result["records_saved"])
            with Session(engine) as db:
                saved_run = db.get(IntegrationSyncRun, run.id)
                saved_records = db.scalars(select(SourceRecord).order_by(SourceRecord.object_type)).all()
                defect_snapshot = next(row for row in saved_records if row.object_type == "defect_inventory_snapshot" and row.payload["sync_run_id"] == repeat.id)
                defect_marker = next(row for row in saved_records if row.object_type == "defect_inventory_sync")
                self.assertEqual("completed", saved_run.status)
                self.assertEqual(repeat.id, defect_snapshot.payload["sync_run_id"])
                self.assertEqual(defect_snapshot.external_id, defect_marker.payload["snapshot_id"])
                self.assertEqual(1, defect_snapshot.payload["open_defect_count"])
                self.assertNotIn("Private worker defect", str(saved_records))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_integration_worker_fails_closed_for_legacy_customer_token_without_decrypting_it(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        test_sessions = sessionmaker(bind=engine, expire_on_commit=False)
        try:
            with test_sessions() as db:
                db.add(User(id="worker-legacy-user", subject="worker-legacy-user", display_name="Worker Test", role="Admin"))
                db.add(Workspace(id="worker-legacy-workspace", name="Worker Test", slug="worker-legacy-workspace"))
                db.flush()
                project = Project(
                    id="worker-legacy-project", workspace_id="worker-legacy-workspace",
                    name="Worker Test", slug="worker-legacy-project",
                )
                connection = IntegrationConnection(
                    id="worker-legacy-connection", workspace_id="worker-legacy-workspace",
                    project_id=project.id, created_by="worker-legacy-user", provider="figma",
                    external_account_id="legacy-figma", auth_type="personal_access_token",
                    credential_ciphertext="preserved-encrypted-credential", status="connected",
                )
                run = IntegrationSyncRun(id="worker-legacy-run", connection_id=connection.id, status="queued")
                db.add_all([project, connection, run])
                db.commit()

            with patch("app.worker.SessionLocal", test_sessions), \
                    patch("app.integration_catalog.connection_unavailable_reason", return_value="integration_auth_method_unsupported"), \
                    patch("app.credential_vault.decrypt_credentials") as decrypt:
                from app.worker import sync_integration

                result = sync_integration(run.id)

            self.assertEqual({"status": "failed", "error_code": "integration_auth_method_unsupported"}, result)
            decrypt.assert_not_called()
            with Session(engine) as db:
                saved_run = db.get(IntegrationSyncRun, run.id)
                saved_connection = db.get(IntegrationConnection, connection.id)
                self.assertEqual("failed", saved_run.status)
                self.assertEqual("integration_auth_method_unsupported", saved_connection.last_error_code)
                self.assertEqual("connected", saved_connection.status)
                self.assertEqual("preserved-encrypted-credential", saved_connection.credential_ciphertext)
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_selected_github_repository_ingests_bounded_release_metadata_without_notes(self) -> None:
        observed_paths: list[str] = []
        pending_report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"
        recent_check_time = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")

        def respond(request: httpx.Request) -> httpx.Response:
            observed_paths.append(request.url.path)
            if request.method == "GET" and request.url.path.endswith("/dependency-graph/sbom/generate-report"):
                return httpx.Response(201, json={"sbom_url": f"https://api.github.com/repos/example/engos/dependency-graph/sbom/fetch-report/{pending_report_id}"})
            if request.url.path.endswith(f"/dependency-graph/sbom/fetch-report/{pending_report_id}"):
                return httpx.Response(202)
            if request.url.path == "/repos/example/engos":
                return httpx.Response(200, json={"default_branch": "main"})
            if request.url.path.endswith("/rules/branches/main"):
                return httpx.Response(200, json=[
                    {
                        "type": "required_status_checks",
                        "ruleset_id": 991,
                        "ruleset_source": "private-org",
                        "parameters": {
                            "required_status_checks": [{"context": "CI / test", "integration_id": 123}],
                            "strict_required_status_checks_policy": True,
                        },
                    },
                    {
                        "type": "required_deployments",
                        "parameters": {"required_deployment_environments": ["production"]},
                    },
                    {
                        "type": "pull_request",
                        "parameters": {"required_approving_review_count": 2},
                    },
                ])
            if request.url.path.endswith("/branches/main/protection"):
                return httpx.Response(200, json={
                    "required_status_checks": {
                        "contexts": ["legacy-build"],
                        "checks": [{"context": "build", "app_id": 777}],
                        "strict": True,
                    },
                    "required_pull_request_reviews": {
                        "required_approving_review_count": 2,
                        "dismiss_stale_reviews": True,
                        "require_code_owner_reviews": True,
                        "require_last_push_approval": True,
                    },
                    "enforce_admins": {"enabled": True},
                    "required_conversation_resolution": {"enabled": True},
                    "required_linear_history": {"enabled": True},
                    "required_signatures": {"enabled": True},
                })
            if request.url.path.endswith("/check-runs"):
                self.assertTrue(request.url.path.endswith(f"/commits/{'a' * 40}/check-runs"))
                return httpx.Response(200, json={"total_count": 3, "check_runs": [
                    {"id": 101, "head_sha": "a" * 40, "name": "CI / test", "status": "completed", "conclusion": "success", "app": {"id": 123}, "completed_at": recent_check_time},
                    {"id": 102, "head_sha": "a" * 40, "name": "CI / test", "status": "completed", "conclusion": "failure", "app": {"id": 999}, "completed_at": recent_check_time},
                    {"id": 103, "head_sha": "a" * 40, "name": "build", "status": "completed", "conclusion": "failure", "app": {"id": 777}, "completed_at": recent_check_time},
                ]})
            if request.url.path.endswith("/statuses"):
                self.assertTrue(request.url.path.endswith(f"/commits/{'a' * 40}/statuses"))
                return httpx.Response(200, json=[
                    {"id": 201, "sha": "a" * 40, "context": "legacy-build", "state": "success", "updated_at": recent_check_time},
                    {"id": 202, "sha": "a" * 40, "context": "build", "state": "success", "updated_at": recent_check_time},
                ])
            if request.url.path.endswith("/issues"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/pulls"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/branches"):
                if request.url.params.get("page") == "2":
                    return httpx.Response(200, json=[])
                return httpx.Response(200, json=[
                    {
                        "name": "main",
                        "commit": {"sha": "a" * 40, "message": "private commit text must not be stored"},
                        "protected": True,
                    },
                    {
                        "name": "feature/engos",
                        "commit": {"sha": "b" * 40},
                        "protected": False,
                    },
                ])
            if request.url.path.endswith("/releases"):
                return httpx.Response(200, json=[{
                    "id": 123,
                    "name": "EngOS 2.1",
                    "tag_name": "v2.1.0",
                    "target_commitish": "main",
                    "draft": False,
                    "prerelease": True,
                    "created_at": "2026-09-29T10:00:00Z",
                    "published_at": "2026-09-30T10:00:00Z",
                    "updated_at": "2026-09-30T11:00:00Z",
                    "html_url": "https://github.com/example/engos/releases/tag/v2.1.0",
                    "body": "private release-note detail must not be stored",
                }])
            if request.url.path.endswith("/environments"):
                return httpx.Response(200, json={"total_count": 0, "environments": []})
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[])
            if "/code-scanning/" in request.url.path:
                return httpx.Response(403, json={"message": "Code Scanning is not enabled"})
            if request.url.path.endswith("/secret-scanning/alerts"):
                return httpx.Response(404, json={"message": "Secret Scanning is unavailable"})
            if request.url.path.endswith("/dependabot/alerts"):
                return httpx.Response(200, json=[])
            self.fail(f"Unexpected GitHub API path: {request.url.path}")

        resource = SimpleNamespace(external_id="example/engos")
        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.GITHUB_BRANCHES_PER_PAGE", 2),
            patch("app.integration_ingestion.MAX_GITHUB_BRANCHES_PER_REPOSITORY", 2),
        ):
            records = _github_records(client, resource, {"personal_access_token": "test-only-token"})

        self.assertIn("/repos/example/engos/issues", observed_paths)
        self.assertIn("/repos/example/engos/rules/branches/main", observed_paths)
        self.assertIn("/repos/example/engos/branches/main/protection", observed_paths)
        self.assertIn("/repos/example/engos/branches", observed_paths)
        self.assertEqual(2, sum(path.endswith("/branches") for path in observed_paths))
        self.assertIn("/repos/example/engos/releases", observed_paths)
        self.assertIn("/repos/example/engos/dependency-graph/sbom/generate-report", observed_paths)
        branches = [record for record in records if record.object_type == "repository_branch"]
        self.assertEqual({"main", "feature/engos"}, {record.payload["branch_name"] for record in branches})
        main = next(record for record in branches if record.payload["branch_name"] == "main")
        self.assertEqual("a" * 40, main.payload["commit_sha"])
        self.assertTrue(main.payload["protected"])
        self.assertNotIn("message", main.payload)
        branch_sync = next(record for record in records if record.object_type == "repository_branch_sync")
        self.assertEqual("completed", branch_sync.payload["status"])
        self.assertTrue(branch_sync.payload["branch_inventory_complete"])
        self.assertEqual(2, len(branch_sync.payload["branch_ids"]))
        branch_policy = branch_sync.payload["default_branch_policy"]
        self.assertEqual("main", branch_policy["branch"])
        self.assertTrue(branch_policy["inventory_complete"])
        self.assertEqual(
            ["pull_request", "required_deployments", "required_status_checks"],
            branch_policy["active_rule_types"],
        )
        self.assertEqual(["build", "CI / test", "legacy-build"], branch_policy["required_status_checks"])
        self.assertEqual(["production"], branch_policy["required_deployment_environments"])
        self.assertEqual("available", branch_policy["classic_protection_status"])
        self.assertEqual(2, branch_policy["classic_protection"]["required_approving_reviews"])
        self.assertTrue(branch_policy["classic_protection"]["code_owner_review_required"])
        self.assertTrue(branch_policy["classic_protection"]["admins_enforced"])
        self.assertTrue(branch_policy["required_check_outcomes"]["inventory_complete"])
        self.assertEqual("a" * 40, branch_policy["required_check_outcomes"]["commit_sha"])
        check_outcomes = {
            item["context"]: item
            for item in branch_policy["required_check_outcomes"]["checks"]
        }
        self.assertEqual("passed", check_outcomes["CI / test"]["outcome"])
        self.assertEqual("failed", check_outcomes["build"]["outcome"])
        self.assertEqual("passed", check_outcomes["legacy-build"]["outcome"])
        self.assertNotIn("integration_id", str(branch_policy))
        self.assertNotIn("app_id", str(branch_policy))
        self.assertNotIn("ruleset_id", str(branch_policy))
        self.assertNotIn("private-org", str(branch_policy))
        deployment_sync = next(record for record in records if record.object_type == "github_deployment_environment_sync")
        self.assertTrue(deployment_sync.payload["environment_inventory_complete"])
        self.assertEqual([], deployment_sync.payload["environment_ids"])
        history_sync = next(record for record in records if record.object_type == "github_deployment_sync")
        self.assertTrue(history_sync.payload["deployment_inventory_complete"])
        self.assertTrue(history_sync.payload["outcomes_complete"])
        self.assertEqual([], history_sync.payload["deployment_ids"])
        release = next(record for record in records if record.object_type == "release")
        self.assertEqual("123", release.external_id)
        self.assertEqual("EngOS 2.1", release.title)
        self.assertEqual("v2.1.0", release.payload["tag_name"])
        self.assertEqual("2026-09-30T10:00:00+00:00", release.payload["published_at"])
        self.assertTrue(release.payload["prerelease"])
        self.assertFalse(release.payload["draft"])
        self.assertNotIn("private release-note detail", str(records))
        self.assertNotIn("private commit text", str(records))
        sync = next(record for record in records if record.object_type == "release_sync")
        self.assertEqual(1, sync.payload["records_seen"])
        self.assertTrue(sync.payload["inventory_complete"])
        self.assertEqual(["123"], sync.payload["release_ids"])
        dependency_graph = next(record for record in records if record.object_type == "github_dependency_graph")
        self.assertEqual("pending", dependency_graph.payload["status"])
        self.assertEqual(pending_report_id, dependency_graph.payload["report_id"])

    def test_github_default_branch_policy_keeps_ruleset_data_when_classic_permission_is_missing(self) -> None:
        from app.integration_ingestion import _github_default_branch_policy

        observed_paths: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            observed_paths.append(request.url.path)
            if request.url.path.endswith("/rules/branches/main"):
                return httpx.Response(200, json=[{
                    "type": "required_status_checks",
                    "parameters": {"required_status_checks": [{"context": "CI"}]},
                }])
            if request.url.path.endswith("/branches/main/protection"):
                return httpx.Response(403, json={"message": "administration permission required"})
            self.fail(f"Unexpected GitHub API path: {request.url.path}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            policy = _github_default_branch_policy(
                client,
                "example/engos",
                "main",
                True,
                {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"},
            )

        self.assertEqual(["/repos/example/engos/rules/branches/main", "/repos/example/engos/branches/main/protection"], observed_paths)
        self.assertTrue(policy["ruleset_inventory_complete"])
        self.assertFalse(policy["inventory_complete"])
        self.assertEqual(["CI"], policy["ruleset_required_status_checks"])
        self.assertEqual("unavailable", policy["classic_protection_status"])
        self.assertNotIn("test-only-token", str(policy))

    def test_github_required_check_outcomes_bind_to_exact_tip_and_provider_identity(self) -> None:
        from app.integration_ingestion import _github_required_check_outcomes

        commit_sha = "a" * 40
        now = datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc)
        check_runs = [
            {"id": 1, "head_sha": commit_sha, "name": "Build", "status": "completed", "conclusion": "success", "app": {"id": 12}, "completed_at": "2026-10-04T10:00:00Z"},
            {"id": 2, "head_sha": commit_sha, "name": "build", "status": "completed", "conclusion": "failure", "app": {"id": 99}, "completed_at": "2026-10-04T11:00:00Z"},
            {"id": 3, "head_sha": commit_sha, "name": "Queue", "status": "in_progress", "conclusion": None, "app": {"id": 12}, "started_at": "2026-10-04T11:30:00Z"},
            {"id": 4, "head_sha": commit_sha, "name": "Both", "status": "completed", "conclusion": "failure", "app": {"id": 22}, "completed_at": "2026-10-04T11:00:00Z"},
        ]
        statuses = [
            {"id": 10, "sha": commit_sha, "context": "Legacy", "state": "success", "updated_at": "2026-10-04T11:10:00Z"},
            {"id": 9, "sha": commit_sha, "context": "legacy", "state": "failure", "updated_at": "2026-10-04T10:10:00Z"},
            {"id": 11, "sha": commit_sha, "context": "Queue", "state": "success", "updated_at": "2026-10-04T11:40:00Z"},
            {"id": 12, "sha": commit_sha, "context": "Both", "state": "success", "updated_at": "2026-10-04T11:20:00Z"},
            {"id": 13, "sha": commit_sha, "context": "Old", "state": "success", "updated_at": "2026-09-20T11:20:00Z"},
            {"id": 14, "sha": commit_sha, "context": "Future", "state": "success", "updated_at": "2026-10-04T13:00:00Z"},
        ]

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertIn(commit_sha, request.url.path)
            if request.url.path.endswith("/check-runs"):
                self.assertEqual("all", request.url.params["filter"])
                return httpx.Response(200, json={"total_count": len(check_runs), "check_runs": check_runs})
            if request.url.path.endswith("/statuses"):
                return httpx.Response(200, json=statuses)
            self.fail(f"Unexpected GitHub check-outcome request: {request.url}")

        bindings = [
            {"context": "Build", "app_id": 12},
            {"context": "Queue", "app_id": 12},
            {"context": "Both", "app_id": None},
            {"context": "Legacy", "app_id": None},
            {"context": "Old", "app_id": None},
            {"context": "Future", "app_id": None},
            {"context": "Missing", "app_id": None},
        ]
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            snapshot = _github_required_check_outcomes(
                client,
                "example/engos",
                "main",
                commit_sha,
                bindings,
                {"Authorization": "Bearer test-only-token"},
                now=now,
            )

        outcomes = {item["context"]: item for item in snapshot["checks"]}
        self.assertEqual("complete", snapshot["status"])
        self.assertTrue(snapshot["inventory_complete"])
        self.assertEqual(commit_sha, snapshot["commit_sha"])
        self.assertEqual("passed", outcomes["Build"]["outcome"])
        self.assertEqual("pending", outcomes["Queue"]["outcome"])
        self.assertEqual("failed", outcomes["Both"]["outcome"])
        self.assertEqual("passed", outcomes["Legacy"]["outcome"])
        self.assertEqual("stale", outcomes["Old"]["outcome"])
        self.assertEqual("unknown", outcomes["Future"]["outcome"])
        self.assertEqual("missing", outcomes["Missing"]["outcome"])
        self.assertEqual("failed", outcomes["Both"]["check_run_outcome"])
        self.assertEqual("passed", outcomes["Both"]["commit_status_outcome"])
        self.assertNotIn("app_id", str(snapshot))
        self.assertNotIn("integration_id", str(snapshot))
        self.assertNotIn("test-only-token", str(snapshot))

    def test_github_required_check_outcome_snapshot_is_unavailable_without_permission(self) -> None:
        from app.integration_ingestion import _github_required_check_outcomes

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/check-runs"):
                return httpx.Response(403, json={"message": "provider details are not persisted"})
            self.fail(f"The status request must not run after an incomplete check-run inventory: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            snapshot = _github_required_check_outcomes(
                client,
                "example/engos",
                "main",
                "a" * 40,
                [{"context": "Build", "app_id": None}],
                {"Authorization": "Bearer test-only-token"},
                now=datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc),
            )

        self.assertEqual("unavailable", snapshot["status"])
        self.assertFalse(snapshot["inventory_complete"])
        self.assertEqual("check_run_inventory_unavailable", snapshot["reason_code"])
        self.assertNotIn("provider details", str(snapshot))
        self.assertNotIn("test-only-token", str(snapshot))

    def test_github_required_check_outcomes_reject_a_run_for_another_sha(self) -> None:
        from app.integration_ingestion import _github_required_check_outcomes

        requested_sha = "a" * 40
        observed_paths: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            observed_paths.append(request.url.path)
            if request.url.path.endswith("/check-runs"):
                return httpx.Response(200, json={"total_count": 1, "check_runs": [{
                    "id": 1,
                    "head_sha": "b" * 40,
                    "name": "Build",
                    "status": "completed",
                    "conclusion": "success",
                    "app": {"id": 12},
                    "completed_at": "2026-10-04T10:00:00Z",
                }]})
            self.fail(f"An app-bound requirement must not request unbound commit statuses: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            snapshot = _github_required_check_outcomes(
                client,
                "example/engos",
                "main",
                requested_sha,
                [{"context": "Build", "app_id": 12}],
                {"Authorization": "Bearer test-only-token"},
                now=datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc),
            )

        self.assertEqual([f"/repos/example/engos/commits/{requested_sha}/check-runs"], observed_paths)
        self.assertEqual("invalid", snapshot["status"])
        self.assertFalse(snapshot["inventory_complete"])
        self.assertEqual("check_run_record_invalid", snapshot["reason_code"])
        self.assertEqual([], snapshot["checks"])

    def test_github_release_attestation_records_are_cryptographically_verified_and_bounded(self) -> None:
        from app.integration_ingestion import _github_release_attestation_records

        releases = [
            {
                "id": index,
                "name": f"EngOS {index}",
                "tag_name": f"v{index}.0.0",
                "draft": False,
                "published_at": f"2026-09-{30 - index:02d}T10:00:00Z",
                "html_url": f"https://github.com/example/engos/releases/tag/v{index}.0.0",
            }
            for index in range(1, 8)
        ]
        releases.append({"id": 99, "tag_name": "draft", "draft": True})
        with patch("app.integration_ingestion._verify_github_release_attestation", return_value=True) as verify:
            records = _github_release_attestation_records("example/engos", releases, "test-only-token")

        verified = [record for record in records if record.object_type == "release_attestation"]
        marker = next(record for record in records if record.object_type == "github_release_attestation_sync")
        self.assertEqual(5, len(verified))
        self.assertEqual(5, verify.call_count)
        self.assertTrue(all(record.payload["verified"] is True for record in verified))
        self.assertEqual("completed", marker.payload["status"])
        self.assertTrue(marker.payload["verification_inventory_complete"])
        self.assertEqual(5, marker.payload["checked_count"])
        self.assertEqual(5, marker.payload["verification_window_limit"])

    def test_github_release_attestation_mixed_unsigned_and_verified_inventory(self) -> None:
        from app.integration_ingestion import _github_release_attestation_records

        releases = [
            {"id": 11, "tag_name": "signed", "immutable": True, "published_at": "2026-10-12T08:00:00Z"},
            {"id": 12, "tag_name": "old", "immutable": False, "published_at": "2026-10-12T07:00:00Z"},
        ]
        with patch("app.integration_ingestion._verify_github_release_attestation", return_value=True) as verify:
            records = _github_release_attestation_records("example/engos", releases, "test-only-token")
        verify.assert_called_once()
        marker = records[-1].payload
        self.assertEqual("completed", marker["status"])
        self.assertEqual(["11", "12"], marker["checked_release_ids"])
        self.assertEqual(["11"], marker["verified_release_ids"])
        self.assertEqual(["12"], marker["unsigned_release_ids"])
        self.assertEqual("unsigned", records[1].payload["status"])
        self.assertIs(False, records[1].payload["verified"])
        with patch("app.integration_ingestion._verify_github_release_attestation", return_value=False):
            failed = _github_release_attestation_records("example/engos", releases, "test-only-token")
        self.assertFalse(failed[-1].payload["verification_inventory_complete"])
        self.assertEqual("unavailable", failed[-1].payload["status"])

    def test_github_release_attestation_failure_is_unavailable_not_a_zero(self) -> None:
        from app.integration_ingestion import _github_release_attestation_records

        releases = [{
            "id": 11,
            "name": "EngOS 1.0",
            "tag_name": "v1.0.0",
            "draft": False,
            "published_at": "2026-09-30T10:00:00Z",
        }]
        with patch("app.integration_ingestion._verify_github_release_attestation", return_value=False):
            records = _github_release_attestation_records("example/engos", releases, "test-only-token")

        release = next(record for record in records if record.object_type == "release_attestation")
        marker = next(record for record in records if record.object_type == "github_release_attestation_sync")
        self.assertEqual("unavailable", release.payload["status"])
        self.assertFalse(release.payload["verified"])
        self.assertEqual("unavailable", marker.payload["status"])
        self.assertFalse(marker.payload["verification_inventory_complete"])
        self.assertEqual("verification_incomplete", marker.payload["availability_reason"])

    def test_github_release_verifier_keeps_token_out_of_arguments_and_outputs(self) -> None:
        from app.integration_ingestion import _verify_github_release_attestation

        secret = "test-only-gh-token"
        with patch(
            "app.integration_ingestion.subprocess.run",
            return_value=SimpleNamespace(returncode=0, stdout="{}", stderr=secret),
        ) as run:
            self.assertTrue(_verify_github_release_attestation("example/engos", "v1.0.0", secret))

        args, kwargs = run.call_args
        self.assertEqual(["gh", "release", "verify", "v1.0.0", "--repo", "example/engos", "--format", "json"], args[0])
        self.assertNotIn(secret, args[0])
        self.assertEqual(secret, kwargs["env"]["GH_TOKEN"])
        self.assertEqual(20, kwargs["timeout"])
        self.assertNotIn(secret, str(run.call_args.args[0]))

    def test_github_release_verification_obeys_the_connection_sync_deadline(self) -> None:
        from app.integration_ingestion import _verify_github_release_attestation

        with (
            patch("app.integration_ingestion.time.monotonic", return_value=61.0),
            patch("app.integration_ingestion.subprocess.run") as run,
        ):
            self.assertFalse(_verify_github_release_attestation(
                "example/engos", "v1.0.0", "test-only-token", deadline=60.0,
            ))
        run.assert_not_called()

    def test_github_pull_request_inventory_paginates_and_hashes_person_assignments(self) -> None:
        from app.integration_ingestion import _github_pull_request_records

        def pull_request(
            identity: int,
            number: int,
            author_id: int,
            assignee_id: int,
            reviewer_id: int,
        ) -> dict[str, object]:
            return {
                "id": identity,
                "number": number,
                "title": f"Review request {number}",
                "state": "open",
                "draft": False,
                "merged_at": None,
                "user": {"id": author_id, "login": f"author-{author_id}"},
                "assignees": [{"id": assignee_id, "login": f"assignee-{assignee_id}"}],
                "requested_reviewers": [{"id": reviewer_id, "login": f"reviewer-{reviewer_id}"}],
                "created_at": "2026-09-30T10:00:00Z",
                "updated_at": "2026-09-30T11:00:00Z",
                "html_url": f"https://github.com/example/engos/pull/{number}",
                "body": "sensitive pull request body must not be stored",
            }

        requested_pages: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/reviews"):
                return httpx.Response(200, json=[])
            requested_pages.append(request.url.params.get("page", "1"))
            if request.url.path != "/repos/example/engos/pulls":
                self.fail(f"Unexpected GitHub API path: {request.url.path}")
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json=[pull_request(9001, 17, 41, 77, 88), pull_request(9002, 18, 42, 78, 89)],
                    headers={"Link": '<https://api.github.com/repos/example/engos/pulls?per_page=2&page=2>; rel="next"'},
                )
            return httpx.Response(200, json=[pull_request(9003, 19, 43, 79, 90)])

        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.GITHUB_PULL_REQUESTS_PER_PAGE", 2),
            patch("app.integration_ingestion.MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY", 4),
        ):
            records, marker = _github_pull_request_records(
                client,
                "example/engos",
                {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"},
            )

        self.assertEqual(["1", "2"], requested_pages)
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertTrue(marker.payload["pull_request_inventory_complete"])
        self.assertEqual(["9001", "9002", "9003"], marker.payload["pull_request_ids"])
        first = records[0]
        self.assertEqual(hashlib.sha256(b"github-user:41").hexdigest(), first.payload["author_identity_hash"])
        self.assertEqual([hashlib.sha256(b"github-user:77").hexdigest()], first.payload["assignee_identity_hashes"])
        self.assertEqual([hashlib.sha256(b"github-user:88").hexdigest()], first.payload["requested_reviewer_identity_hashes"])
        self.assertNotIn("assignee-77", str(records))
        self.assertNotIn("reviewer-88", str(records))
        self.assertNotIn("sensitive pull request body", str(records))
        self.assertNotIn('"id": 77', str(records))

    def test_github_deployment_environment_inventory_paginates_and_discards_private_fields(self) -> None:
        from app.integration_ingestion import _github_deployment_environment_records

        requested_pages: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("/repos/example/engos/environments", request.url.path)
            requested_pages.append(request.url.params["page"])
            if request.url.params["page"] == "1":
                return httpx.Response(200, json={"total_count": 3, "environments": [
                    {
                        "id": 501,
                        "name": "production",
                        "created_at": "2026-09-30T10:00:00Z",
                        "updated_at": "2026-09-30T10:01:00Z",
                        "url": "https://api.github.com/private-environment-url",
                        "protection_rules": [{
                            "type": "required_reviewers",
                            "reviewers": [{"login": "private-reviewer", "id": 77}],
                        }],
                        "deployment_branch_policy": {"protected_branches": True},
                    },
                    {"id": 502, "name": "staging"},
                ]}, headers={
                    "Link": '<https://api.github.com/repos/example/engos/environments?per_page=2&page=2>; rel="next"',
                })
            return httpx.Response(200, json={"total_count": 3, "environments": [{"id": 503, "name": "preview"}]})

        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_PAGE", 2),
            patch("app.integration_ingestion.MAX_GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_REPOSITORY", 3),
        ):
            records, marker = _github_deployment_environment_records(
                client,
                "example/engos",
                {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"},
            )

        self.assertEqual(["1", "2"], requested_pages)
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertEqual("completed", marker.payload["status"])
        self.assertTrue(marker.payload["environment_inventory_complete"])
        self.assertEqual(["example/engos#501", "example/engos#502", "example/engos#503"], marker.payload["environment_ids"])
        self.assertEqual({"production", "staging", "preview"}, {record.payload["environment_name"] for record in records})
        self.assertTrue(all(record.object_type == "github_deployment_environment" for record in records))
        self.assertTrue(all(record.external_url is None for record in records))
        self.assertEqual(
            {"source", "repository", "environment_name"},
            set(records[0].payload),
        )
        self.assertNotIn("private-reviewer", str(records))
        self.assertNotIn("protection_rules", str(records))
        self.assertNotIn("deployment_branch_policy", str(records))
        self.assertNotIn("private-environment-url", str(records))

    def test_github_deployment_environment_inventory_fails_closed_when_unavailable_or_bounded(self) -> None:
        from app.integration_ingestion import _github_deployment_environment_records

        headers = {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"}
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(403, json={"message": "private"}))) as client:
            records, marker = _github_deployment_environment_records(client, "example/engos", headers)
        self.assertEqual([], records)
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertEqual("unavailable", marker.payload["status"])
        self.assertFalse(marker.payload["environment_inventory_complete"])
        self.assertEqual("permission_or_feature_unavailable", marker.payload["availability_reason"])
        self.assertNotIn("private", str(marker.payload))

        page_calls: list[str] = []

        def overflow_response(request: httpx.Request) -> httpx.Response:
            page_calls.append(request.url.params["page"])
            return httpx.Response(200, json={"total_count": 3, "environments": [
                {"id": 201, "name": "production"},
                {"id": 202, "name": "staging"},
            ]}, headers={
                "Link": '<https://api.github.com/repos/example/engos/environments?per_page=2&page=2>; rel="next"',
            })

        with (
            httpx.Client(transport=httpx.MockTransport(overflow_response)) as client,
            patch("app.integration_ingestion.GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_PAGE", 2),
            patch("app.integration_ingestion.MAX_GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_REPOSITORY", 2),
        ):
            bounded_records, bounded_marker = _github_deployment_environment_records(client, "example/engos", headers)

        self.assertEqual(["1"], page_calls)
        self.assertEqual(2, len(bounded_records))
        self.assertIsNotNone(bounded_marker)
        assert bounded_marker is not None
        self.assertEqual("incomplete", bounded_marker.payload["status"])
        self.assertTrue(bounded_marker.payload["has_more"])
        self.assertFalse(bounded_marker.payload["environment_inventory_complete"])

    def test_github_deployment_history_keeps_latest_explicit_status_and_minimal_fields(self) -> None:
        from app.integration_ingestion import _github_deployment_history_records

        requested_status_ids: list[str] = []
        requested_commit_ids: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/example/engos/deployments":
                return httpx.Response(200, json=[
                    {
                        "id": 501, "environment": "production", "ref": "main", "sha": "a" * 40,
                        "task": "automatic-rollback",
                        "created_at": "2026-09-30T10:00:00Z", "production_environment": True,
                        "transient_environment": False, "description": "private deployment text",
                        "creator": {"login": "private-deployer", "id": 88}, "payload": {"secret": "omit"},
                    },
                    {
                        "id": 502, "environment": "staging", "ref": "release", "sha": "b" * 40,
                        "task": "deploy",
                        "created_at": "2026-09-30T11:00:00Z", "production_environment": False,
                        "transient_environment": True,
                    },
                ])
            if request.url.path.startswith("/repos/example/engos/commits/"):
                requested_commit_ids.append(request.url.path.rsplit("/", 1)[-1])
                return httpx.Response(200, json={
                    "sha": "a" * 40,
                    "commit": {"committer": {"date": "2026-09-29T08:30:00Z", "name": "private-committer", "email": "private@example.test"}},
                    "author": {"login": "private-actor"},
                })
            if request.url.path.endswith("/statuses"):
                deployment_id = request.url.path.split("/")[-2]
                requested_status_ids.append(deployment_id)
                if deployment_id == "501":
                    return httpx.Response(200, json=[
                        {"id": 1, "state": "pending", "created_at": "2026-09-30T10:01:00Z"},
                        {"id": 2, "state": "in_progress", "created_at": "2026-09-30T10:01:30Z"},
                        {"id": 3, "state": "success", "created_at": "2026-09-30T10:02:00Z", "description": "private status text", "creator": {"login": "private-actor"}},
                    ])
                return httpx.Response(200, json=[
                    {"id": 3, "state": "error", "created_at": "2026-09-30T11:05:00Z", "log_url": "https://private.example/log"},
                ])
            self.fail(f"Unexpected GitHub request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records, marker = _github_deployment_history_records(
                client,
                "example/engos",
                {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"},
            )

        self.assertEqual(["501", "502"], requested_status_ids)
        self.assertEqual(["a" * 40], requested_commit_ids)
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertEqual("completed", marker.payload["status"])
        self.assertTrue(marker.payload["deployment_inventory_complete"])
        self.assertTrue(marker.payload["outcomes_complete"])
        self.assertTrue(marker.payload["production_commit_times_complete"])
        self.assertEqual(["example/engos#501", "example/engos#502"], marker.payload["deployment_ids"])
        by_id = {record.external_id: record for record in records}
        self.assertEqual("success", by_id["example/engos#501"].payload["status"])
        self.assertEqual("success", by_id["example/engos#501"].payload["provider_status"])
        self.assertEqual("failed", by_id["example/engos#502"].payload["status"])
        self.assertEqual("error", by_id["example/engos#502"].payload["provider_status"])
        self.assertEqual("2026-09-30T10:02:00+00:00", by_id["example/engos#501"].payload["deployed_at"])
        self.assertEqual("2026-09-30T10:01:30+00:00", by_id["example/engos#501"].payload["started_at"])
        self.assertEqual("2026-09-30T10:02:00+00:00", by_id["example/engos#501"].payload["finished_at"])
        self.assertEqual("2026-09-29T08:30:00+00:00", by_id["example/engos#501"].payload["revision_committed_at"])
        self.assertIsNone(by_id["example/engos#502"].payload["revision_committed_at"])
        self.assertEqual("automatic-rollback", by_id["example/engos#501"].payload["operation_name"])
        self.assertEqual("task", by_id["example/engos#501"].payload["operation_kind"])
        self.assertTrue(marker.payload["rollback_operation_metadata_complete"])
        self.assertNotIn("private-deployer", str(records))
        self.assertNotIn("private-actor", str(records))
        self.assertNotIn("private-committer", str(records))
        self.assertNotIn("private@example.test", str(records))
        self.assertNotIn("private deployment text", str(records))
        self.assertNotIn("private status text", str(records))
        self.assertNotIn("private.example", str(records))
        self.assertNotIn("secret", str(records))

    def test_github_deployment_history_withholds_production_commit_completeness_when_commit_lookup_fails(self) -> None:
        from app.integration_ingestion import _github_deployment_history_records

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/example/engos/deployments":
                return httpx.Response(200, json=[{
                    "id": 503, "environment": "production", "ref": "main", "sha": "c" * 40,
                    "created_at": "2026-09-30T10:00:00Z", "production_environment": True,
                }])
            if request.url.path.endswith("/statuses"):
                return httpx.Response(200, json=[{"state": "success", "created_at": "2026-09-30T10:02:00Z"}])
            if request.url.path == f"/repos/example/engos/commits/{'c' * 40}":
                return httpx.Response(404, json={"message": "private repository denial"})
            raise AssertionError(f"Unexpected GitHub request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records, marker = _github_deployment_history_records(
                client,
                "example/engos",
                {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"},
            )

        self.assertEqual(1, len(records))
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertTrue(marker.payload["deployment_inventory_complete"])
        self.assertTrue(marker.payload["outcomes_complete"])
        self.assertFalse(marker.payload["production_commit_times_complete"])
        self.assertEqual("commit_metadata_unavailable", marker.payload["production_commit_time_availability_reason"])
        self.assertNotIn("private repository denial", str(marker.payload))

    def test_github_deployment_history_separates_inventory_from_outcome_access_and_bounds_window(self) -> None:
        from app.integration_ingestion import _github_deployment_history_records

        headers = {"Authorization": "Bearer test-only-token", "Accept": "application/vnd.github+json"}

        def status_denied(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/example/engos/deployments":
                return httpx.Response(200, json=[{
                    "id": 601, "environment": "staging", "ref": "main", "sha": "c" * 40,
                    "created_at": "2026-09-30T10:00:00Z",
                }])
            return httpx.Response(403, json={"message": "private denial text"})

        with httpx.Client(transport=httpx.MockTransport(status_denied)) as client:
            records, marker = _github_deployment_history_records(client, "example/engos", headers)
        self.assertEqual(1, len(records))
        self.assertEqual("not_reported", records[0].payload["status"])
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertTrue(marker.payload["deployment_inventory_complete"])
        self.assertFalse(marker.payload["outcomes_complete"])
        self.assertNotIn("private denial text", str(marker.payload))

        def overflow(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/example/engos/deployments":
                return httpx.Response(200, json=[
                    {"id": 701, "environment": "one", "ref": "main", "sha": "d" * 40, "created_at": "2026-09-30T10:00:00Z"},
                ], headers={"Link": '<https://api.github.com/repos/example/engos/deployments?page=2>; rel="next"'})
            if request.url.path.endswith("/statuses"):
                return httpx.Response(200, json=[])
            self.fail(f"Unexpected GitHub request: {request.url}")

        with (
            httpx.Client(transport=httpx.MockTransport(overflow)) as client,
            patch("app.integration_ingestion.MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY", 1),
            patch("app.integration_ingestion.GITHUB_DEPLOYMENTS_PER_PAGE", 1),
        ):
            bounded_records, bounded_marker = _github_deployment_history_records(client, "example/engos", headers)
        self.assertEqual(["example/engos#701"], [record.external_id for record in bounded_records])
        self.assertIsNotNone(bounded_marker)
        assert bounded_marker is not None
        self.assertEqual("completed", bounded_marker.payload["status"])
        self.assertTrue(bounded_marker.payload["deployment_inventory_complete"])
        self.assertTrue(bounded_marker.payload["has_more"])

    def test_github_pull_request_reviews_keep_only_latest_hashed_submitted_decisions(self) -> None:
        from app.integration_ingestion import _github_pull_request_records

        pull_request = {
            "id": 9301,
            "number": 71,
            "title": "Review decision test",
            "state": "open",
            "user": {"id": 41, "login": "author-private-name"},
            "assignees": [],
            "requested_reviewers": [{"id": 88, "login": "reviewer-private-name"}],
            "created_at": "2026-09-30T10:00:00Z",
            "updated_at": "2026-09-30T12:00:00Z",
            "html_url": "https://github.com/example/engos/pull/71",
            "body": "private PR body",
        }

        def review(user_id: int, state: str, submitted_at: str | None) -> dict[str, object]:
            return {
                "user": {"id": user_id, "login": f"reviewer-{user_id}-private-name"},
                "state": state,
                "submitted_at": submitted_at,
                "body": "private review body must not be retained",
            }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/example/engos/pulls":
                return httpx.Response(200, json=[pull_request])
            if request.url.path == "/repos/example/engos/pulls/71/reviews":
                if request.url.params.get("page") == "1":
                    return httpx.Response(
                        200,
                        json=[
                            review(88, "APPROVED", "2026-09-30T11:00:00Z"),
                            review(92, "COMMENTED", "2026-09-30T11:30:00Z"),
                        ],
                        headers={"Link": '<https://api.github.com/repos/example/engos/pulls/71/reviews?page=2>; rel="next"'},
                    )
                return httpx.Response(
                    200,
                    json=[
                        review(88, "CHANGES_REQUESTED", "2026-09-30T12:00:00Z"),
                        review(93, "PENDING", None),
                    ],
                )
            self.fail(f"Unexpected GitHub API path: {request.url.path}")
            return httpx.Response(500)

        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.GITHUB_PULL_REQUEST_REVIEWS_PER_PAGE", 2),
        ):
            records, marker = _github_pull_request_records(client, "example/engos", {})

        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertTrue(marker.payload["pull_request_inventory_complete"])
        self.assertEqual(1, len(records))
        decisions = records[0].payload["review_decisions"]
        self.assertTrue(records[0].payload["review_inventory_complete"])
        self.assertEqual(
            [
                {
                    "reviewer_identity_hash": hashlib.sha256(b"github-user:88").hexdigest(),
                    "state": "CHANGES_REQUESTED",
                    "submitted_at": "2026-09-30T12:00:00+00:00",
                },
                {
                    "reviewer_identity_hash": hashlib.sha256(b"github-user:92").hexdigest(),
                    "state": "COMMENTED",
                    "submitted_at": "2026-09-30T11:30:00+00:00",
                },
            ],
            decisions,
        )
        self.assertNotIn("reviewer-88-private-name", str(records))
        self.assertNotIn("private review body", str(records))
        self.assertNotIn("private PR body", str(records))

    def test_github_review_permission_failure_does_not_invalidate_pull_request_inventory(self) -> None:
        from app.integration_ingestion import _github_pull_request_records

        pull_request = {
            "id": 9302, "number": 72, "title": "PR remains countable", "state": "open",
            "user": {"id": 41, "login": "author"}, "assignees": [], "requested_reviewers": [],
            "created_at": "2026-09-30T10:00:00Z", "updated_at": "2026-09-30T12:00:00Z",
            "html_url": "https://github.com/example/engos/pull/72",
        }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/example/engos/pulls":
                return httpx.Response(200, json=[pull_request])
            if request.url.path.endswith("/reviews"):
                return httpx.Response(403, json={"message": "private permission detail"})
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records, marker = _github_pull_request_records(client, "example/engos", {})

        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertTrue(marker.payload["pull_request_inventory_complete"])
        self.assertEqual("completed", marker.payload["status"])
        self.assertEqual(1, len(records))
        self.assertFalse(records[0].payload["review_inventory_complete"])
        self.assertEqual([], records[0].payload["review_decisions"])
        self.assertIn("review decisions are unavailable", records[0].payload["review_availability_reason"].casefold())
        self.assertNotIn("private permission detail", str(records))

    def test_github_review_history_over_safety_limit_is_not_summarized_as_complete(self) -> None:
        from app.integration_ingestion import _github_pull_request_records

        pull_request = {
            "id": 9303, "number": 73, "title": "Bound review history", "state": "open",
            "user": {"id": 41, "login": "author"}, "assignees": [], "requested_reviewers": [],
            "created_at": "2026-09-30T10:00:00Z", "updated_at": "2026-09-30T12:00:00Z",
            "html_url": "https://github.com/example/engos/pull/73",
        }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/example/engos/pulls":
                return httpx.Response(200, json=[pull_request])
            if request.url.path.endswith("/reviews"):
                return httpx.Response(
                    200,
                    json=[{
                        "user": {"id": 88, "login": "reviewer"},
                        "state": "APPROVED",
                        "submitted_at": "2026-09-30T11:00:00Z",
                    }],
                    headers={"Link": '<https://api.github.com/repos/example/engos/pulls/73/reviews?page=2>; rel="next"'},
                )
            return httpx.Response(404)

        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.GITHUB_PULL_REQUEST_REVIEWS_PER_PAGE", 1),
            patch("app.integration_ingestion.MAX_GITHUB_PULL_REQUEST_REVIEWS_PER_PULL_REQUEST", 1),
        ):
            records, marker = _github_pull_request_records(client, "example/engos", {})

        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertTrue(marker.payload["pull_request_inventory_complete"])
        self.assertFalse(records[0].payload["review_inventory_complete"])
        self.assertEqual([], records[0].payload["review_decisions"])
        self.assertIn("safety limit", records[0].payload["review_availability_reason"])

    def test_github_pull_request_inventory_is_unavailable_without_read_permission(self) -> None:
        from app.integration_ingestion import _github_pull_request_records

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(403, json={"message": "private permission details"})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records, marker = _github_pull_request_records(
                client,
                "example/engos",
                {"Authorization": "Bearer test-only-token"},
            )

        self.assertEqual([], records)
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertEqual("unavailable", marker.payload["status"])
        self.assertFalse(marker.payload["pull_request_inventory_complete"])
        self.assertIn("Pull requests: read", marker.payload["availability_reason"])
        self.assertNotIn("private permission details", str(marker))

    def test_github_pull_request_inventory_marks_safety_cap_overflow_incomplete(self) -> None:
        from app.integration_ingestion import _github_pull_request_records

        def item(identity: int, number: int) -> dict[str, object]:
            return {
                "id": identity, "number": number, "title": f"Pull request {number}", "state": "open",
                "user": {"id": 41, "login": "author"}, "assignees": [], "requested_reviewers": [],
                "created_at": "2026-09-30T10:00:00Z", "updated_at": "2026-09-30T11:00:00Z",
                "html_url": f"https://github.com/example/engos/pull/{number}",
            }

        requested_pages: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requested_pages.append(request.url.params.get("page", "1"))
            return httpx.Response(
                200,
                json=[item(9101, 31), item(9102, 32)],
                headers={"Link": '<https://api.github.com/repos/example/engos/pulls?per_page=2&page=2>; rel="next"'},
            )

        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.GITHUB_PULL_REQUESTS_PER_PAGE", 2),
            patch("app.integration_ingestion.MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY", 2),
        ):
            records, marker = _github_pull_request_records(client, "example/engos", {})

        self.assertEqual(["1"], requested_pages)
        self.assertEqual(2, len(records))
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertFalse(marker.payload["pull_request_inventory_complete"])
        self.assertTrue(marker.payload["has_more"])
        self.assertEqual("incomplete", marker.payload["status"])

    def test_github_branch_inventory_marks_provider_overflow_incomplete(self) -> None:
        pending_report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"

        def respond(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path.endswith("/dependency-graph/sbom/generate-report"):
                return httpx.Response(201, json={"sbom_url": f"https://api.github.com/repos/example/engos/dependency-graph/sbom/fetch-report/{pending_report_id}"})
            if request.url.path.endswith(f"/dependency-graph/sbom/fetch-report/{pending_report_id}"):
                return httpx.Response(202)
            if request.url.path == "/repos/example/engos":
                return httpx.Response(200, json={"default_branch": "main"})
            if request.url.path.endswith("/rules/branches/main"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith(("/issues", "/pulls", "/releases")):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/deployments"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/environments"):
                return httpx.Response(403, json={"message": "permission unavailable"})
            if request.url.path.endswith("/branches"):
                page = int(request.url.params.get("page", "1"))
                branch_names = ["main", "feature/one"] if page == 1 else ["feature/two"]
                return httpx.Response(200, json=[
                    {"name": name, "commit": {"sha": f"{index + 1:x}" * 40}, "protected": False}
                    for index, name in enumerate(branch_names)
                ])
            if "/code-scanning/" in request.url.path:
                return httpx.Response(403, json={"message": "Code Scanning is not enabled"})
            if request.url.path.endswith("/secret-scanning/alerts"):
                return httpx.Response(404, json={"message": "Secret Scanning is unavailable"})
            if request.url.path.endswith("/dependabot/alerts"):
                return httpx.Response(200, json=[])
            self.fail(f"Unexpected GitHub API path: {request.url.path}")

        resource = SimpleNamespace(external_id="example/engos")
        credentials = {"personal_access_token": "test-only-token"}
        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            patch("app.integration_ingestion.GITHUB_BRANCHES_PER_PAGE", 2),
            patch("app.integration_ingestion.MAX_GITHUB_BRANCHES_PER_REPOSITORY", 2),
        ):
            records = _github_records(client, resource, credentials)

        marker = next(record for record in records if record.object_type == "repository_branch_sync")
        self.assertFalse(marker.payload["branch_inventory_complete"])
        self.assertEqual(2, len(marker.payload["branch_ids"]))
        self.assertEqual(3, marker.payload["branches_seen"])

    def test_jira_inventory_tracks_complete_blocker_labels_separately(self) -> None:
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        resource = SimpleNamespace(metadata_json={"key": "ENG"}, external_id="ENG", name="Eng Project", url=None)
        for labels, expected in [([], True), (["blocked", "other"], True), (None, False), (["blocked", 1], False), ("missing", False)]:
            def respond(request: httpx.Request) -> httpx.Response:
                if request.method == "POST" and request.url.path.endswith("/search/jql"):
                    self.assertIn("labels", json.loads(request.content)["fields"])
                    fields = {"issuetype": {"name": "Story"}, "status": {"name": "Open"}}
                    if labels != "missing": fields["labels"] = labels
                    return httpx.Response(200, json={"issues": [{"id": "101", "key": "ENG-101", "fields": fields}], "isLast": True})
                if request.method == "GET": return httpx.Response(200, json=[] if request.url.path.endswith("/field") else {"values": [], "isLast": True})
                return httpx.Response(200, json={"issueChangeLogs": []})
            with self.subTest(labels=labels), httpx.Client(transport=httpx.MockTransport(respond)) as client:
                records = _jira_records(client, SimpleNamespace(), resource, credentials)
                marker = next(record for record in records if record.object_type == "work_item_sync")
                self.assertTrue(marker.payload["work_item_inventory_complete"])
                self.assertIs(expected, marker.payload["jira_blocker_labels_complete"])

    def test_jira_sync_requests_and_normalizes_explicit_start_date(self) -> None:
        observed: dict[str, object] = {}

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/rest/api/3/field"):
                return httpx.Response(200, json=[{"id": "customfield_10015", "name": "Start date", "schema": {"type": "date"}}])
            if request.method == "POST" and request.url.path.endswith("/search/jql"):
                body = json.loads(request.content)
                observed["fields"] = body["fields"]
                return httpx.Response(200, json={"issues": [{
                "id": "101",
                "key": "ENG-101",
                "fields": {
                    "summary": "Schedule evidence export",
                    "issuetype": {"name": "Story"},
                    "created": "2026-09-01T08:00:00.000+0000",
                    "updated": "2026-09-10T08:00:00.000+0000",
                    "customfield_10015": "2026-09-15",
                    "duedate": "2026-10-01",
                    "assignee": {"displayName": "Story Owner", "emailAddress": "story-owner@example.test", "accountId": "jira-account-id"},
                    "issuelinks": [{"outwardIssue": {"key": "ENG-102"}, "type": {"name": "Relates"}}],
                },
                }], "isLast": True})
            if request.method == "GET":
                return httpx.Response(200, json={"values": [], "isLast": True})
            return httpx.Response(200, json={"issueChangeLogs": []})

        connection = SimpleNamespace()
        resource = SimpleNamespace(metadata_json={
            "key": "ENG",
            "_engos_incident_type_aliases": ["Story"],
            "_engos_post_incident_review_type_aliases": ["Postmortem"],
            "_engos_change_request_type_aliases": ["RFC"],
            "_engos_risk_type_aliases": ["Delivery Risk"],
            "_engos_workflow_phase_mapping": {"development": ["Open"], "done": ["Done"]},
        })
        credentials = {
            "base_url": "https://example.atlassian.net",
            "email": "sync@example.test",
            "api_token": "test-only-token",
        }
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, connection, resource, credentials)

        self.assertIn("startdate", observed["fields"])
        self.assertIn("customfield_10015", observed["fields"])
        work_item = next(record for record in records if record.object_type == "work_item")
        self.assertEqual("2026-09-15", work_item.payload["start_date"])
        self.assertEqual("2026-10-01", work_item.payload["due_date"])
        self.assertEqual(hashlib.sha256(b"story-owner@example.test").hexdigest(), work_item.payload["assignee_identity_hash"])
        self.assertEqual(hashlib.sha256(b"jira-user:jira-account-id").hexdigest(), work_item.payload["assignee_provider_identity_hash"])
        self.assertEqual(["ENG-102"], work_item.payload["linked_work_item_ids"])
        self.assertTrue(work_item.payload["linked_work_item_ids_complete"])
        expected_incident_fingerprint = calculate_incident_type_fingerprint(resource.metadata_json)
        self.assertEqual(expected_incident_fingerprint, work_item.payload["incident_type_classification_fingerprint"])
        expected_change_request_fingerprint = calculate_change_request_fingerprint(resource.metadata_json)
        self.assertEqual(expected_change_request_fingerprint, work_item.payload["change_request_classification_fingerprint"])
        expected_risk_fingerprint = calculate_risk_type_fingerprint(resource.metadata_json)
        self.assertEqual(expected_risk_fingerprint, work_item.payload["risk_type_classification_fingerprint"])
        self.assertNotIn("story-owner@example.test", str(work_item.payload))
        self.assertNotIn("jira-account-id", str(work_item.payload))
        self.assertEqual("2026-09-01T08:00:00+00:00", work_item.source_created_at.isoformat())
        self.assertEqual("completed", next(record for record in records if record.object_type == "release_sync").payload["status"])
        inventory = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual(["ENG-101"], inventory.payload["work_item_ids"])
        self.assertTrue(inventory.payload["work_item_inventory_complete"])
        self.assertEqual(expected_incident_fingerprint, inventory.payload["incident_type_classification_fingerprint"])
        self.assertEqual(expected_change_request_fingerprint, inventory.payload["change_request_classification_fingerprint"])
        self.assertEqual(expected_risk_fingerprint, inventory.payload["risk_type_classification_fingerprint"])

    def test_jira_mapped_test_case_type_creates_assignment_inventory_with_hashed_identity(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.method == "POST" and request.url.path.endswith("/search/jql"):
                return httpx.Response(200, json={"issues": [{
                    "id": "102",
                    "key": "ENG-102",
                    "fields": {
                        "summary": "Validate payment retry",
                        "issuetype": {"name": "QA Test"},
                        "status": {"name": "Open"},
                        "assignee": {"displayName": "QA Owner", "accountId": "private-jira-account"},
                    },
                }], "isLast": True})
            if request.method == "GET":
                return httpx.Response(200, json={"values": [], "isLast": True})
            return httpx.Response(200, json={"issueChangeLogs": []})

        resource = SimpleNamespace(
            metadata_json={"key": "ENG", "_engos_test_case_type_aliases": ["QA Test"]},
            external_id="ENG",
            name="Eng Project",
        )
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, SimpleNamespace(), resource, credentials)

        test_case = next(record for record in records if record.object_type == "test_case")
        marker = next(record for record in records if record.object_type == "jira_test_case_sync")
        self.assertEqual("ENG-102", test_case.external_id)
        self.assertEqual("jira", test_case.payload["source"])
        self.assertEqual("Open", test_case.payload["status"])
        self.assertEqual(hashlib.sha256(b"jira-user:private-jira-account").hexdigest(), test_case.payload["assignee_provider_identity_hash"])
        self.assertNotIn("private-jira-account", str(test_case.payload))
        self.assertEqual(["ENG-102"], marker.payload["test_case_ids"])
        self.assertTrue(marker.payload["test_case_inventory_complete"])
        self.assertEqual(calculate_test_case_type_fingerprint(resource.metadata_json), marker.payload["type_classification_fingerprint"])
        work_item_inventory = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual(calculate_story_classification_fingerprint(resource.metadata_json), work_item_inventory.payload["story_classification_fingerprint"])

    def test_jira_search_with_another_page_marks_work_item_inventory_incomplete(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.method == "POST" and request.url.path.endswith("/search/jql"):
                return httpx.Response(200, json={
                    "issues": [{"id": "102", "key": "ENG-102", "fields": {"issuetype": {"name": "Bug"}, "status": {"name": "Open"}}}],
                    "isLast": False,
                    "nextPageToken": "next-page",
                })
            if request.method == "GET":
                return httpx.Response(200, json={"values": [], "isLast": True})
            return httpx.Response(200, json={"issueChangeLogs": []})

        resource = SimpleNamespace(metadata_json={"key": "ENG"}, external_id="ENG")
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, SimpleNamespace(), resource, credentials)

        marker = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual("partial", marker.payload["status"])
        self.assertFalse(marker.payload["work_item_inventory_complete"])

    def test_jira_sync_ingests_paginated_status_and_due_date_transitions_without_actor_data(self) -> None:
        observed_bodies: list[dict[str, object]] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/search/jql"):
                return httpx.Response(200, json={"issues": [{"id": "101", "key": "ENG-101", "fields": {"summary": "Ship evidence export"}}]})
            if request.method == "GET":
                return httpx.Response(200, json={"values": [], "isLast": True})
            body = json.loads(request.content)
            observed_bodies.append(body)
            if body.get("nextPageToken"):
                return httpx.Response(200, json={"issueChangeLogs": [{
                    "issueId": "101",
                    "changeHistories": [{
                        "id": "history-done",
                        "created": "2026-09-03T08:00:00.000+0000",
                        "author": {"displayName": "Private Jira User", "emailAddress": "private@example.test"},
                        "items": [
                            {"field": "status", "fieldId": "status", "fromString": "In Progress", "toString": "Done"},
                            {"field": "Due Date", "fieldId": "duedate", "fromString": "2026-09-05 00:00:00.0", "toString": "2026-09-07 00:00:00.0"},
                        ],
                    }],
                }]})
            return httpx.Response(200, json={
                "issueChangeLogs": [{
                    "issueId": "101",
                    "changeHistories": [{
                        "id": "history-start",
                        "created": "2026-09-01T08:00:00.000+0000",
                        "author": {"displayName": "Private Jira User", "emailAddress": "private@example.test"},
                        "items": [{"field": "status", "fieldId": "status", "fromString": "To Do", "toString": "In Progress"}],
                    }],
                }],
                "nextPageToken": "opaque-next-page",
            })

        connection = SimpleNamespace()
        resource = SimpleNamespace(metadata_json={"key": "ENG"}, external_id="ENG")
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, connection, resource, credentials)

        self.assertEqual(2, len(observed_bodies))
        self.assertEqual(["status", "duedate"], observed_bodies[0]["fieldIds"])
        self.assertEqual(["101"], observed_bodies[0]["issueIdsOrKeys"])
        self.assertEqual("opaque-next-page", observed_bodies[1]["nextPageToken"])
        transitions = [record for record in records if record.object_type == "work_item_transition"]
        self.assertEqual(2, len(transitions))
        self.assertEqual({"In Progress", "Done"}, {record.payload["to_status"] for record in transitions})
        self.assertEqual({"ENG-101"}, {record.payload["work_item_id"] for record in transitions})
        due_date_transitions = [record for record in records if record.object_type == "work_item_due_date_transition"]
        self.assertEqual(1, len(due_date_transitions))
        self.assertEqual("2026-09-05", due_date_transitions[0].payload["from_due_date"])
        self.assertEqual("2026-09-07", due_date_transitions[0].payload["to_due_date"])
        self.assertEqual("ENG-101", due_date_transitions[0].payload["work_item_id"])
        self.assertEqual(
            {"2026-09-01T08:00:00+00:00", "2026-09-03T08:00:00+00:00"},
            {record.source_created_at.isoformat() for record in transitions},
        )
        marker = next(record for record in records if record.object_type == "work_item_history_sync")
        self.assertEqual({"source": "jira", "status": "completed", "events_seen": 3, "issues_seen": 1, "due_date_history_complete": True}, marker.payload)
        self.assertNotIn("Private Jira User", str(records))
        self.assertNotIn("private@example.test", str(records))
        self.assertNotIn("opaque-next-page", str(records))

    def test_jira_status_history_failure_does_not_discard_work_items(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/search/jql"):
                return httpx.Response(200, json={"issues": [{"id": "101", "key": "ENG-101", "fields": {"summary": "Retain Jira issue"}}]})
            if request.method == "GET":
                return httpx.Response(200, json={"values": [], "isLast": True})
            return httpx.Response(403, json={"error": "private permission details"})

        resource = SimpleNamespace(metadata_json={"key": "ENG"}, external_id="ENG")
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, SimpleNamespace(), resource, credentials)

        self.assertTrue(any(record.object_type == "work_item" for record in records))
        marker = next(record for record in records if record.object_type == "work_item_history_sync")
        self.assertEqual("unavailable", marker.payload["status"])
        self.assertEqual("invalid_credentials", marker.payload["error_code"])
        self.assertNotIn("private permission details", str(records))

    def test_ado_pull_request_inventory_paginates_and_omits_reviewer_identities(self) -> None:
        observed: list[httpx.Request] = []
        first_repository_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        second_repository_id = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"

        def pull_request(pull_request_id: int, repository_id: str, title: str, reviewers: list[dict[str, object]]) -> dict[str, object]:
            return {
                "pullRequestId": pull_request_id,
                "status": "active",
                "title": title,
                "isDraft": False,
                "creationDate": "2026-09-29T08:00:00Z",
                "repository": {"id": repository_id, "name": f"repo-{pull_request_id}"},
                "reviewers": reviewers,
                "_links": {"web": {"href": f"https://dev.azure.com/example/project/_git/repo-{pull_request_id}/pullrequest/{pull_request_id}"}},
            }

        pages = {
            0: [pull_request(101, first_repository_id, "Secure access flow", [{
                "id": "private-reviewer-id",
                "displayName": "Private ADO Reviewer",
                "uniqueName": "private-reviewer@example.test",
                "vote": 10,
            }])],
            1: [{**pull_request(202, second_repository_id, "Improve audit export", []), "_links": {}}],
            2: [],
        }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": []})
            if request.url.path.endswith("/_apis/git/pullrequests"):
                observed.append(request)
                return httpx.Response(200, json={"count": len(pages.get(int(request.url.params["$skip"]), [])), "value": pages.get(int(request.url.params["$skip"]), [])})
            self.fail(f"Unexpected Azure DevOps pull-request request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client, patch(
            "app.integration_ingestion.MAX_AZURE_DEVOPS_PULL_REQUESTS_PER_PROJECT", 2
        ), patch("app.integration_ingestion.ADO_PULL_REQUESTS_PER_PAGE", 1):
            records = _ado_records(
                client,
                SimpleNamespace(external_id="project-guid", name="EngOS", url="https://dev.azure.com/example/project"),
                {"organization_url": "https://dev.azure.com/example", "access_token": "test-only-token"},
            )

        marker = next(record for record in records if record.object_type == "ado_pull_request_sync")
        pull_requests = [record for record in records if record.object_type == "pull_request"]
        self.assertTrue(marker.payload["pull_request_inventory_complete"])
        self.assertEqual("completed", marker.payload["status"])
        self.assertEqual([f"{first_repository_id}:101", f"{second_repository_id}:202"], marker.payload["pull_request_ids"])
        self.assertEqual(["0", "1", "2"], [request.url.params["$skip"] for request in observed])
        self.assertTrue(all(request.url.params["searchCriteria.status"] == "active" for request in observed))
        self.assertEqual("https://dev.azure.com/example/project/_git/repo-101/pullrequest/101", pull_requests[0].external_url)
        self.assertEqual(f"https://dev.azure.com/example/project-guid/_git/{second_repository_id}/pullrequest/202", pull_requests[1].external_url)
        self.assertTrue(all(request.headers.get("Authorization") == "Bearer test-only-token" for request in observed))
        self.assertEqual({"approved": 1, "approved_with_suggestions": 0, "no_vote": 0, "waiting_for_author": 0, "rejected": 0}, pull_requests[0].payload["review_vote_counts"])
        self.assertTrue(pull_requests[1].payload["review_inventory_complete"])
        self.assertNotIn("Private ADO Reviewer", str(records))
        self.assertNotIn("private-reviewer@example.test", str(records))
        self.assertNotIn("private-reviewer-id", str(records))
        self.assertNotIn("test-only-token", str(records))

    def test_ado_pull_request_fallback_is_limited_to_trusted_cloud_organizations(self) -> None:
        from app.integration_ingestion import _ado_pull_request_records
        repository_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"value": [{"pullRequestId": 7, "status": "active", "title": "Test PR",
                "repository": {"id": repository_id, "name": "Test repo"}, "reviewers": [],
                "_links": {"web": {"href": "https://evil.example/review"}}}]})
        resource = SimpleNamespace(name="Test project")
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records, _ = _ado_pull_request_records(client, "https://dev.azure.com/example", "project-guid", None, resource)
            self.assertEqual(f"https://dev.azure.com/example/project-guid/_git/{repository_id}/pullrequest/7", records[0].external_url)
            records, _ = _ado_pull_request_records(client, "https://evil.example/example", "project-guid", None, resource)
            self.assertIsNone(records[0].external_url)

    def test_ado_pull_request_permission_failure_preserves_work_item_sync(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": [{"id": 501}]})
            if request.url.path.endswith("/_apis/wit/workitems"):
                return httpx.Response(200, json={"value": [{"id": 501, "fields": {
                    "System.Title": "Keep work-item sync available",
                    "System.WorkItemType": "User Story",
                    "System.State": "Active",
                }}]})
            if request.url.path.endswith("/updates"):
                return httpx.Response(200, json={"count": 0, "value": []})
            if request.url.path.endswith("/_apis/git/pullrequests"):
                return httpx.Response(403, json={"message": "private provider permission details"})
            self.fail(f"Unexpected Azure DevOps request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _ado_records(
                client,
                SimpleNamespace(external_id="project-guid", name="EngOS", url=None),
                {"organization_url": "https://dev.azure.com/example", "access_token": "test-only-token"},
            )

        self.assertTrue(any(record.object_type == "work_item" for record in records))
        work_item_marker = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual("completed", work_item_marker.payload["status"])
        pull_request_marker = next(record for record in records if record.object_type == "ado_pull_request_sync")
        self.assertEqual("unavailable", pull_request_marker.payload["status"])
        self.assertFalse(pull_request_marker.payload["pull_request_inventory_complete"])
        self.assertIn("reconnect", pull_request_marker.payload["availability_reason"].lower())
        self.assertNotIn("PAT", pull_request_marker.payload["availability_reason"])
        self.assertNotIn("private provider permission details", str(records))

    def test_ado_pull_request_rate_limit_does_not_request_reconsent(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": []})
            if request.url.path.endswith("/_apis/git/pullrequests"):
                return httpx.Response(429, json={"message": "private provider details"})
            self.fail(f"Unexpected Azure DevOps request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _ado_records(
                client,
                SimpleNamespace(external_id="project-guid", name="EngOS", url=None),
                {"organization_url": "https://dev.azure.com/example", "access_token": "test-only-token"},
            )

        marker = next(record for record in records if record.object_type == "ado_pull_request_sync")
        self.assertEqual("unavailable", marker.payload["status"])
        self.assertFalse(marker.payload["pull_request_inventory_complete"])
        self.assertIn("retry", marker.payload["availability_reason"].lower())
        self.assertNotIn("reconnect", marker.payload["availability_reason"].lower())
        self.assertNotIn("private provider details", str(records))

    def test_ado_pull_request_inventory_marks_safety_cap_overflow_incomplete(self) -> None:
        repository_id = "cccccccc-cccc-cccc-cccc-cccccccccccc"

        def request_item(pull_request_id: int) -> dict[str, object]:
            return {
                "pullRequestId": pull_request_id,
                "status": "active",
                "title": f"Pull request {pull_request_id}",
                "repository": {"id": repository_id, "name": "engos"},
                "reviewers": [],
            }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": []})
            if request.url.path.endswith("/_apis/git/pullrequests"):
                item_id = 601 if request.url.params["$skip"] == "0" else 602
                return httpx.Response(200, json={"count": 1, "value": [request_item(item_id)]})
            self.fail(f"Unexpected Azure DevOps overflow request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(respond)) as client, patch(
            "app.integration_ingestion.MAX_AZURE_DEVOPS_PULL_REQUESTS_PER_PROJECT", 1
        ), patch("app.integration_ingestion.ADO_PULL_REQUESTS_PER_PAGE", 1):
            records = _ado_records(
                client,
                SimpleNamespace(external_id="project-guid", name="EngOS", url=None),
                {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"},
            )

        marker = next(record for record in records if record.object_type == "ado_pull_request_sync")
        self.assertFalse(marker.payload["pull_request_inventory_complete"])
        self.assertEqual("incomplete", marker.payload["status"])
        self.assertTrue(marker.payload["has_more"])
        self.assertEqual([f"{repository_id}:601"], marker.payload["pull_request_ids"])
        self.assertIn("safety limit", marker.payload["availability_reason"])

    def test_ado_sync_ingests_bounded_state_updates_without_identity_data(self) -> None:
        observed: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            observed.append(request)
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": [{"id": 101}]})
            if request.url.path.endswith("/_apis/wit/workitems"):
                return httpx.Response(200, json={"value": [{
                    "id": 101,
                    "fields": {
                        "System.Title": "Ship evidence export",
                        "System.CreatedDate": "2026-09-01T08:00:00.000Z",
                        "System.ChangedDate": "2026-09-03T08:00:00.000Z",
                        "Microsoft.VSTS.Scheduling.TargetDate": "2026-09-07",
                    },
                    "_links": {"html": {"href": "https://dev.azure.com/example/project/_workitems/edit/101"}},
                }]})
            if request.url.path.endswith("/updates"):
                return httpx.Response(200, json={"count": 3, "value": [
                    {
                        "workItemId": 101, "rev": 1, "revisedDate": "2026-09-01T08:00:00.000Z",
                        "fields": {
                            "System.State": {"newValue": "New"},
                            "System.ChangedDate": {"newValue": "2026-09-01T07:00:00.000Z"},
                            "System.CreatedDate": {"newValue": "2026-09-01T07:00:00.000Z"},
                        },
                    },
                    {
                        "workItemId": 101, "rev": 2, "revisedDate": "2026-09-01T08:00:00.000Z",
                        "revisedBy": {"displayName": "Private ADO User", "uniqueName": "private@example.test"},
                        "fields": {"System.State": {"oldValue": "New", "newValue": "Active"}, "System.History": {"newValue": "Private update detail"}},
                    },
                    {
                        "workItemId": 101, "rev": 3, "revisedDate": "9999-01-01T00:00:00Z",
                        "fields": {
                            "System.ChangedDate": {"newValue": "2026-09-03T08:00:00.000Z"},
                            "System.State": {"oldValue": "Active", "newValue": "Closed"},
                            "Microsoft.VSTS.Scheduling.TargetDate": {"oldValue": "2026-09-05", "newValue": "2026-09-07"},
                        },
                    },
                ]})
            return httpx.Response(404, json={})

        resource = SimpleNamespace(
            external_id="project-guid",
            metadata_json={"_engos_risk_type_aliases": ["Delivery Risk"]},
        )
        credentials = {
            "organization_url": "https://dev.azure.com/example",
            "personal_access_token": "test-only-token",
        }
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _ado_records(client, resource, credentials)

        history_request = next(request for request in observed if request.url.path.endswith("/updates"))
        self.assertEqual("7.1", history_request.url.params["api-version"])
        self.assertEqual("100", history_request.url.params["$top"])
        transitions = [record for record in records if record.object_type == "work_item_transition"]
        initial = next(record for record in transitions if record.payload.get("initial_state"))
        self.assertEqual("2026-09-01T07:00:00+00:00", initial.payload["changed_at"])
        self.assertEqual("", initial.payload["from_status"])
        transitions = [record for record in transitions if not record.payload.get("initial_state")]
        self.assertEqual(2, len(transitions))
        self.assertEqual({"Active", "Closed"}, {record.payload["to_status"] for record in transitions})
        self.assertTrue(all(record.payload["source"] == "azure_devops" for record in transitions))
        self.assertEqual("2026-09-01T08:00:00+00:00", transitions[0].payload["changed_at"])
        self.assertEqual("2026-09-03T08:00:00+00:00", transitions[1].payload["changed_at"])
        due_date_transitions = [record for record in records if record.object_type == "work_item_due_date_transition"]
        self.assertEqual(1, len(due_date_transitions))
        self.assertEqual("2026-09-05", due_date_transitions[0].payload["from_due_date"])
        self.assertEqual("2026-09-07", due_date_transitions[0].payload["to_due_date"])
        self.assertEqual("101", due_date_transitions[0].payload["work_item_id"])
        marker = next(record for record in records if record.object_type == "work_item_history_sync")
        self.assertEqual("completed", marker.payload["status"])
        self.assertEqual(["101"], marker.payload["complete_work_item_ids"])
        self.assertTrue(marker.payload["due_date_history_complete"])
        self.assertNotIn("Private ADO User", str(records))
        self.assertNotIn("private@example.test", str(records))
        self.assertNotIn("Private update detail", str(records))
        expected_risk_fingerprint = calculate_risk_type_fingerprint(resource.metadata_json)
        work_item = next(record for record in records if record.object_type == "work_item")
        inventory = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual(expected_risk_fingerprint, work_item.payload["risk_type_classification_fingerprint"])
        self.assertEqual(expected_risk_fingerprint, inventory.payload["risk_type_classification_fingerprint"])

    def test_ado_sync_normalizes_test_case_assignment_and_inventory_completeness(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": [{"id": 201}, {"id": 202}]})
            if request.url.path.endswith("/_apis/wit/workitems"):
                return httpx.Response(200, json={"value": [
                    {
                        "id": 201,
                        "fields": {
                            "System.Title": "Login behavior test",
                            "System.WorkItemType": "Test Case",
                            "System.State": "Ready",
                            "System.AssignedTo": {"id": "ado-user-id", "displayName": "QA Owner", "uniqueName": "qa@example.test"},
                            "System.CreatedDate": "2026-09-29T08:00:00.000Z",
                            "System.ChangedDate": "2026-10-01T08:00:00.000Z",
                            "Microsoft.VSTS.TCM.AutomationStatus": "Automated",
                            "Microsoft.VSTS.TCM.Steps": "private step content",
                        },
                        "_links": {"html": {"href": "https://dev.azure.com/example/project/_workitems/edit/201"}},
                    },
                    {
                        "id": 202,
                        "fields": {"System.Title": "User story", "System.WorkItemType": "User Story"},
                    },
                ]})
            if request.url.path.endswith("/updates"):
                return httpx.Response(200, json={"count": 0, "value": []})
            if request.url.path.endswith("/_apis/git/pullrequests"):
                return httpx.Response(200, json={"count": 0, "value": []})
            self.fail(f"Unexpected Azure DevOps test-case request: {request.url}")

        resource = SimpleNamespace(external_id="project-guid", name="EngOS", url="https://dev.azure.com/example/project")
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _ado_records(client, resource, credentials)

        test_cases = [record for record in records if record.object_type == "test_case"]
        self.assertEqual(1, len(test_cases))
        self.assertEqual("201", test_cases[0].external_id)
        self.assertEqual("Ready", test_cases[0].payload["status"])
        self.assertEqual("QA Owner", test_cases[0].payload["assignee"])
        self.assertEqual(hashlib.sha256(b"qa@example.test").hexdigest(), test_cases[0].payload["assignee_identity_hash"])
        self.assertEqual(hashlib.sha256(b"azure_devops-user:ado-user-id").hexdigest(), test_cases[0].payload["assignee_provider_identity_hash"])
        self.assertNotIn("qa@example.test", str(test_cases[0].payload))
        self.assertNotIn("ado-user-id", str(test_cases[0].payload))
        self.assertNotIn("private step content", str(test_cases[0].payload))
        marker = next(record for record in records if record.object_type == "ado_test_case_sync")
        self.assertEqual("completed", marker.payload["status"])
        self.assertTrue(marker.payload["test_case_inventory_complete"])
        self.assertEqual(["201"], marker.payload["test_case_ids"])
        work_item_inventory = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual(["201", "202"], work_item_inventory.payload["work_item_ids"])
        self.assertTrue(work_item_inventory.payload["work_item_inventory_complete"])
        self.assertEqual(calculate_story_classification_fingerprint(None), work_item_inventory.payload["story_classification_fingerprint"])
        assigned_work_item = next(record for record in records if record.object_type == "work_item" and record.external_id == "201")
        self.assertEqual(hashlib.sha256(b"qa@example.test").hexdigest(), assigned_work_item.payload["assignee_identity_hash"])
        self.assertEqual(hashlib.sha256(b"azure_devops-user:ado-user-id").hexdigest(), assigned_work_item.payload["assignee_provider_identity_hash"])
        self.assertNotIn("qa@example.test", str(records))

    def test_jira_incident_service_mapping_retains_only_the_configured_field_for_mapped_incidents(self) -> None:
        metadata = {
            "key": "ENG",
            "_engos_incident_type_aliases": ["Production Incident"],
            "_engos_incident_service_field": "customfield_12345",
        }
        search_fields: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.method == "POST" and request.url.path.endswith("/search/jql"):
                body = json.loads(request.content)
                search_fields.extend(body["fields"])
                return httpx.Response(200, json={
                    "issues": [
                        {"id": "801", "key": "ENG-801", "fields": {
                            "summary": "Checkout outage", "issuetype": {"name": "Production Incident"},
                            "status": {"name": "Resolved"}, "customfield_12345": "checkout-api",
                        }},
                        {"id": "802", "key": "ENG-802", "fields": {
                            "summary": "Routine change", "issuetype": {"name": "Task"},
                            "status": {"name": "Done"}, "customfield_12345": "must-not-be-retained",
                        }},
                    ],
                    "isLast": True,
                })
            return httpx.Response(200, json={"values": [], "isLast": True})

        resource = SimpleNamespace(metadata_json=metadata, external_id="ENG", name="Eng Project")
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, SimpleNamespace(), resource, credentials)

        incident = next(record for record in records if record.object_type == "work_item" and record.external_id == "ENG-801")
        routine = next(record for record in records if record.object_type == "work_item" and record.external_id == "ENG-802")
        marker = next(record for record in records if record.object_type == "work_item_sync")
        self.assertIn("customfield_12345", search_fields)
        self.assertEqual("checkout-api", incident.payload["service_identity"])
        self.assertEqual(calculate_incident_service_field_fingerprint(metadata), incident.payload["incident_service_field_fingerprint"])
        self.assertEqual(incident.payload["incident_service_field_fingerprint"], marker.payload["incident_service_field_fingerprint"])
        self.assertNotIn("service_identity", routine.payload)
        self.assertNotIn("must-not-be-retained", str(routine.payload))

    def test_ado_incident_service_mapping_retains_only_the_configured_field_for_mapped_incidents(self) -> None:
        metadata = {
            "_engos_incident_type_aliases": ["Production Incident"],
            "_engos_incident_service_field": "Custom.ServiceName",
        }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": [{"id": 811}, {"id": 812}]})
            if request.url.path.endswith("/_apis/wit/workitems"):
                return httpx.Response(200, json={"value": [
                    {"id": 811, "fields": {
                        "System.Title": "Checkout outage", "System.WorkItemType": "Production Incident",
                        "System.State": "Resolved", "Custom.ServiceName": "checkout-api",
                    }},
                    {"id": 812, "fields": {
                        "System.Title": "Routine change", "System.WorkItemType": "Task",
                        "System.State": "Done", "Custom.ServiceName": "must-not-be-retained",
                    }},
                ]})
            return httpx.Response(200, json={"count": 0, "value": []})

        resource = SimpleNamespace(
            external_id="project-guid", name="EngOS", url="https://dev.azure.com/example/project", metadata_json=metadata,
        )
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _ado_records(client, resource, credentials)

        incident = next(record for record in records if record.object_type == "work_item" and record.external_id == "811")
        routine = next(record for record in records if record.object_type == "work_item" and record.external_id == "812")
        marker = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual("checkout-api", incident.payload["service_identity"])
        self.assertEqual(calculate_incident_service_field_fingerprint(metadata), incident.payload["incident_service_field_fingerprint"])
        self.assertEqual(incident.payload["incident_service_field_fingerprint"], marker.payload["incident_service_field_fingerprint"])
        self.assertNotIn("service_identity", routine.payload)
        self.assertNotIn("must-not-be-retained", str(routine.payload))

    def test_ado_sync_persists_direct_incident_review_links_and_mapping_fingerprints(self) -> None:
        metadata = {
            "_engos_incident_type_aliases": ["Production Incident"],
            "_engos_post_incident_review_type_aliases": ["Post-incident Review"],
            "_engos_incident_lifecycle_state_mapping": {
                "started": ["Active"], "restored": ["Closed"],
            },
            "_engos_change_request_type_aliases": ["RFC"],
            "_engos_workflow_phase_mapping": {"development": ["Active"], "done": ["Closed"]},
        }

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": [{"id": 301}, {"id": 302}]})
            if request.url.path.endswith("/_apis/wit/workitems"):
                return httpx.Response(200, json={"value": [
                    {
                        "id": 301,
                        "fields": {
                            "System.Title": "Checkout latency incident",
                            "System.WorkItemType": "Production Incident",
                            "System.State": "Active",
                        },
                        "relations": [{
                            "rel": "System.LinkTypes.Related",
                            "url": "https://dev.azure.com/example/project/_apis/wit/workitems/302?api-version=7.1",
                            "attributes": {"comment": "private link annotation must not be retained"},
                        }],
                    },
                    {
                        "id": 302,
                        "fields": {
                            "System.Title": "Checkout post-incident review",
                            "System.WorkItemType": "Post-incident Review",
                            "System.State": "Closed",
                        },
                        "relations": [],
                    },
                ]})
            if request.url.path.endswith("/updates"):
                return httpx.Response(200, json={"count": 0, "value": []})
            if request.url.path.endswith("/_apis/git/pullrequests"):
                return httpx.Response(200, json={"count": 0, "value": []})
            self.fail(f"Unexpected incident work-item request: {request.url}")

        resource = SimpleNamespace(
            external_id="project-guid", name="EngOS", url="https://dev.azure.com/example/project",
            metadata_json=metadata,
        )
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _ado_records(client, resource, credentials)

        fingerprint = calculate_incident_type_fingerprint(metadata)
        lifecycle_fingerprint = calculate_incident_lifecycle_fingerprint(metadata)
        incident = next(record for record in records if record.object_type == "work_item" and record.external_id == "301")
        self.assertEqual(["302"], incident.payload["linked_work_item_ids"])
        self.assertTrue(incident.payload["linked_work_item_ids_complete"])
        self.assertEqual(fingerprint, incident.payload["incident_type_classification_fingerprint"])
        self.assertEqual(lifecycle_fingerprint, incident.payload["incident_lifecycle_classification_fingerprint"])
        change_request_fingerprint = calculate_change_request_fingerprint(metadata)
        self.assertEqual(change_request_fingerprint, incident.payload["change_request_classification_fingerprint"])
        marker = next(record for record in records if record.object_type == "work_item_sync")
        self.assertEqual(fingerprint, marker.payload["incident_type_classification_fingerprint"])
        self.assertEqual(lifecycle_fingerprint, marker.payload["incident_lifecycle_classification_fingerprint"])
        self.assertEqual(change_request_fingerprint, marker.payload["change_request_classification_fingerprint"])
        self.assertTrue(marker.payload["work_item_inventory_complete"])
        self.assertNotIn("private link annotation", str(records))

    def test_ado_test_case_inventory_marks_a_truncated_work_item_list_incomplete(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": [{"id": 301}]})
            if request.url.path.endswith("/_apis/wit/workitems"):
                return httpx.Response(200, json={"value": [{"id": 301, "fields": {"System.Title": "Bounded test", "System.WorkItemType": "Test Case", "System.State": "Ready"}}]})
            if request.url.path.endswith("/updates"):
                return httpx.Response(200, json={"count": 0, "value": []})
            if request.url.path.endswith("/_apis/git/pullrequests"):
                return httpx.Response(200, json={"count": 0, "value": []})
            self.fail(f"Unexpected Azure DevOps bounded-inventory request: {request.url}")

        resource = SimpleNamespace(external_id="project-guid", name="EngOS", url=None)
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client, patch("app.integration_ingestion.MAX_RECORDS_PER_RESOURCE", 1):
            records = _ado_records(client, resource, credentials)

        marker = next(record for record in records if record.object_type == "ado_test_case_sync")
        self.assertFalse(marker.payload["test_case_inventory_complete"])
        work_item_inventory = next(record for record in records if record.object_type == "work_item_sync")
        self.assertFalse(work_item_inventory.payload["work_item_inventory_complete"])

    def test_ado_history_sampling_is_explicit_when_project_exceeds_issue_limit(self) -> None:
        history_requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/wit/wiql"):
                return httpx.Response(200, json={"workItems": [{"id": issue_id} for issue_id in range(101, 131)]})
            if request.url.path.endswith("/_apis/wit/workitems"):
                ids = [int(value) for value in request.url.params["ids"].split(",")]
                return httpx.Response(200, json={"value": [{"id": issue_id, "fields": {"System.Title": f"Work item {issue_id}"}} for issue_id in ids]})
            if request.url.path.endswith("/updates"):
                history_requests.append(request)
                return httpx.Response(200, json={"count": 0, "value": []})
            return httpx.Response(404, json={})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _ado_records(
                client,
                SimpleNamespace(external_id="project-guid"),
                {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"},
            )

        marker = next(record for record in records if record.object_type == "work_item_history_sync")
        self.assertEqual("partial", marker.payload["status"])
        self.assertEqual(30, marker.payload["candidate_issues_seen"])
        self.assertEqual(25, marker.payload["issues_seen"])
        self.assertEqual(5, marker.payload["incomplete_issues"])
        self.assertEqual(25, len(history_requests))

    def test_ado_history_record_limit_preserves_bounded_transitions(self) -> None:
        class ClientStub:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        records = [
            IngestedRecord("work_item_transition", str(index), "status change", None, {})
            for index in range(2_601)
        ]
        with patch("app.integration_ingestion.httpx.Client", return_value=ClientStub()), patch(
            "app.integration_ingestion._ado_records", return_value=records
        ):
            synced = fetch_selected_records(
                SimpleNamespace(provider="azure_devops"),
                [SimpleNamespace(id="ado-resource", resource_type="ado_project")],
                {},
            )

        self.assertEqual(2_601, len(synced["ado-resource"]))

    def test_jira_sync_ingests_bounded_explicit_version_release_dates(self) -> None:
        observed: dict[str, object] = {}

        def respond(request: httpx.Request) -> httpx.Response:
            observed[request.method] = request.url
            if request.method == "POST":
                return httpx.Response(200, json={"issues": []})
            observed["version_params"] = dict(request.url.params)
            return httpx.Response(200, json={"values": [
                {
                    "id": "41", "name": "Future launch", "released": False,
                    "releaseDate": "2099-04-10", "releaseDateSet": True,
                    "description": "do not persist private version notes",
                },
                {"id": "42", "name": "Unscheduled", "released": False, "releaseDateSet": False},
                {"id": "43", "name": "Past release", "released": True, "releaseDate": "2026-03-11", "releaseDateSet": True},
            ], "isLast": True})

        connection = SimpleNamespace()
        resource = SimpleNamespace(metadata_json={"key": "ENG"}, external_id="ENG")
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, connection, resource, credentials)

        self.assertIn("POST", observed)
        self.assertIn("GET", observed)
        self.assertTrue(str(observed["GET"]).endswith("/rest/api/3/project/ENG/version?startAt=0&maxResults=100"))
        self.assertEqual({"startAt": "0", "maxResults": "100"}, observed["version_params"])
        releases = [record for record in records if record.object_type == "release"]
        self.assertEqual(3, len(releases))
        future, unscheduled, released = releases
        self.assertEqual("41", future.external_id)
        self.assertEqual("2099-04-10T00:00:00+00:00", future.payload["planned_at"])
        self.assertFalse(future.payload["released"])
        self.assertNotIn("planned_at", unscheduled.payload)
        self.assertNotIn("planned_at", released.payload)
        self.assertNotIn("do not persist private version notes", str(records))
        sync = next(record for record in records if record.object_type == "release_sync")
        self.assertEqual("jira", sync.payload["source"])
        self.assertEqual("completed", sync.payload["status"])
        self.assertEqual(3, sync.payload["records_seen"])
        self.assertTrue(sync.payload["inventory_complete"])
        self.assertEqual(["41", "42", "43"], sync.payload["release_ids"])

    def test_jira_release_inventory_marks_unfetched_pages_incomplete(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                return httpx.Response(200, json={"issues": []})
            return httpx.Response(200, json={
                "values": [{"id": "41", "name": "First version", "released": True}],
                "startAt": 0,
                "maxResults": 100,
                "total": 2,
                "isLast": False,
            })

        connection = SimpleNamespace()
        resource = SimpleNamespace(metadata_json={"key": "ENG"}, external_id="ENG")
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, connection, resource, credentials)

        sync = next(record for record in records if record.object_type == "release_sync")
        self.assertEqual("partial", sync.payload["status"])
        self.assertFalse(sync.payload["inventory_complete"])
        self.assertEqual(["41"], sync.payload["release_ids"])
        self.assertEqual(2, sync.payload["provider_total_count"])

    def test_jira_version_inventory_failure_does_not_discard_work_items(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                return httpx.Response(200, json={"issues": [{"id": "101", "key": "ENG-101", "fields": {"summary": "Retain this work item"}}]})
            return httpx.Response(403, json={"error": "permission details must not be stored"})

        connection = SimpleNamespace()
        resource = SimpleNamespace(metadata_json={"key": "ENG"}, external_id="ENG")
        credentials = {"base_url": "https://example.atlassian.net", "email": "sync@example.test", "api_token": "test-only-token"}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_records(client, connection, resource, credentials)

        self.assertTrue(any(record.object_type == "work_item" for record in records))
        sync = next(record for record in records if record.object_type == "release_sync")
        self.assertEqual("unavailable", sync.payload["status"])
        self.assertEqual("invalid_credentials", sync.payload["error_code"])
        self.assertNotIn("permission details", str(records))

    def test_jira_resource_limit_preserves_release_inventory_after_work_items(self) -> None:
        records = [
            IngestedRecord("work_item", f"ENG-{index}", f"Work item {index}", None, {})
            for index in range(100)
        ] + [
            IngestedRecord("release", str(index), f"Version {index}", None, {"source": "jira"})
            for index in range(100)
        ] + [
            IngestedRecord("release_sync", "ENG", "Jira version inventory sync", None, {"status": "completed"}),
            IngestedRecord("work_item_sync", "ENG", "Jira work-item inventory sync", None, {"status": "completed"}),
        ]

        connection = SimpleNamespace(provider="jira")
        resource = SimpleNamespace(id="jira-resource", resource_type="board_project")
        with patch("app.integration_ingestion._jira_records", return_value=records):
            result = fetch_selected_records(connection, [resource], {})[resource.id]

        self.assertEqual(202, len(result))
        self.assertEqual(100, sum(record.object_type == "work_item" for record in result))
        self.assertEqual(100, sum(record.object_type == "release" for record in result))
        self.assertIn("release_sync", [record.object_type for record in result])
        self.assertEqual("work_item_sync", result[-1].object_type)

    def test_selected_project_fetches_bounded_execution_metadata(self) -> None:
        observed: dict[str, object] = {}

        def respond(request: httpx.Request) -> httpx.Response:
            observed["method"] = request.method
            observed["url"] = request.url
            observed["api_key"] = request.headers.get("x-api-key")
            observed["body"] = json.loads(request.content)
            return httpx.Response(200, json={"data": {"content": [{
                "planExecutionId": "execution-1",
                "pipelineIdentifier": "build_pipeline",
                "pipelineName": "Build pipeline",
                "status": "Success",
                "startTs": 1_800_000_000_000,
                "endTs": 1_800_000_001_000,
                "branch": "main",
                "executionUrl": "https://app.harness.io/ng/account/account_1/pipelines/execution-1",
            }]}})

        connection = SimpleNamespace(
            external_account_id="account_1",
            settings={"base_url": "https://app.harness.io"},
        )
        resource = SimpleNamespace(
            external_id="project_1",
            metadata_json={"orgIdentifier": "org_1"},
        )
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _harness_records(client, connection, resource, {"api_key": "test-only-token"})

        self.assertEqual("POST", observed["method"])
        request_url = observed["url"]
        self.assertEqual("/pipeline/api/pipelines/execution/summary", request_url.path)
        self.assertEqual("account_1", request_url.params["accountIdentifier"])
        self.assertEqual("org_1", request_url.params["orgIdentifier"])
        self.assertEqual("project_1", request_url.params["projectIdentifier"])
        self.assertEqual(100, int(request_url.params["size"]))
        self.assertEqual("test-only-token", observed["api_key"])
        self.assertEqual("PipelineExecution", observed["body"]["filterType"])
        self.assertEqual(1, len(records))
        self.assertEqual("pipeline_run", records[0].object_type)
        self.assertEqual("execution-1", records[0].external_id)
        self.assertEqual("Success", records[0].payload["status"])
        self.assertNotIn("api_key", records[0].payload)

    def test_missing_harness_scope_fails_before_network_access(self) -> None:
        def reject_request(_: httpx.Request) -> httpx.Response:
            self.fail("Invalid Harness scope must be rejected before making a request")

        connection = SimpleNamespace(
            external_account_id="account_1",
            settings={"base_url": "https://app.harness.io"},
        )
        resource = SimpleNamespace(external_id="project_1", metadata_json={})
        with httpx.Client(transport=httpx.MockTransport(reject_request)) as client:
            with self.assertRaises(ConnectorError) as raised:
                _harness_records(client, connection, resource, {"api_key": "test-only-token"})
        self.assertEqual("invalid_source_resource", raised.exception.code)

    def test_jira_discovery_exposes_scrum_boards_as_separately_selectable_resources(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/rest/api/3/myself"):
                return httpx.Response(200, json={"accountId": "jira-user", "displayName": "Jira User"})
            if request.url.path.endswith("/rest/api/3/project/search"):
                return httpx.Response(200, json={"values": [{"id": "100", "key": "ENG", "name": "EngOS"}]})
            if request.url.path.endswith("/rest/agile/1.0/board"):
                self.assertEqual("ENG", request.url.params["projectKeyOrId"])
                return httpx.Response(200, json={"values": [
                    {"id": 21, "name": "EngOS Scrum", "type": "scrum", "self": "https://example.atlassian.net/rest/agile/1.0/board/21"},
                    {"id": 22, "name": "EngOS Kanban", "type": "kanban"},
                ]})
            self.fail(f"Unexpected Jira discovery request: {request.url}")

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("jira", {
                "base_url": "https://example.atlassian.net",
                "email": "jira@example.test",
                "api_token": "test-only-token",
            })

        self.assertTrue(any(resource.resource_type == "board_project" for resource in verified.resources))
        boards = [resource for resource in verified.resources if resource.resource_type == "jira_board"]
        self.assertEqual(1, len(boards))
        self.assertEqual("21", boards[0].external_id)
        self.assertEqual("ENG", boards[0].metadata["project_key"])
        self.assertEqual("scrum", boards[0].metadata["board_type"])

    def test_selected_jira_board_ingests_bounded_sprint_points_and_membership(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/configuration"):
                return httpx.Response(200, json={"estimation": {"type": "field", "field": {"fieldId": "customfield_10016", "displayName": "Story Points"}}})
            if path.endswith("/sprint"):
                return httpx.Response(200, json={"total": 1, "values": [{
                    "id": 17, "name": "Sprint 17", "state": "closed",
                    "startDate": "2026-09-01T00:00:00.000Z", "endDate": "2026-09-14T00:00:00.000Z",
                    "completeDate": "2026-09-15T00:00:00.000Z",
                }]})
            if path.endswith("/sprint/17/issue"):
                self.assertEqual('project = "ENG"', request.url.params["jql"])
                self.assertIn("customfield_10016", request.url.params["fields"])
                return httpx.Response(200, json={"total": 3, "issues": [
                    {"id": "10001", "key": "ENG-1", "fields": {"customfield_10016": 5, "status": {"name": "Done", "statusCategory": {"key": "done"}}, "resolutiondate": "2026-09-14T10:00:00.000+0000"}},
                    {"id": "10002", "key": "ENG-2", "fields": {"customfield_10016": 3, "status": {"name": "Done", "statusCategory": {"key": "done"}}, "resolutiondate": "2026-09-16T10:00:00.000+0000"}},
                    {"id": "10003", "key": "ENG-3", "fields": {"customfield_10016": 8, "status": {"name": "In Progress", "statusCategory": {"key": "indeterminate"}}}},
                ]})
            if path.endswith("/rest/api/3/changelog/bulkfetch"):
                request_body = json.loads(request.content)
                self.assertEqual(["10001", "10002", "10003"], request_body["issueIdsOrKeys"])
                self.assertEqual(["customfield_10016", "status"], request_body["fieldIds"])
                return httpx.Response(200, json={"issueChangeLogs": [{
                    "issueId": "10001",
                    "changeHistories": [{
                        "id": "estimate-edited-after-close", "created": "2026-09-16T12:00:00.000+0000",
                        "items": [{"fieldId": "customfield_10016", "field": "Story Points", "from": 4, "to": 5}],
                    }],
                }]})
            self.fail(f"Unexpected Jira sprint request: {request.url}")

        connection = SimpleNamespace(provider="jira")
        resource = SimpleNamespace(id="jira-board-resource", resource_type="jira_board", external_id="21", name="EngOS Scrum", metadata_json={"project_key": "ENG"})
        credentials = {"base_url": "https://example.atlassian.net", "email": "jira@example.test", "api_token": "test-only-token"}
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], credentials)[resource.id]

        snapshot = next(record for record in records if record.object_type == "sprint_snapshot")
        self.assertEqual("21:17", snapshot.external_id)
        self.assertEqual(15.0, snapshot.payload["committed_points"])
        self.assertEqual(4.0, snapshot.payload["completed_points"])
        self.assertEqual(3, snapshot.payload["issue_count"])
        self.assertEqual(1, snapshot.payload["completed_issue_count"])
        self.assertTrue(snapshot.payload["membership_complete"])
        self.assertTrue(snapshot.payload["estimate_snapshot_complete"])
        self.assertEqual("jira_changelog_at_actual_sprint_complete_date", snapshot.payload["estimate_snapshot_basis"])
        self.assertEqual("2026-09-15T00:00:00+00:00", snapshot.payload["estimate_as_of"])
        self.assertTrue(snapshot.payload["velocity_eligible"])
        sync = next(record for record in records if record.object_type == "sprint_velocity_sync")
        self.assertEqual(["21:17"], sync.payload["sprint_ids"])

    def test_jira_velocity_uses_epoch_changelog_and_done_transition_without_resolution(self) -> None:
        from app.integration_ingestion import _jira_sprint_records

        closed_at = datetime(2026, 10, 11, 6, tzinfo=timezone.utc)
        for done_at in (closed_at - timedelta(minutes=1), closed_at + timedelta(minutes=1)):
            with self.subTest(done_at=done_at):
                def respond(request: httpx.Request) -> httpx.Response:
                    path = request.url.path
                    if path.endswith("/configuration"):
                        return httpx.Response(200, json={"estimation": {"type": "field", "field": {"fieldId": "customfield_10037", "displayName": "Story Points"}}})
                    if path.endswith("/sprint"):
                        return httpx.Response(200, json={"isLast": True, "values": [{"id": 3, "state": "closed", "completeDate": closed_at.isoformat()}]})
                    if path.endswith("/sprint/3/issue"):
                        return httpx.Response(200, json={"total": 2, "issues": [
                            {"id": "1", "fields": {"customfield_10037": 5, "status": {"name": "Done", "statusCategory": {"key": "done"}}, "resolutiondate": None}},
                            {"id": "2", "fields": {"customfield_10037": 3, "status": {"name": "To Do"}}},
                        ]})
                    if path.endswith("/changelog/bulkfetch"):
                        return httpx.Response(200, json={"issueChangeLogs": [{"issueId": "1", "changeHistories": [
                            {"created": int((closed_at - timedelta(minutes=5)).timestamp() * 1000), "items": [{"fieldId": "customfield_10037", "toString": "5"}]},
                            {"created": int(done_at.timestamp() * 1000), "items": [{"fieldId": "status", "fromString": "To Do", "toString": "Done"}]},
                        ]}]})
                    self.fail(f"Unexpected Jira request: {path}")

                resource = SimpleNamespace(external_id="2", name="EGVT board", metadata_json={"project_key": "EGVT"}, url=None)
                with httpx.Client(transport=httpx.MockTransport(respond)) as client, patch("app.integration_ingestion._jira_sprint_progress_records", return_value=[]):
                    records = _jira_sprint_records(client, resource, {"base_url": "https://example.atlassian.net", "email": "test@example.test", "api_token": "test-only-token"})
                snapshot = next(record for record in records if record.object_type == "sprint_snapshot")
                self.assertTrue(snapshot.payload["estimate_snapshot_complete"])
                self.assertEqual(8, snapshot.payload["committed_points"])
                self.assertEqual(5 if done_at < closed_at else 0, snapshot.payload["completed_points"])
                self.assertEqual(0, snapshot.payload["completion_date_unknown_count"])
                self.assertTrue(snapshot.payload["velocity_eligible"])

    def test_jira_estimate_history_is_incomplete_when_pagination_cannot_finish(self) -> None:
        from app.integration_ingestion import _jira_estimate_changes

        def respond(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            if "nextPageToken" not in body:
                return httpx.Response(200, json={"issueChangeLogs": [], "nextPageToken": "next-page"})
            return httpx.Response(403, json={"message": "private Jira history permission details"})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            changes, complete = _jira_estimate_changes(
                client, "https://example.atlassian.net", ("jira-user", "test-only-token"),
                ["10001"], "customfield_10016", "Story Points",
            )

        self.assertFalse(complete)
        self.assertEqual({}, changes)

    def test_jira_active_sprint_imports_configured_story_points(self) -> None:
        from app.integration_ingestion import _jira_sprint_progress_records

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/field"):
                return httpx.Response(200, json=[])
            if request.url.path.endswith("/sprint"):
                return httpx.Response(200, json={"isLast": True, "values": [{"id": 4, "state": "active"}]})
            self.assertIn("customfield_10037", request.url.params["fields"])
            self.assertIn("summary", request.url.params["fields"])
            return httpx.Response(200, json={"total": 4, "issues": [
                {"id": str(index), "key": f"EG-{index}", "fields": {"summary": f"Story {index}", "status": {"statusCategory": {"key": "done"}}, "customfield_10037": value}}
                for index, value in enumerate((3, 0, None, True))
            ]})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _jira_sprint_progress_records(client, SimpleNamespace(name="Test board", url=None),
                "https://example.atlassian.net", None, "2", "EGVT", "customfield_10037")
        snapshot = next(record for record in records if record.object_type == "sprint_progress_snapshot")
        self.assertEqual([3.0, 0.0, None, None], [item["estimate"] for item in snapshot.payload["items"]])
        self.assertTrue(all(item["estimate_unit_code"] == "SP" for item in snapshot.payload["items"]))
        self.assertEqual(('EG-0', 'Story 0'), (snapshot.payload['items'][0]['key'], snapshot.payload['items'][0]['title']))

    def test_ado_carryover_excludes_hierarchy_parent_in_another_iteration(self) -> None:
        from app.integration_ingestion import _ado_carryover_evidence
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith('/iterations'):
                return httpx.Response(200, json={'count': 1, 'value': [{'id': 'past', 'path': 'Test\\Old',
                    'attributes': {'timeFrame': 'past', 'finishDate': '2026-10-16T00:00:00Z'}}]})
            self.assertEqual('2', request.url.params['ids'])
            return httpx.Response(200, json={'value': [{'id': 2, 'fields': {'System.IterationPath': 'Test\\Old', 'System.State': 'Doing'}}]})
        current = {'path': 'Test\\New', 'attributes': {'startDate': '2026-10-17T00:00:00Z'}}
        fields = {1: {'System.IterationPath': 'Test\\Old', 'System.CreatedDate': '2026-10-11T00:00:00Z'},
                  2: {'System.IterationPath': 'Test\\New', 'System.CreatedDate': '2026-10-11T00:00:00Z'}}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            result = _ado_carryover_evidence(client, 'https://dev.azure.com/example', None,
                'https://dev.azure.com/example/iterations', current, fields, {'done'})
            self.assertTrue(result['carryover_available'])
            self.assertEqual(['2'], result['carryover_item_ids'])
            missing = {2: {'System.CreatedDate': '2026-10-11T00:00:00Z'}}
            self.assertFalse(_ado_carryover_evidence(client, 'https://dev.azure.com/example', None,
                'https://dev.azure.com/example/iterations', current, missing, {'done'})['carryover_available'])

    def test_ado_active_sprint_imports_only_the_explicit_estimate_field(self) -> None:
        from app.integration_ingestion import _ado_sprint_progress_records

        iteration_id = "141ab474-ced1-4b82-93b2-4c9398e7cb1d"
        estimates = [3, 0, None, True, -1, "5"]
        for field, unit in (("Microsoft.VSTS.Scheduling.Effort", "Effort"), ("Microsoft.VSTS.Scheduling.StoryPoints", "SP"), ("", None)):
            def respond(request: httpx.Request) -> httpx.Response:
                if request.url.path.endswith("/teamsettings/iterations"):
                    return httpx.Response(200, json={"count": 1, "value": [{"id": iteration_id, "attributes": {"timeFrame": "current"}}]})
                if request.url.path.endswith("/workitems") and "iterations" in request.url.path:
                    return httpx.Response(200, json={"workItemRelations": [{"target": {"id": index + 1}} for index in range(len(estimates))]})
                requested = request.url.params["fields"].split(",")
                self.assertEqual(bool(field), field in requested)
                self.assertIn('System.Title', requested)
                return httpx.Response(200, json={"value": [{"id": index + 1, "fields": {"System.Title": f"Story {index}", "System.State": "Done", "System.WorkItemType": "Task" if index == 2 else "Issue", field: value}} for index, value in enumerate(estimates)]})

            with self.subTest(field=field), httpx.Client(transport=httpx.MockTransport(respond)) as client, patch("app.integration_ingestion._ado_team_capacity_records", return_value=[]):
                records = _ado_sprint_progress_records(client, SimpleNamespace(name="Team", url=None), "https://dev.azure.com/example", None, "project", "team", {
                    "_engos_velocity_effort_field": field, "_engos_workflow_phase_mapping": {"done": ["Done"]},
                })
            snapshot = next(record for record in records if record.object_type == "sprint_progress_snapshot")
            self.assertEqual([3.0, 0.0, None, None, None, None] if field else [None] * 6, [item["estimate"] for item in snapshot.payload["items"]])
            self.assertTrue(all(item["estimate_unit_code"] == unit for item in snapshot.payload["items"]))
            self.assertEqual([True, True, False, True, True, True], [item["estimate_required"] for item in snapshot.payload["items"]])
            self.assertEqual('Story 0', snapshot.payload['items'][0]['title'])

    def test_jira_sprint_withholds_blocked_count_when_labels_are_incomplete(self) -> None:
        from app.integration_ingestion import _jira_sprint_progress_records
        resource = SimpleNamespace(name="Scrum board", url=None)
        for labels, expected in [([], True), (["blocked"], True), (None, False), (["blocked", 1], False), ("missing", False)]:
            def respond(request: httpx.Request) -> httpx.Response:
                if request.url.path.endswith("/field"): return httpx.Response(200, json=[])
                if request.url.path.endswith("/sprint"):
                    return httpx.Response(200, json={"total": 1, "isLast": True, "values": [{"id": 23, "name": "Sprint 23", "state": "active"}]})
                if request.url.path.endswith("/sprint/23/issue"):
                    fields = {"status": {"name": "In Progress", "statusCategory": {"key": "indeterminate"}}}
                    if labels != "missing": fields["labels"] = labels
                    return httpx.Response(200, json={"total": 1, "isLast": True, "issues": [{"id": "101", "key": "ENG-101", "fields": fields}]})
                self.fail(f"Unexpected Jira request: {request.url}")
            with self.subTest(labels=labels), httpx.Client(transport=httpx.MockTransport(respond)) as client:
                records = _jira_sprint_progress_records(client, resource, "https://example.atlassian.net", None, "21", "ENG")
                snapshot = next(record for record in records if record.object_type == "sprint_progress_snapshot")
                self.assertTrue(snapshot.payload["membership_complete"])
                self.assertIs(expected, snapshot.payload["blocked_mapping_available"])
                if labels == ["blocked"]: self.assertEqual(1, snapshot.payload["blocked_items"])

    def test_selected_jira_board_ingests_active_sprint_progress_without_story_points(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/configuration"):
                return httpx.Response(403, json={"message": "private board-estimate settings"})
            if path.endswith("/field"):
                return httpx.Response(200, json=[])
            if path.endswith("/sprint") and request.url.params.get("state") == "closed":
                return httpx.Response(200, json={"total": 0, "isLast": True, "values": []})
            if path.endswith("/sprint") and request.url.params.get("state") == "active":
                return httpx.Response(200, json={"total": 1, "isLast": True, "values": [{
                    "id": 23, "name": "Sprint 23", "state": "active",
                    "startDate": "2026-09-20T00:00:00.000Z", "endDate": "2026-10-04T00:00:00.000Z",
                }]})
            if path.endswith("/sprint/23/issue"):
                self.assertIn("labels", request.url.params["fields"])
                return httpx.Response(200, json={"total": 4, "isLast": True, "issues": [
                    {"key": "ENG-101", "fields": {"status": {"name": "Open", "statusCategory": {"key": "new"}}, "labels": []}},
                    {"key": "ENG-102", "fields": {"status": {"name": "In Progress", "statusCategory": {"key": "indeterminate"}}, "labels": []}},
                    {"key": "ENG-103", "fields": {"status": {"name": "Done", "statusCategory": {"key": "done"}}, "labels": []}},
                    {"key": "ENG-104", "fields": {"status": {"name": "Blocked", "statusCategory": {"key": "indeterminate"}}, "labels": ["Blocked"]}},
                ]})
            self.fail(f"Unexpected Jira sprint request: {request.url}")

        connection = SimpleNamespace(provider="jira")
        resource = SimpleNamespace(id="jira-board-progress", resource_type="jira_board", external_id="21", name="EngOS Scrum", metadata_json={"project_key": "ENG"})
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {
                "base_url": "https://example.atlassian.net", "email": "jira@example.test", "api_token": "test-only-token",
            })[resource.id]

        snapshot = next(record for record in records if record.object_type == "sprint_progress_snapshot")
        self.assertEqual("21:23", snapshot.external_id)
        self.assertEqual("Sprint 23", snapshot.title)
        self.assertEqual("active", snapshot.payload["state"])
        self.assertEqual(4, snapshot.payload["total_items"])
        self.assertEqual(1, snapshot.payload["completed_items"])
        self.assertEqual(1, snapshot.payload["not_started_items"])
        self.assertEqual(2, snapshot.payload["in_progress_items"])
        self.assertEqual(1, snapshot.payload["blocked_items"])
        self.assertTrue(snapshot.payload["membership_complete"])
        self.assertTrue(snapshot.payload["done_mapping_available"])
        marker = next(record for record in records if record.object_type == "sprint_progress_sync")
        self.assertEqual(["21:23"], marker.payload["sprint_ids"])
        self.assertTrue(marker.payload["inventory_complete"])
        velocity_marker = next(record for record in records if record.object_type == "sprint_velocity_sync")
        self.assertEqual("completed", velocity_marker.payload["status"])
        self.assertIn("configuration is unavailable", velocity_marker.payload["availability_reason"])
        self.assertNotIn("private board-estimate settings", str(records))

    def test_selected_azure_devops_team_ingests_current_sprint_progress_without_velocity_field(self) -> None:
        team_id = "c6cecf2f-74a7-4d33-b389-3d510d638442"
        iteration_id = "141ab474-ced1-4b82-93b2-4c9398e7cb1d"
        active_tags = None
        blocked_tags = "Blocked;Needs review"

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/teamsettings/iterations") and request.url.params.get("$timeframe") == "current":
                return httpx.Response(200, json={"count": 1, "value": [{
                    "id": iteration_id, "name": "Current Sprint", "path": "EngOS\\Current Sprint",
                    "attributes": {"timeFrame": "current", "startDate": "2026-09-25T00:00:00Z", "finishDate": "2026-10-09T00:00:00Z"},
                }]})
            if path.endswith("/_apis/work/teamsettings"):
                return httpx.Response(200, json={"workingDays": ["monday", "tuesday", "wednesday", "thursday", "friday"]})
            if path.endswith("/capacities"):
                self.assertEqual("7.1", request.url.params["api-version"])
                return httpx.Response(200, json={
                    "totalCapacityPerDay": 28.5,
                    "totalDaysOff": 3,
                    "teamMembers": [{
                        "teamMember": {"id": "private-user-id", "displayName": "Private Capacity User"},
                        "activities": [{"name": "Development", "capacityPerDay": 28.5}],
                        "daysOff": [{"start": "2026-10-01T00:00:00Z", "end": "2026-10-02T00:00:00Z"}],
                    }],
                })
            if path.endswith(f"/iterations/{iteration_id}/workitems"):
                return httpx.Response(200, json={"workItemRelations": [
                    {"target": {"id": 201}}, {"target": {"id": 202}},
                    {"target": {"id": 203}}, {"target": {"id": 204}, "source": {"id": 203}, "rel": "System.LinkTypes.Hierarchy-Forward"},
                ]})
            if path.endswith("/_apis/wit/workitems"):
                self.assertIn("System.Tags", request.url.params["fields"])
                self.assertIn("System.AssignedTo", request.url.params["fields"])
                self.assertIn("Microsoft.VSTS.Scheduling.RemainingWork", request.url.params["fields"])
                return httpx.Response(200, json={"value": [
                    {"id": 201, "fields": {"System.IterationPath": "EngOS\\Current Sprint", "System.State": "New", "System.AssignedTo": {"id": "private-user-id", "displayName": "Private Capacity User"}, "Microsoft.VSTS.Scheduling.RemainingWork": 5}},
                    {"id": 202, "fields": {"System.IterationPath": "EngOS\\Current Sprint", "System.State": "Active", "System.Tags": active_tags, "System.AssignedTo": {"id": "private-user-id", "displayName": "Private Capacity User"}, "Microsoft.VSTS.Scheduling.RemainingWork": 3}},
                    {"id": 203, "fields": {"System.IterationPath": "EngOS\\Current Sprint", "System.State": "Closed", "System.Tags": "", "Microsoft.VSTS.Scheduling.RemainingWork": 0}},
                    {"id": 204, "fields": {"System.IterationPath": "EngOS\\Current Sprint", "System.State": "Active", "System.Tags": blocked_tags, "System.AssignedTo": {"id": "private-user-id", "displayName": "Private Capacity User"}, "Microsoft.VSTS.Scheduling.RemainingWork": 8}},
                ]})
            if path.endswith("/teamsettings/iterations"):
                return httpx.Response(200, json={"count": 0, "value": []})
            self.fail(f"Unexpected Azure DevOps sprint request: {request.url}")

        resource = SimpleNamespace(
            id="ado-team-progress", resource_type="ado_team", external_id=team_id,
            name="EngOS / Platform", url=None,
            metadata_json={
                "project_id": "58be0c5d-1252-4a62-86e7-a625db4e5082",
                "project_name": "EngOS", "team_name": "Platform",
                "_engos_workflow_phase_mapping": {
                    "requirements": [], "development": ["Active"], "qa": [], "release": [],
                    "done": ["Closed"], "not_started": ["New"], "blocked": [],
                },
                "_engos_allocation_effort_unit": "hours",
            },
        )
        client = httpx.Client(transport=httpx.MockTransport(respond))
        # Keep this current-iteration fixture current independently of the test execution date.
        observed_at = datetime(2026, 10, 6, 12, tzinfo=timezone.utc)
        class ClockType(type):
            def __instancecheck__(cls, value):
                return isinstance(value, datetime)

        class FixedClock(datetime, metaclass=ClockType):
            @classmethod
            def now(cls, tz=None):
                return observed_at.astimezone(tz) if tz else observed_at.replace(tzinfo=None)

        with patch("app.integration_ingestion.httpx.Client", return_value=client), patch("app.integration_ingestion.datetime", FixedClock):
            records = fetch_selected_records(SimpleNamespace(provider="azure_devops"), [resource], {
                "organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token",
            })[resource.id]

        snapshot = next(record for record in records if record.object_type == "sprint_progress_snapshot")
        self.assertEqual(f"{team_id}:{iteration_id}", snapshot.external_id)
        self.assertEqual("Current Sprint", snapshot.title)
        self.assertEqual(4, snapshot.payload["total_items"])
        self.assertEqual(1, snapshot.payload["completed_items"])
        self.assertEqual(1, snapshot.payload["not_started_items"])
        self.assertEqual(2, snapshot.payload["in_progress_items"])
        self.assertEqual(1, snapshot.payload["blocked_items"])
        self.assertTrue(snapshot.payload["membership_complete"])
        self.assertTrue(snapshot.payload["done_mapping_available"])
        self.assertTrue(snapshot.payload["blocked_mapping_available"])
        self.assertTrue(next(item for item in snapshot.payload["items"] if item["id"] == "203")["allocation_is_parent"])
        self.assertFalse(next(item for item in snapshot.payload["items"] if item["id"] == "204")["allocation_is_parent"])
        marker = next(record for record in records if record.object_type == "sprint_progress_sync")
        self.assertEqual([f"{team_id}:{iteration_id}"], marker.payload["sprint_ids"])
        self.assertTrue(marker.payload["inventory_complete"])
        capacity_snapshot = next(record for record in records if record.object_type == "team_capacity_snapshot")
        self.assertEqual(28.5, capacity_snapshot.payload["total_capacity_per_day"])
        self.assertEqual(3, capacity_snapshot.payload["total_days_off"])
        self.assertEqual(1, capacity_snapshot.payload["team_member_count"])
        self.assertEqual(["monday", "tuesday", "wednesday", "thursday", "friday"], capacity_snapshot.payload["working_days"])
        self.assertTrue(capacity_snapshot.payload["allocation_roster_complete"])
        self.assertEqual("hours", capacity_snapshot.payload["allocation_effort_unit"])
        self.assertEqual(1, len(capacity_snapshot.payload["member_capacities"]))
        self.assertEqual(114.0, capacity_snapshot.payload["member_capacities"][0]["remaining_capacity"])
        member_hash = capacity_snapshot.payload["member_capacities"][0]["assignee_provider_identity_hash"]
        self.assertRegex(member_hash, r"^[a-f0-9]{64}$")
        progress_items = snapshot.payload["items"]
        self.assertEqual(member_hash, progress_items[0]["assignee_provider_identity_hash"])
        self.assertEqual(5.0, progress_items[0]["remaining_effort"])
        capacity_marker = next(record for record in records if record.object_type == "team_capacity_sync")
        self.assertTrue(capacity_marker.payload["inventory_complete"])
        self.assertEqual([f"{team_id}:{iteration_id}"], capacity_marker.payload["snapshot_ids"])
        self.assertNotIn("private-user-id", str(records))
        self.assertNotIn("Private Capacity User", str(records))
        self.assertNotIn("2026-10-01T00:00:00Z", str(records))

        # Exercise the provider response -> persisted source records -> live card calculation path.
        from app.models import EvidenceArtifact
        from app.project_card_metrics import live_card_metrics

        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
                  IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__]
        Base.metadata.create_all(engine, tables=tables)
        try:
            with Session(engine) as db, patch("app.project_card_metrics.datetime", FixedClock):
                user = User(id="capacity-import-user", subject="capacity-import-user", display_name="Test", role="Admin")
                workspace = Workspace(id="capacity-import-workspace", name="Capacity Test", slug="capacity-import-test")
                project = Project(id="capacity-import-project", workspace_id=workspace.id, name="Capacity Test", slug="capacity-import-test")
                db.add_all([user, workspace, project])
                db.flush()
                connection = IntegrationConnection(id="capacity-import-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="azure_devops", external_account_id="test", auth_type="oauth2", credential_ciphertext="encrypted", status="connected")
                db.add(connection)
                db.flush()
                selected_resource = IntegrationResource(id=resource.id, connection_id=connection.id, resource_type="ado_team",
                    external_id=team_id, name=resource.name, selected=True, metadata_json=resource.metadata_json)
                sync = IntegrationSyncRun(id="capacity-import-sync", connection_id=connection.id, status="completed",
                    cursor={"selected_resources": 1}, started_at=observed_at - timedelta(minutes=1), completed_at=observed_at)
                db.add_all([selected_resource, sync])
                db.flush()
                for index, record in enumerate(records):
                    db.add(SourceRecord(id=f"capacity-import-{index}", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type=record.object_type,
                        external_id=record.external_id, title=record.title, payload=record.payload, source_updated_at=observed_at))
                db.commit()
                cards = live_card_metrics(db, project, ["Team Capacity", "Squad Capacity", "Engineer Allocation", "Sprint Health"])
                self.assertEqual(["28.5", "28.5", "1", "1"], [card["metric"]["value"] for card in cards])
                self.assertIn({"label": "Carry-over items", "value": "0"}, cards[3]["details"])
                persisted_progress = db.scalar(select(SourceRecord).where(SourceRecord.object_type == "sprint_progress_snapshot"))
                persisted_progress.payload = {**persisted_progress.payload, "carryover_item_ids": ["204"]}
                db.commit()
                carried_health = live_card_metrics(db, project, ["Sprint Health"])[0]
                self.assertIn({"label": "Carry-over items", "value": "1"}, carried_health["details"])
                persisted_progress.payload = {**persisted_progress.payload, "carryover_item_ids": ["not-a-current-member"]}
                db.commit()
                unavailable_health = live_card_metrics(db, project, ["Sprint Health"])[0]
                self.assertTrue(next(row["value"] for row in unavailable_health["details"] if row["label"] == "Carry-over items").startswith("N/A"))
                allocation = {item["label"]: item["value"] for item in cards[2]["details"]}
                self.assertEqual("16 hours", allocation["Avg remaining effort / engineer"])
                self.assertEqual("0", allocation["Over remaining capacity"])
                self.assertNotIn("private-user-id", str(cards))
                self.assertNotIn("Private Capacity User", str(cards))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

        for active_tags, blocked_tags, available, count in [
            ("", " unblocked ; BLOCKED ", True, 1),
            (None, "Unblocked", True, 0),
            (None, None, True, 0),
            ([], "Blocked", False, 1),
            ({}, "Blocked", False, 1),
            (False, "Blocked", False, 1),
        ]:
            with self.subTest(active_tags=active_tags, blocked_tags=blocked_tags):
                client = httpx.Client(transport=httpx.MockTransport(respond))
                with patch("app.integration_ingestion.httpx.Client", return_value=client), patch("app.integration_ingestion.datetime", FixedClock):
                    refreshed = fetch_selected_records(SimpleNamespace(provider="azure_devops"), [resource], {
                        "organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token",
                    })[resource.id]
                progress = next(record for record in refreshed if record.object_type == "sprint_progress_snapshot")
                marker = next(record for record in refreshed if record.object_type == "sprint_progress_sync")
                self.assertEqual(available, progress.payload["blocked_mapping_available"])
                self.assertEqual(available, marker.payload["blocked_mapping_available"])
                self.assertEqual(count, progress.payload["blocked_items"])

    def test_ado_remaining_member_capacity_uses_workdays_and_union_of_leave_dates(self) -> None:
        members = [
            {
                "teamMember": {"id": "private-capacity-user"},
                "activities": [{"capacityPerDay": 7.5}],
                "daysOff": [
                    {"start": "2026-10-07T00:00:00Z", "end": "2026-10-08T00:00:00Z"},
                    {"start": "2026-10-08T00:00:00Z", "end": "2026-10-08T00:00:00Z"},
                ],
            },
        ]
        capacities, complete = _ado_member_remaining_capacities(
            members,
            date(2026, 10, 5),
            date(2026, 10, 9),
            ["monday", "tuesday", "wednesday", "thursday", "friday"],
            today=date(2026, 10, 6),
        )

        self.assertTrue(complete)
        self.assertEqual(1, len(capacities))
        self.assertEqual(15.0, capacities[0]["remaining_capacity"])
        self.assertNotIn("private-capacity-user", str(capacities))
        self.assertNotIn("2026-10-07", str(capacities))

        duplicate, duplicate_complete = _ado_member_remaining_capacities(
            [members[0], members[0]],
            date(2026, 10, 5),
            date(2026, 10, 9),
            ["monday", "tuesday", "wednesday", "thursday", "friday"],
            today=date(2026, 10, 6),
        )
        self.assertEqual([], duplicate)
        self.assertFalse(duplicate_complete)

        expired, expired_complete = _ado_member_remaining_capacities(
            members, date(2026, 10, 5), date(2026, 10, 9),
            ["monday", "tuesday", "wednesday", "thursday", "friday"], today=date(2026, 10, 10),
        )
        self.assertEqual([], expired)
        self.assertFalse(expired_complete)

    def test_azure_devops_capacity_permission_failure_keeps_sprint_progress_and_fails_capacity_closed(self) -> None:
        team_id = "c6cecf2f-74a7-4d33-b389-3d510d638442"
        iteration_id = "141ab474-ced1-4b82-93b2-4c9398e7cb1d"

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/teamsettings/iterations"):
                return httpx.Response(200, json={"count": 1, "value": [{
                    "id": iteration_id, "name": "Current Sprint",
                    "attributes": {"timeFrame": "current", "startDate": "2026-09-25T00:00:00Z", "finishDate": "2026-10-09T00:00:00Z"},
                }]})
            if path.endswith("/_apis/work/teamsettings"):
                return httpx.Response(200, json={"workingDays": ["monday", "tuesday", "wednesday", "thursday", "friday"]})
            if path.endswith("/capacities"):
                return httpx.Response(403, json={"message": "private capacity permission details"})
            if path.endswith(f"/iterations/{iteration_id}/workitems"):
                return httpx.Response(200, json={"workItemRelations": []})
            self.fail(f"Unexpected Azure DevOps request: {request.url}")

        resource = SimpleNamespace(
            id="ado-team-capacity-denied", resource_type="ado_team", external_id=team_id,
            name="EngOS / Platform", url=None,
            metadata_json={"project_id": "58be0c5d-1252-4a62-86e7-a625db4e5082", "team_name": "Platform"},
        )
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(SimpleNamespace(provider="azure_devops"), [resource], {
                "organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token",
            })[resource.id]

        progress_marker = next(record for record in records if record.object_type == "sprint_progress_sync")
        self.assertTrue(progress_marker.payload["inventory_complete"])
        self.assertEqual([f"{team_id}:{iteration_id}"], progress_marker.payload["sprint_ids"])
        capacity_marker = next(record for record in records if record.object_type == "team_capacity_sync")
        self.assertFalse(capacity_marker.payload["inventory_complete"])
        self.assertIn("verify Work read access", capacity_marker.payload["availability_reason"])
        self.assertFalse(any(record.object_type == "team_capacity_snapshot" for record in records))
        self.assertNotIn("private capacity permission details", str(records))
        self.assertNotIn("test-only-token", str(records))

    def test_azure_devops_discovery_exposes_project_teams_for_iteration_selection(self) -> None:
        project_id = "58be0c5d-1252-4a62-86e7-a625db4e5082"
        team_id = "c6cecf2f-74a7-4d33-b389-3d510d638442"

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/projects"):
                return httpx.Response(200, json={"value": [{"id": project_id, "name": "EngOS"}]})
            if request.url.path.endswith(f"/_apis/projects/{project_id}/teams"):
                return httpx.Response(200, json={"value": [{
                    "id": team_id, "name": "Platform", "projectId": project_id,
                    "projectName": "EngOS", "url": f"https://dev.azure.com/example/_apis/projects/{project_id}/teams/{team_id}",
                }]})
            self.fail(f"Unexpected Azure DevOps discovery request: {request.url}")

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("azure_devops", {
                "organization_url": "https://dev.azure.com/example",
                "personal_access_token": "test-only-token",
            })

        teams = [resource for resource in verified.resources if resource.resource_type == "ado_team"]
        self.assertEqual(1, len(teams))
        self.assertEqual(team_id, teams[0].external_id)
        self.assertEqual(project_id, teams[0].metadata["project_id"])
        self.assertEqual("Platform", teams[0].metadata["team_name"])

    def test_selected_azure_devops_team_ingests_bounded_iteration_membership_and_effort(self) -> None:
        team_id = "c6cecf2f-74a7-4d33-b389-3d510d638442"
        iteration_id = "141ab474-ced1-4b82-93b2-4c9398e7cb1d"

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/teamsettings/iterations"):
                if request.url.params.get("$timeframe") == "current":
                    return httpx.Response(200, json={"count": 0, "value": []})
                return httpx.Response(200, json={"value": [{
                    "id": iteration_id, "name": "Sprint 4", "path": "EngOS\\Sprint 4",
                    "attributes": {
                        "timeFrame": "past", "startDate": "2026-09-01T00:00:00Z",
                        "finishDate": "2026-09-15T00:00:00Z",
                    },
                }]})
            if path.endswith(f"/iterations/{iteration_id}/workitems"):
                return httpx.Response(200, json={"workItemRelations": [
                    {"target": {"id": 101}}, {"target": {"id": 102}},
                ]})
            if path.endswith("/_apis/wit/workitems"):
                self.assertEqual("101,102", request.url.params["ids"])
                self.assertEqual("2026-09-15T00:00:00+00:00", request.url.params["asOf"])
                return httpx.Response(200, json={"value": [
                    {"id": 101, "fields": {
                        "System.State": "Finished", "Microsoft.VSTS.Common.ClosedDate": "2026-09-14T10:00:00Z",
                        "Microsoft.VSTS.Scheduling.Effort": 5,
                    }},
                    {"id": 102, "fields": {
                        "System.State": "Active", "Microsoft.VSTS.Scheduling.Effort": 3,
                    }},
                ]})
            self.fail(f"Unexpected Azure DevOps sprint request: {request.url}")

        connection = SimpleNamespace(provider="azure_devops")
        resource = SimpleNamespace(
            id="ado-team-resource", resource_type="ado_team", external_id=team_id,
            name="EngOS / Platform", url=None,
            metadata_json={
                "project_id": "58be0c5d-1252-4a62-86e7-a625db4e5082",
                "project_name": "EngOS", "team_name": "Platform",
                "_engos_velocity_effort_field": "Microsoft.VSTS.Scheduling.Effort",
                "_engos_workflow_phase_mapping": {"done": ["Finished"]},
            },
        )
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], credentials)[resource.id]

        snapshot = next(record for record in records if record.object_type == "sprint_snapshot")
        self.assertEqual(f"{team_id}:{iteration_id}", snapshot.external_id)
        self.assertEqual(8.0, snapshot.payload["committed_points"])
        self.assertEqual(5.0, snapshot.payload["completed_points"])
        self.assertEqual(1, snapshot.payload["completed_issue_count"])
        self.assertTrue(snapshot.payload["membership_complete"])
        self.assertTrue(snapshot.payload["estimate_snapshot_complete"])
        self.assertEqual("azure_devops_as_of_scheduled_iteration_finish_date", snapshot.payload["estimate_snapshot_basis"])
        self.assertEqual("2026-09-15T00:00:00+00:00", snapshot.payload["estimate_as_of"])
        self.assertTrue(snapshot.payload["velocity_eligible"])
        self.assertEqual("Effort", snapshot.payload["estimate_unit_code"])
        sync = next(record for record in records if record.object_type == "sprint_velocity_sync")
        self.assertEqual("azure_devops", sync.payload["source"])
        self.assertEqual([f"{team_id}:{iteration_id}"], sync.payload["sprint_ids"])

    def test_azure_pipelines_sync_persists_builds_and_automated_test_run_summaries(self) -> None:
        project_id = "58be0c5d-1252-4a62-86e7-a625db4e5082"
        started = "2026-09-29T09:00:00Z"
        finished = "2026-09-29T09:05:00Z"

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/build/definitions"):
                return httpx.Response(200, json={"count": 1, "value": [{
                    "id": 42, "name": "Regression", "revision": 1,
                }]})
            if request.url.path.endswith("/_apis/build/builds/201/artifacts"):
                self.assertEqual("7.1", request.url.params["api-version"])
                return httpx.Response(200, json=[{
                    "id": 31, "name": "application-drop", "source": "job-12",
                    "resource": {
                        "type": "Container", "data": "do-not-store-data",
                        "downloadUrl": "https://artifact.example.test/drop?token=do-not-store-url",
                    },
                }])
            if request.url.path.endswith("/_apis/build/builds"):
                return httpx.Response(200, json={"count": 1, "value": [{
                    "id": 201, "buildNumber": "CI_201", "status": "completed", "result": "succeeded",
                    "reason": "schedule",
                    "sourceBranch": "refs/heads/main", "startTime": started, "finishTime": finished,
                    "definition": {"id": 42, "name": "EngOS CI"},
                }]})
            if request.url.path.endswith("/_apis/test/runs"):
                return httpx.Response(200, json={"count": 1, "value": [{
                    "id": 301, "name": "unit-tests", "isAutomated": True, "state": "Completed",
                    "totalTests": 3, "passedTests": 2, "unanalyzedTests": 1,
                    "startedDate": started, "completedDate": finished,
                    "build": {"id": 201},
                    "runStatistics": [
                        {"state": "Completed", "outcome": "Passed", "count": 2},
                        {"state": "Completed", "outcome": "Failed", "count": 1, "resultMetadata": "flaky"},
                    ],
                    "owner": {"uniqueName": "private@example.test"},
                    "comment": "private run comment",
                }]})
            if request.url.path.endswith("/_apis/test/runs/301/results"):
                self.assertEqual("7.1", request.url.params["api-version"])
                self.assertEqual("3", request.url.params["$top"])
                self.assertEqual("0", request.url.params["$skip"])
                return httpx.Response(200, json=[
                    {
                        "id": 101, "testCaseReferenceId": 501, "testCaseTitle": "Login succeeds",
                        "outcome": "Passed", "state": "Completed", "durationInMs": 1200,
                        "comment": "private result comment", "errorMessage": "private error text",
                        "stackTrace": "private stack trace", "runBy": {"uniqueName": "private@example.test"},
                    },
                    {
                        "id": 102, "testCaseReferenceId": 502, "testCaseTitle": "Invalid password is rejected",
                        "outcome": "Failed", "state": "Completed", "durationInMs": 2400,
                        "comment": "private result comment",
                    },
                    {
                        "id": 103, "testCaseReferenceId": 503, "testCaseTitle": "Sign-in is available",
                        "outcome": "Passed", "state": "Completed", "durationInMs": 900,
                    },
                ])
            self.fail(f"Unexpected Azure Pipelines request: {request.url}")

        connection = SimpleNamespace(provider="azure_pipelines")
        resource = SimpleNamespace(
            id="ado-project-resource", resource_type="ado_project", external_id=project_id,
            name="EngOS", url=None,
            metadata_json={"_engos_regression_pipeline_definition_ids": ["42"]},
        )
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], credentials)[resource.id]

        build = next(record for record in records if record.object_type == "pipeline_run")
        self.assertEqual("azure_pipelines", build.payload["source"])
        self.assertEqual("succeeded", build.payload["result"])
        self.assertEqual("schedule", build.payload["reason"])
        self.assertEqual("42", build.payload["definition_id"])
        self.assertEqual(300, build.payload["duration_seconds"])
        test_result = next(record for record in records if record.object_type == "test_result")
        self.assertEqual("azure_pipelines", test_result.payload["source"])
        self.assertEqual(300, test_result.payload["duration_seconds"])
        self.assertEqual(3, test_result.payload["tests"])
        self.assertEqual(2, test_result.payload["passed"])
        self.assertEqual(1, test_result.payload["failed"])
        self.assertEqual("201", test_result.payload["build_id"])
        self.assertEqual(1, test_result.payload["explicit_flaky_count"])
        self.assertNotIn("private@example.test", json.dumps(test_result.payload))
        self.assertNotIn("private run comment", json.dumps(test_result.payload))
        case_results = [record for record in records if record.object_type == "test_case_result"]
        case_result_marker = next(record for record in records if record.object_type == "azure_pipeline_test_case_result_sync")
        self.assertEqual(3, len(case_results))
        self.assertTrue(case_result_marker.payload["test_case_result_inventory_complete"])
        self.assertEqual(["passed", "failed", "passed"], [item.payload["outcome"] for item in case_results])
        self.assertEqual(1.2, case_results[0].payload["duration_seconds"])
        self.assertTrue(all(len(item.external_id) == 64 for item in case_results))
        self.assertNotIn("private@example.test", json.dumps(case_results, default=str))
        self.assertNotIn("private result comment", json.dumps(case_results, default=str))
        self.assertNotIn("private error text", json.dumps(case_results, default=str))
        self.assertNotIn("private stack trace", json.dumps(case_results, default=str))
        artifact = next(record for record in records if record.object_type == "pipeline_artifact")
        self.assertEqual("azure_pipelines", artifact.payload["source"])
        self.assertEqual("application-drop", artifact.payload["artifact_name"])
        self.assertEqual("Container", artifact.payload["artifact_type"])
        self.assertIsNone(artifact.external_url)
        artifact_marker = next(record for record in records if record.object_type == "azure_pipeline_artifact_sync")
        self.assertTrue(artifact_marker.payload["artifact_inventory_complete"])
        self.assertEqual(["201"], artifact_marker.payload["build_run_ids"])
        self.assertEqual([artifact.external_id], artifact_marker.payload["artifact_ids"])
        self.assertNotIn("do-not-store-data", json.dumps(records, default=str))
        self.assertNotIn("do-not-store-url", json.dumps(records, default=str))
        self.assertNotIn("artifact.example.test", json.dumps(records, default=str))
        marker = next(record for record in records if record.object_type == "azure_pipeline_sync")
        self.assertEqual([f"{project_id}:42"], marker.payload["definition_ids"])
        self.assertEqual(1, marker.payload["definitions_seen"])
        self.assertTrue(marker.payload["definition_inventory_complete"])
        self.assertEqual(["42"], marker.payload["regression_definition_ids"])
        self.assertTrue(marker.payload["regression_build_definition_inventory_complete"])
        self.assertTrue(marker.payload["regression_test_run_inventory_complete"])
        self.assertTrue(marker.payload["build_window_complete"])

    def test_azure_pipeline_definitions_sync_paginates_and_stores_safe_version_metadata(self) -> None:
        project_id = "58be0c5d-1252-4a62-86e7-a625db4e5082"
        definition_requests: list[str | None] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/_apis/build/definitions"):
                token = request.url.params.get("continuationToken")
                definition_requests.append(token)
                if token is None:
                    return httpx.Response(200, json={"count": 1, "value": [{
                        "id": 42, "name": "Build & Test", "revision": 7, "path": "\\CI",
                        "queueStatus": "enabled", "type": "build",
                        "url": "https://dev.azure.com/example/_apis/build/definitions/42",
                        "authoredBy": {"displayName": "Private Author", "uniqueName": "private@example.test"},
                    }]}, headers={"x-ms-continuationtoken": "page-two-token"})
                if token == "page-two-token":
                    return httpx.Response(200, json={"count": 1, "value": [{
                        "id": 43, "name": "Release", "revision": 3, "path": "\\Release",
                        "queueStatus": "paused", "type": "build",
                    }]})
                self.fail(f"Unexpected definitions continuation token: {token}")
            if request.url.path.endswith("/_apis/build/builds"):
                return httpx.Response(200, json={"count": 0, "value": []})
            if request.url.path.endswith("/_apis/test/runs"):
                return httpx.Response(200, json={"count": 0, "value": []})
            self.fail(f"Unexpected Azure Pipelines request: {request.url}")

        connection = SimpleNamespace(provider="azure_pipelines")
        resource = SimpleNamespace(id="ado-project-resource", resource_type="ado_project", external_id=project_id, name="EngOS", url=None)
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], credentials)[resource.id]

        definitions = [record for record in records if record.object_type == "pipeline_definition"]
        marker = next(record for record in records if record.object_type == "azure_pipeline_sync")
        self.assertEqual([None, "page-two-token"], definition_requests)
        self.assertEqual([f"{project_id}:42", f"{project_id}:43"], [record.external_id for record in definitions])
        self.assertEqual([7, 3], [record.payload["revision"] for record in definitions])
        self.assertEqual(["enabled", "paused"], [record.payload["queue_status"] for record in definitions])
        self.assertTrue(marker.payload["definition_inventory_complete"])
        self.assertEqual([f"{project_id}:42", f"{project_id}:43"], marker.payload["definition_ids"])
        self.assertNotIn("Private Author", json.dumps(records, default=str))
        self.assertNotIn("private@example.test", json.dumps(records, default=str))
        self.assertNotIn("test-only-token", json.dumps(records, default=str))

    def test_azure_pipeline_definition_cap_marks_truncated_inventory_incomplete(self) -> None:
        project_id = "58be0c5d-1252-4a62-86e7-a625db4e5082"
        definition_requests = 0

        def respond(request: httpx.Request) -> httpx.Response:
            nonlocal definition_requests
            if request.url.path.endswith("/_apis/build/definitions"):
                definition_requests += 1
                return httpx.Response(200, json={"count": 1, "value": [{
                    "id": 42, "name": "Build & Test", "revision": 7,
                    "queueStatus": "enabled", "type": "build",
                }]}, headers={"x-ms-continuationtoken": "more-definitions"})
            if request.url.path.endswith("/_apis/build/builds"):
                return httpx.Response(200, json={"count": 0, "value": []})
            if request.url.path.endswith("/_apis/test/runs"):
                return httpx.Response(200, json={"count": 0, "value": []})
            self.fail(f"Unexpected Azure Pipelines request: {request.url}")

        connection = SimpleNamespace(provider="azure_pipelines")
        resource = SimpleNamespace(id="ado-project-resource", resource_type="ado_project", external_id=project_id, name="EngOS", url=None)
        credentials = {"organization_url": "https://dev.azure.com/example", "personal_access_token": "test-only-token"}
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client), \
             patch("app.integration_ingestion.MAX_AZURE_PIPELINE_DEFINITIONS", 1):
            records = fetch_selected_records(connection, [resource], credentials)[resource.id]

        marker = next(record for record in records if record.object_type == "azure_pipeline_sync")
        self.assertEqual(1, definition_requests)
        self.assertFalse(marker.payload["definition_inventory_complete"])
        self.assertEqual(1, marker.payload["definitions_seen"])

    def test_github_actions_sync_paginates_workflow_definitions_and_keeps_safe_version_fields(self) -> None:
        pages: list[int] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/actions/workflows"):
                page = int(request.url.params.get("page", "1"))
                pages.append(page)
                if page == 1:
                    return httpx.Response(200, json={"total_count": 2, "workflows": [{
                        "id": 101, "name": "CI", "path": ".github/workflows/ci.yml", "state": "active",
                        "created_at": "2026-09-20T08:00:00Z", "updated_at": "2026-09-29T09:30:00Z",
                        "html_url": "https://github.com/example/engos/blob/main/.github/workflows/ci.yml",
                        "creator": {"login": "private-author"}, "yaml": "do-not-store-this",
                    }]}, headers={"Link": '<https://api.github.com/repos/example/engos/actions/workflows?per_page=100&page=2>; rel="next", <https://api.github.com/repos/example/engos/actions/workflows?per_page=100&page=2>; rel="last"'})
                if page == 2:
                    return httpx.Response(200, json={"total_count": 2, "workflows": [{
                        "id": 102, "name": "Release", "path": ".github/workflows/release.yml", "state": "disabled_manually",
                        "created_at": "2026-09-21T08:00:00Z", "updated_at": "2026-09-28T09:30:00Z",
                    }]})
                self.fail(f"Unexpected GitHub Actions workflow page: {page}")
            if "/actions/runs/" in request.url.path and request.url.path.endswith("/artifacts"):
                run_id = request.url.path.rsplit("/", 2)[-2]
                if run_id == "201":
                    return httpx.Response(200, json={"total_count": 1, "artifacts": [{
                        "id": 41, "name": "release-archive", "size_in_bytes": 4096, "expired": False,
                        "created_at": "2026-09-29T09:36:00Z", "updated_at": "2026-09-29T09:37:00Z",
                        "expires_at": "2026-10-29T09:36:00Z", "digest": "sha256:do-not-store-digest",
                        "url": "https://api.github.com/artifacts/41?token=do-not-store-url",
                        "archive_download_url": "https://api.github.com/artifacts/41/zip?token=do-not-store-archive",
                        "workflow_run": {"id": 201, "head_branch": "main", "head_sha": "abc123"},
                    }]})
                return httpx.Response(200, json={"total_count": 0, "artifacts": []})
            if request.url.path.endswith("/actions/runs"):
                self.assertEqual("100", request.url.params["per_page"])
                return httpx.Response(200, json={"total_count": 2, "workflow_runs": [
                    {"id": 201, "name": "CI", "status": "completed", "conclusion": "success", "head_branch": "main", "head_sha": "abc123", "event": "push", "created_at": "2026-09-29T09:30:00Z", "run_started_at": "2026-09-29T09:31:00Z", "updated_at": "2026-09-29T09:35:00Z", "html_url": "https://github.com/example/engos/actions/runs/201"},
                    {"id": 202, "name": "Release", "status": "completed", "conclusion": "failure", "head_branch": "release/1", "event": "workflow_dispatch", "created_at": "2026-09-28T09:30:00Z", "run_started_at": "2026-09-28T09:30:00Z", "updated_at": "2026-09-28T09:35:00Z"},
                ]})
            self.fail(f"Unexpected GitHub Actions request: {request.url}")

        connection = SimpleNamespace(provider="github_actions")
        resource = SimpleNamespace(id="github-actions-resource", resource_type="repository", external_id="example/engos", name="example/engos", url=None)
        credentials = {"personal_access_token": "test-only-token"}
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], credentials)[resource.id]

        definitions = [record for record in records if record.object_type == "pipeline_definition"]
        marker = next(record for record in records if record.object_type == "github_actions_workflow_sync")
        runs = [record for record in records if record.object_type == "pipeline_run"]
        run_marker = next(record for record in records if record.object_type == "github_actions_run_sync")
        artifact_marker = next(record for record in records if record.object_type == "github_actions_artifact_sync")
        artifacts = [record for record in records if record.object_type == "pipeline_artifact"]
        self.assertEqual([1, 2], pages)
        self.assertEqual(["example/engos:101", "example/engos:102"], [record.external_id for record in definitions])
        self.assertEqual(".github/workflows/ci.yml", definitions[0].payload["workflow_path"])
        self.assertEqual("2026-09-29T09:30:00+00:00", definitions[0].payload["version_updated_at"])
        self.assertTrue(marker.payload["workflow_inventory_complete"])
        self.assertEqual(["example/engos:101", "example/engos:102"], marker.payload["workflow_ids"])
        self.assertEqual(["201", "202"], [record.external_id for record in runs])
        self.assertEqual([240, 300], [record.payload["duration_seconds"] for record in runs])
        self.assertTrue(run_marker.payload["run_window_complete"])
        self.assertTrue(run_marker.payload["run_history_complete"])
        self.assertEqual(["201", "202"], run_marker.payload["run_ids"])
        self.assertTrue(artifact_marker.payload["artifact_inventory_complete"])
        self.assertEqual(["201", "202"], artifact_marker.payload["build_run_ids"])
        self.assertEqual(1, len(artifacts))
        self.assertEqual(4096, artifacts[0].payload["size_bytes"])
        self.assertFalse(artifacts[0].payload["expired"])
        self.assertIsNone(artifacts[0].external_url)
        self.assertNotIn("private-author", str(records))
        self.assertNotIn("do-not-store-this", str(records))
        self.assertNotIn("test-only-token", str(records))
        self.assertNotIn("do-not-store-url", str(records))
        self.assertNotIn("do-not-store-archive", str(records))
        self.assertNotIn("do-not-store-digest", str(records))

    def test_github_actions_run_inventory_marks_bounded_window_without_claiming_full_history(self) -> None:
        page_requested: list[int] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/actions/workflows"):
                return httpx.Response(200, json={"total_count": 0, "workflows": []})
            if "/actions/runs/" in request.url.path and request.url.path.endswith("/artifacts"):
                return httpx.Response(200, json={"total_count": 0, "artifacts": []})
            if request.url.path.endswith("/actions/runs"):
                page_requested.append(int(request.url.params.get("page", "1")))
                self.assertEqual("100", request.url.params["per_page"])
                items = [{"id": run_id, "name": "CI", "status": "completed", "conclusion": "success", "created_at": "2026-09-29T09:30:00Z", "updated_at": "2026-09-29T09:35:00Z"} for run_id in range(1, 101)]
                return httpx.Response(200, json={"total_count": 120, "workflow_runs": items}, headers={"Link": '<https://api.github.com/repos/example/engos/actions/runs?per_page=100&page=2>; rel="next"'})
            self.fail(f"Unexpected GitHub Actions request: {request.url}")

        connection = SimpleNamespace(provider="github_actions")
        resource = SimpleNamespace(id="github-actions-resource", resource_type="repository", external_id="example/engos", name="example/engos", url=None)
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {"personal_access_token": "test-only-token"})[resource.id]

        marker = next(record for record in records if record.object_type == "github_actions_run_sync")
        artifact_marker = next(record for record in records if record.object_type == "github_actions_artifact_sync")
        runs = [record for record in records if record.object_type == "pipeline_run"]
        self.assertEqual([1], page_requested)
        self.assertEqual(100, len(runs))
        self.assertTrue(marker.payload["run_window_complete"])
        self.assertFalse(marker.payload["run_history_complete"])
        self.assertEqual(120, marker.payload["provider_total_count"])
        self.assertTrue(artifact_marker.payload["artifact_inventory_complete"])
        self.assertEqual(25, artifact_marker.payload["builds_checked"])

    def test_github_actions_reruns_record_previous_attempt_outcome(self) -> None:
        attempt_requests: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/actions/workflows"):
                return httpx.Response(200, json={"total_count": 0, "workflows": []})
            if "/actions/runs/" in path and path.endswith("/artifacts"):
                return httpx.Response(200, json={"total_count": 0, "artifacts": []})
            if "/attempts/" in path:
                attempt_requests.append(path)
                run_id, attempt = path.split("/runs/")[1].split("/attempts/")
                if run_id == "303":
                    return httpx.Response(403, json={"message": "must-not-persist"})
                return httpx.Response(200, json={"id": int(run_id), "run_attempt": int(attempt), "status": "completed", "conclusion": "failure"})
            if path.endswith("/actions/runs"):
                return httpx.Response(200, json={"total_count": 3, "workflow_runs": [
                    {"id": 301, "name": "CI", "status": "completed", "conclusion": "success", "run_attempt": 2, "created_at": "2026-11-20T09:00:00Z", "updated_at": "2026-11-20T09:30:00Z"},
                    {"id": 302, "name": "CI", "status": "completed", "conclusion": "success", "run_attempt": 1, "created_at": "2026-11-21T09:00:00Z", "updated_at": "2026-11-21T09:10:00Z"},
                    {"id": 303, "name": "CI", "status": "completed", "conclusion": "failure", "run_attempt": 3, "created_at": "2026-11-22T09:00:00Z", "updated_at": "2026-11-22T09:40:00Z"},
                ]})
            self.fail(f"Unexpected GitHub Actions request: {request.url}")

        connection = SimpleNamespace(provider="github_actions")
        resource = SimpleNamespace(id="github-actions-resource", resource_type="repository", external_id="example/engos", name="example/engos", url=None)
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {"personal_access_token": "test-only-token"})[resource.id]

        runs = {record.external_id: record.payload for record in records if record.object_type == "pipeline_run"}
        marker = next(record for record in records if record.object_type == "github_actions_run_sync")
        self.assertEqual(["/repos/example/engos/actions/runs/301/attempts/1", "/repos/example/engos/actions/runs/303/attempts/2"], attempt_requests)
        self.assertEqual(2, runs["301"]["run_attempt"])
        self.assertEqual("failure", runs["301"]["previous_attempt_conclusion"])
        self.assertNotIn("previous_attempt_conclusion", runs["302"])
        self.assertNotIn("previous_attempt_conclusion", runs["303"])
        self.assertFalse(marker.payload["rerun_inventory_complete"])
        self.assertTrue(marker.payload["run_window_complete"])
        self.assertNotIn("must-not-persist", str(records))

    def test_github_actions_artifact_permission_failure_keeps_run_sync_and_fails_closed(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/actions/workflows"):
                return httpx.Response(200, json={"total_count": 0, "workflows": []})
            if path.endswith("/actions/runs"):
                return httpx.Response(200, json={"total_count": 1, "workflow_runs": [{
                    "id": 501, "name": "Nightly", "status": "completed", "conclusion": "success",
                    "created_at": "2026-10-01T09:00:00Z", "updated_at": "2026-10-01T09:05:00Z",
                }]})
            if "/actions/runs/" in path and path.endswith("/artifacts"):
                return httpx.Response(403, json={"message": "must-not-persist"})
            self.fail(f"Unexpected GitHub Actions request: {request.url}")

        connection = SimpleNamespace(provider="github_actions")
        resource = SimpleNamespace(
            id="github-actions-resource", resource_type="repository", external_id="example/engos",
            name="example/engos", url=None,
        )
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(
                connection, [resource], {"personal_access_token": "test-only-token"},
            )[resource.id]

        self.assertTrue(any(record.object_type == "pipeline_run" for record in records))
        run_marker = next(record for record in records if record.object_type == "github_actions_run_sync")
        artifact_marker = next(record for record in records if record.object_type == "github_actions_artifact_sync")
        self.assertTrue(run_marker.payload["run_window_complete"])
        self.assertEqual("unavailable", artifact_marker.payload["status"])
        self.assertFalse(artifact_marker.payload["artifact_inventory_complete"])
        self.assertEqual("permission_or_feature_unavailable", artifact_marker.payload["availability_reason"])
        self.assertNotIn("must-not-persist", str(records))
        self.assertNotIn("test-only-token", str(records))

    def test_github_code_scanning_syncs_alerts_and_analyses_without_private_text_or_actors(self) -> None:
        alert_pages: list[int] = []
        pending_report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if request.method == "GET" and path.endswith("/dependency-graph/sbom/generate-report"):
                return httpx.Response(201, json={"sbom_url": f"https://api.github.com/repos/example/engos/dependency-graph/sbom/fetch-report/{pending_report_id}"})
            if path.endswith(f"/dependency-graph/sbom/fetch-report/{pending_report_id}"):
                return httpx.Response(202)
            if path == "/repos/example/engos":
                return httpx.Response(200, json={"default_branch": "main"})
            if path.endswith(("/issues", "/pulls", "/releases")):
                return httpx.Response(200, json=[])
            if path.endswith("/deployments"):
                return httpx.Response(200, json=[])
            if path.endswith("/environments"):
                return httpx.Response(403, json={"message": "permission unavailable"})
            if path.endswith("/branches"):
                if request.url.params.get("page") == "2":
                    return httpx.Response(200, json=[])
                return httpx.Response(200, json=[{
                    "name": "main", "protected": True,
                    "commit": {"sha": "a" * 40},
                }])
            if path.endswith("/rules/branches/main"):
                return httpx.Response(200, json=[])
            if path.endswith("/branches/main/protection"):
                return httpx.Response(403, json={"message": "classic protection permission unavailable"})
            if path.endswith("/code-scanning/alerts"):
                self.assertEqual("100", request.url.params["per_page"])
                self.assertEqual("all", request.url.params["state"])
                page = int(request.url.params["page"])
                alert_pages.append(page)
                item = {
                    "number": 21 + page,
                    "state": "open" if page == 1 else "fixed",
                    "created_at": "2026-09-28T09:00:00Z",
                    "updated_at": "2026-09-29T09:00:00Z",
                    "fixed_at": None if page == 1 else "2026-09-29T08:00:00Z",
                    "html_url": f"https://github.com/example/engos/code-scanning/{21 + page}",
                    "dismissed_by": {"login": "private-reviewer"},
                    "dismissed_comment": "private dismissal note",
                    "rule": {
                        "id": "py/sql-injection", "description": "SQL injection risk",
                        "severity": "error", "security_severity_level": "high",
                        "full_description": "do-not-store-rule-help",
                    },
                    "tool": {"name": "CodeQL", "version": "2.20.0"},
                    "most_recent_instance": {
                        "ref": "refs/heads/main", "commit_sha": "b" * 40,
                        "message": {"text": "do-not-store-source-message"},
                        "location": {"path": "src/auth.py", "start_line": 42, "end_line": 42},
                    },
                }
                link = {'Link': '<https://api.github.com/repos/example/engos/code-scanning/alerts?per_page=100&page=2>; rel="next"'} if page == 1 else {}
                return httpx.Response(200, json=[item], headers=link)
            if path.endswith("/code-scanning/analyses"):
                self.assertEqual("100", request.url.params["per_page"])
                return httpx.Response(200, json=[{
                    "id": 901, "ref": "refs/heads/main", "commit_sha": "c" * 40,
                    "created_at": "2026-09-29T09:30:00Z", "results_count": 2,
                    "rules_count": 12, "error": "", "tool": {"name": "CodeQL"},
                    "environment": "do-not-store-environment",
                }])
            if path.endswith("/secret-scanning/alerts"):
                self.assertEqual("true", request.url.params["hide_secret"])
                self.assertEqual("all", request.url.params["state"])
                self.assertEqual("100", request.url.params["per_page"])
                return httpx.Response(200, json=[{
                    "number": 71,
                    "state": "open",
                    "secret_type": "github_pat",
                    "secret_type_display_name": "GitHub Personal Access Token",
                    "validity": "active",
                    "publicly_leaked": False,
                    "push_protection_bypassed": False,
                    "secret": "ghp_CANARY_MUST_NEVER_BE_STORED",
                    "created_at": "2026-09-28T09:00:00Z",
                    "updated_at": "2026-09-29T09:00:00Z",
                    "resolution_comment": "private incident detail must not persist",
                    "resolved_by": {"login": "private-reviewer"},
                }])
            if path.endswith("/dependabot/alerts"):
                self.assertEqual("100", request.url.params["per_page"])
                self.assertEqual("open,fixed,dismissed,auto_dismissed", request.url.params["state"])
                return httpx.Response(200, json=[{
                    "number": 54, "state": "open",
                    "created_at": "2026-09-28T09:00:00Z", "updated_at": "2026-09-29T09:00:00Z",
                    "html_url": "https://github.com/example/engos/security/dependabot/54",
                    "dismissed_by": {"login": "private-reviewer"},
                    "dismissed_comment": "private dismissal note",
                    "dependency": {"manifest_path": "private/path/package-lock.json"},
                    "security_vulnerability": {
                        "severity": "moderate", "vulnerable_version_range": ">= 4.0.0, < 4.17.21",
                        "first_patched_version": {"identifier": "4.17.21"},
                        "package": {"ecosystem": "NPM", "name": "lodash"},
                    },
                    "security_advisory": {
                        "ghsa_id": "GHSA-xxxx-yyyy-zzzz", "cve_id": "CVE-2026-12345",
                        "summary": "do-not-store-advisory-description",
                    },
                }])
            self.fail(f"Unexpected GitHub request: {request.url}")

        connection = SimpleNamespace(provider="github")
        resource = SimpleNamespace(id="github-resource", resource_type="repository", external_id="example/engos", name="example/engos", url=None)
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {"personal_access_token": "test-only-token"})[resource.id]

        findings = [record for record in records if record.object_type == "security_finding"]
        scans = [record for record in records if record.object_type == "security_scan"]
        alert_marker = next(record for record in records if record.object_type == "github_code_scanning_alert_sync")
        analysis_marker = next(record for record in records if record.object_type == "github_code_scanning_analysis_sync")
        dependabot_marker = next(record for record in records if record.object_type == "github_dependabot_alert_sync")
        secret_marker = next(record for record in records if record.object_type == "github_secret_scanning_alert_sync")
        secret_alert = next(record for record in records if record.object_type == "secret_scan_finding")
        dependabot = next(record for record in findings if record.payload.get("source") == "github_dependabot")
        self.assertEqual([1, 2], alert_pages)
        self.assertEqual(["22", "23"], [record.external_id for record in findings if record.payload.get("source") == "github_code_scanning"])
        self.assertEqual("high", findings[0].payload["severity"])
        self.assertEqual("src/auth.py", findings[0].payload["file_path"])
        self.assertTrue(alert_marker.payload["alert_inventory_complete"])
        self.assertEqual(["22", "23"], alert_marker.payload["alert_ids"])
        self.assertEqual(["901"], [record.external_id for record in scans])
        self.assertTrue(analysis_marker.payload["analysis_window_complete"])
        self.assertEqual("dependabot:54", dependabot.external_id)
        self.assertEqual("npm", dependabot.payload["package_ecosystem"])
        self.assertEqual("lodash", dependabot.payload["package_name"])
        self.assertEqual("medium", dependabot.payload["severity"])
        self.assertEqual("4.17.21", dependabot.payload["first_patched_version"])
        self.assertEqual(["dependabot:54"], dependabot_marker.payload["alert_ids"])
        self.assertTrue(dependabot_marker.payload["alert_inventory_complete"])
        self.assertEqual("secret-scanning:71", secret_alert.external_id)
        self.assertEqual("open", secret_alert.payload["state"])
        self.assertEqual("active", secret_alert.payload["validity"])
        self.assertEqual(["secret-scanning:71"], secret_marker.payload["alert_ids"])
        self.assertTrue(secret_marker.payload["alert_inventory_complete"])
        self.assertNotIn("ghp_CANARY_MUST_NEVER_BE_STORED", str(records))
        self.assertNotIn("private incident detail must not persist", str(records))
        self.assertNotIn("private-reviewer", str(records))
        self.assertNotIn("private dismissal note", str(records))
        self.assertNotIn("do-not-store-rule-help", str(records))
        self.assertNotIn("do-not-store-source-message", str(records))
        self.assertNotIn("do-not-store-environment", str(records))
        self.assertNotIn("do-not-store-advisory-description", str(records))
        self.assertNotIn("private/path/package-lock.json", str(records))
        self.assertNotIn("test-only-token", str(records))

    def test_github_code_scanning_permission_or_feature_gap_does_not_fail_repository_sync(self) -> None:
        pending_report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if request.method == "GET" and path.endswith("/dependency-graph/sbom/generate-report"):
                return httpx.Response(201, json={"sbom_url": f"https://api.github.com/repos/example/engos/dependency-graph/sbom/fetch-report/{pending_report_id}"})
            if path.endswith(f"/dependency-graph/sbom/fetch-report/{pending_report_id}"):
                return httpx.Response(202)
            if path == "/repos/example/engos":
                return httpx.Response(200, json={"default_branch": "main"})
            if path.endswith(("/issues", "/pulls", "/releases")):
                return httpx.Response(200, json=[])
            if path.endswith("/deployments"):
                return httpx.Response(200, json=[])
            if path.endswith("/environments"):
                return httpx.Response(403, json={"message": "permission unavailable"})
            if path.endswith("/branches"):
                return httpx.Response(200, json=[])
            if path.endswith("/code-scanning/alerts") or path.endswith("/code-scanning/analyses"):
                return httpx.Response(403, json={"message": "Advanced Security is unavailable"})
            if path.endswith("/secret-scanning/alerts"):
                self.assertEqual("true", request.url.params["hide_secret"])
                return httpx.Response(403, json={"message": "Secret scanning permission unavailable"})
            if path.endswith("/dependabot/alerts"):
                return httpx.Response(403, json={"message": "Dependabot permission unavailable"})
            self.fail(f"Unexpected GitHub request: {request.url}")

        connection = SimpleNamespace(provider="github")
        resource = SimpleNamespace(id="github-resource", resource_type="repository", external_id="example/engos", name="example/engos", url=None)
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {"personal_access_token": "test-only-token"})[resource.id]

        self.assertTrue(any(record.object_type == "release_sync" for record in records))
        alert_marker = next(record for record in records if record.object_type == "github_code_scanning_alert_sync")
        analysis_marker = next(record for record in records if record.object_type == "github_code_scanning_analysis_sync")
        dependabot_marker = next(record for record in records if record.object_type == "github_dependabot_alert_sync")
        secret_marker = next(record for record in records if record.object_type == "github_secret_scanning_alert_sync")
        self.assertEqual("unavailable", alert_marker.payload["status"])
        self.assertEqual("unavailable", analysis_marker.payload["status"])
        self.assertEqual("unavailable", dependabot_marker.payload["status"])
        self.assertEqual("unavailable", secret_marker.payload["status"])
        self.assertFalse(any(record.object_type in {"security_finding", "security_scan"} for record in records))

    def test_azure_devops_team_selection_persists_validated_effort_and_done_mappings(self) -> None:
        connection = SimpleNamespace(id="connection-ado", project_id="project-1", provider="azure_devops")
        resource = SimpleNamespace(
            id="ado-team-resource", connection_id=connection.id, resource_type="ado_team",
            selected=False, metadata_json={"project_id": "project-guid"},
        )
        mapping = {
            "requirements": [], "development": [], "qa": [], "release": [], "done": ["Finished"],
            "handoff_ready": [], "not_started": [], "blocked": [],
        }
        effort_field = "Microsoft.VSTS.Scheduling.Effort"
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    workflow_phase_mappings={resource.id: mapping},
                    effort_field_mappings={resource.id: effort_field},
                    allocation_effort_unit_mappings={resource.id: "hours"},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual(effort_field, resource.metadata_json["_engos_velocity_effort_field"])
        self.assertEqual("hours", resource.metadata_json["_engos_allocation_effort_unit"])
        self.assertEqual(mapping, resource.metadata_json["_engos_workflow_phase_mapping"])
        self.assertEqual(1, record_audit.call_args.args[-1]["allocation_effort_unit_mapping_count"])
        self.assertNotIn("hours", str(record_audit.call_args.args[-1]))
        db.commit.assert_called_once()

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as invalid_unit:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        allocation_effort_unit_mappings={resource.id: "points"},
                    ),
                    SimpleNamespace(),
                    db,
                )
        self.assertEqual(422, invalid_unit.exception.status_code)


class SonarQubeIngestionTests(unittest.TestCase):
    def test_provider_is_read_only_and_requires_a_bearer_token(self) -> None:
        provider = PROVIDER_BY_ID["sonarqube"]
        self.assertEqual("read_only", provider.access_mode)
        self.assertTrue(any(field.secret and field.key == "api_token" for field in provider.fields))

    def test_discovery_uses_authenticated_bounded_project_inventory(self) -> None:
        requested_pages: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("Bearer sonar-read-token", request.headers.get("authorization"))
            if request.url.path.endswith("/api/authentication/validate"):
                return httpx.Response(200, json={"valid": True})
            if request.url.path.endswith("/api/projects/search"):
                requested_pages.append(request.url.params["p"])
                self.assertEqual("engos-org", request.url.params["organization"])
                self.assertEqual("TRK", request.url.params["qualifiers"])
                return httpx.Response(200, json={
                    "components": [{"key": "engos:api", "name": "EngOS API", "qualifier": "TRK", "visibility": "private"}],
                    "paging": {"pageIndex": 1, "pageSize": 100, "total": 1},
                })
            self.fail(f"Unexpected SonarQube discovery request: {request.url}")

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("sonarqube", {
                "base_url": "https://sonarcloud.io",
                "organization": "engos-org",
                "api_token": "sonar-read-token",
            })

        self.assertEqual(["1"], requested_pages)
        self.assertEqual("sonarqube_project", verified.resources[0].resource_type)
        self.assertEqual("engos:api", verified.resources[0].external_id)
        self.assertEqual("complete", verified.safe_settings["project_discovery_status"])
        self.assertNotIn("sonar-read-token", str(verified))

    def test_selected_project_sync_keeps_only_allowlisted_latest_measures(self) -> None:
        token = "sonar-private-read-token"
        requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            self.assertEqual(f"Bearer {token}", request.headers.get("authorization"))
            if request.url.path.endswith("/api/measures/component"):
                self.assertEqual("engos:api", request.url.params["component"])
                self.assertIn("sqale_index", request.url.params["metricKeys"])
                return httpx.Response(200, json={"component": {
                    "key": "engos:api", "name": "EngOS API", "qualifier": "TRK",
                    "measures": [
                        {"metric": "alert_status", "value": "OK"},
                        {"metric": "sqale_rating", "value": "2"},
                        {"metric": "sqale_index", "value": "135"},
                        {"metric": "open_issues", "value": "7"},
                        {"metric": "ncloc", "value": "2400"},
                        {"metric": "unrequested_private_metric", "value": "discard-me"},
                    ],
                }})
            if request.url.path.endswith("/api/project_analyses/search"):
                self.assertEqual("engos:api", request.url.params["project"])
                return httpx.Response(200, json={"analyses": [{"date": "2026-10-04T12:30:00+0000"}]})
            self.fail(f"Unexpected SonarQube ingestion request: {request.url}")

        connection = SimpleNamespace(provider="sonarqube", settings={
            "base_url": "https://sonarcloud.io", "organization": "engos-org",
        })
        resource = SimpleNamespace(
            id="sonarqube-resource", resource_type="sonarqube_project", external_id="engos:api",
            name="EngOS API", metadata_json={"key": "engos:api"},
        )
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_ingestion.httpx.Client", return_value=client):
            records = fetch_selected_records(connection, [resource], {
                "base_url": "https://sonarcloud.io", "organization": "engos-org", "api_token": token,
            })[resource.id]

        self.assertEqual(2, len(records))
        snapshot, marker = records
        self.assertEqual("sonarqube_project_measures", snapshot.object_type)
        self.assertEqual({"alert_status": "OK", "sqale_rating": "2", "sqale_index": "135", "open_issues": "7", "ncloc": "2400"}, snapshot.payload["measures"])
        self.assertEqual("2026-10-04T12:30:00+00:00", snapshot.source_updated_at.isoformat())
        self.assertEqual("sonarqube_project_measure_sync", marker.object_type)
        self.assertTrue(marker.payload["inventory_complete"])
        self.assertEqual("2026-10-04T12:30:00+00:00", marker.payload["analysis_date"])
        self.assertNotIn(token, str(records))
        self.assertNotIn("discard-me", str(records))
        self.assertEqual(2, len(requests))


class SlackHistoryIngestionTests(unittest.TestCase):
    def test_history_signals_do_not_retain_message_content_or_author_identity(self) -> None:
        resource = SimpleNamespace(external_id="C0C7S5ZCB1A", name="#all-engos")
        def respond(request):
            return httpx.Response(200, json={"ok": True, "messages": [{
                "ts": "1791700000.000001", "text": "private-message-body", "user": "private-author-id",
                "thread_ts": "1791699999.000001", "blocks": [{"text": "private-block-body"}],
            }]})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            records = _slack_records(client, resource, {"bot_token": "test-token"})
        self.assertEqual(2, len(records))
        self.assertEqual("communication_signal", records[0].object_type)
        self.assertEqual("slack_thread_activity", records[1].object_type)
        self.assertNotIn("private-", str(records))
        self.assertNotIn("text", records[0].payload)
        self.assertNotIn("author_id", records[0].payload)

    def test_channel_membership_failure_has_actionable_safe_error(self) -> None:
        token = "xoxb-test-token"

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("POST", request.method)
            self.assertEqual("Bearer " + token, request.headers.get("authorization"))
            return httpx.Response(200, json={"ok": False, "error": "not_in_channel", "debug": "must-not-leak"})

        resource = SimpleNamespace(external_id="C0C7S5ZCB1A", name="#all-engos")
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            with self.assertRaises(ConnectorError) as raised:
                _slack_records(client, resource, {"bot_token": token})

        self.assertEqual("slack_app_not_in_channel", raised.exception.code)
        self.assertIn("Add the EngOS app", str(raised.exception))
        self.assertNotIn(token, str(raised.exception))
        self.assertNotIn("must-not-leak", str(raised.exception))


class PrometheusIngestionTests(unittest.TestCase):
    def setUp(self) -> None:
        import socket
        private = patch("socket.getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.20.0.5", 0))])
        private.start()
        self.addCleanup(private.stop)
        trends = patch("app.observability_trends.trend_records", return_value=[])
        trends.start()
        self.addCleanup(trends.stop)

    def test_metric_sync_is_complete_and_arbitrary_labels_are_not_persisted(self) -> None:
        resource = SimpleNamespace(id="prometheus-resource", external_id="ALERTS")
        private_label = "private-alert-name-and-host"
        response_data = {
            "data": {"result": [{
                "metric": {"alertname": private_label, "alertstate": "firing", "instance": "private-host.internal", "quantile": "0.95"},
                "value": [1790931600, "1"],
            }]},
        }
        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch("app.integration_ingestion._json", return_value=response_data) as request:
            records = _prometheus_records(
                Mock(), resource,
                {"base_url": "https://prometheus.example.test", "bearer_token": "private-prometheus-token"},
            )
            records = [record for record in records if not record.object_type.startswith("prometheus_trend")]

        self.assertEqual(2, len(records))
        sample, marker = records
        self.assertEqual("monitoring_metric", sample.object_type)
        self.assertTrue(sample.external_id.startswith("ALERTS:"))
        self.assertEqual("firing", sample.payload["alert_state"])
        self.assertEqual(0.95, sample.payload["quantile"])
        self.assertNotIn("labels", sample.payload)
        self.assertNotIn(private_label, str(records))
        self.assertNotIn("private-host.internal", str(records))
        self.assertNotIn("private-prometheus-token", str(records))
        self.assertEqual("prometheus_metric_sync", marker.object_type)
        self.assertTrue(marker.payload["inventory_complete"])
        self.assertEqual([sample.external_id], marker.payload["sample_ids"])
        self.assertEqual("ALERTS", marker.payload["metric_name"])
        self.assertEqual("GET", request.call_args_list[0].args[1])
        self.assertEqual("https://prometheus.example.test/api/v1/query", request.call_args_list[0].args[2])
        self.assertEqual("https://prometheus.example.test/api/v1/query_range", request.call_args_list[1].args[2])

        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch("app.integration_ingestion._json", return_value={"data": {"result": []}}):
            empty_records = _prometheus_records(
                Mock(), resource, {"base_url": "https://prometheus.example.test"},
            )
        self.assertEqual(1, len(empty_records))
        self.assertEqual("prometheus_metric_sync", empty_records[0].object_type)
        self.assertTrue(empty_records[0].payload["inventory_complete"])
        self.assertEqual([], empty_records[0].payload["sample_ids"])

    def test_metric_sync_retains_only_the_explicit_service_label(self) -> None:
        resource = SimpleNamespace(
            id="prometheus-service-resource",
            external_id="service_availability_ratio",
            metadata_json={"_engos_prometheus_service_label": "service"},
        )
        response_data = {
            "data": {"result": [{
                "metric": {
                    "service": "checkout-api",
                    "instance": "checkout-17.internal:9090",
                    "pod": "checkout-api-6f7c9d",
                },
                "value": [1790931600, "0.99"],
            }]},
        }

        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch(
            "app.integration_ingestion._json", return_value=response_data,
        ):
            records = _prometheus_records(
                Mock(), resource, {"base_url": "https://prometheus.example.test"},
            )

        sample, marker = records
        self.assertEqual("service", sample.payload["service_label_key"])
        self.assertEqual("checkout-api", sample.payload["service_identity"])
        self.assertNotIn("instance", sample.payload)
        self.assertNotIn("pod", sample.payload)
        self.assertEqual("service", marker.payload["service_label_key"])

    def test_metric_sync_persists_only_configured_throughput_unit_and_service_identity(self) -> None:
        resource = SimpleNamespace(
            id="prometheus-throughput-resource",
            external_id="api_requests_per_second",
            metadata_json={
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_throughput_unit": "requests_per_second",
            },
        )
        response_data = {
            "data": {"result": [{
                "metric": {"service": "checkout-api", "instance": "private.internal:9090"},
                "value": [1790931600, "12.5"],
            }]},
        }

        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch(
            "app.integration_ingestion._json", return_value=response_data,
        ):
            records = _prometheus_records(
                Mock(), resource, {"base_url": "https://prometheus.example.test"},
            )

        sample, marker = records
        self.assertEqual("checkout-api", sample.payload["service_identity"])
        self.assertEqual("requests_per_second", sample.payload["throughput_unit"])
        self.assertNotIn("instance", sample.payload)
        self.assertEqual("requests_per_second", marker.payload["throughput_unit"])

    def test_prometheus_throughput_semantics_reject_cumulative_counters_and_unknown_units(self) -> None:
        from app.prometheus_semantics import (
            clean_prometheus_throughput_unit,
            prometheus_metric_supports_throughput,
        )

        self.assertTrue(prometheus_metric_supports_throughput("api_requests_per_second"))
        self.assertTrue(prometheus_metric_supports_throughput("api_request_rate"))
        self.assertFalse(prometheus_metric_supports_throughput("api_requests_total"))
        self.assertEqual(
            "requests_per_second",
            clean_prometheus_throughput_unit("requests_per_second", "api_requests_per_second"),
        )
        with self.assertRaises(ValueError):
            clean_prometheus_throughput_unit("requests_per_second", "api_requests_total")
        with self.assertRaises(ValueError):
            clean_prometheus_throughput_unit("unknown", "api_requests_per_second")

    def test_prometheus_utilization_requires_explicit_signal_and_unit(self) -> None:
        from app.prometheus_semantics import (
            clean_prometheus_utilization_target_percent,
            prometheus_metric_supports_utilization,
        )

        self.assertTrue(prometheus_metric_supports_utilization("container_cpu_utilization_ratio"))
        self.assertTrue(prometheus_metric_supports_utilization("container_memory_usage_percent"))
        self.assertFalse(prometheus_metric_supports_utilization("container_memory_usage_bytes"))
        self.assertFalse(prometheus_metric_supports_utilization("container_usage_total_percent"))
        self.assertEqual(
            85.0,
            clean_prometheus_utilization_target_percent(85, "container_cpu_utilization_ratio"),
        )
        for value in (0, 100.1, True, float("nan")):
            with self.assertRaises(ValueError):
                clean_prometheus_utilization_target_percent(value, "container_cpu_utilization_ratio")
        with self.assertRaises(ValueError):
            clean_prometheus_utilization_target_percent(85, "http_request_error_ratio")

    def test_prometheus_utilization_ingestion_fingerprints_explicit_target_without_retaining_raw_labels(self) -> None:
        resource = SimpleNamespace(
            id="prometheus-utilization-resource",
            external_id="container_cpu_utilization_ratio",
            metadata_json={
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_utilization_target_percent": 85.0,
            },
        )
        observed_at = datetime.now(timezone.utc).timestamp()

        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch(
            "app.integration_ingestion._json",
            return_value={"status": "success", "data": {"resultType": "vector", "result": [
                {"metric": {"service": "checkout-api", "instance": "private-host-one"}, "value": [observed_at, "0.72"]},
                {"metric": {"service": "checkout-api", "instance": "private-host-two"}, "value": [observed_at, "0.93"]},
            ]}},
        ):
            records = _prometheus_records(
                Mock(), resource, {"base_url": "https://prometheus.example.test", "bearer_token": "private-token"},
            )

        samples = [record for record in records if record.object_type == "monitoring_metric"]
        marker = next(record for record in records if record.object_type == "prometheus_metric_sync")
        self.assertEqual(2, len(samples))
        self.assertTrue(all(record.payload["utilization_mapping_fingerprint"] for record in samples))
        self.assertEqual(samples[0].payload["utilization_mapping_fingerprint"], marker.payload["utilization_mapping_fingerprint"])
        self.assertTrue(all(record.payload["service_identity"] == "checkout-api" for record in samples))
        self.assertTrue(all("target" not in record.payload for record in samples))
        self.assertNotIn("private-host-one", str(records))
        self.assertNotIn("private-host-two", str(records))
        self.assertNotIn("private-token", str(records))

    def test_prometheus_query_mapping_keeps_only_exact_identity_match_metadata(self) -> None:
        resource = SimpleNamespace(
            id="prometheus-query-resource",
            external_id="api_request_latency_p95_ms",
            metadata_json={
                "_engos_prometheus_query_mapping": {
                    "label_key": "query_name",
                    "identity": "getCustomerById",
                },
            },
        )

        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch(
            "app.integration_ingestion._json",
            return_value={"status": "success", "data": {"resultType": "vector", "result": [
                {"metric": {"query_name": "getCustomerById", "instance": "private-1"}, "value": [1790931600, "25"]},
                {"metric": {"query_name": "anotherQuery", "instance": "private-2"}, "value": [1790931600, "999"]},
            ]}},
        ):
            records = _prometheus_records(
                Mock(), resource, {"base_url": "https://prometheus.example.test", "bearer_token": "private-token"},
            )

        samples = [record for record in records if record.object_type == "monitoring_metric"]
        marker = next(record for record in records if record.object_type == "prometheus_metric_sync")
        self.assertEqual([True, False], [record.payload["query_identity_matches"] for record in samples])
        self.assertTrue(all(record.payload["query_mapping_fingerprint"] for record in samples))
        self.assertEqual(samples[0].payload["query_mapping_fingerprint"], marker.payload["query_mapping_fingerprint"])
        self.assertNotIn("getCustomerById", str(records))
        self.assertNotIn("anotherQuery", str(records))
        self.assertNotIn("private-1", str(records))
        self.assertNotIn("private-token", str(records))

    def test_reliability_history_uses_bounded_range_and_retains_only_service_outage_transitions(self) -> None:
        resource = SimpleNamespace(
            id="prometheus-history-resource",
            external_id="service_availability_ratio",
            metadata_json={
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_outage_threshold": 0.9,
            },
        )
        private_instance = "checkout-17.internal:9090"
        calls: list[tuple[str, dict[str, object]]] = []

        def respond(client: object, method: str, url: str, **kwargs: object) -> dict[str, object]:
            params = kwargs.get("params")
            assert isinstance(params, dict)
            calls.append((url, params))
            if url.endswith("/api/v1/query"):
                return {"status": "success", "data": {"resultType": "vector", "result": [{
                    "metric": {"service": "checkout-api", "instance": private_instance},
                    "value": [params.get("time", 1790931600), "1"],
                }]}}
            if url.endswith("/api/v1/query_range"):
                start = float(params["start"])
                step = float(str(params["step"]).removesuffix("s"))
                values = [
                    [start + index * step, "0.8" if 10 <= index <= 14 else "1"]
                    for index in range(7 * 24 * 4 + 1)
                ]
                return {"status": "success", "data": {"resultType": "matrix", "result": [{
                    "metric": {"service": "checkout-api", "instance": private_instance},
                    "values": values,
                }]}}
            raise AssertionError(f"Unexpected Prometheus endpoint: {url}")

        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch(
            "app.integration_ingestion._json", side_effect=respond,
        ):
            records = _prometheus_records(
                Mock(), resource, {"base_url": "https://prometheus.example.test", "bearer_token": "private-token"},
            )

        range_call = next(call for call in calls if call[0].endswith("/api/v1/query_range") and call[1].get("step") != "3600s")
        history = next(record for record in records if record.object_type == "monitoring_metric_history")
        history_marker = next(record for record in records if record.object_type == "prometheus_history_sync")
        self.assertEqual(7 * 24 * 60 * 60, float(range_call[1]["end"]) - float(range_call[1]["start"]))
        self.assertEqual("900s", range_call[1]["step"])
        self.assertEqual(7 * 24 * 4 + 1, history.payload["samples_seen"])
        self.assertEqual(1, len(history.payload["outages"]))
        outage = history.payload["outages"][0]
        self.assertEqual(4500, outage["recovery_duration_seconds"])
        self.assertTrue(outage["onset_observed"])
        self.assertTrue(outage["recovery_observed"])
        self.assertEqual([history.external_id], history_marker.payload["series_ids"])
        self.assertTrue(history_marker.payload["history_complete"])
        self.assertEqual("checkout-api", history.payload["service_identity"])
        self.assertNotIn(private_instance, str(records))
        self.assertNotIn("private-token", str(records))
        self.assertNotIn("values", str(records))

    def test_reliability_history_incomplete_range_is_not_persisted_as_a_complete_series(self) -> None:
        resource = SimpleNamespace(
            id="prometheus-history-incomplete",
            external_id="service_availability_ratio",
            metadata_json={
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_outage_threshold": 0.9,
            },
        )

        def respond(client: object, method: str, url: str, **kwargs: object) -> dict[str, object]:
            if url.endswith("/api/v1/query"):
                return {"status": "success", "data": {"resultType": "vector", "result": [{
                    "metric": {"service": "checkout-api"}, "value": [1790931600, "1"],
                }]}}
            if url.endswith("/api/v1/query_range"):
                return {"status": "success", "data": {"resultType": "matrix", "result": [{
                    "metric": {"service": "checkout-api"}, "values": [[1790931600, "1"]],
                }]}}
            raise AssertionError(f"Unexpected Prometheus endpoint: {url}")

        with patch("app.integration_ingestion._custom_url", return_value="https://prometheus.example.test"), patch(
            "app.integration_ingestion._json", side_effect=respond,
        ):
            records = _prometheus_records(Mock(), resource, {"base_url": "https://prometheus.example.test"})

        marker = next(record for record in records if record.object_type == "prometheus_history_sync")
        self.assertFalse(marker.payload["history_complete"])
        self.assertEqual([], marker.payload["series_ids"])
        self.assertFalse(any(record.object_type == "monitoring_metric_history" for record in records))


class ProviderIdentityMappingApiTests(unittest.TestCase):
    def test_explicit_mapping_is_scoped_audited_and_used_by_my_story(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__, ProviderIdentityMapping.__table__, AuditEvent.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        identity_hash = hashlib.sha256(b"jira-user:private-account-id").hexdigest()
        test_identity_hash = hashlib.sha256(b"jira-user:private-test-account-id").hexdigest()
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            owner = User(id="identity-owner", subject="identity-owner-subject", display_name="Connection Owner", role="Admin")
            member = User(id="identity-member", subject="identity-member-subject", display_name="Workspace Developer", role="Developer")
            outsider = User(id="identity-outsider", subject="identity-outsider-subject", display_name="Outside User", role="Admin")
            workspace = Workspace(id="identity-workspace", name="Identity Workspace", slug="identity-workspace")
            project = Project(id="identity-project", workspace_id=workspace.id, name="Identity Project", slug="identity-project")
            db.add_all([owner, member, outsider, workspace, project])
            db.flush()
            db.add_all([
                WorkspaceMembership(id="identity-owner-membership", workspace_id=workspace.id, user_id=owner.id, role="Admin"),
                WorkspaceMembership(id="identity-member-membership", workspace_id=workspace.id, user_id=member.id, role="Developer"),
            ])
            connection = IntegrationConnection(
                id="identity-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=owner.id, provider="jira", external_account_id="jira-account",
                auth_type="api_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="identity-resource", connection_id=connection.id, resource_type="board_project",
                external_id="ENG", name="EngOS Jira", selected=True,
                metadata_json={"_engos_test_case_type_aliases": ["QA Test"]},
            )
            sync = IntegrationSyncRun(
                id="identity-sync", connection_id=connection.id, status="completed",
                started_at=now - timedelta(minutes=1), completed_at=now,
            )
            inventory = SourceRecord(
                id="identity-inventory", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                external_id="ENG", title="Jira work-item inventory",
                payload={"source": "jira", "status": "completed", "work_item_ids": ["ENG-201", "ENG-202"], "work_item_inventory_complete": True},
                source_updated_at=now, ingested_at=now,
            )
            item = SourceRecord(
                id="identity-source-record", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                external_id="ENG-201", title="Private assignee story",
                payload={
                    "source": "jira", "issue_type": "Story", "status": "Open",
                    "assignee": "Private Provider Person", "assignee_identity_hash": None,
                    "assignee_provider_identity_hash": identity_hash,
                },
                source_updated_at=now, ingested_at=now,
            )
            test_case_work_item = SourceRecord(
                id="identity-test-case-work-item", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                external_id="ENG-202", title="Private provider test assignment",
                payload={
                    "source": "jira", "issue_type": "QA Test", "status": "Ready",
                    "assignee": "Private Test Owner", "assignee_identity_hash": None,
                    "assignee_provider_identity_hash": test_identity_hash,
                },
                source_updated_at=now, ingested_at=now,
            )
            test_case = SourceRecord(
                id="identity-test-case", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="test_case",
                external_id="ENG-202", title="Private provider test assignment",
                payload={
                    "source": "jira", "status": "Ready", "assignee": "Private Test Owner",
                    "assignee_identity_hash": None,
                    "assignee_provider_identity_hash": test_identity_hash,
                },
                source_updated_at=now, ingested_at=now,
            )
            test_case_inventory = SourceRecord(
                id="identity-test-case-inventory", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="jira_test_case_sync",
                external_id="ENG", title="Jira Test Case inventory",
                payload={
                    "source": "jira", "status": "completed", "test_case_inventory_complete": True,
                    "test_case_ids": ["ENG-202"],
                    "type_classification_fingerprint": calculate_test_case_type_fingerprint(resource.metadata_json),
                },
                source_updated_at=now, ingested_at=now,
            )
            db.add_all([connection, resource, sync, inventory, item, test_case_work_item, test_case, test_case_inventory])
            db.commit()

            owner_principal = Principal(subject=owner.subject, display_name=owner.display_name, role="Admin")
            target_principal = Principal(subject=member.subject, display_name=member.display_name, role="Developer")
            candidate_result = list_provider_assignee_identities(connection.id, owner_principal, db)
            self.assertEqual("ready", candidate_result["status"])
            self.assertEqual("ready", candidate_result["test_case_status"])
            self.assertEqual(2, len(candidate_result["identities"]))
            candidate = next(identity for identity in candidate_result["identities"] if identity["display_name"] == "Private Provider Person")
            test_candidate = next(identity for identity in candidate_result["identities"] if identity["display_name"] == "Private Test Owner")
            self.assertEqual(item.id, candidate["source_record_id"])
            self.assertEqual("Private Provider Person", candidate["display_name"])
            self.assertEqual(1, candidate["record_count"])
            self.assertEqual(["Work item"], candidate["record_types"])
            self.assertEqual(test_case.id, test_candidate["source_record_id"])
            self.assertEqual(["Test Case"], test_candidate["record_types"])
            self.assertNotIn(identity_hash, str(candidate_result))
            self.assertNotIn("private-account-id", str(candidate_result))
            # The boolean automatic_email_match flag is allowed; no email value or other email field is.
            without_match_flag = {**candidate_result, "identities": [{key: value for key, value in identity.items() if key != "automatic_email_match"} for identity in candidate_result["identities"]]}
            self.assertNotIn("email", str(without_match_flag).casefold())
            self.assertNotIn("@", str(candidate_result))

            with self.assertRaises(HTTPException) as forbidden:
                list_provider_assignee_identities(connection.id, target_principal, db)
            self.assertEqual(403, forbidden.exception.status_code)

            with self.assertRaises(HTTPException) as foreign_member:
                map_provider_assignee_identity(
                    connection.id,
                    ProviderIdentityMappingInput(source_record_id=item.id, user_id=outsider.id),
                    owner_principal,
                    db,
                )
            self.assertEqual(422, foreign_member.exception.status_code)

            with self.assertRaises(HTTPException) as stale_candidate:
                map_provider_assignee_identity(
                    connection.id,
                    ProviderIdentityMappingInput(source_record_id="not-a-current-record", user_id=member.id),
                    owner_principal,
                    db,
                )
            self.assertEqual(409, stale_candidate.exception.status_code)

            mapped = map_provider_assignee_identity(
                connection.id,
                ProviderIdentityMappingInput(source_record_id=item.id, user_id=member.id),
                owner_principal,
                db,
            )
            self.assertEqual(member.id, mapped["mapping"]["user_id"])
            self.assertNotIn(identity_hash, str(mapped))
            mapped_test_case = map_provider_assignee_identity(
                connection.id,
                ProviderIdentityMappingInput(source_record_id=test_case.id, user_id=owner.id),
                owner_principal,
                db,
            )
            self.assertEqual(owner.id, mapped_test_case["mapping"]["user_id"])
            self.assertNotIn(test_identity_hash, str(mapped_test_case))
            current_rows = [inventory, item, test_case_work_item, test_case, test_case_inventory]
            metric = _metric_value(db, project, "My Story", current_rows, principal_user_id=member.id)
            self.assertEqual("1", metric["metric"]["value"])
            self.assertEqual("selected_email_or_mapped_work_item_assignments", metric["provenance"]["source"])
            queue_metric = _metric_value(db, project, "My Test Queue", current_rows, principal_user_id=owner.id)
            self.assertEqual("1", queue_metric["metric"]["value"])
            self.assertEqual("ENG-202", queue_metric["test_cases"][0]["id"])
            workspace_metric = _workspace_metric_value(db, workspace, "My Story", principal_user_id=member.id)
            self.assertEqual("1", workspace_metric["metric"]["value"])
            self.assertEqual(workspace.id, workspace_metric["provenance"]["workspace_id"])

            audits = db.scalars(select(AuditEvent).where(AuditEvent.action == "integration.assignee_identity_mapped")).all()
            self.assertEqual(2, len(audits))
            audit = next(event for event in audits if event.details["target_user_id"] == member.id)
            self.assertEqual(member.id, audit.details["target_user_id"])
            self.assertNotIn(identity_hash, str(audit.details))
            self.assertNotIn("private-account-id", str(audit.details))
            self.assertTrue(all(test_identity_hash not in str(event.details) for event in audits))

            removed = unmap_provider_assignee_identity(connection.id, mapped["mapping"]["id"], owner_principal, db)
            self.assertEqual("unmapped", removed["status"])
            unmapped_metric = _metric_value(db, project, "My Story", current_rows, principal_user_id=member.id)
            self.assertEqual("N/A", unmapped_metric["metric"]["value"])
        engine.dispose()

    def test_gitlab_multi_assignee_identity_mapping_feeds_my_story(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__, ProviderIdentityMapping.__table__, AuditEvent.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        first_hash = hashlib.sha256(b"gitlab-user:2701").hexdigest()
        second_hash = hashlib.sha256(b"gitlab-user:2702").hexdigest()
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            owner = User(id="gitlab-map-owner", subject="gitlab-map-owner", display_name="GitLab Admin", role="Admin")
            member = User(id="gitlab-map-member", subject="gitlab-map-member", display_name="GitLab Developer", role="Developer")
            workspace = Workspace(id="gitlab-map-workspace", name="GitLab Workspace", slug="gitlab-workspace")
            project = Project(id="gitlab-map-project", workspace_id=workspace.id, name="GitLab Project", slug="gitlab-project")
            db.add_all([owner, member, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="gitlab-map-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=owner.id, provider="gitlab_ci", external_account_id="gitlab-account",
                auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="gitlab-map-resource", connection_id=connection.id, resource_type="gitlab_project",
                external_id="123", name="GitLab Project", selected=True,
            )
            sync = IntegrationSyncRun(
                id="gitlab-map-sync", connection_id=connection.id, status="completed", records_saved=2,
                started_at=now - timedelta(seconds=1),
            )
            item = SourceRecord(
                id="gitlab-map-item", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                external_id="9001", title="Issue assigned to two people",
                payload={
                    "source": "gitlab", "state": "opened", "status": "opened", "issue_type": "issue",
                    "assignee": "GitLab Person A, GitLab Person B",
                    "assignee_names": ["GitLab Person A", "GitLab Person B"],
                    "assignee_provider_identity_hashes": [first_hash, second_hash],
                    "assignee_identity_unavailable": False,
                },
                source_updated_at=now,
            )
            inventory = SourceRecord(
                id="gitlab-map-inventory", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                external_id="123", title="GitLab work-item inventory",
                payload={
                    "source": "gitlab", "status": "completed", "work_item_ids": ["9001"],
                    "work_item_inventory_complete": True,
                },
                source_updated_at=now,
            )
            milestone = SourceRecord(
                id="gitlab-map-milestone", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="milestone",
                external_id="3101", title="GitLab Q4 delivery",
                payload={
                    "source": "gitlab", "state": "active", "start_date": "2026-10-01",
                    "due_date": "2026-10-31",
                },
                source_updated_at=now, ingested_at=now,
            )
            stale_milestone = SourceRecord(
                id="gitlab-map-stale-milestone", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="milestone",
                external_id="3099", title="Stale GitLab milestone",
                payload={"source": "gitlab", "state": "active", "due_date": "2026-10-20"},
                source_updated_at=now - timedelta(days=2), ingested_at=now,
            )
            milestone_inventory = SourceRecord(
                id="gitlab-map-milestone-inventory", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="gitlab_milestone_sync",
                external_id="123", title="GitLab milestone inventory",
                payload={
                    "source": "gitlab", "status": "completed", "milestone_ids": ["3101"],
                    "milestone_inventory_complete": True,
                },
                source_updated_at=now, ingested_at=now,
            )
            db.add_all([
                WorkspaceMembership(id="gitlab-map-owner-membership", workspace_id=workspace.id, user_id=owner.id, role="Admin"),
                WorkspaceMembership(id="gitlab-map-member-membership", workspace_id=workspace.id, user_id=member.id, role="Developer"),
                connection, resource, sync, item, inventory, milestone, stale_milestone, milestone_inventory,
            ])
            db.commit()

            owner_principal = Principal(subject=owner.subject, display_name=owner.display_name, role="Admin")
            identities = list_provider_assignee_identities(connection.id, owner_principal, db)
            self.assertEqual("ready", identities["status"])
            self.assertEqual(2, len(identities["identities"]))
            second_candidate = next(identity for identity in identities["identities"] if identity["display_name"] == "GitLab Person B")
            self.assertEqual(item.id, second_candidate["source_record_id"])
            self.assertEqual(1, second_candidate["identity_index"])
            self.assertNotIn("2701", str(identities))
            self.assertNotIn("2702", str(identities))

            rows = [item, inventory, milestone, stale_milestone, milestone_inventory]
            roadmap = _metric_value(db, project, "Milestone Roadmap", rows)
            self.assertEqual("1", roadmap["metric"]["value"])
            self.assertIn("GitLab Q4 delivery", str(roadmap["details"]))
            self.assertNotIn("Stale GitLab milestone", str(roadmap["details"]))
            workspace_roadmap = _workspace_metric_value(db, workspace, "Milestone Roadmap")
            self.assertEqual("1", workspace_roadmap["metric"]["value"])
            self.assertEqual(workspace.id, workspace_roadmap["provenance"]["workspace_id"])

            sync.status = "failed"
            failed_sync_roadmap = _metric_value(db, project, "Milestone Roadmap", rows)
            self.assertEqual("N/A", failed_sync_roadmap["metric"]["value"])
            sync.status = "completed"

            milestone_inventory.payload = {
                **milestone_inventory.payload,
                "status": "partial",
                "milestone_inventory_complete": False,
            }
            incomplete_roadmap = _metric_value(db, project, "Milestone Roadmap", rows)
            self.assertEqual("N/A", incomplete_roadmap["metric"]["value"])
            self.assertIn("incomplete", incomplete_roadmap["description"].casefold())
            milestone_inventory.payload = {
                **milestone_inventory.payload,
                "status": "completed",
                "milestone_inventory_complete": True,
            }
            milestone_inventory.payload = {**milestone_inventory.payload, "milestone_ids": []}
            empty_roadmap = _metric_value(db, project, "Milestone Roadmap", rows)
            self.assertEqual("0", empty_roadmap["metric"]["value"])
            milestone_inventory.payload = {**milestone_inventory.payload, "milestone_ids": ["3101"]}

            schedule_resources = _selected_schedule_resources(db, project)
            self.assertEqual(
                [(resource.id, "gitlab_ci", "gitlab_project", connection.id)],
                schedule_resources,
            )
            before_mapping = _metric_value(db, project, "My Story", rows, principal_user_id=member.id)
            self.assertEqual("N/A", before_mapping["metric"]["value"])

            mapped = map_provider_assignee_identity(
                connection.id,
                ProviderIdentityMappingInput(source_record_id=item.id, identity_index=1, user_id=member.id),
                owner_principal,
                db,
            )
            self.assertEqual(member.id, mapped["mapping"]["user_id"])
            self.assertNotIn(second_hash, str(mapped))
            after_mapping = _metric_value(db, project, "My Story", rows, principal_user_id=member.id)
            self.assertEqual("1", after_mapping["metric"]["value"])
            self.assertEqual("9001", after_mapping["details"][1]["label"].split(" · ", 1)[0])
            self.assertNotIn("2702", str(after_mapping))
        engine.dispose()


    def test_testrail_assignee_mapping_feeds_my_test_queue_and_honors_final_statuses(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__, ProviderIdentityMapping.__table__, AuditEvent.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        open_identity = hashlib.sha256(b"testrail-user:71").hexdigest()
        final_identity = hashlib.sha256(b"testrail-user:72").hexdigest()
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            owner = User(id="testrail-owner", subject="testrail-owner", display_name="TestRail Admin", role="Admin")
            member = User(id="testrail-member", subject="testrail-member", display_name="QA Engineer", role="QA Engineer")
            workspace = Workspace(id="testrail-workspace", name="TestRail Workspace", slug="testrail-workspace")
            project = Project(id="testrail-project", workspace_id=workspace.id, name="TestRail Project", slug="testrail-project")
            db.add_all([owner, member, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="testrail-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=owner.id, provider="testrail", external_account_id="example.testrail.io",
                auth_type="api_key", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="testrail-resource", connection_id=connection.id, resource_type="testrail_project",
                external_id="7", name="TestRail Project", selected=True,
            )
            sync = IntegrationSyncRun(
                id="testrail-sync", connection_id=connection.id, status="completed",
                started_at=now - timedelta(minutes=1), completed_at=now,
            )
            open_case = SourceRecord(
                id="testrail-open-test", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="test_case",
                external_id="5501", title="Validate checkout", source_updated_at=now, ingested_at=now,
                payload={
                    "source": "testrail", "run_id": "55", "case_id": "501", "status": "Untested",
                    "status_is_final": False, "assignee": "TestRail user 71", "assignee_identity_hash": None,
                    "assignee_provider_identity_hash": open_identity,
                },
            )
            final_case = SourceRecord(
                id="testrail-final-test", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="test_case",
                external_id="5502", title="Previously passed test", source_updated_at=now, ingested_at=now,
                payload={
                    "source": "testrail", "run_id": "55", "case_id": "502", "status": "Passed",
                    "status_is_final": True, "assignee": "TestRail user 72", "assignee_identity_hash": None,
                    "assignee_provider_identity_hash": final_identity,
                },
            )
            marker = SourceRecord(
                id="testrail-test-case-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="testrail_test_case_sync",
                external_id="7", title="TestRail Test Case inventory", source_updated_at=now, ingested_at=now,
                payload={
                    "source": "testrail", "status": "completed", "test_case_ids": ["5501", "5502"],
                    "test_case_inventory_complete": True, "test_cases_seen": 2, "active_runs_seen": 1,
                },
            )
            db.add_all([
                WorkspaceMembership(id="testrail-owner-membership", workspace_id=workspace.id, user_id=owner.id, role="Admin"),
                WorkspaceMembership(id="testrail-member-membership", workspace_id=workspace.id, user_id=member.id, role="QA Engineer"),
                connection, resource, sync, open_case, final_case, marker,
            ])
            db.commit()

            owner_principal = Principal(subject=owner.subject, display_name=owner.display_name, role="Admin")
            target_principal = Principal(subject=member.subject, display_name=member.display_name, role="QA Engineer")
            identities = list_provider_assignee_identities(connection.id, owner_principal, db)
            self.assertEqual("ready", identities["status"])
            self.assertEqual("ready", identities["test_case_status"])
            self.assertNotIn("private@example.test", str(identities))
            candidate = next(item for item in identities["identities"] if item["source_record_id"] == open_case.id)

            rows = [open_case, final_case, marker]
            unmapped = _metric_value(db, project, "My Test Queue", rows, principal_user_id=member.id)
            self.assertEqual("N/A", unmapped["metric"]["value"])
            mapped = map_provider_assignee_identity(
                connection.id,
                ProviderIdentityMappingInput(source_record_id=candidate["source_record_id"], user_id=member.id),
                owner_principal,
                db,
            )
            self.assertEqual(member.id, mapped["mapping"]["user_id"])
            self.assertNotIn(open_identity, str(mapped))
            queue = _metric_value(db, project, "My Test Queue", rows, principal_user_id=member.id)
            self.assertEqual("1", queue["metric"]["value"])
            self.assertEqual("5501", queue["test_cases"][0]["id"])

            marker.payload = {**marker.payload, "status": "partial", "test_case_inventory_complete": False}
            incomplete = _metric_value(db, project, "My Test Queue", rows, principal_user_id=member.id)
            self.assertEqual("N/A", incomplete["metric"]["value"])
        engine.dispose()


class LiveCardApiTests(unittest.TestCase):
    def setUp(self):
        from sqlalchemy.pool import StaticPool
        from app.database import get_db
        engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        Base.metadata.create_all(engine, tables=[User.__table__])
        sessions = sessionmaker(engine)
        previous = app.dependency_overrides.get(get_db)
        def database():
            with sessions() as db:
                yield db
        app.dependency_overrides[get_db] = database
        def cleanup():
            if previous is None:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = previous
            engine.dispose()
        self.addCleanup(cleanup)

    def test_testrail_regression_suite_mapping_persists_only_exact_ids(self) -> None:
        connection = SimpleNamespace(id="connection-testrail-suite-map", project_id="project-1", provider="testrail")
        resource = SimpleNamespace(
            id="resource-testrail-suite-map", connection_id=connection.id, resource_type="testrail_project",
            selected=False, metadata_json={"suite_mode": 3},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    regression_suite_id_mappings={resource.id: ["701", "702"]},
                ),
                SimpleNamespace(),
                db,
            )

            self.assertEqual(["701", "702"], resource.metadata_json["_engos_regression_suite_ids"])
            self.assertEqual(1, record_audit.call_args.args[-1]["regression_suite_mapping_count"])
            self.assertNotIn("701", str(record_audit.call_args.args[-1]))

            with self.assertRaises(HTTPException) as invalid_id:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        regression_suite_id_mappings={resource.id: ["0"]},
                    ),
                    SimpleNamespace(),
                    db,
                )
        self.assertEqual(422, invalid_id.exception.status_code)

    def test_azure_regression_pipeline_definition_mapping_persists_only_exact_ids(self) -> None:
        connection = SimpleNamespace(
            id="connection-azure-regression-map", project_id="project-1", provider="azure_pipelines",
        )
        resource = SimpleNamespace(
            id="resource-azure-regression-map", connection_id=connection.id, resource_type="ado_project",
            selected=False, metadata_json={"project_key": "keep"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    regression_pipeline_definition_id_mappings={resource.id: ["42", "77"]},
                    smoke_pipeline_definition_id_mappings={resource.id: ["42"]},
                ),
                SimpleNamespace(),
                db,
            )

            self.assertEqual(
                ["42", "77"], resource.metadata_json["_engos_regression_pipeline_definition_ids"],
            )
            self.assertEqual(["42"], resource.metadata_json["_engos_smoke_pipeline_definition_ids"])
            self.assertEqual(1, record_audit.call_args.args[-1]["regression_pipeline_definition_mapping_count"])
            self.assertEqual(1, record_audit.call_args.args[-1]["smoke_pipeline_definition_mapping_count"])
            self.assertNotIn("42", str(record_audit.call_args.args[-1]))

            with self.assertRaises(HTTPException) as invalid_id:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        regression_pipeline_definition_id_mappings={resource.id: ["0"]},
                        smoke_pipeline_definition_id_mappings={resource.id: ["0"]},
                    ),
                    SimpleNamespace(),
                    db,
                )
        self.assertEqual(422, invalid_id.exception.status_code)

    def test_integration_resource_selection_persists_prometheus_service_label_only_as_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-prom-service-map", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-service-map", connection_id=connection.id, resource_type="prometheus_metric",
            selected=False, metadata_json={"metric": "service_availability_ratio"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    prometheus_service_label_mappings={resource.id: "svc"},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual("svc", resource.metadata_json["_engos_prometheus_service_label"])
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["prometheus_service_label_mapping_count"])
        self.assertNotIn("svc", str(audit_details))
        db.commit.assert_called_once()

    def test_prometheus_query_mapping_is_explicit_validated_and_not_audited_raw(self) -> None:
        connection = SimpleNamespace(id="connection-prom-query-map", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-query-map", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="api_request_latency_p95_ms", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    prometheus_query_mappings={resource.id: {"label_key": "query_name", "identity": "getCustomerById"}},
                ),
                SimpleNamespace(),
                db,
            )

            self.assertEqual(
                {"label_key": "query_name", "identity": "getCustomerById"},
                resource.metadata_json["_engos_prometheus_query_mapping"],
            )
            audit_details = record_audit.call_args.args[-1]
            self.assertEqual(1, audit_details["prometheus_query_mapping_count"])
            self.assertNotIn("getCustomerById", str(audit_details))

            resource.external_id = "api_request_error_ratio"
            with self.assertRaises(HTTPException) as wrong_metric:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_query_mappings={resource.id: {"label_key": "query_name", "identity": "getCustomerById"}},
                    ),
                    SimpleNamespace(),
                    db,
                )

            resource.external_id = "up"
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    prometheus_service_label_mappings={resource.id: "agent_id"},
                    prometheus_query_mappings={resource.id: {"label_key": "job", "identity": "engos-agents"}},
                ),
                SimpleNamespace(),
                db,
            )
            self.assertEqual("agent_id", resource.metadata_json["_engos_prometheus_service_label"])
            self.assertEqual(
                {"label_key": "job", "identity": "engos-agents"},
                resource.metadata_json["_engos_prometheus_query_mapping"],
            )
            agent_mapping_audit = record_audit.call_args.args[-1]
            self.assertEqual(1, agent_mapping_audit["prometheus_query_mapping_count"])
            self.assertNotIn("engos-agents", str(agent_mapping_audit))

        self.assertEqual(422, wrong_metric.exception.status_code)

    def test_prometheus_utilization_target_requires_explicit_service_and_supported_metric(self) -> None:
        connection = SimpleNamespace(id="connection-prom-util-target", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-util-target", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="container_cpu_utilization_ratio", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    prometheus_service_label_mappings={resource.id: "service"},
                    prometheus_utilization_target_percent_mappings={resource.id: 85.0},
                ),
                SimpleNamespace(),
                db,
            )
            self.assertEqual("service", resource.metadata_json["_engos_prometheus_service_label"])
            self.assertEqual(85.0, resource.metadata_json["_engos_prometheus_utilization_target_percent"])
            audit_details = record_audit.call_args.args[-1]
            self.assertEqual(1, audit_details["prometheus_utilization_target_mapping_count"])

            resource.metadata_json = {}
            with self.assertRaises(HTTPException) as missing_service:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_utilization_target_percent_mappings={resource.id: 85.0},
                    ),
                    SimpleNamespace(),
                    db,
                )
            with self.assertRaises(HTTPException) as invalid_target:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_service_label_mappings={resource.id: "service"},
                        prometheus_utilization_target_percent_mappings={resource.id: 100.1},
                    ),
                    SimpleNamespace(),
                    db,
                )
            resource.external_id = "http_request_error_ratio"
            with self.assertRaises(HTTPException) as wrong_metric:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_service_label_mappings={resource.id: "service"},
                        prometheus_utilization_target_percent_mappings={resource.id: 85.0},
                    ),
                    SimpleNamespace(),
                    db,
                )

        for error in (missing_service, invalid_target, wrong_metric):
            self.assertEqual(422, error.exception.status_code)

    def test_prometheus_outage_threshold_mapping_requires_service_identity_and_saves_only_audit_count(self) -> None:
        connection = SimpleNamespace(id="connection-prom-outage-map", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-outage-map", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="service_availability_ratio", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    prometheus_service_label_mappings={resource.id: "service"},
                    prometheus_outage_threshold_mappings={resource.id: 0.9},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual("service", resource.metadata_json["_engos_prometheus_service_label"])
        self.assertEqual(0.9, resource.metadata_json["_engos_prometheus_outage_threshold"])
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["prometheus_outage_threshold_mapping_count"])
        self.assertNotIn("0.9", str(audit_details))

    def test_integration_resource_selection_persists_prometheus_p95_objective_without_audit_value(self) -> None:
        connection = SimpleNamespace(id="connection-prom-p95-map", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-p95-map", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="api_request_latency_p95_ms", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    prometheus_service_label_mappings={resource.id: "service"},
                    prometheus_p95_objective_ms_mappings={resource.id: 300.0},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual("service", resource.metadata_json["_engos_prometheus_service_label"])
        self.assertEqual(300.0, resource.metadata_json["_engos_prometheus_p95_objective_ms"])
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["prometheus_p95_objective_mapping_count"])
        self.assertNotIn("300", str(audit_details))
        db.commit.assert_called_once()

    def test_integration_resource_selection_persists_explicit_prometheus_throughput_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-prom-throughput-map", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-throughput-map", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="api_requests_per_second", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    prometheus_service_label_mappings={resource.id: "service"},
                    prometheus_throughput_unit_mappings={resource.id: "requests_per_second"},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual("service", resource.metadata_json["_engos_prometheus_service_label"])
        self.assertEqual("requests_per_second", resource.metadata_json["_engos_prometheus_throughput_unit"])
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["prometheus_throughput_unit_mapping_count"])
        self.assertNotIn("requests_per_second", str(audit_details))
        db.commit.assert_called_once()

    def test_prometheus_throughput_mapping_rejects_missing_service_or_counter_metric(self) -> None:
        connection = SimpleNamespace(id="connection-prom-throughput-invalid", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-throughput-invalid", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="api_requests_per_second", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as missing_service:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_throughput_unit_mappings={resource.id: "requests_per_second"},
                    ),
                    SimpleNamespace(),
                    db,
                )
            resource.metadata_json = {"_engos_prometheus_service_label": "service"}
            resource.external_id = "api_requests_total"
            with self.assertRaises(HTTPException) as counter_metric:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_service_label_mappings={resource.id: "service"},
                        prometheus_throughput_unit_mappings={resource.id: "requests_per_second"},
                    ),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, missing_service.exception.status_code)
        self.assertEqual(422, counter_metric.exception.status_code)

    def test_prometheus_p95_objective_rejects_missing_service_wrong_metric_and_out_of_range_value(self) -> None:
        connection = SimpleNamespace(id="connection-prom-p95-invalid", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-p95-invalid", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="api_request_latency_p95_ms", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as missing_service:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_p95_objective_ms_mappings={resource.id: 300.0},
                    ),
                    SimpleNamespace(),
                    db,
                )
            with self.assertRaises(HTTPException) as out_of_range:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_service_label_mappings={resource.id: "service"},
                        prometheus_p95_objective_ms_mappings={resource.id: 3_600_001.0},
                    ),
                    SimpleNamespace(),
                    db,
                )
            resource.external_id = "http_request_error_ratio"
            with self.assertRaises(HTTPException) as wrong_metric:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_service_label_mappings={resource.id: "service"},
                        prometheus_p95_objective_ms_mappings={resource.id: 300.0},
                    ),
                    SimpleNamespace(),
                    db,
                )

        for error in (missing_service, out_of_range, wrong_metric):
            self.assertEqual(422, error.exception.status_code)

    def test_prometheus_outage_threshold_mapping_rejects_missing_service_or_invalid_signal(self) -> None:
        connection = SimpleNamespace(id="connection-prom-outage-invalid", project_id="project-1", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prom-outage-invalid", connection_id=connection.id, resource_type="prometheus_metric",
            external_id="service_availability_ratio", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as missing_service:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_outage_threshold_mappings={resource.id: 0.9},
                    ),
                    SimpleNamespace(),
                    db,
                )
            with self.assertRaises(HTTPException) as out_of_range:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_service_label_mappings={resource.id: "service"},
                        prometheus_outage_threshold_mappings={resource.id: 1.5},
                    ),
                    SimpleNamespace(),
                    db,
                )
            resource.external_id = "http_request_error_ratio"
            with self.assertRaises(HTTPException) as wrong_metric:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        prometheus_service_label_mappings={resource.id: "service"},
                        prometheus_outage_threshold_mappings={resource.id: 0.9},
                    ),
                    SimpleNamespace(),
                    db,
                )

        for error in (missing_service, out_of_range, wrong_metric):
            self.assertEqual(422, error.exception.status_code)

    def test_prometheus_service_label_mapping_rejects_other_resource_types_and_bad_keys(self) -> None:
        connection = SimpleNamespace(id="connection-prom-invalid-map", project_id="project-1", provider="prometheus")
        metric = SimpleNamespace(
            id="resource-prom-invalid-map", connection_id=connection.id, resource_type="prometheus_metric",
            selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [metric]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as bad_key:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[metric.id],
                        prometheus_service_label_mappings={metric.id: "service.name"},
                    ),
                    SimpleNamespace(),
                    db,
                )

            metric.resource_type = "board_project"
            with self.assertRaises(HTTPException) as wrong_resource_type:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[metric.id],
                        prometheus_service_label_mappings={metric.id: "service"},
                    ),
                    SimpleNamespace(),
                    db,
                )
            metric.resource_type = "prometheus_metric"

            with self.assertRaises(HTTPException) as unselected:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[],
                        prometheus_service_label_mappings={metric.id: "service"},
                    ),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, bad_key.exception.status_code)
        self.assertEqual(422, wrong_resource_type.exception.status_code)
        self.assertEqual(422, unselected.exception.status_code)

    def test_provider_rediscovery_preserves_saved_workflow_phase_mapping(self) -> None:
        mapping = {"requirements": ["Refinement"], "development": ["Coding"], "qa": ["Test"], "release": ["Deploy"], "done": ["Closed"]}
        defect_types = ["Customer Incident"]
        incident_lifecycle = {"started": ["Investigating"], "restored": ["Resolved"]}
        resource = SimpleNamespace(
            id="resource-1", connection_id="connection-1", resource_type="board_project", external_id="ENG",
            name="Old project name", url="https://example.test/old", metadata_json={
                "key": "ENG", "_engos_workflow_phase_mapping": mapping,
                "_engos_defect_type_aliases": defect_types,
                "_engos_incident_lifecycle_state_mapping": incident_lifecycle,
                "_engos_story_type_aliases": ["User Story"],
            },
        )
        db = Mock()
        db.scalar.return_value = resource
        discovered = SimpleNamespace(
            resource_type="board_project", external_id="ENG", name="Updated project name",
            url="https://example.test/new", metadata={"key": "ENG", "project_type": "software"},
        )

        _upsert_resources(db, SimpleNamespace(id="connection-1"), (discovered,))

        self.assertEqual("Updated project name", resource.name)
        self.assertEqual("software", resource.metadata_json["project_type"])
        self.assertEqual(mapping, resource.metadata_json["_engos_workflow_phase_mapping"])
        self.assertEqual(defect_types, resource.metadata_json["_engos_defect_type_aliases"])
        self.assertEqual(incident_lifecycle, resource.metadata_json["_engos_incident_lifecycle_state_mapping"])
        self.assertEqual(["User Story"], resource.metadata_json["_engos_story_type_aliases"])

    def test_provider_rediscovery_preserves_incident_service_field_mapping(self) -> None:
        resource = SimpleNamespace(
            id="resource-jira-service-field", connection_id="connection-jira-service-field",
            resource_type="board_project", external_id="ENG", name="Old project name",
            url="https://example.atlassian.net/projects/ENG", selected=True,
            metadata_json={"key": "ENG", "_engos_incident_service_field": "customfield_12345"},
        )
        db = Mock()
        db.scalar.return_value = resource
        discovered = SimpleNamespace(
            resource_type="board_project", external_id="ENG", name="Updated project name",
            url="https://example.atlassian.net/projects/ENG", metadata={"key": "ENG", "project_type": "software"},
        )

        _upsert_resources(db, SimpleNamespace(id=resource.connection_id), (discovered,))

        self.assertTrue(resource.selected)
        self.assertEqual("customfield_12345", resource.metadata_json["_engos_incident_service_field"])

    def test_provider_rediscovery_preserves_prometheus_service_label_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-prometheus-rediscovery", provider="prometheus")
        resource = SimpleNamespace(
            id="resource-prometheus-rediscovery", connection_id=connection.id,
            resource_type="prometheus_metric", external_id="service_availability_ratio",
            name="Old metric name", url="https://prometheus.example.test/old",
            metadata_json={
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_query_mapping": {"label_key": "query_name", "identity": "readCustomer"},
            },
        )
        db = Mock()
        db.scalar.return_value = resource
        discovered = SimpleNamespace(
            resource_type="prometheus_metric", external_id="service_availability_ratio",
            name="Availability ratio", url="https://prometheus.example.test/new",
            metadata={"metric_type": "gauge"},
        )

        _upsert_resources(db, connection, (discovered,))

        self.assertEqual("Availability ratio", resource.name)
        self.assertEqual("gauge", resource.metadata_json["metric_type"])
        self.assertEqual("service", resource.metadata_json["_engos_prometheus_service_label"])
        self.assertEqual(
            {"label_key": "query_name", "identity": "readCustomer"},
            resource.metadata_json["_engos_prometheus_query_mapping"],
        )

    def test_provider_rediscovery_preserves_github_hotfix_task_mapping(self) -> None:
        task_names = ["Deploy-Hotfix", "Emergency-Production"]
        resource = SimpleNamespace(
            id="repository-hotfix-rediscovery", connection_id="connection-github-hotfix-rediscovery",
            resource_type="repository", external_id="example/repo", name="Old repository name",
            url="https://github.com/example/repo", metadata_json={GITHUB_HOTFIX_TASKS_METADATA_KEY: task_names},
        )
        db = Mock()
        db.scalar.return_value = resource
        discovered = SimpleNamespace(
            resource_type="repository", external_id="example/repo", name="Updated repository name",
            url="https://github.com/example/repo", metadata={"full_name": "example/repo"},
        )

        _upsert_resources(db, SimpleNamespace(id=resource.connection_id), (discovered,))

        self.assertEqual(task_names, resource.metadata_json[GITHUB_HOTFIX_TASKS_METADATA_KEY])

    def test_github_hotfix_task_mapping_validation_and_resource_selection(self) -> None:
        self.assertEqual(["Deploy-Hotfix", "Emergency"], clean_github_hotfix_task_names([" Deploy-Hotfix ", "Emergency "]))
        with self.assertRaises(ValueError):
            clean_github_hotfix_task_names(["Deploy", " deploy "])
        with self.assertRaises(ValueError):
            clean_github_hotfix_task_names([""])

        connection = SimpleNamespace(id="connection-github-hotfix-map", project_id="project-1", provider="github")
        resource = SimpleNamespace(
            id="repository-hotfix-map", connection_id=connection.id, resource_type="repository",
            selected=False, metadata_json={"full_name": "example/repo"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        principal = SimpleNamespace()
        task_names = ["Deploy-Hotfix", "Emergency-Production"]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    github_hotfix_task_mappings={resource.id: [" Deploy-Hotfix ", "Emergency-Production "]},
                ),
                principal,
                db,
            )
            self.assertEqual({"id": connection.id}, result["connection"])
            self.assertEqual(task_names, resource.metadata_json[GITHUB_HOTFIX_TASKS_METADATA_KEY])
            self.assertTrue(resource.selected)
            audit_details = record_audit.call_args.args[-1]
            self.assertEqual(2, audit_details["github_hotfix_task_mapping_count"])
            self.assertNotIn("Deploy-Hotfix", str(audit_details))

            with self.assertRaises(HTTPException) as unselected:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[], github_hotfix_task_mappings={resource.id: ["Deploy-Hotfix"]},
                    ),
                    principal,
                    db,
                )
            connection.provider = "gitlab_ci"
            with self.assertRaises(HTTPException) as wrong_provider:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id], github_hotfix_task_mappings={resource.id: ["Deploy-Hotfix"]},
                    ),
                    principal,
                    db,
                )

        self.assertEqual(422, unselected.exception.status_code)
        self.assertEqual(422, wrong_provider.exception.status_code)
        db.commit.assert_called_once()

    def test_integration_resource_selection_persists_validated_story_type_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-jira-story-map", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-story-map", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    story_type_mappings={resource.id: ["User Story", "Product Story"]},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertEqual(["User Story", "Product Story"], resource.metadata_json["_engos_story_type_aliases"])
        self.assertEqual(1, record_audit.call_args.args[-1]["story_type_mapping_count"])
        self.assertNotIn("User Story", str(record_audit.call_args.args[-1]))
        db.commit.assert_called_once()

    def test_integration_resource_selection_persists_change_request_types_and_rejects_category_overlap(self) -> None:
        connection = SimpleNamespace(id="connection-jira-change-map", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-change-map", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    change_request_type_mappings={resource.id: [" RFC ", "Change Proposal"]},
                    change_approval_state_mappings={resource.id: {
                        "pending": ["Waiting for CAB"], "approved": ["Accepted"], "rejected": ["Declined"],
                    }},
                ),
                SimpleNamespace(),
                db,
            )
            self.assertEqual(["RFC", "Change Proposal"], resource.metadata_json["_engos_change_request_type_aliases"])
            self.assertEqual(
                {"pending": ["Waiting for CAB"], "approved": ["Accepted"], "rejected": ["Declined"]},
                resource.metadata_json["_engos_change_approval_status_mapping"],
            )
            audit_details = record_audit.call_args.args[-1]
            self.assertEqual(1, audit_details["change_request_type_mapping_count"])
            self.assertEqual(1, audit_details["change_approval_state_mapping_count"])
            self.assertNotIn("RFC", str(audit_details))

            with self.assertRaises(HTTPException) as overlap:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        story_type_mappings={resource.id: ["RFC"]},
                        change_request_type_mappings={resource.id: ["rfc"]},
                    ),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, overlap.exception.status_code)
        self.assertIn("both a change request and another work-item category", overlap.exception.detail)

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as duplicate_approval_state:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        change_approval_state_mappings={resource.id: {
                            "pending": ["Under Review"], "approved": [" under   review "], "rejected": [],
                        }},
                    ),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, duplicate_approval_state.exception.status_code)
        self.assertIn("only one change approval outcome", duplicate_approval_state.exception.detail)
        db.commit.assert_called_once()

    def test_integration_resource_selection_persists_risk_types_and_rejects_category_overlap(self) -> None:
        connection = SimpleNamespace(id="connection-jira-risk-map", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-risk-map", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    risk_type_mappings={resource.id: [" Delivery Risk ", "Operational Risk"]},
                ),
                SimpleNamespace(),
                db,
            )

            self.assertEqual(
                ["Delivery Risk", "Operational Risk"],
                resource.metadata_json["_engos_risk_type_aliases"],
            )
            audit_details = record_audit.call_args.args[-1]
            self.assertEqual(1, audit_details["risk_type_mapping_count"])
            self.assertNotIn("Delivery Risk", str(audit_details))

            with self.assertRaises(HTTPException) as overlap:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        story_type_mappings={resource.id: ["Delivery Risk"]},
                    ),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, overlap.exception.status_code)
        self.assertIn("both a risk and another work-item category", overlap.exception.detail)
        db.commit.assert_called_once()

    def test_integration_resource_selection_rejects_story_type_overlap_with_defects(self) -> None:
        connection = SimpleNamespace(id="connection-jira-story-overlap", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-story-overlap", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG", "_engos_defect_type_aliases": ["Production Bug"]},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as raised:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        story_type_mappings={resource.id: ["Production Bug"]},
                    ),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, raised.exception.status_code)

    def test_azure_devops_story_mapping_is_project_scoped_and_reserves_test_cases(self) -> None:
        connection = SimpleNamespace(id="connection-ado-story-map", project_id="project-1", provider="azure_devops")
        resource = SimpleNamespace(
            id="resource-ado-story-map", connection_id=connection.id, resource_type="ado_project",
            selected=False, metadata_json={"name": "EngOS"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(resource_ids=[resource.id], story_type_mappings={resource.id: ["User Story"]}),
                SimpleNamespace(),
                db,
            )
            with self.assertRaises(HTTPException) as raised:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], story_type_mappings={resource.id: ["Test Case"]}),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(["User Story"], resource.metadata_json["_engos_story_type_aliases"])
        self.assertEqual(422, raised.exception.status_code)

    def test_integration_resource_selection_persists_validated_workflow_phase_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-1", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-1", connection_id="connection-1", resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        mapping = {
            "requirements": ["Backlog", "Refinement"],
            "development": ["In Progress"],
            "qa": ["Testing"],
            "release": ["Ready to Deploy"],
            "done": ["Done", "Closed"],
            "not_started": [],
            "blocked": [],
            "handoff_ready": ["Ready for Handoff"],
        }

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(resource_ids=[resource.id], workflow_phase_mappings={resource.id: mapping}),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual("ENG", resource.metadata_json["key"])
        self.assertEqual(mapping, resource.metadata_json["_engos_workflow_phase_mapping"])
        db.commit.assert_called_once()

    def test_integration_resource_selection_persists_validated_status_activity_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-activity-map", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-activity-map", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        mapping = {"active": ["In Progress", "Code Review"], "waiting": ["Open", "Blocked"]}

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(resource_ids=[resource.id], status_activity_mappings={resource.id: mapping}),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual(mapping, resource.metadata_json["_engos_status_activity_mapping"])
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["status_activity_mapping_count"])
        self.assertNotIn("In Progress", str(audit_details))
        db.commit.assert_called_once()

    def test_integration_resource_selection_rejects_overlapping_status_activity_mappings(self) -> None:
        connection = SimpleNamespace(id="connection-activity-overlap", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-activity-overlap", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)):
            with self.assertRaises(HTTPException) as raised:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        status_activity_mappings={resource.id: {"active": ["In Progress"], "waiting": ["IN-PROGRESS"]}},
                    ),
                    SimpleNamespace(),
                    db,
                )
        self.assertEqual(422, raised.exception.status_code)
        self.assertFalse(resource.selected)
        db.commit.assert_not_called()

    def test_integration_resource_selection_persists_custom_defect_type_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-jira-defect-map", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-defect-map", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    defect_type_mappings={resource.id: ["Customer Incident", "Production Issue"]},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual(
            ["Customer Incident", "Production Issue"],
            resource.metadata_json["_engos_defect_type_aliases"],
        )
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["defect_type_mapping_count"])
        self.assertNotIn("Customer Incident", str(audit_details))
        db.commit.assert_called_once()

        ado_connection = SimpleNamespace(id="connection-ado-defect-map", project_id="project-1", provider="azure_devops")
        ado_resource = SimpleNamespace(
            id="resource-ado-defect-map", connection_id=ado_connection.id, resource_type="ado_project",
            selected=False, metadata_json={},
        )
        ado_db = Mock()
        ado_db.get.return_value = ado_connection
        ado_db.scalars.return_value.all.return_value = [ado_resource]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": ado_connection.id}):
            select_integration_resources(
                ado_connection.id,
                ResourceSelectionInput(
                    resource_ids=[ado_resource.id],
                    defect_type_mappings={ado_resource.id: ["Prod Incident"]},
                ),
                SimpleNamespace(),
                ado_db,
            )
        self.assertEqual(["Prod Incident"], ado_resource.metadata_json["_engos_defect_type_aliases"])

    def test_integration_resource_selection_persists_gitlab_defect_label_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-gitlab-defect-map", project_id="project-1", provider="gitlab_ci")
        resource = SimpleNamespace(
            id="resource-gitlab-defect-map", connection_id=connection.id, resource_type="gitlab_project",
            selected=False, metadata_json={"path_with_namespace": "example/engos"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    defect_label_mappings={resource.id: ["security:bug", "regression"]},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual(
            ["security:bug", "regression"],
            resource.metadata_json["_engos_defect_label_aliases"],
        )
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["defect_label_mapping_count"])
        self.assertNotIn("security:bug", str(audit_details))

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as duplicate:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        defect_label_mappings={resource.id: ["security:bug", "Security:Bug"]},
                    ),
                    SimpleNamespace(),
                    db,
                )
        self.assertEqual(422, duplicate.exception.status_code)

    def test_integration_resource_selection_persists_jira_test_case_type_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-jira-test-types", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-test-types", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    test_case_type_mappings={resource.id: ["QA Test", "Scenario"]},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual(["QA Test", "Scenario"], resource.metadata_json["_engos_test_case_type_aliases"])
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["test_case_type_mapping_count"])
        self.assertNotIn("QA Test", str(audit_details))
        db.commit.assert_called_once()

    def test_integration_resource_selection_persists_incident_service_field_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-jira-service-field", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-service-field", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    incident_type_mappings={resource.id: ["Production Incident"]},
                    incident_service_field_mappings={resource.id: "customfield_12345"},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertTrue(resource.selected)
        self.assertEqual("customfield_12345", resource.metadata_json["_engos_incident_service_field"])
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["incident_service_field_mapping_count"])
        self.assertNotIn("customfield_12345", str(audit_details))
        db.commit.assert_called_once()

    def test_integration_resource_selection_rejects_invalid_incident_service_field_mappings(self) -> None:
        connection = SimpleNamespace(id="connection-jira-service-field", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-service-field", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as unsafe_key:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], incident_service_field_mappings={resource.id: "Custom.Service;DROP"}),
                    SimpleNamespace(),
                    db,
                )
            with self.assertRaises(HTTPException) as unselected:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[], incident_service_field_mappings={resource.id: "customfield_12345"}),
                    SimpleNamespace(),
                    db,
                )
            resource.resource_type = "prometheus_metric"
            with self.assertRaises(HTTPException) as wrong_resource:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], incident_service_field_mappings={resource.id: "customfield_12345"}),
                    SimpleNamespace(),
                    db,
                )
            resource.resource_type = "board_project"
            connection.provider = "prometheus"
            with self.assertRaises(HTTPException) as wrong_provider:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], incident_service_field_mappings={resource.id: "customfield_12345"}),
                    SimpleNamespace(),
                    db,
                )

        for error in (unsafe_key, unselected, wrong_resource, wrong_provider):
            self.assertEqual(422, error.exception.status_code)

    def test_integration_resource_selection_persists_incident_and_review_type_mappings(self) -> None:
        connection = SimpleNamespace(id="connection-jira-incident-types", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-incident-types", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={"key": "ENG"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            select_integration_resources(
                connection.id,
                ResourceSelectionInput(
                    resource_ids=[resource.id],
                    incident_type_mappings={resource.id: ["Production Incident"]},
                    post_incident_review_type_mappings={resource.id: ["Postmortem"]},
                    incident_lifecycle_mappings={resource.id: {
                        "started": ["Investigating", "In Progress"],
                        "restored": ["Resolved", "Closed"],
                    }},
                ),
                SimpleNamespace(),
                db,
            )

        self.assertTrue(resource.selected)
        self.assertEqual(["Production Incident"], resource.metadata_json["_engos_incident_type_aliases"])
        self.assertEqual(["Postmortem"], resource.metadata_json["_engos_post_incident_review_type_aliases"])
        self.assertEqual(
            {"started": ["Investigating", "In Progress"], "restored": ["Resolved", "Closed"]},
            resource.metadata_json["_engos_incident_lifecycle_state_mapping"],
        )
        audit_details = record_audit.call_args.args[-1]
        self.assertEqual(1, audit_details["incident_type_mapping_count"])
        self.assertEqual(1, audit_details["incident_lifecycle_mapping_count"])
        self.assertEqual(1, audit_details["post_incident_review_type_mapping_count"])
        self.assertNotIn("Production Incident", str(audit_details))
        self.assertNotIn("Postmortem", str(audit_details))
        self.assertNotIn("Investigating", str(audit_details))
        db.commit.assert_called_once()

        ado_connection = SimpleNamespace(id="connection-ado-incident-types", project_id="project-1", provider="azure_devops")
        ado_resource = SimpleNamespace(
            id="resource-ado-incident-types", connection_id=ado_connection.id, resource_type="ado_project",
            selected=False, metadata_json={},
        )
        ado_db = Mock()
        ado_db.get.return_value = ado_connection
        ado_db.scalars.return_value.all.return_value = [ado_resource]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": ado_connection.id}):
            select_integration_resources(
                ado_connection.id,
                ResourceSelectionInput(
                    resource_ids=[ado_resource.id],
                    incident_type_mappings={ado_resource.id: ["Incident"]},
                    post_incident_review_type_mappings={ado_resource.id: ["Postmortem"]},
                    incident_lifecycle_mappings={ado_resource.id: {
                        "started": ["Active"], "restored": ["Resolved"],
                    }},
                ),
                SimpleNamespace(),
                ado_db,
            )
            with self.assertRaises(HTTPException) as overlap:
                select_integration_resources(
                    ado_connection.id,
                    ResourceSelectionInput(
                        resource_ids=[ado_resource.id],
                        incident_type_mappings={ado_resource.id: ["Incident"]},
                        post_incident_review_type_mappings={ado_resource.id: [" incident "]},
                    ),
                    SimpleNamespace(),
                    ado_db,
                )
            with self.assertRaises(HTTPException) as lifecycle_overlap:
                select_integration_resources(
                    ado_connection.id,
                    ResourceSelectionInput(
                        resource_ids=[ado_resource.id],
                        incident_lifecycle_mappings={ado_resource.id: {
                            "started": ["Investigating", "Resolved"],
                            "restored": [" resolved "],
                        }},
                    ),
                    SimpleNamespace(),
                    ado_db,
                )
        self.assertEqual(["Incident"], ado_resource.metadata_json["_engos_incident_type_aliases"])
        self.assertIn("both an incident and a post-incident review", overlap.exception.detail)
        self.assertIn("both incident start and restored", lifecycle_overlap.exception.detail)
        ado_db.commit.assert_called_once()

    def test_integration_resource_selection_rejects_unsafe_jira_test_case_type_mappings(self) -> None:
        connection = SimpleNamespace(id="connection-jira-test-types-invalid", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-test-types-invalid", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as unselected:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[], test_case_type_mappings={resource.id: ["QA Test"]}),
                    SimpleNamespace(),
                    db,
                )
            with self.assertRaises(HTTPException) as duplicate:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], test_case_type_mappings={resource.id: ["QA Test", "qa-test"]}),
                    SimpleNamespace(),
                    db,
                )
            with self.assertRaises(HTTPException) as defect_type:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], test_case_type_mappings={resource.id: ["Bug"]}),
                    SimpleNamespace(),
                    db,
                )
            resource.resource_type = "jira_board"
            with self.assertRaises(HTTPException) as wrong_resource:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], test_case_type_mappings={resource.id: ["QA Test"]}),
                    SimpleNamespace(),
                    db,
                )
            resource.resource_type = "board_project"
            with self.assertRaises(HTTPException) as overlapping_types:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(
                        resource_ids=[resource.id],
                        defect_type_mappings={resource.id: ["Scenario"]},
                        test_case_type_mappings={resource.id: ["Scenario"]},
                    ),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, unselected.exception.status_code)
        self.assertEqual(422, duplicate.exception.status_code)
        self.assertEqual(422, defect_type.exception.status_code)
        self.assertEqual(422, wrong_resource.exception.status_code)
        self.assertEqual(422, overlapping_types.exception.status_code)

    def test_integration_resource_selection_rejects_unsafe_custom_defect_type_mappings(self) -> None:
        connection = SimpleNamespace(id="connection-jira-defect-invalid", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-jira-defect-invalid", connection_id=connection.id, resource_type="board_project",
            selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as unselected:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[], defect_type_mappings={resource.id: ["Customer Incident"]}),
                    SimpleNamespace(),
                    db,
                )
            with self.assertRaises(HTTPException) as duplicate:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], defect_type_mappings={resource.id: ["Customer Incident", "customer-incident"]}),
                    SimpleNamespace(),
                    db,
                )
            resource.resource_type = "jira_board"
            with self.assertRaises(HTTPException) as wrong_resource:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], defect_type_mappings={resource.id: ["Customer Incident"]}),
                    SimpleNamespace(),
                    db,
                )

        self.assertEqual(422, unselected.exception.status_code)
        self.assertEqual(422, duplicate.exception.status_code)
        self.assertEqual(422, wrong_resource.exception.status_code)

    def test_other_integrations_can_select_resources_without_workflow_mapping(self) -> None:
        connection = SimpleNamespace(id="connection-github", project_id="project-1", provider="github")
        resource = SimpleNamespace(
            id="repository-1", connection_id=connection.id, resource_type="repository",
            selected=False, metadata_json={"full_name": "example/repo"},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            result = select_integration_resources(
                connection.id,
                ResourceSelectionInput(resource_ids=[resource.id]),
                SimpleNamespace(),
                db,
            )

        self.assertEqual({"id": connection.id}, result["connection"])
        self.assertTrue(resource.selected)
        self.assertEqual({"full_name": "example/repo"}, resource.metadata_json)

    def test_integration_resource_selection_rejects_ambiguous_or_unselected_mappings(self) -> None:
        connection = SimpleNamespace(id="connection-1", project_id="project-1", provider="jira")
        resource = SimpleNamespace(
            id="resource-1", connection_id="connection-1", resource_type="board_project",
            selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [resource]
        base = {"development": ["In Progress"], "done": ["Done"]}
        principal = SimpleNamespace()

        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as unselected:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[], workflow_phase_mappings={resource.id: base}),
                    principal,
                    db,
                )
            ambiguous = {"requirements": ["In Progress"], **base}
            with self.assertRaises(HTTPException) as duplicate:
                select_integration_resources(
                    connection.id,
                    ResourceSelectionInput(resource_ids=[resource.id], workflow_phase_mappings={resource.id: ambiguous}),
                    principal,
                    db,
                )

        self.assertEqual(422, unselected.exception.status_code)
        self.assertEqual(422, duplicate.exception.status_code)

    def test_every_requested_card_gets_an_api_metric_or_explicit_na(self) -> None:
        titles = ["Gantt Chart", "Code Health", "UAT Completion", "UAT Sign-off", "Unknown Card"]
        with TestClient(app) as client:
            response = client.post("/api/cards/live", headers={
                "X-Dev-User": "integration-test",
                "X-Dev-Role": "admin",
            }, json={
                "project_id": None,
                "view": "development",
                "role": "admin",
                "card_titles": titles,
            })

        self.assertEqual(200, response.status_code)
        cards = response.json()["cards"]
        self.assertEqual(titles, [card["title"] for card in cards])
        self.assertTrue(all(card["source"] == "project_live_data" for card in cards))
        self.assertTrue(all(card["metric"]["value"] == "N/A" for card in cards))
        self.assertTrue(all(card["description"] for card in cards))
        by_title = {card["title"]: card for card in cards}
        self.assertEqual(
            "complete_work_item_inventory_with_schedule",
            by_title["Gantt Chart"]["provenance"]["source"],
        )
        self.assertTrue(by_title["Gantt Chart"]["provenance"]["formula"])
        self.assertEqual("mapped", by_title["Gantt Chart"]["provenance"]["mapping_status"])
        self.assertEqual(
            "persisted_uat_participant_execution_results",
            by_title["UAT Completion"]["provenance"]["source"],
        )
        self.assertTrue(by_title["UAT Completion"]["provenance"]["formula"])
        self.assertEqual("mapped", by_title["UAT Completion"]["provenance"]["mapping_status"])
        self.assertEqual(
            "persisted_uat_sessions_due_dates_and_pending_signoffs",
            by_title["UAT Sign-off"]["provenance"]["source"],
        )
        self.assertTrue(by_title["UAT Sign-off"]["provenance"]["formula"])
        self.assertEqual("mapped", by_title["UAT Sign-off"]["provenance"]["mapping_status"])
        self.assertEqual(
            "no_selected_project_or_workspace",
            by_title["Unknown Card"]["provenance"]["source"],
        )
        self.assertEqual("unmapped", by_title["Unknown Card"]["provenance"]["mapping_status"])

    def test_release_cycle_time_card_requires_release_linked_deployment_data(self) -> None:
        with TestClient(app) as client:
            response = client.post("/api/cards/live", headers={
                "X-Dev-User": "integration-test",
                "X-Dev-Role": "admin",
            }, json={
                "project_id": None,
                "view": "release",
                "role": "admin",
                "card_instances": [{"id": "release-cycle-time", "title": "Cycle Time"}],
            })

        self.assertEqual(200, response.status_code)
        card = response.json()["cards"][0]
        self.assertEqual("N/A", card["metric"]["value"])
        self.assertEqual("mapped", card["provenance"]["mapping_status"])
        self.assertEqual(
            [
                {"label": "Code to Prod", "value": "N/A · Select a project or authorized workspace to calculate this metric."},
                {"label": "Hotfix", "value": "N/A · exact deployment task classification is not configured"},
            ],
            card["details"],
        )

    def test_card_request_cannot_impersonate_another_role(self) -> None:
        with TestClient(app) as client:
            response = client.post("/api/cards/live", headers={
                "X-Dev-User": "integration-test",
                "X-Dev-Role": "developer",
            }, json={
                "project_id": None,
                "view": "development",
                "role": "administrator",
                "card_titles": ["Gantt Chart"],
            })
        self.assertEqual(403, response.status_code)

    def test_integration_credentials_round_trip_through_persistent_vault(self) -> None:
        plaintext = '{"api_key":"test-only-token"}'
        ciphertext = encrypt_credentials(plaintext)
        self.assertNotEqual(plaintext, ciphertext)
        self.assertEqual(plaintext, decrypt_credentials(ciphertext))


if __name__ == "__main__":
    unittest.main()
