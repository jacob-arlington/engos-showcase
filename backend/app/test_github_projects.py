import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.github_projects import (
    GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY,
    clean_github_project_sprint_mapping,
    discover_github_projects,
    github_project_mapping_fingerprint,
)
from app.integration_api import ResourceSelectionInput, select_integration_resources
from app.integration_ingestion import fetch_selected_records
from app.models import (
    AcceptanceCriterion,
    AnalysisRun,
    Conflict,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    Requirement,
    RISession,
    SourceRecord,
    User,
    Workspace,
)
from app.project_card_metrics import _metric_value

PROJECT_ID = "PVT_kwHOAbc123"
FIELDS = {
    "iteration": [{"id": "PVTIF_sprint", "name": "Sprint"}],
    "single_select": [{"id": "PVTSSF_status", "name": "Status", "options": [
        {"id": "opt_todo", "name": "Todo"},
        {"id": "opt_prog", "name": "In Progress"},
        {"id": "opt_blocked", "name": "Blocked"},
        {"id": "opt_done", "name": "Done"},
    ]}],
    "number": [{"id": "PVTF_points", "name": "Points"}],
}
MAPPING = {
    "iteration_field_id": "PVTIF_sprint",
    "status_field_id": "PVTSSF_status",
    "done_option_ids": ["opt_done"],
    "in_progress_option_ids": ["opt_prog"],
    "not_started_option_ids": ["opt_todo"],
    "blocked_option_ids": ["opt_blocked"],
    "estimate_field_id": "",
    "estimate_unit": "",
}


def _day(offset: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=offset)).date().isoformat()


def _iso(offset_days: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=offset_days)).isoformat().replace("+00:00", "Z")


def _values(iteration: str | None, option: str | None, points: float | None = None) -> dict:
    nodes = []
    if iteration:
        nodes.append({"__typename": "ProjectV2ItemFieldIterationValue", "iterationId": iteration, "field": {"id": "PVTIF_sprint"}})
    if option:
        nodes.append({"__typename": "ProjectV2ItemFieldSingleSelectValue", "optionId": option, "field": {"id": "PVTSSF_status"}})
    if points is not None:
        nodes.append({"__typename": "ProjectV2ItemFieldNumberValue", "number": points, "field": {"id": "PVTF_points"}})
    nodes.append({"__typename": "ProjectV2ItemFieldTextValue"})
    return {"totalCount": len(nodes), "nodes": nodes}


def _timeline(events=(), *, total=None, prefix="x") -> dict:
    nodes = [{
        "id": f"PVTISC_{prefix}_{index}", "createdAt": _iso(offset), "previousStatus": previous, "status": status,
        "project": {"id": project},
    } for index, (previous, status, offset, project) in enumerate(
        (event if len(event) == 4 else (*event, PROJECT_ID)) for event in events
    )]
    # GitHub's timeline totalCount includes every event type, so it is deliberately unrelated here.
    return {"totalCount": len(nodes) + 7 if total is None else total, "pageInfo": {"hasNextPage": total is not None}, "nodes": nodes}


def _issue(number: int, *, state="OPEN", reason=None, closed_at=None, labels=(), events=()) -> dict:
    return {
        "timelineItems": _timeline(events, prefix=str(number)),
        "__typename": "Issue", "id": f"I_{number}", "number": number, "title": f"Issue {number}",
        "url": f"https://github.com/example/engos/issues/{number}", "state": state, "stateReason": reason,
        "closedAt": closed_at, "repository": {"nameWithOwner": "example/engos"},
        "labels": {"totalCount": len(labels), "nodes": [{"name": label} for label in labels]},
    }


def _pull(number: int, *, merged_at=None, events=()) -> dict:
    return {
        "timelineItems": _timeline(events, prefix=str(number)),
        "__typename": "PullRequest", "id": f"PR_{number}", "number": number, "title": f"PR {number}",
        "url": f"https://github.com/example/engos/pull/{number}", "state": "MERGED" if merged_at else "OPEN",
        "merged": bool(merged_at), "mergedAt": merged_at, "closedAt": merged_at,
        "repository": {"nameWithOwner": "example/engos"}, "labels": {"totalCount": 0, "nodes": []},
    }


def _item(item_id: str, content: dict | None, values: dict, *, item_type="ISSUE", archived=False) -> dict:
    return {"id": item_id, "type": item_type, "isArchived": archived, "content": content, "fieldValues": values}


def _default_items() -> list[dict]:
    return [
        _item("PVTI_1", _issue(1, state="CLOSED", reason="COMPLETED", closed_at=_iso(-1)), _values("it_current", "opt_done", 3)),
        _item("PVTI_2", _issue(2, labels=("blocked",)), _values("it_current", "opt_prog", 2)),
        _item("PVTI_3", _pull(3), _values("it_current", "opt_blocked", 1), item_type="PULL_REQUEST"),
        _item("PVTI_4", {"__typename": "DraftIssue", "id": "DI_4", "title": "Draft 4"}, _values("it_current", "opt_todo", 5), item_type="DRAFT_ISSUE"),
        _item("PVTI_10", _issue(10, state="CLOSED", reason="COMPLETED", closed_at=_iso(-5), events=(
            ("", "Todo", -10), ("Todo", "In Progress", -8), ("In Progress", "Done", -5),
            ("", "Done", -7, "PVT_kwHOOther"),
        )), _values("it_past", "opt_done", 3)),
        _item("PVTI_11", _pull(11, merged_at=_iso(-4), events=(
            ("", "In Progress", -6), ("In Progress", "Blocked", -5), ("Blocked", "Done", -4),
        )), _values("it_past", "opt_done", 2), item_type="PULL_REQUEST"),
        _item("PVTI_12", _issue(12), _values("it_past", "opt_prog", 8)),
        _item("PVTI_99", _issue(99, labels=("blocked",)), _values("it_current", "opt_prog"), archived=True),
    ]


def _configuration(**overrides) -> dict:
    config = {
        "duration": 14, "startDay": 1,
        "iterations": [
            {"id": "it_current", "title": "Sprint 3", "startDate": _day(-3), "duration": 14},
            {"id": "it_next", "title": "Sprint 4", "startDate": _day(11), "duration": 14},
        ],
        "completedIterations": [
            {"id": "it_past", "title": "Sprint 2", "startDate": _day(-17), "duration": 14},
        ],
    }
    config.update(overrides)
    return {"data": {"node": {
        "id": PROJECT_ID, "number": 1, "title": "EngOS", "url": "https://github.com/users/example/projects/1", "closed": False,
        "fields": {"totalCount": 4, "nodes": [
            {"__typename": "ProjectV2IterationField", "id": "PVTIF_sprint", "name": "Sprint", "configuration": config},
            {"__typename": "ProjectV2SingleSelectField", "id": "PVTSSF_status", "name": "Status", "options": FIELDS["single_select"][0]["options"]},
            {"__typename": "ProjectV2Field", "id": "PVTF_points", "name": "Points", "dataType": "NUMBER"},
            {"__typename": "ProjectV2Field", "id": "PVTF_title", "name": "Title", "dataType": "TITLE"},
        ]},
    }}}


def _transport(items: list[dict] | None = None, configuration: dict | None = None, *, total: int | None = None, has_next=False):
    items = _default_items() if items is None else items

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.github.com/graphql"
        assert request.headers["Authorization"] == "Bearer project-token"
        body = json.loads(request.content)
        if "items(first:" in body["query"]:
            return httpx.Response(200, json={"data": {"node": {"items": {
                "totalCount": len(items) if total is None else total,
                "pageInfo": {"hasNextPage": has_next, "endCursor": "cursor-1" if has_next else None},
                "nodes": items,
            }}}})
        return httpx.Response(200, json=configuration or _configuration())

    return httpx.MockTransport(respond)


def _resource(mapping: dict | None = MAPPING) -> SimpleNamespace:
    metadata = {"fields": FIELDS}
    if mapping is not None:
        metadata[GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY] = mapping
    return SimpleNamespace(
        id="gh-project-resource", resource_type="github_project", external_id=PROJECT_ID,
        name="EngOS (#1)", url="https://github.com/users/example/projects/1", metadata_json=metadata,
    )


def _fetch(resource, transport) -> list:
    connection = SimpleNamespace(provider="github", auth_type="github_app")
    client = httpx.Client(transport=transport)
    with patch("app.integration_ingestion.httpx.Client", return_value=client):
        return fetch_selected_records(connection, [resource], {"github_projects_token": "project-token"})[resource.id]


class GitHubProjectMappingTests(unittest.TestCase):
    def test_mapping_requires_explicit_iteration_status_and_done_options(self) -> None:
        metadata = {"fields": FIELDS}
        self.assertEqual(MAPPING, clean_github_project_sprint_mapping(MAPPING, metadata))
        self.assertEqual({}, clean_github_project_sprint_mapping({"done_option_ids": []}, metadata))
        for broken, message in (
            ({**MAPPING, "iteration_field_id": "PVTF_points"}, "Iteration field"),
            ({**MAPPING, "status_field_id": "PVTIF_sprint"}, "Status field"),
            ({**MAPPING, "done_option_ids": []}, "as done"),
            ({**MAPPING, "done_option_ids": ["opt_missing"]}, "selected Status field"),
            ({**MAPPING, "blocked_option_ids": ["opt_done"]}, "only one"),
            ({**MAPPING, "estimate_field_id": "PVTF_points"}, "Story Points, Effort, or Size"),
            ({**MAPPING, "estimate_field_id": "PVTSSF_status", "estimate_unit": "SP"}, "number field"),
            ({**MAPPING, "estimate_unit": "SP"}, "before choosing its unit"),
            ({**MAPPING, "guessed": "Points"}, "unsupported"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                clean_github_project_sprint_mapping(broken, metadata)
        with_points = clean_github_project_sprint_mapping({**MAPPING, "estimate_field_id": "PVTF_points", "estimate_unit": "SP"}, metadata)
        self.assertEqual("SP", with_points["estimate_unit"])

    def test_selection_requires_a_mapping_for_each_selected_github_project(self) -> None:
        connection = SimpleNamespace(id="connection-gh", project_id="project-1", provider="github")
        project_resource = SimpleNamespace(
            id="gh-project", connection_id=connection.id, resource_type="github_project",
            selected=False, metadata_json={"fields": FIELDS},
        )
        repository = SimpleNamespace(
            id="gh-repo", connection_id=connection.id, resource_type="repository", selected=False, metadata_json={},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = [project_resource, repository]
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="member-1"), None, None)), \
             patch("app.integration_api.record_audit") as record_audit, \
             patch("app.integration_api._connection_dict", return_value={"id": connection.id}):
            with self.assertRaises(HTTPException) as missing:
                select_integration_resources(connection.id, ResourceSelectionInput(resource_ids=[project_resource.id]), SimpleNamespace(), db)
            self.assertEqual(422, missing.exception.status_code)
            with self.assertRaises(HTTPException) as wrong_type:
                select_integration_resources(connection.id, ResourceSelectionInput(
                    resource_ids=[repository.id], github_project_sprint_mappings={repository.id: MAPPING},
                ), SimpleNamespace(), db)
            self.assertEqual(422, wrong_type.exception.status_code)
            select_integration_resources(connection.id, ResourceSelectionInput(
                resource_ids=[project_resource.id, repository.id],
                github_project_sprint_mappings={project_resource.id: MAPPING},
            ), SimpleNamespace(), db)
        self.assertTrue(project_resource.selected)
        self.assertEqual(MAPPING, project_resource.metadata_json[GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY])
        self.assertEqual(1, record_audit.call_args.args[-1]["github_project_sprint_mapping_count"])


class GitHubProjectDiscoveryTests(unittest.TestCase):
    def test_discovers_open_projects_with_field_inventory_and_fails_soft_on_access(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.assertIn("organization(login: $login)", body["query"])
            return httpx.Response(200, json={"data": {"organization": {"projectsV2": {"totalCount": 2, "nodes": [
                {"id": PROJECT_ID, "number": 1, "title": "EngOS", "url": "https://github.com/orgs/example/projects/1", "closed": False,
                 "fields": {"totalCount": 3, "nodes": [
                     {"__typename": "ProjectV2IterationField", "id": "PVTIF_sprint", "name": "Sprint", "dataType": "ITERATION"},
                     {"__typename": "ProjectV2SingleSelectField", "id": "PVTSSF_status", "name": "Status", "dataType": "SINGLE_SELECT",
                      "options": [{"id": "opt_done", "name": "Done"}]},
                     {"__typename": "ProjectV2Field", "id": "PVTF_points", "name": "Points", "dataType": "NUMBER"},
                 ]}},
                {"id": "PVT_closed", "number": 2, "title": "Old", "url": None, "closed": True, "fields": {"totalCount": 0, "nodes": []}},
            ]}}}})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            resources, status = discover_github_projects(client, "token", "example", "Organization")
        self.assertEqual("complete", status)
        self.assertEqual([PROJECT_ID], [resource.external_id for resource in resources])
        self.assertEqual("github_project", resources[0].resource_type)
        self.assertEqual("EngOS (#1)", resources[0].name)
        self.assertEqual(["PVTF_points"], [field["id"] for field in resources[0].metadata["fields"]["number"]])
        self.assertTrue(resources[0].metadata["field_inventory_complete"])

        denied = httpx.MockTransport(lambda request: httpx.Response(200, json={
            "errors": [{"type": "FORBIDDEN", "message": "Resource not accessible by integration"}], "data": {"user": None},
        }))
        with httpx.Client(transport=denied) as client:
            self.assertEqual(((), "unavailable"), discover_github_projects(client, "token", "example", "User"))


class GitHubProjectIngestionTests(unittest.TestCase):
    def test_current_iteration_progress_uses_explicit_status_mapping_and_blocked_labels(self) -> None:
        records = _fetch(_resource(), _transport())
        by_type = {}
        for record in records:
            by_type.setdefault(record.object_type, []).append(record)
        snapshot = by_type["sprint_progress_snapshot"][0]
        self.assertEqual(f"{PROJECT_ID}:it_current", snapshot.external_id)
        payload = snapshot.payload
        self.assertEqual("github_projects", payload["source"])
        self.assertTrue(payload["membership_complete"])
        self.assertEqual(4, payload["total_items"])
        self.assertEqual((1, 2, 1, 0, 2), (
            payload["completed_items"], payload["in_progress_items"], payload["not_started_items"],
            payload["unmapped_items"], payload["blocked_items"],
        ))
        self.assertEqual(["example/engos#1", "example/engos#2", "example/engos#3", None], [item["key"] for item in payload["items"]])
        self.assertTrue(all(item["estimate"] is None and item["estimate_unit_code"] is None for item in payload["items"]))
        self.assertFalse(payload["carryover_available"])
        marker = by_type["sprint_progress_sync"][0].payload
        self.assertEqual([f"{PROJECT_ID}:it_current"], marker["sprint_ids"])
        self.assertTrue(marker["inventory_complete"])

        velocity = by_type["sprint_snapshot"][0].payload
        self.assertEqual("Items", velocity["estimate_unit_code"])
        self.assertEqual("github_projects_item_count", velocity["estimate_snapshot_basis"])
        self.assertEqual((3, 2, 2.0), (velocity["issue_count"], velocity["completed_issue_count"], velocity["completed_points"]))
        self.assertTrue(velocity["velocity_eligible"])
        self.assertEqual([f"{PROJECT_ID}:it_past"], by_type["sprint_velocity_sync"][0].payload["sprint_ids"])

        blockers = sorted(record.external_id for record in by_type["github_project_blocker"])
        self.assertEqual([f"{PROJECT_ID}:PVTI_2", f"{PROJECT_ID}:PVTI_3"], blockers)
        item_marker = by_type["github_project_item_sync"][0].payload
        self.assertTrue(item_marker["inventory_complete"])
        self.assertEqual(0, item_marker["unmapped_unfinished_items"])
        self.assertEqual(github_project_mapping_fingerprint(MAPPING), item_marker["mapping_fingerprint"])

    def test_estimate_mode_uses_mapped_number_field_and_requires_every_estimate(self) -> None:
        mapping = {**MAPPING, "estimate_field_id": "PVTF_points", "estimate_unit": "SP"}
        records = _fetch(_resource(mapping), _transport())
        velocity = next(record.payload for record in records if record.object_type == "sprint_snapshot")
        self.assertEqual(("SP", "github_projects_current_field_value"), (velocity["estimate_unit_code"], velocity["estimate_snapshot_basis"]))
        self.assertEqual((13.0, 5.0), (velocity["committed_points"], velocity["completed_points"]))
        current = next(record.payload for record in records if record.object_type == "sprint_progress_snapshot")
        self.assertEqual([3.0, 2.0, 1.0, 5.0], [item["estimate"] for item in current["items"]])

        items = _default_items()
        items[6] = _item("PVTI_12", _issue(12), _values("it_past", "opt_prog"))
        records = _fetch(_resource(mapping), _transport(items))
        velocity = next(record.payload for record in records if record.object_type == "sprint_snapshot")
        self.assertFalse(velocity["velocity_eligible"])
        self.assertIn("missing_effort_estimates", velocity["eligibility_reasons"])

    def test_velocity_withholds_done_items_without_close_or_merge_evidence(self) -> None:
        items = _default_items()
        items[4] = _item("PVTI_10", _issue(10), _values("it_past", "opt_done"))
        records = _fetch(_resource(), _transport(items))
        velocity = next(record.payload for record in records if record.object_type == "sprint_snapshot")
        self.assertFalse(velocity["velocity_eligible"])
        self.assertIn("missing_completion_timestamps", velocity["eligibility_reasons"])

        items = _default_items()
        items[4] = _item("PVTI_10", _issue(10, state="CLOSED", reason="COMPLETED", closed_at=_iso(1)), _values("it_past", "opt_done"))
        records = _fetch(_resource(), _transport(items))
        velocity = next(record.payload for record in records if record.object_type == "sprint_snapshot")
        self.assertTrue(velocity["velocity_eligible"])
        self.assertEqual(1, velocity["completed_issue_count"])

    def test_incomplete_or_redacted_inventories_fail_closed(self) -> None:
        records = _fetch(_resource(), _transport(total=600, has_next=False))
        marker = next(record.payload for record in records if record.object_type == "sprint_progress_sync")
        self.assertFalse(marker["inventory_complete"])
        self.assertFalse(next(record.payload for record in records if record.object_type == "sprint_progress_snapshot")["membership_complete"])

        items = _default_items() + [_item("PVTI_r", None, _values("it_current", "opt_prog"), item_type="REDACTED")]
        records = _fetch(_resource(), _transport(items))
        snapshot = next(record.payload for record in records if record.object_type == "sprint_progress_snapshot")
        self.assertFalse(snapshot["membership_complete"])
        self.assertFalse(next(record.payload for record in records if record.object_type == "github_project_item_sync")["inventory_complete"])

        items = _default_items()
        items[1]["content"]["labels"]["totalCount"] = 25
        records = _fetch(_resource(), _transport(items))
        snapshot = next(record.payload for record in records if record.object_type == "sprint_progress_snapshot")
        self.assertFalse(snapshot["blocked_mapping_available"])

    def test_missing_or_stale_mapping_emits_unavailable_markers_without_items(self) -> None:
        records = _fetch(_resource(mapping=None), _transport())
        self.assertEqual({"sprint_progress_sync", "sprint_velocity_sync", "github_project_item_sync", "work_item_history_sync"}, {record.object_type for record in records})
        self.assertTrue(all(record.payload["status"] == ("unavailable" if record.object_type == "work_item_history_sync" else "unmapped") for record in records))
        self.assertIn("Map the GitHub Project", records[0].payload["availability_reason"])

        stale = _resource({**MAPPING, "done_option_ids": ["opt_removed"]})
        records = _fetch(stale, _transport())
        self.assertFalse(any(record.object_type == "sprint_progress_snapshot" for record in records))
        self.assertIn("changed", records[0].payload["availability_reason"])


class GitHubProjectStatusHistoryTests(unittest.TestCase):
    def test_status_change_events_become_mapped_transitions_for_this_project_only(self) -> None:
        records = _fetch(_resource(), _transport())
        transitions = sorted(
            (record.payload["work_item_id"], record.payload["provider_to_status"], record.payload["to_status"])
            for record in records if record.object_type == "work_item_transition"
        )
        self.assertEqual([
            ("example/engos#10", "Done", "done"), ("example/engos#10", "In Progress", "in progress"),
            ("example/engos#10", "Todo", "to do"), ("example/engos#11", "Blocked", "in progress"),
            ("example/engos#11", "Done", "done"), ("example/engos#11", "In Progress", "in progress"),
        ], transitions)
        marker = next(record.payload for record in records if record.object_type == "work_item_history_sync")
        self.assertEqual("completed", marker["status"])
        self.assertEqual(6, marker["events_seen"])
        self.assertEqual(6, marker["issues_seen"])
        self.assertEqual(1, marker["draft_items_without_history"])

    def test_truncated_timeline_or_unknown_project_keeps_only_complete_items(self) -> None:
        items = _default_items()
        items[4]["content"]["timelineItems"]["pageInfo"]["hasNextPage"] = True
        items[5]["content"]["timelineItems"]["nodes"].append({
            "id": "PVTISC_x", "createdAt": _iso(-3), "previousStatus": "Done", "status": "Todo", "project": None,
        })
        records = _fetch(_resource(), _transport(items))
        marker = next(record.payload for record in records if record.object_type == "work_item_history_sync")
        self.assertEqual("partial", marker["status"])
        self.assertNotIn("example/engos#10", marker["complete_work_item_ids"])
        self.assertNotIn("example/engos#11", marker["complete_work_item_ids"])
        self.assertIn("example/engos#12", marker["complete_work_item_ids"])

    def test_unmapped_or_renamed_status_is_never_matched_by_name(self) -> None:
        items = _default_items()
        items[6]["content"]["timelineItems"] = _timeline((("", "In review", -3), ("In review", "Shipped", -2)), prefix="12")
        records = _fetch(_resource(), _transport(items))
        labels = {record.payload["provider_to_status"]: record.payload["to_status"]
                  for record in records if record.object_type == "work_item_transition"
                  and record.payload["work_item_id"] == "example/engos#12"}
        self.assertEqual({"In review": "unmapped github status", "Shipped": "unmapped github status"}, labels)

    def test_history_requires_the_built_in_status_field(self) -> None:
        configuration = _configuration()
        status_node = configuration["data"]["node"]["fields"]["nodes"][1]
        status_node["name"] = "Workflow"
        records = _fetch(_resource(), _transport(configuration=configuration))
        marker = next(record.payload for record in records if record.object_type == "work_item_history_sync")
        self.assertEqual("unavailable", marker["status"])
        self.assertIn("built-in Status field", marker["availability_reason"])
        self.assertFalse(any(record.object_type == "work_item_transition" for record in records))


class GitHubProjectCardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine, tables=[
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__,
            AcceptanceCriterion.__table__, Conflict.__table__,
        ])

    def tearDown(self) -> None:
        self.engine.dispose()

    def _persist(self, db: Session, mapping: dict, items: list[dict] | None = None) -> tuple[Project, list[SourceRecord]]:
        now = datetime.now(timezone.utc)
        user = User(id="gh-user", subject="gh-user", display_name="GitHub User", role="Admin")
        workspace = Workspace(id="gh-workspace", name="EngOS", slug="gh-workspace")
        project = Project(id="gh-engos-project", workspace_id=workspace.id, name="EngOS", slug="gh-engos-project")
        db.add_all([user, workspace, project])
        db.flush()
        connection = IntegrationConnection(
            id="gh-connection", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
            provider="github", external_account_id="123", auth_type="github_app",
            credential_ciphertext="encrypted", status="connected",
        )
        db.add(connection)
        db.flush()
        resource = _resource(mapping)
        db_resource = IntegrationResource(
            id=resource.id, connection_id=connection.id, resource_type="github_project",
            external_id=PROJECT_ID, name=resource.name, selected=True, metadata_json=resource.metadata_json,
        )
        repository = IntegrationResource(
            id="gh-repo", connection_id=connection.id, resource_type="repository",
            external_id="example/engos", name="engos", selected=True, metadata_json={},
        )
        sync = IntegrationSyncRun(
            id="gh-sync", connection_id=connection.id, status="completed", cursor={"selected_resources": 2},
            started_at=now - timedelta(minutes=2), completed_at=now - timedelta(minutes=1),
        )
        db.add_all([db_resource, repository, sync])
        rows = []
        for index, record in enumerate(_fetch(resource, _transport(items))):
            row = SourceRecord(
                id=f"gh-row-{index}", workspace_id=workspace.id, project_id=project.id, connection_id=connection.id,
                resource_id=resource.id, object_type=record.object_type, external_id=record.external_id,
                title=record.title, external_url=record.external_url, payload=record.payload,
                source_created_at=record.source_created_at, source_updated_at=record.source_updated_at, ingested_at=now,
            )
            rows.append(row)
        db.add_all(rows)
        db.commit()
        return project, rows

    def test_github_only_project_fills_sprint_velocity_blocker_and_delivery_cards(self) -> None:
        with Session(self.engine) as db:
            project, rows = self._persist(db, MAPPING)
            progress = _metric_value(db, project, "Sprint Progress", rows)
            self.assertEqual("1/4", progress["metric"]["value"])
            self.assertIn({"label": "Blocked", "value": "2"}, progress["details"])
            self.assertIn({"label": "Not started", "value": "1"}, progress["details"])

            health = _metric_value(db, project, "Sprint Health", rows)
            self.assertEqual("2", str(health["metric"]["value"]))
            self.assertIn({"label": "At-risk sprints", "value": "1"}, health["details"])
            self.assertTrue(next(row["value"] for row in health["details"] if row["label"] == "Carry-over items").startswith("N/A"))

            orchestration = _metric_value(db, project, "Sprint / Release Orchestration", rows)
            self.assertEqual("1", str(orchestration["metric"]["value"]))
            self.assertIn({"label": "Current sprint", "value": "GitHub Projects: Sprint 3"}, orchestration["details"])

            velocity = _metric_value(db, project, "Team Velocity", rows)
            self.assertEqual("2.0 Items/iteration", velocity["metric"]["value"])
            self.assertEqual("completed work items per iteration", velocity["metric"]["label"])
            self.assertIn({"label": "This Sprint", "value": "1 Items completed (live)"}, velocity["details"])
            self.assertIn("not story points", velocity["description"])
            self.assertEqual("selected_github_project_iteration_membership_and_item_count", velocity["provenance"]["source"])
            self.assertEqual(velocity["metric"]["value"], _metric_value(db, project, "Velocity Trends", rows)["metric"]["value"])

            blockers = _metric_value(db, project, "Active Blockers", rows)
            self.assertEqual("2", str(blockers["metric"]["value"]))
            self.assertIn("GitHub Projects", blockers["description"])
            blocked_values = [row["value"] for row in blockers["details"] if row["label"] == "Blocked work item"]
            self.assertTrue(any("example/engos#2" in value for value in blocked_values))
            self.assertFalse(any(PROJECT_ID in value for value in blocked_values))

            suggestions = _metric_value(db, project, "AI Suggestions", rows)
            self.assertTrue(any(row["label"] == "GitHub Projects: Sprint 3" for row in suggestions["details"]))

            delivery = _metric_value(db, project, "Delivery Status", rows)
            self.assertEqual("1/4", delivery["metric"]["value"])

    def test_sdlc_cycle_view_computes_from_github_status_history(self) -> None:
        with Session(self.engine) as db:
            project, rows = self._persist(db, MAPPING)
            result = _metric_value(db, project, "SDLC Cycle View", rows)
            self.assertEqual("average cycle time", result["metric"]["label"])
            details = {row["label"]: row["value"] for row in result["details"]}
            self.assertEqual("2", details["Completed work items"])
            self.assertEqual("6", details["Status transitions observed"])
            self.assertIn("GitHub history basis", details)
            self.assertEqual(details["Development"], result["metric"]["value"])
            self.assertEqual("N/A", details["QA"])
            self.assertIn("example/engos#10", details)
            self.assertIn("example/engos#11", details)

    def test_estimate_velocity_is_labelled_as_current_field_value(self) -> None:
        with Session(self.engine) as db:
            project, rows = self._persist(db, {**MAPPING, "estimate_field_id": "PVTF_points", "estimate_unit": "SP"})
            velocity = _metric_value(db, project, "Team Velocity", rows)
            self.assertEqual("5.0 SP/iteration", velocity["metric"]["value"])
            basis = next(row["value"] for row in velocity["details"] if row["label"] == "Estimate basis")
            self.assertIn("no field history", basis)
            self.assertIn("current value", velocity["description"])

    def test_blockers_withhold_count_when_item_status_is_unmapped_or_mapping_changed(self) -> None:
        items = _default_items() + [_item("PVTI_50", _issue(50), _values(None, None))]
        with Session(self.engine) as db:
            project, rows = self._persist(db, MAPPING, items)
            blockers = _metric_value(db, project, "Active Blockers", rows)
            self.assertEqual("N/A", blockers["metric"]["value"])
            self.assertIn("not mapped", blockers["description"])

            resource = db.get(IntegrationResource, "gh-project-resource")
            resource.metadata_json = {**resource.metadata_json, GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY: {**MAPPING, "blocked_option_ids": []}}
            db.commit()
            changed = _metric_value(db, project, "Active Blockers", rows)
            self.assertIn("mappings changed", changed["description"])

    def test_unmapped_github_project_explains_how_to_fill_sprint_cards(self) -> None:
        with Session(self.engine) as db:
            project, rows = self._persist(db, None)
            for title in ("Sprint Progress", "Team Velocity"):
                with self.subTest(title=title):
                    result = _metric_value(db, project, title, rows)
                    self.assertEqual("N/A", result["metric"]["value"])
                    self.assertIn("Map the GitHub Project", result["description"])


if __name__ == "__main__":
    unittest.main()
