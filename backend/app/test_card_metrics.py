import asyncio
import io
import json
import unittest
import hashlib
import redis
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException, UploadFile
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.artifact_ingestion import parse_evidence
from app.database import Base
from app.integration_api import LiveCardMetricsInput, get_live_card_metrics, upload_project_evidence
from app.github_release_semantics import GITHUB_HOTFIX_TASKS_METADATA_KEY
from app.models import (
    AcceptanceCriterion,
    AgentTaskRun,
    AnalysisRun,
    AuditEvent,
    Conflict,
    EvidenceArtifact,
    GeneratedTestCase,
    GeneratedTestCaseAssignment,
    GeneratedTestCaseReview,
    GitHubUserIdentity,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    LLMUsageEvent,
    MeetingTranscript,
    PlatformCredentialConfig,
    Project,
    ProviderIdentityMapping,
    ReleaseApproval,
    Requirement,
    RISession,
    SourceRecord,
    TraceabilityLink,
    User,
    UATAssignment,
    UATSession,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
)
from app.project_card_metrics import CARD_DATA_REQUIREMENTS, CARD_METRIC_RULES, _calculate_delivery_story_metrics, _calculate_flow_efficiency_metrics, _current_github_deployment_environment_inventory, _current_gitlab_deployment_environment_inventory, _current_meeting_inventory, _current_prometheus_metric_records, _current_sprint_progress_inventory, _format_flaky_history, _format_quality_run_history, _live_workspace_source_rows, _metric_value, _prometheus_reliability_history_metrics, _redis_service_ready, _work_item_cycle_samples, _workspace_evidence_metric_value, _workspace_metric_value, live_card_metrics, normalize_title
from app.project_card_metrics import _calculate_engineering_performance_trend, engineering_performance_trends_metric_value
from app.prometheus_semantics import prometheus_query_mapping_fingerprint
from app.schemas import Principal
from app.generated_case_review import generated_test_case_review_fingerprint
from app.test_generation import TEST_GENERATION_VERSION, test_case_source_fingerprint
from app.work_item_semantics import (
    change_request_classification_fingerprint as calculate_change_request_fingerprint,
    defect_type_classification_fingerprint,
    incident_lifecycle_classification_fingerprint as calculate_incident_lifecycle_fingerprint,
    incident_type_classification_fingerprint as calculate_incident_type_fingerprint,
    risk_type_classification_fingerprint as calculate_risk_type_fingerprint,
    story_classification_fingerprint,
    test_case_type_classification_fingerprint as calculate_test_case_type_fingerprint,
)


class LiveCardMetricTests(unittest.TestCase):
    def test_release_links_require_the_exact_selected_repository_and_tag(self):
        from app.project_card_metrics import _trusted_github_release_url
        row = SimpleNamespace(external_url='https://github.com/example/engos/releases/tag/v1.2.3', payload={'tag_name':'v1.2.3'})
        self.assertEqual(row.external_url, _trusted_github_release_url(row, 'example/engos'))
        for invalid in ('https://github.com/other/engos/releases/tag/v1.2.3', 'https://github.com/example/engos/releases/tag/v1.2.4', 'https://github.com/example/engos/releases/tag/v1.2.3?next=bad', 'https://github.com.evil.example/example/engos/releases/tag/v1.2.3'):
            row.external_url = invalid
            self.assertIsNone(_trusted_github_release_url(row, 'example/engos'))

    def test_assigned_work_item_links_require_matching_provider_and_item(self):
        from app.project_card_metrics import _trusted_work_item_url
        jira = SimpleNamespace(external_id='EGVT-2', external_url='https://example.atlassian.net/browse/EGVT-2', payload={'source': 'jira'})
        ado = SimpleNamespace(external_id='4', external_url='https://dev.azure.com/org/project/_workitems/edit/4', payload={'source': 'azure_devops'})
        self.assertEqual(jira.external_url, _trusted_work_item_url(jira))
        self.assertEqual(ado.external_url, _trusted_work_item_url(ado))
        for url in ('http://example.atlassian.net/browse/EGVT-2', 'https://evil.example/browse/EGVT-2',
                    'https://example.atlassian.net/browse/EGVT-3', 'https://example.atlassian.net/browse/EGVT-2?token=private',
                    'https://user@example.atlassian.net/browse/EGVT-2'):
            self.assertIsNone(_trusted_work_item_url(SimpleNamespace(external_id='EGVT-2', external_url=url, payload={'source': 'jira'})))
        self.assertIsNone(_trusted_work_item_url(SimpleNamespace(external_id='5', external_url=ado.external_url, payload=ado.payload)))

    def test_review_links_require_matching_https_provider_and_review_identity(self):
        from app.project_card_metrics import _trusted_review_url
        github = SimpleNamespace(external_url='https://github.com/acme/repo/pull/7', payload={'number': 7})
        self.assertEqual(github.external_url, _trusted_review_url(github, 'github', 'acme/repo'))
        for url in ['javascript:alert(1)', 'https://evil.example/acme/repo/pull/7', 'https://github.com/acme/other/pull/7',
                    'https://github.com/acme/repo/pull/8', 'https://user@github.com/acme/repo/pull/7',
                    'https://github.com/acme/repo/pull/7?token=secret', 'https://github.com:444/acme/repo/pull/7']:
            self.assertIsNone(_trusted_review_url(SimpleNamespace(external_url=url, payload={'number': 7}), 'github', 'acme/repo'))
        gitlab = SimpleNamespace(external_url='https://gitlab.com/acme/repo/-/merge_requests/3', payload={'iid': 3})
        self.assertEqual(gitlab.external_url, _trusted_review_url(gitlab, 'gitlab', 'acme/repo'))
        ado = SimpleNamespace(external_url='https://dev.azure.com/org/project/_git/test%20repo/pullrequest/42',
                              payload={'pull_request_id': 42, 'repository_name': 'test repo', 'repository_id': 'repo-id'})
        base = {'organization_url':'https://dev.azure.com/org', 'project_name':'project'}
        self.assertEqual(ado.external_url, _trusted_review_url(ado, 'azure_devops', 'project-id', **base))
        self.assertIsNone(_trusted_review_url(ado, 'azure_devops', 'project-id'))
        self.assertIsNone(_trusted_review_url(SimpleNamespace(external_url=ado.external_url, payload={**ado.payload, 'repository_name': 'other'}), 'azure_devops', 'project-id', **base))
        for url in ('https://dev.azure.com/other/project/_git/test%20repo/pullrequest/42',
                    'https://dev.azure.com/org/other/_git/test%20repo/pullrequest/42',
                    'https://dev.azure.com/org/project/_git/test%20repo/pullrequest/43',
                    'https://dev.azure.com/org/project/_git/test%20repo/pullrequest/42?token=x',
                    'https://evil.visualstudio.com/project/_git/test%20repo/pullrequest/42'):
            self.assertIsNone(_trusted_review_url(SimpleNamespace(external_url=url, payload=ado.payload), 'azure_devops', 'project-id', **base))
        visual = SimpleNamespace(external_url='https://org.visualstudio.com/project-id/_git/repo-id/pullrequest/42', payload=ado.payload)
        self.assertEqual(visual.external_url, _trusted_review_url(visual, 'azure_devops', 'project-id', organization_url='https://org.visualstudio.com'))

    def test_carryover_detail_respects_mappings_and_estimate_units(self):
        from app.project_card_metrics import _sprint_chat_item_evidence
        items = [
            {'id': '1', 'key': 'J-1', 'title': 'Carried done', 'state': 'completed', 'blocked': False, 'estimate': 3, 'estimate_unit_code': 'SP'},
            {'id': '2', 'title': 'Carried blocked', 'state': 'in_progress', 'blocked': True, 'estimate': 5, 'estimate_unit_code': 'SP'},
            {'id': '3', 'title': 'New item', 'state': 'not_started', 'blocked': False, 'estimate': 8, 'estimate_unit_code': 'SP'},
        ]
        progress = {'items': items, 'carryover_items': items[:2], 'carryover_count': 2,
                    'done_mapping_available': True, 'blocked_mapping_available': True}
        detail = _sprint_chat_item_evidence(progress)['carryover_detail']
        self.assertTrue(detail['complete'])
        self.assertEqual([3, 5], [item['story_points'] for item in detail['items']])
        self.assertEqual(['completed', 'in_progress'], [item['state'] for item in detail['items']])
        self.assertEqual([False, True], [item['blocked'] for item in detail['items']])
        no_mapping = _sprint_chat_item_evidence({**progress, 'done_mapping_available': False, 'blocked_mapping_available': False})['carryover_detail']
        self.assertTrue(all(item['state'] is None and item['blocked'] is None for item in no_mapping['items']))
        task = {**items[1], 'estimate_required': False, 'estimate': None}
        wrong_unit = {**items[0], 'estimate_unit_code': 'Effort'}
        uncertain = _sprint_chat_item_evidence({**progress, 'carryover_items': [wrong_unit, task]})['carryover_detail']
        self.assertEqual([None, None], [item['story_points'] for item in uncertain['items']])
        self.assertEqual([True, False], [item['estimate_required'] for item in uncertain['items']])

    def test_not_started_sprint_evidence_respects_mapping_and_completeness(self):
        from app.project_card_metrics import _sprint_chat_item_evidence
        items = [{'id': '1', 'key': 'N-1', 'title': 'Waiting story', 'state': 'not_started', 'blocked': False},
                 {'id': '2', 'title': 'Active story', 'state': 'in_progress', 'blocked': False}]
        progress = {'items': items, 'done_mapping_available': True, 'not_started_mapping_available': True}
        result = _sprint_chat_item_evidence(progress)
        self.assertEqual([{'id': 'N-1', 'title': 'Waiting story'}], result['not_started_items'])
        self.assertTrue(result['not_started_complete'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'not_started_mapping_available': False})['not_started_complete'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'items': [items[0], {**items[1], 'state': 'unknown'}]})['not_started_complete'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'items': [{**items[0], 'title': None}]})['not_started_complete'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'items': [items[0]] * 26})['not_started_complete'])

    def test_sprint_status_evidence_respects_mapping_completeness_and_limits(self):
        from app.project_card_metrics import _sprint_chat_item_evidence
        items = [{'id': '1', 'key': 'A-1', 'title': 'Working', 'state': 'in_progress', 'blocked': True},
                 {'id': '2', 'title': 'Done', 'state': 'completed', 'blocked': True},
                 {'id': '3', 'title': 'Waiting', 'state': 'not_started', 'blocked': False}]
        progress = {'items': items, 'done_mapping_available': True, 'phase_mapping_available': True, 'blocked_mapping_available': True}
        result = _sprint_chat_item_evidence(progress)
        self.assertEqual(['A-1'], [i['id'] for i in result['in_progress_items']])
        self.assertEqual(['A-1', '2'], [i['id'] for i in result['blocked_items']])
        self.assertTrue(result['in_progress_complete'])
        self.assertTrue(result['blocked_complete'])
        self.assertEqual(2, result['blocked_total'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'phase_mapping_available': False})['in_progress_complete'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'blocked_mapping_available': False})['blocked_complete'])
        self.assertIsNone(_sprint_chat_item_evidence({**progress, 'blocked_mapping_available': False})['blocked_total'])
        self.assertIsNone(_sprint_chat_item_evidence({**progress, 'items': [{**items[0], 'blocked': None}]})['blocked_total'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'items': [{**items[0], 'state': 'unknown'}]})['in_progress_complete'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'items': [{**items[0], 'title': None}]})['blocked_complete'])
        self.assertFalse(_sprint_chat_item_evidence({**progress, 'items': [items[0]] * 26})['blocked_complete'])
        truncated = _sprint_chat_item_evidence({**progress, 'items': [items[0]] * 26})
        self.assertEqual(26, truncated['blocked_total'])
        self.assertEqual(25, len(truncated['blocked_items']))

    def test_status_points_require_complete_valid_subset_estimates(self):
        from app.project_card_metrics import _sprint_chat_item_evidence
        items = [{'id': '4', 'title': 'Blocked', 'state': 'in_progress', 'blocked': True, 'estimate': 3, 'estimate_unit_code': 'SP'},
                 {'id': '5', 'title': 'Other', 'state': 'not_started', 'blocked': False, 'estimate': 1, 'estimate_unit_code': 'SP'}]
        progress = {'items': items, 'done_mapping_available': True, 'phase_mapping_available': True,
                    'not_started_mapping_available': True, 'blocked_mapping_available': True}
        result = _sprint_chat_item_evidence(progress)
        self.assertEqual(4, result['story_points'])
        self.assertEqual(3, result['blocked_story_points'])
        self.assertEqual(3, result['in_progress_story_points'])
        self.assertEqual(1, result['not_started_story_points'])
        self.assertIsNone(_sprint_chat_item_evidence({**progress, 'blocked_mapping_available': False})['blocked_story_points'])
        self.assertIsNone(_sprint_chat_item_evidence({**progress, 'items': [{**items[0], 'estimate': None}, items[1]]})['blocked_story_points'])
        self.assertIsNone(_sprint_chat_item_evidence({**progress, 'items': [{**items[0], 'blocked': None}, items[1]]})['blocked_story_points'])
        self.assertIsNone(_sprint_chat_item_evidence({**progress, 'items': [{**items[0], 'estimate_required': False}, items[1]]})['blocked_story_points'])

    def test_completed_sprint_evidence_requires_complete_names_and_story_points(self):
        from app.project_card_metrics import _sprint_chat_item_evidence
        items = [
            {'id': '1', 'key': 'A-1', 'title': 'Done', 'state': 'completed', 'estimate': 5, 'estimate_unit_code': 'SP'},
            {'id': '2', 'title': 'Open', 'state': 'not_started', 'estimate': 3, 'estimate_unit_code': 'SP'},
        ]
        result = _sprint_chat_item_evidence({'items': items, 'done_mapping_available': True})
        self.assertEqual([{'id': 'A-1', 'title': 'Done'}], result['completed_items'])
        self.assertTrue(result['completed_complete'])
        self.assertEqual(5, result['completed_story_points'])
        for change in ({'estimate': None}, {'estimate_unit_code': 'Effort'}, {'estimate': True}):
            self.assertIsNone(_sprint_chat_item_evidence({'items': [{**items[0], **change}], 'done_mapping_available': True})['completed_story_points'])
        self.assertFalse(_sprint_chat_item_evidence({'items': [{**items[0], 'title': None}], 'done_mapping_available': True})['completed_complete'])
        self.assertFalse(_sprint_chat_item_evidence({'items': items, 'done_mapping_available': False})['completed_complete'])
        self.assertFalse(_sprint_chat_item_evidence({'items': [items[0]] * 26, 'done_mapping_available': True})['completed_complete'])

    def test_sprint_chat_evidence_requires_complete_names_and_story_point_estimates(self):
        from app.project_card_metrics import _sprint_chat_item_evidence
        items = [
            {'id': '1', 'key': 'EG-1', 'title': 'Fix login', 'state': 'in_progress', 'estimate': 3, 'estimate_unit_code': 'SP'},
            {'id': '2', 'key': 'EG-2', 'title': 'Add tests', 'state': 'not_started', 'estimate': 5, 'estimate_unit_code': 'SP'},
            {'id': '3', 'key': 'EG-3', 'title': 'Done', 'state': 'completed', 'estimate': None, 'estimate_unit_code': 'SP'},
        ]
        progress = {'items': items, 'done_mapping_available': True}
        result = _sprint_chat_item_evidence(progress)
        self.assertTrue(result['complete'])
        self.assertEqual(8, result['story_points'])
        self.assertEqual(['EG-1', 'EG-2'], [item['id'] for item in result['items']])
        missing = _sprint_chat_item_evidence({'items': [{**items[0], 'title': None, 'estimate': None}, items[1]], 'done_mapping_available': True})
        self.assertFalse(missing['complete'])
        self.assertIsNone(missing['story_points'])
        effort = _sprint_chat_item_evidence({'items': [{**items[0], 'estimate_unit_code': 'Effort'}], 'done_mapping_available': True})
        self.assertIsNone(effort['story_points'])
        unmapped = _sprint_chat_item_evidence({'items': [{**items[0], 'state': 'unknown'}], 'done_mapping_available': False})
        self.assertFalse(unmapped['complete'])
        self.assertIsNone(unmapped['story_points'])
        task_only = _sprint_chat_item_evidence({'items': [{**items[0], 'estimate_required': False}], 'done_mapping_available': True})
        self.assertIsNone(task_only['story_points'])
        truncated = _sprint_chat_item_evidence({'items': [items[0]] * 26, 'done_mapping_available': True})
        self.assertFalse(truncated['complete'])
        self.assertEqual(25, len(truncated['items']))

    def test_flow_duration_preserves_short_nonzero_intervals(self) -> None:
        from app.project_card_metrics import _format_flow_duration
        for seconds, expected in ((0, "0s"), (0.001, "<0.1s"), (0.1, "0.1s"),
                                  (14.694, "14.7s"), (44.8, "44.8s"), (60, "1.0m"),
                                  (2256.141, "37.6m"), (3600, "1.0h"), (43200, "12.0h")):
            with self.subTest(seconds=seconds):
                self.assertEqual(expected, _format_flow_duration(seconds))

    def test_flow_analysis_caps_rows_without_changing_totals(self) -> None:
        created = datetime(2026, 10, 2, tzinfo=timezone.utc)
        stories = [(SimpleNamespace(resource_id="jira", external_id=str(index), source_created_at=created,
                    payload={"source": "jira", "status": "Done"}), "done") for index in range(101)]
        events = [SimpleNamespace(object_type="work_item_transition", resource_id="jira", source_created_at=created + timedelta(hours=1),
            payload={"source": "jira", "work_item_id": str(index), "from_status": "To Do", "to_status": "Done"})
            for index in range(101)]
        summary, error = _calculate_flow_efficiency_metrics(stories, events, {"jira": {"done": "done"}},
            {"jira": {"to do": "waiting"}}, now=created + timedelta(days=1))
        self.assertIsNone(error)
        self.assertEqual(101, summary["completed_stories_30d"])
        self.assertEqual(101 * 3600, summary["waiting_seconds"])
        self.assertEqual(100, len(summary["cycles"]))
        self.assertTrue(summary["cycles_truncated"])

    def test_unmapped_product_cards_report_card_specific_data_requirements(self) -> None:
        expected_requirements = {
            "Adoption Business Impact": "business-outcome baseline",
            "Container Security": "image digest",
            "Diversity & Inclusion": "aggregate",
            "Pipeline Templates": "versioned reusable pipeline-template inventory",
            "Stakeholder Communications": "sent/delivered/failed timestamps",
            "Talent Management Costs": "currency",
            "PII Data Classification": "data-asset inventory",
            "Sustainability Metrics": "reporting boundary",
        }

        for title, required_data in expected_requirements.items():
            with self.subTest(title=title):
                result = _metric_value(None, SimpleNamespace(id="project-1"), title, [])

                self.assertEqual("N/A", result["metric"]["value"])
                self.assertEqual("unmapped", result["provenance"]["mapping_status"])
                requirement = result["provenance"]["data_requirement"]
                self.assertIn(required_data.casefold(), requirement.casefold())
                self.assertNotIn("Add an explicit source mapping", requirement)

    def test_agent_activity_and_performance_cards_use_persisted_engos_task_runs(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="agent-card-user", subject="agent-card-user", display_name="Agent Owner", role="Admin")
            workspace = Workspace(id="agent-card-workspace", name="Agent Card Workspace", slug="agent-card-workspace")
            project = Project(id="agent-card-project", workspace_id=workspace.id, name="Agent Card Project", slug="agent-card-project")
            empty_project = Project(id="agent-card-empty-project", workspace_id=workspace.id, name="Empty Project", slug="empty-project")
            db.add_all([user, workspace, project, empty_project])
            db.flush()
            db.add_all([
                AgentTaskRun(
                    id="agent-card-queued", workspace_id=workspace.id, project_id=project.id,
                    requested_by_user_id=user.id, task_type="ri_analysis", source_id="agent-card-src-q",
                    status="queued", queued_at=now,
                ),
                AgentTaskRun(
                    id="agent-card-completed", workspace_id=workspace.id, project_id=project.id,
                    requested_by_user_id=user.id, task_type="ri_analysis", source_id="agent-card-src-c",
                    status="completed", queued_at=now, started_at=now,
                    completed_at=now, duration_ms=30_000,
                ),
                AgentTaskRun(
                    id="agent-card-failed", workspace_id=workspace.id, project_id=project.id,
                    requested_by_user_id=user.id, task_type="automation_generation", source_id="agent-card-src-f",
                    status="failed", queued_at=now, started_at=now,
                    completed_at=now, duration_ms=50_000,
                ),
            ])
            db.flush()

            activity = _metric_value(db, project, "Agent Activity", [])
            performance = _metric_value(db, project, "Agent Performance", [])
            workspace_activity = _workspace_metric_value(db, workspace, "Agent Activity")
            empty_activity = _metric_value(db, empty_project, "Agent Activity", [])

            self.assertEqual("1", activity["metric"]["value"])
            self.assertEqual("active EngOS AI tasks", activity["metric"]["label"])
            self.assertEqual("persisted_engos_ai_task_runs", activity["provenance"]["source"])
            self.assertEqual("50.0%", performance["metric"]["value"])
            self.assertIn("40000 ms", [detail["value"] for detail in performance["details"]])
            self.assertEqual("1", workspace_activity["metric"]["value"])
            self.assertEqual("N/A", empty_activity["metric"]["value"])
            self.assertIn("not external", performance["description"])

        engine.dispose()

    def test_live_card_metrics_preserves_duplicate_titles_by_card_instance(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        principal = Principal(subject="card-instance-user", display_name="Card Instance User", role="Admin")
        instances = [
            {"id": "fp-performance-trends", "title": "Performance Trends"},
            {"id": "talenthub-performance-trends", "title": "Performance Trends"},
        ]

        with Session(engine) as db:
            response = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=None,
                    workspace_id=None,
                    view="insights",
                    role="Admin",
                    card_titles=[],
                    card_instances=instances,
                ),
                principal,
                db,
            )

        self.assertEqual(
            ["fp-performance-trends", "talenthub-performance-trends"],
            [card["card_instance_id"] for card in response["cards"]],
        )
        self.assertEqual(["Performance Trends", "Performance Trends"], [card["title"] for card in response["cards"]])
        self.assertEqual(["N/A", "N/A"], [card["metric"]["value"] for card in response["cards"]])
        requirements = [card["provenance"]["data_requirement"] for card in response["cards"]]
        self.assertIn("FlowLine engineering work-item history", requirements[0])
        self.assertIn("HRIS-backed employee performance", requirements[1])
        self.assertNotEqual(requirements[0], requirements[1])

    def test_engineering_performance_trend_compares_three_complete_four_week_buckets(self) -> None:
        now = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
        samples = []
        for bucket_index, cycle_days in enumerate((10.0, 8.0, 6.0)):
            bucket_start = now - timedelta(days=84) + timedelta(days=bucket_index * 28 + 2)
            for sample_index in range(3):
                completed_at = bucket_start + timedelta(days=sample_index * 5)
                samples.append((f"item-{bucket_index}-{sample_index}", cycle_days * 86400, completed_at))

        trend, unavailable_reason = _calculate_engineering_performance_trend(samples, now)

        self.assertIsNone(unavailable_reason)
        self.assertEqual(-40.0, trend["change_percent"])
        self.assertEqual([10.0, 8.0, 6.0], trend["bucket_means_days"])
        self.assertEqual([3, 3, 3], trend["bucket_sample_counts"])

    def test_engineering_performance_trend_stays_na_without_minimum_samples_per_bucket(self) -> None:
        now = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
        samples = []
        for bucket_index, sample_count in enumerate((3, 2, 3)):
            bucket_start = now - timedelta(days=84) + timedelta(days=bucket_index * 28 + 2)
            for sample_index in range(sample_count):
                samples.append((f"item-{bucket_index}-{sample_index}", 86400, bucket_start + timedelta(days=sample_index)))

        trend, unavailable_reason = _calculate_engineering_performance_trend(samples, now)

        self.assertIsNone(trend)
        self.assertIn("at least 3 completed work items in each four-week bucket", unavailable_reason)

    def test_performance_trends_api_uses_card_instance_contract_not_title_alias(self) -> None:
        principal = Principal(subject="performance-trend-user", display_name="Trend User", role="Admin")
        user = SimpleNamespace(id="performance-trend-user")
        project = SimpleNamespace(id="flowline-project", workspace_id="flowline-workspace")
        calculated = {
            "id": "engineering_performance_trend",
            "title": "Performance Trends",
            "metric": {"value": "-40.0%", "label": "mean cycle-time change · last 12 weeks"},
            "provenance": {"source": "selected_jira_azure_devops_work_item_status_history", "mapping_status": "mapped"},
        }
        base = {
            "id": "performance-trends",
            "title": "Performance Trends",
            "metric": {"value": "N/A", "label": "not available"},
            "description": "No explicit metric definition.",
            "provenance": {"source": "unmapped", "mapping_status": "unmapped"},
        }
        payload = LiveCardMetricsInput(
            project_id="flowline-project",
            workspace_id=None,
            view="insights",
            role="Admin",
            card_instances=[
                {"id": "fp-performance-trends", "title": "Performance Trends"},
                {"id": "talenthub-performance-trends", "title": "Performance Trends"},
            ],
        )
        with patch("app.integration_api._project_access", return_value=(user, project, None)), patch(
            "app.integration_api.live_card_metrics", return_value=[base]
        ), patch("app.integration_api.engineering_performance_trends_metric_value", return_value=calculated) as metric_for_instance:
            response = get_live_card_metrics(payload, principal, Mock())

        self.assertEqual("-40.0%", response["cards"][0]["metric"]["value"])
        self.assertEqual("N/A", response["cards"][1]["metric"]["value"])
        self.assertEqual(1, metric_for_instance.call_count)
        self.assertIn("HRIS-backed employee performance", response["cards"][1]["provenance"]["data_requirement"])

    def test_engineering_performance_trends_metric_requires_fresh_complete_history_for_every_selected_source(self) -> None:
        now = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
        project = SimpleNamespace(id="flowline-project")
        sync_run = SimpleNamespace(
            id="jira-sync", connection_id="jira-connection", status="completed",
            started_at=now - timedelta(days=31),
        )
        rows = [SimpleNamespace(
            object_type="work_item_history_sync",
            resource_id="jira-resource",
            source_updated_at=now - timedelta(days=31),
            ingested_at=now - timedelta(days=31),
            payload={"source": "jira", "status": "completed", "issues_seen": 9, "events_seen": 18},
        )]
        db = Mock()
        db.execute.return_value.all.return_value = [("jira-connection", "jira-resource", "jira")]
        db.scalars.side_effect = [
            SimpleNamespace(all=Mock(return_value=[sync_run])),
            SimpleNamespace(all=Mock(return_value=rows)),
        ]

        result = engineering_performance_trends_metric_value(db, project, "Performance Trends", now=now)

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertEqual("mapped", result["provenance"]["mapping_status"])
        self.assertIn("older than 30 days", result["provenance"]["reason"])

    def test_engineering_performance_trends_metric_uses_only_current_complete_selected_history(self) -> None:
        now = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
        project = SimpleNamespace(id="flowline-project")
        sync_run = SimpleNamespace(
            id="jira-sync", connection_id="jira-connection", status="completed",
            started_at=now - timedelta(hours=1),
        )
        marker_time = now - timedelta(minutes=30)
        rows = [SimpleNamespace(
            object_type="work_item_history_sync",
            resource_id="jira-resource",
            source_updated_at=marker_time,
            ingested_at=marker_time,
            payload={"source": "jira", "status": "completed", "issues_seen": 9, "events_seen": 18},
        )]
        for bucket_index, cycle_days in enumerate((10.0, 8.0, 6.0)):
            bucket_start = now - timedelta(days=84) + timedelta(days=bucket_index * 28 + 2)
            for sample_index in range(3):
                work_item_id = f"ENG-{bucket_index}-{sample_index}"
                completed_at = bucket_start + timedelta(days=sample_index * 5)
                started_at = completed_at - timedelta(days=cycle_days)
                for transition_index, (status, changed_at) in enumerate((
                    ("In Progress", started_at),
                    ("Done", completed_at),
                )):
                    rows.append(SimpleNamespace(
                        object_type="work_item_transition",
                        resource_id="jira-resource",
                        external_id=f"{work_item_id}:{transition_index}",
                        payload={"source": "jira", "work_item_id": work_item_id, "to_status": status},
                        source_created_at=changed_at,
                        source_updated_at=marker_time,
                    ))
        db = Mock()
        db.execute.return_value.all.return_value = [("jira-connection", "jira-resource", "jira")]
        db.scalars.side_effect = [
            SimpleNamespace(all=Mock(return_value=[sync_run])),
            SimpleNamespace(all=Mock(return_value=rows)),
        ]

        result = engineering_performance_trends_metric_value(db, project, "Performance Trends", now=now)

        self.assertEqual("-40.0%", result["metric"]["value"])
        self.assertEqual("mapped", result["provenance"]["mapping_status"])
        self.assertEqual(9, result["provenance"]["record_count"])
        self.assertEqual(
            ["Weeks 12–9", "Weeks 8–5", "Last 4 weeks"],
            [detail["label"] for detail in result["details"][:3]],
        )
        self.assertIn("not a productivity score", result["description"])

    def test_sonarqube_measures_back_code_health_quality_metrics_and_debt(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="sonar-user", subject="sonar-user", display_name="Sonar User", role="Admin")
            workspace = Workspace(id="sonar-workspace", name="Sonar Workspace", slug="sonar-workspace")
            project = Project(id="sonar-project", workspace_id=workspace.id, name="Sonar Project", slug="sonar-project")
            connection = IntegrationConnection(
                id="sonar-connection", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                provider="sonarqube", external_account_id="sonarcloud.io:engos-org", external_account_name="engos-org",
                auth_type="bearer_token", credential_ciphertext="encrypted-token", settings={"base_url": "https://sonarcloud.io", "organization": "engos-org"},
                status="connected",
            )
            resource = IntegrationResource(
                id="sonar-resource", connection_id=connection.id, resource_type="sonarqube_project",
                external_id="engos:api", name="EngOS API", selected=True,
            )
            db.add_all([user, workspace, project, connection, resource])
            db.flush()
            db.add(IntegrationSyncRun(
                id="sonar-sync", connection_id=connection.id, status="completed", records_saved=2,
                started_at=now, completed_at=now,
            ))
            measures = {
                "alert_status": "ERROR",
                "sqale_rating": "2",
                "sqale_index": "135",
                "open_issues": "7",
                "ncloc": "2400",
                "code_smells": "4",
            }
            db.add_all([
                SourceRecord(
                    id="sonar-measures", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="sonarqube_project_measures", external_id=resource.id, title=resource.name,
                    payload={"source": "sonarqube", "project_key": resource.external_id, "analysis_date": now.isoformat(), "measures": measures},
                    source_updated_at=now,
                ),
                SourceRecord(
                    id="sonar-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="sonarqube_project_measure_sync", external_id=resource.id, title=resource.name,
                    payload={"source": "sonarqube", "status": "completed", "project_key": resource.external_id, "analysis_date": now.isoformat(), "available_metric_keys": sorted(measures), "inventory_complete": True},
                    source_updated_at=now,
                ),
            ])
            db.flush()
            rows = db.scalars(select(SourceRecord).where(SourceRecord.connection_id == connection.id)).all()

            expected = {
                "Code Health": ("ERROR", "quality gate status"),
                "Code Quality": ("B", "maintainability rating"),
                "Technical Debt": ("135", "remediation minutes"),
                "Code Metrics": ("7", "open SonarQube issues"),
            }
            for title, (value, label) in expected.items():
                with self.subTest(title=title):
                    card = _metric_value(db, project, title, rows)
                    self.assertEqual(value, card["metric"]["value"])
                    self.assertEqual(label, card["metric"]["label"])
                    self.assertEqual("selected_sonarqube_project_measures", card["provenance"]["source"])
                    self.assertIn("not a composite quality score", card["description"].casefold())

            workspace_cards = {
                title: _workspace_metric_value(db, workspace, title)
                for title in expected
            }
            self.assertEqual("0/1 pass", workspace_cards["Code Health"]["metric"]["value"])
            self.assertEqual("B", workspace_cards["Code Quality"]["metric"]["value"])
            self.assertEqual("135", workspace_cards["Technical Debt"]["metric"]["value"])
            self.assertEqual("7", workspace_cards["Code Metrics"]["metric"]["value"])

    def test_sonarqube_metrics_require_a_complete_fresh_analysis_and_latest_successful_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="sonar-stale-user", subject="sonar-stale-user", display_name="Sonar User", role="Admin")
            workspace = Workspace(id="sonar-stale-workspace", name="Sonar Stale Workspace", slug="sonar-stale-workspace")
            project = Project(id="sonar-stale-project", workspace_id=workspace.id, name="Sonar Stale", slug="sonar-stale")
            connection = IntegrationConnection(
                id="sonar-stale-connection", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                provider="sonarqube", external_account_id="sonarqube.example.test", external_account_name="SonarQube",
                auth_type="bearer_token", credential_ciphertext="encrypted-token", settings={"base_url": "https://sonarqube.example.test"},
                status="connected",
            )
            resource = IntegrationResource(
                id="sonar-stale-resource", connection_id=connection.id, resource_type="sonarqube_project",
                external_id="legacy:service", name="Legacy Service", selected=True,
            )
            db.add_all([user, workspace, project, connection, resource])
            db.flush()
            db.add(IntegrationSyncRun(
                id="sonar-stale-sync", connection_id=connection.id, status="completed", records_saved=2,
                started_at=now, completed_at=now,
            ))
            snapshot_time = now - timedelta(days=31)
            measures = {"alert_status": "OK"}
            snapshot = SourceRecord(
                id="sonar-stale-measures", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id,
                object_type="sonarqube_project_measures", external_id=resource.id, title=resource.name,
                payload={"source": "sonarqube", "project_key": resource.external_id, "analysis_date": snapshot_time.isoformat(), "measures": measures},
                source_updated_at=snapshot_time,
            )
            marker = SourceRecord(
                id="sonar-stale-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id,
                object_type="sonarqube_project_measure_sync", external_id=resource.id, title=resource.name,
                payload={"source": "sonarqube", "status": "completed", "project_key": resource.external_id, "analysis_date": snapshot_time.isoformat(), "available_metric_keys": ["alert_status"], "inventory_complete": True},
                source_updated_at=snapshot_time,
            )
            db.add_all([snapshot, marker])
            db.flush()
            rows = [snapshot, marker]
            stale = _metric_value(db, project, "Code Health", rows)
            self.assertEqual("N/A", stale["metric"]["value"])
            self.assertIn("30 days", stale["description"])

            snapshot_time = now - timedelta(hours=1)
            snapshot.source_updated_at = snapshot_time
            snapshot.payload = {**snapshot.payload, "analysis_date": snapshot_time.isoformat()}
            marker.source_updated_at = snapshot_time
            marker.payload = {**marker.payload, "analysis_date": snapshot_time.isoformat(), "inventory_complete": False}
            db.flush()
            incomplete = _metric_value(db, project, "Code Health", rows)
            self.assertEqual("N/A", incomplete["metric"]["value"])
            self.assertIn("incomplete", incomplete["description"].casefold())

            marker.payload = {**marker.payload, "inventory_complete": True}
            db.add(IntegrationSyncRun(
                id="sonar-failed-latest-sync", connection_id=connection.id, status="failed", records_seen=0,
                started_at=now + timedelta(seconds=1), completed_at=now + timedelta(seconds=2),
            ))
            db.flush()
            failed_latest_sync = _metric_value(db, project, "Code Health", rows)
            self.assertEqual("N/A", failed_latest_sync["metric"]["value"])
            self.assertIn("latest sonarqube sync did not complete", failed_latest_sync["description"].casefold())

    def test_bdd_execution_status_uses_latest_complete_run_and_excludes_retry_attempts(self) -> None:
        now = datetime.now(timezone.utc)
        project = SimpleNamespace(id="bdd-project", workspace_id="bdd-workspace")

        def report(report_id: str, finished_at: datetime, created_at: datetime, *, success: bool, passed: int, failed: int, skipped: int, retried: int = 0) -> EvidenceArtifact:
            return EvidenceArtifact(
                id=report_id,
                workspace_id=project.workspace_id,
                project_id=project.id,
                uploaded_by="bdd-user",
                artifact_format="cucumber_messages",
                kind="test_result",
                file_name=f"{report_id}.ndjson",
                sha256=hashlib.sha256(report_id.encode()).hexdigest(),
                byte_size=100,
                summary_json={
                    "scenario_count": passed + failed + skipped,
                    "passed_scenarios": passed,
                    "failed_scenarios": failed,
                    "skipped_scenarios": skipped,
                    "pending_scenarios": 0,
                    "unknown_scenarios": 0,
                    "retried_scenarios": retried,
                    "run_success": success,
                    "run_finished_at": finished_at.isoformat(),
                },
                created_at=created_at,
            )

        older_run_uploaded_later = report(
            "bdd-older-run", now - timedelta(days=2), now, success=False, passed=0, failed=1, skipped=0,
        )
        newest_run_uploaded_earlier = report(
            "bdd-newest-run", now - timedelta(hours=1), now - timedelta(days=1), success=True, passed=2, failed=0, skipped=1, retried=1,
        )

        card = _metric_value(
            None,
            project,
            "BDD Execution Status",
            [],
            [older_run_uploaded_later, newest_run_uploaded_earlier],
        )

        self.assertEqual("PASSED", card["metric"]["value"])
        self.assertEqual("Cucumber run status", card["metric"]["label"])
        self.assertEqual("latest_cucumber_messages_report", card["provenance"]["source"])
        self.assertIn("2 / 3", str(card["details"]))
        self.assertIn("not a coverage", card["description"].casefold())

    def test_bdd_execution_status_is_na_for_stale_incomplete_or_missing_reports(self) -> None:
        now = datetime.now(timezone.utc)
        project = SimpleNamespace(id="bdd-stale-project", workspace_id="bdd-stale-workspace")
        base = {
            "scenario_count": 1,
            "passed_scenarios": 1,
            "failed_scenarios": 0,
            "skipped_scenarios": 0,
            "pending_scenarios": 0,
            "unknown_scenarios": 0,
            "retried_scenarios": 0,
            "run_success": True,
            "run_finished_at": (now - timedelta(days=31)).isoformat(),
        }
        stale_report = EvidenceArtifact(
            id="bdd-stale-report", workspace_id=project.workspace_id, project_id=project.id,
            uploaded_by="bdd-user", artifact_format="cucumber_messages", kind="test_result",
            file_name="stale.ndjson", sha256=hashlib.sha256(b"stale").hexdigest(), byte_size=100,
            summary_json=base, created_at=now,
        )

        stale = _metric_value(None, project, "BDD Execution Status", [], [stale_report])
        malformed = _metric_value(None, project, "BDD Execution Status", [], [SimpleNamespace(
            id="bdd-malformed-report", kind="test_result", artifact_format="cucumber_messages",
            file_name="malformed.ndjson", created_at=now, summary_json={**base, "run_finished_at": now.isoformat(), "failed_scenarios": -1},
        )])
        missing = _metric_value(None, project, "BDD Execution Status", [], [])

        self.assertEqual(["N/A", "N/A", "N/A"], [stale["metric"]["value"], malformed["metric"]["value"], missing["metric"]["value"]])
        self.assertIn("30 days", stale["description"])
        self.assertIn("incomplete", malformed["description"].casefold())
        self.assertIn("Cucumber Messages", missing["description"])

    def test_workspace_bdd_status_requires_a_fresh_complete_report_for_every_project(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [User.__table__, Workspace.__table__, Project.__table__, EvidenceArtifact.__table__]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="bdd-workspace-user", subject="bdd-workspace-user", display_name="BDD User", role="Admin")
            workspace = Workspace(id="bdd-workspace", name="BDD Workspace", slug="bdd-workspace")
            first = Project(id="bdd-project-one", workspace_id=workspace.id, name="One", slug="one")
            second = Project(id="bdd-project-two", workspace_id=workspace.id, name="Two", slug="two")
            db.add_all([user, workspace, first, second])
            db.flush()

            def add_report(report_id: str, project: Project, *, success: bool, passed: int, failed: int) -> None:
                db.add(EvidenceArtifact(
                    id=report_id, workspace_id=workspace.id, project_id=project.id, uploaded_by=user.id,
                    artifact_format="cucumber_messages", kind="test_result", file_name=f"{report_id}.ndjson",
                    sha256=hashlib.sha256(report_id.encode()).hexdigest(), byte_size=100,
                    summary_json={
                        "scenario_count": passed + failed, "passed_scenarios": passed, "failed_scenarios": failed,
                        "skipped_scenarios": 0, "pending_scenarios": 0, "unknown_scenarios": 0,
                        "retried_scenarios": 0, "run_success": success, "run_finished_at": now.isoformat(),
                    },
                    created_at=now,
                ))

            add_report("bdd-project-one-report", first, success=True, passed=2, failed=0)
            db.flush()
            partial = _workspace_metric_value(db, workspace, "BDD Execution Status")
            self.assertEqual("N/A", partial["metric"]["value"])
            self.assertIn("1 / 2", str(partial["details"]))

            add_report("bdd-project-two-report", second, success=False, passed=0, failed=1)
            db.flush()
            complete = _workspace_metric_value(db, workspace, "BDD Execution Status")
            self.assertEqual("FAILED", complete["metric"]["value"])
            self.assertIn("3", str(complete["details"]))
            self.assertIn("2 / 2", complete["status_line"])

    def test_bdd_execution_status_is_returned_by_the_live_card_api(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        now = datetime.now(timezone.utc)
        principal = Principal(subject="bdd-api-user", display_name="BDD API User", role="Admin")
        with Session(engine) as db:
            user = User(id="bdd-api-user", subject=principal.subject, display_name=principal.display_name, role="Admin")
            workspace = Workspace(id="bdd-api-workspace", name="BDD API Workspace", slug="bdd-api-workspace")
            project = Project(id="bdd-api-project", workspace_id=workspace.id, name="BDD API Project", slug="bdd-api-project")
            membership = WorkspaceMembership(id="bdd-api-membership", workspace_id=workspace.id, user_id=user.id, role="Admin")
            db.add_all([user, workspace, project, membership])
            db.flush()

            timestamp = {"seconds": int(now.timestamp()), "nanos": now.microsecond * 1000}
            messages = [
                {"pickle": {"id": "api-pickle", "name": "Sensitive scenario title is not retained", "uri": "features/private.feature"}},
                {"testCase": {"id": "api-case", "pickleId": "api-pickle", "testSteps": [{"id": "api-step", "pickleStepId": "api-pickle-step"}]}},
                {"testCaseStarted": {"id": "api-attempt", "testCaseId": "api-case", "attempt": 0, "timestamp": timestamp}},
                {"testStepFinished": {"testCaseStartedId": "api-attempt", "testStepId": "api-step", "testStepResult": {"status": "PASSED", "duration": {"seconds": 0, "nanos": 1000}}, "timestamp": timestamp}},
                {"testCaseFinished": {"testCaseStartedId": "api-attempt", "timestamp": timestamp, "willBeRetried": False}},
                {"testRunFinished": {"success": True, "timestamp": timestamp}},
            ]
            content = "\n".join(json.dumps(message) for message in messages).encode()
            uploaded = asyncio.run(upload_project_evidence(
                project.id,
                "cucumber_messages",
                UploadFile(file=io.BytesIO(content), filename="latest.ndjson"),
                principal,
                db,
            ))

            response = get_live_card_metrics(
                LiveCardMetricsInput(
                    project_id=project.id,
                    workspace_id=workspace.id,
                    view="quality",
                    role="Admin",
                    card_titles=["BDD Execution Status"],
                    card_instances=[],
                ),
                principal,
                db,
            )

        self.assertEqual("cucumber_messages", uploaded["format"])
        self.assertEqual(1, uploaded["summary"]["scenario_count"])
        self.assertNotIn("Sensitive scenario title", str(uploaded["summary"]))
        self.assertEqual("PASSED", response["cards"][0]["metric"]["value"])
        self.assertEqual("latest_cucumber_messages_report", response["cards"][0]["provenance"]["source"])

    def test_unmapped_cards_disclose_the_missing_onboarding_data_contract(self) -> None:
        titles = [
            "PCI-DSS Blocker", "Uncatalogued Card",
            "Access Control", "Business Monitoring", "Innovation Roadmap",
            "Sprint QA Gate",
        ]
        cards = live_card_metrics(None, None, titles)

        self.assertEqual(["N/A"] * len(titles), [card["metric"]["value"] for card in cards])
        requirements = [card["provenance"]["data_requirement"] for card in cards]
        self.assertIn("PCI-DSS control-to-evidence mappings", requirements[0])
        self.assertIn("explicit source mapping", requirements[1])
        self.assertIn("selected application/IAM permission inventory", requirements[2])
        self.assertIn("business telemetry", requirements[3])
        self.assertIn("prioritized innovation initiative", requirements[4])
        self.assertIn("sprint-specific gate policy", requirements[5])
        self.assertTrue(all(card["provenance"]["mapping_status"] == "unmapped" for card in cards))
        self.assertIn("Required data:", cards[1]["description"])

        feedback = live_card_metrics(None, None, ["User Feedback"])[0]
        self.assertEqual("N/A", feedback["metric"]["value"])
        self.assertEqual("mapped", feedback["provenance"]["mapping_status"])
        self.assertEqual("selected_surveymonkey_numeric_rating_aggregate", feedback["provenance"]["source"])

        mapped_but_unscoped = live_card_metrics(None, None, ["User Adoption", "Feature Flags"])
        self.assertEqual(["N/A", "N/A"], [card["metric"]["value"] for card in mapped_but_unscoped])
        self.assertTrue(all(card["provenance"]["mapping_status"] == "mapped" for card in mapped_but_unscoped))
        self.assertTrue(all("data_requirement" not in card["provenance"] for card in mapped_but_unscoped))

        self.assertEqual("risk_register", CARD_METRIC_RULES[normalize_title("Risk Register")][0])
        project_access = _metric_value(None, SimpleNamespace(id="gap-project"), "Access Control", [])
        workspace_access = _workspace_metric_value(None, SimpleNamespace(id="gap-workspace"), "Access Control")
        self.assertEqual(requirements[2], project_access["provenance"]["data_requirement"])
        self.assertEqual(requirements[2], workspace_access["provenance"]["data_requirement"])
        risk = live_card_metrics(None, None, ["Risk Assessment"])[0]
        self.assertEqual("N/A", risk["metric"]["value"])
        self.assertEqual("mapped", risk["provenance"]["mapping_status"])
        quality = live_card_metrics(None, None, ["Quality Score"])[0]
        self.assertEqual("N/A", quality["metric"]["value"])
        self.assertEqual("mapped", quality["provenance"]["mapping_status"])

    def test_risk_register_counts_only_explicitly_mapped_current_work_items(self) -> None:
        metadata = {"_engos_risk_type_aliases": ["Delivery Risk"]}
        fingerprint = calculate_risk_type_fingerprint(metadata)
        updated_at = datetime(2026, 10, 5, 8, tzinfo=timezone.utc)
        marker = SimpleNamespace(
            object_type="work_item_sync", resource_id="risk-resource", source_updated_at=updated_at,
            ingested_at=updated_at, payload={"risk_type_classification_fingerprint": fingerprint},
        )
        risk = SimpleNamespace(
            object_type="work_item", resource_id="risk-resource", external_id="RISK-1",
            source_updated_at=updated_at, title="Database migration window", project_id="risk-project",
            payload={
                "source": "jira", "issue_type": "Delivery Risk", "status": "In Review",
                "risk_type_classification_fingerprint": fingerprint,
            },
        )
        story = SimpleNamespace(
            object_type="work_item", resource_id="risk-resource", external_id="RISK-2",
            source_updated_at=updated_at, title="Routine story", project_id="risk-project",
            payload={
                "source": "jira", "issue_type": "Story", "status": "In Progress",
                "risk_type_classification_fingerprint": fingerprint,
            },
        )
        db = Mock()
        db.execute.return_value.all.return_value = [
            ("risk-resource", "jira", metadata, "risk-project", "Risk Project"),
        ]

        with patch(
            "app.project_card_metrics._current_work_item_inventory",
            return_value=([risk, story], None, 1),
        ):
            card = _metric_value(
                db,
                SimpleNamespace(id="risk-project", name="Risk Project"),
                "Risk Register",
                [marker, risk, story],
            )

        self.assertEqual("1", card["metric"]["value"])
        self.assertEqual("selected_current_mapped_risk_work_items", card["provenance"]["source"])
        self.assertIn("impact and likelihood are not inferred", card["description"].casefold())
        self.assertTrue(any(detail["label"] == "Risk RISK-1" for detail in card["details"]))
        self.assertFalse(any(detail["label"] == "Risk RISK-2" for detail in card["details"]))

    def test_risk_register_is_unavailable_when_mapping_is_missing_or_stale(self) -> None:
        now = datetime(2026, 10, 5, 8, tzinfo=timezone.utc)
        row = SimpleNamespace(
            object_type="work_item", resource_id="risk-resource", external_id="RISK-1",
            source_updated_at=now, title="Migration risk", project_id="risk-project",
            payload={"source": "jira", "issue_type": "Delivery Risk", "status": "Open"},
        )
        marker = SimpleNamespace(
            object_type="work_item_sync", resource_id="risk-resource", source_updated_at=now,
            ingested_at=now, payload={"risk_type_classification_fingerprint": "old-fingerprint"},
        )
        resource_rows = [("risk-resource", "jira", {}, "risk-project", "Risk Project")]
        db = Mock()
        db.execute.return_value.all.return_value = resource_rows
        with patch("app.project_card_metrics._current_work_item_inventory", return_value=([row], None, 1)):
            missing_mapping = _metric_value(
                db, SimpleNamespace(id="risk-project"), "Risk Register", [marker, row],
            )

        self.assertEqual("N/A", missing_mapping["metric"]["value"])
        self.assertIn("Map exact risk", missing_mapping["description"])

        metadata = {"_engos_risk_type_aliases": ["Delivery Risk"]}
        db.execute.return_value.all.return_value = [
            ("risk-resource", "jira", metadata, "risk-project", "Risk Project"),
        ]
        with patch("app.project_card_metrics._current_work_item_inventory", return_value=([row], None, 1)):
            stale_mapping = _metric_value(
                db, SimpleNamespace(id="risk-project"), "Risk Register", [marker, row],
            )

        self.assertEqual("N/A", stale_mapping["metric"]["value"])
        self.assertIn("mappings changed after", stale_mapping["description"].casefold())

    def test_cross_project_risk_uses_authorized_workspace_scope_and_project_breakdown(self) -> None:
        metadata = {"_engos_risk_type_aliases": ["Delivery Risk"]}
        fingerprint = calculate_risk_type_fingerprint(metadata)
        updated_at = datetime(2026, 10, 5, 8, tzinfo=timezone.utc)
        resource_rows = [
            ("risk-resource-a", "jira", metadata, "project-a", "Project A"),
            ("risk-resource-b", "azure_devops", metadata, "project-b", "Project B"),
        ]

        def inventory_record(resource_id: str, external_id: str, project_id: str, object_type: str) -> SimpleNamespace:
            return SimpleNamespace(
                object_type=object_type,
                resource_id=resource_id,
                external_id=external_id,
                project_id=project_id,
                title=f"{project_id} delivery risk",
                source_updated_at=updated_at,
                ingested_at=updated_at,
                payload={
                    "source": "jira" if resource_id.endswith("a") else "azure_devops",
                    "issue_type": "Delivery Risk",
                    "status": "Open",
                    "risk_type_classification_fingerprint": fingerprint,
                },
            )

        rows = [
            inventory_record("risk-resource-a", "marker-a", "project-a", "work_item_sync"),
            inventory_record("risk-resource-a", "RISK-A", "project-a", "work_item"),
            inventory_record("risk-resource-b", "marker-b", "project-b", "work_item_sync"),
            inventory_record("risk-resource-b", "RISK-B", "project-b", "work_item"),
        ]
        rows[0].payload["work_item_ids"] = ["RISK-A"]
        rows[2].payload["work_item_ids"] = ["RISK-B"]
        db = Mock()
        db.execute.return_value.all.return_value = resource_rows
        workspace = SimpleNamespace(id="workspace-risk", name="Workspace Risk")

        with patch("app.project_card_metrics._live_workspace_source_rows", return_value=rows), patch(
            "app.project_card_metrics._current_work_item_inventory",
            return_value=([rows[1], rows[3]], None, 2),
        ):
            card = _workspace_metric_value(db, workspace, "Cross-Project Risk")

        self.assertEqual("2", card["metric"]["value"])
        self.assertEqual("workspace_selected_current_mapped_risk_work_items", card["provenance"]["source"])
        self.assertEqual("workspace-risk", card["provenance"]["workspace_id"])
        self.assertTrue(any(detail["label"] == "Project A · mapped risks" and detail["value"] == "1" for detail in card["details"]))
        self.assertTrue(any(detail["label"] == "Project B · mapped risks" and detail["value"] == "1" for detail in card["details"]))

    def test_flow_efficiency_uses_explicit_activity_mapping_and_complete_story_intervals(self) -> None:
        created_at = datetime(2026, 10, 2, 12, tzinfo=timezone.utc)
        story = SimpleNamespace(
            resource_id="jira-flow-resource",
            external_id="FLOW-1",
            source_created_at=created_at,
            payload={"source": "jira", "status": "Done"},
        )

        def transition(from_status: str, to_status: str, changed_at: datetime) -> SimpleNamespace:
            return SimpleNamespace(
                object_type="work_item_transition",
                resource_id="jira-flow-resource",
                source_created_at=None,
                payload={
                    "source": "jira", "work_item_id": "FLOW-1", "from_status": from_status,
                    "to_status": to_status, "changed_at": changed_at.isoformat(),
                },
            )

        rows = [
            transition("Open", "In Progress", datetime(2026, 10, 3, 12, tzinfo=timezone.utc)),
            transition("In Progress", "Blocked", datetime(2026, 10, 3, 18, tzinfo=timezone.utc)),
            transition("Blocked", "In Progress", datetime(2026, 10, 4, 6, tzinfo=timezone.utc)),
            transition("In Progress", "Done", datetime(2026, 10, 4, 12, tzinfo=timezone.utc)),
        ]

        summary, error = _calculate_flow_efficiency_metrics(
            [(story, "done")],
            rows,
            {"jira-flow-resource": {"done": "done"}},
            {"jira-flow-resource": {"open": "waiting", "in progress": "active", "blocked": "waiting"}},
            now=datetime(2026, 10, 5, 12, tzinfo=timezone.utc),
        )

        self.assertIsNone(error)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(12 * 60 * 60, summary["active_seconds"])
        self.assertEqual(36 * 60 * 60, summary["waiting_seconds"])
        self.assertEqual(25.0, summary["active_percent"])
        self.assertEqual(1, summary["completed_stories_30d"])
        self.assertEqual("FLOW-1", summary["cycles"][0]["work_item_id"])
        self.assertEqual("jira", summary["cycles"][0]["source"])
        self.assertEqual(12 * 3600, summary["cycles"][0]["active_seconds"])
        self.assertEqual("12.0h", summary["cycles"][0]["active_time"])
        self.assertFalse(summary["cycles_truncated"])

    def test_flow_efficiency_withholds_result_for_unclassified_or_broken_history(self) -> None:
        story = SimpleNamespace(
            resource_id="jira-flow-resource", external_id="FLOW-2", source_created_at=datetime(2026, 10, 2, tzinfo=timezone.utc),
            payload={"source": "jira", "status": "Done"},
        )
        event = SimpleNamespace(
            object_type="work_item_transition", resource_id="jira-flow-resource", source_created_at=None,
            payload={
                "source": "jira", "work_item_id": "FLOW-2", "from_status": "Paused", "to_status": "Done",
                "changed_at": "2026-10-04T12:00:00+00:00",
            },
        )

        summary, error = _calculate_flow_efficiency_metrics(
            [(story, "done")], [event], {"jira-flow-resource": {"done": "done"}},
            {"jira-flow-resource": {"in progress": "active"}},
            now=datetime(2026, 10, 5, tzinfo=timezone.utc),
        )

        self.assertIsNone(summary)
        self.assertIn("unmapped", (error or "").casefold())

    def test_flow_efficiency_accepts_only_verified_zero_duration_ado_creation(self) -> None:
        created = datetime(2026, 10, 2, 12, tzinfo=timezone.utc)
        story = SimpleNamespace(resource_id="ado", external_id="3", source_created_at=created,
                                payload={"source": "azure_devops", "status": "Done"})

        def event(before, after, at, **extra):
            return SimpleNamespace(object_type="work_item_transition", resource_id="ado", source_created_at=at,
                payload={"source": "azure_devops", "work_item_id": "3", "from_status": before,
                         "to_status": after, "changed_at": at.isoformat(), **extra})

        initial = event("", "To Do", created, initial_state=True)
        rows = [initial, event("To Do", "Doing", created + timedelta(hours=1)),
                event("Doing", "Done", created + timedelta(hours=4))]
        phases = {"ado": {"done": "done"}}
        activity = {"ado": {"to do": "waiting", "doing": "active"}}
        summary, error = _calculate_flow_efficiency_metrics([(story, "done")], rows, phases, activity,
            now=created + timedelta(days=1))
        self.assertIsNone(error)
        self.assertEqual(75.0, summary["active_percent"])
        self.assertEqual(3600, summary["waiting_seconds"])
        initial.source_created_at = created + timedelta(seconds=1)
        summary, error = _calculate_flow_efficiency_metrics([(story, "done")], rows, phases, activity,
            now=created + timedelta(days=1))
        self.assertIsNone(summary)
        self.assertIn("missing its from/to", error)

    def test_flow_efficiency_reopened_story_excludes_post_completion_idle_time(self) -> None:
        created_at = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)
        story = SimpleNamespace(
            resource_id="jira-flow-resource", external_id="FLOW-3", source_created_at=created_at,
            payload={"source": "jira", "status": "Done"},
        )

        def event(from_status: str, to_status: str, at: datetime, identity: str) -> SimpleNamespace:
            return SimpleNamespace(
                object_type="work_item_transition", resource_id="jira-flow-resource", external_id=identity,
                source_created_at=at,
                payload={"source": "jira", "work_item_id": "FLOW-3", "from_status": from_status, "to_status": to_status},
            )

        events = [
            event("Open", "In Progress", datetime(2026, 10, 2, 12, tzinfo=timezone.utc), "1"),
            event("In Progress", "Done", datetime(2026, 10, 3, 0, tzinfo=timezone.utc), "2"),
            event("Done", "In Progress", datetime(2026, 10, 4, 12, tzinfo=timezone.utc), "3"),
            event("In Progress", "Blocked", datetime(2026, 10, 4, 18, tzinfo=timezone.utc), "4"),
            event("Blocked", "Done", datetime(2026, 10, 5, 0, tzinfo=timezone.utc), "5"),
        ]

        summary, error = _calculate_flow_efficiency_metrics(
            [(story, "done")], events, {"jira-flow-resource": {"done": "done"}},
            {"jira-flow-resource": {"open": "waiting", "in progress": "active", "blocked": "waiting"}},
            now=datetime(2026, 10, 5, 12, tzinfo=timezone.utc),
        )

        self.assertIsNone(error)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(6 * 3600, summary["active_seconds"])
        self.assertEqual(6 * 3600, summary["waiting_seconds"])
        self.assertEqual(50.0, summary["active_percent"])

    def test_delivery_metrics_reconstruct_due_date_at_completion_and_keep_each_dates_precision(self) -> None:
        observed_at = datetime(2026, 10, 4, 12, tzinfo=timezone.utc)
        stories = [
            (SimpleNamespace(
                resource_id="jira-resource", external_id="ENG-1",
                payload={"source": "jira", "due_date": "2026-10-10"},
            ), "done"),
            (SimpleNamespace(
                resource_id="jira-resource", external_id="ENG-2",
                payload={"source": "jira", "due_date": "2026-10-03T14:00:00+00:00"},
            ), "done"),
        ]

        def history_row(kind: str, issue_id: str, changed_at: datetime, **payload: object) -> SimpleNamespace:
            return SimpleNamespace(
                object_type=kind,
                resource_id="jira-resource",
                source_created_at=None,
                payload={"source": "jira", "work_item_id": issue_id, "changed_at": changed_at.isoformat(), **payload},
            )

        started_at = datetime(2026, 10, 1, 15, tzinfo=timezone.utc)
        completed_at = datetime(2026, 10, 3, 15, tzinfo=timezone.utc)
        rows = [
            history_row("work_item_transition", issue_id, started_at, to_status="In Progress")
            for issue_id in ("ENG-1", "ENG-2")
        ] + [
            history_row("work_item_transition", issue_id, completed_at, to_status="Done")
            for issue_id in ("ENG-1", "ENG-2")
        ]
        rows.append(history_row(
            "work_item_due_date_transition",
            "ENG-1",
            datetime(2026, 10, 3, 16, tzinfo=timezone.utc),
            from_due_date="2026-10-03",
            to_due_date="2026-10-10",
        ))

        summary, error = _calculate_delivery_story_metrics(
            stories,
            rows,
            {"jira-resource": {"done": "done"}},
            now=observed_at,
        )

        self.assertIsNone(error)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(2, summary["completed_stories_30d"])
        self.assertEqual(2, summary["due_dated_stories_30d"])
        self.assertEqual(1, summary["on_time_stories_30d"])
        self.assertEqual(1, summary["late_stories_30d"])
        self.assertEqual(2, summary["throughput_stories_7d"])
        self.assertEqual(2.0, summary["average_cycle_days_30d"])
        self.assertEqual(2, summary["cycle_sample_stories_30d"])
        self.assertEqual(['jira'], summary["cycle_sample_sources"])
        partial, error = _calculate_delivery_story_metrics(
            stories, [row for row in rows if not (row.payload.get('work_item_id') == 'ENG-2' and row.payload.get('to_status') == 'In Progress')],
            {'jira-resource': {'done': 'done'}}, now=observed_at,
        )
        self.assertIsNone(error)
        self.assertEqual(2, partial['completed_stories_30d'])
        self.assertEqual(1, partial['cycle_sample_stories_30d'])
        self.assertEqual(['jira'], partial['cycle_sample_sources'])

    def test_delivery_metrics_is_registered_and_stays_unavailable_without_persisted_sources(self) -> None:
        self.assertEqual("delivery_metrics", CARD_METRIC_RULES[normalize_title("Delivery Metrics")][0])

        result = _metric_value(None, SimpleNamespace(id="delivery-project"), "Delivery Metrics", [])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("persisted selected Jira/Azure DevOps story inventory", result["description"])

    def test_delivery_metrics_reports_short_observed_cycles_without_rounding_to_zero(self) -> None:
        project = SimpleNamespace(id='delivery-project')
        summary = {'completed_stories_30d': 1, 'due_dated_stories_30d': 1, 'on_time_stories_30d': 1,
                   'late_stories_30d': 0, 'throughput_stories_7d': 1, 'cycle_sample_stories_30d': 1, 'cycle_sample_sources': ['jira']}
        for seconds, expected in [(0, '0s'), (0.05, '<0.1s'), (45, '45.0s'), (166.544, '2.8m'), (7200, '2.0h'), (172800, '2.0d')]:
            with self.subTest(seconds=seconds), patch('app.project_card_metrics._current_story_inventory', return_value=([], None, 1)), \
                    patch('app.project_card_metrics._selected_story_history_error', return_value=None), \
                    patch('app.project_card_metrics._configured_workflow_phase_statuses', return_value={}), \
                    patch('app.project_card_metrics._calculate_delivery_story_metrics', return_value=({**summary, 'average_cycle_days_30d':seconds / 86400}, None)):
                result = _metric_value(Mock(), project, 'Delivery Metrics', [])
                self.assertIn({'label':'Cycle Time', 'value':expected}, result['details'])
                self.assertIn({'label':'Cycle-time sample coverage', 'value':'1 / 1 completed stories'}, result['details'])
                self.assertIn({'label':'Cycle-time sources', 'value':'Jira'}, result['details'])

    def test_flow_efficiency_is_registered_and_stays_unavailable_without_persisted_sources(self) -> None:
        self.assertEqual("flow_efficiency", CARD_METRIC_RULES[normalize_title("Flow Efficiency")][0])

        result = _metric_value(None, SimpleNamespace(id="flow-project"), "Flow Efficiency", [])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertEqual(
            ["Active Time", "Wait Time", "Completed stories · rolling 30 days", "Observed cycle time"],
            [detail["label"] for detail in result["details"]],
        )
        self.assertTrue(all(detail["value"] == "N/A" for detail in result["details"]))

    def test_flow_efficiency_api_metric_preserves_existing_card_rows(self) -> None:
        project = SimpleNamespace(id="flow-project", workspace_id="flow-workspace")
        summary = {
            "active_seconds": 12 * 3600,
            "waiting_seconds": 36 * 3600,
            "active_percent": 25.0,
            "waiting_percent": 75.0,
            "total_seconds": 48 * 3600,
            "completed_stories_30d": 1,
        }
        with patch("app.project_card_metrics._current_story_inventory", return_value=([(SimpleNamespace(), "done")], None, 1)), \
             patch("app.project_card_metrics._selected_story_history_error", return_value=None), \
             patch("app.project_card_metrics._configured_status_activity_statuses", return_value=({"flow-resource": {"in progress": "active", "blocked": "waiting"}}, None)), \
             patch("app.project_card_metrics._configured_workflow_phase_statuses", return_value={"flow-resource": {"done": "done"}}), \
             patch("app.project_card_metrics._calculate_flow_efficiency_metrics", return_value=(summary, None)):
            result = _metric_value(Mock(), project, "Flow Efficiency", [])

        self.assertEqual("25.0%", result["metric"]["value"])
        self.assertEqual("active share of observed cycle time", result["metric"]["label"])
        self.assertEqual(
            ["Active Time", "Wait Time", "Completed stories · rolling 30 days", "Observed cycle time"],
            [detail["label"] for detail in result["details"]],
        )
        self.assertEqual("25.0% · 12.0h", result["details"][0]["value"])
        self.assertEqual("75.0% · 36.0h", result["details"][1]["value"])
        self.assertEqual(1, result["provenance"]["record_count"])

    def test_incident_restore_samples_use_complete_histories_and_latest_completed_cycle(self) -> None:
        from app.project_card_metrics import _incident_lifecycle_restore_samples

        start = datetime(2026, 10, 1, 9, tzinfo=timezone.utc)
        incidents = [
            SimpleNamespace(resource_id="jira-a", external_id="ENG-1"),
            SimpleNamespace(resource_id="jira-a", external_id="ENG-2"),
            SimpleNamespace(resource_id="ado-b", external_id="42"),
        ]

        def transition(resource_id: str, work_item_id: str, external_id: str, offset_hours: int, status: str) -> SimpleNamespace:
            changed_at = start + timedelta(hours=offset_hours)
            return SimpleNamespace(
                resource_id=resource_id,
                object_type="work_item_transition",
                external_id=external_id,
                source_created_at=None,
                payload={
                    "work_item_id": work_item_id,
                    "to_status": status,
                    "changed_at": changed_at.isoformat(),
                },
            )

        history_rows = [
            transition("jira-a", "ENG-1", "one-start", 0, "Investigating"),
            transition("jira-a", "ENG-1", "one-restore", 4, "Resolved"),
            transition("jira-a", "ENG-1", "one-reopen", 10, "In Progress"),
            transition("jira-a", "ENG-1", "one-final-restore", 12, "Closed"),
            transition("jira-a", "ENG-2", "two-start", 1, "Investigating"),
            transition("ado-b", "42", "incomplete-start", 2, "Active"),
            transition("jira-a", "ENG-OTHER", "not-current", 0, "Investigating"),
        ]
        samples, history_complete_incident_count = _incident_lifecycle_restore_samples(
            incidents,
            history_rows,
            {"jira-a": None, "ado-b": {"99"}},
            {
                "jira-a": {"started": {"investigating", "in progress"}, "restored": {"resolved", "closed"}},
                "ado-b": {"started": {"active"}, "restored": {"resolved"}},
            },
        )

        self.assertEqual([timedelta(hours=2).total_seconds()], samples)
        self.assertEqual(2, history_complete_incident_count)

    def test_branch_health_reports_required_check_outcomes_only_for_the_current_tip(self) -> None:
        commit_sha = "a" * 40
        branch = SimpleNamespace(
            resource_id="check-outcome-resource",
            payload={"branch_name": "main", "commit_sha": commit_sha, "protected": True},
        )
        policy = {
            "branch": "main",
            "tip_commit_sha": commit_sha,
            "inventory_complete": True,
            "ruleset_inventory_complete": True,
            "active_rule_types": ["required_status_checks"],
            "ruleset_required_status_checks": ["Build"],
            "required_status_checks": ["Build"],
            "ruleset_required_deployment_environments": [],
            "required_status_checks_complete": True,
            "classic_protection_status": "not_provider_reported_protected",
            "required_check_outcomes": {
                "status": "complete",
                "inventory_complete": True,
                "branch": "main",
                "commit_sha": commit_sha,
                "observed_at": "2026-10-04T12:00:00+00:00",
                "checks": [{"context": "Build", "outcome": "passed"}],
            },
        }
        marker = SimpleNamespace(resource_id="check-outcome-resource", payload={"default_branch_policy": policy})
        project = SimpleNamespace(id="check-outcome-project", workspace_id="check-outcome-workspace", configuration={})
        with patch(
            "app.project_card_metrics._current_github_branch_inventory",
            return_value=([branch], None, 1, [marker]),
        ):
            result = _metric_value(Mock(), project, "Branch & Version Health", [])

        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("1 passed", details["Current required-check outcomes (default branch tips)"])
        self.assertEqual("passed · aaaaaaaaaaaa", details["main · Build"])

        policy["required_check_outcomes"]["commit_sha"] = "b" * 40
        with patch(
            "app.project_card_metrics._current_github_branch_inventory",
            return_value=([branch], None, 1, [marker]),
        ):
            stale_result = _metric_value(Mock(), project, "Branch & Version Health", [])
        stale_details = {item["label"]: item["value"] for item in stale_result["details"]}
        self.assertEqual("1", stale_result["metric"]["value"])
        self.assertTrue(stale_details["Current required-check outcomes (default branch tips)"].startswith("N/A"))

    def test_credential_vault_readiness_validates_key_without_returning_it(self) -> None:
        from app.credential_vault import credential_encryption_ready

        valid_key = Fernet.generate_key().decode("ascii")
        with patch("app.credential_vault.INTEGRATION_ENCRYPTION_KEY", ""):
            self.assertFalse(credential_encryption_ready())
        with patch("app.credential_vault.INTEGRATION_ENCRYPTION_KEY", "invalid-key"):
            self.assertFalse(credential_encryption_ready())
        with patch("app.credential_vault.INTEGRATION_ENCRYPTION_KEY", valid_key):
            self.assertTrue(credential_encryption_ready())

    def test_secret_management_uses_encrypted_credential_inventory_in_both_scopes(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__,
            Project.__table__, IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(
            subject="secret-admin",
            display_name="Secret Admin",
            email="secret-admin@example.test",
            role="Admin",
        )
        try:
            with Session(engine) as db:
                user = User(
                    id="secret-user", subject=principal.subject, email=principal.email,
                    display_name=principal.display_name, role=principal.role,
                )
                workspace = Workspace(id="secret-workspace", name="Secret Workspace", slug="secret-workspace")
                project = Project(id="secret-project", workspace_id=workspace.id, name="Secret Project", slug="secret-project")
                other_project = Project(id="secret-other-project", workspace_id=workspace.id, name="Other Project", slug="other-project")
                db.add_all([user, workspace, project, other_project])
                db.flush()
                db.add_all([
                    WorkspaceMembership(id="secret-membership", workspace_id=workspace.id, user_id=user.id, role="Admin"),
                    IntegrationConnection(
                        id="secret-encrypted", workspace_id=workspace.id, project_id=project.id,
                        created_by=user.id, provider="jira", external_account_id="private-jira-account",
                        auth_type="api_token", credential_ciphertext="private-ciphertext-one", status="disconnected",
                    ),
                    IntegrationConnection(
                        id="secret-empty", workspace_id=workspace.id, project_id=project.id,
                        created_by=user.id, provider="github", external_account_id="private-github-account",
                        auth_type="personal_access_token", credential_ciphertext="", status="connected",
                    ),
                    IntegrationConnection(
                        id="secret-other-project", workspace_id=workspace.id, project_id=other_project.id,
                        created_by=user.id, provider="slack", external_account_id="private-slack-account",
                        auth_type="oauth", credential_ciphertext="private-ciphertext-two", status="connected",
                    ),
                ])
                db.commit()

                with patch("app.project_card_metrics.credential_encryption_ready", return_value=True):
                    project_response = get_live_card_metrics(
                        LiveCardMetricsInput(
                            project_id=project.id, workspace_id=None, view="admin", role="Admin",
                            card_titles=["Secrets Management"],
                        ),
                        principal,
                        db,
                    )
                    workspace_response = get_live_card_metrics(
                        LiveCardMetricsInput(
                            project_id=None, workspace_id=workspace.id, view="admin", role="Admin",
                            card_titles=["Secrets Management"],
                        ),
                        principal,
                        db,
                    )

                project_card = project_response["cards"][0]
                workspace_card = workspace_response["cards"][0]
                self.assertEqual("1", project_card["metric"]["value"])
                self.assertEqual("2", workspace_card["metric"]["value"])
                for card in (project_card, workspace_card):
                    details = {item["label"]: item["value"] for item in card["details"]}
                    self.assertEqual("EngOS encrypted integration store", details["Secret manager"])
                    self.assertEqual("Fernet authenticated encryption configured", details["Encryption at rest"])
                    self.assertNotIn("private-ciphertext-one", str(card))
                    self.assertNotIn("private-ciphertext-two", str(card))
                    self.assertNotIn("private-jira-account", str(card))
                    self.assertNotIn("private-github-account", str(card))
                    self.assertNotIn("private-slack-account", str(card))

                with patch("app.project_card_metrics.credential_encryption_ready", return_value=False):
                    unconfigured = get_live_card_metrics(
                        LiveCardMetricsInput(
                            project_id=None, workspace_id=workspace.id, view="admin", role="Admin",
                            card_titles=["Secrets Management"],
                        ),
                        principal,
                        db,
                    )["cards"][0]
                unconfigured_details = {item["label"]: item["value"] for item in unconfigured["details"]}
                self.assertEqual("2", unconfigured["metric"]["value"])
                self.assertEqual("N/A · server-side encryption key unavailable", unconfigured_details["Secret manager"])
                self.assertEqual("N/A · encryption key unavailable", unconfigured_details["Encryption at rest"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_configured_llm_route_metadata_reports_provider_without_exposing_credentials(self) -> None:
        workspace = SimpleNamespace(id="llm-route-workspace", name="LLM Route Workspace")
        project = SimpleNamespace(
            id="llm-route-project",
            workspace_id=workspace.id,
            name="LLM Route Project",
            configuration={},
        )
        secret = "private-opencode-test-key"
        config_patches = (
            patch("app.project_card_metrics.LLM_BASE_URL", "https://opencode.ai/zen/go/v1", create=True),
            patch("app.project_card_metrics.LLM_MODEL", "deepseek-v4.1-flash"),
            patch("app.project_card_metrics.LLM_API_KEY", secret, create=True),
            patch("app.platform_credentials.resolve_platform_values", side_effect=lambda _group, fallback, _db=None: dict(fallback)),
        )
        with config_patches[0], config_patches[1], config_patches[2], config_patches[3]:
            workspace_result = _workspace_metric_value(Mock(), workspace, "AI Provider")
            project_result = _metric_value(Mock(), project, "LLM Model Routing", [])

        for result in (workspace_result, project_result):
            self.assertEqual("deepseek-v4.1-flash", result["metric"]["value"])
            details = {item["label"]: item["value"] for item in result["details"]}
            self.assertEqual("OpenCode Go", details["Provider"])
            self.assertEqual("Configured server-side", details["Credential status"])
            self.assertEqual("Configured", details["Route status"])
            self.assertEqual("N/A · no fallback is configured", details["Fallback"])
            self.assertEqual("N/A", details["Cost telemetry"])
            self.assertNotIn(secret, str(result))

    def test_custom_llm_endpoint_is_not_returned_in_route_metadata(self) -> None:
        workspace = SimpleNamespace(id="custom-llm-workspace", name="Custom LLM Workspace")
        with (
            patch("app.project_card_metrics.LLM_BASE_URL", "https://private-proxy.internal/v1", create=True),
            patch("app.project_card_metrics.LLM_MODEL", "custom-model"),
            patch("app.project_card_metrics.LLM_API_KEY", "private-custom-key", create=True),
            patch("app.platform_credentials.resolve_platform_values", side_effect=lambda _group, fallback, _db=None: dict(fallback)),
        ):
            result = _workspace_metric_value(Mock(), workspace, "AI Provider")

        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertEqual("Custom provider", details["Provider"])
        self.assertNotIn("private-proxy.internal", str(result))
        self.assertNotIn("private-custom-key", str(result))

    def test_mapped_ado_provider_identity_populates_test_queue_without_email(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, ProviderIdentityMapping.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        identity_hash = hashlib.sha256(b"azure_devops-user:private-ado-id").hexdigest()
        with Session(engine) as db:
            user = User(id="queue-mapped-user", subject="queue-mapped-user", display_name="Mapped QA", role="QA Engineer")
            workspace = Workspace(id="queue-mapped-workspace", name="Mapped Queue", slug="mapped-queue")
            project = Project(id="queue-mapped-project", workspace_id=workspace.id, name="Mapped Project", slug="mapped-project")
            connection = IntegrationConnection(
                id="queue-mapped-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="azure_devops", external_account_id="ado-account",
                auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
            )
            db.add_all([user, workspace, project])
            db.flush()
            db.add_all([
                WorkspaceMembership(id="queue-mapped-membership", workspace_id=workspace.id, user_id=user.id, role="QA Engineer"),
                connection,
                ProviderIdentityMapping(
                    id="queue-mapped-identity", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, provider_identity_hash=identity_hash,
                    user_id=user.id, mapped_by=user.id,
                ),
            ])
            db.commit()
            test_case = SimpleNamespace(
                id="queue-mapped-case-record", external_id="201", title="Login behavior",
                connection_id=connection.id, project_id=project.id, workspace_id=workspace.id,
                payload={
                    "source": "azure_devops", "status": "Ready", "assignee": "Mapped QA",
                    "assignee_identity_hash": None,
                    "assignee_provider_identity_hash": identity_hash,
                },
                source_updated_at=datetime.now(timezone.utc),
            )
            with patch("app.project_card_metrics._current_test_case_inventory", return_value=([test_case], None, 1)):
                result = _metric_value(db, project, "My Test Queue", [], principal_user_id=user.id)
                self.assertEqual("1", result["metric"]["value"])
                self.assertNotIn(identity_hash, str(result))

                user.is_active = False
                inactive = _metric_value(db, project, "My Test Queue", [], principal_user_id=user.id)
            self.assertEqual("N/A", inactive["metric"]["value"])
            self.assertIn("inactive", inactive["provenance"]["reason"].casefold())
        engine.dispose()

    def test_incident_command_uses_current_mapped_types_direct_links_and_workspace_scope(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        metadata = {
            "_engos_incident_type_aliases": ["Production Incident"],
            "_engos_post_incident_review_type_aliases": ["Postmortem"],
        }
        fingerprint = calculate_incident_type_fingerprint(metadata)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="incident-card-user", subject="incident-card-user", display_name="Incident Admin", role="Admin")
            workspace = Workspace(id="incident-card-workspace", name="Incident Workspace", slug="incident-workspace")
            project = Project(id="incident-card-project", workspace_id=workspace.id, name="Incident Project", slug="incident-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="incident-card-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="jira", external_account_id="incident-card-account",
                auth_type="api_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="incident-card-resource", connection_id=connection.id, resource_type="board_project",
                external_id="ENG", name="ENG", selected=True, metadata_json=metadata,
            )
            db.add_all([
                connection,
                resource,
                IntegrationSyncRun(
                    id="incident-card-sync", connection_id=connection.id, status="completed",
                    records_saved=3, started_at=now - timedelta(minutes=1), completed_at=now,
                ),
            ])
            db.flush()
            db.add_all([
                SourceRecord(
                    id="incident-card-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                    external_id="ENG", title="Jira work-item inventory", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "completed", "work_item_inventory_complete": True,
                        "work_item_ids": ["ENG-1", "ENG-2"],
                        "incident_type_classification_fingerprint": fingerprint,
                    },
                ),
                SourceRecord(
                    id="incident-card-open", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                    external_id="ENG-1", title="Checkout latency incident", source_updated_at=now,
                    external_url="https://example.atlassian.net/browse/ENG-1",
                    payload={
                        "source": "jira", "status": "In Progress", "issue_type": "Production Incident",
                        "linked_work_item_ids": ["ENG-2"], "linked_work_item_ids_complete": True,
                        "incident_type_classification_fingerprint": fingerprint,
                    },
                ),
                SourceRecord(
                    id="incident-card-review", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                    external_id="ENG-2", title="Checkout latency postmortem", source_updated_at=now,
                    external_url="https://example.atlassian.net/browse/ENG-2",
                    payload={
                        "source": "jira", "status": "Done", "issue_type": "Postmortem",
                        "linked_work_item_ids": [], "linked_work_item_ids_complete": True,
                        "incident_type_classification_fingerprint": fingerprint,
                    },
                ),
            ])
            db.flush()

            source_rows = _live_workspace_source_rows(db, workspace.id)
            project_result = _metric_value(db, project, "Incident Command", source_rows)
            self.assertEqual("1", project_result["metric"]["value"])
            self.assertIn(
                {"label": "Linked post-incident review coverage", "value": "1 of 1 active incidents"},
                project_result["details"],
            )
            self.assertIn("ENG-2", str(project_result["details"]))
            incident = project_result["incident_evidence"]["items"][0]
            self.assertEqual("https://example.atlassian.net/browse/ENG-1", incident["url"])
            self.assertEqual("https://example.atlassian.net/browse/ENG-2", incident["reviews"][0]["url"])
            self.assertEqual(workspace.id, incident["workspace_id"])
            self.assertEqual(project.id, incident["project_id"])
            review = db.get(SourceRecord, "incident-card-review")
            review.external_url = "https://evil.example/browse/ENG-2"
            db.flush()
            invalid_url = _metric_value(db, project, "Incident Command", _live_workspace_source_rows(db, workspace.id))
            self.assertIsNone(invalid_url["incident_evidence"]["items"][0]["reviews"][0]["url"])
            review.external_url = "https://example.atlassian.net/browse/ENG-2"
            db.flush()

            review.payload = {**review.payload, "status": "In Progress", "due_date": now.date().isoformat()}
            db.flush()
            post_mortem = _metric_value(db, project, "Post-Mortem", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("1", post_mortem["metric"]["value"])
            self.assertEqual("nonterminal mapped reviews", post_mortem["metric"]["label"])
            self.assertIn(f"earliest explicit due date {now.date().isoformat()}", post_mortem["status_line"])
            self.assertIn("Review ENG-2", str(post_mortem["details"]))

            workspace_post_mortem = _workspace_metric_value(db, workspace, "Post-Mortem")
            self.assertEqual("1", workspace_post_mortem["metric"]["value"])
            self.assertEqual(workspace.id, workspace_post_mortem["provenance"]["workspace_id"])
            self.assertIn("workspace_selected_current_mapped_post_incident_review_work_items", workspace_post_mortem["provenance"]["source"])

            review.payload = {key: value for key, value in review.payload.items() if key != "status"}
            db.flush()
            missing_review_state = _metric_value(db, project, "Post-Mortem", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", missing_review_state["metric"]["value"])
            self.assertIn("no provider workflow state", missing_review_state["description"])
            review.payload = {**review.payload, "status": "Done"}
            db.flush()

            workspace_result = _workspace_metric_value(db, workspace, "Incident Command")
            self.assertEqual("1", workspace_result["metric"]["value"])
            self.assertEqual(workspace.id, workspace_result["provenance"]["workspace_id"])

            incident = db.get(SourceRecord, "incident-card-open")
            incident.payload = {**incident.payload, "status": "Resolved"}
            db.flush()
            no_active_incidents = _metric_value(db, project, "Incident Command", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("0", no_active_incidents["metric"]["value"])
            self.assertIn("N/A · no active incidents", str(no_active_incidents["details"]))

            incident.payload = {**incident.payload, "status": "In Progress", "linked_work_item_ids_complete": False}
            db.flush()
            incomplete_links = _metric_value(db, project, "Incident Command", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", incomplete_links["metric"]["value"])
            self.assertIn("complete issue-link data", incomplete_links["description"])

            incident.payload = {**incident.payload, "linked_work_item_ids_complete": True}
            resource.metadata_json = {
                **metadata,
                "_engos_incident_type_aliases": ["Customer Incident"],
            }
            db.flush()
            stale_mapping = _metric_value(db, project, "Incident Command", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", stale_mapping["metric"]["value"])
            self.assertIn("mappings changed", stale_mapping["description"])
            stale_post_mortem_mapping = _metric_value(db, project, "Post-Mortem", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", stale_post_mortem_mapping["metric"]["value"])
            self.assertIn("mappings changed", stale_post_mortem_mapping["description"])
        engine.dispose()

    def test_reliability_card_binds_mapped_incident_restore_time_and_withholds_stale_history(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        metadata = {
            "_engos_incident_type_aliases": ["Production Incident"],
            "_engos_incident_lifecycle_state_mapping": {
                "started": ["Investigating"], "restored": ["Resolved"],
            },
        }
        incident_fingerprint = calculate_incident_type_fingerprint(metadata)
        lifecycle_fingerprint = calculate_incident_lifecycle_fingerprint(metadata)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="reliability-user", subject="reliability-user", display_name="Reliability Admin", role="Admin")
            workspace = Workspace(id="reliability-workspace", name="Reliability Workspace", slug="reliability-workspace")
            project = Project(id="reliability-project", workspace_id=workspace.id, name="Reliability Project", slug="reliability-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="reliability-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="jira", external_account_id="reliability-account",
                auth_type="api_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="reliability-resource", connection_id=connection.id, resource_type="board_project",
                external_id="REL", name="REL", selected=True, metadata_json=metadata,
            )
            db.add_all([
                connection,
                resource,
                IntegrationSyncRun(
                    id="reliability-sync", connection_id=connection.id, status="completed",
                    records_saved=5, started_at=now - timedelta(minutes=1), completed_at=now,
                ),
            ])
            db.flush()
            db.add_all([
                SourceRecord(
                    id="reliability-work-item-sync", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                    external_id="REL", title="Jira work-item inventory", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "completed", "work_item_inventory_complete": True,
                        "work_item_ids": ["REL-1"], "incident_type_classification_fingerprint": incident_fingerprint,
                        "incident_lifecycle_classification_fingerprint": lifecycle_fingerprint,
                    },
                ),
                SourceRecord(
                    id="reliability-history-sync", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_history_sync",
                    external_id="REL", title="Jira work-item transition history", source_updated_at=now,
                    payload={"source": "jira", "status": "completed", "issues_seen": 1},
                ),
                SourceRecord(
                    id="reliability-incident", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                    external_id="REL-1", title="Mapped incident", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "Resolved", "issue_type": "Production Incident",
                        "incident_type_classification_fingerprint": incident_fingerprint,
                        "incident_lifecycle_classification_fingerprint": lifecycle_fingerprint,
                    },
                ),
                SourceRecord(
                    id="reliability-start", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_transition",
                    external_id="REL-1:start", title="Incident started", source_updated_at=now,
                    payload={
                        "source": "jira", "work_item_id": "REL-1", "to_status": "Investigating",
                        "changed_at": (now - timedelta(hours=2)).isoformat(),
                    },
                ),
                SourceRecord(
                    id="reliability-restored", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_transition",
                    external_id="REL-1:restore", title="Incident restored", source_updated_at=now,
                    payload={
                        "source": "jira", "work_item_id": "REL-1", "to_status": "Resolved",
                        "changed_at": (now - timedelta(hours=1)).isoformat(),
                    },
                ),
            ])
            db.flush()

            rows = _live_workspace_source_rows(db, workspace.id)
            result = _metric_value(db, project, "Reliability", rows)
            details = {item["label"]: item["value"] for item in result["details"]}
            self.assertEqual("N/A", result["metric"]["value"])
            self.assertEqual("1.0 hours", details["MTTR"])
            self.assertEqual("N/A", details["Error Rate"])
            self.assertIn("not direct service-recovery telemetry", result["status_line"])

            system_reliability = _metric_value(db, project, "System Reliability", rows)
            system_details = {item["label"]: item["value"] for item in system_reliability["details"]}
            self.assertEqual("N/A", system_details["Mean Time Between Failures"])
            self.assertEqual("N/A", system_details["Recovery Time"])

            history_marker = db.get(SourceRecord, "reliability-history-sync")
            history_marker.source_updated_at = now - timedelta(minutes=2)
            db.flush()
            stale = _metric_value(db, project, "Reliability", _live_workspace_source_rows(db, workspace.id))
            stale_details = {item["label"]: item["value"] for item in stale["details"]}
            self.assertEqual("N/A", stale_details["MTTR"])
            self.assertIn("0 of 1 current mapped incidents", stale["status_line"])
        engine.dispose()

    def test_change_queue_requires_exact_onboarding_types_workflow_and_current_inventories(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        metadata = {
            "_engos_change_request_type_aliases": ["RFC"],
            "_engos_workflow_phase_mapping": {"development": ["Open"], "done": ["Complete"]},
        }
        fingerprint = calculate_change_request_fingerprint(metadata)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="change-queue-user", subject="change-queue-user", display_name="Change Admin", role="Admin")
            workspace = Workspace(id="change-queue-workspace", name="Change Workspace", slug="change-queue-workspace")
            project = Project(id="change-queue-project", workspace_id=workspace.id, name="Change Project", slug="change-queue-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="change-queue-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="jira", external_account_id="change-queue-account",
                auth_type="api_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="change-queue-resource", connection_id=connection.id, resource_type="board_project",
                external_id="ENG", name="ENG", selected=True, metadata_json=metadata,
            )
            db.add_all([
                connection,
                resource,
                IntegrationSyncRun(
                    id="change-queue-sync", connection_id=connection.id, status="completed",
                    records_saved=3, started_at=now - timedelta(minutes=1), completed_at=now,
                ),
            ])
            db.flush()
            db.add_all([
                SourceRecord(
                    id="change-queue-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                    external_id="ENG", title="Jira work-item inventory", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "completed", "work_item_inventory_complete": True,
                        "work_item_ids": ["ENG-1", "ENG-2"],
                        "change_request_classification_fingerprint": fingerprint,
                    },
                ),
                SourceRecord(
                    id="change-queue-open", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                    external_id="ENG-1", title="Rotate signing certificate", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "Open", "issue_type": "RFC",
                        "change_request_classification_fingerprint": fingerprint,
                    },
                ),
                SourceRecord(
                    id="change-queue-complete", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                    external_id="ENG-2", title="Update staging network", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "Complete", "issue_type": "RFC",
                        "change_request_classification_fingerprint": fingerprint,
                    },
                ),
            ])
            db.flush()

            source_rows = _live_workspace_source_rows(db, workspace.id)
            project_result = _metric_value(db, project, "Change Queue", source_rows)
            self.assertEqual("1", project_result["metric"]["value"])
            self.assertEqual("active mapped change requests", project_result["metric"]["label"])
            self.assertIn("not an approval queue", project_result["description"])
            self.assertIn({"label": "Completed mapped change requests", "value": "1"}, project_result["details"])

            management_result = _metric_value(db, project, "Change Management", source_rows)
            self.assertEqual("2", management_result["metric"]["value"])
            self.assertEqual("mapped changes tracked", management_result["metric"]["label"])
            management_details = {item["label"]: item["value"] for item in management_result["details"]}
            self.assertEqual("1", management_details["Active mapped changes"])
            self.assertEqual("1", management_details["Completed mapped changes"])
            self.assertIn("does not infer impact assessment or approval", management_result["description"])

            workspace_result = _workspace_metric_value(db, workspace, "Change Queue")
            self.assertEqual("1", workspace_result["metric"]["value"])
            self.assertEqual(workspace.id, workspace_result["provenance"]["workspace_id"])
            workspace_management = _workspace_metric_value(db, workspace, "Change Management")
            self.assertEqual("2", workspace_management["metric"]["value"])
            self.assertEqual(workspace.id, workspace_management["provenance"]["workspace_id"])

            resource.metadata_json = {
                **metadata,
                "_engos_change_request_type_aliases": ["Change Request"],
            }
            db.flush()
            stale_mapping = _metric_value(db, project, "Change Queue", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", stale_mapping["metric"]["value"])
            self.assertIn("mappings changed", stale_mapping["description"])

            refreshed_fingerprint = calculate_change_request_fingerprint(metadata)
            resource.metadata_json = metadata
            marker = db.get(SourceRecord, "change-queue-marker")
            marker.payload = {**marker.payload, "change_request_classification_fingerprint": refreshed_fingerprint}
            open_request = db.get(SourceRecord, "change-queue-open")
            open_request.payload = {
                **open_request.payload,
                "status": "Awaiting CAB",
                "change_request_classification_fingerprint": refreshed_fingerprint,
            }
            complete_request = db.get(SourceRecord, "change-queue-complete")
            complete_request.payload = {
                **complete_request.payload,
                "change_request_classification_fingerprint": refreshed_fingerprint,
            }
            db.flush()
            unknown_status = _metric_value(db, project, "Change Queue", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", unknown_status["metric"]["value"])
            self.assertIn("not mapped to a workflow phase", unknown_status["description"])
            unknown_management_status = _metric_value(db, project, "Change Management", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", unknown_management_status["metric"]["value"])
        engine.dispose()

    def test_change_approval_uses_exact_states_and_complete_provider_history(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        metadata = {
            "_engos_change_request_type_aliases": ["RFC"],
            "_engos_workflow_phase_mapping": {"development": ["Review"], "done": ["Approved", "Rejected"]},
            "_engos_change_approval_status_mapping": {
                "pending": ["Review"], "approved": ["Approved"], "rejected": ["Rejected"],
            },
        }
        fingerprint = calculate_change_request_fingerprint(metadata)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="change-approval-user", subject="change-approval-user", display_name="Change Admin", role="Admin")
            workspace = Workspace(id="change-approval-workspace", name="Change Workspace", slug="change-approval-workspace")
            project = Project(id="change-approval-project", workspace_id=workspace.id, name="Change Project", slug="change-approval-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="change-approval-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="jira", external_account_id="change-approval-account",
                auth_type="api_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="change-approval-resource", connection_id=connection.id, resource_type="board_project",
                external_id="ENG", name="ENG", selected=True, metadata_json=metadata,
            )
            db.add_all([
                connection,
                resource,
                IntegrationSyncRun(
                    id="change-approval-sync", connection_id=connection.id, status="completed",
                    records_saved=8, started_at=now - timedelta(minutes=1), completed_at=now,
                ),
            ])
            db.flush()
            db.add_all([
                SourceRecord(
                    id="change-approval-inventory", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                    external_id="ENG", title="Jira work-item inventory", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "completed", "work_item_inventory_complete": True,
                        "work_item_ids": ["ENG-1", "ENG-2", "ENG-3"],
                        "change_request_classification_fingerprint": fingerprint,
                    },
                ),
                SourceRecord(
                    id="change-approval-history-sync", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_history_sync",
                    external_id="ENG", title="Jira work-item history", source_updated_at=now,
                    payload={"source": "jira", "status": "completed", "issues_seen": 3, "events_seen": 5},
                ),
            ])
            for external_id, status in (("ENG-1", "Approved"), ("ENG-2", "Rejected"), ("ENG-3", "Review")):
                db.add(SourceRecord(
                    id=f"change-approval-item-{external_id}", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                    external_id=external_id, title=f"Change {external_id}", source_updated_at=now,
                    payload={
                        "source": "jira", "status": status, "issue_type": "RFC",
                        "change_request_classification_fingerprint": fingerprint,
                    },
                ))
            transitions = [
                ("ENG-1", "Review", now - timedelta(hours=48)),
                ("ENG-1", "Approved", now - timedelta(hours=24)),
                ("ENG-2", "Review", now - timedelta(hours=48)),
                ("ENG-2", "Rejected", now),
                ("ENG-3", "Review", now - timedelta(days=5)),
            ]
            for index, (work_item_id, status, changed_at) in enumerate(transitions):
                db.add(SourceRecord(
                    id=f"change-approval-transition-{index}", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="work_item_transition",
                    external_id=f"history-{index}", title="Provider status transition", source_created_at=changed_at,
                    source_updated_at=changed_at,
                    payload={"source": "jira", "work_item_id": work_item_id, "to_status": status, "changed_at": changed_at.isoformat()},
                ))
            db.flush()

            result = _metric_value(db, project, "Change Approval", _live_workspace_source_rows(db, workspace.id))
            details = {item["label"]: item["value"] for item in result["details"]}
            self.assertEqual("50%", result["metric"]["value"])
            self.assertEqual("1", details["Pending review"])
            self.assertEqual("36.0 hours", details["Average decision time"])
            self.assertEqual("1", details["Rejected this week"])
            self.assertIn("onboarding mappings of Jira/Azure DevOps workflow states", result["description"])

            workspace_result = _workspace_metric_value(db, workspace, "Change Approval")
            self.assertEqual("50%", workspace_result["metric"]["value"])
            self.assertEqual(workspace.id, workspace_result["provenance"]["workspace_id"])

            history_marker = db.get(SourceRecord, "change-approval-history-sync")
            history_marker.payload = {**history_marker.payload, "status": "partial"}
            db.flush()
            incomplete = _metric_value(db, project, "Change Approval", _live_workspace_source_rows(db, workspace.id))
            incomplete_details = {item["label"]: item["value"] for item in incomplete["details"]}
            self.assertTrue(incomplete_details["Average decision time"].startswith("N/A"))
            self.assertTrue(incomplete_details["Rejected this week"].startswith("N/A"))

            resource.metadata_json = {
                **metadata,
                "_engos_change_approval_status_mapping": {
                    "pending": ["Needs Review"], "approved": ["Approved"], "rejected": ["Rejected"],
                },
            }
            stale_mapping = _metric_value(db, project, "Change Approval", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", stale_mapping["metric"]["value"])
            self.assertIn("mappings changed", stale_mapping["description"])
        engine.dispose()

    def test_artifact_cryptography_uses_only_current_cryptographically_verified_github_releases(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="artifact-crypto-user", subject="artifact-crypto-user", display_name="Release Admin", role="Admin")
            workspace = Workspace(id="artifact-crypto-workspace", name="Artifact Workspace", slug="artifact-crypto-workspace")
            project = Project(id="artifact-crypto-project", workspace_id=workspace.id, name="Artifact Project", slug="artifact-crypto-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="artifact-crypto-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="github", external_account_id="artifact-repo-account",
                auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="artifact-crypto-resource", connection_id=connection.id, resource_type="repository",
                external_id="example/artifact", name="example/artifact", selected=True, metadata_json={},
            )
            sync_run = IntegrationSyncRun(
                id="artifact-crypto-sync", connection_id=connection.id, status="completed",
                records_saved=2, started_at=now - timedelta(minutes=1), completed_at=now,
            )
            marker = SourceRecord(
                id="artifact-crypto-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="github_release_attestation_sync",
                external_id="example/artifact", title="GitHub release attestation verification",
                source_updated_at=now,
                payload={
                    "source": "github_attestation", "status": "completed",
                    "verification_inventory_complete": True, "checked_release_ids": ["123"],
                    "verified_release_ids": ["123"], "checked_count": 1, "verification_window_limit": 5,
                },
            )
            verified_release = SourceRecord(
                id="artifact-crypto-release", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="release_attestation",
                external_id="123", title="Release 1.0", source_updated_at=now,
                payload={
                    "source": "github_attestation", "tag_name": "v1.0.0", "status": "verified",
                    "verified": True, "verification_method": "gh_release_verify", "verified_at": now.isoformat(),
                },
            )
            db.add_all([connection, resource, sync_run, marker, verified_release])
            db.flush()

            project_result = _metric_value(db, project, "Artifact Cryptography", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("1", project_result["metric"]["value"])
            self.assertEqual("verified releases (latest 5 per repository)", project_result["metric"]["label"])
            self.assertEqual("selected_github_verified_release_attestations", project_result["provenance"]["source"])
            self.assertTrue(any(item["value"] == "Cryptographic attestation verified" for item in project_result["details"]))

            signature_result = _metric_value(
                db,
                project,
                "Artifact Signature Verification",
                _live_workspace_source_rows(db, workspace.id),
            )
            self.assertEqual("1", signature_result["metric"]["value"])
            self.assertEqual(project_result["provenance"]["source"], signature_result["provenance"]["source"])
            self.assertEqual(project_result["details"], signature_result["details"])

            signing_result = _metric_value(
                db,
                project,
                "Artifact Signing",
                _live_workspace_source_rows(db, workspace.id),
            )
            self.assertEqual("1", signing_result["metric"]["value"])
            self.assertEqual(project_result["provenance"]["source"], signing_result["provenance"]["source"])
            self.assertEqual(project_result["details"], signing_result["details"])
            self.assertIn("arbitrary files or container images", signing_result["provenance"]["formula"])

            workspace_result = _workspace_metric_value(db, workspace, "Artifact Cryptography")
            self.assertEqual("1", workspace_result["metric"]["value"])
            workspace_signature_result = _workspace_metric_value(db, workspace, "Artifact Signature Verification")
            self.assertEqual("1", workspace_signature_result["metric"]["value"])
            workspace_signing_result = _workspace_metric_value(db, workspace, "Artifact Signing")
            self.assertEqual("1", workspace_signing_result["metric"]["value"])

            for state in ("queued", "running"):
                sync_run.status = state
                db.flush()
                for title in ("Artifact Cryptography", "Artifact Signature Verification", "Artifact Signing"):
                    pending = _metric_value(db, project, title, _live_workspace_source_rows(db, workspace.id))
                    self.assertEqual("N/A", pending["metric"]["value"])
                    self.assertIn("import is in progress; wait", pending["description"])
                    self.assertNotIn("unsuccessful", pending["description"])
            sync_run.status = "completed"
            db.flush()

            unsigned_release = SourceRecord(
                id="artifact-crypto-unsigned", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="release_attestation",
                external_id="124", title="Old unsigned release", source_updated_at=now,
                payload={"source": "github_attestation", "status": "unsigned", "verified": False,
                         "immutable": False, "verification_method": "github_release_metadata"},
            )
            db.add(unsigned_release)
            marker.payload = {**marker.payload, "checked_release_ids": ["123", "124"],
                              "unsigned_release_ids": ["124"], "checked_count": 2}
            db.flush()
            mixed = _metric_value(db, project, "Artifact Cryptography", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("1", mixed["metric"]["value"])
            self.assertEqual("1", _workspace_metric_value(db, workspace, "Artifact Cryptography")["metric"]["value"])
            marker.payload = {**marker.payload, "verified_release_ids": ["123", "124"]}
            db.flush()
            overlapping = _metric_value(db, project, "Artifact Cryptography", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", overlapping["metric"]["value"])
            marker.payload = {**marker.payload, "verified_release_ids": ["123"]}
            unsigned_release.payload = {**unsigned_release.payload, "immutable": True}
            db.flush()
            inconsistent = _metric_value(db, project, "Artifact Cryptography", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", inconsistent["metric"]["value"])
            db.delete(unsigned_release)
            db.delete(verified_release)
            marker.payload = {
                **marker.payload, "checked_release_ids": [], "verified_release_ids": [], "unsigned_release_ids": [], "checked_count": 0,
            }
            db.flush()
            empty_window = _metric_value(db, project, "Artifact Cryptography", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("0", empty_window["metric"]["value"])
            empty_signature_window = _metric_value(
                db,
                project,
                "Artifact Signature Verification",
                _live_workspace_source_rows(db, workspace.id),
            )
            self.assertEqual("0", empty_signature_window["metric"]["value"])

            marker.payload = {
                **marker.payload, "status": "unavailable", "verification_inventory_complete": False,
                "availability_reason": "verification_incomplete",
            }
            db.flush()
            failed_check = _metric_value(db, project, "Artifact Cryptography", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", failed_check["metric"]["value"])
            self.assertIn("did not verify", failed_check["description"])
            failed_signature_check = _metric_value(
                db,
                project,
                "Artifact Signature Verification",
                _live_workspace_source_rows(db, workspace.id),
            )
            self.assertEqual("N/A", failed_signature_check["metric"]["value"])
            self.assertIn("did not verify", failed_signature_check["description"])
        engine.dispose()

    def test_drift_detection_uses_fresh_selected_argocd_sync_status_only(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="argocd-drift-user", subject="argocd-drift-user", display_name="Release Admin", role="Admin")
            workspace = Workspace(id="argocd-drift-workspace", name="Argo Drift Workspace", slug="argocd-drift-workspace")
            project = Project(id="argocd-drift-project", workspace_id=workspace.id, name="Argo Drift Project", slug="argocd-drift-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="argocd-drift-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="argocd", external_account_id="argocd-drift-account",
                auth_type="token", credential_ciphertext="encrypted", status="connected",
            )
            resources = [
                IntegrationResource(
                    id=f"argocd-drift-resource-{name}", connection_id=connection.id,
                    resource_type="argocd_application", external_id=name, name=name,
                    selected=True, metadata_json={},
                )
                for name in ("checkout", "catalog")
            ]
            sync_run = IntegrationSyncRun(
                id="argocd-drift-sync", connection_id=connection.id, status="completed",
                records_saved=2, started_at=now - timedelta(minutes=1), completed_at=now,
            )
            db.add_all([connection, *resources, sync_run])
            db.flush()
            applications = [
                SourceRecord(
                    id="argocd-drift-checkout", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resources[0].id, object_type="deployment",
                    external_id="checkout", title="checkout", source_updated_at=now,
                    payload={
                        "source": "argocd", "sync_status": "OutOfSync", "health_status": "Healthy",
                        "destination_cluster": "prod-east", "destination_namespace": "checkout",
                    },
                ),
                SourceRecord(
                    id="argocd-drift-catalog", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resources[1].id, object_type="deployment",
                    external_id="catalog", title="catalog", source_updated_at=now,
                    payload={
                        "source": "argocd", "sync_status": "Synced", "health_status": "Healthy",
                        "destination_cluster": "prod-east", "destination_namespace": "catalog",
                    },
                ),
            ]
            db.add_all(applications)
            db.flush()

            project_result = _metric_value(db, project, "Drift Detection", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("1", project_result["metric"]["value"])
            self.assertEqual("out-of-sync Argo CD applications", project_result["metric"]["label"])
            self.assertIn({"label": "Selected applications covered", "value": "2"}, project_result["details"])
            self.assertIn("does not infer drift severity", project_result["description"])

            workspace_result = _workspace_metric_value(db, workspace, "IaC Drift Detection")
            self.assertEqual("1", workspace_result["metric"]["value"])
            self.assertEqual(workspace.id, workspace_result["provenance"]["workspace_id"])

            applications[0].payload = {**applications[0].payload, "sync_status": "Synced"}
            db.flush()
            measured_zero = _metric_value(db, project, "Drift Detection", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("0", measured_zero["metric"]["value"])

            sync_run.started_at = now + timedelta(minutes=1)
            db.flush()
            stale_snapshot = _metric_value(db, project, "Drift Detection", _live_workspace_source_rows(db, workspace.id))
            self.assertEqual("N/A", stale_snapshot["metric"]["value"])
            self.assertIn("no matching application state", stale_snapshot["description"])
        engine.dispose()

    def test_mapped_jira_test_case_type_populates_queue_and_mapping_changes_stale_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, SourceRecord.__table__, ProviderIdentityMapping.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        metadata = {"_engos_test_case_type_aliases": ["QA Test"]}
        identity_hash = hashlib.sha256(b"jira-user:private-jira-id").hexdigest()
        now = datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="jira-queue-user", subject="jira-queue-user", email=None, display_name="Mapped QA", role="QA Engineer")
                workspace = Workspace(id="jira-queue-workspace", name="Jira Queue", slug="jira-queue")
                project = Project(id="jira-queue-project", workspace_id=workspace.id, name="Jira Project", slug="jira-project")
                connection = IntegrationConnection(
                    id="jira-queue-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="jira", external_account_id="jira-account",
                    auth_type="api_token", credential_ciphertext="encrypted", status="connected",
                )
                db.add_all([user, workspace, project])
                db.flush()
                resource = IntegrationResource(
                    id="jira-queue-resource", connection_id=connection.id, resource_type="board_project",
                    external_id="ENG", name="Jira project", selected=True, metadata_json=metadata,
                )
                case = SourceRecord(
                    id="jira-queue-case", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="test_case",
                    external_id="ENG-42", title="Payment retry", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "Ready", "assignee": "Mapped QA",
                        "assignee_identity_hash": None, "assignee_provider_identity_hash": identity_hash,
                    },
                )
                marker = SourceRecord(
                    id="jira-queue-sync", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="jira_test_case_sync",
                    external_id="ENG", title="Jira Test Case inventory", source_updated_at=now,
                    payload={
                        "source": "jira", "status": "completed", "test_case_inventory_complete": True,
                        "test_case_ids": ["ENG-42"],
                        "type_classification_fingerprint": calculate_test_case_type_fingerprint(metadata),
                    },
                )
                db.add_all([
                    WorkspaceMembership(id="jira-queue-membership", workspace_id=workspace.id, user_id=user.id, role="QA Engineer"),
                    connection, resource, case, marker,
                    ProviderIdentityMapping(
                        id="jira-queue-identity", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, provider_identity_hash=identity_hash,
                        user_id=user.id, mapped_by=user.id,
                    ),
                ])
                db.flush()

                result = _metric_value(db, project, "My Test Queue", [case, marker], principal_user_id=user.id)
                self.assertEqual("1", result["metric"]["value"])
                self.assertEqual("selected_provider_assigned_test_cases", result["provenance"]["source"])
                self.assertEqual("ENG-42", result["test_cases"][0]["id"])
                self.assertNotIn(identity_hash, str(result))

                resource.metadata_json = {"_engos_test_case_type_aliases": ["Manual Test"]}
                db.flush()
                stale = _metric_value(db, project, "My Test Queue", [case, marker], principal_user_id=user.id)
                self.assertEqual("N/A", stale["metric"]["value"])
                self.assertIn("changed after the last sync", stale["provenance"]["reason"])
                resource.metadata_json = {}
                db.flush()
                unmapped_type = _metric_value(db, project, "My Test Queue", [case, marker], principal_user_id=user.id)
                self.assertEqual("N/A", unmapped_type["metric"]["value"])
                self.assertIn("Map the exact Jira issue types", unmapped_type["provenance"]["reason"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_normalized_junit_case_evidence_survives_database_persistence(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [User.__table__, Workspace.__table__, Project.__table__, EvidenceArtifact.__table__]
        Base.metadata.create_all(engine, tables=tables)
        content = b'<testsuite name="api" timestamp="2026-09-30T10:00:00Z"><testcase classname="engos.ApiTests" name="retry" time="0.2"><rerunFailure/></testcase></testsuite>'
        parsed = parse_evidence("junit", "run.xml", content)
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="evidence-user", subject="evidence-user", email=None, display_name="Evidence User", role="Admin"),
                    Workspace(id="evidence-workspace", name="Evidence Workspace", slug="evidence-workspace"),
                    Project(id="evidence-project", workspace_id="evidence-workspace", name="Evidence Project", slug="evidence-project"),
                ])
                db.flush()
                db.add(EvidenceArtifact(
                    id="evidence-junit",
                    workspace_id="evidence-workspace",
                    project_id="evidence-project",
                    uploaded_by="evidence-user",
                    artifact_format=parsed["format"],
                    kind=parsed["kind"],
                    file_name=parsed["filename"],
                    sha256="a" * 64,
                    byte_size=parsed["byte_size"],
                    summary_json=parsed["summary"],
                ))
                db.commit()
                saved = db.get(EvidenceArtifact, "evidence-junit")

                self.assertIsNotNone(saved)
                self.assertEqual(saved.summary_json["test_cases"][0]["outcome"], "passed")
                self.assertTrue(saved.summary_json["test_cases"][0]["explicit_flaky"])
                self.assertEqual(saved.summary_json["execution_started_at"], "2026-09-30T10:00:00+00:00")
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_navigation_cards_have_metric_or_explicit_na_contracts(self) -> None:
        titles = (
            "Story Inbox", "Issue Tracking", "Open Defects", "Defect Trend", "AC Coverage", "AC Generator", "AC Validation", "AC Test Coverage", "BDD Scenarios", "BDD Scenario Review", "Domain Patterns", "Conflict Radar", "Portfolio Health", "Risk Snapshot", "Business Compliance", "Compliance", "Compliance Metrics", "Compliance Package", "SBOM Integrity",
            "Story Pipeline", "Delivery Metrics", "Flow Efficiency", "Stories in QA", "Environment Status", "Pipeline Definition", "Pipeline Run History", "Pipeline Run Status", "Smoke Test Pipeline", "Dependency Graph",
            "Active Blockers", "CI Pipeline Status",
            "Test Coverage", "Test Execution", "BDD Execution Status", "Regression Suites", "Execution Performance", "Test Traceability", "TC Generation", "TC Generation Queue", "TC Approval Backlog", "Test Review Queue", "Test Approval Queue", "My Approval Queue", "Team Workload", "Automation Coverage", "Automation Coverage Map", "Script Generation Queue", "Script Review Queue", "Stale Tests", "Stale Test Register", "Flaky Tests", "Security Scan", "Security Scan Results", "Static Analysis", "SAST Results", "Quality Trends", "My Test Queue", "Pipeline Status", "Release Pipeline", "Promotion Gates", "Gantt Chart", "Delivery Timeline", "Milestone Roadmap",
            "Error Rates", "Uptime", "Reliability", "System Reliability", "Performance", "Performance Metrics", "Active Alerts", "SLO & Error Budget", "SLO Burn & Budget", "SLO Burn Rate",
            "Environment Health", "Deployment Status", "Team Velocity", "Velocity Trends", "Sprint Health", "Project Overview", "Team Capacity", "Squad Capacity", "Platform Health",
            "Workspace Members", "System Status", "Test Automation Health", "Framework Status", "Pipeline Runs",
            "Security & Compliance", "Compliance Posture", "Secrets & Keys", "My Story", "Code Health", "Vulnerability Dashboard",
            "Secrets Scan", "Secrets Release Clearance",
            "Policy Findings", "AI Route & Telemetry", "My PRs", "Review Requests", "Upcoming", "Sprint Progress", "Sprint Orchestration",
            "AI Suggestions", "Traceability", "Notifications", "Design & BA Sync", "Requirements Readiness", "SLO Burn & Synthetic",
            "Knowledge Base", "Cycle Time", "SDLC Velocity", "KPI Performance", "Business Metrics", "Value & ROI", "Delivery Status", "Board Report", "Recent Executions",
            "Upcoming Releases", "Release Plan", "Release Blockers", "Release Checklist", "Go-Live Readiness", "Deployment Sync", "Deployment Success", "Success Rate", "Recent Deployments", "Team Gate", "Security Gate Status", "Security Release Gate",
            "Team Standup Sync", "Workspace Overview", "Portfolio Overview", "AI Provider", "RBAC & Security", "Integration Health", "Data Integration",
            "Admin Actions", "Members & Activity", "Audit Trail", "RBAC Role Management",
            "CI Gate Status", "Pre-PR Checklist", "Design & Dev Sync", "Integrations", "Flaky Test Register", "Release Timeline", "Release Status",
            "Dependency Audit", "Dependency Map", "Cross-Project Dependency Map", "Pipeline Definitions", "Pipeline Health",
            "Dependency Health", "Framework Health",
            "Workspace Health", "Projects", "Operating Modes", "API Credentials", "Webhook Health",
            "Artifact Signature Verification", "Artifact Signing", "Environment Topology", "Rollback Plan", "Rollback Readiness",
            "Deployment Velocity",
            "Requirements Inventory",
            "UAT Completion",
            "UAT Readiness",
            "UAT Sign-off",
            "UAT Sign-off Status",
            "Business Validation",
            "Business Sign-off",
            "Secrets Management", "LLM & AI Engine", "Notifications", "Permission Matrix", "AI Route Policy", "Agent Queue",
            "LLM Model Routing", "Usage & Billing", "Traceability Service Status", "Release Service Health", "Post-Mortem", "Change Queue", "Change Approval", "Change Management", "Enhancement Queue", "Handoff Queue",
        )
        missing = [
            title for title in titles
            if normalize_title(title) not in CARD_METRIC_RULES
            and normalize_title(title) not in CARD_DATA_REQUIREMENTS
        ]
        self.assertEqual(missing, [])

    def test_agent_queue_reports_only_persisted_ri_analysis_statuses_with_project_workspace_scoping(self) -> None:
        self.assertEqual("ri_analysis_queue", CARD_METRIC_RULES[normalize_title("Agent Queue")][0])
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__,
            EvidenceArtifact.__table__, IntegrationConnection.__table__, IntegrationResource.__table__,
            IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="agent-queue-user", display_name="Agent Queue User", role="Admin")
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="agent-queue-user", subject=principal.subject, display_name=principal.display_name, role="Admin"),
                    Workspace(id="agent-queue-workspace", name="Agent Queue Workspace", slug="agent-queue-workspace"),
                    Workspace(id="agent-queue-other-workspace", name="Other Workspace", slug="agent-queue-other-workspace"),
                ])
                db.flush()
                db.add_all([
                    WorkspaceMembership(id="agent-queue-membership", workspace_id="agent-queue-workspace", user_id="agent-queue-user", role="Admin"),
                    Project(id="agent-queue-project", workspace_id="agent-queue-workspace", name="Agent Queue Project", slug="agent-queue-project"),
                    Project(id="agent-queue-sibling", workspace_id="agent-queue-workspace", name="Agent Queue Sibling", slug="agent-queue-sibling"),
                    Project(id="agent-queue-empty", workspace_id="agent-queue-workspace", name="Empty Project", slug="agent-queue-empty"),
                    Project(id="agent-queue-foreign", workspace_id="agent-queue-other-workspace", name="Foreign Project", slug="agent-queue-foreign"),
                ])
                db.flush()
                db.add_all([
                    Requirement(id="agent-queue-req", workspace_id="agent-queue-workspace", project_id="agent-queue-project", title="Queued analysis", created_by="agent-queue-user"),
                    Requirement(id="agent-queue-sibling-req", workspace_id="agent-queue-workspace", project_id="agent-queue-sibling", title="Sibling queued analysis", created_by="agent-queue-user"),
                    Requirement(id="agent-queue-foreign-req", workspace_id="agent-queue-other-workspace", project_id="agent-queue-foreign", title="Foreign queued analysis", created_by="agent-queue-user"),
                ])
                db.flush()
                db.add_all([
                    RISession(id="agent-queue-session", workspace_id="agent-queue-workspace", project_id="agent-queue-project", requirement_id="agent-queue-req", created_by="agent-queue-user", title="Queued analysis"),
                    RISession(id="agent-queue-sibling-session", workspace_id="agent-queue-workspace", project_id="agent-queue-sibling", requirement_id="agent-queue-sibling-req", created_by="agent-queue-user", title="Sibling queued analysis"),
                    RISession(id="agent-queue-foreign-session", workspace_id="agent-queue-other-workspace", project_id="agent-queue-foreign", requirement_id="agent-queue-foreign-req", created_by="agent-queue-user", title="Foreign queued analysis"),
                ])
                db.flush()
                db.add_all([
                    AnalysisRun(id="agent-queue-queued", session_id="agent-queue-session", requirement_id="agent-queue-req", status="queued"),
                    AnalysisRun(id="agent-queue-running", session_id="agent-queue-session", requirement_id="agent-queue-req", status="running"),
                    AnalysisRun(id="agent-queue-failed", session_id="agent-queue-session", requirement_id="agent-queue-req", status="failed"),
                    AnalysisRun(id="agent-queue-completed", session_id="agent-queue-session", requirement_id="agent-queue-req", status="completed"),
                    AnalysisRun(id="agent-queue-sibling-queued", session_id="agent-queue-sibling-session", requirement_id="agent-queue-sibling-req", status="queued"),
                    AnalysisRun(id="agent-queue-foreign-queued", session_id="agent-queue-foreign-session", requirement_id="agent-queue-foreign-req", status="queued"),
                ])
                db.flush()

                project_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="agent-queue-project", workspace_id=None, view="development", role="Admin", card_titles=["Agent Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("1", project_card["metric"]["value"])
                self.assertEqual("queued RI analyses", project_card["metric"]["label"])
                project_details = {item["label"]: item["value"] for item in project_card["details"]}
                self.assertEqual("1", project_details["Running RI analyses"])
                self.assertEqual("1", project_details["Failed RI analyses"])
                self.assertIn("not a general agent scheduler", project_card["description"].casefold())
                self.assertIn("queue age", project_card["description"].casefold())
                self.assertEqual("N/A · RI analysis start timestamps are not persisted", project_details["Average queue wait"])

                workspace_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="agent-queue-workspace", view="development", role="Admin", card_titles=["Agent Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("2", workspace_card["metric"]["value"])
                workspace_details = {item["label"]: item["value"] for item in workspace_card["details"]}
                self.assertEqual("1", workspace_details["Running RI analyses"])
                self.assertEqual("1", workspace_details["Failed RI analyses"])

                empty_project_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="agent-queue-empty", workspace_id=None, view="development", role="Admin", card_titles=["Agent Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("0", empty_project_card["metric"]["value"])

                db.add(AnalysisRun(id="agent-queue-unknown", session_id="agent-queue-session", requirement_id="agent-queue-req", status="paused"))
                db.flush()
                unknown_status_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="agent-queue-project", workspace_id=None, view="development", role="Admin", card_titles=["Agent Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("N/A", unknown_status_card["metric"]["value"])
                self.assertIn("unrecognized", unknown_status_card["provenance"]["reason"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_framework_health_card_uses_onboarding_inventory_without_claiming_versions_or_health(self) -> None:
        self.assertEqual("configured_framework_inventory", CARD_METRIC_RULES[normalize_title("Framework Health")][0])
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            EvidenceArtifact.__table__, IntegrationConnection.__table__, IntegrationResource.__table__,
            IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="framework-user", display_name="Framework User", role="Admin")
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="framework-user", subject=principal.subject, display_name=principal.display_name, role="Admin"),
                    Workspace(id="framework-workspace", name="Framework Workspace", slug="framework-workspace"),
                    Workspace(id="framework-other-workspace", name="Other Workspace", slug="framework-other-workspace"),
                ])
                db.flush()
                db.add_all([
                    WorkspaceMembership(id="framework-membership", workspace_id="framework-workspace", user_id="framework-user", role="Admin"),
                    Project(
                        id="framework-project", workspace_id="framework-workspace", name="Framework Project", slug="framework-project",
                        configuration={
                            "testFrameworks": ["playwright", "Cypress"],
                            "testFrameworkLanguages": {"Playwright": "TypeScript", "Cypress": "JavaScript"},
                        },
                    ),
                    Project(
                        id="framework-sibling", workspace_id="framework-workspace", name="Framework Sibling", slug="framework-sibling",
                        configuration={"testFrameworks": ["Pytest"]},
                    ),
                    Project(
                        id="framework-none", workspace_id="framework-workspace", name="No Framework Project", slug="framework-none",
                        configuration={"testFrameworks": []},
                    ),
                    Project(
                        id="framework-foreign", workspace_id="framework-other-workspace", name="Foreign Framework Project", slug="framework-foreign",
                        configuration={"testFrameworks": ["Cypress"]},
                    ),
                ])
                db.flush()

                project_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="framework-project", workspace_id=None, view="development", role="Admin", card_titles=["Framework Health"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("2", project_card["metric"]["value"])
                self.assertEqual("selected test frameworks", project_card["metric"]["label"])
                project_details = {item["label"]: item["value"] for item in project_card["details"]}
                self.assertEqual("Playwright (TypeScript), Cypress (JavaScript)", project_details["Selected test frameworks"])
                self.assertIn("not assessed", project_card["description"].casefold())
                self.assertEqual("N/A · installed framework versions are not ingested", project_details["Framework versions"])
                self.assertEqual("N/A · no framework health evaluation is persisted", project_details["Health evaluation"])

                workspace_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="framework-workspace", view="development", role="Admin", card_titles=["Framework Health"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("3", workspace_card["metric"]["value"])
                self.assertEqual("selected framework entries across projects", workspace_card["metric"]["label"])
                workspace_details = {item["label"]: item["value"] for item in workspace_card["details"]}
                self.assertEqual("Playwright (TypeScript), Cypress (JavaScript)", workspace_details["Framework Project · selected frameworks"])
                self.assertEqual("Pytest (Python)", workspace_details["Framework Sibling · selected frameworks"])
                self.assertEqual("None selected in onboarding", workspace_details["No Framework Project · selected frameworks"])
                self.assertNotIn("Foreign Framework Project · selected frameworks", workspace_details)

                db.add(Project(
                    id="framework-legacy", workspace_id="framework-workspace", name="Legacy Project", slug="framework-legacy",
                    configuration={},
                ))
                db.flush()
                legacy_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="framework-legacy", workspace_id=None, view="development", role="Admin", card_titles=["Framework Health"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("N/A", legacy_card["metric"]["value"])
                self.assertIn("not recorded", legacy_card["provenance"]["reason"].casefold())

                incomplete_workspace = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="framework-workspace", view="development", role="Admin", card_titles=["Framework Health"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("N/A", incomplete_workspace["metric"]["value"])
                self.assertIn("partial", incomplete_workspace["provenance"]["reason"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_business_signoff_card_uses_latest_explicit_business_gate_decisions(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, ReleaseApproval.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        observed_at = datetime(2026, 10, 5, 10, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                workspace = Workspace(id="signoff-workspace", name="Sign-off Workspace", slug="signoff-workspace")
                project = Project(id="signoff-project", workspace_id=workspace.id, name="Sign-off Project", slug="signoff-project")
                second_project = Project(id="signoff-project-two", workspace_id=workspace.id, name="Sign-off Project Two", slug="signoff-project-two")
                no_gate_project = Project(id="signoff-no-gate-project", workspace_id=workspace.id, name="No Gate Project", slug="no-gate-project")
                canceled_project = Project(id="signoff-canceled-project", workspace_id=workspace.id, name="Canceled Project", slug="canceled-project")
                users = [
                    User(id=f"signoff-user-{suffix}", subject=f"signoff-user-{suffix}", display_name=f"Approver {suffix}", role="BA/PO")
                    for suffix in ("a", "b", "c", "d", "e", "f")
                ]
                db.add_all([workspace, project, second_project, no_gate_project, canceled_project, *users])
                db.flush()

                def approval(
                    record_id: str,
                    release_reference: str,
                    gate_name: str,
                    approver_id: str,
                    status: str,
                    minute: int,
                    target_project_id: str | None = None,
                ) -> ReleaseApproval:
                    requested_at = observed_at + timedelta(minutes=minute)
                    return ReleaseApproval(
                        id=record_id,
                        workspace_id=workspace.id,
                        project_id=target_project_id or project.id,
                        release_reference=release_reference,
                        gate_name=gate_name,
                        approver_user_id=approver_id,
                        requested_by_user_id=users[0].id,
                        due_at=observed_at + timedelta(days=1),
                        status=status,
                        decided_at=requested_at if status in {"approved", "rejected"} else None,
                        created_at=requested_at,
                        updated_at=requested_at,
                    )

                db.add_all([
                    approval("signoff-approved", "Release 2.4", "Business Sign-off", users[0].id, "approved", 0),
                    approval("signoff-rejected-old", "Release 2.4", "Business Sign-off", users[1].id, "rejected", 1),
                    approval("signoff-pending-current", "Release 2.4", "Business Sign-off", users[1].id, "pending", 2),
                    approval("signoff-pending-c", "Release 2.4", "Business Sign-off", users[2].id, "pending", 3),
                    approval("signoff-canceled", "Release 2.4", "Business Sign-off", users[3].id, "canceled", 4),
                    approval("signoff-old-release", "Release 2.3", "Business Sign-off", users[4].id, "approved", -60),
                    approval("signoff-other-gate", "Release 2.4", "QA Approval", users[5].id, "approved", 5),
                    approval("signoff-second-project", "Release 1.2", "Business Sign-off", users[5].id, "rejected", 6, second_project.id),
                    approval("signoff-no-gate-other", "Release 1.0", "QA Approval", users[4].id, "approved", 7, no_gate_project.id),
                    approval("signoff-canceled-only", "Release 1.0", "Business Sign-off", users[3].id, "canceled", 8, canceled_project.id),
                ])
                db.commit()

                card = live_card_metrics(db, project, ["Business Sign-off"])[0]
                self.assertEqual("33%", card["metric"]["value"])
                self.assertEqual("approved of requested sign-offs", card["metric"]["label"])
                self.assertEqual("persisted_engos_business_signoff_approvals", card["provenance"]["source"])
                details = {item["label"]: item["value"] for item in card["details"]}
                self.assertEqual("Release 2.4", details["Latest release reference"])
                self.assertEqual("1", details["Approved requests"])
                self.assertEqual("2", details["Pending requests"])
                self.assertEqual("0", details["Rejected requests"])
                self.assertEqual("1", details["Canceled requests"])
                self.assertNotIn("Approver a", str(card))

                workspace_card = _workspace_metric_value(db, workspace, "Business Sign-off")
                self.assertEqual("25%", workspace_card["metric"]["value"])
                workspace_details = {item["label"]: item["value"] for item in workspace_card["details"]}
                self.assertIn("Sign-off Project: Release 2.4", workspace_details["Latest release references"])
                self.assertIn("Sign-off Project Two: Release 1.2", workspace_details["Latest release references"])
                self.assertEqual("2", workspace_details["Projects with current requests"])

                no_gate = _metric_value(db, no_gate_project, "Business Sign-off", [])
                self.assertEqual("N/A", no_gate["metric"]["value"])
                self.assertIn("exact Business Sign-off gate", no_gate["provenance"]["reason"])
                canceled_only = _metric_value(db, canceled_project, "Business Sign-off", [])
                self.assertEqual("N/A", canceled_only["metric"]["value"])
                self.assertIn("canceled", canceled_only["provenance"]["reason"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_portfolio_overview_reads_only_authorized_workspace_project_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, AuditEvent.__table__,
            IntegrationConnection.__table__, IntegrationSyncRun.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        try:
            with Session(engine) as db:
                workspace = Workspace(id="portfolio-workspace", name="Portfolio", slug="portfolio")
                other_workspace = Workspace(id="portfolio-other-workspace", name="Other", slug="portfolio-other")
                projects = [
                    Project(id="portfolio-project-a", workspace_id=workspace.id, name="Alpha", slug="alpha"),
                    Project(id="portfolio-project-b", workspace_id=workspace.id, name="Beta", slug="beta"),
                    Project(id="portfolio-project-c", workspace_id=workspace.id, name="Gamma", slug="gamma"),
                    Project(id="portfolio-project-other", workspace_id=other_workspace.id, name="Outside", slug="outside"),
                ]
                db.add_all([workspace, other_workspace, *projects])
                db.commit()

                card = live_card_metrics(db, None, ["Portfolio Overview"], workspace=workspace)[0]
                self.assertEqual("3", card["metric"]["value"])
                self.assertEqual("projects in portfolio", card["metric"]["label"])
                self.assertEqual("workspace_projects", card["provenance"]["source"])
                self.assertEqual(
                    ["Alpha", "Beta", "Gamma"],
                    [item["value"] for item in card["details"] if item["label"] == "Project"],
                )
                details = {item["label"]: item["value"] for item in card["details"]}
                self.assertEqual("N/A", details["Project health"])
                self.assertEqual("N/A · no connected sources", details["Source sync status"])
                self.assertNotIn("Outside", str(card))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_regression_suites_uses_only_fresh_mapped_testrail_suite_runs(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime(2026, 10, 4, 3, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="regression-user", subject="regression-user", display_name="QA", role="Admin")
                workspace = Workspace(id="regression-workspace", name="Regression", slug="regression")
                project = Project(id="regression-project", workspace_id=workspace.id, name="Regression", slug="regression")
                db.add_all([user, workspace, project])
                db.flush()
                connection = IntegrationConnection(
                    id="regression-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="testrail", external_account_id="testrail-account",
                    auth_type="api_token", credential_ciphertext="encrypted", status="connected",
                )
                resource = IntegrationResource(
                    id="regression-resource", connection_id=connection.id, resource_type="testrail_project",
                    external_id="7", name="TestRail project", selected=True,
                    metadata_json={"_engos_regression_suite_ids": ["701", "702"]},
                )
                sync = IntegrationSyncRun(
                    id="regression-sync", connection_id=connection.id, status="completed",
                    started_at=now - timedelta(minutes=1), completed_at=now,
                )
                db.add_all([connection, resource, sync])
                db.flush()
                records = [
                    SourceRecord(
                        id="regression-marker", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id,
                        object_type="testrail_regression_run_sync", external_id=resource.id,
                        title="TestRail regression-suite inventory", source_updated_at=now, ingested_at=now,
                        payload={
                            "source": "testrail", "status": "completed", "inventory_complete": True,
                            "suite_identity_complete": True, "suite_mapping_complete": True, "suite_ids": ["701", "702"],
                            "regression_run_ids": ["8101", "8102", "8103"],
                            "regression_runs_seen": 3, "active_run_ids": ["8103"],
                        },
                    ),
                    SourceRecord(
                        id="regression-run-701", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id,
                        object_type="testrail_regression_run", external_id="8101",
                        title="TestRail suite run 8101", source_updated_at=now - timedelta(hours=2),
                        payload={
                            "source": "testrail", "suite_id": "701", "state": "completed",
                            "summary_complete": True, "tests": 10, "passed": 9, "failed": 1,
                            "final_tests": 10, "status_counts": {"passed": 9, "failed": 1},
                        },
                    ),
                    SourceRecord(
                        id="regression-run-702", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id,
                        object_type="testrail_regression_run", external_id="8102",
                        title="TestRail suite run 8102", source_updated_at=now - timedelta(hours=1),
                        payload={
                            "source": "testrail", "suite_id": "702", "state": "completed",
                            "summary_complete": True, "tests": 5, "passed": 4, "failed": 1,
                            "final_tests": 5, "status_counts": {"passed": 4, "failed": 1},
                        },
                    ),
                    SourceRecord(
                        id="regression-run-active", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id,
                        object_type="testrail_regression_run", external_id="8103",
                        title="TestRail suite run 8103", source_updated_at=now,
                        payload={
                            "source": "testrail", "suite_id": "701", "state": "active",
                            "summary_complete": True, "tests": 5, "passed": 2, "failed": 0,
                            "final_tests": 3, "status_counts": {"passed": 2, "untested": 2, "retest": 1},
                        },
                    ),
                ]
                db.add_all(records)
                db.flush()

                result = _metric_value(db, project, "Regression Suites", records)
                self.assertEqual("86.7%", result["metric"]["value"], result)
                self.assertEqual("selected_testrail_regression_suite_runs", result["provenance"]["source"])
                self.assertIn("1 active suite run", result["status_line"])
                self.assertIn("60%", result["status_line"])
                self.assertIn({"label": "Schedule adherence", "value": "N/A · no expected suite schedule is configured"}, result["details"])
                workspace_result = _workspace_metric_value(db, workspace, "Regression Suites")
                self.assertEqual(result["metric"], workspace_result["metric"])
                self.assertEqual(workspace.id, workspace_result["provenance"]["workspace_id"])

                azure_connection = IntegrationConnection(
                    id="regression-azure-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="azure_pipelines", external_account_id="azure-account",
                    auth_type="pat", credential_ciphertext="encrypted", status="connected",
                )
                azure_resource = IntegrationResource(
                    id="regression-azure-resource", connection_id=azure_connection.id,
                    resource_type="ado_project", external_id="project-2", name="Azure project",
                    selected=True, metadata_json={},
                )
                azure_sync = IntegrationSyncRun(
                    id="regression-azure-sync", connection_id=azure_connection.id, status="completed",
                    started_at=now - timedelta(minutes=1), completed_at=now,
                )
                db.add_all([azure_connection, azure_resource, azure_sync])
                db.flush()
                cross_provider_partial = _metric_value(db, project, "Regression Suites", records)
                self.assertEqual("N/A", cross_provider_partial["metric"]["value"])
                self.assertIn("withholds the TestRail-only result", cross_provider_partial["description"])
                azure_resource.metadata_json = {"_engos_regression_pipeline_definition_ids": ["42"]}
                azure_rows = [
                    SourceRecord(
                        id="regression-azure-marker", workspace_id=workspace.id, project_id=project.id,
                        connection_id=azure_connection.id, resource_id=azure_resource.id,
                        object_type="azure_pipeline_sync", external_id="project-2",
                        title="Azure regression inventory", source_updated_at=now, ingested_at=now,
                        payload={
                            "source": "azure_pipelines", "status": "completed",
                            "definition_ids": ["project-2:42"], "definition_inventory_complete": True,
                            "definitions_seen": 1, "regression_definition_ids": ["42"],
                            "regression_definition_mapping_complete": True,
                            "regression_build_definition_inventory_complete": True,
                            "build_ids": ["9201"], "build_inventory_complete": True,
                            "build_window_complete": True, "builds_seen": 1,
                            "test_run_ids": ["9301"], "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1,
                            "test_runs_seen": 1, "regression_test_run_inventory_complete": True,
                        },
                    ),
                    SourceRecord(
                        id="regression-azure-definition", workspace_id=workspace.id, project_id=project.id,
                        connection_id=azure_connection.id, resource_id=azure_resource.id,
                        object_type="pipeline_definition", external_id="project-2:42",
                        title="Build definition", source_updated_at=now, ingested_at=now,
                        payload={"source": "azure_pipelines", "definition_id": "42"},
                    ),
                    SourceRecord(
                        id="regression-azure-build", workspace_id=workspace.id, project_id=project.id,
                        connection_id=azure_connection.id, resource_id=azure_resource.id,
                        object_type="pipeline_run", external_id="9201", title="Build",
                        source_updated_at=now, ingested_at=now,
                        payload={"source": "azure_pipelines", "status": "completed", "definition_id": "42"},
                    ),
                    SourceRecord(
                        id="regression-azure-test-run", workspace_id=workspace.id, project_id=project.id,
                        connection_id=azure_connection.id, resource_id=azure_resource.id,
                        object_type="test_result", external_id="9301", title="Test run",
                        source_updated_at=now, ingested_at=now,
                        payload={
                            "source": "azure_pipelines", "run_id": "9301", "state": "completed",
                            "automated": True, "summary_complete": True, "tests": 3, "passed": 2,
                            "build_id": "9201",
                        },
                    ),
                ]
                db.add_all(azure_rows)
                records.extend(azure_rows)
                db.flush()

                mixed_provider = _metric_value(db, project, "Regression Suites", records)
                self.assertEqual("83.3%", mixed_provider["metric"]["value"], mixed_provider)
                self.assertEqual(
                    "selected_testrail_and_azure_pipeline_regression_runs",
                    mixed_provider["provenance"]["source"],
                )
                self.assertIn("1 mapped Azure pipeline", mixed_provider["status_line"])
                workspace_mixed = _workspace_metric_value(db, workspace, "Regression Suites")
                self.assertEqual(mixed_provider["metric"], workspace_mixed["metric"])
                self.assertEqual(workspace.id, workspace_mixed["provenance"]["workspace_id"])

                resource.metadata_json = {"_engos_regression_suite_ids": ["701"]}
                db.flush()
                stale_mapping = _metric_value(db, project, "Regression Suites", records)
                self.assertEqual("N/A", stale_mapping["metric"]["value"])
                self.assertIn("changed after the latest run sync", stale_mapping["description"])

                resource.metadata_json = {"_engos_regression_suite_ids": ["701", "702"]}
                records[0].payload = {**records[0].payload, "inventory_complete": False}
                db.flush()
                partial_inventory = _metric_value(db, project, "Regression Suites", records)
                self.assertEqual("N/A", partial_inventory["metric"]["value"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_regression_suites_uses_exact_mapped_azure_pipeline_definitions(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        project_external_id = "58be0c5d-1252-4a62-86e7-a625db4e5082"
        now = datetime(2026, 10, 4, 3, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="azure-regression-user", subject="azure-regression-user", display_name="QA", role="Admin")
                workspace = Workspace(id="azure-regression-workspace", name="Regression", slug="azure-regression")
                project = Project(
                    id="azure-regression-project", workspace_id=workspace.id,
                    name="Regression", slug="azure-regression",
                )
                db.add_all([user, workspace, project])
                db.flush()
                connection = IntegrationConnection(
                    id="azure-regression-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="azure_pipelines", external_account_id="azure-account",
                    auth_type="pat", credential_ciphertext="encrypted", status="connected",
                )
                resource = IntegrationResource(
                    id="azure-regression-resource", connection_id=connection.id, resource_type="ado_project",
                    external_id=project_external_id, name="Azure project", selected=True,
                    metadata_json={
                        "_engos_regression_pipeline_definition_ids": ["42"],
                        "_engos_smoke_pipeline_definition_ids": ["42"],
                    },
                )
                sync = IntegrationSyncRun(
                    id="azure-regression-sync", connection_id=connection.id, status="completed",
                    started_at=now - timedelta(minutes=1), completed_at=now,
                )
                db.add_all([connection, resource, sync])
                db.flush()

                records = [SourceRecord(
                    id="azure-regression-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="azure_pipeline_sync", external_id=project_external_id,
                    title="Azure Pipelines regression inventory", source_updated_at=now, ingested_at=now,
                    payload={
                        "source": "azure_pipelines", "status": "completed",
                        "definition_ids": [f"{project_external_id}:42", f"{project_external_id}:77"],
                        "definition_inventory_complete": True, "definitions_seen": 2,
                        "regression_definition_ids": ["42"],
                        "regression_definition_mapping_complete": True,
                        "regression_build_definition_inventory_complete": True,
                        "build_ids": ["201", "202", "203"],
                        "build_inventory_complete": True, "build_window_complete": True,
                        "builds_seen": 3,
                        "test_run_ids": ["301", "302", "303"],
                        "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1, "test_runs_seen": 3,
                        "regression_test_run_inventory_complete": True,
                    },
                )]
                for definition_id in ("42", "77"):
                    records.append(SourceRecord(
                        id=f"azure-regression-definition-{definition_id}",
                        workspace_id=workspace.id, project_id=project.id, connection_id=connection.id,
                        resource_id=resource.id, object_type="pipeline_definition",
                        external_id=f"{project_external_id}:{definition_id}", title=f"Pipeline {definition_id}",
                        payload={"source": "azure_pipelines", "definition_id": definition_id},
                        source_updated_at=now, ingested_at=now,
                    ))
                for build_id, definition_id in (("201", "42"), ("202", "42"), ("203", "77")):
                    records.append(SourceRecord(
                        id=f"azure-regression-build-{build_id}", workspace_id=workspace.id,
                        project_id=project.id, connection_id=connection.id, resource_id=resource.id,
                        object_type="pipeline_run", external_id=build_id, title=f"Build {build_id}",
                        payload={
                            "source": "azure_pipelines",
                            "status": "inProgress" if build_id == "202" else "completed",
                            "result": "succeeded" if build_id != "202" else None,
                            "definition_id": definition_id,
                        },
                        source_updated_at=now, ingested_at=now,
                    ))
                for run_id, build_id, tests, passed, hours_ago in (
                    ("301", "201", 2, 2, 2),
                    ("302", "202", 4, 3, 1),
                    ("303", "203", 2, 0, 0),
                ):
                    completed_at = now - timedelta(hours=hours_ago)
                    records.append(SourceRecord(
                        id=f"azure-regression-test-run-{run_id}", workspace_id=workspace.id,
                        project_id=project.id, connection_id=connection.id, resource_id=resource.id,
                        object_type="test_result", external_id=run_id, title=f"Test run {run_id}",
                        payload={
                            "source": "azure_pipelines", "run_id": run_id,
                            "state": "completed", "automated": True, "summary_complete": True,
                            "tests": tests, "passed": passed, "build_id": build_id,
                        },
                        source_updated_at=completed_at, ingested_at=now,
                    ))
                db.add_all(records)
                db.flush()

                result = _metric_value(db, project, "Regression Suites", records)
                self.assertEqual("75%", result["metric"]["value"], result)
                self.assertEqual("selected_azure_pipeline_regression_runs", result["provenance"]["source"])
                self.assertIn("1 mapped regression pipeline", result["status_line"])
                self.assertEqual("1", next(
                    detail["value"] for detail in result["details"]
                    if detail["label"] == "Mapped pipeline definitions covered"
                ))

                smoke_result = _metric_value(db, project, "Smoke Test Pipeline", records)
                self.assertEqual("In progress", smoke_result["metric"]["value"], smoke_result)
                self.assertEqual(
                    "onboarding_mapped_azure_smoke_pipeline_runs",
                    smoke_result["provenance"]["source"],
                )
                self.assertIn("live test progress", smoke_result["description"].casefold())
                self.assertTrue(any(
                    detail["label"] == "Test progress" and detail["value"].startswith("N/A")
                    for detail in smoke_result["details"]
                ))
                self.assertTrue(any(
                    detail["label"] == "Warnings" and detail["value"].startswith("N/A")
                    for detail in smoke_result["details"]
                ))

                smoke_run = next(row for row in records if row.object_type == "pipeline_run" and row.external_id == "202")
                smoke_run.payload = {**smoke_run.payload, "status": "completed", "result": "canceled"}
                db.flush()
                cancelled_smoke = _metric_value(db, project, "Smoke Test Pipeline", records)
                self.assertEqual("Cancelled", cancelled_smoke["metric"]["value"])
                smoke_run.payload = {**smoke_run.payload, "status": "inProgress", "result": None}
                db.flush()

                resource.metadata_json = {"_engos_regression_pipeline_definition_ids": ["42"]}
                db.flush()
                unmapped_smoke = _metric_value(db, project, "Smoke Test Pipeline", records)
                self.assertEqual("N/A", unmapped_smoke["metric"]["value"])
                self.assertIn("exact smoke pipeline definition IDs", unmapped_smoke["description"])
                resource.metadata_json = {
                    "_engos_regression_pipeline_definition_ids": ["42"],
                    "_engos_smoke_pipeline_definition_ids": ["42"],
                }
                marker = records[0]
                original_marker_payload = marker.payload
                marker.payload = {**original_marker_payload, "definition_ids": [f"{project_external_id}:77"]}
                db.flush()
                stale_smoke_mapping = _metric_value(db, project, "Smoke Test Pipeline", records)
                self.assertEqual("N/A", stale_smoke_mapping["metric"]["value"])
                self.assertIn("missing from the latest complete Azure inventory", stale_smoke_mapping["description"])
                marker.payload = original_marker_payload
                db.flush()

                marker.payload = {**marker.payload, "regression_definition_ids": ["77"]}
                db.flush()
                stale_mapping = _metric_value(db, project, "Regression Suites", records)
                self.assertEqual("N/A", stale_mapping["metric"]["value"])
                self.assertIn("mapping changed after the latest sync", stale_mapping["description"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_uat_signoff_status_uses_persisted_signoff_calculation_in_project_and_workspace(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [User.__table__, Workspace.__table__, Project.__table__, UATSession.__table__, UATAssignment.__table__]
        Base.metadata.create_all(engine, tables=tables)
        try:
            with Session(engine) as db:
                user = User(
                    id="uat-status-user",
                    subject="uat-status-subject",
                    email=None,
                    display_name="UAT Status User",
                    role="Admin",
                )
                workspace = Workspace(id="uat-status-workspace", name="UAT Status Workspace", slug="uat-status-workspace")
                project = Project(
                    id="uat-status-project",
                    workspace_id=workspace.id,
                    name="UAT Status Project",
                    slug="uat-status-project",
                    configuration={},
                )
                db.add_all([user, workspace, project])
                db.flush()
                session = UATSession(
                    id="uat-status-session",
                    workspace_id=workspace.id,
                    project_id=project.id,
                    title="Release validation",
                    status="active",
                    created_by=user.id,
                )
                db.add(session)
                db.flush()
                db.add_all([
                    UATAssignment(
                        id="uat-status-approved",
                        session_id=session.id,
                        user_id=user.id,
                        assigned_by=user.id,
                        execution_status="passed",
                        signoff_decision="approved",
                        signed_off_at=datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc),
                    ),
                    UATAssignment(
                        id="uat-status-pending",
                        session_id=session.id,
                        user_id="uat-status-pending-user",
                        assigned_by=user.id,
                        execution_status="not_started",
                        signoff_decision=None,
                    ),
                ])
                pending_user = User(
                    id="uat-status-pending-user",
                    subject="uat-status-pending-subject",
                    email=None,
                    display_name="Pending UAT User",
                    role="Stakeholder",
                )
                db.add(pending_user)
                db.flush()

                project_canonical = _metric_value(db, project, "UAT Results & Sign-off", [], [])
                project_alias = _metric_value(db, project, "UAT Sign-off Status", [], [])
                workspace_canonical = _workspace_metric_value(db, workspace, "UAT Results & Sign-off")
                workspace_alias = _workspace_metric_value(db, workspace, "UAT Sign-off Status")

                for canonical, alias in ((project_canonical, project_alias), (workspace_canonical, workspace_alias)):
                    self.assertNotEqual("N/A", alias["metric"]["value"])
                    self.assertEqual(canonical["metric"], alias["metric"])
                    self.assertEqual(canonical["details"], alias["details"])
                    self.assertEqual(canonical["provenance"]["formula"], alias["provenance"]["formula"])
                self.assertIn({"label": "Pending", "value": "1"}, project_alias["details"])
                self.assertIn({"label": "Approved", "value": "1"}, project_alias["details"])

                project_incomplete_execution = _metric_value(db, project, "UAT Completion", [], [])
                self.assertEqual("N/A", project_incomplete_execution["metric"]["value"])
                self.assertIn("terminal execution", project_incomplete_execution["provenance"]["reason"].casefold())

                pending_assignment = db.get(UATAssignment, "uat-status-pending")
                self.assertIsNotNone(pending_assignment)
                pending_assignment.execution_status = "failed"
                db.flush()
                project_completion = _metric_value(db, project, "UAT Completion", [], [])
                workspace_completion = _workspace_metric_value(db, workspace, "UAT Completion")
                for result in (project_completion, workspace_completion):
                    self.assertEqual("50%", result["metric"]["value"])
                    self.assertEqual("UAT participant pass rate", result["metric"]["label"])
                    self.assertIn({"label": "Passed", "value": "1"}, result["details"])
                    self.assertIn({"label": "Failed", "value": "1"}, result["details"])
                self.assertEqual(project_completion["details"], workspace_completion["details"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_uat_signoff_counts_only_past_due_active_sessions_with_pending_decisions(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [User.__table__, Workspace.__table__, Project.__table__, UATSession.__table__, UATAssignment.__table__]
        Base.metadata.create_all(engine, tables=tables)
        today = datetime.now(timezone.utc).date()
        try:
            with Session(engine) as db:
                user = User(
                    id="uat-overdue-user",
                    subject="uat-overdue-subject",
                    email=None,
                    display_name="UAT Participant",
                    role="Stakeholder",
                )
                workspace = Workspace(id="uat-overdue-workspace", name="UAT Overdue Workspace", slug="uat-overdue-workspace")
                project = Project(
                    id="uat-overdue-project",
                    workspace_id=workspace.id,
                    name="UAT Overdue Project",
                    slug="uat-overdue-project",
                    configuration={},
                )
                db.add_all([user, workspace, project])
                db.flush()
                overdue_session = UATSession(
                    id="uat-overdue-past-due",
                    workspace_id=workspace.id,
                    project_id=project.id,
                    title="Past-due active session",
                    status="active",
                    due_on=today - timedelta(days=1),
                    created_by=user.id,
                )
                due_today_session = UATSession(
                    id="uat-overdue-due-today",
                    workspace_id=workspace.id,
                    project_id=project.id,
                    title="Due today session",
                    status="active",
                    due_on=today,
                    created_by=user.id,
                )
                future_session = UATSession(
                    id="uat-overdue-future",
                    workspace_id=workspace.id,
                    project_id=project.id,
                    title="Future session",
                    status="active",
                    due_on=today + timedelta(days=1),
                    created_by=user.id,
                )
                completed_session = UATSession(
                    id="uat-overdue-completed",
                    workspace_id=workspace.id,
                    project_id=project.id,
                    title="Completed session",
                    status="completed",
                    due_on=today - timedelta(days=3),
                    created_by=user.id,
                )
                db.add_all([overdue_session, due_today_session, future_session, completed_session])
                db.flush()
                db.add_all([
                    UATAssignment(
                        id="uat-overdue-assignment-past",
                        session_id=overdue_session.id,
                        user_id=user.id,
                        assigned_by=user.id,
                        execution_status="passed",
                    ),
                    UATAssignment(
                        id="uat-overdue-assignment-today",
                        session_id=due_today_session.id,
                        user_id=user.id,
                        assigned_by=user.id,
                        execution_status="passed",
                    ),
                    UATAssignment(
                        id="uat-overdue-assignment-future",
                        session_id=future_session.id,
                        user_id=user.id,
                        assigned_by=user.id,
                        execution_status="passed",
                    ),
                    UATAssignment(
                        id="uat-overdue-assignment-completed",
                        session_id=completed_session.id,
                        user_id=user.id,
                        assigned_by=user.id,
                        execution_status="passed",
                        signoff_decision="approved",
                        signed_off_at=datetime.now(timezone.utc),
                    ),
                ])
                db.flush()

                project_result = _metric_value(db, project, "UAT Sign-off", [], [])
                workspace_result = _workspace_metric_value(db, workspace, "UAT Sign-off")
                for result in (project_result, workspace_result):
                    self.assertEqual("1", result["metric"]["value"])
                    details = {item["label"]: item["value"] for item in result["details"]}
                    self.assertEqual("1", details["Overdue UAT sessions"])
                    self.assertEqual("3", details["Sessions with pending sign-off"])
                    self.assertEqual("2", details["Due today or later"])
                    self.assertNotIn("auto-approval", result["description"].casefold())
                self.assertEqual(project_result["metric"], workspace_result["metric"])
                self.assertEqual(project_result["details"], workspace_result["details"])

                overdue_session.due_on = today
                db.flush()
                measured_zero = _metric_value(db, project, "UAT Sign-off", [], [])
                self.assertEqual("0", measured_zero["metric"]["value"])

                overdue_session.due_on = None
                db.flush()
                missing_due_date = _metric_value(db, project, "UAT Sign-off", [], [])
                self.assertEqual("N/A", missing_due_date["metric"]["value"])
                self.assertIn("due date", missing_due_date["provenance"]["reason"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_story_cards_use_exact_mappings_current_inventory_and_workspace_rollup(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(
            subject="story-card-user", display_name="Story Card User", email="story@example.test", role="Admin",
        )
        now = datetime.now(timezone.utc)
        mapping = {
            "requirements": ["Backlog"],
            "development": ["In Progress"],
            "qa": ["Testing"],
            "release": ["Ready for Release"],
            "done": ["Done"],
            "not_started": [],
            "blocked": ["Blocked"],
            "handoff_ready": ["Ready for Handoff"],
        }
        metadata = {"_engos_story_type_aliases": ["Story", "User Story"], "_engos_workflow_phase_mapping": mapping}
        titles = ["Story Pipeline", "Stories in QA", "Active Blockers", "Handoff Queue"]
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="story-card-user", subject=principal.subject, email=principal.email, display_name=principal.display_name, role="Admin"),
                    Workspace(id="story-card-workspace", name="Story Card Workspace", slug="story-card-workspace"),
                ])
                db.flush()
                db.add(Project(id="story-card-project", workspace_id="story-card-workspace", name="Story Project", slug="story-card-project"))
                db.add(WorkspaceMembership(id="story-card-membership", workspace_id="story-card-workspace", user_id="story-card-user", role="Admin"))
                db.flush()
                db.add(IntegrationConnection(
                    id="story-card-connection", workspace_id="story-card-workspace", project_id="story-card-project",
                    created_by="story-card-user", provider="jira", external_account_id="jira-story-account",
                    auth_type="api_token", credential_ciphertext="encrypted-only", status="connected",
                ))
                db.flush()
                db.add(IntegrationResource(
                    id="story-card-resource", connection_id="story-card-connection", resource_type="board_project",
                    external_id="ENG", name="Story project", selected=True, metadata_json=metadata,
                ))
                db.add(IntegrationSyncRun(
                    id="story-card-sync", connection_id="story-card-connection", status="completed", records_saved=5,
                    started_at=now - timedelta(minutes=1),
                ))
                db.flush()
                rows = [
                    ("story-card-one", "ENG-1", "Story", "Testing"),
                    ("story-card-two", "ENG-2", "User Story", "In Progress"),
                    ("story-card-done", "ENG-3", "Story", "Done"),
                    ("story-card-bug", "ENG-4", "Bug", "Testing"),
                    ("story-card-blocked", "ENG-5", "Task", "Blocked"),
                    ("story-card-handoff-story", "ENG-6", "Story", "Ready for Handoff"),
                    ("story-card-handoff-bug", "ENG-7", "Bug", "Ready for Handoff"),
                ]
                for record_id, external_id, issue_type, status in rows:
                    db.add(SourceRecord(
                        id=record_id, workspace_id="story-card-workspace", project_id="story-card-project",
                        connection_id="story-card-connection", resource_id="story-card-resource", object_type="work_item",
                        external_id=external_id, title=external_id,
                        payload={"source": "jira", "issue_type": issue_type, "status": status, "labels": []}, source_updated_at=now,
                    ))
                db.add(SourceRecord(
                    id="story-card-inventory", workspace_id="story-card-workspace", project_id="story-card-project",
                    connection_id="story-card-connection", resource_id="story-card-resource", object_type="work_item_sync",
                    external_id="ENG", title="Jira work-item inventory",
                    payload={
                        "source": "jira", "status": "completed", "work_item_inventory_complete": True,
                        "work_item_ids": ["ENG-1", "ENG-2", "ENG-3", "ENG-4", "ENG-5", "ENG-6", "ENG-7"],
                        "jira_blocker_labels_complete": True,
                        "story_classification_fingerprint": story_classification_fingerprint(metadata),
                    }, source_updated_at=now,
                ))
                db.flush()

                project_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", workspace_id=None, view="quality", role="Admin", card_titles=titles),
                    principal,
                    db,
                )
                by_title = {card["title"]: card for card in project_response["cards"]}
                self.assertEqual("3", by_title["Story Pipeline"]["metric"]["value"])
                self.assertEqual("active stories", by_title["Story Pipeline"]["metric"]["label"])
                self.assertEqual("1", by_title["Stories in QA"]["metric"]["value"])
                qa_stories = by_title["Stories in QA"]["qa_stories"]
                self.assertEqual(1, qa_stories["total"])
                self.assertFalse(qa_stories["truncated"])
                self.assertEqual(["ENG-1"], [item["id"] for item in qa_stories["items"]])
                self.assertEqual("Testing", qa_stories["items"][0]["status"])
                self.assertEqual("Story project", qa_stories["items"][0]["source_project"])
                self.assertEqual("Story Project", qa_stories["items"][0]["project"])
                many_stories = [(
                    SimpleNamespace(id=f"row-{index}", project_id="story-card-project", resource_id="story-card-resource",
                                    external_id=f"ENG-{index:03}", title=f"Story {index}",
                                    payload={"source": "jira", "status": "Testing", "secret": "must-not-leak"}), "qa"
                ) for index in range(51)]
                with patch("app.project_card_metrics._current_story_inventory", return_value=(many_stories, None, 1)):
                    bounded = _metric_value(db, db.get(Project, "story-card-project"), "Stories in QA", [])
                self.assertEqual("51", bounded["metric"]["value"])
                self.assertEqual(51, bounded["qa_stories"]["total"])
                self.assertEqual(50, len(bounded["qa_stories"]["items"]))
                self.assertTrue(bounded["qa_stories"]["truncated"])
                self.assertNotIn("must-not-leak", str(bounded["qa_stories"]))
                self.assertEqual("1", by_title["Active Blockers"]["metric"]["value"])
                self.assertEqual("2", by_title["Handoff Queue"]["metric"]["value"])
                self.assertEqual("work items ready for handoff", by_title["Handoff Queue"]["metric"]["label"])
                self.assertIn("does not prove test execution", by_title["Handoff Queue"]["description"].casefold())
                self.assertEqual("selected_current_jira_ado_handoff_work_item_inventory", by_title["Handoff Queue"]["provenance"]["source"])
                pipeline_details = {item["label"]: item["value"] for item in by_title["Story Pipeline"]["details"]}
                self.assertEqual("1", pipeline_details["Development"])
                self.assertEqual("1", pipeline_details["QA"])
                self.assertEqual("1", pipeline_details["Ready for handoff"])
                self.assertEqual("1", pipeline_details["Complete"])
                self.assertEqual("4", pipeline_details["Stories classified"])
                self.assertEqual("selected_current_jira_ado_story_inventory", by_title["Story Pipeline"]["provenance"]["source"])

                workspace_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="story-card-workspace", view="quality", role="Admin", card_titles=titles),
                    principal,
                    db,
                )
                self.assertEqual(["3", "1", "1", "2"], [card["metric"]["value"] for card in workspace_response["cards"]])
                self.assertEqual(qa_stories, workspace_response["cards"][1]["qa_stories"])

                story_sync = db.get(IntegrationSyncRun, "story-card-sync")
                for state in ("queued", "running"):
                    story_sync.status = state
                    db.flush()
                    pending = get_live_card_metrics(
                        LiveCardMetricsInput(project_id="story-card-project", view="quality", role="Admin", card_titles=titles),
                        principal, db,
                    )
                    self.assertEqual(10, pending["retry_after_seconds"])
                    for card in pending["cards"]:
                        self.assertEqual("N/A", card["metric"]["value"])
                        self.assertIn("import is in progress; wait", card["description"])
                    pending_workspace = get_live_card_metrics(
                        LiveCardMetricsInput(project_id=None, workspace_id="story-card-workspace", view="quality", role="Admin", card_titles=titles),
                        principal, db,
                    )
                    self.assertEqual(10, pending_workspace["retry_after_seconds"])
                    self.assertTrue(all("import is in progress; wait" in card["description"] for card in pending_workspace["cards"]))
                story_sync.status = "failed"; db.flush()
                failed = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", view="quality", role="Admin", card_titles=titles),
                    principal, db,
                )
                self.assertIsNone(failed["retry_after_seconds"])
                self.assertTrue(all("did not complete" in card["description"] for card in failed["cards"]))
                story_sync.status = "completed"; db.flush()

                resource = db.get(IntegrationResource, "story-card-resource")
                resource.metadata_json = {
                    **metadata,
                    "_engos_workflow_phase_mapping": {**mapping, "handoff_ready": ["Ready for Handoff 2"]},
                }
                db.flush()
                stale_mapping = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", workspace_id=None, view="quality", role="Admin", card_titles=["Handoff Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("N/A", stale_mapping["metric"]["value"])
                self.assertIn("changed after the last sync", stale_mapping["provenance"]["reason"].casefold())

                resource.metadata_json = metadata
                db.flush()

                handoff_story = db.get(SourceRecord, "story-card-handoff-story")
                handoff_story.payload = {**handoff_story.payload, "status": "In Progress"}
                handoff_bug = db.get(SourceRecord, "story-card-handoff-bug")
                handoff_bug.payload = {**handoff_bug.payload, "status": "In Progress"}
                db.flush()
                measured_zero = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", workspace_id=None, view="quality", role="Admin", card_titles=["Handoff Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("0", measured_zero["metric"]["value"])

                handoff_bug.payload = {**handoff_bug.payload, "status": "Unmapped status"}
                db.flush()
                unknown_status = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", workspace_id=None, view="quality", role="Admin", card_titles=["Handoff Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("N/A", unknown_status["metric"]["value"])
                self.assertIn("not mapped", unknown_status["provenance"]["reason"].casefold())
                handoff_bug.payload = {**handoff_bug.payload, "status": "In Progress"}
                db.flush()

                blocked_item = db.get(SourceRecord, "story-card-blocked")
                blocked_item.payload = {**blocked_item.payload, "status": "Testing"}
                db.flush()
                measured_zero = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", workspace_id=None, view="development", role="Admin", card_titles=["Active Blockers"]),
                    principal,
                    db,
                )
                self.assertEqual("0", measured_zero["cards"][0]["metric"]["value"])
                blocked_item.payload = {**blocked_item.payload, "status": "Blocked"}

                story = db.get(SourceRecord, "story-card-one")
                story.payload = {**story.payload, "status": "Unmapped Provider State"}
                db.flush()
                unknown_state = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", workspace_id=None, view="quality", role="Admin", card_titles=titles),
                    principal,
                    db,
                )
                self.assertTrue(all(card["metric"]["value"] == "N/A" for card in unknown_state["cards"]))
                self.assertIn("not mapped", unknown_state["cards"][0]["description"])

                story.payload = {**story.payload, "status": "Testing"}
                resource = db.get(IntegrationResource, "story-card-resource")
                resource.metadata_json = {
                    **metadata,
                    "_engos_workflow_phase_mapping": {**mapping, "requirements": ["Backlog", "Refinement"]},
                }
                db.flush()
                stale_mapping = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="story-card-project", workspace_id=None, view="quality", role="Admin", card_titles=titles),
                    principal,
                    db,
                )
                self.assertTrue(all(card["metric"]["value"] == "N/A" for card in stale_mapping["cards"]))
                self.assertIn("changed after the last sync", stale_mapping["cards"][0]["description"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_active_blockers_use_azure_blocked_tags_with_complete_current_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
                  IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
                  SourceRecord.__table__, EvidenceArtifact.__table__]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        principal = Principal(subject="blocker-user", display_name="Blocker User", role="Admin")
        mapping = {"development": ["Active"], "not_started": ["New"], "done": ["Closed"], "blocked": []}
        metadata = {"_engos_workflow_phase_mapping": mapping}
        try:
            with Session(engine) as db:
                db.add_all([User(id="blocker-user", subject="blocker-user", display_name="Blocker User", role="Admin"),
                            Workspace(id="blocker-workspace", name="Blocker workspace", slug="blocker-workspace")])
                db.flush()
                db.add_all([Project(id="blocker-project", workspace_id="blocker-workspace", name="Blocker project", slug="blocker-project"),
                            WorkspaceMembership(workspace_id="blocker-workspace", user_id="blocker-user", role="Admin")])
                db.flush()
                db.add(IntegrationConnection(id="blocker-connection", workspace_id="blocker-workspace", project_id="blocker-project",
                    created_by="blocker-user", provider="azure_devops", external_account_id="ado", auth_type="oauth",
                    credential_ciphertext="encrypted", status="connected"))
                db.flush()
                db.add_all([IntegrationResource(id="blocker-resource", connection_id="blocker-connection", resource_type="ado_project",
                    external_id="ado-project", name="Azure project", selected=True, metadata_json=metadata),
                    IntegrationSyncRun(id="blocker-sync", connection_id="blocker-connection", status="completed",
                    started_at=now - timedelta(minutes=1), completed_at=now)])
                db.flush()
                for item_id, state, tags in [("4", "Active", "Needs review; Blocked"), ("5", "Closed", "Blocked"), ("6", "New", None)]:
                    db.add(SourceRecord(id=f"blocker-item-{item_id}", workspace_id="blocker-workspace", project_id="blocker-project",
                        connection_id="blocker-connection", resource_id="blocker-resource", object_type="work_item", external_id=item_id,
                        title=f"Story {item_id}", payload={"source": "azure_devops", "status": state, "tags": tags}, source_updated_at=now))
                marker = SourceRecord(id="blocker-inventory", workspace_id="blocker-workspace", project_id="blocker-project",
                    connection_id="blocker-connection", resource_id="blocker-resource", object_type="work_item_sync", external_id="ado-project",
                    title="Azure work items", payload={"source": "azure_devops", "status": "completed", "work_item_inventory_complete": True,
                    "work_item_ids": ["4", "5", "6"], "story_classification_fingerprint": story_classification_fingerprint(metadata)}, source_updated_at=now)
                db.add(marker)
                db.flush()
                def card(project_id="blocker-project", workspace_id=None):
                    return get_live_card_metrics(LiveCardMetricsInput(project_id=project_id, workspace_id=workspace_id,
                        view="insights", role="Admin", card_titles=["Active Blockers"]), principal, db)["cards"][0]
                self.assertEqual("1", card()["metric"]["value"])
                self.assertIn("exact Azure DevOps Blocked tag", card()["description"])
                self.assertEqual("1", card(None, "blocker-workspace")["metric"]["value"])
                self.assertIn("Story 4", str(card()["details"]))
                active = db.get(SourceRecord, "blocker-item-4")
                active.payload = {**active.payload, "tags": "Unblocked; Blocked later"}; db.flush()
                self.assertEqual("0", card()["metric"]["value"])
                active.payload = {**active.payload, "tags": None}; db.flush()
                self.assertEqual("0", card()["metric"]["value"])
                active.payload = {**active.payload, "tags": ["Blocked"]}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                active.payload = {key: value for key, value in active.payload.items() if key != "tags"}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                active.payload = {**active.payload, "tags": "Blocked", "status": "Unmapped"}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                active.payload = {**active.payload, "status": "Active"}
                jira_metadata = {"_engos_workflow_phase_mapping": {"development": ["In Progress"], "blocked": [], "done": ["Done"]}}
                db.add(IntegrationConnection(id="blocker-jira", workspace_id="blocker-workspace", project_id="blocker-project",
                    created_by="blocker-user", provider="jira", external_account_id="jira", auth_type="oauth",
                    credential_ciphertext="encrypted", status="connected"))
                db.flush()
                db.add_all([IntegrationResource(id="blocker-jira-resource", connection_id="blocker-jira", resource_type="board_project",
                    external_id="JIRA", name="Jira project", selected=True, metadata_json=jira_metadata),
                    IntegrationSyncRun(id="blocker-jira-sync", connection_id="blocker-jira", status="completed",
                    started_at=now - timedelta(minutes=1), completed_at=now)])
                db.flush()
                db.add_all([SourceRecord(id="blocker-jira-item", workspace_id="blocker-workspace", project_id="blocker-project",
                    connection_id="blocker-jira", resource_id="blocker-jira-resource", object_type="work_item", external_id="JIRA-1",
                    title="JIRA-1 · Jira blocked story", payload={"source": "jira", "status": "In Progress", "labels": ["blocked"]}, source_updated_at=now),
                    SourceRecord(id="blocker-jira-marker", workspace_id="blocker-workspace", project_id="blocker-project",
                    connection_id="blocker-jira", resource_id="blocker-jira-resource", object_type="work_item_sync", external_id="JIRA",
                    title="Jira work items", payload={"source": "jira", "status": "completed", "work_item_inventory_complete": True,
                    "work_item_ids": ["JIRA-1"], "jira_blocker_labels_complete": True,
                    "story_classification_fingerprint": story_classification_fingerprint(jira_metadata)}, source_updated_at=now)])
                db.flush()
                self.assertEqual("2", card()["metric"]["value"])
                self.assertIn("Jira blocked story", str(card()["details"]))
                self.assertNotIn("JIRA-1 · JIRA-1", str(card()["details"]))
                jira_item = db.get(SourceRecord, "blocker-jira-item")
                jira_item.payload = {**jira_item.payload, "labels": ["unblocked", "blocked-later"]}; db.flush()
                self.assertEqual("1", card()["metric"]["value"])
                jira_item.payload = {**jira_item.payload, "labels": ["Blocked", "other"]}; db.flush()
                self.assertEqual("2", card()["metric"]["value"])
                jira_item.payload = {**jira_item.payload, "labels": None}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                jira_item.payload = {**jira_item.payload, "labels": ["Blocked"]}
                jira_marker = db.get(SourceRecord, "blocker-jira-marker")
                jira_marker.payload = {**jira_marker.payload, "jira_blocker_labels_complete": False}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                jira_marker.payload = {key: value for key, value in jira_marker.payload.items() if key != "jira_blocker_labels_complete"}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                jira_marker.payload = {**jira_marker.payload, "jira_blocker_labels_complete": True}
                jira_resource = db.get(IntegrationResource, "blocker-jira-resource")
                status_metadata = {"_engos_workflow_phase_mapping": {"development": ["In Progress"], "blocked": ["Blocked"], "done": ["Done"]}}
                jira_resource.metadata_json = status_metadata
                jira_marker.payload = {**jira_marker.payload, "story_classification_fingerprint": story_classification_fingerprint(status_metadata)}
                jira_item.payload = {**jira_item.payload, "status": "Blocked"}; db.flush()
                self.assertEqual("2", card()["metric"]["value"])
                jira_resource.metadata_json = jira_metadata
                jira_marker.payload = {**jira_marker.payload, "story_classification_fingerprint": story_classification_fingerprint(jira_metadata)}
                jira_item.payload = {**jira_item.payload, "status": "In Progress"}
                jira_resource.metadata_json = {"_engos_workflow_phase_mapping": {"blocked": [], "done": ["Done"]}}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                jira_resource.metadata_json = jira_metadata
                marker.payload = {**marker.payload, "work_item_inventory_complete": False}; db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                marker.payload = {**marker.payload, "work_item_inventory_complete": True}
                resource = db.get(IntegrationResource, "blocker-resource")
                resource.metadata_json = {"_engos_workflow_phase_mapping": {**mapping, "development": ["Active", "Doing"]}}
                db.flush()
                self.assertEqual("N/A", card()["metric"]["value"])
                self.assertIn("changed after the last sync", card()["description"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_missing_project_data_returns_api_owned_na_without_examples(self) -> None:
        titles = ["Environment Health", "Test Automation Health", "Quality Trends", "AI Suggestions", "Release Checklist", "Operating Modes", "Change Management", "Enhancement Queue", "Handoff Queue"]
        cards = live_card_metrics(None, None, titles)

        self.assertEqual([card["title"] for card in cards], titles)
        for card in cards:
            with self.subTest(title=card["title"]):
                self.assertEqual(card["metric"]["value"], "N/A")
                self.assertEqual(card["source"], "project_live_data")
                self.assertIn("reason", card["provenance"])
                self.assertNotIn("example", str(card).casefold())
                if card["title"] in {"Change Management", "Enhancement Queue", "Handoff Queue"}:
                    self.assertEqual("mapped", card["provenance"]["mapping_status"])

    def test_operating_modes_remain_unavailable_without_persisted_project_configuration(self) -> None:
        card = _metric_value(None, SimpleNamespace(id="modes-project", configuration={}), "Operating Modes", [])

        self.assertEqual("N/A", card["metric"]["value"])
        self.assertEqual("project_live_data", card["source"])
        self.assertIn("persisted project ingestion-mode configuration", card["description"])

    def test_operating_modes_report_the_validated_project_configuration(self) -> None:
        project = SimpleNamespace(
            id="modes-project",
            workspace_id="modes-workspace",
            configuration={"ingestion_mode": "hybrid"},
        )
        card = _metric_value(None, project, "Operating Modes", [])

        self.assertEqual("hybrid", card["metric"]["value"])
        self.assertEqual("project_configuration", card["provenance"]["source"])
        self.assertIn("does not assert that ingestion has run", card["provenance"]["formula"])

    def test_system_status_card_probes_database_and_fails_closed(self) -> None:
        project = SimpleNamespace(id="health-project")
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        synced_at = datetime(2026, 11, 30, 3, 20, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="health-user", subject="health-user", display_name="Health User", role="Admin")
                db.add_all([user, Workspace(id="health-project", name="Health", slug="health"),
                            Project(id="health-project", workspace_id="health-project", name="Health", slug="health")])
                db.flush()
                db.add_all([
                    IntegrationConnection(
                        id="health-github", workspace_id="health-project", project_id="health-project", created_by=user.id,
                        provider="github", external_account_id="1", external_account_name="engos",
                        auth_type="github_app", credential_ciphertext="encrypted", settings={}, status="connected"),
                    IntegrationConnection(
                        id="health-prometheus", workspace_id="health-project", project_id="health-project", created_by=user.id,
                        provider="prometheus", external_account_id="2", external_account_name="prometheus",
                        auth_type="none", credential_ciphertext="encrypted", settings={}, status="connected"),
                ])
                db.flush()
                db.add_all([
                    IntegrationSyncRun(id="health-sync-ok", connection_id="health-github", status="completed",
                                       started_at=synced_at, completed_at=synced_at),
                    IntegrationSyncRun(id="health-sync-failed", connection_id="health-prometheus", status="failed",
                                       started_at=synced_at - timedelta(minutes=5), completed_at=synced_at - timedelta(minutes=5)),
                    LLMUsageEvent(workspace_id="health-project", project_id="health-project", purpose="ri_chat", model="m",
                                  created_at=datetime.now(timezone.utc) - timedelta(days=1)),
                    LLMUsageEvent(workspace_id="health-project", project_id="health-project", purpose="ri_chat", model="m",
                                  created_at=datetime.now(timezone.utc) - timedelta(days=40)),
                ])
                db.commit()
                for scope in ("project", "workspace"):
                    for redis_ready in (True, False):
                        with self.subTest(scope=scope, redis_ready=redis_ready), patch("app.project_card_metrics._redis_service_ready", return_value=redis_ready):
                            result = (_metric_value(db, project, "System Status", []) if scope == "project"
                                      else _workspace_metric_value(db, project, "System Status"))
                        self.assertEqual("Healthy" if redis_ready else "Degraded", result["metric"]["value"])
                        self.assertIn("Redis", result["metric"]["label"])
                        self.assertEqual("request_service_health_probe", result["provenance"]["source"])
                        self.assertIn("Redis PING", result["provenance"]["formula"])
                        self.assertEqual({
                            "API health": "Reachable", "Database health": "SELECT 1 passed",
                            "Redis queue/cache": "PING passed" if redis_ready else "Unavailable",
                            "Integration sync": "1/2 latest syncs completed · last 2026-11-30T03:20+00:00",
                            "Usage telemetry": "1 model responses recorded in 30 days",
                        }, {row["label"]: row["value"] for row in result["details"]})
        finally:
            engine.dispose()

        unavailable_db = Mock()
        unavailable_db.scalar.side_effect = SQLAlchemyError("private database connection details")
        for scope in ("project", "workspace"):
            with self.subTest(scope=scope), patch("app.project_card_metrics._redis_service_ready") as redis_probe:
                unavailable = (_metric_value(unavailable_db, project, "System Status", []) if scope == "project"
                               else _workspace_metric_value(unavailable_db, project, "System Status"))
            redis_probe.assert_not_called()
            self.assertEqual("N/A", unavailable["metric"]["value"])
            self.assertNotIn("private database connection details", str(unavailable))
            self.assertFalse(any(row["value"] in ("Reachable", "SELECT 1 passed", "PING passed") for row in unavailable.get("details", [])))

    def test_redis_service_probe_uses_bounded_ping_and_closes_client(self) -> None:
        client = Mock()
        client.ping.return_value = True
        with patch("app.project_card_metrics.redis.Redis.from_url", return_value=client) as from_url:
            self.assertTrue(_redis_service_ready())
        from_url.assert_called_once()
        self.assertLessEqual(from_url.call_args.kwargs["socket_connect_timeout"], 1)
        self.assertLessEqual(from_url.call_args.kwargs["socket_timeout"], 1)
        client.ping.assert_called_once_with()
        client.close.assert_called_once_with()

        unavailable_client = Mock()
        unavailable_client.ping.side_effect = redis.exceptions.ConnectionError("private redis details")
        with patch("app.project_card_metrics.redis.Redis.from_url", return_value=unavailable_client):
            self.assertFalse(_redis_service_ready())
        unavailable_client.close.assert_called_once_with()

    def test_completeness_cards_use_versioned_persisted_ri_readiness_rubric(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__, AcceptanceCriterion.__table__,
            Conflict.__table__, EvidenceArtifact.__table__, IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="readiness-user", display_name="Readiness User", role="Admin")
        card_titles = ["Completeness", "Completeness Score", "Requirements Readiness"]
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="readiness-user", subject=principal.subject, display_name=principal.display_name, role="Admin"),
                    Workspace(id="readiness-workspace", name="Readiness Workspace", slug="readiness-workspace"),
                    Workspace(id="readiness-no-analysis-workspace", name="No Analysis Workspace", slug="readiness-no-analysis"),
                ])
                db.flush()
                db.add_all([
                    Project(id="readiness-project", workspace_id="readiness-workspace", name="Readiness Project", slug="readiness-project"),
                    Project(id="readiness-no-analysis-project", workspace_id="readiness-no-analysis-workspace", name="No Analysis Project", slug="readiness-no-analysis-project"),
                    WorkspaceMembership(id="readiness-membership", workspace_id="readiness-workspace", user_id="readiness-user", role="Admin"),
                    WorkspaceMembership(id="readiness-no-analysis-membership", workspace_id="readiness-no-analysis-workspace", user_id="readiness-user", role="Admin"),
                ])
                db.flush()
                db.add_all([
                    Requirement(id="ready-req", workspace_id="readiness-workspace", project_id="readiness-project", title="Validated requirement", description="The service shall return a consistent result for authorized requests.", created_by="readiness-user"),
                    Requirement(id="missing-ac-req", workspace_id="readiness-workspace", project_id="readiness-project", title="Requirement missing criteria", description="This requirement has a narrative and completed analysis but no acceptance criterion.", created_by="readiness-user"),
                    Requirement(id="unanalyzed-req", workspace_id="readiness-workspace", project_id="readiness-project", title="Requirement awaiting analysis", description="This requirement has not completed RI analysis.", created_by="readiness-user"),
                    Requirement(id="no-analysis-req", workspace_id="readiness-no-analysis-workspace", project_id="readiness-no-analysis-project", title="Not analyzed", description="No completed RI run exists in this workspace.", created_by="readiness-user"),
                ])
                db.flush()
                db.add_all([
                    RISession(id="ready-session", workspace_id="readiness-workspace", project_id="readiness-project", requirement_id="ready-req", created_by="readiness-user", title="Ready session", status="active"),
                    RISession(id="missing-ac-session", workspace_id="readiness-workspace", project_id="readiness-project", requirement_id="missing-ac-req", created_by="readiness-user", title="Needs AC session", status="active"),
                ])
                db.flush()
                db.add_all([
                    AnalysisRun(id="ready-analysis", session_id="ready-session", requirement_id="ready-req", status="completed", result={}),
                    AnalysisRun(id="missing-ac-analysis", session_id="missing-ac-session", requirement_id="missing-ac-req", status="completed", result={}),
                    AcceptanceCriterion(id="ready-ac", requirement_id="ready-req", analysis_run_id="ready-analysis", text="Given authorization, when a request is made, then a response is returned.", status="draft"),
                ])
                db.flush()

                project_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="readiness-project", workspace_id=None, view="intelligence", role="Admin", card_titles=card_titles),
                    principal,
                    db,
                )
                workspace_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="readiness-workspace", view="intelligence", role="Admin", card_titles=card_titles),
                    principal,
                    db,
                )
                for response in (project_response, workspace_response):
                    self.assertTrue(all(card["metric"]["value"] == "33%" for card in response["cards"]))
                    for card in response["cards"]:
                        self.assertEqual("ri_readiness_rubric_v1", card["provenance"]["source"])
                        self.assertIn("RI Readiness v1", card["provenance"]["formula"])
                    self.assertIn({"label": "Ready requirements", "value": "1 / 3"}, response["cards"][0]["details"])

                no_analysis = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="readiness-no-analysis-workspace", view="intelligence", role="Admin", card_titles=["Completeness"]),
                    principal,
                    db,
                )
                self.assertEqual("N/A", no_analysis["cards"][0]["metric"]["value"])
                self.assertIn("no completed ri analysis", no_analysis["cards"][0]["provenance"]["reason"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_enhancement_queue_lists_persisted_readiness_gaps_in_project_and_workspace(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__, AcceptanceCriterion.__table__, Conflict.__table__,
            EvidenceArtifact.__table__, IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="enhancement-user", display_name="Enhancement User", role="Admin")
        try:
            with Session(engine) as db:
                workspace = Workspace(id="enhancement-workspace", name="Enhancement Workspace", slug="enhancement-workspace")
                project = Project(id="enhancement-project", workspace_id=workspace.id, name="Enhancement Project", slug="enhancement-project")
                user = User(id="enhancement-user", subject=principal.subject, display_name=principal.display_name, role="Admin")
                db.add_all([workspace, project, user])
                db.flush()
                db.add(WorkspaceMembership(id="enhancement-membership", workspace_id=workspace.id, user_id=user.id, role="Admin"))
                db.add_all([
                    Requirement(id="enhancement-ready", workspace_id=workspace.id, project_id=project.id, title="Ready item", description="A complete requirement.", created_by=user.id),
                    Requirement(id="enhancement-no-ac", workspace_id=workspace.id, project_id=project.id, title="Needs criteria", description="", created_by=user.id),
                    Requirement(id="enhancement-no-analysis", workspace_id=workspace.id, project_id=project.id, title="Needs RI analysis", description="A requirement without analysis or criteria.", created_by=user.id),
                    Requirement(id="enhancement-conflict", workspace_id=workspace.id, project_id=project.id, title="Has conflict", description="A requirement with unresolved evidence.", created_by=user.id),
                ])
                db.flush()
                session_by_requirement = {
                    requirement_id: RISession(
                        id=f"session-{requirement_id}", workspace_id=workspace.id, project_id=project.id,
                        requirement_id=requirement_id, created_by=user.id, title="RI review", status="active",
                    )
                    for requirement_id in ("enhancement-ready", "enhancement-no-ac", "enhancement-no-analysis", "enhancement-conflict")
                }
                db.add_all(session_by_requirement.values())
                db.flush()
                db.add_all([
                    AnalysisRun(id="enhancement-ready-run", session_id=session_by_requirement["enhancement-ready"].id, requirement_id="enhancement-ready", status="completed", result={}),
                    AnalysisRun(id="enhancement-no-ac-run", session_id=session_by_requirement["enhancement-no-ac"].id, requirement_id="enhancement-no-ac", status="completed", result={}),
                    AnalysisRun(id="enhancement-conflict-run", session_id=session_by_requirement["enhancement-conflict"].id, requirement_id="enhancement-conflict", status="completed", result={}),
                ])
                db.add_all([
                    AcceptanceCriterion(id="enhancement-ready-ac", requirement_id="enhancement-ready", analysis_run_id="enhancement-ready-run", text="Given a valid request, return a response.", status="draft"),
                    AcceptanceCriterion(id="enhancement-conflict-ac", requirement_id="enhancement-conflict", analysis_run_id="enhancement-conflict-run", text="Given a valid request, return a response.", status="draft"),
                    Conflict(id="enhancement-open-conflict", requirement_id="enhancement-conflict", analysis_run_id="enhancement-conflict-run", summary="Unresolved requirement conflict", severity="medium", recommendation="Resolve the conflict", status="open"),
                ])
                db.flush()

                project_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=project.id, workspace_id=None, view="quality", role="Admin", card_titles=["Enhancement Queue"]),
                    principal,
                    db,
                )["cards"][0]
                workspace_card = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id=workspace.id, view="quality", role="Admin", card_titles=["Enhancement Queue"]),
                    principal,
                    db,
                )["cards"][0]
                for card in (project_card, workspace_card):
                    self.assertEqual("3", card["metric"]["value"])
                    self.assertEqual("requirements needing refinement", card["metric"]["label"])
                    details = {item["label"]: item["value"] for item in card["details"]}
                    self.assertEqual("4", details["Requirements in scope"])
                    self.assertEqual("1", details["Missing title or narrative"])
                    self.assertEqual("2", details["No non-empty acceptance criteria"])
                    self.assertEqual("1", details["No completed RI analysis"])
                    self.assertEqual("1", details["With open conflicts"])
                    self.assertIn("not a defect count", card["description"])
                item_values = " ".join(item["value"] for item in project_card["details"])
                self.assertIn("No non-empty acceptance criteria", item_values)
                self.assertIn("RI analysis not completed", item_values)
                self.assertIn("Open RI conflict", item_values)

                db.get(Requirement, "enhancement-no-ac").description = "Narrative now exists."
                db.add(AcceptanceCriterion(id="enhancement-no-ac-added", requirement_id="enhancement-no-ac", text="Given the rule, then it is measured.", status="draft"))
                db.add(AnalysisRun(
                    id="enhancement-no-analysis-run", session_id=session_by_requirement["enhancement-no-analysis"].id,
                    requirement_id="enhancement-no-analysis", status="completed", result={},
                ))
                db.add(AcceptanceCriterion(id="enhancement-no-analysis-ac", requirement_id="enhancement-no-analysis", text="Given analysis, then the criterion exists.", status="draft"))
                db.get(Conflict, "enhancement-open-conflict").status = "resolved"
                db.flush()
                measured_zero = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=project.id, workspace_id=None, view="quality", role="Admin", card_titles=["Enhancement Queue"]),
                    principal,
                    db,
                )["cards"][0]
                self.assertEqual("0", measured_zero["metric"]["value"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_uploaded_evidence_populates_only_supported_cards(self) -> None:
        project = SimpleNamespace(id="project-1")
        artifacts = [
            SimpleNamespace(kind="coverage_report", artifact_format="lcov", file_name="coverage.info", created_at=datetime.now(timezone.utc), summary_json={"covered_lines": 75, "total_lines": 100, "branch_coverage_percent": 60.0}),
            SimpleNamespace(kind="test_result", artifact_format="junit", file_name="run.xml", created_at=datetime.now(timezone.utc), summary_json={"tests": 8, "passed": 7, "failures": 1, "errors": 0}),
            SimpleNamespace(kind="security_scan", artifact_format="sarif", file_name="scan.sarif", created_at=datetime.now(timezone.utc), summary_json={"findings_total": 3, "suppressed_findings": 1, "by_severity": {"critical": 1, "high": 1, "medium": 1, "low": 0}}),
            SimpleNamespace(kind="sbom_component", artifact_format="cyclonedx", file_name="bom.json", created_at=datetime.now(timezone.utc), summary_json={"component_count": 12, "license_count": 6, "component_types": {"library": 8}, "vulnerability_count": 1}),
        ]

        expected = {
            "Test Coverage": ("75.0%", "latest_ingested_lcov_coverage"),
            "Recent Executions": ("1", "ingested_junit_reports"),
            "Security Findings": ("3", "latest_ingested_sarif_report"),
            "Policy Findings": ("3", "latest_ingested_sarif_report"),
            "Security Scan Results": ("3", "latest_ingested_sarif_report"),
            "Static Analysis": ("3", "latest_uploaded_sarif_analysis_report"),
            "SAST Results": ("3", "latest_uploaded_sarif_analysis_report"),
            "Automated Scanning": ("1", "ingested_sarif_reports"),
            "SBOM Management": ("12", "latest_ingested_cyclonedx_sbom"),
        }
        for title, (value, source) in expected.items():
            with self.subTest(title=title):
                result = _metric_value(None, project, title, [], artifacts)
                self.assertEqual(value, result["metric"]["value"])
                self.assertEqual(source, result["provenance"]["source"])
                self.assertTrue(result["details"])

        coverage = _metric_value(None, project, "Test Coverage", [], artifacts)
        self.assertIn({"label": "Covered / total lines", "value": "75 / 100"}, coverage["details"])
        security = _metric_value(None, project, "Security Findings", [], artifacts)
        security_scan_results = _metric_value(None, project, "Security Scan Results", [], artifacts)
        self.assertEqual(security["metric"], security_scan_results["metric"])
        self.assertEqual(security["details"], security_scan_results["details"])
        self.assertIn({"label": "Critical findings", "value": "1"}, security["details"])
        junit = _metric_value(None, project, "Recent Executions", [], artifacts)
        self.assertIn({"label": "Failures / errors", "value": "1 / 0"}, junit["details"])
        trend = _metric_value(None, project, "Quality Trends", [], artifacts)
        self.assertEqual("87.5%", trend["metric"]["value"])
        self.assertEqual("uploaded_junit_reports", trend["provenance"]["source"])
        self.assertIn({"label": "Change vs prior upload", "value": "N/A · a second report is required"}, trend["details"])
        sbom = _metric_value(None, project, "SBOM Management", [], artifacts)
        self.assertIn({"label": "Library components", "value": "8"}, sbom["details"])
        sbom_integrity = _metric_value(None, project, "SBOM Integrity", [], artifacts)
        self.assertEqual("12", sbom_integrity["metric"]["value"])
        self.assertEqual("components in latest inventory", sbom_integrity["metric"]["label"])
        self.assertEqual(sbom["details"], sbom_integrity["details"])
        self.assertIn("does not establish sbom coverage", sbom_integrity["description"].casefold())
        self.assertIn("sbom-linked signing", sbom_integrity["description"].casefold())
        unavailable_sbom = _metric_value(None, project, "SBOM Integrity", [], [])
        self.assertEqual("N/A", unavailable_sbom["metric"]["value"])
        self.assertIn("No selected", unavailable_sbom["provenance"]["reason"])

    def test_static_analysis_workspace_uses_latest_reports_and_discloses_project_coverage(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__, IntegrationResource.__table__, SourceRecord.__table__, EvidenceArtifact.__table__]
        Base.metadata.create_all(engine, tables=tables)
        observed_at = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="static-user", subject="static-user", email="static@example.test", display_name="Static User", role="Admin")
                workspace = Workspace(id="static-workspace", name="Static Workspace", slug="static-workspace")
                project = Project(id="static-project", workspace_id=workspace.id, name="Alpha Evidence", slug="alpha-evidence")
                project_without_report = Project(id="static-no-report", workspace_id=workspace.id, name="Beta Evidence", slug="beta-evidence")
                db.add_all([user, workspace, project, project_without_report])
                db.flush()
                db.add_all([
                    EvidenceArtifact(
                        id="static-old-report", workspace_id=workspace.id, project_id=project.id, uploaded_by=user.id,
                        artifact_format="sarif", kind="security_scan", file_name="old-report.sarif", sha256="a" * 64,
                        byte_size=100, summary_json={"findings_total": 5, "suppressed_findings": 0, "by_severity": {"critical": 0, "high": 2, "medium": 2, "low": 1}},
                        created_at=observed_at - timedelta(days=1),
                    ),
                    EvidenceArtifact(
                        id="static-latest-report", workspace_id=workspace.id, project_id=project.id, uploaded_by=user.id,
                        artifact_format="sarif", kind="security_scan", file_name="latest-report.sarif", sha256="b" * 64,
                        byte_size=100, summary_json={"findings_total": 2, "suppressed_findings": 1, "by_severity": {"critical": 0, "high": 1, "medium": 1, "low": 0}},
                        created_at=observed_at,
                    ),
                ])
                db.flush()

                result = _workspace_metric_value(db, workspace, "Static Analysis")
                sast_result = _workspace_metric_value(db, workspace, "SAST Results")

                self.assertEqual("2", result["metric"]["value"])
                self.assertEqual("workspace_latest_selected_or_uploaded_sarif_reports", result["provenance"]["source"])
                self.assertEqual(result["metric"], sast_result["metric"])
                self.assertEqual(result["details"], sast_result["details"])
                self.assertEqual(result["provenance"]["source"], sast_result["provenance"]["source"])
                self.assertIn({"label": "Projects with reports", "value": "1 / 2"}, result["details"])
                self.assertIn({"label": "Alpha Evidence", "value": "2 issues · latest-report.sarif"}, result["details"])
                self.assertNotIn("old-report.sarif", str(result))
                self.assertIn("missing project reports are excluded", result["status_line"].casefold())
                with patch("app.project_card_metrics._github_sarif_metric_value", side_effect=lambda db, selected, title, rows: {
                    "metric": {"value": "3"}, "details": [{"label": "Latest report", "value": "selected-ci-report.sarif"}],
                } if selected.id == project.id else None):
                    ci_result = _workspace_metric_value(db, workspace, "Static Analysis")
                self.assertEqual("3", ci_result["metric"]["value"])
                self.assertIn("selected-ci-report.sarif", str(ci_result["details"]))
                self.assertNotIn("latest-report.sarif", str(ci_result["details"]))
                self.assertIn("current selected GitHub Actions SARIF", ci_result["provenance"]["formula"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_static_analysis_measures_zero_but_rejects_inconsistent_latest_sarif(self) -> None:
        project = SimpleNamespace(id="project-static-analysis")
        observed_at = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
        older = SimpleNamespace(
            kind="security_scan", artifact_format="sarif", file_name="older.sarif", created_at=observed_at - timedelta(days=1),
            summary_json={"findings_total": 1, "suppressed_findings": 0, "by_severity": {"critical": 0, "high": 0, "medium": 1, "low": 0}},
        )
        zero = SimpleNamespace(
            kind="security_scan", artifact_format="sarif", file_name="zero.sarif", created_at=observed_at,
            summary_json={"findings_total": 0, "suppressed_findings": 3, "by_severity": {"critical": 0, "high": 0, "medium": 0, "low": 0}},
        )
        measured_zero = _metric_value(None, project, "Static Analysis", [], [older, zero])
        self.assertEqual("0", measured_zero["metric"]["value"])
        self.assertIn({"label": "Suppressed findings excluded", "value": "3"}, measured_zero["details"])

        inconsistent_latest = SimpleNamespace(
            kind="security_scan", artifact_format="sarif", file_name="inconsistent.sarif", created_at=observed_at + timedelta(minutes=1),
            summary_json={"findings_total": 2, "suppressed_findings": 0, "by_severity": {"critical": 0, "high": 0, "medium": 1, "low": 0}},
        )
        unavailable = _metric_value(None, project, "Static Analysis", [], [older, zero, inconsistent_latest])
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("inconsistent", unavailable["provenance"]["reason"])

    def test_github_code_scanning_cards_require_current_inventories_and_prefer_live_zero(self) -> None:
        project = SimpleNamespace(id="project-security")
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        current_open = SimpleNamespace(
            object_type="security_finding", external_id="22", resource_id="github-resource", title="SQL injection risk",
            payload={"source": "github_code_scanning", "state": "open", "severity": "high", "tool_name": "CodeQL", "file_path": "src/auth.py"},
            source_updated_at=synced_at,
        )
        current_fixed = SimpleNamespace(
            object_type="security_finding", external_id="23", resource_id="github-resource", title="Fixed SQL issue",
            payload={"source": "github_code_scanning", "state": "fixed", "severity": "medium", "tool_name": "CodeQL"},
            source_updated_at=synced_at,
        )
        current_dismissed = SimpleNamespace(
            object_type="security_finding", external_id="24", resource_id="github-resource", title="Dismissed alert",
            payload={"source": "github_code_scanning", "state": "dismissed", "severity": "low", "tool_name": "CodeQL"},
            source_updated_at=synced_at,
        )
        stale = SimpleNamespace(
            object_type="security_finding", external_id="21", resource_id="github-resource", title="Removed alert",
            payload={"source": "github_code_scanning", "state": "open", "severity": "critical"},
            source_updated_at=datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc),
        )
        alert_marker = SimpleNamespace(
            object_type="github_code_scanning_alert_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={"source": "github_code_scanning", "status": "completed", "alert_ids": ["22", "23", "24"], "alert_inventory_complete": True, "alerts_seen": 3},
        )
        scan = SimpleNamespace(
            object_type="security_scan", external_id="901", resource_id="github-resource", title="CodeQL",
            payload={"source": "github_code_scanning", "status": "completed", "tool_name": "CodeQL", "results_count": 2, "rules_count": 12},
            source_updated_at=synced_at,
        )
        failed_scan = SimpleNamespace(
            object_type="security_scan", external_id="902", resource_id="github-resource", title="Failed CodeQL analysis",
            payload={"source": "github_code_scanning", "status": "failed", "tool_name": "CodeQL"},
            source_updated_at=synced_at,
        )
        scan_marker = SimpleNamespace(
            object_type="github_code_scanning_analysis_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={"source": "github_code_scanning", "status": "completed", "analysis_ids": ["901", "902"], "analysis_window_complete": True, "analysis_history_complete": True, "analyses_seen": 2},
        )
        sarif = SimpleNamespace(
            kind="security_scan", artifact_format="sarif", file_name="old-scan.sarif", created_at=synced_at,
            summary_json={"findings_total": 8, "by_severity": {"critical": 0, "high": 8, "medium": 0, "low": 0}, "suppressed_findings": 0},
        )
        rows = [current_open, current_fixed, current_dismissed, stale, alert_marker, scan, failed_scan, scan_marker]

        findings = _metric_value(None, project, "Security Findings", rows, [sarif])
        policy_findings = _metric_value(None, project, "Policy Findings", rows, [sarif])
        policy_violations = _metric_value(None, project, "Policy Violations", rows, [sarif])
        legacy_security_scan = _metric_value(None, project, "Security Scan", rows, [sarif])
        risk_snapshot = _metric_value(None, project, "Risk Snapshot", rows, [sarif])
        sarif_only_risk = _metric_value(None, project, "Risk Snapshot", [], [sarif])
        scans = _metric_value(None, project, "Automated Scanning", rows, [sarif])
        self.assertEqual("1", findings["metric"]["value"])
        self.assertEqual("selected_github_code_scanning_alerts", findings["provenance"]["source"])
        self.assertEqual(findings["metric"]["value"], policy_findings["metric"]["value"])
        self.assertEqual(findings["details"], policy_findings["details"])
        self.assertEqual(findings["provenance"]["source"], policy_findings["provenance"]["source"])
        self.assertEqual(findings["metric"]["value"], policy_violations["metric"]["value"])
        self.assertEqual(findings["details"], policy_violations["details"])
        self.assertEqual(findings["provenance"]["source"], policy_violations["provenance"]["source"])
        self.assertIn("not a general policy or compliance audit", policy_violations["description"].casefold())
        self.assertEqual("open Code Scanning alerts", policy_violations["metric"]["label"])
        self.assertEqual(findings["metric"], legacy_security_scan["metric"])
        self.assertEqual(findings["details"], legacy_security_scan["details"])
        self.assertEqual(findings["provenance"]["source"], legacy_security_scan["provenance"]["source"])
        self.assertIn({"label": "Critical findings", "value": "0"}, risk_snapshot["details"])
        self.assertIn({"label": "High findings", "value": "1"}, risk_snapshot["details"])
        self.assertIn({"label": "Medium / low findings", "value": "0"}, risk_snapshot["details"])
        self.assertIn({"label": "Latest scan observed", "value": synced_at.isoformat()}, risk_snapshot["details"])
        self.assertIn({"label": "High findings", "value": "8"}, sarif_only_risk["details"])
        self.assertTrue(next(detail for detail in sarif_only_risk["details"] if detail["label"] == "Latest scan observed")["value"].startswith("N/A"))
        unclassified = SimpleNamespace(
            object_type="security_finding", external_id="25", resource_id="github-resource", title="Unclassified alert",
            payload={"source": "github_code_scanning", "state": "open", "severity": None},
            source_updated_at=synced_at,
        )
        original_alert_marker = alert_marker.payload
        alert_marker.payload = {**original_alert_marker, "alert_ids": ["22", "23", "24", "25"], "alerts_seen": 4}
        incomplete_severity = _metric_value(
            None, project, "Risk Snapshot",
            [current_open, current_fixed, current_dismissed, stale, unclassified, alert_marker, scan, failed_scan, scan_marker],
            [sarif],
        )
        self.assertEqual("2", incomplete_severity["metric"]["value"])
        self.assertTrue(next(detail for detail in incomplete_severity["details"] if detail["label"] == "High findings")["value"].startswith("N/A"))
        alert_marker.payload = original_alert_marker
        self.assertEqual("1", scans["metric"]["value"])
        self.assertEqual("selected_github_code_scanning_analyses", scans["provenance"]["source"])

        alert_marker.payload = {**alert_marker.payload, "alert_ids": [], "alerts_seen": 0}
        empty_live_findings = _metric_value(None, project, "Security Findings", [alert_marker], [sarif])
        empty_live_policy_violations = _metric_value(None, project, "Policy Violations", [alert_marker], [sarif])
        self.assertEqual("0", empty_live_findings["metric"]["value"])
        self.assertEqual("selected_github_code_scanning_alerts", empty_live_findings["provenance"]["source"])
        self.assertEqual(empty_live_findings["metric"]["value"], empty_live_policy_violations["metric"]["value"])
        self.assertEqual(empty_live_findings["provenance"]["source"], empty_live_policy_violations["provenance"]["source"])

        alert_marker.payload = {**alert_marker.payload, "alert_inventory_complete": False}
        incomplete = _metric_value(None, project, "Security Findings", [alert_marker], [sarif])
        incomplete_policy_violations = _metric_value(None, project, "Policy Violations", [alert_marker], [sarif])
        self.assertEqual("N/A", incomplete["metric"]["value"])
        self.assertEqual(incomplete["metric"]["value"], incomplete_policy_violations["metric"]["value"])

        scan_report = _metric_value(None, project, "Security Scan Results", [alert_marker], [sarif])
        self.assertEqual("8", scan_report["metric"]["value"])
        self.assertEqual("latest_uploaded_sarif_analysis_report", scan_report["provenance"]["source"])
        self.assertIn({"label": "High findings", "value": "8"}, scan_report["details"])
        zero_sarif = SimpleNamespace(
            kind="security_scan", artifact_format="sarif", file_name="zero.sarif", created_at=synced_at + timedelta(days=1),
            summary_json={"findings_total": 0, "suppressed_findings": 0, "by_severity": {"critical": 0, "high": 0, "medium": 0, "low": 0}},
        )
        self.assertEqual("0", _metric_value(None, project, "Security Scan Results", [alert_marker], [sarif, zero_sarif])["metric"]["value"])
        zero_sarif.summary_json["findings_total"] = 1
        self.assertEqual("N/A", _metric_value(None, project, "Security Scan Results", [alert_marker], [sarif, zero_sarif])["metric"]["value"])
        self.assertEqual("N/A", _metric_value(None, project, "Security Scan Results", [alert_marker], [])["metric"]["value"])
        alert_marker.payload = {**alert_marker.payload, "alert_inventory_complete": True}
        self.assertEqual("0", _metric_value(None, project, "Security Scan Results", [alert_marker], [sarif])["metric"]["value"])

    def test_secrets_scan_counts_only_complete_current_github_secret_scanning_alerts(self) -> None:
        project = SimpleNamespace(id="secret-scan-project")
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        open_alert = SimpleNamespace(
            object_type="secret_scan_finding", external_id="secret-scanning:71", resource_id="github-resource",
            title="GitHub Secret Scanning alert",
            payload={
                "source": "github_secret_scanning", "state": "open", "secret_type": "github_pat",
                "validity": "active", "publicly_leaked": False,
                "secret": "ghp_CARDCARD_MUST_NEVER_RENDER",
            },
            source_updated_at=synced_at,
        )
        resolved_alert = SimpleNamespace(
            object_type="secret_scan_finding", external_id="secret-scanning:72", resource_id="github-resource",
            title="GitHub Secret Scanning alert",
            payload={
                "source": "github_secret_scanning", "state": "resolved", "secret_type": "aws_access_key_id",
                "validity": "inactive", "publicly_leaked": False,
            },
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="github_secret_scanning_alert_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_secret_scanning", "status": "completed",
                "alert_ids": ["secret-scanning:71", "secret-scanning:72"],
                "alert_inventory_complete": True, "alerts_seen": 2,
            },
        )

        result = _metric_value(None, project, "Secrets Scan", [open_alert, resolved_alert, marker], [])

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("open secret-scanning alerts", result["metric"]["label"])
        self.assertEqual("selected_github_secret_scanning_alerts", result["provenance"]["source"])
        self.assertIn({"label": "Resolved alerts", "value": "1"}, result["details"])
        self.assertNotIn("ghp_CARDCARD_MUST_NEVER_RENDER", str(result))

        marker.payload = {**marker.payload, "status": "partial", "alert_inventory_complete": False}
        incomplete = _metric_value(None, project, "Secrets Scan", [open_alert, marker], [])
        self.assertEqual("N/A", incomplete["metric"]["value"])

        marker.payload = {
            "source": "github_secret_scanning", "status": "completed", "alert_ids": [],
            "alert_inventory_complete": True, "alerts_seen": 0,
        }
        empty = _metric_value(None, project, "Secrets Scan", [marker], [])
        self.assertEqual("0", empty["metric"]["value"])
        self.assertEqual("selected_github_secret_scanning_alerts", empty["provenance"]["source"])

        marker.payload = {
            "source": "github_secret_scanning", "status": "unavailable", "alert_ids": [],
            "alert_inventory_complete": False, "alerts_seen": 0,
        }
        unavailable = _metric_value(None, project, "Secrets Scan", [marker], [])
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("repository-admin access", unavailable["provenance"]["reason"])

    def test_self_healing_activity_counts_only_failed_attempts_recovered_by_rerun(self) -> None:
        project = SimpleNamespace(id="self-healing-project")
        synced_at = datetime(2026, 11, 24, 3, 0, tzinfo=timezone.utc)

        def run(run_id, conclusion, attempt, previous=None):
            payload = {"source": "github_actions", "status": "completed", "conclusion": conclusion, "run_attempt": attempt}
            if previous:
                payload["previous_attempt_conclusion"] = previous
            return SimpleNamespace(object_type="pipeline_run", external_id=run_id, resource_id="github-resource",
                                   title=f"CI {run_id}", payload=payload, source_updated_at=synced_at, ingested_at=synced_at)

        runs = [run("1", "success", 2, "failure"), run("2", "failure", 3, "failure"), run("3", "success", 2, "cancelled"), run("4", "success", 1)]
        marker = SimpleNamespace(
            object_type="github_actions_run_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={"source": "github_actions", "status": "completed", "run_ids": ["1", "2", "3", "4"], "run_window_complete": True,
                     "run_history_complete": True, "runs_seen": 4, "provider_total_count": 4, "rerun_inventory_complete": True},
        )

        result = _metric_value(None, project, "Self-Healing Activity", [*runs, marker], [])
        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("runs recovered by re-run", result["metric"]["label"])
        self.assertIn({"label": "Re-run workflow runs", "value": "3"}, result["details"])
        self.assertIn({"label": "Re-runs after a failed attempt", "value": "2"}, result["details"])
        self.assertIn({"label": "Still failing after re-run", "value": "1"}, result["details"])
        self.assertIn({"label": "Recovery rate after failure", "value": "50%"}, result["details"])
        self.assertIn({"label": "Recovered run", "value": "CI 1 · attempt 2"}, result["details"])
        self.assertIn("flaky", result["description"])

        marker.payload = {**marker.payload, "rerun_inventory_complete": False}
        self.assertEqual("N/A", _metric_value(None, project, "Self-Healing Activity", [*runs, marker], [])["metric"]["value"])

        legacy = {key: value for key, value in marker.payload.items() if key != "rerun_inventory_complete"}
        marker.payload = legacy
        self.assertEqual("N/A", _metric_value(None, project, "Self-Healing Activity", [*runs, marker], [])["metric"]["value"])

        marker.payload = {**legacy, "rerun_inventory_complete": True, "run_ids": ["1", "2", "3", "4", "5"], "runs_seen": 5, "provider_total_count": 5}
        self.assertEqual("N/A", _metric_value(None, project, "Self-Healing Activity", [*runs, marker], [])["metric"]["value"])

    def test_secrets_release_clearance_requires_fresh_complete_inventory_with_no_open_alerts(self) -> None:
        project = SimpleNamespace(id="secrets-clearance-project")
        synced_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        open_alert = SimpleNamespace(
            object_type="secret_scan_finding", external_id="secret-scanning:81", resource_id="github-resource",
            title="GitHub Secret Scanning alert",
            payload={
                "source": "github_secret_scanning", "state": "open", "secret_type": "github_pat",
                "validity": "active", "publicly_leaked": True, "secret": "ghp_CLEARANCE_MUST_NEVER_RENDER",
            },
            source_updated_at=synced_at,
        )
        resolved_alert = SimpleNamespace(
            object_type="secret_scan_finding", external_id="secret-scanning:82", resource_id="github-resource",
            title="GitHub Secret Scanning alert",
            payload={"source": "github_secret_scanning", "state": "resolved", "secret_type": "aws_access_key_id", "validity": "inactive"},
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="github_secret_scanning_alert_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_secret_scanning", "status": "completed",
                "alert_ids": ["secret-scanning:81", "secret-scanning:82"],
                "alert_inventory_complete": True, "alerts_seen": 2,
            },
        )
        release = SimpleNamespace(
            object_type="release", external_id="501", resource_id="github-resource", title="v1.2.0",
            payload={"source": "github", "tag_name": "v1.2.0", "draft": False, "published_at": "2026-11-20T10:00:00+00:00"},
            source_updated_at=synced_at,
        )

        blocked = _metric_value(None, project, "Secrets Release Clearance", [open_alert, resolved_alert, marker, release], [])
        self.assertEqual("Review required", blocked["metric"]["value"])
        self.assertEqual("clearance status", blocked["metric"]["label"])
        self.assertEqual("selected_github_secret_scanning_alerts", blocked["provenance"]["source"])
        self.assertIn({"label": "Open alerts publicly leaked", "value": "1"}, blocked["details"])
        self.assertIn({"label": "Latest published release", "value": "v1.2.0 · 2026-11-20"}, blocked["details"])
        self.assertIn("not that a release leaks", blocked["description"])
        self.assertNotIn("ghp_CLEARANCE_MUST_NEVER_RENDER", str(blocked))

        marker.payload = {**marker.payload, "alert_ids": ["secret-scanning:82"], "alerts_seen": 1}
        cleared = _metric_value(None, project, "Secrets Release Clearance", [resolved_alert, marker, release], [])
        self.assertEqual("Clear", cleared["metric"]["value"])
        self.assertIn({"label": "Resolved alerts", "value": "1"}, cleared["details"])

        no_release = _metric_value(None, project, "Secrets Release Clearance", [resolved_alert, marker], [])
        self.assertEqual("Clear", no_release["metric"]["value"])
        self.assertIn({"label": "Latest published release", "value": "N/A · no published GitHub release is synced"}, no_release["details"])

        marker.source_updated_at = datetime.now(timezone.utc) - timedelta(hours=25)
        stale = _metric_value(None, project, "Secrets Release Clearance", [resolved_alert, marker, release], [])
        self.assertEqual("N/A", stale["metric"]["value"])
        self.assertIn("older than 24 hours", stale["provenance"]["reason"])

        marker.source_updated_at = synced_at
        marker.payload = {
            "source": "github_secret_scanning", "status": "unavailable", "alert_ids": [],
            "alert_inventory_complete": False, "alerts_seen": 0, "availability_reason": "permission_or_feature_unavailable",
        }
        unavailable = _metric_value(None, project, "Secrets Release Clearance", [marker, release], [])
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("Secret scanning alerts: read", unavailable["provenance"]["reason"])

    def test_dependabot_is_a_separate_security_source_and_version_match_stays_na(self) -> None:
        project = SimpleNamespace(id="dependabot-project")
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        open_alert = SimpleNamespace(
            object_type="security_finding", external_id="dependabot:77", resource_id="github-resource",
            title="Dependabot advisory · runtime",
            payload={
                "source": "github_dependabot", "state": "open", "severity": "high",
                "package_ecosystem": "npm", "package_name": "runtime",
                "vulnerable_version_range": "< 2.1.0", "first_patched_version": "2.1.0",
            },
            source_updated_at=synced_at,
        )
        fixed_alert = SimpleNamespace(
            object_type="security_finding", external_id="dependabot:78", resource_id="github-resource",
            title="Dependabot advisory · parser",
            payload={
                "source": "github_dependabot", "state": "fixed", "severity": "low",
                "package_ecosystem": "npm", "package_name": "parser",
            },
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="github_dependabot_alert_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_dependabot", "status": "completed",
                "alert_ids": ["dependabot:77", "dependabot:78"],
                "alert_inventory_complete": True, "alerts_seen": 2,
            },
        )

        result = _metric_value(None, project, "Security Findings", [open_alert, fixed_alert, marker], [])
        vulnerability_dashboard = _metric_value(None, project, "Vulnerability Dashboard", [open_alert, fixed_alert, marker], [])

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual(result["metric"], vulnerability_dashboard["metric"])
        self.assertEqual(result["details"], vulnerability_dashboard["details"])
        self.assertEqual(result["provenance"]["source"], vulnerability_dashboard["provenance"]["source"])
        self.assertIn("CVE classification is not inferred", vulnerability_dashboard["description"])
        self.assertEqual("selected_github_dependabot_alerts", result["provenance"]["source"])
        self.assertIn({"label": "Dependabot open alerts", "value": "1"}, result["details"])
        self.assertIn({
            "label": "Affected installed versions confirmed",
            "value": "N/A · package identity and advisory ranges do not prove the installed version is affected",
        }, result["details"])
        self.assertTrue(next(
            detail for detail in result["details"]
            if detail["label"] == "Open alerts with package present in dependency graph"
        )["value"].startswith("N/A"))
        dependency_health = _metric_value(None, project, "Dependency Health", [open_alert, fixed_alert, marker], [])
        self.assertEqual("1", dependency_health["metric"]["value"])
        self.assertEqual("open Dependabot alerts", dependency_health["metric"]["label"])
        self.assertEqual("selected_github_dependabot_alerts", dependency_health["provenance"]["source"])
        self.assertIn({"label": "Open alerts by severity", "value": "Critical: 0 · High: 1 · Moderate: 0 · Low: 0 · Unclassified: 0"}, dependency_health["details"])
        self.assertIn("installed-version impact is not inferred", dependency_health["description"])

        code_finding = SimpleNamespace(
            object_type="security_finding", external_id="22", resource_id="github-resource",
            title="Code Scanning issue",
            payload={"source": "github_code_scanning", "state": "open", "severity": "critical"},
            source_updated_at=synced_at,
        )
        code_marker = SimpleNamespace(
            object_type="github_code_scanning_alert_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_code_scanning", "status": "completed", "alert_ids": ["22"],
                "alert_inventory_complete": True, "alerts_seen": 1,
            },
        )
        with_both_sources = _metric_value(
            None, project, "Security Findings",
            [code_finding, code_marker, open_alert, fixed_alert, marker], [],
        )
        self.assertEqual("1", with_both_sources["metric"]["value"])
        self.assertEqual("selected_github_code_scanning_alerts", with_both_sources["provenance"]["source"])
        self.assertIn({"label": "Dependabot open alerts", "value": "1"}, with_both_sources["details"])
        dependabot_only_health = _metric_value(
            None, project, "Dependency Health",
            [code_finding, code_marker, open_alert, fixed_alert, marker], [],
        )
        self.assertEqual("1", dependabot_only_health["metric"]["value"])
        self.assertEqual("selected_github_dependabot_alerts", dependabot_only_health["provenance"]["source"])

        marker.payload = {
            **marker.payload, "status": "partial", "alert_inventory_complete": False,
        }
        incomplete = _metric_value(None, project, "Security Findings", [open_alert, marker], [])
        self.assertEqual("N/A", incomplete["metric"]["value"])
        sarif = SimpleNamespace(
            kind="security_scan", artifact_format="sarif", file_name="scan.sarif",
            created_at=synced_at,
            summary_json={"findings_total": 2, "suppressed_findings": 0, "by_severity": {"critical": 0, "high": 1, "medium": 1, "low": 0}},
        )
        sarif_fallback = _metric_value(None, project, "Security Findings", [open_alert, marker], [sarif])
        sarif_dashboard = _metric_value(None, project, "Vulnerability Dashboard", [open_alert, marker], [sarif])
        self.assertEqual("2", sarif_fallback["metric"]["value"])
        self.assertEqual(sarif_fallback["metric"], sarif_dashboard["metric"])
        self.assertEqual(sarif_fallback["details"], sarif_dashboard["details"])
        self.assertIn("CVE classification is not inferred", sarif_dashboard["description"])
        self.assertEqual("latest_ingested_sarif_report", sarif_fallback["provenance"]["source"])
        self.assertTrue(next(
            detail for detail in sarif_fallback["details"]
            if detail["label"] == "Dependabot open alerts"
        )["value"].startswith("N/A"))

    def test_dependency_health_uses_complete_dependabot_inventory_in_project_and_workspace(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="dependency-health-user", subject="dependency-health-user", display_name="Dependency User", role="Admin")
                workspace = Workspace(id="dependency-health-workspace", name="Dependency Workspace", slug="dependency-health")
                project = Project(id="dependency-health-project", workspace_id=workspace.id, name="Dependency Project", slug="dependency-project")
                connection = IntegrationConnection(
                    id="dependency-health-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="github", external_account_id="dependency-account",
                    auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
                )
                resource = IntegrationResource(
                    id="dependency-health-resource", connection_id=connection.id, resource_type="repository",
                    external_id="example/dependency-project", name="example/dependency-project", selected=True,
                )
                sync_run = IntegrationSyncRun(
                    id="dependency-health-sync", connection_id=connection.id, status="completed",
                    started_at=now - timedelta(minutes=1), completed_at=now,
                )
                alert = SourceRecord(
                    id="dependency-health-alert", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                    external_id="dependabot:77", title="Dependabot advisory · runtime",
                    payload={
                        "source": "github_dependabot", "state": "open", "severity": "high",
                        "package_ecosystem": "npm", "package_name": "runtime",
                    },
                    source_updated_at=now, ingested_at=now,
                )
                marker = SourceRecord(
                    id="dependency-health-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="github_dependabot_alert_sync",
                    external_id=resource.external_id, title="GitHub Dependabot alerts",
                    payload={
                        "source": "github_dependabot", "status": "completed", "alert_ids": ["dependabot:77"],
                        "alert_inventory_complete": True, "alerts_seen": 1,
                    },
                    source_updated_at=now, ingested_at=now,
                )
                db.add_all([user, workspace, project, connection, resource, sync_run, alert, marker])
                db.flush()

                project_card = _metric_value(db, project, "Dependency Health", [alert, marker], [])
                workspace_card = _workspace_metric_value(db, workspace, "Dependency Health")
                self.assertEqual("1", project_card["metric"]["value"])
                self.assertEqual("1", workspace_card["metric"]["value"])
                self.assertEqual("selected_github_dependabot_alerts", project_card["provenance"]["source"])
                self.assertEqual("workspace_selected_github_dependabot_alerts", workspace_card["provenance"]["source"])
                self.assertEqual(project_card["details"], workspace_card["details"])

                marker.payload = {
                    "source": "github_dependabot", "status": "completed", "alert_ids": [],
                    "alert_inventory_complete": True, "alerts_seen": 0,
                }
                marker.source_updated_at = now + timedelta(seconds=1)
                db.flush()
                measured_zero = _metric_value(db, project, "Dependency Health", [marker], [])
                self.assertEqual("0", measured_zero["metric"]["value"])

                pending_sync = IntegrationSyncRun(
                    id="dependency-health-pending-sync", connection_id=connection.id, status="queued",
                    started_at=now + timedelta(seconds=1),
                )
                db.add(pending_sync)
                for status in ("queued", "running"):
                    pending_sync.status = status
                    db.flush()
                    pending = _metric_value(db, project, "Dependency Health", [marker], [])
                    self.assertEqual("N/A", pending["metric"]["value"])
                    self.assertIn("import is in progress; wait", pending["description"])
                    self.assertNotIn("permission", pending["description"])

                db.add(IntegrationSyncRun(
                    id="dependency-health-failed-sync", connection_id=connection.id, status="failed",
                    started_at=now + timedelta(seconds=2), completed_at=now + timedelta(seconds=3),
                ))
                db.flush()
                failed_latest_sync = _metric_value(db, project, "Dependency Health", [marker], [])
                self.assertEqual("N/A", failed_latest_sync["metric"]["value"])
                self.assertIn("latest selected GitHub sync", failed_latest_sync["description"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_my_story_uses_complete_inventory_and_exact_signed_in_email_hash(self) -> None:
        project = SimpleNamespace(id="my-story-project", name="My Story Project")
        owner_hash = hashlib.sha256(b"owner@example.test").hexdigest()
        other_hash = hashlib.sha256(b"other@example.test").hexdigest()
        assigned = SimpleNamespace(
            object_type="work_item", external_id="ENG-101", title="Add audit evidence export",
            payload={"source": "jira", "issue_type": "Story", "status": "In Progress", "assignee": "Story Owner", "assignee_identity_hash": owner_hash},
            source_updated_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc),
        )
        another_owner = SimpleNamespace(
            object_type="work_item", external_id="ENG-102", title="Other owner's story",
            payload={"source": "azure_devops", "issue_type": "User Story", "status": "Active", "assignee": "Other Owner", "assignee_identity_hash": other_hash},
            source_updated_at=datetime(2026, 9, 30, 11, 0, tzinfo=timezone.utc),
        )
        with patch("app.project_card_metrics._current_work_item_inventory", return_value=([assigned, another_owner], None, 2)):
            result = _metric_value(None, project, "My Story", [], principal_email=" OWNER@example.test ")
            other_account = _metric_value(None, project, "My Story", [], principal_email="other@example.test")
            missing_claim = _metric_value(None, project, "My Story", [], principal_email=None)
        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("selected_email_or_mapped_work_item_assignments", result["provenance"]["source"])
        self.assertIn({"label": "ENG-101 · Add audit evidence export", "value": "In Progress · Story Owner"}, result["details"])
        self.assertNotIn("ENG-102", str(result))
        self.assertEqual("1", other_account["metric"]["value"])
        self.assertEqual("N/A", missing_claim["metric"]["value"])

        unmapped = SimpleNamespace(
            object_type="work_item", external_id="ENG-103", title="Unmapped assignment",
            payload={"source": "jira", "issue_type": "Story", "status": "Open", "assignee": "Hidden Email Owner", "assignee_identity_hash": None},
            source_updated_at=datetime(2026, 9, 30, 13, 0, tzinfo=timezone.utc),
        )
        with patch("app.project_card_metrics._current_work_item_inventory", return_value=([unmapped], None, 1)):
            unavailable = _metric_value(None, project, "My Story", [], principal_email="owner@example.test")
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("identity", unavailable["provenance"]["reason"].casefold())

    def test_workspace_my_story_aggregates_only_exactly_assigned_current_items(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        owner_hash = hashlib.sha256(b"owner@example.test").hexdigest()
        observed_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="story-workspace-user", subject="story-workspace-user", display_name="Story Workspace User", role="Admin")
                workspace = Workspace(id="story-workspace", name="Story Workspace", slug="story-workspace")
                project = Project(id="story-project", workspace_id=workspace.id, name="Story Project", slug="story-project")
                db.add_all([user, workspace, project, WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="Admin")])
                db.flush()
                connection = IntegrationConnection(
                    id="story-connection", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                    provider="azure_devops", external_account_id="story-ado-account", auth_type="personal_access_token",
                    credential_ciphertext="private-story-credential", status="connected",
                )
                db.add(connection)
                db.flush()
                resource = IntegrationResource(
                    id="story-resource", connection_id=connection.id, resource_type="ado_project",
                    external_id="project-guid", name="Story Azure Project", selected=True,
                )
                db.add(resource)
                db.flush()
                db.add(IntegrationSyncRun(
                    id="story-sync", connection_id=connection.id, status="completed", records_saved=2,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add_all([
                    SourceRecord(
                        id="story-work-item", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                        external_id="301", title="Workspace-owned story",
                        payload={"source": "azure_devops", "status": "Active", "issue_type": "User Story", "assignee": "Story Owner", "assignee_identity_hash": owner_hash},
                        source_updated_at=observed_at,
                    ),
                    SourceRecord(
                        id="story-work-item-marker", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                        external_id="project-guid", title="Azure DevOps work-item inventory",
                        payload={"source": "azure_devops", "status": "completed", "work_item_ids": ["301"], "work_item_inventory_complete": True},
                        source_updated_at=observed_at,
                    ),
                ])
                db.flush()
                matched = _workspace_metric_value(db, workspace, "My Story", principal_email="owner@example.test")
                other_account = _workspace_metric_value(db, workspace, "My Story", principal_email="other@example.test")
                no_email = _workspace_metric_value(db, workspace, "My Story", principal_email=None)

                self.assertEqual("1", matched["metric"]["value"])
                self.assertEqual("workspace_selected_email_or_mapped_work_item_assignments", matched["provenance"]["source"])
                self.assertEqual(workspace.id, matched["provenance"]["workspace_id"])
                self.assertEqual("0", other_account["metric"]["value"])
                self.assertEqual("N/A", no_email["metric"]["value"])
                self.assertNotIn("owner@example.test", str(matched))
                self.assertNotIn("private-story-credential", str(matched))

                from app.integration_api import AssignedWorkItemPageInput, assigned_work_item_page
                principal = Principal(subject=user.subject, display_name=user.display_name, email="owner@example.test", email_verified=True, role="Admin")
                page = assigned_work_item_page(AssignedWorkItemPageInput(project_id=project.id), principal, db)
                self.assertEqual((True, 1, "301"), (page["available"], page["total"], page["items"][0]["key"]))
                workspace_page = assigned_work_item_page(AssignedWorkItemPageInput(workspace_id=workspace.id), principal, db)
                self.assertEqual((True, 1, project.name), (workspace_page["available"], workspace_page["total"], workspace_page["items"][0]["project_name"]))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_upcoming_counts_only_current_open_items_and_meetings_in_rolling_window(self) -> None:
        project = SimpleNamespace(id="upcoming-project", name="Upcoming Project")
        now = datetime.now(timezone.utc)
        due_soon = SimpleNamespace(
            id="upcoming-work-1", object_type="work_item", external_id="ENG-201", title="Approve design",
            payload={"source": "jira", "status": "Open", "due_date": (now + timedelta(days=5)).date().isoformat()},
        )
        due_done = SimpleNamespace(
            id="upcoming-work-2", object_type="work_item", external_id="ENG-202", title="Already done",
            payload={"source": "jira", "status": "Completed", "due_date": (now + timedelta(days=4)).date().isoformat()},
        )
        due_later = SimpleNamespace(
            id="upcoming-work-3", object_type="work_item", external_id="ENG-203", title="Outside window",
            payload={"source": "azure_devops", "status": "Active", "due_date": (now + timedelta(days=31)).date().isoformat()},
        )
        meeting_soon = SimpleNamespace(
            id="upcoming-meeting-1", object_type="meeting", external_id="zoom-201", title="Sprint review",
            payload={"source": "zoom", "status": "waiting", "start_time": (now + timedelta(days=7)).isoformat()},
        )
        meeting_past = SimpleNamespace(
            id="upcoming-meeting-2", object_type="meeting", external_id="zoom-202", title="Past meeting",
            payload={"source": "zoom", "start_time": (now - timedelta(days=1)).isoformat()},
        )
        resources = [
            ("jira-resource", "jira", "board_project", "jira-connection"),
            ("zoom-resource", "zoom", "meeting", "zoom-connection"),
        ]
        with (
            patch("app.project_card_metrics._selected_schedule_resources", return_value=resources),
            patch("app.project_card_metrics._current_work_item_inventory", return_value=([due_soon, due_done, due_later], None, 1)),
            patch("app.project_card_metrics._current_meeting_inventory", return_value=([meeting_soon, meeting_past], None, 1)),
        ):
            result = _metric_value(None, project, "Upcoming", [])

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("selected_current_upcoming_work_items_and_meetings", result["provenance"]["source"])
        self.assertIn("next 30 days", result["metric"]["label"])
        self.assertIn("Window (UTC)", [detail["label"] for detail in result["details"]])
        self.assertIn("ENG-201", str(result["details"]))
        self.assertIn("zoom-201", str(result["details"]))
        self.assertNotIn("ENG-202", str(result["details"]))
        self.assertNotIn("ENG-203", str(result["details"]))
        self.assertNotIn("zoom-202", str(result["details"]))

    def test_upcoming_includes_gitlab_issue_due_dates(self) -> None:
        project = SimpleNamespace(id="upcoming-gitlab-project", name="GitLab Project")
        due_soon = SimpleNamespace(
            id="gitlab-upcoming-item", object_type="work_item", external_id="9001", title="Review integration",
            payload={
                "source": "gitlab", "status": "opened",
                "due_date": (datetime.now(timezone.utc) + timedelta(days=5)).date().isoformat(),
            },
        )
        resources = [("gitlab-resource", "gitlab_ci", "gitlab_project", "gitlab-connection")]
        with (
            patch("app.project_card_metrics._selected_schedule_resources", return_value=resources),
            patch("app.project_card_metrics._current_work_item_inventory", return_value=([due_soon], None, 1)),
            patch("app.project_card_metrics._current_meeting_inventory", return_value=([], None, 0)),
        ):
            result = _metric_value(None, project, "Upcoming", [])

        self.assertEqual("1", result["metric"]["value"])
        self.assertIn("9001", str(result["details"]))
        self.assertIn("complete current", result["provenance"]["formula"])

    def test_upcoming_fails_closed_on_incomplete_source_inventory(self) -> None:
        project = SimpleNamespace(id="upcoming-project", name="Upcoming Project")
        resources = [("jira-resource", "jira", "board_project", "jira-connection")]
        with (
            patch("app.project_card_metrics._selected_schedule_resources", return_value=resources),
            patch("app.project_card_metrics._current_work_item_inventory", return_value=([], "An incomplete Jira inventory", 0)),
            patch("app.project_card_metrics._current_meeting_inventory", return_value=([], None, 0)),
        ):
            result = _metric_value(None, project, "Upcoming", [])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("incomplete Jira inventory", result["description"])

    def test_upcoming_zero_requires_a_complete_inventory_and_candidate_state(self) -> None:
        project = SimpleNamespace(id="upcoming-project", name="Upcoming Project")
        resources = [("jira-resource", "jira", "board_project", "jira-connection")]
        no_due_date = SimpleNamespace(
            id="upcoming-work-undated", object_type="work_item", external_id="ENG-204", title="Backlog item",
            payload={"source": "jira", "status": "Open", "due_date": None},
        )
        with (
            patch("app.project_card_metrics._selected_schedule_resources", return_value=resources),
            patch("app.project_card_metrics._current_work_item_inventory", return_value=([no_due_date], None, 1)),
            patch("app.project_card_metrics._current_meeting_inventory", return_value=([], None, 0)),
        ):
            zero = _metric_value(None, project, "Upcoming", [])
        self.assertEqual("0", zero["metric"]["value"])
        self.assertIn("no open work-item due dates", str(zero["details"]))

        unknown_state = SimpleNamespace(
            id="upcoming-work-state-unknown", object_type="work_item", external_id="ENG-205", title="Unclassified",
            payload={"source": "jira", "due_date": (datetime.now(timezone.utc) + timedelta(days=6)).date().isoformat()},
        )
        with (
            patch("app.project_card_metrics._selected_schedule_resources", return_value=resources),
            patch("app.project_card_metrics._current_work_item_inventory", return_value=([unknown_state], None, 1)),
            patch("app.project_card_metrics._current_meeting_inventory", return_value=([], None, 0)),
        ):
            unavailable = _metric_value(None, project, "Upcoming", [])
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("no source state", unavailable["description"])

    def test_upcoming_workspace_uses_authorized_workspace_scope(self) -> None:
        workspace = SimpleNamespace(id="upcoming-workspace", name="Upcoming Workspace")
        project = SimpleNamespace(id=workspace.id, workspace_id=workspace.id, name=workspace.name, configuration={})
        due_soon = SimpleNamespace(
            id="workspace-upcoming-work", object_type="work_item", external_id="ENG-301", title="Prepare rollout",
            payload={"source": "azure_devops", "status": "Active", "due_date": (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat()},
        )
        resources = [("ado-resource", "azure_devops", "ado_project", "ado-connection")]
        db = Mock()
        db.scalars.return_value.all.return_value = []
        with (
            patch("app.project_card_metrics._live_workspace_source_rows", return_value=[due_soon]),
            patch("app.project_card_metrics._selected_schedule_resources", return_value=resources) as selected_resources,
            patch("app.project_card_metrics._current_work_item_inventory", return_value=([due_soon], None, 1)),
            patch("app.project_card_metrics._current_meeting_inventory", return_value=([], None, 0)),
        ):
            result = _workspace_metric_value(db, workspace, "Upcoming")

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("workspace_selected_source_records", result["provenance"]["source"])
        self.assertEqual(workspace.id, result["provenance"]["workspace_id"])
        self.assertIn("complete current", result["provenance"]["formula"])
        self.assertIn("authorized workspace", result["provenance"]["formula"])
        self.assertEqual(workspace.id, selected_resources.call_args.kwargs["workspace_scope_id"])

    def test_meeting_inventory_rejects_a_newer_failed_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        try:
            with Session(engine) as db:
                user = User(id="upcoming-user", subject="upcoming-user", display_name="Upcoming User", role="Admin")
                workspace = Workspace(id="upcoming-workspace-db", name="Upcoming Workspace", slug="upcoming-workspace-db")
                project = Project(id="upcoming-project-db", workspace_id=workspace.id, name="Upcoming Project", slug="upcoming-project-db")
                db.add_all([user, workspace, project])
                db.flush()
                connection = IntegrationConnection(
                    id="upcoming-zoom-connection", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                    provider="zoom", external_account_id="zoom-account", auth_type="oauth", credential_ciphertext="encrypted",
                    status="connected",
                )
                db.add(connection)
                db.flush()
                resource = IntegrationResource(
                    id="upcoming-zoom-resource", connection_id=connection.id, resource_type="meeting",
                    external_id="zoom-meeting-id", name="Sprint Review", selected=True,
                )
                db.add(resource)
                db.flush()
                completed_at = datetime.now(timezone.utc) - timedelta(minutes=2)
                first_sync = IntegrationSyncRun(
                    id="upcoming-zoom-sync-ok", connection_id=connection.id, status="completed",
                    cursor={"selected_resources": 1}, started_at=completed_at,
                )
                meeting = SourceRecord(
                    id="upcoming-zoom-record", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="meeting",
                    external_id=resource.external_id, title=resource.name,
                    payload={"source": "zoom", "start_time": (datetime.now(timezone.utc) + timedelta(days=4)).isoformat()},
                )
                db.add_all([first_sync, meeting])
                db.commit()
                resource_scope = [(resource.id, "zoom", "meeting", connection.id)]

                current, error, count = _current_meeting_inventory(db, [meeting], resource_scope)
                self.assertIsNone(error)
                self.assertEqual(1, count)
                self.assertEqual([meeting], current)

                db.add(IntegrationSyncRun(
                    id="upcoming-zoom-sync-failed", connection_id=connection.id, status="failed",
                    cursor={"selected_resources": 1}, started_at=datetime.now(timezone.utc),
                ))
                db.commit()
                stale, stale_error, _ = _current_meeting_inventory(db, [meeting], resource_scope)
                self.assertEqual([], stale)
                self.assertIn("incomplete", stale_error)
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_workspace_empty_github_security_inventories_are_attributed_to_live_sources(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        observed_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="security-zero-user", subject="security-zero-user", display_name="Security Zero User", role="Admin")
                workspace = Workspace(id="security-zero-workspace", name="Security Zero Workspace", slug="security-zero-workspace")
                project = Project(id="security-zero-project", workspace_id=workspace.id, name="Security Zero Project", slug="security-zero-project")
                db.add_all([user, workspace, project])
                db.flush()
                connection = IntegrationConnection(
                    id="security-zero-connection", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                    provider="github", external_account_id="example/security-zero", auth_type="personal_access_token",
                    credential_ciphertext="private-security-zero-credential", status="connected",
                )
                db.add(connection)
                db.flush()
                resource = IntegrationResource(
                    id="security-zero-resource", connection_id=connection.id, resource_type="repository",
                    external_id="example/security-zero", name="Security Zero Repository", selected=True,
                )
                db.add(resource)
                db.flush()
                db.add(IntegrationSyncRun(
                    id="security-zero-sync", connection_id=connection.id, status="completed", records_saved=2,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add_all([
                    SourceRecord(
                        id="security-zero-alert-marker", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="github_code_scanning_alert_sync",
                        external_id=resource.external_id, title="GitHub Code Scanning alerts",
                        payload={"source": "github_code_scanning", "status": "completed", "alert_ids": [], "alert_inventory_complete": True, "alerts_seen": 0},
                        source_updated_at=observed_at,
                    ),
                    SourceRecord(
                        id="security-zero-analysis-marker", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="github_code_scanning_analysis_sync",
                        external_id=resource.external_id, title="GitHub Code Scanning analysis window",
                        payload={"source": "github_code_scanning", "status": "completed", "analysis_ids": [], "analysis_window_complete": True, "analyses_seen": 0},
                        source_updated_at=observed_at,
                    ),
                ])
                db.flush()
                for title, metric_id, label in (
                    ("Security Findings", "security_findings", "open findings"),
                    ("Policy Findings", "security_findings", "open findings"),
                    ("Automated Scanning", "security_scans", "completed scans"),
                ):
                    with self.subTest(title=title):
                        result = _workspace_evidence_metric_value(db, workspace, title, metric_id, "test formula", "test source", label)
                        self.assertEqual("0", result["metric"]["value"])
                        self.assertEqual("workspace_selected_source_records", result["provenance"]["source"])
                        if metric_id == "security_findings":
                            self.assertIn({"label": "Critical findings", "value": "0"}, result["details"])
                            self.assertIn({"label": "High findings", "value": "0"}, result["details"])
                            self.assertIn({"label": "Medium / low findings", "value": "0"}, result["details"])
                            self.assertTrue(next(detail for detail in result["details"] if detail["label"] == "Latest scan observed")["value"].startswith("N/A"))

                security_findings = _workspace_metric_value(db, workspace, "Security Findings")
                policy_findings = _workspace_metric_value(db, workspace, "Policy Findings")
                self.assertEqual(security_findings["metric"]["value"], policy_findings["metric"]["value"])
                self.assertEqual(security_findings["details"], policy_findings["details"])
                policy_violations = _workspace_metric_value(db, workspace, "Policy Violations")
                vulnerability_dashboard = _workspace_metric_value(db, workspace, "Vulnerability Dashboard")
                self.assertEqual(security_findings["metric"]["value"], policy_violations["metric"]["value"])
                self.assertEqual(security_findings["details"], policy_violations["details"])
                self.assertEqual(security_findings["provenance"]["source"], policy_violations["provenance"]["source"])
                self.assertIn("not a general policy or compliance audit", policy_violations["description"].casefold())
                self.assertEqual(security_findings["metric"], vulnerability_dashboard["metric"])
                self.assertEqual(security_findings["details"], vulnerability_dashboard["details"])
                self.assertEqual(security_findings["provenance"]["source"], vulnerability_dashboard["provenance"]["source"])
                self.assertIn("CVE classification is not inferred", vulnerability_dashboard["description"])

                secret_marker = SourceRecord(
                    id="security-zero-secret-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="github_secret_scanning_alert_sync", external_id=resource.external_id,
                    title="GitHub Secret Scanning alerts",
                    payload={
                        "source": "github_secret_scanning", "status": "completed", "alert_ids": [],
                        "alert_inventory_complete": True, "alerts_seen": 0,
                    },
                    source_updated_at=observed_at,
                )
                db.add(secret_marker)
                db.flush()
                secret_scan = _workspace_metric_value(db, workspace, "Secrets Scan")
                self.assertEqual("0", secret_scan["metric"]["value"])
                self.assertEqual("workspace_selected_github_secret_scanning_alerts", secret_scan["provenance"]["source"])
                self.assertEqual(workspace.id, secret_scan["provenance"]["workspace_id"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_dependency_map_uses_latest_persisted_sbom_graph_and_fails_closed_without_edges(self) -> None:
        project = SimpleNamespace(id="project-graph")
        now = datetime.now(timezone.utc)
        artifact = SimpleNamespace(
            kind="sbom_component",
            artifact_format="cyclonedx",
            file_name="bom.json",
            created_at=now,
            summary_json={
                "component_count": 2,
                "dependency_graph": {
                    "schema_version": 1,
                    "node_count": 2,
                    "edge_count": 1,
                    "relationships_declared": True,
                    "nodes": [
                        {"id": "sha256:app", "name": "engos-app", "version": "1.0.0", "type": "application"},
                        {"id": "sha256:runtime", "name": "runtime", "version": "2.0.0", "type": "library"},
                    ],
                    "edges": [{"from": "sha256:app", "to": "sha256:runtime"}],
                    "nodes_truncated": False,
                    "edges_truncated": False,
                },
            },
        )

        result = _metric_value(None, project, "Dependency Map", [], [artifact])

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("uploaded_sbom_dependency_graph", result["provenance"]["source"])
        self.assertIn({"label": "Dependency relationships", "value": "1"}, result["details"])
        self.assertIn({"label": "engos-app@1.0.0 depends on runtime@2.0.0", "value": "Declared in SBOM"}, result["details"])
        self.assertEqual("project-graph", result["dependency_analysis"]["projects"][0]["id"])
        self.assertEqual([{"from": "sha256:app", "to": "sha256:runtime"}], result["dependency_analysis"]["projects"][0]["edges"])

        legacy_artifact = SimpleNamespace(
            kind="sbom_component", artifact_format="spdx", file_name="legacy.json", created_at=now,
            summary_json={"component_count": 2},
        )
        unavailable = _metric_value(None, project, "Dependency Map", [], [legacy_artifact])
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("re-upload", unavailable["provenance"]["reason"].casefold())

    def test_dependency_map_uses_current_selected_github_repository_graph(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        graph = {
            "schema_version": 1,
            "node_count": 6,
            "edge_count": 2,
            "relationships_declared": True,
            "nodes": [
                {"id": "sha256:app", "name": "engos-app", "version": "1.0.0", "type": "application", "group": "", "ecosystem": "npm"},
                {"id": "sha256:runtime", "name": "runtime", "version": "2.0.0", "type": "library", "group": "", "ecosystem": "PyPI"},
                {"id": "sha256:lodash", "name": "lodash", "version": "4.17.20", "type": "library", "group": "", "ecosystem": "npm"},
                {"id": "sha256:go-runtime", "name": "github.com/Example/Module", "version": "v0.51.0", "type": "library", "group": "", "ecosystem": "Go"},
                {"id": "sha256:rust-runtime", "name": "serde", "version": "1.0.219", "type": "library", "group": "", "ecosystem": "Rust"},
                {"id": "sha256:maven-runtime", "name": "runtime", "version": "1.2.0", "type": "library", "group": "org.example", "ecosystem": "Maven"},
            ],
            "edges": [
                {"from": "sha256:app", "to": "sha256:runtime"},
                {"from": "sha256:app", "to": "sha256:lodash"},
            ],
            "nodes_truncated": False,
            "edges_truncated": False,
        }
        try:
            with Session(engine) as db:
                db.add(User(id="github-card-user", subject="github-card-user", email=None, display_name="GitHub Card User", role="Admin"))
                db.add(Workspace(id="github-card-workspace", name="GitHub Card Workspace", slug="github-card-workspace"))
                db.flush()
                project = Project(id="github-card-project", workspace_id="github-card-workspace", name="EngOS", slug="engos")
                connection = IntegrationConnection(
                    id="github-card-connection", workspace_id="github-card-workspace", project_id=project.id,
                    created_by="github-card-user", provider="github", external_account_id="example",
                    external_account_name="example", auth_type="personal_access_token", credential_ciphertext="encrypted",
                    settings={}, status="connected",
                )
                db.add_all([project, connection])
                db.flush()
                resource = IntegrationResource(
                    id="github-card-resource", connection_id=connection.id, resource_type="repository",
                    external_id="example/engos", name="EngOS", selected=True, metadata_json={},
                )
                run = IntegrationSyncRun(
                    id="github-card-run", connection_id=connection.id, status="completed", records_seen=1,
                    records_saved=1, cursor={}, started_at=now - timedelta(minutes=1), completed_at=now,
                )
                source = SourceRecord(
                    id="github-card-graph", workspace_id="github-card-workspace", project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="github_dependency_graph",
                    external_id="example/engos", title="GitHub dependency graph · example/engos",
                    external_url="https://github.com/example/engos/network/dependencies",
                    payload={"source": "github", "status": "completed", "dependency_graph": graph},
                    source_updated_at=now, ingested_at=now,
                )
                db.add_all([resource, run, source])
                db.flush()

                result = _metric_value(db, project, "Dependency Map", [source], [])

                self.assertEqual("6", result["metric"]["value"])
                self.assertEqual("selected_github_dependency_graphs", result["provenance"]["source"])
                self.assertIn({"label": "Dependency relationships", "value": "2"}, result["details"])
                self.assertIn({"label": "engos-app@1.0.0 depends on runtime@2.0.0", "value": "Declared by GitHub Dependency Graph"}, result["details"])
                self.assertEqual(6, len(result["dependency_analysis"]["projects"][0]["nodes"]))

                for sbom_title in ("SBOM Management", "SBOM Integrity"):
                    sbom_card = _metric_value(db, project, sbom_title, [source], [])
                    self.assertEqual("6", sbom_card["metric"]["value"])
                    self.assertEqual("selected_github_sbom_components", sbom_card["provenance"]["source"])
                    self.assertIn({"label": "Format", "value": "SPDX (GitHub Dependency Graph)"}, sbom_card["details"])
                source.payload = {**source.payload, "status": "pending"}
                db.flush()
                self.assertEqual("N/A", _metric_value(db, project, "SBOM Management", [source], [])["metric"]["value"])
                source.payload = {**source.payload, "status": "completed", "dependency_graph": {**graph, "nodes_truncated": True}}
                db.flush()
                self.assertEqual("N/A", _metric_value(db, project, "SBOM Management", [source], [])["metric"]["value"])
                source.payload = {**source.payload, "dependency_graph": graph}
                source.ingested_at = now - timedelta(minutes=2)
                db.flush()
                self.assertEqual("N/A", _metric_value(db, project, "SBOM Management", [source], [])["metric"]["value"])
                source.ingested_at = now
                db.flush()

                dependabot_marker = SourceRecord(
                    id="github-card-dependabot-marker", workspace_id="github-card-workspace", project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="github_dependabot_alert_sync",
                    external_id="example/engos", title="Dependabot inventory",
                    payload={
                        "source": "github_dependabot", "status": "completed",
                        "alert_ids": ["dependabot:77", "dependabot:78", "dependabot:79", "dependabot:80", "dependabot:81"],
                        "alert_inventory_complete": True, "alerts_seen": 5,
                    },
                    source_updated_at=now, ingested_at=now,
                )
                dependabot_rows = [
                    SourceRecord(
                        id="github-card-dependabot-77", workspace_id="github-card-workspace", project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                        external_id="dependabot:77", title="Dependabot advisory · runtime",
                        payload={
                            "source": "github_dependabot", "state": "open", "severity": "high",
                            "package_ecosystem": "pip", "package_name": "runtime",
                            "vulnerable_version_range": ">=2.0.0, <2.1.0", "first_patched_version": "2.1.0",
                        },
                        source_updated_at=now, ingested_at=now,
                    ),
                    SourceRecord(
                        id="github-card-dependabot-78", workspace_id="github-card-workspace", project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                        external_id="dependabot:78", title="Dependabot advisory · lodash",
                        payload={
                            "source": "github_dependabot", "state": "open", "severity": "medium",
                            "package_ecosystem": "npm", "package_name": "lodash",
                            "vulnerable_version_range": "< 4.17.21", "first_patched_version": "4.17.21",
                        },
                        source_updated_at=now, ingested_at=now,
                    ),
                    SourceRecord(
                        id="github-card-dependabot-79", workspace_id="github-card-workspace", project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                        external_id="dependabot:79", title="Dependabot advisory · Go module",
                        payload={
                            "source": "github_dependabot", "state": "open", "severity": "high",
                            "package_ecosystem": "go", "package_name": "github.com/Example/Module",
                            "vulnerable_version_range": "< v0.52.0", "first_patched_version": "v0.52.0",
                        },
                        source_updated_at=now, ingested_at=now,
                    ),
                    SourceRecord(
                        id="github-card-dependabot-80", workspace_id="github-card-workspace", project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                        external_id="dependabot:80", title="Dependabot advisory · Rust crate",
                        payload={
                            "source": "github_dependabot", "state": "open", "severity": "moderate",
                            "package_ecosystem": "rust", "package_name": "serde",
                            "vulnerable_version_range": ">= 1.0.0, < 1.1.0", "first_patched_version": None,
                        },
                        source_updated_at=now, ingested_at=now,
                    ),
                    SourceRecord(
                        id="github-card-dependabot-81", workspace_id="github-card-workspace", project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="security_finding",
                        external_id="dependabot:81", title="Dependabot advisory · Maven module",
                        payload={
                            "source": "github_dependabot", "state": "open", "severity": "high",
                            "package_ecosystem": "maven", "package_name": "org.example:runtime",
                            "vulnerable_version_range": "[1.2,1.3.0)", "first_patched_version": "1.3.0",
                        },
                        source_updated_at=now, ingested_at=now,
                    ),
                ]
                db.add_all([dependabot_marker, *dependabot_rows])
                db.flush()
                security = _metric_value(db, project, "Security Findings", [source, dependabot_marker, *dependabot_rows], [])
                self.assertEqual("5", security["metric"]["value"])
                self.assertEqual("selected_github_dependabot_alerts", security["provenance"]["source"])
                self.assertIn({"label": "Open alerts with package present in dependency graph", "value": "5"}, security["details"])
                self.assertIn({"label": "Confirmed vulnerable-range matches in repository inventory", "value": "5"}, security["details"])
                self.assertIn({"label": "Open alerts needing version review", "value": "0"}, security["details"])
                self.assertIn({"label": "Open alerts with provider-reported first patched version", "value": "4"}, security["details"])
                patched_detail = next(detail for detail in security["details"] if detail.get("label") == "Provider-reported first patched versions")
                self.assertIn("org.example:runtime: 1.3.0", patched_detail["value"])
                self.assertTrue(any(detail.get("label") == "Remediation evidence boundary" for detail in security["details"]))
                self.assertIn({
                    "label": "Version comparison coverage",
                    "value": "PyPI/pip (PEP 440), npm (npm semver), bounded numeric Maven ranges, Go/Rust stable comparators; pre-releases, other ecosystems, and unconfirmed ranges require review",
                }, security["details"])
                self.assertIn("Repository inventory range matches: 5", security["status_line"])
                self.assertIn("open alerts needing version review: 0", security["status_line"])
                workspace_security = _workspace_metric_value(db, db.get(Workspace, "github-card-workspace"), "Security Findings")
                self.assertIn({
                    "label": "Confirmed vulnerable-range matches in repository inventory", "value": "5",
                }, workspace_security["details"])
                self.assertIn({
                    "label": "Open alerts with provider-reported first patched version", "value": "4",
                }, workspace_security["details"])

                source.payload = {
                    "source": "github", "status": "pending", "report_id": "4bab1a7e-da63-4828-9488-44e0e01a7c1b",
                    "availability_reason": "GitHub is still preparing this repository dependency graph; sync again shortly.",
                }
                source.ingested_at = now + timedelta(seconds=1)
                db.flush()
                pending = _metric_value(db, project, "Dependency Map", [source], [])
                self.assertEqual("N/A", pending["metric"]["value"])
                self.assertIn("still preparing", pending["provenance"]["reason"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_dependency_map_reports_github_graph_change_history_and_na_before_tracking(self) -> None:
        from app.dependency_graph_history import carry_dependency_graph_history
        from app.project_card_metrics import _dependency_graph_snapshot

        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)

        def graph_payload(*packages):
            return {"source": "github", "status": "completed", "dependency_graph": {
                "schema_version": 1, "node_count": len(packages), "edge_count": 0, "relationships_declared": True,
                "nodes": [{"id": f"sha256:n{index}", "name": name, "version": version, "type": "library", "group": "", "ecosystem": "npm"}
                          for index, (name, version) in enumerate(packages)],
                "edges": [], "nodes_truncated": False, "edges_truncated": False}}

        try:
            with Session(engine) as db:
                db.add(User(id="history-user", subject="history-user", email=None, display_name="History User", role="Admin"))
                db.add(Workspace(id="history-workspace", name="History Workspace", slug="history-workspace"))
                db.flush()
                project = Project(id="history-project", workspace_id="history-workspace", name="EngOS", slug="engos")
                connection = IntegrationConnection(
                    id="history-connection", workspace_id="history-workspace", project_id=project.id,
                    created_by="history-user", provider="github", external_account_id="example",
                    external_account_name="example", auth_type="personal_access_token", credential_ciphertext="encrypted",
                    settings={}, status="connected",
                )
                db.add_all([project, connection])
                db.flush()
                resource = IntegrationResource(
                    id="history-resource", connection_id=connection.id, resource_type="repository",
                    external_id="example/engos", name="EngOS", selected=True, metadata_json={},
                )
                run = IntegrationSyncRun(
                    id="history-run", connection_id=connection.id, status="completed", records_seen=1,
                    records_saved=1, cursor={}, started_at=now - timedelta(minutes=1), completed_at=now,
                )
                legacy = graph_payload(("react", "18.3.1"), ("left-pad", "1.0.0"))
                source = SourceRecord(
                    id="history-graph", workspace_id="history-workspace", project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="github_dependency_graph",
                    external_id="example/engos", title="GitHub dependency graph · example/engos",
                    payload=legacy, source_updated_at=now, ingested_at=now,
                )
                db.add_all([resource, run, source])
                db.flush()

                untracked = _metric_value(db, project, "Dependency Map", [source], [])
                self.assertEqual("2", untracked["metric"]["value"])
                self.assertIn({
                    "label": "Dependency change history",
                    "value": "N/A · tracking starts after the next completed GitHub sync of each selected repository",
                }, untracked["details"])
                self.assertEqual(["example/engos"], untracked["dependency_change_history"]["untracked_repositories"])

                current = graph_payload(("react", "19.0.0"), ("vite", "7.0.0"))
                source.payload = carry_dependency_graph_history(
                    legacy, _dependency_graph_snapshot(legacy), now - timedelta(days=1),
                    current, _dependency_graph_snapshot(current), now,
                )
                db.flush()
                result = _metric_value(db, project, "Dependency Map", [source], [])

                self.assertEqual("2", result["metric"]["value"])
                self.assertIn({"label": "Recorded dependency changes", "value": "1 across 1 sync comparisons"}, result["details"])
                self.assertIn({
                    "label": f"example/engos latest change ({now.date().isoformat()})",
                    "value": "1 added, 1 removed, 1 version changes",
                }, result["details"])
                self.assertIn({"label": "Added: vite (npm)", "value": "Observed between GitHub syncs"}, result["details"])
                self.assertIn({"label": "Removed: left-pad (npm)", "value": "Observed between GitHub syncs"}, result["details"])
                self.assertIn({"label": "Version changed: react (npm) 18.3.1 → 19.0.0", "value": "Observed between GitHub syncs"}, result["details"])
                repositories = result["dependency_change_history"]["repositories"]
                self.assertEqual("example/engos", repositories[0]["repository"])
                self.assertEqual(1, len(repositories[0]["entries"]))

                artifact = SimpleNamespace(kind="sbom_component", artifact_format="cyclonedx", file_name="bom.json",
                    created_at=now, summary_json=graph_payload(("react", "19.0.0")))
                uploaded = _metric_value(None, SimpleNamespace(id="upload-only"), "Dependency Map", [], [artifact])
                self.assertNotIn("dependency_change_history", uploaded)
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_workspace_dependency_map_prefers_github_graph_and_uses_upload_for_other_projects(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__,
            SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="workspace-graph-user", display_name="Workspace Graph User", role="Admin")
        now = datetime.now(timezone.utc)
        github_graph = {
            "schema_version": 1, "node_count": 1, "edge_count": 0, "relationships_declared": True,
            "nodes": [{"id": "sha256:github-lib", "name": "shared-lib", "version": "1.0.0", "type": "library", "group": "", "ecosystem": "npm"}],
            "edges": [], "nodes_truncated": False, "edges_truncated": False,
        }
        upload_graph = {
            "schema_version": 1, "node_count": 1, "edge_count": 0, "relationships_declared": True,
            "nodes": [{"id": "sha256:upload-lib", "name": "shared-lib", "version": "1.0.0", "type": "library", "group": "", "ecosystem": "npm"}],
            "edges": [], "nodes_truncated": False, "edges_truncated": False,
        }
        foreign_graph = {
            "schema_version": 1, "node_count": 1, "edge_count": 0, "relationships_declared": True,
            "nodes": [{"id": "sha256:foreign-lib", "name": "foreign-only", "version": "9.0", "type": "library", "group": "", "ecosystem": "npm"}],
            "edges": [], "nodes_truncated": False, "edges_truncated": False,
        }
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="workspace-graph-user", subject=principal.subject, email=None, display_name=principal.display_name, role="Admin"),
                    Workspace(id="workspace-graph-scope", name="Graph Workspace", slug="graph-workspace"),
                    Workspace(id="workspace-graph-foreign", name="Foreign Graph Workspace", slug="foreign-graph-workspace"),
                ])
                db.flush()
                db.add_all([
                    Project(id="workspace-graph-github-project", workspace_id="workspace-graph-scope", name="Connected Repo", slug="connected-repo"),
                    Project(id="workspace-graph-upload-project", workspace_id="workspace-graph-scope", name="Uploaded Project", slug="uploaded-project"),
                    Project(id="workspace-graph-foreign-project", workspace_id="workspace-graph-foreign", name="Foreign Project", slug="foreign-project"),
                    WorkspaceMembership(id="workspace-graph-membership", workspace_id="workspace-graph-scope", user_id="workspace-graph-user", role="Admin"),
                ])
                db.flush()
                connection = IntegrationConnection(
                    id="workspace-graph-connection", workspace_id="workspace-graph-scope", project_id="workspace-graph-github-project",
                    created_by="workspace-graph-user", provider="github", external_account_id="example", external_account_name="example",
                    auth_type="personal_access_token", credential_ciphertext="encrypted", settings={}, status="connected",
                )
                db.add(connection)
                db.flush()
                resource = IntegrationResource(
                    id="workspace-graph-resource", connection_id=connection.id, resource_type="repository", external_id="example/connected-repo",
                    name="Connected Repo", selected=True, metadata_json={},
                )
                run = IntegrationSyncRun(
                    id="workspace-graph-run", connection_id=connection.id, status="completed", records_seen=1, records_saved=1,
                    cursor={}, started_at=now - timedelta(minutes=1), completed_at=now,
                )
                source = SourceRecord(
                    id="workspace-graph-source", workspace_id="workspace-graph-scope", project_id="workspace-graph-github-project",
                    connection_id=connection.id, resource_id=resource.id, object_type="github_dependency_graph", external_id="example/connected-repo",
                    title="GitHub dependency graph", external_url="https://github.com/example/connected-repo/network/dependencies",
                    payload={"source": "github", "status": "completed", "dependency_graph": github_graph},
                    source_updated_at=now, ingested_at=now,
                )
                db.add_all([resource, run, source])
                db.flush()
                db.add_all([
                    EvidenceArtifact(
                        id="workspace-graph-upload", workspace_id="workspace-graph-scope", project_id="workspace-graph-upload-project",
                        uploaded_by="workspace-graph-user", artifact_format="spdx", kind="sbom_component", file_name="uploaded-project.spdx.json",
                        sha256="a" * 64, byte_size=100, summary_json={"dependency_graph": upload_graph}, created_at=now,
                    ),
                    EvidenceArtifact(
                        id="workspace-graph-foreign-upload", workspace_id="workspace-graph-foreign", project_id="workspace-graph-foreign-project",
                        uploaded_by="workspace-graph-user", artifact_format="spdx", kind="sbom_component", file_name="foreign.spdx.json",
                        sha256="b" * 64, byte_size=100, summary_json={"dependency_graph": foreign_graph}, created_at=now,
                    ),
                ])
                db.flush()

                response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id=None, workspace_id="workspace-graph-scope", view="insights", role="Admin",
                        card_titles=["Cross-Project Dependency Map"],
                    ),
                    principal,
                    db,
                )

                result = response["cards"][0]
                self.assertEqual("1", result["metric"]["value"])
                self.assertEqual("workspace_github_and_uploaded_dependency_graphs", result["provenance"]["source"])
                self.assertIn({"label": "Shared shared-lib@1.0.0", "value": "Connected Repo, Uploaded Project"}, result["details"])
                self.assertEqual({"Connected Repo", "Uploaded Project"}, {item["name"] for item in result["dependency_analysis"]["projects"]})
                self.assertNotIn("foreign-only", str(response))
                db.get(Project, "workspace-graph-github-project").name = "Shared name"
                db.get(Project, "workspace-graph-upload-project").name = "Shared name"
                db.flush()
                duplicate_names = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="workspace-graph-scope", view="insights", role="Admin", card_titles=["Cross-Project Dependency Map"]),
                    principal, db,
                )["cards"][0]
                self.assertEqual("1", duplicate_names["metric"]["value"])
                self.assertIn({"label": "Shared shared-lib@1.0.0", "value": "Shared name (connected-repo), Shared name (uploaded-project)"}, duplicate_names["details"])
                self.assertEqual({"Shared name (connected-repo)", "Shared name (uploaded-project)"}, {item["name"] for item in duplicate_names["dependency_analysis"]["projects"]})
                self.assertEqual("shared package identities", duplicate_names["metric"]["label"])
                db.add(Project(id="workspace-graph-missing-project", workspace_id="workspace-graph-scope", name="Missing graph", slug="missing-graph"))
                db.flush()
                partial = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="workspace-graph-scope", view="insights", role="Admin", card_titles=["Cross-Project Dependency Map"]), principal, db,
                )["cards"][0]
                self.assertEqual("1", partial["metric"]["value"])
                self.assertEqual("observed shared package identities (partial)", partial["metric"]["label"])
                self.assertIn("2 of 3", partial["status_line"])
                self.assertIn("lower bound", partial["status_line"])
                db.delete(db.get(Project, "workspace-graph-missing-project"))
                upload = db.get(EvidenceArtifact, "workspace-graph-upload")
                upload.summary_json = {"dependency_graph": {**upload_graph, "nodes_truncated": True}}
                db.flush()
                truncated = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="workspace-graph-scope", view="insights", role="Admin", card_titles=["Cross-Project Dependency Map"]), principal, db,
                )["cards"][0]
                self.assertEqual("observed shared package identities (partial)", truncated["metric"]["label"])
                self.assertIn("truncated", truncated["status_line"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_release_timeline_uses_synced_provider_releases_and_upcoming_requires_a_planned_date(self) -> None:
        project = SimpleNamespace(id="project-releases")
        release = SimpleNamespace(
            object_type="release",
            external_id="123",
            resource_id="github-resource",
            title="EngOS 2.1",
            source_created_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
            payload={
                "source": "github",
                "tag_name": "v2.1.0",
                "draft": False,
                "prerelease": True,
                "published_at": "2026-09-30T10:00:00+00:00",
            },
        )
        sync = SimpleNamespace(
            object_type="release_sync",
            external_id="example/engos",
            resource_id="github-resource",
            payload={"source": "github", "status": "completed", "inventory_complete": True, "release_ids": ["123"], "records_seen": 1},
        )
        scheduled = SimpleNamespace(
            object_type="release",
            external_id="41",
            resource_id="jira-resource",
            title="EngOS 2.2",
            payload={"source": "jira", "released": False, "tag_name": "v2.2.0", "planned_at": "2099-04-10T00:00:00+00:00"},
        )
        jira_sync = SimpleNamespace(
            object_type="release_sync",
            external_id="ENG",
            resource_id="jira-resource",
            payload={"source": "jira", "status": "completed", "inventory_complete": True, "release_ids": ["41"], "records_seen": 1},
        )

        timeline = _metric_value(None, project, "Release Timeline", [release, sync])
        self.assertEqual("1", timeline["metric"]["value"])
        self.assertEqual("selected_complete_provider_release_records", timeline["provenance"]["source"])
        self.assertIn({"label": "v2.1.0", "value": "Published 2026-09-30T10:00:00+00:00 · prerelease"}, timeline["details"])

        active_releases = _metric_value(None, project, "Active Releases", [release, sync])
        self.assertEqual("1", active_releases["metric"]["value"])
        self.assertEqual("synchronized release records", active_releases["metric"]["label"])
        self.assertEqual("selected_complete_provider_release_records", active_releases["provenance"]["source"])
        self.assertEqual(timeline["details"], active_releases["details"])
        self.assertIn("does not measure deployments", active_releases["description"].casefold())

        status = _metric_value(None, project, "Release Status", [release, sync])
        self.assertEqual(timeline["metric"], status["metric"])
        self.assertEqual(timeline["details"], status["details"])
        self.assertEqual(timeline["provenance"]["source"], status["provenance"]["source"])
        delivery = _metric_value(None, project, "Delivery Status", [release, sync])
        self.assertEqual("N/A", delivery["metric"]["value"])
        self.assertIn({"label": "Release inventory", "value": "1 synchronized release records"}, delivery["details"])
        self.assertIn({"label": "Deployment state", "value": "N/A · release inventory does not establish deployment state"}, delivery["details"])
        self.assertIn("Sprint Progress", delivery["provenance"]["reason"])

        upcoming = _metric_value(None, project, "Upcoming Releases", [release, sync, scheduled, jira_sync])
        release_plan = _metric_value(None, project, "Release Plan", [release, sync, scheduled, jira_sync])
        self.assertEqual("1", upcoming["metric"]["value"])
        self.assertEqual("explicitly scheduled future releases", upcoming["metric"]["label"])
        self.assertIn({"label": "v2.2.0", "value": "2099-04-10T00:00:00+00:00"}, upcoming["details"])
        self.assertEqual(upcoming["metric"], release_plan["metric"])
        self.assertEqual(upcoming["details"], release_plan["details"])
        self.assertEqual(upcoming["provenance"]["source"], release_plan["provenance"]["source"])

        jira_timeline = _metric_value(None, project, "Release Timeline", [scheduled, jira_sync])
        self.assertEqual("1", jira_timeline["metric"]["value"])
        self.assertIn({"label": "v2.2.0", "value": "Planned 2099-04-10"}, jira_timeline["details"])

        failed_scheduled = SimpleNamespace(
            object_type="release", external_id="42", resource_id="failed-jira-resource", title="Stale Jira plan",
            payload={"source": "jira", "released": False, "planned_at": "2099-04-10T00:00:00+00:00"},
        )
        failed_sync = SimpleNamespace(
            object_type="release_sync", external_id="ENG", resource_id="failed-jira-resource",
            payload={"source": "jira", "status": "unavailable", "error_code": "invalid_credentials"},
        )
        no_schedule = _metric_value(None, project, "Upcoming Releases", [release, sync, failed_scheduled, failed_sync])
        self.assertEqual("N/A", no_schedule["metric"]["value"])
        self.assertIn("incomplete", no_schedule["provenance"]["reason"].casefold())

        no_sync = _metric_value(None, project, "Release Timeline", [release])
        self.assertEqual("N/A", no_sync["metric"]["value"])
        self.assertIn("select", no_sync["provenance"]["reason"].casefold())
        status_without_sync = _metric_value(None, project, "Release Status", [release])
        self.assertEqual("N/A", status_without_sync["metric"]["value"])
        self.assertIn("select", status_without_sync["provenance"]["reason"].casefold())

    def test_sdlc_cycle_time_uses_latest_completed_cycle_per_work_item(self) -> None:
        project = SimpleNamespace(id="project-cycle-time")
        resource_id = "jira-cycle-resource"
        rows = [SimpleNamespace(
            object_type="work_item_history_sync",
            external_id="ENG",
            resource_id=resource_id,
            payload={"source": "jira", "status": "completed", "events_seen": 6, "issues_seen": 2},
        )]

        def transition(issue: str, event: str, day: int, from_status: str, to_status: str) -> None:
            changed_at = datetime(2026, 9, day, 8, 0, tzinfo=timezone.utc)
            rows.append(SimpleNamespace(
                object_type="work_item_transition",
                external_id=event,
                resource_id=resource_id,
                title=f"{issue} status change",
                payload={"source": "jira", "work_item_id": issue, "from_status": from_status, "to_status": to_status},
                source_created_at=changed_at,
                source_updated_at=changed_at,
            ))

        transition("ENG-101", "101-start", 1, "To Do", "In Progress")
        transition("ENG-101", "101-first-done", 3, "In Progress", "Done")
        transition("ENG-101", "101-reopened", 5, "Done", "In Progress")
        transition("ENG-101", "101-final-done", 6, "In Progress", "Closed")
        transition("ENG-102", "102-start", 1, "New", "Active")
        transition("ENG-102", "102-done", 4, "Active", "Resolved")

        result = _metric_value(None, project, "SDLC Velocity", rows)
        cycle_time = _metric_value(None, project, "Cycle Time", rows)

        self.assertEqual("2.0d", result["metric"]["value"])
        self.assertEqual("N/A", cycle_time["metric"]["value"])
        self.assertEqual("mapped", cycle_time["provenance"]["mapping_status"])
        self.assertIn("database-backed selected github deployment inventory", cycle_time["description"].casefold())
        self.assertEqual("average cycle time", result["metric"]["label"])
        self.assertIn({"label": "Completed work items", "value": "2"}, result["details"])
        self.assertIn({"label": "ENG-101", "value": "1.0d"}, result["details"])
        self.assertIn({"label": "ENG-102", "value": "3.0d"}, result["details"])
        self.assertEqual("selected_work_item_status_history", result["provenance"]["source"])

    def test_sdlc_cycle_time_displays_short_nonzero_cycles_without_rounding_to_zero_days(self) -> None:
        project = SimpleNamespace(id="project-short-cycle")
        resource_id = "jira-short-cycle"
        start = datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc)
        mapping = {resource_id: {"in progress": "development", "done": "done"}}
        for seconds, expected in [(0.05, "<0.1s"), (45, "45.0s"), (600, "10.0m"), (7200, "2.0h")]:
            with self.subTest(seconds=seconds):
                rows = [SimpleNamespace(object_type="work_item_history_sync", external_id="ENG", resource_id=resource_id,
                                        payload={"source": "jira", "status": "completed", "events_seen": 2, "issues_seen": 1})]
                for suffix, changed_at, from_status, to_status in [
                    ("start", start, "To Do", "In Progress"),
                    ("done", start + timedelta(seconds=seconds), "In Progress", "Done"),
                ]:
                    rows.append(SimpleNamespace(object_type="work_item_transition", external_id=suffix, resource_id=resource_id,
                                                title="ENG-1 status change", source_created_at=changed_at, source_updated_at=changed_at,
                                                payload={"source": "jira", "work_item_id": "ENG-1", "from_status": from_status, "to_status": to_status}))
                with patch("app.project_card_metrics._configured_workflow_phase_statuses", return_value=mapping):
                    result = _metric_value(None, project, "SDLC Velocity", rows)
                self.assertEqual(expected, result["metric"]["value"])
                self.assertIn({"label": "Development", "value": expected}, result["details"])
                self.assertIn({"label": "ENG-1", "value": expected}, result["details"])

    def test_release_cycle_time_uses_github_committer_to_production_finish_intervals(self) -> None:
        attempts = [
            SimpleNamespace(payload={
                "source": "github", "status": "success", "production_environment": True,
                "outcome_observed": True,
                "operation_kind": "task", "operation_name": "Deploy-Hotfix",
                "revision": "a" * 40, "revision_committed_at": "2026-09-30T08:00:00+00:00",
                "finished_at": "2026-09-30T08:04:00+00:00",
            }, resource_id="github-repository-1"),
            SimpleNamespace(payload={
                "source": "github", "status": "success", "production_environment": True,
                "outcome_observed": True,
                "operation_kind": "task", "operation_name": "Deploy-Hotfix-Canary",
                "revision": "b" * 40, "revision_committed_at": "2026-09-30T07:00:00+00:00",
                "finished_at": "2026-09-30T07:08:00+00:00",
            }, resource_id="github-repository-1"),
            SimpleNamespace(payload={
                "source": "github", "status": "success", "production_environment": False,
                "outcome_observed": True,
                "revision": "c" * 40, "revision_committed_at": None, "finished_at": "2026-09-30T09:30:00+00:00",
            }),
            SimpleNamespace(payload={
                "source": "github", "status": "failed", "production_environment": True,
                "outcome_observed": True,
                "revision": "d" * 40, "revision_committed_at": None, "finished_at": "2026-09-30T09:45:00+00:00",
            }),
        ]
        project = SimpleNamespace(id="release-cycle-project", workspace_id="release-cycle-workspace")
        inventory = patch(
            "app.project_card_metrics._current_provider_deployment_attempt_inventory",
            return_value=(attempts, None, 1),
        )
        mappings = patch("app.project_card_metrics._current_github_hotfix_task_mappings", return_value=({}, None))
        with inventory as current_inventory, mappings:
            result = _metric_value(
                Mock(), project, "Cycle Time", [], workspace_scope_id="release-cycle-workspace",
            )

        self.assertEqual({"value": "6.0 min", "label": "average code-to-production"}, result["metric"])
        self.assertEqual(
            [
                {"label": "Code to Prod", "value": "6.0 min · 2 production deployments"},
                {"label": "Hotfix", "value": "N/A · exact deployment task classification is not configured"},
            ],
            result["details"],
        )
        self.assertEqual("selected_github_production_deployment_commit_intervals", result["provenance"]["source"])
        self.assertEqual("mapped", result["provenance"]["mapping_status"])
        self.assertTrue(current_inventory.call_args.kwargs["require_outcomes"])
        self.assertTrue(current_inventory.call_args.kwargs["require_production_commit_times"])

        attempts[0].payload = {**attempts[0].payload, "revision_committed_at": None}
        with patch(
            "app.project_card_metrics._current_provider_deployment_attempt_inventory",
            return_value=(attempts, None, 1),
        ), patch("app.project_card_metrics._current_github_hotfix_task_mappings", return_value=({}, None)):
            missing_timestamp = _metric_value(Mock(), project, "Cycle Time", [])
        self.assertEqual("N/A", missing_timestamp["metric"]["value"])
        self.assertIn("committer timestamp", missing_timestamp["description"].casefold())
        self.assertTrue(missing_timestamp["details"][0]["value"].startswith("N/A"))
        self.assertEqual(
            "N/A · exact deployment task classification is not configured",
            missing_timestamp["details"][1]["value"],
        )

    def test_release_cycle_time_classifies_only_exact_mapped_hotfix_tasks(self) -> None:
        repository_id = "github-repository-1"
        attempts = [
            SimpleNamespace(resource_id=repository_id, payload={
                "source": "github", "status": "success", "production_environment": True,
                "transient_environment": False, "outcome_observed": True,
                "operation_kind": "task", "operation_name": "Deploy-Hotfix",
                "revision": "a" * 40, "revision_committed_at": "2026-09-30T08:00:00+00:00",
                "finished_at": "2026-09-30T08:04:00+00:00",
            }),
            SimpleNamespace(resource_id=repository_id, payload={
                "source": "github", "status": "success", "production_environment": True,
                "transient_environment": False, "outcome_observed": True,
                "operation_kind": "task", "operation_name": "deploy-hotfix-canary",
                "revision": "b" * 40, "revision_committed_at": "2026-09-30T07:00:00+00:00",
                "finished_at": "2026-09-30T07:08:00+00:00",
            }),
        ]
        inventory = patch(
            "app.project_card_metrics._current_provider_deployment_attempt_inventory",
            side_effect=[(attempts, None, 1), (attempts, None, 1)],
        )
        mappings = patch(
            "app.project_card_metrics._current_github_hotfix_task_mappings",
            return_value=({repository_id: {"deploy-hotfix"}}, None),
        )
        with inventory as current_inventory, mappings:
            result = _metric_value(
                Mock(), SimpleNamespace(id="release-cycle-project"), "Cycle Time", [],
            )

        self.assertEqual("6.0 min", result["metric"]["value"])
        self.assertEqual("4.0 min · 1 production hotfix deployment", result["details"][1]["value"])
        self.assertEqual(2, current_inventory.call_count)
        self.assertTrue(current_inventory.call_args_list[1].kwargs["require_rollback_operation_metadata"])

    def test_release_cycle_time_keeps_code_to_prod_when_hotfix_task_inventory_is_incomplete(self) -> None:
        attempt = SimpleNamespace(resource_id="github-repository-1", payload={
            "source": "github", "status": "success", "production_environment": True,
            "transient_environment": False, "outcome_observed": True,
            "operation_kind": "task", "operation_name": "Deploy-Hotfix",
            "revision": "a" * 40, "revision_committed_at": "2026-09-30T08:00:00+00:00",
            "finished_at": "2026-09-30T08:04:00+00:00",
        })
        with patch(
            "app.project_card_metrics._current_provider_deployment_attempt_inventory",
            side_effect=[
                ([attempt], None, 1),
                ([], "A selected GitHub deployment inventory has incomplete task metadata; sync again before calculating this card.", 0),
            ],
        ), patch(
            "app.project_card_metrics._current_github_hotfix_task_mappings",
            return_value=({"github-repository-1": {"deploy-hotfix"}}, None),
        ):
            result = _metric_value(
                Mock(), SimpleNamespace(id="release-cycle-project"), "Cycle Time", [],
            )

        self.assertEqual("4.0 min", result["metric"]["value"])
        self.assertEqual(
            "N/A · A selected GitHub deployment inventory has incomplete task metadata; sync again before calculating this card.",
            result["details"][1]["value"],
        )

    def test_team_velocity_uses_completed_points_from_successfully_synced_closed_sprints(self) -> None:
        resource_id = "jira-board-21"
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [SimpleNamespace(
            object_type="sprint_velocity_sync", external_id="21", resource_id=resource_id,
            payload={"source": "jira", "status": "completed", "sprint_ids": ["21:17", "21:18", "21:19"]},
            source_updated_at=synced_at,
        )]
        for sprint_id, name, points, eligible, state in (
            ("21:17", "Sprint 17", 10.0, True, "closed"),
            ("21:18", "Sprint 18", 20.0, True, "closed"),
            ("21:19", "Sprint 19", 100.0, False, "active"),
        ):
            rows.append(SimpleNamespace(
                object_type="sprint_snapshot", external_id=sprint_id, resource_id=resource_id,
                title=name,
                payload={
                    "source": "jira", "board_id": "21", "state": state,
                    "complete_date": "2026-09-15T00:00:00+00:00", "velocity_eligible": eligible,
                    "membership_complete": True, "issue_count": 3, "estimated_issue_count": 3,
                    "completed_issue_count": 2, "completed_points": points,
                    "estimate_snapshot_basis": "jira_changelog_at_actual_sprint_complete_date",
                    "estimate_snapshot_complete": True,
                    "estimate_field_name": "Story Points",
                },
                source_created_at=synced_at, source_updated_at=synced_at,
            ))

        result = _metric_value(None, SimpleNamespace(id="team-velocity-project"), "Team Velocity", rows)
        trends = _metric_value(None, SimpleNamespace(id="team-velocity-project"), "Velocity Trends", rows)

        self.assertEqual("15.0 SP/sprint", result["metric"]["value"])
        self.assertEqual(result["metric"], trends["metric"])
        self.assertEqual(result["details"], trends["details"])
        self.assertEqual(result["provenance"]["source"], trends["provenance"]["source"])
        self.assertEqual("story points per sprint", result["metric"]["label"])
        self.assertEqual("selected_jira_sprint_membership_and_story_points", result["provenance"]["source"])
        self.assertIn({"label": "Completed sprints", "value": "2"}, result["details"])
        self.assertIn({"label": "Boards covered", "value": "1"}, result["details"])
        self.assertIn({"label": "Last Sprint", "value": "20.0 SP completed"}, result["details"])
        report = result["velocity_analysis"]
        self.assertEqual("SP", report["unit"])
        self.assertEqual([20.0, 10.0], [sample["completed_points"] for sample in report["history"]])
        self.assertEqual(["jira", "jira"], [sample["source"] for sample in report["history"]])
        self.assertEqual("actual sprint completion", report["history"][0]["boundary_basis"])
        self.assertIsNone(report["current"]["carryover_count"])
        self.assertFalse(report["history_truncated"])

        for progress, expected in (
            ({"sprint_count": 0}, "No active sprint / current iteration"),
            ({"sprint_count": 1, "done_mapping_available": True, "items": [{"state": "completed", "estimate": 5, "estimate_unit_code": "SP"}, {"state": "not_started", "estimate": 3, "estimate_unit_code": "SP"}]}, "5.0 SP completed (live)"),
            ({"sprint_count": 1, "done_mapping_available": True, "items": []}, "0.0 SP completed (live)"),
            ({"sprint_count": 2, "done_mapping_available": True, "items": [{"state": "completed", "estimate": 3, "estimate_unit_code": "SP"}, {"state": "completed", "estimate": 2, "estimate_unit_code": "Effort"}, {"state": "not_started", "estimate": 5, "estimate_unit_code": "Effort"}]}, "3.0 SP + 2.0 Effort completed (live)"),
            ({"sprint_count": 1, "done_mapping_available": True, "items": [{"state": "completed", "estimate": 2, "estimate_unit_code": "Effort"}, {"state": "completed", "estimate": None, "estimate_required": False}]}, "2.0 Effort completed (live)"),
            ({"sprint_count": 1, "done_mapping_available": True, "items": [{"state": "completed", "estimate": True, "estimate_unit_code": "SP"}]}, "N/A - Complete current-sprint estimates in the same unit are required; resync after setting estimates."),
            ({"sprint_count": 1, "done_mapping_available": True, "items": [{"state": "completed", "estimate": None}]}, "N/A - Complete current-sprint estimates in the same unit are required; resync after setting estimates."),
            ({"sprint_count": 1, "done_mapping_available": False, "items": [{"state": "unknown"}]}, "N/A - Complete current-sprint state mappings are required."),
        ):
            with self.subTest(current_sprint=expected), patch("app.project_card_metrics._current_sprint_progress_inventory", return_value=(progress, None, 1)):
                current = _metric_value(None, SimpleNamespace(id="team-velocity-project"), "Team Velocity", rows)
                self.assertIn({"label": "This Sprint", "value": expected}, current["details"])
                self.assertEqual("15.0 SP/sprint", current["metric"]["value"])
                self.assertEqual(expected, current["velocity_analysis"]["current"]["summary"])
                self.assertEqual(progress["sprint_count"], current["velocity_analysis"]["current"]["sprint_count"])
                if progress.get("done_mapping_available") and progress.get("items"):
                    self.assertEqual(sum(item["state"] == "completed" for item in progress["items"]),
                                     current["velocity_analysis"]["current"]["completed_items"])

    def test_team_velocity_supports_explicit_azure_devops_effort_units(self) -> None:
        resource_id = "ado-team-1"
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="sprint_velocity_sync", external_id="team-1", resource_id=resource_id,
                payload={"source": "azure_devops", "status": "completed", "sprint_ids": ["team-1:iteration-1"]},
                source_updated_at=synced_at,
            ),
            SimpleNamespace(
                object_type="sprint_snapshot", external_id="team-1:iteration-1", resource_id=resource_id,
                title="Iteration 1", payload={
                    "source": "azure_devops", "state": "closed", "complete_date": "2026-09-15T00:00:00+00:00",
                    "velocity_eligible": True, "completed_points": 8.0, "estimate_unit_code": "Effort",
                    "estimate_snapshot_basis": "azure_devops_as_of_scheduled_iteration_finish_date",
                    "estimate_snapshot_complete": True,
                    "estimate_field_name": "Effort", "team_name": "Platform",
                }, source_updated_at=synced_at,
            ),
        ]

        result = _metric_value(None, SimpleNamespace(id="ado-velocity-project"), "Team Velocity", rows)

        self.assertEqual("8.0 Effort/iteration", result["metric"]["value"])
        self.assertEqual("effort per iteration", result["metric"]["label"])
        self.assertEqual("selected_sprint_iteration_membership_and_effort", result["provenance"]["source"])
        self.assertEqual("Effort", result["velocity_analysis"]["unit"])
        self.assertEqual("scheduled iteration finish", result["velocity_analysis"]["history"][0]["boundary_basis"])

    def test_velocity_report_bounds_history_without_changing_mean(self) -> None:
        now = datetime(2026, 10, 2, tzinfo=timezone.utc)
        samples = [(SimpleNamespace(resource_id=str(index), external_id=str(index), title=f"Sprint {index}",
                    payload={"source": "jira", "estimate_unit_code": "SP"}), float(index), now)
                   for index in range(101)]
        with patch("app.project_card_metrics._team_velocity_samples", return_value=(samples, None)):
            result = _metric_value(None, SimpleNamespace(id="bounded-velocity"), "Team Velocity", [])
        self.assertEqual("50.0 SP/sprint", result["metric"]["value"])
        self.assertEqual(100, len(result["velocity_analysis"]["history"]))
        self.assertTrue(result["velocity_analysis"]["history_truncated"])

    def test_team_velocity_rejects_legacy_snapshots_without_historical_estimate_evidence(self) -> None:
        resource_id = "jira-board-legacy"
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="sprint_velocity_sync", external_id="21", resource_id=resource_id,
                payload={"source": "jira", "status": "completed", "sprint_ids": ["21:17"]},
                source_updated_at=synced_at,
            ),
            SimpleNamespace(
                object_type="sprint_snapshot", external_id="21:17", resource_id=resource_id,
                title="Sprint 17", payload={
                    "source": "jira", "state": "closed", "complete_date": "2026-09-15T00:00:00+00:00",
                    "velocity_eligible": True, "completed_points": 8.0,
                }, source_updated_at=synced_at,
            ),
        ]

        result = _metric_value(None, SimpleNamespace(id="team-velocity-project"), "Team Velocity", rows)

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("historical estimate", result["provenance"]["reason"].casefold())

    def test_azure_pipeline_test_runs_feed_execution_and_explicit_flaky_cards(self) -> None:
        resource_id = "azure-pipeline-project"
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="azure_pipeline_sync", external_id="project-1", resource_id=resource_id,
                payload={
                    "source": "azure_pipelines", "status": "completed",
                    "build_ids": ["201"], "test_run_ids": ["301"],
                    "build_inventory_complete": True, "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1,
                }, source_updated_at=synced_at,
            ),
            SimpleNamespace(
                object_type="pipeline_run", external_id="201", resource_id=resource_id,
                title="CI_201", payload={"source": "azure_pipelines", "status": "completed", "result": "succeeded"},
                source_updated_at=synced_at,
            ),
            SimpleNamespace(
                object_type="test_result", external_id="301", resource_id=resource_id,
                title="unit-tests", payload={
                    "source": "azure_pipelines", "state": "completed", "automated": True,
                    "tests": 3, "passed": 2, "failed": 1,
                    "explicit_flaky_count": 1, "flaky_metadata_available": True, "flaky_statistics_validation_version": 1,
                }, source_updated_at=synced_at,
            ),
        ]

        executions = _metric_value(None, SimpleNamespace(id="azure-test-project"), "Automated Execution", rows)
        legacy_execution = _metric_value(None, SimpleNamespace(id="azure-test-project"), "Test Execution", rows)
        flaky = _metric_value(None, SimpleNamespace(id="azure-test-project"), "Flaky Test Register", rows)
        legacy_flaky = _metric_value(None, SimpleNamespace(id="azure-test-project"), "Flaky Tests", rows)
        pipeline_runs = _metric_value(None, SimpleNamespace(id="azure-test-project"), "Pipeline Runs", rows)

        self.assertEqual("1", executions["metric"]["value"])
        self.assertEqual("automated test runs", executions["metric"]["label"])
        self.assertEqual("selected_azure_pipelines_automated_test_runs", executions["provenance"]["source"])
        self.assertEqual(executions["metric"], legacy_execution["metric"])
        self.assertEqual(executions["details"], legacy_execution["details"])
        self.assertEqual("1", flaky["metric"]["value"])
        self.assertEqual("azure_pipelines_explicit_flaky_metadata", flaky["provenance"]["source"])
        self.assertEqual(flaky["metric"], legacy_flaky["metric"])
        self.assertEqual(flaky["details"], legacy_flaky["details"])
        self.assertEqual("1", pipeline_runs["metric"]["value"])

    def test_execution_performance_uses_only_complete_current_azure_test_run_durations(self) -> None:
        resource_id = "azure-performance-project"
        synced_at = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="azure_pipeline_sync", external_id="project-1", resource_id=resource_id,
                payload={
                    "source": "azure_pipelines", "status": "completed",
                    "test_run_ids": ["run-1", "run-2", "run-3"],
                    "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1,
                }, source_updated_at=synced_at,
            ),
            *[
                SimpleNamespace(
                    object_type="test_result", external_id=run_id, resource_id=resource_id,
                    title=name,
                    payload={
                        "source": "azure_pipelines", "state": "completed", "automated": True,
                        "summary_complete": True, "duration_seconds": duration,
                    }, source_updated_at=synced_at,
                )
                for run_id, name, duration in (
                    ("run-1", "unit-tests", 120),
                    ("run-2", "api-tests", 240),
                    ("run-3", "ui-e2e", 480),
                )
            ],
        ]

        result = _metric_value(None, SimpleNamespace(id="azure-performance-project"), "Execution Performance", rows)

        self.assertEqual("4.7 min", result["metric"]["value"])
        self.assertEqual("avg suite runtime", result["metric"]["label"])
        self.assertEqual("selected_azure_pipelines_automated_test_run_durations", result["provenance"]["source"])
        self.assertEqual(3, result["provenance"]["record_count"])
        self.assertEqual(
            ["Parallelism", "Slowest suite", "P95 execution"],
            [detail["label"] for detail in result["details"]],
        )
        self.assertIn("N/A", result["details"][0]["value"])
        self.assertEqual("ui-e2e · 8.0 min", result["details"][1]["value"])
        self.assertEqual("8.0 min", result["details"][2]["value"])

        workspace_result = _metric_value(
            None,
            SimpleNamespace(id="azure-performance-workspace", workspace_id="azure-performance-workspace"),
            "Execution Performance",
            rows,
            workspace_scope_id="azure-performance-workspace",
        )
        self.assertEqual(result["metric"], workspace_result["metric"])

        missing_duration = [
            row if row.object_type != "test_result" or row.external_id != "run-2"
            else SimpleNamespace(**{**vars(row), "payload": {**row.payload, "duration_seconds": None}})
            for row in rows
        ]
        unavailable = _metric_value(None, SimpleNamespace(id="azure-performance-project"), "Execution Performance", missing_duration)
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("runtime", unavailable["provenance"]["reason"].casefold())

        incomplete_inventory = [
            SimpleNamespace(
                **{
                    **vars(row),
                    "payload": {**row.payload, "test_run_inventory_complete": False},
                }
            ) if row.object_type == "azure_pipeline_sync" else row
            for row in rows
        ]
        unavailable = _metric_value(None, SimpleNamespace(id="azure-performance-project"), "Execution Performance", incomplete_inventory)
        self.assertEqual("N/A", unavailable["metric"]["value"])

    def test_github_actions_pipeline_runs_use_only_latest_complete_bounded_window(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        stale = SimpleNamespace(
            object_type="pipeline_run", external_id="stale-run", resource_id="github-resource", title="Old run",
            payload={"source": "github_actions", "status": "completed", "conclusion": "success"},
            source_updated_at=datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc),
        )
        current = SimpleNamespace(
            object_type="pipeline_run", external_id="current-run", resource_id="github-resource", title="Latest run",
            payload={"source": "github_actions", "status": "completed", "conclusion": "success"},
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="github_actions_run_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_actions", "status": "completed", "run_ids": ["current-run"],
                "run_window_complete": True, "run_history_complete": True, "runs_seen": 1,
                "provider_total_count": 1,
            },
        )

        result = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Runs", [stale, current, marker])

        self.assertEqual("1", result["metric"]["value"])
        self.assertIn({"label": "Pipeline", "value": "Latest run"}, result["details"])
        self.assertIn({"label": "Scheduled runs", "value": "N/A · trigger metadata missing or unsupported for 1 of 1 observed run(s)"}, result["details"])
        self.assertTrue(next(item["value"] for item in result["details"] if item["label"] == "Test pass rate (Quality Trends)").startswith("N/A"))
        self.assertTrue(next(item["value"] for item in result["details"] if item["label"] == "Average duration").startswith("N/A"))
        self.assertNotIn("Old run", str(result["details"]))

        marker.payload["run_window_complete"] = False
        incomplete = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Runs", [stale, current, marker])
        self.assertEqual("N/A", incomplete["metric"]["value"])

    def test_pipeline_status_details_use_provider_run_status_and_trigger_metadata(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        events = [
            ("run-success", "completed", "success", "schedule"),
            ("run-failure", "completed", "failure", "push"),
            ("run-queued", "queued", None, "workflow_dispatch"),
        ]
        rows = [
            SimpleNamespace(
                object_type="pipeline_run", external_id=run_id, resource_id="github-resource", title=run_id,
                payload={"source": "github_actions", "status": status, "conclusion": conclusion, "event": event},
                source_updated_at=synced_at,
            )
            for run_id, status, conclusion, event in events
        ]
        rows.append(SimpleNamespace(
            object_type="github_actions_run_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_actions", "status": "completed",
                "run_ids": [run_id for run_id, _, _, _ in events],
                "run_window_complete": True, "run_history_complete": True, "runs_seen": len(events),
                "provider_total_count": len(events),
            },
        ))

        result = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Status", rows)
        health = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Health", rows)
        details = {item["label"]: item["value"] for item in result["details"]}

        self.assertEqual(result["metric"], health["metric"])
        self.assertEqual(result["details"], health["details"])
        self.assertEqual(result["provenance"]["source"], health["provenance"]["source"])
        self.assertEqual("3", result["metric"]["value"])
        self.assertEqual("1", details["Scheduled"])
        self.assertEqual("1", details["Triggered"])
        self.assertEqual("1", details["Manual"])
        self.assertEqual("1", details["Passing runs"])
        self.assertEqual("1", details["Failed runs"])
        self.assertEqual("1", details["In-progress runs"])
        self.assertTrue(details["Test pass rate (Quality Trends)"].startswith("N/A"))
        self.assertTrue(details["Gate evaluations"].startswith("N/A"))

    def test_pipeline_run_status_counts_only_active_runs_in_a_complete_inventory(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        events = [
            ("scheduled-active", "in_progress", None, "schedule"),
            ("triggered-active", "queued", None, "push"),
            ("completed-run", "completed", "success", "workflow_dispatch"),
        ]
        rows = [
            SimpleNamespace(
                object_type="pipeline_run", external_id=run_id, resource_id="github-resource", title=run_id,
                payload={"source": "github_actions", "status": status, "conclusion": conclusion, "event": event},
                source_updated_at=synced_at,
            )
            for run_id, status, conclusion, event in events
        ]
        rows.append(SimpleNamespace(
            object_type="github_actions_run_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_actions", "status": "completed",
                "run_ids": [run_id for run_id, _, _, _ in events],
                "run_window_complete": True, "run_history_complete": True, "runs_seen": len(events),
                "provider_total_count": len(events),
            },
        ))

        result = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Run Status", rows)
        details = {item["label"]: item["value"] for item in result["details"]}

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("active runs", result["metric"]["label"])
        self.assertEqual("1", details["Scheduled running"])
        self.assertEqual("1", details["Triggered running"])
        self.assertNotIn("completed-run", str(result["details"]))
        self.assertTrue(details["Test pass rate (Quality Trends)"].startswith("N/A"))
        self.assertEqual("current_selected_active_pipeline_runs", result["provenance"]["source"])

    def test_pipeline_run_status_fails_closed_for_unknown_status_and_reports_measured_zero(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        run = SimpleNamespace(
            object_type="pipeline_run", external_id="run-unknown", resource_id="github-resource", title="Unknown state",
            payload={"source": "github_actions", "status": "custom_provider_state", "event": "push"},
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="github_actions_run_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_actions", "status": "completed", "run_ids": ["run-unknown"],
                "run_window_complete": True, "run_history_complete": True, "runs_seen": 1,
                "provider_total_count": 1,
            },
        )

        unknown = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Run Status", [run, marker])
        self.assertEqual("N/A", unknown["metric"]["value"])
        self.assertIn("status/result is unmapped", unknown["description"])

        completed = SimpleNamespace(
            object_type="pipeline_run", external_id="run-complete", resource_id="github-resource", title="Complete",
            payload={"source": "github_actions", "status": "completed", "conclusion": "success", "event": "push"},
            source_updated_at=synced_at,
        )
        marker.payload["run_ids"] = ["run-complete"]
        measured_zero = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Run Status", [completed, marker])
        self.assertEqual("0", measured_zero["metric"]["value"])

    def test_pipeline_status_does_not_report_zero_for_unmapped_trigger_events(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        run = SimpleNamespace(
            object_type="pipeline_run", external_id="run-unknown-event", resource_id="github-resource", title="Build",
            payload={"source": "github_actions", "status": "completed", "conclusion": "success"},
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="github_actions_run_sync", external_id="example/engos", resource_id="github-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "github_actions", "status": "completed", "run_ids": ["run-unknown-event"],
                "run_window_complete": True, "run_history_complete": True, "runs_seen": 1,
                "provider_total_count": 1,
            },
        )

        result = _metric_value(None, SimpleNamespace(id="github-actions-project"), "Pipeline Status", [run, marker])
        details = {item["label"]: item["value"] for item in result["details"]}

        self.assertTrue(details["Scheduled"].startswith("N/A"))
        self.assertTrue(details["Triggered"].startswith("N/A"))
        self.assertTrue(details["Manual"].startswith("N/A"))

    def test_github_dynamic_runs_have_a_separate_unspecified_trigger_bucket(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        events = ['schedule', 'push', 'workflow_dispatch', 'dynamic']
        rows = [SimpleNamespace(object_type='pipeline_run', external_id=str(index), resource_id='github-resource',
            title='Observed workflow', payload={'source':'github_actions', 'status':'queued', 'event':event},
            source_updated_at=synced_at) for index,event in enumerate(events)]
        rows.append(SimpleNamespace(object_type='github_actions_run_sync', external_id='example/engos',
            resource_id='github-resource', source_updated_at=synced_at, ingested_at=synced_at,
            payload={'source':'github_actions', 'status':'completed', 'run_ids':[str(i) for i in range(4)],
                'run_window_complete':True,'run_history_complete':True,'runs_seen':4,'provider_total_count':4}))
        for title,labels in [
            ('Pipeline Status',['Scheduled','Triggered','Manual','Provider-generated (trigger unspecified)']),
            ('Pipeline Runs',['Scheduled runs','Triggered runs','Manual runs','Provider-generated runs (trigger unspecified)']),
            ('Pipeline Run Status',['Scheduled running','Triggered running','Manual running','Provider-generated running (trigger unspecified)']),
        ]:
            with self.subTest(title=title):
                result=_metric_value(None,SimpleNamespace(id='github-actions-project'),title,rows)
                details={item['label']:item['value'] for item in result['details']}
                self.assertEqual('4',result['metric']['value'])
                self.assertEqual(['1']*4,[details[label] for label in labels])
                rows[3].payload['event']='unknown-future-event'
                unknown=_metric_value(None,SimpleNamespace(id='github-actions-project'),title,rows)
                self.assertTrue(all(next(item['value'] for item in unknown['details'] if item['label']==label).startswith('N/A') for label in labels))
                rows[3].payload['event']='dynamic'
        for row in rows[:4]:
            row.payload.update(status='completed',conclusion='success')
        inactive=_metric_value(None,SimpleNamespace(id='github-actions-project'),'Pipeline Run Status',rows)
        inactive_details={item['label']:item['value'] for item in inactive['details']}
        self.assertEqual('0',inactive['metric']['value'])
        self.assertEqual('0',inactive_details['Manual running'])
        self.assertEqual('0',inactive_details['Provider-generated running (trigger unspecified)'])

    def test_pipeline_status_rejects_an_incomplete_azure_build_inventory(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        run = SimpleNamespace(
            object_type="pipeline_run", external_id="ado-run", resource_id="ado-resource", title="Build",
            payload={"source": "azure_pipelines", "status": "completed", "result": "succeeded", "reason": "schedule"},
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="azure_pipeline_sync", external_id="project", resource_id="ado-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "azure_pipelines", "status": "completed", "build_ids": ["ado-run"],
                "build_inventory_complete": False,
            },
        )

        result = _metric_value(None, SimpleNamespace(id="ado-project"), "Pipeline Status", [run, marker])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("successfully synchronized", result["description"])

    def test_pipeline_runs_average_duration_requires_complete_explicit_samples(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        first = SimpleNamespace(
            object_type="pipeline_run", external_id="101", resource_id="ado-resource", title="CI 101",
            payload={"source": "azure_pipelines", "status": "completed", "result": "succeeded", "duration_seconds": 120},
            source_updated_at=synced_at,
        )
        second = SimpleNamespace(
            object_type="pipeline_run", external_id="102", resource_id="ado-resource", title="CI 102",
            payload={"source": "azure_pipelines", "status": "completed", "result": "failed", "duration_ms": 60_000},
            source_updated_at=synced_at,
        )
        marker = SimpleNamespace(
            object_type="azure_pipeline_sync", external_id="project", resource_id="ado-resource",
            source_updated_at=synced_at, ingested_at=synced_at,
            payload={
                "source": "azure_pipelines", "status": "completed", "build_ids": ["101", "102"],
                "build_inventory_complete": True,
            },
        )
        project = SimpleNamespace(id="ado-project")

        complete = _metric_value(None, project, "Pipeline Runs", [first, second, marker])
        duration = next(item["value"] for item in complete["details"] if item["label"] == "Average duration")
        self.assertEqual("1.5 min across 2 observed runs", duration)

        second.payload.pop("duration_ms")
        partial = _metric_value(None, project, "Pipeline Runs", [first, second, marker])
        duration = next(item["value"] for item in partial["details"] if item["label"] == "Average duration")
        self.assertEqual("N/A · duration available for 1 of 2 observed runs", duration)

    def test_gitlab_pipeline_source_maps_schedule_push_and_ui_manual_events(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="pipeline_run", external_id=f"gitlab-{event}", resource_id="gitlab-resource", title=event,
                payload={"source": "gitlab_ci", "event": event, "status": "success"},
                source_updated_at=synced_at,
            )
            for event in ("schedule", "push", "web")
        ]

        result = _metric_value(None, SimpleNamespace(id="gitlab-project"), "Pipeline Status", rows)
        details = {item["label"]: item["value"] for item in result["details"]}

        self.assertEqual("1", details["Scheduled"])
        self.assertEqual("1", details["Triggered"])
        self.assertEqual("1", details["Manual"])
        self.assertEqual("3", details["Passing runs"])

    def test_circleci_schedule_and_webhook_types_are_mapped_but_api_trigger_is_not_assumed_manual(self) -> None:
        synced_at = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="pipeline_run", external_id=f"circleci-{event}", resource_id="circleci-resource", title=event,
                payload={"source": "circleci", "event": event, "state": "created"},
                source_updated_at=synced_at,
            )
            for event in ("schedule", "webhook")
        ]

        result = _metric_value(None, SimpleNamespace(id="circleci-project"), "Pipeline Status", rows)
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertEqual("1", details["Scheduled"])
        self.assertEqual("1", details["Triggered"])
        self.assertEqual("0", details["Manual"])

        rows.append(SimpleNamespace(
            object_type="pipeline_run", external_id="circleci-api", resource_id="circleci-resource", title="API trigger",
            payload={"source": "circleci", "event": "api", "state": "created"},
            source_updated_at=synced_at,
        ))
        mixed = _metric_value(None, SimpleNamespace(id="circleci-project"), "Pipeline Status", rows)
        mixed_details = {item["label"]: item["value"] for item in mixed["details"]}
        self.assertTrue(mixed_details["Scheduled"].startswith("N/A"))

    def test_latest_empty_azure_pipeline_inventory_does_not_reuse_stale_test_run(self) -> None:
        resource_id = "azure-pipeline-project"
        prior = datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc)
        latest = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="test_result", external_id="301", resource_id=resource_id,
                payload={"source": "azure_pipelines", "tests": 10, "passed": 10, "failed": 0},
                source_updated_at=prior,
            ),
            SimpleNamespace(
                object_type="azure_pipeline_sync", external_id="project-1", resource_id=resource_id,
                payload={"source": "azure_pipelines", "status": "completed", "test_run_ids": []},
                source_updated_at=latest,
            ),
        ]

        result = _metric_value(None, SimpleNamespace(id="azure-test-project"), "Automated Execution", rows)

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertEqual([], result.get("details", []))

    def test_team_velocity_stays_na_without_a_completed_sprint_inventory(self) -> None:
        result = _metric_value(None, SimpleNamespace(id="team-velocity-project"), "Team Velocity", [])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("sprint", result["provenance"]["reason"].casefold())

    def test_team_capacity_uses_complete_ado_current_iteration_aggregates_without_unsafe_team_totals(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        observed_at = datetime.now(timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="capacity-user", subject="capacity-user", display_name="Capacity User", role="Admin")
                workspace = Workspace(id="capacity-workspace", name="Capacity Workspace", slug="capacity-workspace")
                project = Project(id="capacity-project", workspace_id=workspace.id, name="Capacity Project", slug="capacity-project")
                db.add_all([user, workspace, project])
                db.flush()

                def add_team(key: str, team_id: str, name: str, capacity: float) -> list[SourceRecord]:
                    connection = IntegrationConnection(
                        id=f"capacity-connection-{key}", workspace_id=workspace.id, project_id=project.id,
                        created_by=user.id, provider="azure_devops", external_account_id=f"capacity-account-{key}",
                        auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
                    )
                    db.add(connection)
                    db.flush()
                    resource = IntegrationResource(
                        id=f"capacity-resource-{key}", connection_id=connection.id, resource_type="ado_team",
                        external_id=team_id, name=name, selected=True,
                    )
                    sync = IntegrationSyncRun(
                        id=f"capacity-sync-{key}", connection_id=connection.id, status="completed",
                        cursor={"selected_resources": 1}, started_at=observed_at - timedelta(minutes=1),
                        completed_at=observed_at,
                    )
                    db.add_all([resource, sync])
                    db.flush()
                    iteration_id = {
                        "alpha": "141ab474-ced1-4b82-93b2-4c9398e7cb1d",
                        "beta": "141ab474-ced1-4b82-93b2-4c9398e7cb1e",
                    }[key]
                    snapshot_id = f"{team_id}:{iteration_id}"
                    marker = SourceRecord(
                        id=f"capacity-marker-{key}", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="team_capacity_sync",
                        external_id=team_id, title=name, source_updated_at=observed_at,
                        payload={
                            "source": "azure_devops", "status": "completed", "inventory_complete": True,
                            "snapshot_ids": [snapshot_id],
                        },
                    )
                    snapshot = SourceRecord(
                        id=f"capacity-snapshot-{key}", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="team_capacity_snapshot",
                        external_id=snapshot_id, title=f"{name} current iteration capacity", source_updated_at=observed_at,
                        payload={
                            "source": "azure_devops", "state": "active", "team_id": team_id,
                            "iteration_id": iteration_id, "start_date": (observed_at - timedelta(days=2)).date().isoformat(), "end_date": (observed_at + timedelta(days=2)).date().isoformat(),
                            "working_days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
                            "team_member_count": 4, "total_capacity_per_day": capacity, "total_days_off": 2,
                        },
                    )
                    db.add_all([marker, snapshot])
                    db.flush()
                    return [marker, snapshot]

                rows = add_team("alpha", "c6cecf2f-74a7-4d33-b389-3d510d638442", "Platform Team", 28.5)
                db.commit()

                single_team = _metric_value(db, project, "Team Capacity", rows)
                self.assertEqual("28.5", single_team["metric"]["value"])
                self.assertEqual("capacity units per workday", single_team["metric"]["label"])
                self.assertEqual("selected_azure_devops_current_iteration_capacity", single_team["provenance"]["source"])
                self.assertIn({"label": "Configured capacity", "value": "28.5 capacity units per workday"}, single_team["details"])
                self.assertTrue(next(detail for detail in single_team["details"] if detail["label"] == "Allocated capacity")["value"].startswith("N/A"))

                capacity_sync = db.get(IntegrationSyncRun, "capacity-sync-alpha")
                for state in ("queued", "running"):
                    capacity_sync.status = state; db.flush()
                    pending = _metric_value(db, project, "Team Capacity", rows)
                    self.assertEqual("N/A", pending["metric"]["value"])
                    self.assertIn("import is in progress; wait", pending["description"])
                capacity_sync.status = "completed"; db.flush()

                squad_capacity = _metric_value(db, project, "Squad Capacity", rows)
                self.assertEqual("28.5", squad_capacity["metric"]["value"])
                self.assertEqual("capacity units per workday", squad_capacity["metric"]["label"])
                self.assertEqual("selected_azure_devops_current_iteration_capacity", squad_capacity["provenance"]["source"])
                self.assertTrue(next(detail for detail in squad_capacity["details"] if detail["label"] == "Allocated capacity")["value"].startswith("N/A"))
                squad_card_seed = live_card_metrics(db, project, ["Squad Capacity"])[0]
                self.assertEqual("28.5", squad_card_seed["metric"]["value"])
                self.assertEqual("selected_azure_devops_current_iteration_capacity", squad_card_seed["provenance"]["source"])

                snapshot = next(row for row in rows if row.object_type == "team_capacity_snapshot")
                original_payload = dict(snapshot.payload)
                snapshot.payload = {**original_payload, "end_date": (observed_at - timedelta(days=1)).date().isoformat()}
                db.commit()
                expired_capacity = _metric_value(db, project, "Team Capacity", rows)
                self.assertEqual("N/A", expired_capacity["metric"]["value"])
                self.assertIn("outside its scheduled calendar dates", expired_capacity["description"])
                snapshot.payload = original_payload
                db.commit()

                second_team_rows = add_team("beta", "7b3f4b83-3cab-4c3d-8951-27da5f318f13", "Data Team", 16.0)
                db.commit()
                multi_team = _metric_value(db, project, "Team Capacity", rows + second_team_rows)
                self.assertEqual("N/A", multi_team["metric"]["value"])
                self.assertIn("overlap", multi_team["description"])
                self.assertIn("Capacity · Platform Team", [detail["label"] for detail in multi_team["details"]])
                self.assertIn("Capacity · Data Team", [detail["label"] for detail in multi_team["details"]])

                workspace_result = _workspace_metric_value(db, workspace, "Team Capacity")
                self.assertEqual("N/A", workspace_result["metric"]["value"])
                self.assertIn("Capacity · Data Team", [detail["label"] for detail in workspace_result["details"]])

                squad_workspace_result = _workspace_metric_value(db, workspace, "Squad Capacity")
                self.assertEqual("N/A", squad_workspace_result["metric"]["value"])
                self.assertIn("Capacity · Data Team", [detail["label"] for detail in squad_workspace_result["details"]])

                db.add(IntegrationSyncRun(
                    id="capacity-sync-alpha-failed", connection_id="capacity-connection-alpha", status="failed",
                    cursor={"selected_resources": 1}, started_at=observed_at + timedelta(seconds=1),
                ))
                db.commit()
                failed_latest = _metric_value(db, project, "Team Capacity", rows + second_team_rows)
                self.assertEqual("N/A", failed_latest["metric"]["value"])
                self.assertIn("incomplete", failed_latest["description"])
                failed_squad = _metric_value(db, project, "Squad Capacity", rows + second_team_rows)
                self.assertEqual("N/A", failed_squad["metric"]["value"])
                self.assertIn("incomplete", failed_squad["description"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_engineer_allocation_compares_current_remaining_work_to_member_capacity(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        observed_at = datetime.now(timezone.utc)
        team_id = "c6cecf2f-74a7-4d33-b389-3d510d638442"
        iteration_id = "141ab474-ced1-4b82-93b2-4c9398e7cb1d"
        snapshot_id = f"{team_id}:{iteration_id}"
        engineer_a = hashlib.sha256(b"azure_devops-user:allocation-engineer-a").hexdigest()
        engineer_b = hashlib.sha256(b"azure_devops-user:allocation-engineer-b").hexdigest()
        try:
            with Session(engine) as db:
                user = User(id="allocation-user", subject="allocation-user", display_name="Allocation User", role="Admin")
                workspace = Workspace(id="allocation-workspace", name="Allocation Workspace", slug="allocation-workspace")
                project = Project(id="allocation-project", workspace_id=workspace.id, name="Allocation Project", slug="allocation-project")
                db.add_all([user, workspace, project])
                db.flush()
                connection = IntegrationConnection(
                    id="allocation-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="azure_devops", external_account_id="allocation-account",
                    auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
                )
                db.add(connection)
                db.flush()
                resource = IntegrationResource(
                    id="allocation-resource", connection_id=connection.id, resource_type="ado_team",
                    external_id=team_id, name="Platform Team", selected=True,
                    metadata_json={"_engos_allocation_effort_unit": "hours"},
                )
                sync = IntegrationSyncRun(
                    id="allocation-sync", connection_id=connection.id, status="completed",
                    cursor={"selected_resources": 1}, started_at=observed_at - timedelta(minutes=1),
                    completed_at=observed_at,
                )
                capacity_marker = SourceRecord(
                    id="allocation-capacity-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="team_capacity_sync",
                    external_id=team_id, title="Platform Team", source_updated_at=observed_at,
                    payload={
                        "source": "azure_devops", "status": "completed", "team_id": team_id,
                        "inventory_complete": True, "snapshot_ids": [snapshot_id],
                    },
                )
                capacity_snapshot = SourceRecord(
                    id="allocation-capacity-snapshot", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="team_capacity_snapshot",
                    external_id=snapshot_id, title="Platform Team current iteration capacity", source_updated_at=observed_at,
                    payload={
                        "source": "azure_devops", "state": "active", "team_id": team_id, "iteration_id": iteration_id,
                        "start_date": (observed_at - timedelta(days=2)).date().isoformat(), "end_date": (observed_at + timedelta(days=2)).date().isoformat(),
                        "working_days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
                        "team_member_count": 2, "total_capacity_per_day": 11.5, "total_days_off": 2,
                        "allocation_effort_unit": "hours", "allocation_roster_complete": True,
                        "member_capacities": [
                            {"assignee_provider_identity_hash": engineer_a, "capacity_per_day": 7.5, "remaining_capacity": 30},
                            {"assignee_provider_identity_hash": engineer_b, "capacity_per_day": 4, "remaining_capacity": 8},
                        ],
                    },
                )
                progress_marker = SourceRecord(
                    id="allocation-progress-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="sprint_progress_sync",
                    external_id=team_id, title="Platform Team", source_updated_at=observed_at,
                    payload={
                        "source": "azure_devops", "status": "completed", "team_id": team_id,
                        "inventory_complete": True, "sprint_ids": [snapshot_id],
                    },
                )
                progress_snapshot = SourceRecord(
                    id="allocation-progress-snapshot", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="sprint_progress_snapshot",
                    external_id=snapshot_id, title="Azure DevOps current iteration", source_updated_at=observed_at,
                    payload={
                        "source": "azure_devops", "state": "active", "team_id": team_id,
                        "iteration_id": iteration_id, "membership_complete": True,
                        "state_mapping_complete": True, "done_mapping_available": True,
                        "allocation_effort_unit": "hours", "total_items": 4,
                        "completed_items": 1, "in_progress_items": 2, "not_started_items": 1,
                        "unmapped_items": 0, "blocked_items": 0,
                        "items": [
                            {"id": "201", "state": "not_started", "blocked": False, "assignee_provider_identity_hash": engineer_a, "remaining_effort": 16},
                            {"id": "202", "state": "in_progress", "blocked": False, "assignee_provider_identity_hash": engineer_a, "remaining_effort": 15},
                            {"id": "203", "state": "completed", "blocked": False},
                            {"id": "204", "state": "in_progress", "blocked": False, "assignee_provider_identity_hash": engineer_b, "remaining_effort": 8},
                        ],
                    },
                )
                db.add_all([resource, sync, capacity_marker, capacity_snapshot, progress_marker, progress_snapshot])
                db.commit()
                rows = [capacity_marker, capacity_snapshot, progress_marker, progress_snapshot]

                result = _metric_value(db, project, "Engineer Allocation", rows)
                details = {item["label"]: item["value"] for item in result["details"]}
                self.assertEqual("2", result["metric"]["value"])
                self.assertEqual("engineers in current iteration", result["metric"]["label"])
                self.assertEqual("19.5 hours", details["Avg remaining effort / engineer"])
                self.assertEqual("1", details["Over remaining capacity"])
                self.assertEqual("0", details["Engineers with no remaining work"])

                live_result = live_card_metrics(db, project, ["Engineer Allocation"])[0]
                self.assertEqual("selected_ado_iteration_remaining_work_and_member_capacity", live_result["provenance"]["source"])
                self.assertEqual(details, {item["label"]: item["value"] for item in live_result["details"]})

                # A separate Jira connection must not contaminate Azure DevOps allocation.
                jira = IntegrationConnection(
                    id="allocation-jira", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="jira", external_account_id="jira-account",
                    auth_type="oauth_authorization_code", credential_ciphertext="encrypted", status="connected",
                )
                db.add(jira)
                db.flush()
                db.add(IntegrationResource(id="allocation-jira-board", connection_id=jira.id,
                    resource_type="jira_board", external_id="1", name="Jira board", selected=True))
                parent_payload = dict(progress_snapshot.payload)
                parent_payload["items"] = [*parent_payload["items"], {
                    "id": "200", "state": "not_started", "blocked": False,
                    "allocation_is_parent": True, "remaining_effort": None,
                }]
                parent_payload["total_items"] += 1
                parent_payload["not_started_items"] += 1
                progress_snapshot.payload = parent_payload
                db.commit()
                parent_result = _metric_value(db, project, "Engineer Allocation", rows)
                self.assertEqual("2", parent_result["metric"]["value"])
                self.assertEqual(39, parent_result["allocation_summary"]["remaining_effort"])
                self.assertEqual(38, parent_result["allocation_summary"]["remaining_capacity"])
                capacity = _metric_value(db, project, "Team Capacity", rows)
                self.assertIn({"label": "Allocated capacity", "value": "39 / 38 hours remaining - 102.6%"}, capacity["details"])

                malformed = dict(parent_payload)
                malformed["items"] = [*parent_payload["items"][:-1], {**parent_payload["items"][-1], "allocation_is_parent": "true"}]
                progress_snapshot.payload = malformed
                db.commit()
                self.assertEqual("N/A", _metric_value(db, project, "Engineer Allocation", rows)["metric"]["value"])
                progress_snapshot.payload = parent_payload
                db.commit()

                complete_payload = dict(progress_snapshot.payload)
                incomplete_payload = dict(complete_payload)
                incomplete_items = [dict(item) for item in incomplete_payload["items"]]
                incomplete_items[1]["assignee_provider_identity_hash"] = None
                incomplete_payload["items"] = incomplete_items
                progress_snapshot.payload = incomplete_payload
                db.commit()
                missing_assignment = _metric_value(db, project, "Engineer Allocation", rows)
                self.assertEqual("N/A", missing_assignment["metric"]["value"])
                self.assertIn("assignee", missing_assignment["description"].casefold())

                workspace_result = _workspace_metric_value(db, workspace, "Engineer Allocation")
                self.assertEqual("N/A", workspace_result["metric"]["value"])
                self.assertIn("overlap", workspace_result["description"].casefold())

                progress_snapshot.payload = complete_payload
                db.commit()

                resource.metadata_json = {"_engos_allocation_effort_unit": "days"}
                db.commit()
                changed_unit = _metric_value(db, project, "Engineer Allocation", rows)
                self.assertEqual("N/A", changed_unit["metric"]["value"])
                self.assertIn("resync", changed_unit["description"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_sprint_progress_uses_latest_complete_selected_sprint_snapshot_and_fails_on_newer_failed_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__,
            AcceptanceCriterion.__table__, Conflict.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        observed_at = datetime.now(timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="sprint-progress-user", subject="sprint-progress-user", display_name="Sprint User", role="Admin")
                workspace = Workspace(id="sprint-progress-workspace", name="Sprint Workspace", slug="sprint-progress-workspace")
                foreign_workspace = Workspace(id="sprint-progress-foreign-workspace", name="Foreign Workspace", slug="sprint-progress-foreign-workspace")
                project = Project(id="sprint-progress-project", workspace_id=workspace.id, name="Sprint Project", slug="sprint-progress-project")
                foreign_project = Project(id="sprint-progress-foreign-project", workspace_id=foreign_workspace.id, name="Foreign Project", slug="sprint-progress-foreign-project")
                db.add_all([user, workspace, foreign_workspace, project, foreign_project])
                db.flush()
                connection = IntegrationConnection(
                    id="sprint-progress-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="jira", external_account_id="jira-account", auth_type="basic",
                    credential_ciphertext="encrypted", status="connected",
                )
                db.add(connection)
                db.flush()
                foreign_connection = IntegrationConnection(
                    id="sprint-progress-foreign-connection", workspace_id=foreign_workspace.id,
                    project_id=foreign_project.id, created_by=user.id, provider="azure_devops",
                    external_account_id="foreign-ado-account", auth_type="personal_access_token",
                    credential_ciphertext="encrypted", status="connected",
                )
                db.add(foreign_connection)
                db.flush()
                db.add(IntegrationResource(
                    id="sprint-progress-foreign-resource", connection_id=foreign_connection.id,
                    resource_type="ado_team", external_id="foreign-team", name="Foreign Team", selected=True,
                ))
                analyzed_with_criteria = Requirement(
                    id="sprint-progress-requirement-1", workspace_id=workspace.id, project_id=project.id,
                    title="Requirement with criteria", description="Persisted analyzed requirement.", created_by=user.id,
                )
                analyzed_without_criteria = Requirement(
                    id="sprint-progress-requirement-2", workspace_id=workspace.id, project_id=project.id,
                    title="Requirement without criteria", description="Persisted analyzed requirement.", created_by=user.id,
                )
                db.add_all([analyzed_with_criteria, analyzed_without_criteria])
                db.flush()
                ri_session_1 = RISession(
                    id="sprint-progress-ri-session-1", workspace_id=workspace.id, project_id=project.id,
                    requirement_id=analyzed_with_criteria.id, created_by=user.id, title=analyzed_with_criteria.title,
                )
                ri_session_2 = RISession(
                    id="sprint-progress-ri-session-2", workspace_id=workspace.id, project_id=project.id,
                    requirement_id=analyzed_without_criteria.id, created_by=user.id, title=analyzed_without_criteria.title,
                )
                db.add_all([ri_session_1, ri_session_2])
                db.flush()
                analysis_1 = AnalysisRun(
                    id="sprint-progress-analysis-1", session_id=ri_session_1.id,
                    requirement_id=analyzed_with_criteria.id, status="completed",
                )
                analysis_2 = AnalysisRun(
                    id="sprint-progress-analysis-2", session_id=ri_session_2.id,
                    requirement_id=analyzed_without_criteria.id, status="completed",
                )
                db.add_all([analysis_1, analysis_2])
                db.flush()
                db.add_all([
                    AcceptanceCriterion(
                        id="sprint-progress-ac-1", requirement_id=analyzed_with_criteria.id,
                        analysis_run_id=analysis_1.id, text="The approved criterion is persisted.", status="approved",
                    ),
                    Conflict(
                        id="sprint-progress-conflict-1", requirement_id=analyzed_with_criteria.id,
                        analysis_run_id=analysis_1.id, summary="Persisted open conflict", status="open",
                    ),
                ])
                resource = IntegrationResource(
                    id="sprint-progress-resource", connection_id=connection.id, resource_type="jira_board",
                    external_id="21", name="EngOS Scrum", selected=True,
                )
                sync = IntegrationSyncRun(
                    id="sprint-progress-sync", connection_id=connection.id, status="completed",
                    cursor={"selected_resources": 1}, started_at=observed_at - timedelta(minutes=1),
                    completed_at=observed_at,
                )
                marker = SourceRecord(
                    id="sprint-progress-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="sprint_progress_sync",
                    external_id="21", title="EngOS Scrum", source_updated_at=observed_at,
                    payload={
                        "source": "jira", "status": "completed", "inventory_complete": True,
                        "sprint_ids": ["21:23"], "done_mapping_available": True,
                        "not_started_mapping_available": True, "phase_mapping_available": True,
                        "blocked_mapping_available": True,
                    },
                )
                snapshot = SourceRecord(
                    id="sprint-progress-snapshot", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="sprint_progress_snapshot",
                    external_id="21:23", title="Current sprint", source_updated_at=observed_at,
                    payload={
                        "source": "jira", "state": "active", "membership_complete": True,
                        "done_mapping_available": True, "not_started_mapping_available": True,
                        "phase_mapping_available": True, "blocked_mapping_available": True,
                        "items": [
                            {"id": "101", "state": "completed", "blocked": False},
                            {"id": "102", "state": "in_progress", "blocked": False},
                            {"id": "103", "state": "in_progress", "blocked": True},
                            {"id": "104", "state": "not_started", "blocked": False},
                        ],
                        "total_items": 4, "completed_items": 1, "in_progress_items": 2,
                        "not_started_items": 1, "unmapped_items": 0, "blocked_items": 1,
                    },
                )
                db.add_all([resource, sync, marker, snapshot])
                db.commit()

                result = _metric_value(db, project, "Sprint Progress", [marker, snapshot])
                self.assertEqual("1/4", result["metric"]["value"])
                self.assertEqual("selected_current_sprint_membership_and_workflow_states", result["provenance"]["source"])
                self.assertIn({"label": "Stories completed", "value": "1"}, result["details"])
                for state in ("queued", "running"):
                    sync.status = state; db.flush()
                    for title in ("Sprint Progress", "Sprint Health", "Sprint / Release Orchestration"):
                        pending = _metric_value(db, project, title, [marker, snapshot])
                        self.assertEqual("N/A", pending["metric"]["value"])
                        self.assertIn("import is in progress; wait", pending["description"])
                sync.status = "failed"; db.flush()
                failed = _metric_value(db, project, "Sprint Progress", [marker, snapshot])
                self.assertIn("missing or incomplete", failed["description"])
                sync.status = "completed"; db.flush()
                snapshot.payload = {**snapshot.payload, "blocked_mapping_available": False}
                db.flush()
                incomplete_labels = _metric_value(db, project, "Sprint Progress", [marker, snapshot])
                self.assertEqual("1/4", incomplete_labels["metric"]["value"])
                self.assertTrue(next(row["value"] for row in incomplete_labels["details"] if row["label"] == "Blocked").startswith("N/A"))
                snapshot.payload = {**snapshot.payload, "blocked_mapping_available": True}
                db.flush()
                orchestration = _metric_value(db, project, "Sprint Orchestration", [marker, snapshot])
                self.assertEqual(result["metric"], orchestration["metric"])
                self.assertEqual(result["details"], orchestration["details"])
                current_sprints = _metric_value(db, project, "Sprint / Release Orchestration", [marker, snapshot])
                self.assertEqual("1", current_sprints["metric"]["value"])
                self.assertIn({"label": "Current sprint", "value": "Jira: Current sprint"}, current_sprints["details"])
                self.assertIn({"label": "Release links", "value": "Open View Sprints to review saved links"}, current_sprints["details"])
                complete = {"sprint_count": 2, "active_resource_count": 2, "items": [{"id": "1"}],
                            "sprint_risk_evidence": [{"source": "jira", "name": "Sprint A"}, {"source": "azure_devops", "name": "Sprint B"}]}
                with patch("app.project_card_metrics._current_sprint_progress_inventory", return_value=(complete, None, 2)):
                    multiple = _metric_value(db, project, "Sprint / Release Orchestration", [marker, snapshot])
                self.assertEqual("2", multiple["metric"]["value"])
                self.assertIn({"label": "Current sprint", "value": "Azure DevOps: Sprint B"}, multiple["details"])
                with patch("app.project_card_metrics._current_sprint_progress_inventory", return_value=({**complete, "sprint_count": 0, "active_resource_count": 0, "items": [], "sprint_risk_evidence": []}, None, 1)):
                    empty = _metric_value(db, project, "Sprint / Release Orchestration", [marker, snapshot])
                self.assertEqual("0", empty["metric"]["value"])
                self.assertIn({"label": "In progress", "value": "2"}, result["details"])
                self.assertIn({"label": "Blocked", "value": "1"}, result["details"])
                self.assertIn({"label": "Not started", "value": "1"}, result["details"])
                self.assertIn({"label": "Awaiting acceptance criteria", "value": "1"}, result["details"])
                self.assertIn({"label": "Conflicts flagged", "value": "1"}, result["details"])
                self.assertTrue(next(detail for detail in result["details"] if detail["label"] == "Stories approved")["value"].startswith("N/A"))
                sprint_health = _metric_value(db, project, "Sprint Health", [marker, snapshot])
                self.assertEqual("1", sprint_health["metric"]["value"])
                self.assertEqual("mapped blockers", sprint_health["metric"]["label"])
                self.assertIn({"label": "Active sprint", "value": "1 current sprint / iteration"}, sprint_health["details"])
                self.assertIn({"label": "Blockers", "value": "1"}, sprint_health["details"])
                self.assertTrue(next(detail for detail in sprint_health["details"] if detail["label"] == "At-risk sprints")["value"].startswith("N/A"))
                self.assertTrue(next(detail for detail in sprint_health["details"] if detail["label"] == "Carry-over items")["value"].startswith("N/A"))
                delivery = _metric_value(db, project, "Delivery Status", [marker, snapshot])
                self.assertEqual({"value": "1/4", "label": "current sprint work items completed"}, delivery["metric"])
                self.assertIn({"label": "Active sprint progress", "value": "1/4 current sprint work items completed"}, delivery["details"])
                self.assertTrue(next(item for item in delivery["details"] if item["label"] == "Release inventory")["value"].startswith("N/A"))
                self.assertTrue(next(item for item in delivery["details"] if item["label"] == "At-risk sprints")["value"].startswith("N/A"))
                self.assertIn("not an overall delivery-health score", delivery["description"])
                project_overview = _metric_value(db, project, "Project Overview", [marker, snapshot])
                self.assertEqual(sprint_health["metric"], project_overview["metric"])
                self.assertEqual(sprint_health["details"], project_overview["details"])
                self.assertEqual("selected_current_sprint_membership_and_workflow_states", project_overview["provenance"]["source"])
                self.assertIn("do not infer overall health", project_overview["provenance"]["formula"])
                workspace_health = _workspace_metric_value(db, workspace, "Sprint Health")
                self.assertEqual("1", workspace_health["metric"]["value"])
                self.assertEqual("workspace_selected_source_records", workspace_health["provenance"]["source"])
                original_risk_payload = snapshot.payload
                snapshot.payload = {**snapshot.payload,
                    "start_date": (observed_at - timedelta(days=7)).isoformat(),
                    "end_date": (observed_at + timedelta(days=7)).isoformat()}
                db.flush()
                risk_health = _metric_value(db, project, "Sprint Health", [marker, snapshot])
                self.assertIn({"label": "At-risk sprints", "value": "1"}, risk_health["details"])
                self.assertIn({"label": "At-risk sprints", "value": "1"}, _metric_value(db, project, "Delivery Status", [marker, snapshot])["details"])
                self.assertIn({"label": "At-risk sprints", "value": "1"}, _workspace_metric_value(db, workspace, "Delivery Status")["details"])
                self.assertEqual("blocked_or_overdue_v1", risk_health["provenance"]["risk_policy"])
                self.assertIn("unfinished blocked work", next(detail for detail in risk_health["details"] if detail["label"] == "Risk signals")["value"])
                suggestions = _metric_value(db, project, "AI Suggestions", [marker, snapshot])
                self.assertEqual("1", suggestions["metric"]["value"])
                self.assertIn("blocked work", suggestions["details"][0]["value"])
                self.assertEqual("sprint_review_v1", suggestions["provenance"]["policy"])
                self.assertEqual({"total": 4, "completed": 1, "unfinished": 3,
                                  "in_progress": 2, "not_started": 1, "blocked": 1, "carryover": None},
                                 suggestions["provenance"]["sprint_status_counts"])
                self.assertEqual("1", _workspace_metric_value(db, workspace, "AI Suggestions")["metric"]["value"])
                snapshot.payload = {**snapshot.payload, "blocked_items": 0,
                    "items": [{**item, "blocked": False} for item in snapshot.payload["items"]]}
                db.flush()
                healthy = _metric_value(db, project, "Sprint Health", [marker, snapshot])
                self.assertIn({"label": "At-risk sprints", "value": "0"}, healthy["details"])
                no_signals = _metric_value(db, project, "AI Suggestions", [marker, snapshot])
                self.assertEqual("0", no_signals["metric"]["value"])
                self.assertIn("No blocked or overdue", no_signals["details"][0]["value"])
                snapshot.payload = {**snapshot.payload, "end_date": (observed_at - timedelta(days=1)).isoformat()}
                db.flush()
                overdue = _workspace_metric_value(db, workspace, "Sprint Health")
                self.assertIn({"label": "At-risk sprints", "value": "1"}, overdue["details"])
                self.assertIn("past end date with unfinished work", next(detail for detail in overdue["details"] if detail["label"] == "Risk signals")["value"])
                late_suggestions = _metric_value(db, project, "AI Suggestions", [marker, snapshot])
                self.assertEqual("1", late_suggestions["metric"]["value"])
                self.assertIn("past its end date", late_suggestions["details"][0]["value"])
                snapshot.payload = original_risk_payload
                db.flush()
                snapshot.payload = {**snapshot.payload, "carryover_available": True,
                    "carryover_basis": "jira_changelog_at_previous_actual_complete_date",
                    "carryover_item_ids": ["101"],
                    "items": [{**item, "title": "Carried and completed"} if item["id"] == "101" else item for item in snapshot.payload["items"]]}
                db.flush()
                from app.project_card_metrics import _sprint_chat_item_evidence
                carried_progress, _, _ = _current_sprint_progress_inventory(db, project, [marker, snapshot])
                carried_evidence = _sprint_chat_item_evidence(carried_progress)
                self.assertEqual([{"id": "101", "title": "Carried and completed"}], carried_evidence["carryover_items"])
                self.assertTrue(carried_evidence["carryover_complete"])
                carried_health = _metric_value(db, project, "Sprint Health", [marker, snapshot])
                self.assertIn({"label": "Carry-over items", "value": "1"}, carried_health["details"])
                carried_workspace = _workspace_metric_value(db, workspace, "Sprint Health")
                self.assertIn({"label": "Carry-over items", "value": "1"}, carried_workspace["details"])
                snapshot.payload = {**snapshot.payload, "carryover_item_ids": ["outside-current-sprint"]}
                db.flush()
                invalid_carryover = _metric_value(db, project, "Sprint Health", [marker, snapshot])
                self.assertTrue(next(detail for detail in invalid_carryover["details"] if detail["label"] == "Carry-over items")["value"].startswith("N/A"))
                invalid_progress, _, _ = _current_sprint_progress_inventory(db, project, [marker, snapshot])
                self.assertFalse(_sprint_chat_item_evidence(invalid_progress)["carryover_complete"])
                snapshot.payload = {**snapshot.payload, "blocked_mapping_available": False}
                db.flush()
                unmapped_health = _metric_value(db, project, "Sprint Health", [marker, snapshot])
                self.assertEqual("N/A", unmapped_health["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "AI Suggestions", [marker, snapshot])["metric"]["value"])
                self.assertIn({"label": "Active sprint", "value": "1 current sprint / iteration"}, unmapped_health["details"])
                self.assertTrue(next(detail for detail in unmapped_health["details"] if detail["label"] == "Blockers")["value"].startswith("N/A"))
                unmapped_project_overview = _metric_value(db, project, "Project Overview", [marker, snapshot])
                self.assertEqual("N/A", unmapped_project_overview["metric"]["value"])
                snapshot.payload = {**snapshot.payload, "blocked_mapping_available": True}
                db.flush()
                workspace_progress, workspace_error, covered_resources = _current_sprint_progress_inventory(
                    db, project, [marker, snapshot], workspace_scope_id=workspace.id,
                )
                self.assertIsNone(workspace_error)
                self.assertEqual(1, covered_resources)
                self.assertEqual(4, len(workspace_progress["items"]))

                db.add(IntegrationSyncRun(
                    id="sprint-progress-sync-failed", connection_id=connection.id, status="failed",
                    cursor={"selected_resources": 1}, started_at=observed_at + timedelta(seconds=1),
                ))
                db.commit()
                unavailable = _metric_value(db, project, "Sprint Progress", [marker, snapshot])
                self.assertEqual("N/A", unavailable["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "AI Suggestions", [marker, snapshot])["metric"]["value"])
                self.assertIn("incomplete", unavailable["description"])
                unavailable_project_overview = _metric_value(db, project, "Project Overview", [marker, snapshot])
                self.assertEqual("N/A", unavailable_project_overview["metric"]["value"])
                self.assertIn("incomplete", unavailable_project_overview["description"])
                orchestration_unavailable = _metric_value(db, project, "Sprint Orchestration", [marker, snapshot])
                self.assertEqual("N/A", orchestration_unavailable["metric"]["value"])
                current_unavailable = _metric_value(db, project, "Sprint / Release Orchestration", [marker, snapshot])
                self.assertEqual("N/A", current_unavailable["metric"]["value"])
                self.assertIn("incomplete", current_unavailable["description"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_team_velocity_does_not_reuse_sprints_omitted_from_latest_sync(self) -> None:
        resource_id = "jira-board-21"
        earlier = datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc)
        latest = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="sprint_velocity_sync", external_id="21", resource_id=resource_id,
                payload={"source": "jira", "status": "completed", "sprint_ids": ["21:17"]},
                source_updated_at=earlier,
            ),
            SimpleNamespace(
                object_type="sprint_snapshot", external_id="21:17", resource_id=resource_id,
                title="Sprint 17", payload={
                    "source": "jira", "state": "closed", "complete_date": "2026-09-15T00:00:00+00:00",
                    "velocity_eligible": True, "completed_points": 8,
                    "estimate_snapshot_basis": "jira_changelog_at_actual_sprint_complete_date",
                    "estimate_snapshot_complete": True,
                }, source_updated_at=earlier,
            ),
            SimpleNamespace(
                object_type="sprint_velocity_sync", external_id="21", resource_id=resource_id,
                payload={"source": "jira", "status": "completed", "sprint_ids": [], "availability_reason": "No closed Jira sprints were returned for the selected Scrum boards."},
                source_updated_at=latest,
            ),
        ]

        result = _metric_value(None, SimpleNamespace(id="team-velocity-project"), "Team Velocity", rows)

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("no closed jira sprints", result["provenance"]["reason"].casefold())

    def test_sdlc_cycle_time_stays_na_when_history_inventory_is_incomplete(self) -> None:
        changed_at = datetime(2026, 9, 1, 8, 0, tzinfo=timezone.utc)
        resource_id = "jira-cycle-resource"
        rows = [
            SimpleNamespace(
                object_type="work_item_history_sync", external_id="ENG", resource_id=resource_id,
                payload={"source": "jira", "status": "partial", "events_seen": 5000},
            ),
            SimpleNamespace(
                object_type="work_item_transition", external_id="event-1", resource_id=resource_id,
                title="ENG-101 status change",
                payload={"source": "jira", "work_item_id": "ENG-101", "from_status": "To Do", "to_status": "In Progress"},
                source_created_at=changed_at, source_updated_at=changed_at,
            ),
        ]

        result = _metric_value(None, SimpleNamespace(id="project-cycle-time"), "SDLC Cycle View", rows)

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("incomplete", result["provenance"]["reason"].casefold())

    def test_sdlc_cycle_time_labels_complete_items_from_partial_history_sample(self) -> None:
        resource_id = "ado-cycle-resource"
        changed_at = datetime(2026, 9, 1, 8, 0, tzinfo=timezone.utc)
        rows = [SimpleNamespace(
            object_type="work_item_history_sync",
            external_id="project-guid",
            resource_id=resource_id,
            payload={
                "source": "azure_devops", "status": "partial", "issues_seen": 25,
                "candidate_issues_seen": 30, "incomplete_issues": 5,
                "complete_work_item_ids": ["101"],
            },
        )]
        for index, (day, state) in enumerate(((1, "Active"), (2, "Closed"))):
            occurred_at = changed_at.replace(day=day)
            rows.append(SimpleNamespace(
                object_type="work_item_transition",
                external_id=f"101:{index + 1}",
                resource_id=resource_id,
                title="Work item 101 state change",
                payload={
                    "source": "azure_devops", "work_item_id": "101",
                    "from_status": "New" if index == 0 else "Active",
                    "to_status": state, "changed_at": occurred_at.isoformat(),
                },
                source_created_at=occurred_at,
                source_updated_at=occurred_at,
            ))

        result = _metric_value(None, SimpleNamespace(id="project-cycle-time"), "SDLC Cycle View", rows)

        self.assertEqual("1.0d", result["metric"]["value"])
        self.assertIn(
            {"label": "History coverage", "value": "Partial; complete sampled work items only"},
            result["details"],
        )
        self.assertIn("partial", result["description"].casefold())
        self.assertEqual("API-calculated partial sample", result["status_line"])
        self.assertIn("partial inventories", result["provenance"]["formula"].casefold())

    def test_sdlc_phase_durations_use_selected_resource_workflow_mapping(self) -> None:
        resource_id = "jira-phase-resource"
        changed_dates = [
            datetime(2026, 9, day, 8, 0, tzinfo=timezone.utc)
            for day in (1, 3, 5, 6, 7)
        ]
        statuses = ["Requirements", "Development", "QA", "Release", "Done"]
        rows = [SimpleNamespace(
            object_type="work_item_history_sync", external_id="ENG", resource_id=resource_id,
            payload={"source": "jira", "status": "completed", "issues_seen": 1},
        )]
        for index, (status, changed_at) in enumerate(zip(statuses, changed_dates)):
            rows.append(SimpleNamespace(
                object_type="work_item_transition", external_id=f"ENG-1:{index + 1}", resource_id=resource_id,
                title="ENG-1 status change",
                payload={"source": "jira", "work_item_id": "ENG-1", "to_status": status, "changed_at": changed_at.isoformat()},
                source_created_at=changed_at, source_updated_at=changed_at,
            ))
        resource = SimpleNamespace(id=resource_id, selected=True, metadata_json={
            "_engos_workflow_phase_mapping": {
                "requirements": ["Requirements"], "development": ["Development"],
                "qa": ["QA"], "release": ["Release"], "done": ["Done"],
            },
        })
        db = Mock()
        db.scalars.return_value.all.return_value = [resource]

        result = _metric_value(db, SimpleNamespace(id="phase-project"), "SDLC Velocity", rows)

        self.assertEqual("6.0d", result["metric"]["value"])
        self.assertIn({"label": "Requirements", "value": "2.0d"}, result["details"])
        self.assertIn({"label": "Development", "value": "2.0d"}, result["details"])
        self.assertIn({"label": "QA", "value": "1.0d"}, result["details"])
        self.assertIn({"label": "Release", "value": "1.0d"}, result["details"])

    def test_bottleneck_analysis_reports_longest_observed_phase_without_risk_claim(self) -> None:
        resource_id = "jira-bottleneck-resource"
        changed_dates = [
            datetime(2026, 9, day, 8, 0, tzinfo=timezone.utc)
            for day in (1, 3, 5, 6, 7)
        ]
        statuses = ["Requirements", "Development", "QA", "Release", "Done"]
        rows = [SimpleNamespace(
            object_type="work_item_history_sync", external_id="ENG", resource_id=resource_id,
            payload={"source": "jira", "status": "completed", "issues_seen": 1},
        )]
        for index, (status, changed_at) in enumerate(zip(statuses, changed_dates)):
            rows.append(SimpleNamespace(
                object_type="work_item_transition", external_id=f"ENG-1:{index + 1}", resource_id=resource_id,
                title="ENG-1 status change",
                payload={"source": "jira", "work_item_id": "ENG-1", "to_status": status},
                source_created_at=changed_at, source_updated_at=changed_at,
            ))
        current_stories = [
            SimpleNamespace(
                resource_id=resource_id, external_id=work_item_id,
                payload={"source": "jira", "issue_type": "Story", "status": state},
            )
            for work_item_id, state in (("ENG-1", "Done"), ("ENG-2", "Development"))
        ]
        phase_mapping = {
            "requirements": "requirements", "development": "development",
            "qa": "qa", "release": "release", "done": "done",
        }
        with patch(
            "app.project_card_metrics._current_story_inventory",
            return_value=([(current_stories[0], "done"), (current_stories[1], "development")], None, 1),
        ), patch(
            "app.project_card_metrics._selected_story_history_error",
            return_value=None,
        ), patch(
            "app.project_card_metrics._configured_workflow_phase_statuses",
            return_value={resource_id: phase_mapping},
        ):
            result = _metric_value(
                Mock(), SimpleNamespace(id="bottleneck-project", workspace_id="bottleneck-workspace"),
                "Bottleneck Analysis", rows,
            )
            with patch("app.project_card_metrics._work_item_phase_averages", return_value={"development": 22.4 / 86400}):
                short_result = _metric_value(
                    Mock(), SimpleNamespace(id="bottleneck-project", workspace_id="bottleneck-workspace"),
                    "Bottleneck Analysis", rows,
                )

        self.assertEqual("Requirements / Development · 2.0d", result["metric"]["value"])
        self.assertEqual("Development · 22.4s", short_result["metric"]["value"])
        self.assertIsNone(short_result["bottleneck_analysis"]["phases"][0]["mean_seconds"])
        phases = result["bottleneck_analysis"]["phases"]
        self.assertEqual(["Requirements", "Development"], [p["label"] for p in phases if p["longest"]])
        self.assertEqual(172800, phases[0]["mean_seconds"])
        self.assertEqual("2.0d", phases[0]["duration"])
        self.assertEqual("longest observed mapped phase", result["metric"]["label"])
        self.assertIn(
            {"label": "Longest observed phase(s)", "value": "Requirements, Development · 2.0d"},
            result["details"],
        )
        self.assertIn(
            {"label": "Risk classification", "value": "N/A · no approved threshold configured"},
            result["details"],
        )
        self.assertIn({"label": "Current mapped stories", "value": "2"}, result["details"])
        self.assertIn({"label": "Completed mapped story cycles", "value": "1"}, result["details"])
        self.assertEqual("selected_jira_azure_devops_story_status_history", result["provenance"]["source"])
        self.assertNotIn("ENG-1", str(result["details"]))

    def test_bottleneck_analysis_withholds_incomplete_selected_history(self) -> None:
        resource_id = "jira-bottleneck-resource"
        changed_dates = [
            datetime(2026, 9, day, 8, 0, tzinfo=timezone.utc)
            for day in (1, 3, 5, 6, 7)
        ]
        statuses = ["Requirements", "Development", "QA", "Release", "Done"]
        rows = [SimpleNamespace(
            object_type="work_item_history_sync", external_id="ENG", resource_id=resource_id,
            payload={"source": "jira", "status": "completed", "issues_seen": 2},
        )]
        for index, (status, changed_at) in enumerate(zip(statuses, changed_dates)):
            rows.append(SimpleNamespace(
                object_type="work_item_transition", external_id=f"ENG-1:{index + 1}", resource_id=resource_id,
                title="ENG-1 status change",
                payload={"source": "jira", "work_item_id": "ENG-1", "to_status": status},
                source_created_at=changed_at, source_updated_at=changed_at,
            ))
        current_stories = [
            SimpleNamespace(
                resource_id=resource_id, external_id=work_item_id,
                payload={"source": "jira", "issue_type": "Story", "status": "Done"},
            )
            for work_item_id in ("ENG-1", "ENG-2")
        ]
        phase_mapping = {
            "requirements": "requirements", "development": "development",
            "qa": "qa", "release": "release", "done": "done",
        }
        with patch(
            "app.project_card_metrics._current_story_inventory",
            return_value=([(story, "done") for story in current_stories], None, 1),
        ), patch(
            "app.project_card_metrics._selected_story_history_error",
            return_value="Complete status history is required for every selected Jira/Azure DevOps project.",
        ), patch(
            "app.project_card_metrics._configured_workflow_phase_statuses",
            return_value={resource_id: phase_mapping},
        ):
            result = _metric_value(
                Mock(), SimpleNamespace(id="bottleneck-project", workspace_id="bottleneck-workspace"),
                "Bottleneck Analysis", rows,
            )

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("complete status history", result["description"].casefold())
        self.assertIn(
            {"label": "Current mapped stories", "value": "2"},
            result["details"],
        )
        self.assertIn({"label": "Completed mapped story cycles", "value": "N/A"}, result["details"])

    def test_bottleneck_analysis_rolls_up_authorized_workspace_story_history(self) -> None:
        resource_id = "jira-workspace-bottleneck-resource"
        changed_dates = [
            datetime(2026, 9, day, 8, 0, tzinfo=timezone.utc)
            for day in (1, 3, 5, 6, 7)
        ]
        statuses = ["Requirements", "Development", "QA", "Release", "Done"]
        rows = [SimpleNamespace(
            object_type="work_item_history_sync", external_id="ENG", resource_id=resource_id,
            payload={"source": "jira", "status": "completed", "issues_seen": 1},
        )]
        for index, (status, changed_at) in enumerate(zip(statuses, changed_dates)):
            rows.append(SimpleNamespace(
                object_type="work_item_transition", external_id=f"ENG-1:{index + 1}", resource_id=resource_id,
                payload={"source": "jira", "work_item_id": "ENG-1", "to_status": status},
                source_created_at=changed_at, source_updated_at=changed_at,
            ))
        current_story = SimpleNamespace(
            resource_id=resource_id, external_id="ENG-1",
            payload={"source": "jira", "issue_type": "Story", "status": "Done"},
        )
        phase_mapping = {
            "requirements": "requirements", "development": "development",
            "qa": "qa", "release": "release", "done": "done",
        }
        db = Mock()
        db.scalars.return_value.all.return_value = []
        workspace_id = "bottleneck-workspace"
        with patch(
            "app.project_card_metrics._live_workspace_source_rows",
            return_value=rows,
        ), patch(
            "app.project_card_metrics._current_story_inventory",
            return_value=([(current_story, "done")], None, 1),
        ), patch(
            "app.project_card_metrics._selected_story_history_error",
            return_value=None,
        ), patch(
            "app.project_card_metrics._configured_workflow_phase_statuses",
            return_value={resource_id: phase_mapping},
        ):
            result = _workspace_metric_value(
                db, SimpleNamespace(id=workspace_id, name="Workspace"), "Bottleneck Analysis",
            )

        self.assertEqual("Requirements / Development · 2.0d", result["metric"]["value"])
        self.assertEqual(workspace_id, result["provenance"]["workspace_id"])
        self.assertEqual("workspace_selected_jira_azure_devops_story_status_history", result["provenance"]["source"])
        self.assertIn("across this workspace", result["description"])

    def test_quality_trend_compares_latest_and_prior_junit_uploads(self) -> None:
        project = SimpleNamespace(id="project-1")
        latest = SimpleNamespace(
            kind="test_result", artifact_format="junit", file_name="latest.xml",
            created_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
            summary_json={"tests": 10, "passed": 9, "failures": 1, "errors": 0},
        )
        previous = SimpleNamespace(
            kind="test_result", artifact_format="junit", file_name="previous.xml",
            created_at=datetime(2026, 9, 29, 10, 0, tzinfo=timezone.utc),
            summary_json={"tests": 10, "passed": 7, "failures": 3, "errors": 0},
        )

        result = _metric_value(None, project, "Quality Trends", [], [previous, latest])

        self.assertEqual("90.0%", result["metric"]["value"])
        self.assertEqual(2, result["provenance"]["record_count"])
        self.assertIn({"label": "Prior report pass rate", "value": "70.0%"}, result["details"])
        self.assertIn({"label": "Change vs prior upload", "value": "+20.0 percentage points"}, result["details"])
        history = next(detail["value"] for detail in result["details"] if detail["label"] == "Recent run history (oldest first)")
        self.assertEqual("2026-09-29 10:00Z 70.0% (7/10); 2026-09-30 10:00Z 90.0% (9/10)", history)

    def test_quality_run_history_is_bounded_and_normalizes_timestamps_to_utc(self) -> None:
        points = [
            (datetime(2026, 9, 24, 10, 0, tzinfo=timezone.utc), 10, 4),
            (datetime(2026, 9, 25, 10, 0, tzinfo=timezone.utc), 10, 5),
            (datetime(2026, 9, 26, 10, 0, tzinfo=timezone.utc), 10, 6),
            (datetime(2026, 9, 27, 10, 0, tzinfo=timezone.utc), 10, 7),
            (datetime(2026, 9, 28, 10, 0, tzinfo=timezone.utc), 10, 8),
            (datetime(2026, 9, 29, 10, 0, tzinfo=timezone.utc), 10, 9),
            (datetime(2026, 9, 30, 12, 0), 10, 10),
        ]

        history = _format_quality_run_history(points)

        self.assertEqual(4, history.count(";"))
        self.assertNotIn("2026-09-24", history)
        self.assertIn("2026-09-26 10:00Z 60.0% (6/10)", history)
        self.assertIn("2026-09-30 12:00Z 100.0% (10/10)", history)

    def test_quality_trend_prefers_current_azure_pipeline_runs_over_uploaded_junit(self) -> None:
        project = SimpleNamespace(id="project-1")
        run_rows = [
            SimpleNamespace(
                object_type="test_result", external_id="run-older", resource_id="azure-resource",
                source_updated_at=datetime(2026, 9, 27, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "tests": 10, "passed": 8, "state": "completed", "automated": True, "summary_complete": True},
            ),
            SimpleNamespace(
                object_type="test_result", external_id="run-old", resource_id="azure-resource",
                source_updated_at=datetime(2026, 9, 28, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "tests": 10, "passed": 6, "state": "completed", "automated": True, "summary_complete": True},
            ),
            SimpleNamespace(
                object_type="test_result", external_id="run-current", resource_id="azure-resource",
                source_updated_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "tests": 10, "passed": 9, "state": "completed", "automated": True, "summary_complete": True},
            ),
            SimpleNamespace(
                object_type="test_result", external_id="run-stale", resource_id="azure-resource",
                source_updated_at=datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "tests": 10, "passed": 0, "state": "completed", "automated": True, "summary_complete": True},
            ),
            SimpleNamespace(
                object_type="azure_pipeline_sync", external_id="project-ado", resource_id="azure-resource",
                source_updated_at=datetime(2026, 10, 2, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "status": "completed", "test_run_ids": ["run-older", "run-old", "run-current"], "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1},
            ),
        ]
        uploaded = [
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="unrelated-upload.xml",
                created_at=datetime(2026, 10, 3, 10, 0, tzinfo=timezone.utc),
                summary_json={"tests": 100, "passed": 100},
            ),
        ]

        result = _metric_value(None, project, "Quality Trends", run_rows, uploaded)

        self.assertEqual("90.0%", result["metric"]["value"])
        self.assertEqual("azure_pipelines_test_run_summaries", result["provenance"]["source"])
        self.assertEqual(3, result["provenance"]["record_count"])
        self.assertIn({"label": "Prior pipeline run pass rate", "value": "60.0%"}, result["details"])
        self.assertIn({"label": "Change vs prior pipeline run", "value": "+30.0 percentage points"}, result["details"])
        history = next(detail["value"] for detail in result["details"] if detail["label"] == "Recent run history (oldest first)")
        self.assertIn("2026-09-27 10:00Z 80.0% (8/10)", history)
        self.assertIn("2026-09-30 10:00Z 90.0% (9/10)", history)
        self.assertNotIn("run-stale", str(result))

    def test_quality_trend_uses_latest_complete_testrail_run_summaries_in_project_and_workspace(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        try:
            with Session(engine) as db:
                user = User(id="testrail-quality-user", subject="testrail-quality-user", display_name="QA User", role="Admin")
                workspace = Workspace(id="testrail-quality-workspace", name="TestRail Workspace", slug="testrail-quality-workspace")
                project = Project(id="testrail-quality-project", workspace_id=workspace.id, name="TestRail Project", slug="testrail-quality-project")
                connection = IntegrationConnection(
                    id="testrail-quality-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by=user.id, provider="testrail", external_account_id="testrail-account",
                    auth_type="basic", credential_ciphertext="encrypted-only", status="connected",
                )
                resource = IntegrationResource(
                    id="testrail-quality-resource", connection_id=connection.id, resource_type="testrail_project",
                    external_id="7", name="TestRail project", selected=True,
                )
                latest_at = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
                prior_at = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
                sync = IntegrationSyncRun(
                    id="testrail-quality-sync", connection_id=connection.id, status="completed",
                    started_at=datetime(2026, 10, 2, 11, 0, tzinfo=timezone.utc), completed_at=latest_at,
                )
                def status_counts(passed: int, failed: int, custom: int) -> dict[str, int]:
                    return {
                        "passed": passed,
                        "blocked": 0,
                        "untested": 0,
                        "retest": 0,
                        "failed": failed,
                        "custom_status1": custom,
                    }

                runs = [
                    SourceRecord(
                        id="testrail-quality-run-prior", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="test_result", external_id="900",
                        title="TestRail run 900",
                        payload={"source": "testrail", "state": "completed", "summary_complete": True, "tests": 10, "passed": 5, "status_counts": status_counts(5, 5, 0)},
                        source_updated_at=prior_at, ingested_at=prior_at,
                    ),
                    SourceRecord(
                        id="testrail-quality-run-latest", workspace_id=workspace.id, project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id, object_type="test_result", external_id="901",
                        title="TestRail run 901",
                        payload={"source": "testrail", "state": "completed", "summary_complete": True, "tests": 10, "passed": 7, "status_counts": status_counts(7, 1, 2)},
                        source_updated_at=latest_at, ingested_at=latest_at,
                    ),
                ]
                marker = SourceRecord(
                    id="testrail-quality-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="testrail_test_run_sync",
                    external_id="7", title="TestRail completed runs",
                    payload={
                        "source": "testrail", "status": "completed", "test_run_inventory_complete": True,
                        "test_run_ids": ["900", "901"], "test_runs_seen": 2,
                    },
                    source_updated_at=latest_at, ingested_at=latest_at,
                )
                db.add_all([user, workspace, project, connection, resource, sync, marker, *runs])
                db.flush()
                source_rows = db.scalars(select(SourceRecord).where(SourceRecord.project_id == project.id)).all()

                project_result = _metric_value(db, project, "Quality Trends", source_rows, [])
                workspace_result = _workspace_evidence_metric_value(
                    db, workspace, "Quality Trends", *CARD_METRIC_RULES[normalize_title("Quality Trends")],
                )

                self.assertEqual("70.0%", project_result["metric"]["value"])
                self.assertEqual("testrail_completed_test_run_summaries", project_result["provenance"]["source"])
                self.assertIn({"label": "Prior test run pass rate", "value": "50.0%"}, project_result["details"])
                self.assertIn({"label": "Change vs prior test run", "value": "+20.0 percentage points"}, project_result["details"])
                self.assertIn("2026-10-02 12:00Z 70.0% (7/10)", str(project_result["details"]))
                self.assertEqual("70.0%", workspace_result["metric"]["value"])
                self.assertEqual("workspace_testrail_test_runs", workspace_result["provenance"]["source"])
                self.assertIn("TestRail Project (TestRail):", str(workspace_result["details"]))
                self.assertNotIn("encrypted-only", str(project_result) + str(workspace_result))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_incomplete_selected_testrail_run_inventory_does_not_fall_back_to_junit(self) -> None:
        project = SimpleNamespace(id="project-1")
        now = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
        db = Mock()
        db.execute.return_value.all.return_value = [("testrail-resource", "testrail-connection")]
        latest_sync = SimpleNamespace(status="completed", started_at=now - timedelta(minutes=2))
        marker = SimpleNamespace(
            object_type="testrail_test_run_sync", resource_id="testrail-resource", id="partial-marker",
            source_updated_at=now, ingested_at=now,
            payload={
                "source": "testrail", "status": "partial", "test_run_inventory_complete": False,
                "test_run_ids": ["901"], "test_runs_seen": 1,
            },
        )
        uploaded = [SimpleNamespace(
            kind="test_result", artifact_format="junit", file_name="valid.xml",
            created_at=now, summary_json={"tests": 10, "passed": 10},
        )]

        with patch("app.project_card_metrics._project_integration_syncs", return_value=([], {"testrail-connection": latest_sync})):
            result = _metric_value(db, project, "Quality Trends", [marker], uploaded)

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("TestRail completed-run inventory is incomplete", result["provenance"]["reason"])

    def test_sprint_qa_card_shows_current_context_without_claiming_a_gate_verdict(self) -> None:
        project = SimpleNamespace(id="project-1")
        progress = {
            "sprint_count": 2,
            "done_mapping_available": True,
            "blocked_mapping_available": True,
            "items": [{"state": "completed", "blocked": False}, {"state": "in_progress", "blocked": True}, {"state": "not_started", "blocked": False}],
            "sprint_risk_evidence": [{"source": "jira", "name": "Sprint A"}, {"source": "azure_devops", "name": "Iteration B"}],
            "sprint_scopes": [
                {"source": "jira", "name": "Sprint A", "observed_at": "2026-11-14T00:00:00+00:00", "done_mapping_available": True, "blocked_mapping_available": True, "items": [{"state": "in_progress", "blocked": True}]},
                {"source": "azure_devops", "name": "Iteration B", "observed_at": "2026-11-14T00:00:00+00:00", "done_mapping_available": True, "blocked_mapping_available": False, "items": [{"state": "not_started", "blocked": False}, {"state": "completed", "blocked": False}]},
            ],
        }
        with patch("app.project_card_metrics._current_sprint_progress_inventory", return_value=(progress, None, 2)):
            card = _metric_value(Mock(), project, "Sprint QA Gate", [])
        self.assertEqual("N/A", card["metric"]["value"])
        self.assertIn("do not establish QA or release readiness", card["description"])
        details = card["details"]
        self.assertIn({"label": "Sprint scopes at last sync", "value": "2"}, details)
        self.assertIn({"label": "Unfinished work items", "value": "2"}, details)
        self.assertIn({"label": "Blocked unfinished work", "value": "1"}, details)
        self.assertIn({"label": "jira · Sprint A", "value": "1 work item · 1 unfinished · 1 blocked unfinished · observed 2026-11-14T00:00:00+00:00"}, details)
        self.assertIn({"label": "azure_devops · Iteration B", "value": "2 work items · 1 unfinished · N/A blocked unfinished · observed 2026-11-14T00:00:00+00:00"}, details)
        progress["blocked_mapping_available"] = False
        with patch("app.project_card_metrics._current_sprint_progress_inventory", return_value=(progress, None, 2)):
            card = _metric_value(Mock(), project, "Sprint QA Gate", [])
        self.assertTrue(next(item for item in card["details"] if item["label"] == "Blocked unfinished work")["value"].startswith("N/A"))
        with patch("app.project_card_metrics._current_sprint_progress_inventory", return_value=(None, "Sync incomplete.", 0)):
            card = _metric_value(Mock(), project, "Sprint QA Gate", [])
        self.assertIn("Sync incomplete", card["details"][0]["value"])

    def test_testrail_runs_feed_recent_executions_but_not_automated_execution(self) -> None:
        project = SimpleNamespace(id="project-1")
        completed_at = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
        run = SimpleNamespace(
            object_type="test_result", external_id="901", resource_id="testrail-resource",
            source_updated_at=completed_at, ingested_at=completed_at,
            title="TestRail run 901",
            payload={
                "source": "testrail", "state": "completed", "summary_complete": True,
                "tests": 10, "passed": 7, "failed": 2,
                "status_counts": {"passed": 7, "blocked": 0, "untested": 0, "retest": 0, "failed": 2, "custom_status1": 1},
            },
        )
        earlier = SimpleNamespace(
            object_type="test_result", external_id="900", resource_id="testrail-resource",
            source_updated_at=completed_at - timedelta(hours=1), ingested_at=completed_at,
            title="TestRail run 900",
            payload={"source": "testrail", "state": "completed", "summary_complete": True,
                     "tests": 10, "passed": 8, "failed": 1,
                     "status_counts": {"passed": 8, "blocked": 0, "untested": 0, "retest": 0, "failed": 1, "custom_status1": 1}},
        )
        marker = SimpleNamespace(
            object_type="testrail_test_run_sync", external_id="7", resource_id="testrail-resource",
            source_updated_at=completed_at, ingested_at=completed_at, id="testrail-run-marker",
            payload={
                "source": "testrail", "status": "completed", "test_run_inventory_complete": True,
                "test_run_ids": ["901", "900"], "test_runs_seen": 2,
            },
        )
        source_rows = [earlier, run, marker]
        db = Mock()
        db.execute.return_value.all.return_value = [("testrail-resource", "testrail-connection")]
        latest_sync = SimpleNamespace(status="completed", started_at=completed_at - timedelta(minutes=1))

        with patch("app.project_card_metrics._project_integration_syncs", return_value=([], {"testrail-connection": latest_sync})):
            recent = _metric_value(db, project, "Recent Executions", source_rows, [])
            automated = _metric_value(db, project, "Automated Execution", source_rows, [])

        self.assertEqual("2", recent["metric"]["value"])
        self.assertEqual("completed test runs", recent["metric"]["label"])
        self.assertEqual("selected_testrail_completed_run_summaries", recent["provenance"]["source"])
        self.assertIn({"label": "Failed", "value": "2"}, recent["details"])
        recent_rows = [item for item in recent["details"] if item["label"].startswith("Recent run ")]
        self.assertEqual(["Recent run 1 · TestRail run 901", "Recent run 2 · TestRail run 900"], [item["label"] for item in recent_rows])
        self.assertIn("passed 7 · failed 2", recent_rows[0]["value"])
        self.assertEqual("N/A", automated["metric"]["value"])

    def test_quality_trend_prefers_execution_timestamps_and_combines_shards(self) -> None:
        project = SimpleNamespace(id="project-1")
        reports = [
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="previous.xml",
                created_at=datetime(2026, 10, 2, 10, 0, tzinfo=timezone.utc),
                summary_json={"tests": 10, "passed": 7, "execution_started_at": "2026-09-29T02:00:00+00:00"},
            ),
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="older.xml",
                created_at=datetime(2026, 9, 29, 10, 0, tzinfo=timezone.utc),
                summary_json={"tests": 10, "passed": 8, "execution_started_at": "2026-09-28T02:00:00+00:00"},
            ),
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="latest-shard-a.xml",
                created_at=datetime(2026, 9, 25, 10, 0, tzinfo=timezone.utc),
                summary_json={"tests": 10, "passed": 9, "execution_started_at": "2026-09-30T02:00:00+00:00"},
            ),
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="latest-shard-b.xml",
                created_at=datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc),
                summary_json={"tests": 5, "passed": 4, "execution_started_at": "2026-09-30T02:00:00+00:00"},
            ),
        ]

        result = _metric_value(None, project, "Quality Trends", [], reports)

        self.assertEqual("86.7%", result["metric"]["value"])
        self.assertEqual("junit_execution_timestamps", result["provenance"]["source"])
        self.assertEqual(4, result["provenance"]["record_count"])
        self.assertIn({"label": "Prior report pass rate", "value": "70.0%"}, result["details"])
        self.assertIn({"label": "Change vs prior execution", "value": "+16.7 percentage points"}, result["details"])
        self.assertIn({"label": "Reports in latest execution", "value": "2"}, result["details"])
        history = next(detail["value"] for detail in result["details"] if detail["label"] == "Recent run history (oldest first)")
        self.assertIn("2026-09-28 02:00Z 80.0% (8/10)", history)
        self.assertIn("2026-09-30 02:00Z 86.7% (13/15)", history)

    def test_flaky_test_register_uses_explicit_junit_retry_annotations(self) -> None:
        project = SimpleNamespace(id="project-1")
        report = SimpleNamespace(
            kind="test_result", artifact_format="junit", file_name="retry-report.xml",
            created_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
            summary_json={
                "explicit_flaky_count": 2,
                "test_cases": [
                    {"case_key": "case-a", "classname": "engos.AuthTests", "name": "login retries", "explicit_flaky": True},
                    {"case_key": "case-b", "classname": "engos.ApiTests", "name": "rate limit retries", "explicit_flaky": True},
                    {"case_key": "case-c", "classname": "engos.ApiTests", "name": "regular test", "explicit_flaky": False},
                ],
            },
        )

        result = _metric_value(None, project, "Flaky Test Register", [], [report])

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("explicit_junit_retry_annotations", result["provenance"]["source"])
        self.assertIn({"label": "engos.AuthTests.login retries", "value": "Provider marked flaky"}, result["details"])

    def test_flaky_test_register_shows_bounded_current_azure_run_history(self) -> None:
        project = SimpleNamespace(id="azure-flake-history-project")
        resource_id = "azure-flake-history-resource"
        runs = [
            SimpleNamespace(
                object_type="test_result", external_id="flake-old", resource_id=resource_id,
                title="Old run", source_updated_at=datetime(2026, 9, 28, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "state": "completed", "automated": True, "flaky_metadata_available": True, "explicit_flaky_count": 1, "flaky_statistics_validation_version": 1},
            ),
            SimpleNamespace(
                object_type="test_result", external_id="flake-zero", resource_id=resource_id,
                title="Zero run", source_updated_at=datetime(2026, 9, 29, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "state": "completed", "automated": True, "flaky_metadata_available": True, "explicit_flaky_count": 0, "flaky_statistics_validation_version": 1},
            ),
            SimpleNamespace(
                object_type="test_result", external_id="flake-latest", resource_id=resource_id,
                title="Latest run", source_updated_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "state": "completed", "automated": True, "flaky_metadata_available": True, "explicit_flaky_count": 2, "flaky_statistics_validation_version": 1},
            ),
            SimpleNamespace(
                object_type="test_result", external_id="flake-stale", resource_id=resource_id,
                title="Stale run", source_updated_at=datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "state": "completed", "automated": True, "flaky_metadata_available": True, "explicit_flaky_count": 99, "flaky_statistics_validation_version": 1},
            ),
            SimpleNamespace(
                object_type="azure_pipeline_sync", external_id="ado-project", resource_id=resource_id,
                source_updated_at=datetime(2026, 10, 2, 10, 0, tzinfo=timezone.utc),
                payload={"source": "azure_pipelines", "status": "completed", "test_run_ids": ["flake-old", "flake-zero", "flake-latest"], "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1},
            ),
        ]

        result = _metric_value(None, project, "Flaky Test Register", runs)

        self.assertEqual("2", result["metric"]["value"])
        history = next(detail["value"] for detail in result["details"] if detail["label"] == "Recent Azure run history (UTC)")
        self.assertEqual("2026-09-28=1; 2026-09-29=0; 2026-09-30=2", history)
        self.assertNotIn("flake-stale", str(result))
        self.assertNotIn("2026-10-01", history)

    def test_flaky_history_is_limited_to_five_points_in_utc_chronological_order(self) -> None:
        points = [
            (datetime(2026, 9, day, 12, 0, tzinfo=timezone.utc), day % 3)
            for day in range(24, 31)
        ]

        history = _format_flaky_history(points)

        self.assertEqual(4, history.count(";"))
        self.assertNotIn("2026-09-24", history)
        self.assertIn("2026-09-26=2", history)
        self.assertTrue(history.endswith("2026-09-30=0"))

    def test_flaky_test_register_shows_junit_report_history_without_inventing_zero(self) -> None:
        project = SimpleNamespace(id="junit-flake-history-project")
        reports = [
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="old.xml",
                created_at=datetime(2026, 9, 28, 10, 0, tzinfo=timezone.utc),
                summary_json={"explicit_flaky_count": 1, "test_cases": []},
            ),
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="zero.xml",
                created_at=datetime(2026, 9, 29, 10, 0, tzinfo=timezone.utc),
                summary_json={"explicit_flaky_count": 0, "test_cases": []},
            ),
            SimpleNamespace(
                kind="test_result", artifact_format="junit", file_name="latest.xml",
                created_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
                summary_json={
                    "explicit_flaky_count": 2,
                    "test_cases": [{"case_key": "case-latest", "classname": "engos.Tests", "name": "latest retry", "explicit_flaky": True}],
                },
            ),
        ]

        result = _metric_value(None, project, "Flaky Test Register", [], reports)

        self.assertEqual("2", result["metric"]["value"])
        history = next(detail["value"] for detail in result["details"] if detail["label"] == "Recent JUnit report history (UTC)")
        self.assertEqual("2026-09-28=1; 2026-09-29=N/A; 2026-09-30=2", history)
        self.assertIn("N/A means no explicit retry/flaky annotation", result["description"])

    def test_flaky_test_register_does_not_infer_zero_from_unannotated_junit(self) -> None:
        project = SimpleNamespace(id="project-1")
        report = SimpleNamespace(
            kind="test_result", artifact_format="junit", file_name="plain-report.xml",
            created_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
            summary_json={"tests": 1, "explicit_flaky_count": 0, "test_cases": [
                {"case_key": "case-a", "classname": "engos.Tests", "name": "ordinary", "explicit_flaky": False},
            ]},
        )

        result = _metric_value(None, project, "Flaky Test Register", [], [report])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("explicit retry", result["provenance"]["reason"])

    def test_board_sync_uses_latest_persisted_work_management_run(self) -> None:
        project = SimpleNamespace(id="project-1")
        last_success = datetime(2026, 9, 29, 8, 0, tzinfo=timezone.utc)
        connections = [
            SimpleNamespace(
                id="conn-jira", provider="jira", status="connected", last_sync_at=last_success,
                last_error_code=None, credential_ciphertext="private-jira-secret",
            ),
            SimpleNamespace(
                id="conn-ado", provider="azure_devops", status="connected", last_sync_at=None,
                last_error_code=None, credential_ciphertext="private-ado-secret",
            ),
        ]
        latest_runs = [
            SimpleNamespace(
                id="run-jira-latest", connection_id="conn-jira", status="failed", records_saved=0,
                started_at=datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc),
            ),
            SimpleNamespace(
                id="run-ado-latest", connection_id="conn-ado", status="completed", records_saved=11,
                started_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
            ),
        ]
        db = Mock()
        db.scalars.side_effect = [
            SimpleNamespace(all=lambda: connections),
            SimpleNamespace(all=lambda: [run.id for run in latest_runs]),
            SimpleNamespace(all=lambda: latest_runs),
        ]

        result = _metric_value(db, project, "Board Sync", [], [])

        self.assertEqual("1/2", result["metric"]["value"])
        self.assertEqual("successful latest syncs", result["metric"]["label"])
        self.assertEqual("project_integration_sync_runs", result["provenance"]["source"])
        self.assertIn({"label": "Jira Cloud", "value": "Failed"}, result["details"])
        self.assertIn({"label": "Azure DevOps Boards", "value": "Completed · 11 saved"}, result["details"])
        self.assertNotIn("private-jira-secret", str(result))
        self.assertNotIn("private-ado-secret", str(result))

    def test_board_sync_includes_gitlab_but_does_not_claim_work_item_completeness(self) -> None:
        from app.project_card_metrics import _integration_sync_card
        connections = [SimpleNamespace(id='gitlab', provider='gitlab_ci'), SimpleNamespace(id='slack', provider='slack')]
        run = SimpleNamespace(status='completed', records_saved=7)
        result = _integration_sync_card(title='Board Sync', metric_id='work_management_sync', formula='latest integration runs',
            source='work_management_sync_runs', label='successful latest syncs', scope='project', scope_id='p',
            connections=connections, latest_syncs={'gitlab': run})
        self.assertEqual('1/1', result['metric']['value'])
        self.assertIn('does not by itself establish complete work-item coverage', result['description'])
        self.assertEqual(1, result['provenance']['record_count'])
        self.assertEqual('Completed · 7 saved', result['details'][0]['value'])

    @patch("app.project_card_metrics._redis_service_ready", return_value=True)
    def test_workspace_source_health_cards_use_only_authorized_workspace_syncs(self, _redis_probe: Mock) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, SourceRecord.__table__,
            IntegrationSyncRun.__table__, AuditEvent.__table__, EvidenceArtifact.__table__, WorkspaceInvitation.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__, AcceptanceCriterion.__table__, PlatformCredentialConfig.__table__,
            Conflict.__table__, ProviderIdentityMapping.__table__, UATSession.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        principal = Principal(subject="workspace-source-user", display_name="Workspace User", role="Admin")
        try:
            with Session(engine) as db:
                user = User(id="user-source", subject=principal.subject, display_name=principal.display_name, role="Admin")
                inactive_user = User(id="user-source-inactive", subject="inactive-workspace-user", display_name="Private Inactive Member", role="Developer", is_active=False)
                workspace = Workspace(id="workspace-source", name="Source Workspace", slug="source-workspace")
                project = Project(id="project-source", workspace_id=workspace.id, name="Source Project", slug="source-project", configuration={"compliance": ["SOC 2", "ISO 27001"]})
                foreign_workspace = Workspace(id="workspace-foreign", name="Foreign Workspace", slug="foreign-workspace")
                foreign_project = Project(id="project-foreign", workspace_id=foreign_workspace.id, name="Foreign Project", slug="foreign-project")
                db.add_all([user, inactive_user, workspace, project, foreign_workspace, foreign_project])
                db.flush()
                db.add_all([
                    WorkspaceMembership(id="membership-source", workspace_id=workspace.id, user_id=user.id, role="Admin"),
                    WorkspaceMembership(id="membership-source-inactive", workspace_id=workspace.id, user_id=inactive_user.id, role="Developer"),
                    WorkspaceInvitation(
                        id="invitation-source", workspace_id=workspace.id, email="invitee-private@example.test",
                        role="Developer", token_hash="b" * 64, status="pending", created_by=user.id,
                        expires_at=datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc),
                    ),
                    AuditEvent(id="audit-source-project", actor_user_id=user.id, actor_name="Private Workspace Admin", action="project.synced", entity_type="project", entity_id=project.id, details={"workspace_id": workspace.id}, created_at=now),
                    AuditEvent(id="audit-source-invitation", actor_user_id=user.id, actor_name="Private Workspace Admin", action="workspace.invitation_created", entity_type="workspace_invitation", entity_id="invitation-source", details={"role": "Developer"}, created_at=now),
                    AuditEvent(id="audit-foreign-project", actor_user_id=inactive_user.id, actor_name="Private Inactive Member", action="project.private_action", entity_type="project", entity_id=foreign_project.id, details={"workspace_id": foreign_workspace.id}, created_at=now),
                ])
                db.add_all([
                    IntegrationConnection(
                        id="connection-jira", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                        provider="jira", external_account_id="jira-account", auth_type="api_token",
                        credential_ciphertext="jira-private-credential", status="connected",
                    ),
                    IntegrationConnection(
                        id="connection-github", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                        provider="github", external_account_id="github-account", auth_type="personal_access_token",
                        credential_ciphertext="github-private-credential", status="connected",
                    ),
                    IntegrationSyncRun(
                        id="jira-old-success", connection_id="connection-jira", status="completed", records_saved=8,
                        started_at=datetime(2026, 9, 29, 8, 0, tzinfo=timezone.utc),
                    ),
                    IntegrationSyncRun(
                        id="jira-latest-failure", connection_id="connection-jira", status="failed", records_saved=0,
                        started_at=datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc),
                    ),
                    IntegrationSyncRun(
                        id="github-latest-success", connection_id="connection-github", status="completed", records_saved=14,
                        started_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc),
                    ),
                ])
                db.flush()

                response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id=None,
                        workspace_id=workspace.id,
                        view="dashboard",
                        role="Admin",
                        card_titles=[
                            "Sync Health", "Board Sync", "Source Data Health", "Workspace Overview",
                            "Workspace Members", "RBAC & Security", "Members & Activity", "Audit Trail", "Admin Actions",
                            "Workspace Health", "Projects", "AI Provider", "Compliance Tags", "API Credentials",
                            "Webhook Health", "Notifications", "Permission Matrix", "Traceability Service Status", "Release Service Health",
                        ],
                    ),
                    principal,
                    db,
                )
                by_title = {card["title"]: card for card in response["cards"]}

                self.assertEqual(workspace.id, response["workspace_id"])
                self.assertEqual("1/2", by_title["Sync Health"]["metric"]["value"])
                self.assertEqual("0/1", by_title["Board Sync"]["metric"]["value"])
                self.assertIn({"label": "Jira Cloud", "value": "Failed"}, by_title["Board Sync"]["details"])
                self.assertEqual("1/2", by_title["Source Data Health"]["metric"]["value"])
                self.assertEqual("1", by_title["Workspace Overview"]["metric"]["value"])
                self.assertEqual("1", by_title["Projects"]["metric"]["value"])
                self.assertEqual("2", by_title["API Credentials"]["metric"]["value"])
                self.assertEqual("N/A", by_title["Webhook Health"]["metric"]["value"])
                self.assertIn("inbound integration sync status is not webhook health", by_title["Webhook Health"]["description"])
                self.assertIn({"label": "Gateway", "value": "N/A"}, by_title["Webhook Health"]["details"])
                self.assertIn({"label": "AI usage alert", "value": "N/A"}, by_title["Notifications"]["details"])
                permission_matrix = by_title["Permission Matrix"]
                self.assertEqual("31", permission_matrix["metric"]["value"])
                self.assertEqual("guarded API actions", permission_matrix["metric"]["label"])
                self.assertIn("not a completed permissions audit", permission_matrix["description"])
                self.assertIn({"label": "Matrix status", "value": "Defined · 31 API action rules"}, permission_matrix["details"])
                self.assertIn({"label": "Session timeout", "value": "N/A"}, permission_matrix["details"])
                self.assertIn({"label": "Permission: Review generated test cases", "value": "QA Engineer, QA Lead, Admin, Administrator"}, permission_matrix["details"])
                self.assertTrue(any(
                    detail["label"] == "Permission: Manage provider identity mappings"
                    and detail["value"].startswith("QA Lead, Admin, Administrator;")
                    and "integration owner" in detail["value"].casefold()
                    for detail in permission_matrix["details"]
                ))
                self.assertIn({"label": "Requirements evidence API status", "value": "N/A"}, by_title["Traceability Service Status"]["details"])
                self.assertIn({"label": "Synthetic checks", "value": "N/A"}, by_title["Release Service Health"]["details"])
                credential_details = {
                    detail["label"]: detail["value"]
                    for detail in by_title["API Credentials"]["details"]
                }
                self.assertEqual("Server-side integration records", credential_details["Credential source"])
                self.assertEqual("2 connected integrations", credential_details["Connected integrations"])
                self.assertEqual("Never returned by the live card API", credential_details["Secret values"])
                self.assertEqual("N/A · rotation telemetry is not collected", credential_details["Rotation status"])
                project_details = {detail["label"]: detail["value"] for detail in by_title["Projects"]["details"]}
                self.assertIn("N/A", project_details["Project health"])
                self.assertEqual("2 connected sources", project_details["Project integrations"])
                self.assertEqual("1/2 successful", project_details["Source sync status"])
                self.assertEqual(now.isoformat(), project_details["Latest project update"])
                project_scoped_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                            project_id=project.id,
                            workspace_id=None,
                            view="admin",
                            role="Admin",
                            card_titles=[
                                "Projects", "Workspace Health", "API Credentials", "Webhook Health", "Notifications",
                                "Permission Matrix", "Traceability Service Status", "Release Service Health",
                            ],
                    ),
                    principal,
                    db,
                )
                self.assertEqual(workspace.id, project_scoped_response["workspace_id"])
                project_scoped_details = {
                    detail["label"]: detail["value"]
                    for detail in project_scoped_response["cards"][0]["details"]
                }
                for label in ("Project health", "Project integrations", "Source sync status", "Latest project update"):
                    self.assertEqual(project_details[label], project_scoped_details[label])
                project_health_details = {
                    detail["label"]: detail["value"]
                    for detail in project_scoped_response["cards"][1]["details"]
                }
                for label in ("Compute budget", "API rate limit", "Storage", "Multi-tenant", "Active workspaces", "Roles configured"):
                    self.assertEqual("N/A", project_health_details[label])
                project_credentials = {
                    detail["label"]: detail["value"]
                    for detail in project_scoped_response["cards"][2]["details"]
                }
                self.assertEqual("2", project_scoped_response["cards"][2]["metric"]["value"])
                self.assertEqual(credential_details, project_credentials)
                project_admin_cards = {card["title"]: card for card in project_scoped_response["cards"]}
                for title in ("Webhook Health", "Notifications", "Traceability Service Status", "Release Service Health"):
                    self.assertEqual("N/A", project_admin_cards[title]["metric"]["value"])
                    self.assertTrue(project_admin_cards[title]["details"])
                self.assertEqual("31", project_admin_cards["Permission Matrix"]["metric"]["value"])
                self.assertEqual(permission_matrix["details"], project_admin_cards["Permission Matrix"]["details"])
                self.assertEqual("2", by_title["Workspace Members"]["metric"]["value"])
                self.assertIn({"label": "Active members", "value": "1"}, by_title["Members & Activity"]["details"])
                self.assertIn({"label": "Inactive members", "value": "1"}, by_title["Members & Activity"]["details"])
                self.assertEqual("2", by_title["RBAC & Security"]["metric"]["value"])
                self.assertEqual("2", by_title["Audit Trail"]["metric"]["value"])
                self.assertIn({"label": "Category: IAM events", "value": "1"}, by_title["Audit Trail"]["details"])
                self.assertEqual("2", by_title["Admin Actions"]["metric"]["value"])
                self.assertEqual("Healthy", by_title["Workspace Health"]["metric"]["value"])
                self.assertIn("Redis", by_title["Workspace Health"]["metric"]["label"])
                self.assertIn("other services are not asserted", by_title["Workspace Health"]["description"])
                workspace_health_details = {
                    detail["label"]: detail["value"]
                    for detail in by_title["Workspace Health"]["details"]
                }
                for label in ("Compute budget", "API rate limit", "Storage", "Multi-tenant", "Active workspaces", "Roles configured"):
                    self.assertEqual("N/A", workspace_health_details[label])
                self.assertNotEqual("N/A", by_title["AI Provider"]["metric"]["value"])
                self.assertEqual("server_configuration", by_title["AI Provider"]["provenance"]["source"])
                self.assertEqual("2", by_title["Compliance Tags"]["metric"]["value"])
                self.assertIn("control evidence is not implied", by_title["Compliance Tags"]["status_line"])
                self.assertNotIn("Private Workspace Admin", str(response))
                self.assertNotIn("Private Inactive Member", str(response))
                self.assertNotIn("invitee-private@example.test", str(response))
                self.assertNotIn("b" * 64, str(response))
                self.assertNotIn("jira-private-credential", str(response))
                self.assertNotIn("github-private-credential", str(response))
                self.assertNotIn("jira-private-credential", str(project_scoped_response))
                self.assertNotIn("github-private-credential", str(project_scoped_response))

                with self.assertRaises(HTTPException) as raised:
                    get_live_card_metrics(
                        LiveCardMetricsInput(
                            project_id=None,
                            workspace_id=foreign_workspace.id,
                            view="dashboard",
                            role="Admin",
                            card_titles=["Source Data Health"],
                        ),
                        principal,
                        db,
                    )
                self.assertEqual(404, raised.exception.status_code)
        finally:
            engine.dispose()

    def test_generated_acceptance_criteria_and_test_coverage_are_current_in_project_and_workspace(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, Requirement.__table__,
            RISession.__table__, AnalysisRun.__table__, AcceptanceCriterion.__table__, GeneratedTestCase.__table__, GeneratedTestCaseAssignment.__table__, GeneratedTestCaseReview.__table__, AuditEvent.__table__, WorkspaceMembership.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        try:
            with Session(engine) as db:
                user = User(id="ac-metric-user", subject="ac-metric-user", display_name="AC Metrics", role="Admin")
                workspace = Workspace(id="ac-metric-workspace", name="AC Metrics", slug="ac-metrics")
                project = Project(id="ac-metric-project", workspace_id=workspace.id, name="AC Metrics", slug="ac-metrics")
                empty_project = Project(id="ac-metric-empty-project", workspace_id=workspace.id, name="No RI Data", slug="no-ri-data")
                requirement = Requirement(
                    id="ac-metric-requirement", workspace_id=workspace.id, project_id=project.id,
                    title="Create a secure account", description="Users can create an account securely.", created_by=user.id,
                )
                uncovered_requirement = Requirement(
                    id="ac-metric-uncovered-requirement", workspace_id=workspace.id, project_id=project.id,
                    title="Reset account access", description="Users can recover access safely.", created_by=user.id,
                )
                db.add_all([user, workspace, project, empty_project, requirement, uncovered_requirement])
                db.flush()
                db.add(WorkspaceMembership(
                    id="ac-metric-membership",
                    workspace_id=workspace.id,
                    user_id=user.id,
                    role="QA Lead",
                ))
                db.flush()
                session = RISession(
                    id="ac-metric-session", workspace_id=workspace.id, project_id=project.id,
                    requirement_id=requirement.id, created_by=user.id, title="Account requirement analysis",
                )
                db.add(session)
                db.flush()
                run = AnalysisRun(
                    id="ac-metric-run", session_id=session.id, requirement_id=requirement.id,
                    status="completed", completed_at=now,
                    result={
                        "acceptance_criteria_count": 2,
                        "test_generation_version": TEST_GENERATION_VERSION,
                        "generated_test_case_count": 2,
                    },
                )
                db.add(run)
                db.flush()
                criteria = [
                    AcceptanceCriterion(
                        id="ac-metric-draft", requirement_id=requirement.id, analysis_run_id=run.id,
                        text="A valid user can create an account.", status="draft",
                    ),
                    AcceptanceCriterion(
                        id="ac-metric-approved", requirement_id=requirement.id, analysis_run_id=run.id,
                        text="The account is persisted securely.", status="approved",
                    ),
                    AcceptanceCriterion(
                        id="ac-metric-manual", requirement_id=requirement.id,
                        text="A manually authored criterion remains in the coverage denominator.", status="draft",
                    ),
                ]
                db.add_all(criteria)
                db.flush()
                db.add_all([
                    GeneratedTestCase(
                        id="ac-metric-current-case", workspace_id=workspace.id, project_id=project.id,
                        requirement_id=requirement.id, acceptance_criterion_id=criteria[0].id, analysis_run_id=run.id,
                        generation_version=TEST_GENERATION_VERSION,
                        source_fingerprint=test_case_source_fingerprint(requirement.title, requirement.description, criteria[0].text),
                        title="Valid account registration", test_type="functional", steps_json=["Submit valid details"],
                        expected_result="The account is created.", status="draft", created_at=now,
                    ),
                    GeneratedTestCase(
                        id="ac-metric-stale-case", workspace_id=workspace.id, project_id=project.id,
                        requirement_id=requirement.id, acceptance_criterion_id=criteria[1].id, analysis_run_id=run.id,
                        generation_version=TEST_GENERATION_VERSION, source_fingerprint="0" * 64,
                        title="Secure account persistence", test_type="functional", steps_json=["Inspect stored account"],
                        expected_result="Credentials are protected.", status="draft", created_at=now,
                    ),
                ])
                db.flush()

                current_case = db.get(GeneratedTestCase, "ac-metric-current-case")
                db.add(GeneratedTestCaseAssignment(
                    id="ac-metric-current-assignment",
                    workspace_id=workspace.id,
                    project_id=project.id,
                    test_case_id=current_case.id,
                    assigned_to_user_id=user.id,
                    assigned_to_name=user.display_name,
                    assigned_by_user_id=user.id,
                    assigned_by_name=user.display_name,
                    assignment_fingerprint=generated_test_case_review_fingerprint(current_case, current_case.source_fingerprint),
                    action="assigned",
                    created_at=now,
                ))
                db.flush()

                project_generator = _metric_value(db, project, "AC Generator", [])
                project_ac_validation = _metric_value(db, project, "AC Validation", [])
                project_coverage = _metric_value(db, project, "AC Test Coverage", [])
                project_traceability = _metric_value(db, project, "Test Traceability", [])
                project_generation_queue = _metric_value(db, project, "TC Generation Queue", [])
                project_generation_alias = _metric_value(db, project, "TC Generation", [])
                project_approval_backlog = _metric_value(db, project, "TC Approval Backlog", [])
                project_review_queue = _metric_value(db, project, "Test Review Queue", [])
                project_test_approval_queue = _metric_value(db, project, "Test Approval Queue", [])
                project_my_approval_queue = _metric_value(db, project, "My Approval Queue", [], principal_user_id=user.id)
                project_other_user_approval_queue = _metric_value(db, project, "My Approval Queue", [], principal_user_id="another-qa-user")
                project_team_workload = _metric_value(db, project, "Team Workload", [])
                project_stale_tests = _metric_value(db, project, "Stale Tests", [])
                workspace_generator = _workspace_metric_value(db, workspace, "AC Generator")
                workspace_ac_validation = _workspace_metric_value(db, workspace, "AC Validation")
                workspace_coverage = _workspace_metric_value(db, workspace, "AC Test Coverage")
                workspace_traceability = _workspace_metric_value(db, workspace, "Test Traceability")
                workspace_generation_queue = _workspace_metric_value(db, workspace, "TC Generation Queue")
                workspace_generation_alias = _workspace_metric_value(db, workspace, "TC Generation")
                workspace_approval_backlog = _workspace_metric_value(db, workspace, "TC Approval Backlog")
                workspace_review_queue = _workspace_metric_value(db, workspace, "Test Review Queue")
                workspace_test_approval_queue = _workspace_metric_value(db, workspace, "Test Approval Queue")
                workspace_my_approval_queue = _workspace_metric_value(db, workspace, "My Approval Queue", principal_user_id=user.id)
                workspace_team_workload = _workspace_metric_value(db, workspace, "Team Workload")
                workspace_stale_register = _workspace_metric_value(db, workspace, "Stale Test Register")

                self.assertEqual("1", project_generator["metric"]["value"])
                self.assertEqual("1", workspace_generator["metric"]["value"])
                self.assertEqual("2", next(item["value"] for item in project_generator["details"] if item["label"] == "Generated acceptance criteria"))
                for validation in (project_ac_validation, workspace_ac_validation):
                    self.assertEqual("50%", validation["metric"]["value"])
                    self.assertEqual("criteria with final review decision", validation["metric"]["label"])
                    self.assertEqual("1 / 2", next(item["value"] for item in validation["details"] if item["label"] == "Final review decisions"))
                    self.assertEqual("1", next(item["value"] for item in validation["details"] if item["label"] == "Awaiting review"))
                    self.assertIn("does not prove test execution or UAT", validation["description"])
                self.assertEqual("ac_validation", project_ac_validation["id"])
                self.assertIn("completed_ri_generated_acceptance_criteria", project_ac_validation["provenance"]["source"])
                empty_validation = _metric_value(db, empty_project, "AC Validation", [])
                self.assertEqual("N/A", empty_validation["metric"]["value"])
                self.assertIn("no completed requirements intelligence analysis", empty_validation["provenance"]["reason"].casefold())

                approved_criterion = db.get(AcceptanceCriterion, "ac-metric-approved")
                approved_criterion.status = "draft"
                db.flush()
                measured_zero_validation = _metric_value(db, project, "AC Validation", [])
                self.assertEqual("0%", measured_zero_validation["metric"]["value"])
                approved_criterion.status = "approved"
                db.get(AcceptanceCriterion, "ac-metric-draft").status = "invalid-status"
                db.flush()
                invalid_validation = _metric_value(db, project, "AC Validation", [])
                self.assertEqual("N/A", invalid_validation["metric"]["value"])
                self.assertIn("unknown status", invalid_validation["provenance"]["reason"].casefold())
                db.get(AcceptanceCriterion, "ac-metric-draft").status = "draft"
                db.flush()

                self.assertEqual("33%", project_coverage["metric"]["value"])
                self.assertEqual("33%", workspace_coverage["metric"]["value"])
                self.assertEqual("50%", project_traceability["metric"]["value"])
                self.assertEqual("50%", workspace_traceability["metric"]["value"])
                self.assertEqual("persisted_ri_requirement_test_case_coverage", project_traceability["provenance"]["source"])
                self.assertEqual("1 of 2 requirements with current generated tests", project_traceability["metric"]["label"])
                self.assertIn("not evidence of test execution", project_traceability["description"])
                self.assertEqual("1", project_generation_queue["metric"]["value"])
                self.assertEqual("drafts pending review", project_generation_queue["metric"]["label"])
                self.assertEqual("1", workspace_generation_queue["metric"]["value"])
                self.assertEqual("persisted_ri_generated_test_cases_and_current_reviews", project_generation_queue["provenance"]["source"])
                self.assertIn("final QA decision", project_generation_queue["description"])
                self.assertEqual("1", project_stale_tests["metric"]["value"])
                self.assertEqual("1", workspace_stale_register["metric"]["value"])
                for stale_card in (project_stale_tests, workspace_stale_register):
                    stale_evidence = stale_card["stale_case_evidence"]
                    self.assertEqual(1, stale_evidence["total"])
                    self.assertFalse(stale_evidence["truncated"])
                    self.assertEqual(["ac-metric-stale-case"], [item["id"] for item in stale_evidence["items"]])
                    self.assertEqual("Secure account persistence", stale_evidence["items"][0]["title"])
                    self.assertEqual(requirement.title, stale_evidence["items"][0]["requirement"])
                    self.assertEqual(session.id, stale_evidence["items"][0]["source_session_id"])
                current_case.status = "stale"
                db.flush()
                still_current = _metric_value(db, project, "Stale Test Register", [])
                self.assertEqual("1", still_current["metric"]["value"])
                self.assertEqual(["ac-metric-stale-case"], [item["id"] for item in still_current["stale_case_evidence"]["items"]])
                current_case.status = "draft"
                db.flush()
                with db.begin_nested() as savepoint:
                    unrelated_session = RISession(id="unrelated-stale-source-session", workspace_id=workspace.id,
                        project_id=project.id, requirement_id=uncovered_requirement.id, created_by=user.id, title="Other requirement")
                    db.add(unrelated_session)
                    db.flush()
                    run.session_id = unrelated_session.id
                    db.flush()
                    wrong_session = _metric_value(db, project, "Stale Test Register", [])
                    self.assertIsNone(wrong_session["stale_case_evidence"]["items"][0]["source_session_id"])
                    savepoint.rollback()
                with db.begin_nested() as savepoint:
                    db.add_all([GeneratedTestCase(
                        id=f"ac-metric-extra-{index:02}", workspace_id=workspace.id, project_id=project.id,
                        requirement_id=requirement.id, acceptance_criterion_id=criteria[1].id, analysis_run_id=run.id,
                        generation_version=TEST_GENERATION_VERSION, source_fingerprint="0" * 64,
                        title=f"Stale test {index}", test_type="functional", steps_json=["Inspect"],
                        expected_result="Expected", status="draft", created_at=now,
                    ) for index in range(50)])
                    run.result = {**run.result, "generated_test_case_count": 52}
                    db.flush()
                    bounded_stale = _metric_value(db, project, "Stale Test Register", [])
                    self.assertEqual("51", bounded_stale["metric"]["value"])
                    self.assertEqual(51, bounded_stale["stale_case_evidence"]["total"])
                    self.assertEqual(50, len(bounded_stale["stale_case_evidence"]["items"]))
                    self.assertTrue(bounded_stale["stale_case_evidence"]["truncated"])
                    savepoint.rollback()
                self.assertEqual("persisted_ri_generated_test_cases_and_drift_audit_events", project_stale_tests["provenance"]["source"])
                self.assertIn("implementation/code drift is not measured", project_stale_tests["description"].casefold())
                self.assertEqual(project_generation_queue["metric"], project_generation_alias["metric"])
                self.assertEqual(project_generation_queue["details"], project_generation_alias["details"])
                self.assertEqual(workspace_generation_queue["metric"], workspace_generation_alias["metric"])
                self.assertEqual(project_generation_queue["metric"], project_approval_backlog["metric"])
                self.assertEqual(project_generation_queue["details"], project_approval_backlog["details"])
                self.assertEqual(project_generation_queue["provenance"]["source"], project_approval_backlog["provenance"]["source"])
                self.assertEqual(project_generation_queue["metric"], project_review_queue["metric"])
                self.assertEqual(project_generation_queue["details"], project_review_queue["details"])
                self.assertIn("only qa leads or admins can approve or reject", project_review_queue["description"].casefold())
                self.assertEqual(project_generation_queue["metric"], project_test_approval_queue["metric"])
                self.assertEqual(project_generation_queue["details"], project_test_approval_queue["details"])
                self.assertIn("only qa leads or admins can approve or reject", project_test_approval_queue["description"].casefold())
                self.assertEqual("1", project_my_approval_queue["metric"]["value"])
                self.assertEqual("your drafts pending review", project_my_approval_queue["metric"]["label"])
                self.assertEqual("persisted_ri_generated_test_cases_current_reviews_and_assignments", project_my_approval_queue["provenance"]["source"])
                self.assertEqual("0", project_other_user_approval_queue["metric"]["value"])
                self.assertEqual("1", project_team_workload["metric"]["value"])
                self.assertEqual("assigned drafts awaiting review", project_team_workload["metric"]["label"])
                self.assertIn("not total team capacity", project_team_workload["description"].casefold())
                no_source_team_workload = _metric_value(db, empty_project, "Team Workload", [])
                self.assertEqual("N/A", no_source_team_workload["metric"]["value"])
                self.assertEqual(workspace_generation_queue["metric"], workspace_approval_backlog["metric"])
                self.assertEqual(workspace_generation_queue["metric"], workspace_review_queue["metric"])
                self.assertEqual(workspace_generation_queue["metric"], workspace_test_approval_queue["metric"])
                self.assertEqual("1", workspace_my_approval_queue["metric"]["value"])
                self.assertEqual("1", workspace_team_workload["metric"]["value"])
                self.assertEqual("persisted_ri_generated_test_case_coverage", project_coverage["provenance"]["source"])
                self.assertIn("not evidence of test execution", project_coverage["description"])

                current_case = db.get(GeneratedTestCase, "ac-metric-current-case")
                db.add(GeneratedTestCaseAssignment(
                    id="ac-metric-stale-assignment",
                    workspace_id=workspace.id,
                    project_id=project.id,
                    test_case_id=current_case.id,
                    assigned_to_user_id=user.id,
                    assigned_to_name=user.display_name,
                    assigned_by_user_id=user.id,
                    assigned_by_name=user.display_name,
                    assignment_fingerprint="0" * 64,
                    action="assigned",
                    created_at=now + timedelta(seconds=1),
                ))
                db.flush()
                stale_assignment_team_workload = _metric_value(db, project, "Team Workload", [])
                self.assertEqual("0", stale_assignment_team_workload["metric"]["value"])
                self.assertIn({"label": "Stale assignments excluded", "value": "1"}, stale_assignment_team_workload["details"])
                db.add(GeneratedTestCaseReview(
                    workspace_id=workspace.id,
                    project_id=project.id,
                    test_case_id=current_case.id,
                    reviewer_id=user.id,
                    reviewer_name=user.display_name,
                    review_fingerprint=generated_test_case_review_fingerprint(current_case, current_case.source_fingerprint),
                    decision="approved",
                    comment="Reviewed against the persisted acceptance criterion.",
                    created_at=now,
                ))
                db.flush()
                reviewed_project_queue = _metric_value(db, project, "TC Approval Backlog", [])
                reviewed_workspace_queue = _workspace_metric_value(db, workspace, "TC Approval Backlog")
                reviewed_team_workload = _metric_value(db, project, "Team Workload", [])
                self.assertEqual("0", reviewed_project_queue["metric"]["value"])
                self.assertEqual("0", reviewed_workspace_queue["metric"]["value"])
                self.assertEqual("0", reviewed_team_workload["metric"]["value"])
                self.assertIn({"label": "Approved by QA Lead", "value": "1"}, reviewed_project_queue["details"])
                self.assertIn({"label": "Drafts pending review", "value": "0"}, reviewed_workspace_queue["details"])

                criteria[0].text = "The user receives an account only after email verification."
                db.flush()
                changed_coverage = _metric_value(db, project, "AC Test Coverage", [])
                self.assertEqual("0%", changed_coverage["metric"]["value"])
                self.assertEqual("2", next(item["value"] for item in changed_coverage["details"] if item["label"] == "Stale generated cases"))
                changed_traceability = _metric_value(db, project, "Test Traceability", [])
                self.assertEqual("0%", changed_traceability["metric"]["value"])
                self.assertEqual("2", next(item["value"] for item in changed_traceability["details"] if item["label"] == "Stale generated cases"))
                changed_generation_queue = _metric_value(db, project, "TC Generation Queue", [])
                self.assertEqual("0", changed_generation_queue["metric"]["value"])
                self.assertEqual("2", next(item["value"] for item in changed_generation_queue["details"] if item["label"] == "Stale cases excluded"))
                changed_stale_tests = _metric_value(db, project, "Stale Tests", [])
                changed_stale_register = _workspace_metric_value(db, workspace, "Stale Test Register")
                self.assertEqual("2", changed_stale_tests["metric"]["value"])
                self.assertEqual("2", changed_stale_register["metric"]["value"])
                self.assertIn("implementation/code drift is not measured", changed_stale_register["description"].casefold())
                changed_approval_backlog = _metric_value(db, project, "TC Approval Backlog", [])
                self.assertEqual(changed_generation_queue["metric"], changed_approval_backlog["metric"])

                run.result = {**run.result, "generated_test_case_count": 3}
                db.flush()
                incomplete_coverage = _metric_value(db, project, "AC Test Coverage", [])
                self.assertEqual("N/A", incomplete_coverage["metric"]["value"])
                self.assertIn("do not match", incomplete_coverage["description"])
                incomplete_traceability = _metric_value(db, project, "Test Traceability", [])
                self.assertEqual("N/A", incomplete_traceability["metric"]["value"])
                incomplete_generation_queue = _metric_value(db, project, "TC Generation Queue", [])
                self.assertEqual("N/A", incomplete_generation_queue["metric"]["value"])
                incomplete_stale_tests = _metric_value(db, project, "Stale Tests", [])
                incomplete_stale_register = _workspace_metric_value(db, workspace, "Stale Test Register")
                self.assertEqual("N/A", incomplete_stale_tests["metric"]["value"])
                self.assertEqual("N/A", incomplete_stale_register["metric"]["value"])
                incomplete_approval_backlog = _metric_value(db, project, "TC Approval Backlog", [])
                incomplete_team_workload = _metric_value(db, project, "Team Workload", [])
                self.assertEqual("N/A", incomplete_approval_backlog["metric"]["value"])
                self.assertEqual("N/A", incomplete_team_workload["metric"]["value"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_workspace_ri_cards_roll_up_persisted_records_without_cross_workspace_leaks(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__, AcceptanceCriterion.__table__,
            Conflict.__table__, TraceabilityLink.__table__, EvidenceArtifact.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="workspace-ri-user", display_name="RI Workspace User", role="Admin")
        titles = [
            "Requirements", "Requirements Inventory", "Conflict Radar", "Blast Radius Analysis", "Drift Report", "Executive Actions", "Suggested Next Actions", "AC Review Queue", "Freshness & Coverage",
            "Artifact Traceability", "AC Coverage", "Active Sessions", "Session History", "Analysis Runs",
        ]
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="ri-user", subject=principal.subject, display_name=principal.display_name, role="Admin"),
                    Workspace(id="ri-workspace", name="RI Metrics Workspace", slug="ri-metrics-workspace"),
                    Workspace(id="ri-empty-workspace", name="Empty RI Workspace", slug="empty-ri-workspace"),
                    Workspace(id="ri-foreign-workspace", name="Foreign RI Workspace", slug="foreign-ri-workspace"),
                ])
                db.flush()
                db.add_all([
                    Project(id="ri-project", workspace_id="ri-workspace", name="RI Project", slug="ri-project"),
                    Project(id="ri-empty-project", workspace_id="ri-empty-workspace", name="Empty RI Project", slug="ri-empty-project"),
                    Project(id="ri-foreign-project", workspace_id="ri-foreign-workspace", name="Foreign RI Project", slug="ri-foreign-project"),
                    WorkspaceMembership(id="ri-membership", workspace_id="ri-workspace", user_id="ri-user", role="Admin"),
                    WorkspaceMembership(id="ri-empty-membership", workspace_id="ri-empty-workspace", user_id="ri-user", role="Admin"),
                ])
                db.flush()
                db.add_all([
                    Requirement(id="ri-req-1", workspace_id="ri-workspace", project_id="ri-project", title="Requirement with generated criteria", created_by="ri-user"),
                    Requirement(id="ri-req-2", workspace_id="ri-workspace", project_id="ri-project", title="Requirement without criteria", created_by="ri-user"),
                    Requirement(id="ri-req-foreign", workspace_id="ri-foreign-workspace", project_id="ri-foreign-project", title="Foreign requirement", created_by="ri-user"),
                ])
                db.flush()
                db.add_all([
                    RISession(id="ri-session-1", workspace_id="ri-workspace", project_id="ri-project", requirement_id="ri-req-1", created_by="ri-user", title="Active session", status="active", updated_at=datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc)),
                    RISession(id="ri-session-2", workspace_id="ri-workspace", project_id="ri-project", requirement_id="ri-req-2", created_by="ri-user", title="Completed session", status="completed", updated_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)),
                    RISession(id="ri-session-foreign", workspace_id="ri-foreign-workspace", project_id="ri-foreign-project", requirement_id="ri-req-foreign", created_by="ri-user", title="Foreign session", status="active"),
                ])
                db.flush()
                db.add_all([
                    AnalysisRun(id="ri-run-1", session_id="ri-session-1", requirement_id="ri-req-1", status="completed", result={}),
                    AnalysisRun(id="ri-run-2", session_id="ri-session-2", requirement_id="ri-req-2", status="completed", result={}),
                    AnalysisRun(id="ri-run-foreign", session_id="ri-session-foreign", requirement_id="ri-req-foreign", status="completed", result={}),
                ])
                db.flush()
                db.add_all([
                    AcceptanceCriterion(id="ri-ac-draft", requirement_id="ri-req-1", text="Generated draft criterion", status="draft"),
                    AcceptanceCriterion(id="ri-ac-approved", requirement_id="ri-req-1", text="Approved criterion", status="approved"),
                    AcceptanceCriterion(id="ri-ac-foreign", requirement_id="ri-req-foreign", text="Foreign criterion", status="draft"),
                ])
                db.flush()
                db.add_all([
                    TraceabilityLink(id="ri-link-draft", requirement_id="ri-req-1", acceptance_criterion_id="ri-ac-draft"),
                    TraceabilityLink(id="ri-link-approved", requirement_id="ri-req-1", acceptance_criterion_id="ri-ac-approved"),
                    TraceabilityLink(id="ri-link-foreign", requirement_id="ri-req-foreign", acceptance_criterion_id="ri-ac-foreign"),
                    Conflict(id="ri-conflict-open", requirement_id="ri-req-1", analysis_run_id="ri-run-1", summary="Workspace conflict summary", severity="high", status="open"),
                    Conflict(id="ri-conflict-resolved", requirement_id="ri-req-2", analysis_run_id="ri-run-2", summary="Resolved workspace conflict", status="resolved"),
                    Conflict(id="ri-conflict-foreign", requirement_id="ri-req-foreign", analysis_run_id="ri-run-foreign", summary="Foreign conflict must not leak", status="open"),
                ])
                db.flush()

                response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id=None,
                        workspace_id="ri-workspace",
                        view="intelligence",
                        role="Admin",
                        card_titles=titles,
                    ),
                    principal,
                    db,
                )
                by_title = {card["title"]: card for card in response["cards"]}

                self.assertEqual("2", by_title["Requirements"]["metric"]["value"])
                self.assertEqual("2", by_title["Requirements Inventory"]["metric"]["value"])
                self.assertEqual("workspace_project_requirements", by_title["Requirements Inventory"]["provenance"]["source"])
                self.assertEqual("1", by_title["Conflict Radar"]["metric"]["value"])
                for title in ("Blast Radius Analysis", "Drift Report"):
                    self.assertEqual({"value":"1", "label":"open RI conflicts"}, by_title[title]["metric"])
                    self.assertIn("not measured", by_title[title]["description"])
                self.assertEqual("2", by_title["Executive Actions"]["metric"]["value"])
                self.assertEqual("workspace_ri_evidence_follow_up_actions", by_title["Executive Actions"]["provenance"]["source"])
                self.assertIn("Workspace conflict summary", str(by_title["Executive Actions"]["details"]))
                self.assertIn("Generated draft criterion", str(by_title["Executive Actions"]["details"]))
                self.assertEqual(by_title["Executive Actions"]["metric"], by_title["Suggested Next Actions"]["metric"])
                self.assertEqual(by_title["Executive Actions"]["details"], by_title["Suggested Next Actions"]["details"])
                self.assertEqual("1", by_title["AC Review Queue"]["metric"]["value"])
                self.assertEqual("50%", by_title["Freshness & Coverage"]["metric"]["value"])
                self.assertEqual("1 of 2 requirements linked", by_title["Freshness & Coverage"]["metric"]["label"])
                self.assertEqual("2", by_title["Artifact Traceability"]["metric"]["value"])
                artifact_trace_details = by_title["Artifact Traceability"]["details"]
                self.assertIn({"label": "Requirements", "value": "2"}, artifact_trace_details)
                self.assertIn({"label": "Requirements with criterion links", "value": "1"}, artifact_trace_details)
                self.assertIn({"label": "Requirement-to-criterion links", "value": "2"}, artifact_trace_details)
                self.assertIn({"label": "Orphaned commits", "value": "N/A · no persisted commit-to-requirement links"}, artifact_trace_details)
                self.assertIn({"label": "Unlinked defects", "value": "N/A · no persisted defect-to-requirement links"}, artifact_trace_details)
                self.assertIn({"label": "Executions traced", "value": "N/A · no persisted execution-to-test-case links"}, artifact_trace_details)
                self.assertIn({"label": "Deployment links", "value": "N/A · no persisted deployment-to-requirement links"}, artifact_trace_details)
                self.assertEqual("50%", by_title["AC Coverage"]["metric"]["value"])
                self.assertEqual("1", by_title["Active Sessions"]["metric"]["value"])
                self.assertEqual("2", by_title["Session History"]["metric"]["value"])
                self.assertEqual(
                    ["Completed session", "Active session"],
                    [item["title"] for item in by_title["Session History"]["ri_sessions"]],
                )
                self.assertEqual("active", by_title["Active Sessions"]["ri_sessions"][0]["status"])
                self.assertEqual("RI Project", by_title["Active Sessions"]["ri_sessions"][0]["project_name"])
                self.assertNotIn("created_by", by_title["Active Sessions"]["ri_sessions"][0])
                self.assertEqual("2", by_title["Analysis Runs"]["metric"]["value"])
                self.assertEqual("workspace_persisted_ri_conflicts", by_title["Conflict Radar"]["provenance"]["source"])
                self.assertNotIn("Foreign conflict must not leak", str(response))
                self.assertNotIn("Foreign session", str(response))

                project_inventory_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="ri-project",
                        view="admin",
                        role="Admin",
                        card_titles=["Requirements Inventory"],
                    ),
                    principal,
                    db,
                )
                self.assertEqual("2", project_inventory_response["cards"][0]["metric"]["value"])
                self.assertEqual("requirements", project_inventory_response["cards"][0]["provenance"]["source"])

                project_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="ri-project",
                        view="insights",
                        role="Admin",
                        card_titles=["Executive Actions"],
                    ),
                    principal,
                    db,
                )
                project_action = project_response["cards"][0]
                self.assertEqual("2", project_action["metric"]["value"])
                self.assertEqual("project_ri_evidence_follow_up_actions", project_action["provenance"]["source"])
                self.assertNotIn("Foreign conflict must not leak", str(project_response))
                project_trace_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="ri-project",
                        view="development",
                        role="Admin",
                        card_titles=["Artifact Traceability"],
                    ),
                    principal,
                    db,
                )
                project_trace_details = project_trace_response["cards"][0]["details"]
                self.assertIn({"label": "Requirements", "value": "2"}, project_trace_details)
                self.assertIn({"label": "Requirements with criterion links", "value": "1"}, project_trace_details)
                self.assertIn({"label": "Requirement-to-criterion links", "value": "2"}, project_trace_details)
                self.assertIn({"label": "Orphaned commits", "value": "N/A · no persisted commit-to-requirement links"}, project_trace_details)
                self.assertIn({"label": "Unlinked defects", "value": "N/A · no persisted defect-to-requirement links"}, project_trace_details)
                self.assertIn({"label": "Executions traced", "value": "N/A · no persisted execution-to-test-case links"}, project_trace_details)
                self.assertIn({"label": "Deployment links", "value": "N/A · no persisted deployment-to-requirement links"}, project_trace_details)
                self.assertNotIn("Foreign session", str(project_trace_response))
                project_sessions_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="ri-project",
                        view="development",
                        role="Admin",
                        card_titles=["Active Sessions", "Session History"],
                    ),
                    principal,
                    db,
                )
                project_sessions_by_title = {card["title"]: card for card in project_sessions_response["cards"]}
                self.assertEqual("Active session", project_sessions_by_title["Active Sessions"]["ri_sessions"][0]["title"])
                self.assertEqual(2, len(project_sessions_by_title["Session History"]["ri_sessions"]))
                self.assertNotIn("Foreign session", str(project_sessions_response))

                empty_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id=None,
                        workspace_id="ri-empty-workspace",
                        view="intelligence",
                        role="Admin",
                        card_titles=["Conflict Radar", "Executive Actions", "AC Review Queue", "Freshness & Coverage", "AC Coverage"],
                    ),
                    principal,
                    db,
                )
                empty_by_title = {card["title"]: card for card in empty_response["cards"]}
                self.assertTrue(all(card["metric"]["value"] == "N/A" for card in empty_by_title.values()))

                with self.assertRaises(HTTPException) as raised:
                    get_live_card_metrics(
                        LiveCardMetricsInput(
                            project_id=None,
                            workspace_id="ri-foreign-workspace",
                            view="intelligence",
                            role="Admin",
                            card_titles=["Requirements"],
                        ),
                        principal,
                        db,
                    )
                self.assertEqual(404, raised.exception.status_code)
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_workspace_source_cards_roll_up_only_connected_selected_workspace_resources(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__, MeetingTranscript.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="workspace-sources-user", display_name="Sources Workspace User", role="Admin")
        now = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        titles = [
            "Story Inbox", "Code Review Queue", "Pipeline Status", "Pipeline Run Status", "Gantt Chart", "Delivery Timeline",
            "Pipeline Definitions", "Pipeline Health", "Milestone Roadmap", "Branch & Version Health", "Channel Monitoring", "Meeting Intelligence", "SLO Burn & Synthetic", "Release Timeline", "Release Status", "Integration Health", "Data Integration", "SDLC Velocity",
            "Open Defects", "Issue Tracking", "Defect Trend",
        ]
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="sources-user", subject=principal.subject, display_name=principal.display_name, role="Admin"),
                    Workspace(id="sources-workspace", name="Sources Metrics Workspace", slug="sources-metrics-workspace"),
                    Workspace(id="sources-foreign-workspace", name="Foreign Sources Workspace", slug="foreign-sources-workspace"),
                ])
                db.flush()
                db.add_all([
                    Project(id="sources-project-1", workspace_id="sources-workspace", name="Alpha Project", slug="sources-alpha"),
                    Project(id="sources-project-2", workspace_id="sources-workspace", name="Beta Project", slug="sources-beta"),
                    Project(id="sources-foreign-project", workspace_id="sources-foreign-workspace", name="Foreign Project", slug="sources-foreign"),
                    WorkspaceMembership(id="sources-membership", workspace_id="sources-workspace", user_id="sources-user", role="Admin"),
                ])
                db.flush()
                db.add_all([
                    IntegrationConnection(id="sources-connection-1", workspace_id="sources-workspace", project_id="sources-project-1", created_by="sources-user", provider="jira", external_account_id="jira-alpha", auth_type="api_token", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-2", workspace_id="sources-workspace", project_id="sources-project-2", created_by="sources-user", provider="github", external_account_id="github-beta", auth_type="personal_access_token", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-ado", workspace_id="sources-workspace", project_id="sources-project-2", created_by="sources-user", provider="azure_devops", external_account_id="ado-beta", auth_type="pat", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-pipelines", workspace_id="sources-workspace", project_id="sources-project-2", created_by="sources-user", provider="azure_pipelines", external_account_id="pipelines-beta", auth_type="pat", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-pipelines-alpha", workspace_id="sources-workspace", project_id="sources-project-1", created_by="sources-user", provider="azure_pipelines", external_account_id="pipelines-alpha", auth_type="pat", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-actions", workspace_id="sources-workspace", project_id="sources-project-1", created_by="sources-user", provider="github_actions", external_account_id="github-actions-alpha", auth_type="personal_access_token", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-prometheus-alpha", workspace_id="sources-workspace", project_id="sources-project-1", created_by="sources-user", provider="prometheus", external_account_id="prom-alpha", auth_type="bearer_token", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-prometheus-beta", workspace_id="sources-workspace", project_id="sources-project-2", created_by="sources-user", provider="prometheus", external_account_id="prom-beta", auth_type="bearer_token", credential_ciphertext="private-source-credential", status="connected"),
                    IntegrationConnection(id="sources-connection-disabled", workspace_id="sources-workspace", project_id="sources-project-2", created_by="sources-user", provider="azure_devops", external_account_id="ado-disabled", auth_type="pat", credential_ciphertext="private-source-credential", status="error"),
                    IntegrationConnection(id="sources-connection-foreign", workspace_id="sources-foreign-workspace", project_id="sources-foreign-project", created_by="sources-user", provider="jira", external_account_id="jira-foreign", auth_type="api_token", credential_ciphertext="private-source-credential", status="connected"),
                ])
                db.flush()
                db.add_all([
                    IntegrationResource(
                        id="sources-resource-1", connection_id="sources-connection-1", resource_type="board_project",
                        external_id="alpha", name="Alpha", selected=True,
                        metadata_json={
                            "_engos_workflow_phase_mapping": {
                                "requirements": [], "development": ["In Progress"], "qa": [],
                                "release": [], "done": ["Done"],
                            },
                            "_engos_defect_type_aliases": ["Production Incident"],
                        },
                    ),
                    IntegrationResource(id="sources-resource-2", connection_id="sources-connection-2", resource_type="repository", external_id="beta", name="Beta", selected=True),
                    IntegrationResource(id="sources-resource-ado", connection_id="sources-connection-ado", resource_type="ado_project", external_id="beta-ado", name="Beta Azure project", selected=True),
                    IntegrationResource(id="sources-resource-pipelines", connection_id="sources-connection-pipelines", resource_type="ado_project", external_id="beta-pipelines", name="Beta Pipelines project", selected=True),
                    IntegrationResource(id="sources-resource-pipelines-alpha", connection_id="sources-connection-pipelines-alpha", resource_type="ado_project", external_id="alpha-pipelines", name="Alpha Pipelines project", selected=True),
                    IntegrationResource(id="sources-resource-actions", connection_id="sources-connection-actions", resource_type="repository", external_id="example/alpha", name="Alpha GitHub repository", selected=True),
                    IntegrationResource(id="sources-resource-prometheus-alpha", connection_id="sources-connection-prometheus-alpha", resource_type="prometheus_metric", external_id="probe_success", name="Alpha API probe", selected=True),
                    IntegrationResource(id="sources-resource-prometheus-beta", connection_id="sources-connection-prometheus-beta", resource_type="prometheus_metric", external_id="probe_success", name="Beta API probe", selected=True),
                    IntegrationResource(id="sources-resource-disabled", connection_id="sources-connection-disabled", resource_type="project", external_id="disabled", name="Disabled", selected=True),
                    IntegrationResource(id="sources-resource-foreign", connection_id="sources-connection-foreign", resource_type="project", external_id="foreign", name="Foreign", selected=True),
                    IntegrationResource(id="sources-resource-unselected", connection_id="sources-connection-2", resource_type="repository", external_id="unselected", name="Unselected", selected=False),
                ])
                db.flush()
                db.add(IntegrationSyncRun(
                    id="sources-github-sync", connection_id="sources-connection-2", status="completed", records_saved=4,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add(IntegrationSyncRun(
                    id="sources-ado-sync", connection_id="sources-connection-ado", status="completed", records_saved=2,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add(IntegrationSyncRun(
                    id="sources-pipelines-sync", connection_id="sources-connection-pipelines", status="completed", records_saved=2,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add(IntegrationSyncRun(
                    id="sources-pipelines-alpha-sync", connection_id="sources-connection-pipelines-alpha", status="completed", records_saved=1,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add(IntegrationSyncRun(
                    id="sources-actions-sync", connection_id="sources-connection-actions", status="completed", records_saved=2,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add(IntegrationSyncRun(
                    id="sources-prometheus-alpha-sync", connection_id="sources-connection-prometheus-alpha", status="completed", records_saved=2,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.add(IntegrationSyncRun(
                    id="sources-prometheus-beta-sync", connection_id="sources-connection-prometheus-beta", status="completed", records_saved=2,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.flush()
                db.add_all([
                    SourceRecord(id="source-open-item", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item", external_id="ENG-101", title="Open requirement", payload={"source": "jira", "status": "In Progress", "issue_type": "Story", "start_date": "2026-10-01", "due_date": "2026-10-15"}, source_updated_at=now),
                    SourceRecord(id="source-open-defect", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item", external_id="ENG-102", title="Current open defect", payload={"source": "jira", "status": "In Progress", "issue_type": "Production Incident", "priority": "High"}, source_updated_at=now),
                    SourceRecord(id="source-closed-defect", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item", external_id="ENG-103", title="Resolved defect", payload={"source": "jira", "status": "Resolved", "issue_type": "Defect", "priority": "Medium"}, source_updated_at=now),
                    SourceRecord(id="source-stale-defect", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item", external_id="ENG-OLD", title="Defect removed by latest inventory", payload={"source": "jira", "status": "Open", "issue_type": "Bug"}, source_updated_at=now),
                    SourceRecord(id="source-stale-scheduled-epic", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item", external_id="ENG-OLD-EPIC", title="Removed scheduled epic", payload={"source": "jira", "status": "Done", "issue_type": "Epic", "start_date": "2026-09-20", "due_date": "2026-10-05"}, source_updated_at=now),
                    SourceRecord(id="source-current-work-item-inventory", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item_sync", external_id="alpha", title="Jira work-item inventory sync", payload={"source": "jira", "status": "completed", "work_item_ids": ["ENG-101", "ENG-102", "ENG-103"], "work_item_inventory_complete": True, "work_items_seen": 3}, source_updated_at=now),
                    SourceRecord(id="source-ado-complete-epic", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-ado", resource_id="sources-resource-ado", object_type="work_item", external_id="ENG-EPIC-2", title="Completed epic", payload={"source": "azure_devops", "status": "Done", "issue_type": "Epic", "planned_start_date": "2026-10-20", "target_date": "2026-10-22"}, source_updated_at=now),
                    SourceRecord(id="source-ado-work-item-inventory", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-ado", resource_id="sources-resource-ado", object_type="work_item_sync", external_id="beta-ado", title="Azure DevOps work-item inventory sync", payload={"source": "azure_devops", "status": "completed", "work_item_ids": ["ENG-EPIC-2"], "work_item_inventory_complete": True, "work_items_seen": 1}, source_updated_at=now),
                    SourceRecord(id="source-ado-pr-inventory", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-ado", resource_id="sources-resource-ado", object_type="ado_pull_request_sync", external_id="beta-ado", title="Azure DevOps pull-request inventory sync", payload={"source": "azure_devops", "status": "completed", "pull_request_ids": [], "pull_request_inventory_complete": True, "records_seen": 0, "pages_fetched": 1, "has_more": False}, source_updated_at=now, ingested_at=now),
                    SourceRecord(id="source-github-pr-inventory", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="github_pull_request_sync", external_id="beta", title="GitHub pull-request inventory sync", payload={"source": "github", "status": "completed", "pull_request_ids": ["7007"], "pull_request_inventory_complete": True, "records_seen": 1, "pages_fetched": 1, "has_more": False}, source_created_at=now, source_updated_at=now, ingested_at=now),
                    SourceRecord(id="source-open-pr", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="pull_request", external_id="7007", title="Review PR", payload={"source": "github", "number": 7, "state": "open", "draft": False, "merged_at": None, "author": "Reviewer", "author_identity_hash": hashlib.sha256(b"github-user:42").hexdigest(), "assignee_identity_hashes": [], "requested_reviewer_identity_hashes": []}, source_updated_at=now, ingested_at=now),
                    SourceRecord(id="source-pipeline", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="pipeline_run", external_id="RUN-9", title="Build #9", payload={"status": "completed", "conclusion": "success"}, source_updated_at=now),
                    SourceRecord(id="source-pipeline-definition", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-pipelines", resource_id="sources-resource-pipelines", object_type="pipeline_definition", external_id="beta-pipelines:44", title="Build and Verify", payload={"source": "azure_pipelines", "revision": 5, "queue_status": "enabled", "path": "\\CI", "definition_type": "build"}, source_updated_at=now),
                    SourceRecord(id="source-pipeline-definition-inventory", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-pipelines", resource_id="sources-resource-pipelines", object_type="azure_pipeline_sync", external_id="beta-pipelines", title="Azure Pipelines inventory sync", payload={"source": "azure_pipelines", "status": "completed", "definition_ids": ["beta-pipelines:44"], "definition_inventory_complete": True, "definitions_seen": 1}, source_updated_at=now),
                    SourceRecord(id="source-pipeline-definition-alpha-inventory", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-pipelines-alpha", resource_id="sources-resource-pipelines-alpha", object_type="azure_pipeline_sync", external_id="alpha-pipelines", title="Azure Pipelines inventory sync", payload={"source": "azure_pipelines", "status": "completed", "definition_ids": [], "definition_inventory_complete": True, "definitions_seen": 0}, source_updated_at=now),
                    SourceRecord(id="source-github-actions-workflow", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-actions", resource_id="sources-resource-actions", object_type="pipeline_definition", external_id="example/alpha:101", title="CI workflow", payload={"source": "github_actions", "workflow_id": "101", "workflow_path": ".github/workflows/ci.yml", "workflow_state": "active", "version_updated_at": "2026-09-29T09:30:00+00:00"}, source_updated_at=datetime(2026, 9, 29, 9, 30, tzinfo=timezone.utc)),
                    SourceRecord(id="source-github-actions-workflow-inventory", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-actions", resource_id="sources-resource-actions", object_type="github_actions_workflow_sync", external_id="example/alpha", title="GitHub Actions workflow inventory sync", payload={"source": "github_actions", "status": "completed", "workflow_ids": ["example/alpha:101"], "workflow_inventory_complete": True, "workflows_seen": 1}, source_updated_at=now),
                    SourceRecord(id="source-branch-main", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="repository_branch", external_id="beta:main", title="main", payload={"source": "github", "branch_name": "main", "commit_sha": "a" * 40, "protected": True}, source_updated_at=now),
                    SourceRecord(id="source-branch-release", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="repository_branch", external_id="beta:release/2.1", title="release/2.1", payload={"source": "github", "branch_name": "release/2.1", "commit_sha": "b" * 40, "protected": False}, source_updated_at=now),
                    SourceRecord(id="source-branch-stale", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="repository_branch", external_id="beta:deleted", title="deleted", payload={"source": "github", "branch_name": "deleted", "commit_sha": "c" * 40, "protected": False}, source_updated_at=now),
                    SourceRecord(id="source-github-branch-inventory", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="repository_branch_sync", external_id="beta", title="GitHub branch inventory sync", payload={"source": "github", "status": "completed", "branch_ids": ["beta:main", "beta:release/2.1"], "branch_inventory_complete": True, "branches_seen": 2, "default_branch_policy": {"branch": "main", "inventory_complete": True, "ruleset_inventory_complete": True, "active_rule_types": ["pull_request", "required_deployments", "required_status_checks"], "ruleset_required_status_checks": ["CI / test"], "ruleset_required_deployment_environments": ["production"], "required_status_checks": ["CI / test", "legacy-build"], "required_status_checks_complete": True, "classic_protection_status": "available", "classic_protection": {"required_status_checks": ["legacy-build"], "required_status_checks_strict": True, "required_approving_reviews": 2, "code_owner_review_required": True, "stale_reviews_dismissed": True, "last_push_requires_approval": True, "admins_enforced": True, "conversation_resolution_required": True, "linear_history_required": True, "signed_commits_required": True}}}, source_updated_at=now),
                    SourceRecord(id="source-message", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="communication_signal", external_id="MSG-2", title="Team update", payload={"source": "slack"}, source_created_at=now),
                    SourceRecord(id="source-meeting", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="meeting", external_id="MEETING-3", title="Sprint review", payload={"source": "zoom"}, source_created_at=now),
                    SourceRecord(id="source-probe-alpha-marker", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-prometheus-alpha", resource_id="sources-resource-prometheus-alpha", object_type="prometheus_metric_sync", external_id="sources-resource-prometheus-alpha", title="probe_success", payload={"source": "prometheus", "status": "completed", "metric_name": "probe_success", "sample_ids": ["probe_success:" + "a" * 64], "samples_seen": 1, "inventory_complete": True}, ingested_at=now),
                    SourceRecord(id="source-probe-beta-marker", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-prometheus-beta", resource_id="sources-resource-prometheus-beta", object_type="prometheus_metric_sync", external_id="sources-resource-prometheus-beta", title="probe_success", payload={"source": "prometheus", "status": "completed", "metric_name": "probe_success", "sample_ids": ["probe_success:" + "b" * 64], "samples_seen": 1, "inventory_complete": True}, ingested_at=now),
                    SourceRecord(id="source-probe-alpha", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-prometheus-alpha", resource_id="sources-resource-prometheus-alpha", object_type="monitoring_metric", external_id="probe_success:" + "a" * 64, title="API probe", payload={"source": "prometheus", "metric_name": "probe_success", "value": "1"}, source_created_at=now),
                    SourceRecord(id="source-probe-beta", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-prometheus-beta", resource_id="sources-resource-prometheus-beta", object_type="monitoring_metric", external_id="probe_success:" + "b" * 64, title="API probe", payload={"source": "prometheus", "metric_name": "probe_success", "value": "1"}, source_created_at=now),
                    SourceRecord(id="source-release-sync", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="release_sync", external_id="beta", title="GitHub release inventory sync", payload={"source": "github", "status": "completed", "records_seen": 1}, source_updated_at=now),
                    SourceRecord(id="source-release", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-2", object_type="release", external_id="release-2-1", title="Beta v2.1", payload={"source": "github", "tag_name": "v2.1", "draft": False, "prerelease": False, "published_at": "2026-09-30T09:00:00+00:00"}, source_created_at=now, source_updated_at=now),
                    SourceRecord(id="source-history-sync", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item_history_sync", external_id="alpha", title="Jira work-item transition history sync", payload={"source": "jira", "status": "completed", "events_seen": 2, "issues_seen": 1}, source_updated_at=now),
                    SourceRecord(id="source-transition-start", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item_transition", external_id="ENG-101:history-start", title="ENG-101 status change", payload={"source": "jira", "work_item_id": "ENG-101", "from_status": "To Do", "to_status": "In Progress", "changed_at": "2026-09-26T12:00:00+00:00"}, source_created_at=datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc), source_updated_at=datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="source-transition-done", workspace_id="sources-workspace", project_id="sources-project-1", connection_id="sources-connection-1", resource_id="sources-resource-1", object_type="work_item_transition", external_id="ENG-101:history-done", title="ENG-101 status change", payload={"source": "jira", "work_item_id": "ENG-101", "from_status": "In Progress", "to_status": "Done", "changed_at": "2026-09-27T12:00:00+00:00"}, source_created_at=datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc), source_updated_at=datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="source-history-sync-unselected", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-unselected", object_type="work_item_history_sync", external_id="unselected", title="Unselected history sync", payload={"source": "jira", "status": "completed", "events_seen": 2}, source_updated_at=now),
                    SourceRecord(id="source-transition-unselected-start", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-unselected", object_type="work_item_transition", external_id="UNSEL-1:start", title="Unselected start", payload={"source": "jira", "work_item_id": "UNSEL-1", "from_status": "To Do", "to_status": "In Progress"}, source_created_at=datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc), source_updated_at=datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="source-transition-unselected-done", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-unselected", object_type="work_item_transition", external_id="UNSEL-1:done", title="Unselected done", payload={"source": "jira", "work_item_id": "UNSEL-1", "from_status": "In Progress", "to_status": "Done"}, source_created_at=datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc), source_updated_at=datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="source-unselected", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-2", resource_id="sources-resource-unselected", object_type="work_item", external_id="ENG-UNSELECTED", title="Unselected item", payload={"status": "Open"}, source_updated_at=now),
                    SourceRecord(id="source-disabled", workspace_id="sources-workspace", project_id="sources-project-2", connection_id="sources-connection-disabled", resource_id="sources-resource-disabled", object_type="work_item", external_id="ENG-DISABLED", title="Disconnected item", payload={"status": "Open"}, source_updated_at=now),
                    SourceRecord(id="source-foreign", workspace_id="sources-foreign-workspace", project_id="sources-foreign-project", connection_id="sources-connection-foreign", resource_id="sources-resource-foreign", object_type="work_item", external_id="ENG-FOREIGN", title="Foreign item", payload={"status": "Open"}, source_updated_at=now),
                ])
                db.flush()

                workspace_source_rows = _live_workspace_source_rows(db, "sources-workspace")
                cycle_samples, cycle_reason, _ = _work_item_cycle_samples(workspace_source_rows)
                self.assertIsNone(
                    cycle_reason,
                    [(row.object_type, row.resource_id, row.payload) for row in workspace_source_rows if row.object_type in {"work_item_history_sync", "work_item_transition"}],
                )
                self.assertEqual(1, len(cycle_samples))

                response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id=None,
                        workspace_id="sources-workspace",
                        view="development",
                        role="Admin",
                        card_titles=titles,
                    ),
                    principal,
                    db,
                )
                by_title = {card["title"]: card for card in response["cards"]}

                self.assertEqual("2", by_title["Story Inbox"]["metric"]["value"])
                self.assertEqual(by_title["Story Inbox"]["metric"], by_title["Issue Tracking"]["metric"])
                self.assertEqual(by_title["Story Inbox"]["details"], by_title["Issue Tracking"]["details"])
                self.assertEqual(by_title["Story Inbox"]["provenance"]["source"], by_title["Issue Tracking"]["provenance"]["source"])
                self.assertEqual("1", by_title["Code Review Queue"]["metric"]["value"])
                self.assertEqual("1", by_title["Pipeline Status"]["metric"]["value"])
                self.assertEqual(by_title["Pipeline Status"]["metric"], by_title["Pipeline Health"]["metric"])
                self.assertEqual(by_title["Pipeline Status"]["details"], by_title["Pipeline Health"]["details"])
                self.assertEqual(by_title["Pipeline Status"]["provenance"]["source"], by_title["Pipeline Health"]["provenance"]["source"])
                self.assertEqual("N/A", by_title["Pipeline Run Status"]["metric"]["value"])
                self.assertIn("complete current pipeline run status inventory", by_title["Pipeline Run Status"]["description"])
                self.assertEqual("2", by_title["Pipeline Definitions"]["metric"]["value"])
                self.assertEqual("workspace_selected_source_records", by_title["Pipeline Definitions"]["provenance"]["source"])
                self.assertIn("complete latest inventories", by_title["Pipeline Definitions"]["provenance"]["formula"])
                self.assertIn({"label": "Selected sources covered", "value": "3"}, by_title["Pipeline Definitions"]["details"])
                self.assertIn({"label": "CI workflow", "value": "updated 2026-09-29 · active · .github/workflows/ci.yml"}, by_title["Pipeline Definitions"]["details"])
                self.assertEqual("2", by_title["Gantt Chart"]["metric"]["value"])
                self.assertEqual("2", by_title["Delivery Timeline"]["metric"]["value"])
                self.assertEqual(by_title["Gantt Chart"]["tasks"], by_title["Delivery Timeline"]["tasks"])
                self.assertIn("do not establish a project completion forecast", by_title["Delivery Timeline"]["description"].casefold())
                self.assertIn("explicit planned start and end dates", by_title["Delivery Timeline"]["provenance"]["formula"])
                self.assertIn("no completion forecast", by_title["Delivery Timeline"]["status_line"].casefold())
                self.assertEqual("2", by_title["Branch & Version Health"]["metric"]["value"])
                self.assertEqual(
                    {"1", "1"},
                    {item["value"] for item in by_title["Branch & Version Health"]["details"] if item["label"] in {"Provider-reported protected", "Provider-reported unprotected"}},
                )
                branch_health_details = {item["label"]: item["value"] for item in by_title["Branch & Version Health"]["details"]}
                self.assertEqual("main", branch_health_details["Selected default branches"])
                self.assertEqual("1 · CI / test", branch_health_details["Default-branch ruleset required checks"])
                self.assertEqual("production", branch_health_details["Required deployment environments (rulesets)"])
                self.assertIn("Available for 1 provider-protected", branch_health_details["Classic protection detail"])
                self.assertEqual("legacy-build", branch_health_details["Classic required status checks"])
                self.assertNotIn("beta:deleted", str(by_title["Branch & Version Health"]))
                project_branch_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="sources-project-2", workspace_id=None, view="development", role="Admin", card_titles=["Branch & Version Health"]),
                    principal,
                    db,
                )
                self.assertEqual("2", project_branch_response["cards"][0]["metric"]["value"])
                github_marker = db.get(SourceRecord, "source-github-branch-inventory")
                saved_branch_policy = github_marker.payload["default_branch_policy"]
                github_marker.payload = {
                    key: value for key, value in github_marker.payload.items()
                    if key != "default_branch_policy"
                }
                db.flush()
                absent_policy_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="sources-project-2", workspace_id=None, view="development", role="Admin", card_titles=["Branch & Version Health"]),
                    principal,
                    db,
                )
                self.assertEqual("2", absent_policy_response["cards"][0]["metric"]["value"])
                absent_policy_details = {item["label"]: item["value"] for item in absent_policy_response["cards"][0]["details"]}
                self.assertTrue(absent_policy_details["Default-branch ruleset required checks"].startswith("N/A"))
                self.assertTrue(absent_policy_details["Required deployment environments (rulesets)"].startswith("N/A"))
                self.assertTrue(absent_policy_details["Current required-check outcomes (default branch tips)"].startswith("N/A"))
                github_marker.payload = {**github_marker.payload, "default_branch_policy": saved_branch_policy}
                db.flush()
                self.assertEqual(
                    ["Alpha Project · Open requirement", "Beta Project · Completed epic"],
                    [task["name"] for task in by_title["Gantt Chart"]["tasks"]],
                )
                self.assertEqual("1", by_title["Milestone Roadmap"]["metric"]["value"])
                self.assertEqual([{"id": "source-ado-complete-epic", "name": "Completed epic", "planned_date": "2026-10-22", "status": "Done"}], by_title["Milestone Roadmap"]["milestone_items"])
                epic = db.get(SourceRecord, "source-ado-complete-epic")
                original_epic = epic.payload
                epic.payload = {key: value for key, value in original_epic.items() if key != "planned_start_date"}
                db.flush()
                due_only = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="sources-project-2", workspace_id=None, view="development", role="Admin", card_titles=["Milestone Roadmap", "Gantt Chart"]), principal, db,
                )
                due_cards = {card["title"]: card for card in due_only["cards"]}
                self.assertEqual("2026-10-22", due_cards["Milestone Roadmap"]["milestone_items"][0]["planned_date"])
                self.assertFalse(due_cards["Gantt Chart"].get("tasks"))
                epic.payload = original_epic
                db.flush()
                self.assertEqual("N/A", by_title["Channel Monitoring"]["metric"]["value"])
                self.assertEqual("1", by_title["Meeting Intelligence"]["metric"]["value"])
                self.assertEqual("2", by_title["SLO Burn & Synthetic"]["metric"]["value"])
                self.assertEqual("N/A", by_title["Release Timeline"]["metric"]["value"])
                self.assertIn("release", by_title["Release Timeline"]["provenance"]["reason"].casefold())
                self.assertEqual("1", by_title["Open Defects"]["metric"]["value"])
                self.assertEqual(
                    [{"id": "ENG-102", "title": "Current open defect", "project": "Alpha Project", "status": "In Progress", "priority": "High", "source": "jira", "source_record_id": "source-open-defect", "project_id": "sources-project-1", "workspace_id": "sources-workspace", "url": None}],
                    by_title["Open Defects"]["defects"],
                )
                self.assertEqual("N/A", by_title["Defect Trend"]["metric"]["value"])
                self.assertIn("sync", by_title["Defect Trend"]["description"].casefold())

                current_marker = db.get(SourceRecord, "source-current-work-item-inventory")
                current_marker.payload = {**current_marker.payload, "work_item_inventory_complete": False}
                db.flush()
                incomplete_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="sources-workspace", view="quality", role="Admin", card_titles=["Open Defects", "Story Inbox", "Gantt Chart", "Delivery Timeline", "Milestone Roadmap", "Branch & Version Health"]),
                    principal,
                    db,
                )
                self.assertEqual("N/A", incomplete_response["cards"][0]["metric"]["value"])
                self.assertIn("incomplete", incomplete_response["cards"][0]["description"].casefold())
                self.assertEqual("N/A", incomplete_response["cards"][1]["metric"]["value"])
                self.assertIn("incomplete", incomplete_response["cards"][1]["description"].casefold())
                self.assertEqual("N/A", incomplete_response["cards"][2]["metric"]["value"])
                self.assertIn("incomplete", incomplete_response["cards"][2]["description"].casefold())
                self.assertEqual("N/A", incomplete_response["cards"][3]["metric"]["value"])
                self.assertIn("incomplete", incomplete_response["cards"][3]["description"].casefold())
                self.assertEqual("N/A", incomplete_response["cards"][4]["metric"]["value"])
                self.assertIn("incomplete", incomplete_response["cards"][4]["description"].casefold())
                self.assertEqual("2", incomplete_response["cards"][5]["metric"]["value"])

                github_marker = db.get(SourceRecord, "source-github-branch-inventory")
                github_marker.payload = {**github_marker.payload, "branch_inventory_complete": False}
                db.flush()
                incomplete_branch_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="sources-workspace", view="development", role="Admin", card_titles=["Branch & Version Health"]),
                    principal,
                    db,
                )
                self.assertEqual("N/A", incomplete_branch_response["cards"][0]["metric"]["value"])
                self.assertIn("incomplete", incomplete_branch_response["cards"][0]["description"].casefold())

                github_marker.payload = {**github_marker.payload, "branch_inventory_complete": True}
                pending_branch_sync = IntegrationSyncRun(
                    id="sources-github-pending-sync", connection_id="sources-connection-2", status="queued", records_saved=0,
                    started_at=datetime(2026, 9, 30, 12, 1, tzinfo=timezone.utc),
                )
                db.add(pending_branch_sync)
                for state in ("queued", "running"):
                    pending_branch_sync.status = state
                    db.flush()
                    pending_branch = get_live_card_metrics(
                        LiveCardMetricsInput(project_id=None, workspace_id="sources-workspace", view="development", role="Admin", card_titles=["Branch & Version Health"]),
                        principal, db,
                    )["cards"][0]
                    self.assertEqual("N/A", pending_branch["metric"]["value"])
                    self.assertIn("import is in progress; wait", pending_branch["description"])
                db.delete(pending_branch_sync)
                db.flush()
                db.add(IntegrationSyncRun(
                    id="sources-github-failed-sync", connection_id="sources-connection-2", status="failed", records_saved=0,
                    started_at=datetime(2026, 9, 30, 12, 1, tzinfo=timezone.utc),
                ))
                db.flush()
                failed_sync_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="sources-workspace", view="development", role="Admin", card_titles=["Branch & Version Health"]),
                    principal,
                    db,
                )
                self.assertEqual("N/A", failed_sync_response["cards"][0]["metric"]["value"])
                self.assertIn("latest", failed_sync_response["cards"][0]["description"].casefold())

                db.add(IntegrationSyncRun(
                    id="sources-github-stale-inventory-sync", connection_id="sources-connection-2", status="completed", records_saved=0,
                    started_at=datetime(2026, 9, 30, 12, 2, tzinfo=timezone.utc),
                ))
                db.flush()
                stale_inventory_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="sources-workspace", view="development", role="Admin", card_titles=["Branch & Version Health"]),
                    principal,
                    db,
                )
                self.assertEqual("N/A", stale_inventory_response["cards"][0]["metric"]["value"])
                self.assertIn("matching current", stale_inventory_response["cards"][0]["description"].casefold())

                current_marker.payload = {**current_marker.payload, "work_item_inventory_complete": True}
                open_defect = db.get(SourceRecord, "source-open-defect")
                open_defect.payload = {**open_defect.payload, "status": None}
                db.flush()
                missing_state_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="sources-workspace", view="quality", role="Admin", card_titles=["Open Defects", "Story Inbox"]),
                    principal,
                    db,
                )
                self.assertEqual("N/A", missing_state_response["cards"][0]["metric"]["value"])
                self.assertIn("workflow state", missing_state_response["cards"][0]["description"].casefold())
                self.assertEqual("N/A", missing_state_response["cards"][1]["metric"]["value"])
                self.assertIn("workflow state", missing_state_response["cards"][1]["description"].casefold())

                self.assertEqual("workspace_selected_source_records", by_title["Release Timeline"]["provenance"]["source"])
                self.assertNotIn("v2.1", str(by_title["Release Timeline"]))
                self.assertEqual(by_title["Release Timeline"]["metric"], by_title["Release Status"]["metric"])
                self.assertEqual(by_title["Release Timeline"].get("details"), by_title["Release Status"].get("details"))
                self.assertEqual(by_title["Release Timeline"]["provenance"]["source"], by_title["Release Status"]["provenance"]["source"])
                workspace_integration_health = by_title["Integration Health"]
                self.assertEqual(workspace_integration_health["metric"], by_title["Data Integration"]["metric"])
                self.assertEqual(workspace_integration_health["details"], by_title["Data Integration"]["details"])
                self.assertEqual(workspace_integration_health["provenance"]["source"], by_title["Data Integration"]["provenance"]["source"])
                self.assertEqual("1.0d", by_title["SDLC Velocity"]["metric"]["value"], by_title["SDLC Velocity"])
                self.assertEqual("1", next(detail["value"] for detail in by_title["SDLC Velocity"]["details"] if detail["label"] == "Completed work items"))
                self.assertIn({"label": "Development", "value": "1.0d"}, by_title["SDLC Velocity"]["details"])
                self.assertNotIn("UNSEL-1", str(by_title["SDLC Velocity"]))
                source_by_title = {
                    "Code Review Queue": "workspace_selected_complete_github_gitlab_azure_devops_pull_request_inventory",
                    "Integration Health": "workspace_integration_sync_runs",
                    "Data Integration": "workspace_integration_sync_runs",
                    "Channel Monitoring": "slack_thread_activity",
                }
                for card in response["cards"]:
                    self.assertEqual("sources-workspace", card["provenance"]["workspace_id"])
                    self.assertEqual(
                        source_by_title.get(card["title"], "workspace_selected_source_records"),
                        card["provenance"]["source"],
                    )
                self.assertNotIn("ENG-FOREIGN", str(response))
                self.assertNotIn("ENG-UNSELECTED", str(response))
                self.assertNotIn("ENG-DISABLED", str(response))
                self.assertNotIn("ENG-OLD", str(by_title["Open Defects"]))
                self.assertNotIn("private-source-credential", str(response))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_workspace_evidence_cards_aggregate_live_sources_and_upload_fallbacks_per_project(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="workspace-evidence-user", display_name="Evidence Workspace User", role="Admin")
        now = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        titles = [
            "Test Coverage", "Recent Executions", "Quality Trends", "Security Findings", "Automated Scanning",
            "SBOM Management", "SBOM Integrity", "Flaky Test Register", "Cross-Project Dependency Map",
        ]
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="evidence-user", subject=principal.subject, display_name=principal.display_name, role="Admin"),
                    Workspace(id="evidence-workspace", name="Evidence Rollup Workspace", slug="evidence-rollup-workspace"),
                    Workspace(id="evidence-foreign-workspace", name="Foreign Evidence Workspace", slug="foreign-evidence-workspace"),
                ])
                db.flush()
                db.add_all([
                    Project(id="evidence-project-alpha", workspace_id="evidence-workspace", name="Alpha Evidence", slug="evidence-alpha"),
                    Project(id="evidence-project-beta", workspace_id="evidence-workspace", name="Beta Evidence", slug="evidence-beta"),
                    Project(id="evidence-project-foreign", workspace_id="evidence-foreign-workspace", name="Foreign Evidence", slug="evidence-foreign"),
                    WorkspaceMembership(id="evidence-membership", workspace_id="evidence-workspace", user_id="evidence-user", role="Admin"),
                ])
                db.flush()
                db.add_all([
                    IntegrationConnection(id="evidence-connection", workspace_id="evidence-workspace", project_id="evidence-project-alpha", created_by="evidence-user", provider="github", external_account_id="evidence-repo", auth_type="app", credential_ciphertext="private-evidence-credential", status="connected"),
                    IntegrationConnection(id="evidence-connection-ado", workspace_id="evidence-workspace", project_id="evidence-project-alpha", created_by="evidence-user", provider="azure_pipelines", external_account_id="evidence-ado-project", auth_type="personal_access_token", credential_ciphertext="private-ado-credential", status="connected"),
                ])
                db.flush()
                db.add_all([
                    IntegrationResource(id="evidence-resource", connection_id="evidence-connection", resource_type="repository", external_id="repo-alpha", name="Alpha repository", selected=True),
                    IntegrationResource(id="evidence-resource-ado", connection_id="evidence-connection-ado", resource_type="azure_project", external_id="ado-project-alpha", name="Alpha Azure project", selected=True),
                ])
                db.flush()
                db.add(IntegrationSyncRun(
                    id="evidence-github-sync", connection_id="evidence-connection", status="completed", records_saved=7,
                    started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
                ))
                db.flush()
                db.add_all([
                    SourceRecord(id="evidence-source-coverage", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="coverage_report", external_id="coverage-alpha", title="Alpha coverage", payload={"covered_lines": 80, "total_lines": 100}, source_updated_at=now),
                    SourceRecord(id="evidence-source-test", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="test_result", external_id="test-alpha", title="Alpha execution", payload={}, source_updated_at=now),
                    SourceRecord(id="evidence-source-finding-open", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="security_finding", external_id="finding-open", title="Open finding", payload={"source": "github_code_scanning", "state": "open", "severity": "high"}, source_updated_at=now),
                    SourceRecord(id="evidence-source-finding-fixed", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="security_finding", external_id="finding-fixed", title="Fixed finding", payload={"source": "github_code_scanning", "state": "fixed", "severity": "low"}, source_updated_at=now),
                    SourceRecord(id="evidence-source-scan", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="security_scan", external_id="scan-alpha", title="Alpha scan", payload={"source": "github_code_scanning", "status": "completed", "tool_name": "CodeQL", "results_count": 1, "rules_count": 1}, source_updated_at=now),
                    SourceRecord(id="evidence-source-alert-marker", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="github_code_scanning_alert_sync", external_id="repo-alpha", title="GitHub Code Scanning alert inventory", payload={"source": "github_code_scanning", "status": "completed", "alert_ids": ["finding-open", "finding-fixed"], "alert_inventory_complete": True, "alerts_seen": 2}, source_updated_at=now),
                    SourceRecord(id="evidence-source-analysis-marker", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="github_code_scanning_analysis_sync", external_id="repo-alpha", title="GitHub Code Scanning analysis window", payload={"source": "github_code_scanning", "status": "completed", "analysis_ids": ["scan-alpha"], "analysis_window_complete": True, "analysis_history_complete": True, "analyses_seen": 1}, source_updated_at=now),
                    SourceRecord(id="evidence-source-sbom-1", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="sbom_component", external_id="component-alpha-1", title="Component one", payload={}, source_updated_at=now),
                    SourceRecord(id="evidence-source-sbom-2", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="sbom_component", external_id="component-alpha-2", title="Component two", payload={}, source_updated_at=now),
                    SourceRecord(id="evidence-source-sbom-3", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection", resource_id="evidence-resource", object_type="sbom_component", external_id="component-alpha-3", title="Component three", payload={}, source_updated_at=now),
                    SourceRecord(id="evidence-ado-test-older", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection-ado", resource_id="evidence-resource-ado", object_type="test_result", external_id="ado-run-older", title="Older Azure test run", payload={"source": "azure_pipelines", "tests": 10, "passed": 8, "state": "completed", "automated": True, "summary_complete": True}, source_updated_at=datetime(2026, 9, 28, 10, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="evidence-ado-test-old", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection-ado", resource_id="evidence-resource-ado", object_type="test_result", external_id="ado-run-old", title="Earlier Azure test run", payload={"source": "azure_pipelines", "tests": 10, "passed": 6, "state": "completed", "automated": True, "summary_complete": True}, source_updated_at=datetime(2026, 9, 29, 10, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="evidence-ado-test-current", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection-ado", resource_id="evidence-resource-ado", object_type="test_result", external_id="ado-run-current", title="Latest Azure test run", payload={"source": "azure_pipelines", "tests": 10, "passed": 9, "state": "completed", "automated": True, "summary_complete": True}, source_updated_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="evidence-ado-test-stale", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection-ado", resource_id="evidence-resource-ado", object_type="test_result", external_id="ado-run-stale", title="Stale Azure test run", payload={"source": "azure_pipelines", "tests": 10, "passed": 0, "state": "completed", "automated": True, "summary_complete": True}, source_updated_at=datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc)),
                    SourceRecord(id="evidence-ado-sync", workspace_id="evidence-workspace", project_id="evidence-project-alpha", connection_id="evidence-connection-ado", resource_id="evidence-resource-ado", object_type="azure_pipeline_sync", external_id="ado-project-alpha", title="Azure pipeline inventory", payload={"source": "azure_pipelines", "status": "completed", "test_run_ids": ["ado-run-older", "ado-run-old", "ado-run-current"], "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1}, source_updated_at=now),
                ])
                db.flush()
                artifacts = [
                    EvidenceArtifact(id="artifact-coverage-beta", workspace_id="evidence-workspace", project_id="evidence-project-beta", uploaded_by="evidence-user", artifact_format="lcov", kind="coverage_report", file_name="beta-coverage.info", sha256="1" * 64, byte_size=100, summary_json={"covered_lines": 40, "total_lines": 100}, created_at=now),
                    EvidenceArtifact(id="artifact-junit-beta", workspace_id="evidence-workspace", project_id="evidence-project-beta", uploaded_by="evidence-user", artifact_format="junit", kind="test_result", file_name="beta-run.xml", sha256="2" * 64, byte_size=100, summary_json={"tests": 10, "passed": 9, "failures": 1, "errors": 0, "execution_started_at": "2026-09-28T10:00:00+00:00"}, created_at=datetime(2026, 9, 28, 11, 0, tzinfo=timezone.utc)),
                    EvidenceArtifact(id="artifact-sarif-beta", workspace_id="evidence-workspace", project_id="evidence-project-beta", uploaded_by="evidence-user", artifact_format="sarif", kind="security_scan", file_name="beta-scan.sarif", sha256="3" * 64, byte_size=100, summary_json={"findings_total": 4, "suppressed_findings": 1, "by_severity": {"critical": 1, "high": 1, "medium": 1, "low": 1}}, created_at=now),
                    EvidenceArtifact(id="artifact-sbom-beta", workspace_id="evidence-workspace", project_id="evidence-project-beta", uploaded_by="evidence-user", artifact_format="cyclonedx", kind="sbom_component", file_name="beta-bom.json", sha256="4" * 64, byte_size=100, summary_json={
                        "component_count": 12, "license_count": 5, "component_types": {"library": 12},
                        "dependency_graph": {"schema_version": 1, "node_count": 3, "edge_count": 1, "relationships_declared": True, "nodes": [
                            {"id": "beta-app", "name": "beta-app", "version": "1.0", "type": "application"},
                            {"id": "beta-common", "name": "@engos/common", "version": "2.4.1", "type": "library"},
                            {"id": "beta-parser", "name": "parser", "version": "1.0", "type": "library", "ecosystem": "pypi"},
                        ], "edges": [{"from": "beta-app", "to": "beta-common"}], "nodes_truncated": False, "edges_truncated": False},
                    }, created_at=now),
                    EvidenceArtifact(id="artifact-sbom-alpha", workspace_id="evidence-workspace", project_id="evidence-project-alpha", uploaded_by="evidence-user", artifact_format="spdx", kind="sbom_component", file_name="alpha-bom.json", sha256="8" * 64, byte_size=100, summary_json={
                        "component_count": 2, "license_count": 1,
                        "dependency_graph": {"schema_version": 1, "node_count": 3, "edge_count": 1, "relationships_declared": True, "nodes": [
                            {"id": "alpha-app", "name": "alpha-app", "version": "1.0", "type": "application"},
                            {"id": "alpha-common", "name": "@engos/common", "version": "2.4.1", "type": "library"},
                            {"id": "alpha-parser", "name": "parser", "version": "1.0", "type": "library", "ecosystem": "npm"},
                        ], "edges": [{"from": "alpha-app", "to": "alpha-common"}], "nodes_truncated": False, "edges_truncated": False},
                    }, created_at=now),
                    EvidenceArtifact(id="artifact-junit-alpha-flaky", workspace_id="evidence-workspace", project_id="evidence-project-alpha", uploaded_by="evidence-user", artifact_format="junit", kind="test_result", file_name="alpha-flaky.xml", sha256="5" * 64, byte_size=100, summary_json={"tests": 2, "passed": 2, "explicit_flaky_count": 1, "test_cases": []}, created_at=now),
                    EvidenceArtifact(id="artifact-junit-beta-flaky", workspace_id="evidence-workspace", project_id="evidence-project-beta", uploaded_by="evidence-user", artifact_format="junit", kind="test_result", file_name="beta-flaky.xml", sha256="6" * 64, byte_size=100, summary_json={"tests": 3, "passed": 3, "explicit_flaky_count": 2, "test_cases": [], "execution_started_at": "2026-09-30T10:00:00+00:00"}, created_at=now),
                    EvidenceArtifact(id="artifact-sarif-foreign", workspace_id="evidence-foreign-workspace", project_id="evidence-project-foreign", uploaded_by="evidence-user", artifact_format="sarif", kind="security_scan", file_name="private-foreign.sarif", sha256="7" * 64, byte_size=100, summary_json={"findings_total": 90, "suppressed_findings": 0, "by_severity": {}}, created_at=now),
                    EvidenceArtifact(id="artifact-sbom-foreign", workspace_id="evidence-foreign-workspace", project_id="evidence-project-foreign", uploaded_by="evidence-user", artifact_format="cyclonedx", kind="sbom_component", file_name="private-foreign-bom.json", sha256="9" * 64, byte_size=100, summary_json={
                        "component_count": 1,
                        "dependency_graph": {"schema_version": 1, "node_count": 1, "edge_count": 0, "relationships_declared": True, "nodes": [
                            {"id": "foreign-secret", "name": "foreign-secret-package", "version": "9.9", "type": "library"},
                        ], "edges": [], "nodes_truncated": False, "edges_truncated": False},
                    }, created_at=now),
                ]
                db.add_all(artifacts)
                db.flush()

                response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id=None,
                        workspace_id="evidence-workspace",
                        view="quality",
                        role="Admin",
                        card_titles=titles,
                    ),
                    principal,
                    db,
                )
                by_title = {card["title"]: card for card in response["cards"]}
                self.assertEqual("60.0%", by_title["Test Coverage"]["metric"]["value"])
                self.assertEqual("6", by_title["Recent Executions"]["metric"]["value"])
                self.assertEqual("92.3%", by_title["Quality Trends"]["metric"]["value"])
                self.assertEqual("workspace_azure_pipeline_and_junit_runs", by_title["Quality Trends"]["provenance"]["source"])
                self.assertIn({"label": "Weighted prior pass rate", "value": "75.0%"}, by_title["Quality Trends"]["details"])
                self.assertIn({"label": "Change vs prior project runs", "value": "+17.3 percentage points"}, by_title["Quality Trends"]["details"])
                history = next(detail["value"] for detail in by_title["Quality Trends"]["details"] if detail["label"] == "Recent run history by project")
                self.assertIn("Alpha Evidence (Azure Pipelines): 2026-09-28 10:00Z 80.0% (8/10)", history)
                self.assertIn("Beta Evidence (JUnit execution): 2026-09-28 10:00Z 90.0% (9/10)", history)
                self.assertNotIn("ado-run-stale", str(by_title["Quality Trends"]))
                self.assertEqual("5", by_title["Security Findings"]["metric"]["value"])
                self.assertEqual("2", by_title["Automated Scanning"]["metric"]["value"])
                self.assertEqual("15", by_title["SBOM Management"]["metric"]["value"])
                self.assertEqual(by_title["SBOM Management"]["metric"]["value"], by_title["SBOM Integrity"]["metric"]["value"])
                self.assertIn("does not establish sbom coverage", by_title["SBOM Integrity"]["description"].casefold())
                self.assertEqual("2", by_title["Flaky Test Register"]["metric"]["value"])
                self.assertIn("Beta Evidence: 2026-09-28=N/A; 2026-09-30=2", by_title["Flaky Test Register"]["status_line"])
                dependency_map = by_title["Cross-Project Dependency Map"]
                self.assertEqual("1", dependency_map["metric"]["value"])
                self.assertEqual("workspace_sbom_dependency_graphs", dependency_map["provenance"]["source"])
                self.assertIn({"label": "Shared @engos/common@2.4.1", "value": "Alpha Evidence, Beta Evidence"}, dependency_map["details"])
                self.assertFalse(any(item["label"] == "Shared parser@1.0" for item in dependency_map["details"]))
                self.assertIn("Alpha Evidence", str(response))
                self.assertNotIn("private-foreign.sarif", str(response))
                self.assertNotIn("foreign-secret-package", str(response))
                self.assertNotIn("private-evidence-credential", str(response))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_quality_trend_stays_na_without_valid_junit_counts(self) -> None:
        project = SimpleNamespace(id="project-1")
        invalid = SimpleNamespace(
            kind="test_result", artifact_format="junit", file_name="invalid.xml",
            created_at=datetime.now(timezone.utc), summary_json={"tests": 0, "passed": 0},
        )

        result = _metric_value(None, project, "Quality Trends", [], [invalid])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertEqual("selected_azure_pipeline_or_testrail_test_run_summaries_or_uploaded_junit", result["provenance"]["source"])

    def test_my_test_queue_uses_current_users_email_and_complete_ado_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(
            subject="queue-user", display_name="QA User", email="qa@example.test", email_verified=True, role="QA Engineer",
        )
        qa_identity = hashlib.sha256(b"qa@example.test").hexdigest()
        other_identity = hashlib.sha256(b"other@example.test").hexdigest()
        now = datetime(2026, 10, 4, 10, 0, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="queue-user-id", subject=principal.subject, email=principal.email, display_name=principal.display_name, role=principal.role),
                    Workspace(id="queue-workspace", name="Queue Workspace", slug="queue-workspace"),
                    Workspace(id="queue-foreign-workspace", name="Foreign Queue Workspace", slug="foreign-queue-workspace"),
                ])
                db.flush()
                db.add_all([
                    Project(id="queue-project-alpha", workspace_id="queue-workspace", name="Alpha", slug="queue-alpha"),
                    Project(id="queue-project-beta", workspace_id="queue-workspace", name="Beta", slug="queue-beta"),
                    Project(id="queue-project-foreign", workspace_id="queue-foreign-workspace", name="Foreign", slug="queue-foreign"),
                    WorkspaceMembership(id="queue-membership", workspace_id="queue-workspace", user_id="queue-user-id", role="QA Engineer"),
                ])
                db.flush()
                connections = [
                    IntegrationConnection(id=f"queue-connection-{key}", workspace_id=workspace_id, project_id=project_id, created_by="queue-user-id", provider="azure_devops", external_account_id=f"account-{key}", auth_type="personal_access_token", credential_ciphertext="private-credential", status="connected")
                    for key, workspace_id, project_id in (
                        ("alpha", "queue-workspace", "queue-project-alpha"),
                        ("beta", "queue-workspace", "queue-project-beta"),
                        ("foreign", "queue-foreign-workspace", "queue-project-foreign"),
                    )
                ]
                db.add_all(connections)
                db.flush()
                resources = [
                    IntegrationResource(id=f"queue-resource-{key}", connection_id=f"queue-connection-{key}", resource_type="ado_project", external_id=f"ado-{key}", name=f"{key.title()} ADO project", selected=True)
                    for key in ("alpha", "beta", "foreign")
                ]
                db.add_all(resources)
                db.flush()

                def test_case(key: str, work_item_id: str, title: str, state: str, identity_hash: str, assignee: str = "QA Board User") -> SourceRecord:
                    return SourceRecord(
                        id=f"queue-case-{key}-{work_item_id}", workspace_id="queue-workspace" if key != "foreign" else "queue-foreign-workspace",
                        project_id=f"queue-project-{key}", connection_id=f"queue-connection-{key}", resource_id=f"queue-resource-{key}",
                        object_type="test_case", external_id=work_item_id, title=title,
                        payload={"source": "azure_devops", "status": state, "assignee": assignee, "assignee_identity_hash": identity_hash},
                        source_updated_at=now,
                    )

                db.add_all([
                    test_case("alpha", "101", "Alpha login scenario", "Ready", qa_identity),
                    test_case("alpha", "102", "Other owner's scenario", "Ready", other_identity, "Other User"),
                    test_case("alpha", "103", "Closed alpha scenario", "Closed", qa_identity),
                    test_case("beta", "201", "Beta search scenario", "Design", qa_identity),
                    test_case("foreign", "301", "Foreign private scenario", "Ready", qa_identity),
                    SourceRecord(id="queue-sync-alpha", workspace_id="queue-workspace", project_id="queue-project-alpha", connection_id="queue-connection-alpha", resource_id="queue-resource-alpha", object_type="ado_test_case_sync", external_id="ado-alpha", title="Alpha test-case inventory", payload={"source": "azure_devops", "status": "completed", "test_case_inventory_complete": True, "test_case_ids": ["101", "102", "103"]}, source_updated_at=now),
                    SourceRecord(id="queue-sync-beta", workspace_id="queue-workspace", project_id="queue-project-beta", connection_id="queue-connection-beta", resource_id="queue-resource-beta", object_type="ado_test_case_sync", external_id="ado-beta", title="Beta test-case inventory", payload={"source": "azure_devops", "status": "completed", "test_case_inventory_complete": True, "test_case_ids": ["201"]}, source_updated_at=now),
                    SourceRecord(id="queue-sync-foreign", workspace_id="queue-foreign-workspace", project_id="queue-project-foreign", connection_id="queue-connection-foreign", resource_id="queue-resource-foreign", object_type="ado_test_case_sync", external_id="ado-foreign", title="Foreign test-case inventory", payload={"source": "azure_devops", "status": "completed", "test_case_inventory_complete": True, "test_case_ids": ["301"]}, source_updated_at=now),
                ])
                db.flush()

                project_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="queue-project-alpha", workspace_id="queue-workspace", view="quality", role="QA Engineer", card_titles=["My Test Queue"]),
                    principal,
                    db,
                )
                workspace_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id=None, workspace_id="queue-workspace", view="quality", role="QA Engineer", card_titles=["My Test Queue"]),
                    principal,
                    db,
                )
                project_card = project_response["cards"][0]
                workspace_card = workspace_response["cards"][0]

                self.assertEqual("1", project_card["metric"]["value"])
                self.assertEqual("selected_provider_assigned_test_cases", project_card["provenance"]["source"])
                self.assertEqual(
                    [{"id": "101", "title": "Alpha login scenario", "project": "Alpha", "status": "Ready", "source_record_id": "queue-case-alpha-101", "project_id": "queue-project-alpha", "workspace_id": "queue-workspace", "provider": "azure_devops", "url": None}],
                    project_card["test_cases"],
                )
                self.assertIn({"label": "Test case", "value": "101 · Alpha login scenario"}, project_card["details"])
                self.assertIn({"label": "Test state", "value": "Ready"}, project_card["details"])
                self.assertIn({"label": "Assignee", "value": "QA Board User"}, project_card["details"])
                self.assertEqual("2", workspace_card["metric"]["value"])
                self.assertEqual("workspace_selected_provider_assigned_test_cases", workspace_card["provenance"]["source"])
                self.assertEqual({"101", "201"}, {item["id"] for item in workspace_card["test_cases"]})
                self.assertEqual({"Alpha", "Beta"}, {item["project"] for item in workspace_card["test_cases"]})
                self.assertNotIn("Foreign private scenario", str(workspace_response))
                self.assertNotIn("other@example.test", str(workspace_response))
                self.assertNotIn("qa@example.test", str(workspace_response))
                self.assertNotIn("private-credential", str(workspace_response))

                unverified = principal.model_copy(update={"email_verified": False})
                unverified_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="queue-project-alpha", workspace_id=None, view="quality", role="QA Engineer", card_titles=["My Test Queue"]),
                    unverified, db,
                )
                self.assertEqual("N/A", unverified_response["cards"][0]["metric"]["value"])

                no_email = live_card_metrics(db, db.get(Project, "queue-project-alpha"), ["My Test Queue"])
                self.assertEqual("N/A", no_email[0]["metric"]["value"])
                self.assertIn("email", no_email[0]["provenance"]["reason"].casefold())

                incomplete = db.get(SourceRecord, "queue-sync-alpha")
                incomplete.payload = {**incomplete.payload, "test_case_inventory_complete": False}
                db.flush()
                partial_inventory = live_card_metrics(
                    db,
                    db.get(Project, "queue-project-alpha"),
                    ["My Test Queue"],
                    principal_email=principal.email,
                )
                self.assertEqual("N/A", partial_inventory[0]["metric"]["value"])
                self.assertIn("complete", partial_inventory[0]["provenance"]["reason"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_integrations_card_uses_onboarding_provider_and_latest_sync_records(self) -> None:
        project = SimpleNamespace(id="project-1")
        connections = [
            SimpleNamespace(id="conn-jira", provider="jira", status="connected", last_error_code=None, credential_ciphertext="secret-jira"),
            SimpleNamespace(id="conn-gh", provider="github", status="connected", last_error_code=None, credential_ciphertext="secret-github"),
            SimpleNamespace(id="conn-prom", provider="prometheus", status="connected", last_error_code=None, credential_ciphertext="secret-prometheus"),
        ]
        runs = [
            SimpleNamespace(id="run-jira", connection_id="conn-jira", status="completed", records_saved=12, started_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)),
            SimpleNamespace(id="run-gh", connection_id="conn-gh", status="failed", records_saved=0, started_at=datetime(2026, 9, 30, 11, 0, tzinfo=timezone.utc)),
            SimpleNamespace(id="run-prom", connection_id="conn-prom", status="running", records_saved=0, started_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)),
        ]

        def result(rows):
            return SimpleNamespace(all=lambda: rows)

        db = Mock()
        db.scalars.side_effect = [result(connections), result([run.id for run in runs]), result(runs)]

        integrations = _metric_value(db, project, "Integrations", [], [])

        self.assertEqual("3", integrations["metric"]["value"])
        self.assertEqual("connected sources", integrations["metric"]["label"])
        self.assertEqual("project_integration_sync_runs", integrations["provenance"]["source"])
        self.assertIn({"label": "Jira Cloud", "value": "Completed · 12 saved"}, integrations["details"])
        self.assertIn({"label": "GitHub", "value": "Failed"}, integrations["details"])
        self.assertIn({"label": "Prometheus", "value": "Running"}, integrations["details"])
        self.assertNotIn("secret-jira", str(integrations))
        self.assertNotIn("secret-github", str(integrations))
        self.assertNotIn("secret-prometheus", str(integrations))

        health_db = Mock()
        health_db.scalars.side_effect = [result(connections), result([run.id for run in runs]), result(runs)]
        health = _metric_value(health_db, project, "Integration Health", [], [])
        data_integration_db = Mock()
        data_integration_db.scalars.side_effect = [result(connections), result([run.id for run in runs]), result(runs)]
        data_integration = _metric_value(data_integration_db, project, "Data Integration", [], [])
        self.assertEqual("1/3", health["metric"]["value"])
        self.assertEqual("completed latest syncs", health["metric"]["label"])
        self.assertEqual(3, health["provenance"]["record_count"])
        self.assertEqual(health["metric"], data_integration["metric"])
        self.assertEqual(health["details"], data_integration["details"])
        self.assertEqual(health["provenance"]["source"], data_integration["provenance"]["source"])

    def test_integration_health_is_na_without_connected_sources(self) -> None:
        db = Mock()
        db.scalars.return_value = SimpleNamespace(all=lambda: [])
        result = _metric_value(db, SimpleNamespace(id="project-1"), "Integration Health", [], [])
        data_integration = _metric_value(db, SimpleNamespace(id="project-1"), "Data Integration", [], [])

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("No connected integrations", result["provenance"]["reason"])
        self.assertEqual(result["metric"], data_integration["metric"])
        self.assertIn("No connected integrations", data_integration["provenance"]["reason"])

    def test_admin_cards_use_workspace_membership_roles_and_scoped_audit_events(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, WorkspaceMembership.__table__,
            IntegrationConnection.__table__, AuditEvent.__table__, WorkspaceInvitation.__table__,
            Requirement.__table__, RISession.__table__, AnalysisRun.__table__, AcceptanceCriterion.__table__,
            Conflict.__table__, ProviderIdentityMapping.__table__, UATSession.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="user-admin", subject="subject-admin", email="private-admin@example.test", display_name="Private Admin Name", role="Admin", is_active=True),
                    User(id="user-dev", subject="subject-dev", email="private-dev@example.test", display_name="Private Dev Name", role="Developer", is_active=True),
                    User(id="user-inactive", subject="subject-inactive", email="private-inactive@example.test", display_name="Private Inactive Name", role="Developer", is_active=False),
                    Workspace(id="workspace-1", name="Admin Metrics Workspace", slug="admin-metrics-workspace"),
                    Project(id="project-1", workspace_id="workspace-1", name="Admin Metrics Project", slug="admin-metrics-project"),
                ])
                db.flush()
                db.add_all([
                    WorkspaceMembership(id="membership-admin", workspace_id="workspace-1", user_id="user-admin", role="Admin"),
                    WorkspaceMembership(id="membership-dev", workspace_id="workspace-1", user_id="user-dev", role="Developer"),
                    WorkspaceMembership(id="membership-inactive", workspace_id="workspace-1", user_id="user-inactive", role="Developer"),
                    IntegrationConnection(id="connection-jira", workspace_id="workspace-1", project_id="project-1", created_by="user-admin", provider="jira", external_account_id="jira-account", auth_type="api_token", credential_ciphertext="credential-not-for-card-api", status="connected"),
                ])
                db.add_all([
                    Requirement(id="requirement-1", workspace_id="workspace-1", project_id="project-1", title="Scoped requirement", description="", status="draft", created_by="user-admin"),
                    UATSession(id="uat-session-1", workspace_id="workspace-1", project_id="project-1", title="Scoped UAT", status="active", created_by="user-admin"),
                    ProviderIdentityMapping(id="identity-map-1", workspace_id="workspace-1", project_id="project-1", connection_id="connection-jira", provider_identity_hash="a" * 64, user_id="user-dev"),
                ])
                db.flush()
                db.add_all([
                    RISession(id="ri-session-1", workspace_id="workspace-1", project_id="project-1", requirement_id="requirement-1", created_by="user-admin", title="Scoped RI", status="active"),
                ])
                db.flush()
                db.add(AnalysisRun(id="analysis-run-1", session_id="ri-session-1", requirement_id="requirement-1", status="queued"))
                db.add_all([
                    AuditEvent(id="audit-project", actor_user_id="user-admin", actor_name="Private Admin Name", action="project.created", entity_type="project", entity_id="project-1", details={"workspace_id": "workspace-1"}, created_at=datetime(2026, 9, 30, 8, 0, tzinfo=timezone.utc)),
                    AuditEvent(id="audit-integration", actor_user_id="user-admin", actor_name="Private Admin Name", action="integration.verified", entity_type="integration", entity_id="connection-jira", details={"provider": "jira"}, created_at=datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)),
                    AuditEvent(id="audit-ri-chat", actor_user_id="user-dev", actor_name="Private Dev Name", action="ri.chat.completed", entity_type="ri_session", entity_id="ri-session-1", details={}, created_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)),
                    AuditEvent(id="audit-ri-analysis", actor_user_id="user-dev", actor_name="Private Dev Name", action="ri.analysis.queued", entity_type="analysis_run", entity_id="analysis-run-1", details={}, created_at=datetime(2026, 9, 30, 11, 0, tzinfo=timezone.utc)),
                    AuditEvent(id="audit-identity-map", actor_user_id="user-admin", actor_name="Private Admin Name", action="integration.assignee_identity_mapped", entity_type="provider_identity_mapping", entity_id="identity-map-1", details={}, created_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)),
                    AuditEvent(id="audit-uat", actor_user_id="user-dev", actor_name="Private Dev Name", action="uat.assignment.signed_off", entity_type="uat_assignment", entity_id="uat-assignment-1", details={"session_id": "uat-session-1"}, created_at=datetime(2026, 9, 30, 13, 0, tzinfo=timezone.utc)),
                    AuditEvent(id="audit-evidence", actor_user_id="user-dev", actor_name="Private Dev Name", action="project.evidence_ingested", entity_type="evidence_artifact", entity_id="artifact-evidence", details={"project_id": "project-1", "format": "junit"}, created_at=datetime(2026, 9, 30, 14, 0, tzinfo=timezone.utc)),
                    AuditEvent(id="audit-unrelated", actor_user_id="user-dev", actor_name="Private Dev Name", action="project.created", entity_type="project", entity_id="another-project", details={"workspace_id": "another-workspace"}, created_at=datetime(2026, 9, 30, 11, 0, tzinfo=timezone.utc)),
                ])
                db.flush()

                members = _metric_value(db, project, "Members & Activity", [], [])
                role_assignments = _metric_value(db, project, "RBAC Role Management", [], [])
                permission_matrix = _metric_value(db, project, "Permission Matrix", [], [])
                audit = _metric_value(db, project, "Audit Trail", [], [])
                admin_actions = _metric_value(db, project, "Admin Actions", [], [])

                self.assertEqual("3", members["metric"]["value"])
                self.assertIn({"label": "Active members", "value": "2"}, members["details"])
                self.assertIn({"label": "Inactive members", "value": "1"}, members["details"])
                self.assertIn({"label": "Role: Developer", "value": "1 active / 1 inactive"}, members["details"])
                self.assertIn({"label": "Project audit events", "value": "7"}, members["details"])
                self.assertEqual("2", role_assignments["metric"]["value"])
                self.assertEqual("workspace_membership_role_assignments", role_assignments["provenance"]["source"])
                self.assertIn({"label": "Developer", "value": "1 active / 1 inactive"}, role_assignments["details"])
                self.assertEqual("31", permission_matrix["metric"]["value"])
                self.assertIn({"label": "MFA", "value": "N/A"}, permission_matrix["details"])
                self.assertIn("application_authorization_policy", permission_matrix["provenance"]["source"])
                self.assertEqual("7", audit["metric"]["value"])
                self.assertEqual("7", admin_actions["metric"]["value"])
                self.assertEqual("project_scoped_audit_events", audit["provenance"]["source"])
                self.assertTrue(any(detail["value"] == "evidence_artifact: project.evidence_ingested" for detail in audit["details"]))
                self.assertIn({"label": "Category: IAM events", "value": "1"}, audit["details"])
                self.assertIn({"label": "Category: LLM / AI", "value": "2"}, audit["details"])
                self.assertIn({"label": "Category: Security", "value": "N/A"}, audit["details"])
                self.assertIn({"label": "Category: System", "value": "N/A"}, audit["details"])
                self.assertTrue(any(detail["value"] == "ri_session: ri.chat.completed" for detail in audit["details"]))
                self.assertTrue(any(detail["value"] == "analysis_run: ri.analysis.queued" for detail in audit["details"]))
                self.assertTrue(any(detail["value"] == "uat_assignment: uat.assignment.signed_off" for detail in audit["details"]))
                for result in (members, role_assignments, audit, admin_actions):
                    self.assertNotIn("Private Admin Name", str(result))
                    self.assertNotIn("private-admin@example.test", str(result))
                    self.assertNotIn("credential-not-for-card-api", str(result))
                self.assertNotIn("another-project", str(audit))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_integration_sync_selection_uses_latest_run_in_sql(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationSyncRun.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="user-1", subject="integration-test-user", email=None, display_name="Integration Test", role="Admin"),
                    Workspace(id="workspace-1", name="Integration Test Workspace", slug="integration-test-workspace"),
                    Project(id="project-1", workspace_id="workspace-1", name="Integration Test Project", slug="integration-test-project"),
                ])
                db.flush()
                connections = [
                    IntegrationConnection(id="conn-jira", workspace_id="workspace-1", project_id="project-1", created_by="user-1", provider="jira", external_account_id="jira-account", auth_type="api_token", credential_ciphertext="credential-must-not-leak", status="connected"),
                    IntegrationConnection(id="conn-github", workspace_id="workspace-1", project_id="project-1", created_by="user-1", provider="github", external_account_id="github-account", auth_type="personal_access_token", credential_ciphertext="credential-must-not-leak", status="connected"),
                    IntegrationConnection(id="conn-prometheus", workspace_id="workspace-1", project_id="project-1", created_by="user-1", provider="prometheus", external_account_id="prometheus-account", auth_type="bearer_token", credential_ciphertext="credential-must-not-leak", status="connected"),
                ]
                db.add_all(connections)
                db.add_all([
                    IntegrationSyncRun(id="run-jira-old", connection_id="conn-jira", status="completed", records_saved=20, started_at=datetime(2026, 9, 29, 9, 0, tzinfo=timezone.utc)),
                    IntegrationSyncRun(id="run-jira-new", connection_id="conn-jira", status="failed", records_saved=0, started_at=datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)),
                    IntegrationSyncRun(id="run-github", connection_id="conn-github", status="completed", records_saved=12, started_at=datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)),
                ])
                db.flush()

                integrations = _metric_value(db, SimpleNamespace(id="project-1"), "Integrations", [], [])
                health = _metric_value(db, SimpleNamespace(id="project-1"), "Integration Health", [], [])

                self.assertEqual("3", integrations["metric"]["value"])
                self.assertIn({"label": "Jira Cloud", "value": "Failed"}, integrations["details"])
                self.assertIn({"label": "GitHub", "value": "Completed · 12 saved"}, integrations["details"])
                self.assertIn({"label": "Prometheus", "value": "Never synced"}, integrations["details"])
                self.assertEqual("1/3", health["metric"]["value"])
                self.assertNotIn("credential-must-not-leak", str(integrations))
                self.assertNotIn("credential-must-not-leak", str(health))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_unsupported_metric_stays_na_even_when_reports_exist(self) -> None:
        project = SimpleNamespace(id="project-1")
        artifacts = [SimpleNamespace(kind="security_scan", artifact_format="sarif", summary_json={"findings_total": 3})]
        result = _metric_value(None, project, "Compliance Posture", [], artifacts)
        self.assertEqual("N/A", result["metric"]["value"])

    def test_regulatory_compliance_reports_mapped_evidence_presence_not_compliance(self) -> None:
        observed_at = datetime(2026, 10, 2, 8, 30, tzinfo=timezone.utc)
        project = SimpleNamespace(
            id="project-1",
            configuration={
                "compliance": ["SOC 2"],
                "complianceControlMappings": [{
                    "framework": "SOC 2",
                    "controlId": "CC7.1",
                    "title": "Vulnerability monitoring",
                    "evidenceSource": "github_code_scanning",
                }],
            },
        )
        source_row = SimpleNamespace(
            object_type="github_code_scanning_alert_sync",
            external_id="org/repo",
            resource_id="github-repo-resource",
            source_updated_at=observed_at,
            payload={
                "source": "github_code_scanning",
                "status": "completed",
                "alert_inventory_complete": True,
                "alerts_seen": 0,
            },
        )

        result = _metric_value(None, project, "Regulatory Compliance", [source_row])
        business_result = _metric_value(None, project, "Business Compliance", [source_row])
        metrics_result = _metric_value(None, project, "Compliance Metrics", [source_row])
        package_result = _metric_value(None, project, "Compliance Package", [source_row])

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual(result["metric"], business_result["metric"])
        self.assertEqual(result["details"], business_result["details"])
        self.assertIn("not a compliance determination", business_result["description"].casefold())
        self.assertIn("not business compliance or policy adherence", business_result["provenance"]["formula"].casefold())
        self.assertIn("does not measure audit outcomes", business_result["provenance"]["formula"].casefold())
        self.assertNotIn("compliant", business_result["metric"]["label"].casefold())
        self.assertEqual(result["metric"], metrics_result["metric"])
        self.assertEqual(result["details"], metrics_result["details"])
        self.assertEqual(result["provenance"]["source"], metrics_result["provenance"]["source"])
        self.assertIn("not a compliance determination", metrics_result["description"].casefold())
        self.assertNotIn("audit success", metrics_result["description"].casefold())
        self.assertIn("does not measure audit success or violations", metrics_result["provenance"]["formula"].casefold())
        self.assertNotIn("violation incidents", str(metrics_result).casefold())
        self.assertEqual(result["metric"], package_result["metric"])
        self.assertEqual(result["details"], package_result["details"])
        self.assertEqual("mapped controls with evidence", result["metric"]["label"])
        self.assertIn("not a compliance determination", result["description"].casefold())
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertEqual("1", details["Mapped controls"])
        self.assertEqual("1", details["Controls with evidence"])
        self.assertIn("evidence present", details["SOC 2 · CC7.1 · Vulnerability monitoring"].casefold())

    def test_pci_dss_compliance_card_is_limited_to_mapped_pci_dss_evidence(self) -> None:
        observed_at = datetime(2026, 10, 2, 8, 30, tzinfo=timezone.utc)
        project = SimpleNamespace(
            id="project-pci",
            configuration={
                "compliance": ["PCI-DSS", "SOC 2"],
                "complianceControlMappings": [
                    {"framework": "PCI-DSS", "controlId": "6.2", "title": "Secure development", "evidenceSource": "github_code_scanning"},
                    {"framework": "PCI-DSS", "controlId": "10.4", "title": "Monitoring", "evidenceSource": "github_branch_protection"},
                    {"framework": "SOC 2", "controlId": "CC7.1", "title": "Vulnerability monitoring", "evidenceSource": "github_code_scanning"},
                ],
            },
        )
        complete_code_inventory = SimpleNamespace(
            object_type="github_code_scanning_alert_sync",
            external_id="org/repo",
            resource_id="github-resource",
            source_updated_at=observed_at,
            payload={
                "source": "github_code_scanning",
                "status": "completed",
                "alert_inventory_complete": True,
                "alerts_seen": 0,
            },
        )

        result = _metric_value(None, project, "PCI-DSS Compliance", [complete_code_inventory])

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("mapped PCI-DSS controls with evidence", result["metric"]["label"])
        self.assertIn("evidence presence only", result["description"].casefold())
        self.assertIn("does not assess control effectiveness", result["description"].casefold())
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertEqual("PCI-DSS", details["Configured frameworks"])
        self.assertEqual("2", details["Mapped controls"])
        self.assertEqual("1", details["Controls with evidence"])
        self.assertIn("evidence present", details["PCI-DSS · 6.2 · Secure development"].casefold())
        self.assertIn("No valid GitHub branch inventory evidence", details["PCI-DSS · 10.4 · Monitoring"])
        self.assertNotIn("SOC 2", str(result["details"]))

        no_pci_mappings = _metric_value(
            None,
            SimpleNamespace(
                id="project-no-pci",
                configuration={
                    "compliance": ["SOC 2"],
                    "complianceControlMappings": [{
                        "framework": "SOC 2", "controlId": "CC7.1", "title": "Vulnerability monitoring",
                        "evidenceSource": "github_code_scanning",
                    }],
                },
            ),
            "PCI-DSS Compliance",
            [complete_code_inventory],
        )
        self.assertEqual("N/A", no_pci_mappings["metric"]["value"])
        self.assertIn("PCI-DSS control-to-evidence mappings", no_pci_mappings["provenance"]["reason"])

    def test_regulatory_compliance_does_not_count_incomplete_provider_inventory(self) -> None:
        project = SimpleNamespace(
            id="project-1",
            configuration={
                "compliance": ["SOC 2"],
                "complianceControlMappings": [{
                    "framework": "SOC 2",
                    "controlId": "CC7.1",
                    "title": "Vulnerability monitoring",
                    "evidenceSource": "github_code_scanning",
                }],
            },
        )
        incomplete = SimpleNamespace(
            object_type="github_code_scanning_alert_sync",
            external_id="org/repo",
            resource_id="github-repo-resource",
            source_updated_at=datetime(2026, 10, 2, 8, 30, tzinfo=timezone.utc),
            payload={
                "source": "github_code_scanning",
                "status": "partial",
                "alert_inventory_complete": False,
            },
        )

        result = _metric_value(None, project, "Compliance Posture", [incomplete])

        self.assertEqual("0", result["metric"]["value"])
        self.assertIn("0 / 1", result["status_line"])

    def test_regulatory_compliance_supports_each_onboarded_evidence_source(self) -> None:
        observed_at = datetime(2026, 10, 2, 8, 30, tzinfo=timezone.utc)
        source_keys = [
            "github_code_scanning",
            "github_dependabot",
            "github_branch_protection",
            "github_release_attestation",
            "sbom",
            "sarif_report",
        ]
        project = SimpleNamespace(
            id="project-1",
            configuration={
                "compliance": ["SOC 2"],
                "complianceControlMappings": [
                    {
                        "framework": "SOC 2",
                        "controlId": f"C{index + 1}",
                        "title": f"Control {index + 1}",
                        "evidenceSource": source_key,
                    }
                    for index, source_key in enumerate(source_keys)
                ],
            },
        )
        rows = [
            SimpleNamespace(
                object_type="github_code_scanning_alert_sync", external_id="org/code", resource_id="code",
                source_updated_at=observed_at,
                payload={"source": "github_code_scanning", "status": "completed", "alert_inventory_complete": True},
            ),
            SimpleNamespace(
                object_type="github_dependabot_alert_sync", external_id="org/deps", resource_id="deps",
                source_updated_at=observed_at,
                payload={"source": "github_dependabot", "status": "completed", "alert_inventory_complete": True},
            ),
            SimpleNamespace(
                object_type="repository_branch_sync", external_id="org/branches", resource_id="branches",
                source_updated_at=observed_at,
                payload={"source": "github", "status": "completed", "branch_inventory_complete": True, "branch_ids": ["main"], "branches_seen": 1},
            ),
            SimpleNamespace(
                object_type="github_release_attestation_sync", external_id="org/releases", resource_id="releases",
                source_updated_at=observed_at,
                payload={"source": "github_attestation", "status": "completed", "verification_inventory_complete": True, "verified_release_ids": ["release-1"]},
            ),
            SimpleNamespace(
                object_type="github_dependency_graph", external_id="org/sbom", resource_id="sbom",
                source_updated_at=observed_at,
                payload={"source": "github", "status": "completed", "component_count": 4},
            ),
        ]
        artifacts = [
            SimpleNamespace(
                kind="security_scan", artifact_format="sarif", created_at=observed_at,
                summary_json={"findings_total": 0},
            ),
        ]

        result = _metric_value(None, project, "Regulatory Compliance", rows, artifacts)

        self.assertEqual("6", result["metric"]["value"])
        self.assertIn("6 / 6", result["status_line"])

    def test_selected_prometheus_slo_series_populate_only_when_semantic_and_timestamped(self) -> None:
        project = SimpleNamespace(id="project-1")
        sampled_at = datetime(2026, 9, 30, 8, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(object_type="monitoring_metric", external_id="slo:burn:prod", title="slo burn", source_created_at=sampled_at, payload={"source": "prometheus", "metric_name": "slo_error_budget_burn_rate", "value": "2.5"}),
            SimpleNamespace(object_type="monitoring_metric", external_id="probe_success:prod", title="probe success", source_created_at=sampled_at, payload={"source": "prometheus", "metric_name": "probe_success", "value": "1"}),
            SimpleNamespace(object_type="monitoring_metric", external_id="http_requests:prod", title="requests", source_created_at=sampled_at, payload={"source": "prometheus", "metric_name": "http_requests_total", "value": "100"}),
            SimpleNamespace(object_type="monitoring_metric", external_id="slo:stale", title="stale burn", source_created_at=None, payload={"source": "prometheus", "metric_name": "slo_burn_rate", "value": "9"}),
        ]

        result = _metric_value(None, project, "SLO Burn & Synthetic", rows)
        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("selected_prometheus_slo_and_synthetic_series", result["provenance"]["source"])
        self.assertIn({"label": "SLO burn-rate sample · slo_error_budget_burn_rate", "value": "2.5"}, result["details"])
        self.assertIn({"label": "Synthetic probe sample · probe_success", "value": "1"}, result["details"])

        unavailable = _metric_value(None, project, "SLO Burn & Synthetic", [rows[2]])
        self.assertEqual("N/A", unavailable["metric"]["value"])

    def test_prometheus_cards_require_complete_marker_from_latest_successful_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="prom-current-user", subject="prom-current-user", display_name="Monitoring User", role="Admin")
            workspace = Workspace(id="prom-current-workspace", name="Prometheus Workspace", slug="prometheus-workspace")
            project = Project(id="prom-current-project", workspace_id=workspace.id, name="Prometheus Project", slug="prometheus-project")
            connection = IntegrationConnection(
                id="prom-current-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="prometheus", external_account_id="prom-account",
                auth_type="bearer_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="prom-current-resource", connection_id=connection.id, resource_type="prometheus_metric",
                external_id="service_availability_ratio", name="Availability", selected=True, metadata_json={},
            )
            sync_run = IntegrationSyncRun(
                id="prom-current-sync", connection_id=connection.id, status="completed",
                started_at=now - timedelta(minutes=1), completed_at=now,
            )
            sample_id = "service_availability_ratio:" + "a" * 64
            marker = SourceRecord(
                id="prom-current-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="prometheus_metric_sync",
                external_id=resource.id, title=resource.external_id, ingested_at=now,
                payload={
                    "source": "prometheus", "status": "completed", "metric_name": resource.external_id,
                    "sample_ids": [sample_id], "samples_seen": 1, "inventory_complete": True,
                },
            )
            sample = SourceRecord(
                id="prom-current-sample", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="monitoring_metric",
                external_id=sample_id, title=resource.external_id, source_created_at=now,
                ingested_at=now, payload={"source": "prometheus", "metric_name": resource.external_id, "value": "0.998"},
            )
            db.add_all([user, workspace, project, connection, resource, sync_run, marker, sample])
            db.flush()

            current, reason, resource_count = _current_prometheus_metric_records(
                db, project, [], metric_kind="availability",
            )
            self.assertIsNone(reason)
            self.assertEqual(1, resource_count)
            self.assertEqual([sample.id], [row.id for row in current])
            workspace_reliability = _workspace_metric_value(db, workspace, "System Reliability")
            self.assertEqual("99.8%", workspace_reliability["metric"]["value"])
            self.assertEqual("lowest reported availability", workspace_reliability["metric"]["label"])

            resource.metadata_json = {"_engos_prometheus_service_label": "service"}
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(db, project, [], metric_kind="availability")
            self.assertEqual([], current)
            self.assertIn("complete inventory", reason)
            marker.payload = {**marker.payload, "service_label_key": "service"}
            sample.payload = {**sample.payload, "service_label_key": "service", "service_identity": "checkout-api"}
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(db, project, [], metric_kind="availability")
            self.assertIsNone(reason)
            self.assertEqual([sample.id], [row.id for row in current])

            from app.prometheus_semantics import prometheus_query_mapping_fingerprint

            query_mapping = {"label_key": "query_name", "identity": "readCustomer"}
            resource.external_id = "api_request_latency_p95_ms"
            resource.metadata_json = {
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_query_mapping": query_mapping,
            }
            query_fingerprint = prometheus_query_mapping_fingerprint(resource.external_id, resource.metadata_json)
            marker.payload = {
                **marker.payload,
                "metric_name": resource.external_id,
                "query_mapping_fingerprint": query_fingerprint,
            }
            sample.payload = {
                **sample.payload,
                "metric_name": resource.external_id,
                "query_identity_matches": True,
                "query_mapping_fingerprint": query_fingerprint,
            }
            db.flush()
            current, reason, query_resource_count = _current_prometheus_metric_records(
                db, project, [], metric_kind="query_performance",
            )
            self.assertIsNone(reason)
            self.assertEqual(1, query_resource_count)
            self.assertEqual([sample.id], [row.id for row in current])

            marker.payload = {**marker.payload, "query_mapping_fingerprint": "stale-query-mapping"}
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(
                db, project, [], metric_kind="query_performance",
            )
            self.assertEqual([], current)
            self.assertIn("complete inventory", reason)

            marker.payload = {**marker.payload, "query_mapping_fingerprint": query_fingerprint}
            sample.payload = {**sample.payload, "query_identity_matches": False}
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(
                db, project, [], metric_kind="query_performance",
            )
            self.assertEqual([], current)
            self.assertIn("partial Query Performance is withheld", reason)

            from app.prometheus_semantics import prometheus_utilization_mapping_fingerprint

            resource.external_id = "container_cpu_utilization_ratio"
            resource.metadata_json = {
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_utilization_target_percent": 85.0,
            }
            utilization_fingerprint = prometheus_utilization_mapping_fingerprint(
                resource.external_id, resource.metadata_json,
            )
            marker.payload = {
                "source": "prometheus", "status": "completed", "metric_name": resource.external_id,
                "service_label_key": "service",
                "utilization_mapping_fingerprint": utilization_fingerprint,
                "sample_ids": [sample_id], "samples_seen": 1, "inventory_complete": True,
            }
            sample.payload = {
                "source": "prometheus", "metric_name": resource.external_id, "value": "0.92",
                "service_label_key": "service", "service_identity": "checkout-api",
                "utilization_mapping_fingerprint": utilization_fingerprint,
            }
            db.flush()
            current, reason, utilization_resource_count = _current_prometheus_metric_records(
                db, project, [], metric_kind="utilization",
            )
            self.assertIsNone(reason)
            self.assertEqual(1, utilization_resource_count)
            self.assertEqual([sample.id], [row.id for row in current])

            marker.payload = {**marker.payload, "utilization_mapping_fingerprint": "stale-utilization-map"}
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(
                db, project, [], metric_kind="utilization",
            )
            self.assertEqual([], current)
            self.assertIn("complete inventory", reason)

            resource.external_id = "service_availability_ratio"
            resource.metadata_json = {"_engos_prometheus_service_label": "service"}
            marker.payload = {
                "source": "prometheus", "status": "completed", "metric_name": resource.external_id,
                "service_label_key": "service", "sample_ids": [sample_id], "samples_seen": 1,
                "inventory_complete": True,
            }
            sample.payload = {
                "source": "prometheus", "metric_name": resource.external_id, "value": "0.998",
                "service_label_key": "service", "service_identity": "checkout-api",
            }
            db.flush()

            marker.payload = {**marker.payload, "inventory_complete": False}
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(db, project, [], metric_kind="availability")
            self.assertEqual([], current)
            self.assertIn("complete inventory", reason)

            marker.payload = {**marker.payload, "inventory_complete": True}
            marker.ingested_at = now - timedelta(minutes=2)
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(db, project, [], metric_kind="availability")
            self.assertEqual([], current)
            self.assertIn("latest successful sync", reason)

            marker.ingested_at = now
            db.add(IntegrationSyncRun(
                id="prom-current-failed-sync", connection_id=connection.id, status="failed",
                started_at=now + timedelta(seconds=1), completed_at=now + timedelta(seconds=2),
            ))
            db.flush()
            current, reason, _ = _current_prometheus_metric_records(db, project, [], metric_kind="availability")
            self.assertEqual([], current)
            self.assertIn("did not complete", reason)
        engine.dispose()

    def test_agent_fleet_uses_only_complete_fresh_prometheus_up_agent_job(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="agent-fleet-user", subject="agent-fleet-user", display_name="Agent Fleet User", role="Admin")
            workspace = Workspace(id="agent-fleet-workspace", name="Agent Fleet Workspace", slug="agent-fleet-workspace")
            project = Project(id="agent-fleet-project", workspace_id=workspace.id, name="Agent Fleet Project", slug="agent-fleet-project")
            mapping = {"label_key": "job", "identity": "engos-agents"}
            metadata = {
                "_engos_prometheus_service_label": "agent_id",
                "_engos_prometheus_query_mapping": mapping,
            }
            connection = IntegrationConnection(
                id="agent-fleet-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="prometheus", external_account_id="prom-agent-account",
                auth_type="bearer_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="agent-fleet-resource", connection_id=connection.id, resource_type="prometheus_metric",
                external_id="up", name="Agent scrape health", selected=True, metadata_json=metadata,
            )
            sync_run = IntegrationSyncRun(
                id="agent-fleet-sync", connection_id=connection.id, status="completed",
                started_at=now - timedelta(seconds=20), completed_at=now,
            )
            mapping_fingerprint = prometheus_query_mapping_fingerprint("up", metadata)
            sample_ids = ["up:agent-series-1", "up:agent-series-2"]
            marker = SourceRecord(
                id="agent-fleet-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="prometheus_metric_sync",
                external_id=resource.id, title="up", ingested_at=now,
                payload={
                    "source": "prometheus", "status": "completed", "metric_name": "up",
                    "service_label_key": "agent_id", "query_mapping_fingerprint": mapping_fingerprint,
                    "sample_ids": sample_ids, "samples_seen": len(sample_ids), "inventory_complete": True,
                },
            )
            samples = [
                SourceRecord(
                    id=f"agent-fleet-sample-{index}", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="monitoring_metric",
                    external_id=sample_id, title="up", source_created_at=now - timedelta(seconds=20), ingested_at=now,
                    payload={
                        "source": "prometheus", "metric_name": "up", "service_label_key": "agent_id",
                        "service_identity": f"private-agent-{index}", "query_identity_matches": True,
                        "query_mapping_fingerprint": mapping_fingerprint, "value": value,
                    },
                )
                for index, (sample_id, value) in enumerate(zip(sample_ids, ("1", "0")), start=1)
            ]
            db.add_all([user, workspace, project, connection, resource, sync_run, marker, *samples])
            db.flush()

            result = _metric_value(db, project, "Agent Fleet", [])
            self.assertEqual({"value": "1/2", "label": "healthy / monitored targets"}, result["metric"])
            self.assertEqual("selected_prometheus_agent_target_health", result["provenance"]["source"])
            self.assertIn({"label": "Unhealthy targets", "value": "1"}, result["details"])
            self.assertNotIn("private-agent-", str(result))
            self.assertNotIn("engos-agents", str(result))
            workspace_result = _workspace_metric_value(db, workspace, "Agent Fleet")
            self.assertEqual(result["metric"], workspace_result["metric"])
            self.assertEqual(workspace.id, workspace_result["provenance"]["workspace_id"])
            self.assertNotIn("project_id", workspace_result["provenance"])

            samples[0].source_created_at = now - timedelta(minutes=6)
            db.flush()
            stale = _metric_value(db, project, "Agent Fleet", [])
            self.assertEqual("N/A", stale["metric"]["value"])
            self.assertIn("no older than five minutes", stale["description"])

            samples[0].source_created_at = now - timedelta(seconds=20)
            samples[1].payload = {**samples[1].payload, "value": "0.5"}
            db.flush()
            invalid_health = _metric_value(db, project, "Agent Fleet", [])
            self.assertEqual("N/A", invalid_health["metric"]["value"])
            self.assertIn("binary up value 0 or 1", invalid_health["description"])

            samples[1].payload = {**samples[1].payload, "value": "0"}
            resource.metadata_json = {"_engos_prometheus_service_label": "agent_id"}
            db.flush()
            missing_filter = _metric_value(db, project, "Agent Fleet", [])
            self.assertEqual("N/A", missing_filter["metric"]["value"])
            self.assertIn("exact job/query label", missing_filter["description"])
        engine.dispose()

    def test_prometheus_quality_cards_require_explicit_units_and_semantics(self) -> None:
        project = SimpleNamespace(id="prometheus-quality-project", workspace_id="prometheus-quality-workspace")
        sampled_at = datetime(2026, 10, 2, 8, 0, tzinfo=timezone.utc)

        def sample(external_id: str, metric_name: str, value: str, **payload_fields: object) -> SimpleNamespace:
            return SimpleNamespace(
                object_type="monitoring_metric", external_id=external_id, resource_id="prometheus-resource",
                source_created_at=sampled_at,
                payload={"source": "prometheus", "metric_name": metric_name, "value": value, **payload_fields},
            )

        error_rows = [
            sample("error:one", "http_request_error_ratio", "0.025"),
            sample("error:two", "api_error_ratio", "0.04"),
            sample("error:ambiguous", "http_error_rate", "99"),
        ]
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=(error_rows, None, 1)):
            errors = _metric_value(Mock(), project, "Error Rates", [])
        self.assertEqual("4.0%", errors["metric"]["value"])
        self.assertEqual("highest reported error ratio", errors["metric"]["label"])
        self.assertEqual("selected_prometheus_error_ratio_series", errors["provenance"]["source"])
        self.assertNotIn("http_error_rate", str(errors["details"]))

        uptime_rows = [
            sample("uptime:one", "service_availability_ratio", "0.999"),
            sample("uptime:two", "service_availability_ratio", "0.992"),
        ]
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=(uptime_rows, None, 1)), \
             patch("app.project_card_metrics._incident_restore_time_metric", return_value=("N/A", "No configured incident lifecycle evidence.")), \
             patch("app.project_card_metrics._prometheus_reliability_history_metrics", return_value={
                 "mean_time_between_failures": "N/A", "recovery_time": "N/A",
                 "status": "Configure Prometheus reliability history.", "available": False,
                 "service_count": 0, "outage_interval_count": 0, "completed_recovery_count": 0,
                 "left_censored_count": 0, "right_censored_count": 0,
                 "method": {"window_days": 7},
             }):
            uptime = _metric_value(Mock(), project, "Uptime", [])
            reliability = _metric_value(Mock(), project, "Reliability", [])
            system_reliability = _metric_value(Mock(), project, "System Reliability", [])
        self.assertEqual("99.2%", uptime["metric"]["value"])
        self.assertEqual("lowest reported availability", uptime["metric"]["label"])
        for alias in (reliability, system_reliability):
            self.assertEqual(uptime["metric"], alias["metric"])
            self.assertEqual(uptime["provenance"]["source"], alias["provenance"]["source"])
        self.assertEqual(
            [{"label": "MTTR", "value": "N/A"}, {"label": "Error Rate", "value": "N/A"}],
            reliability["details"],
        )
        self.assertEqual(
            [{"label": "Mean Time Between Failures", "value": "N/A"}, {"label": "Recovery Time", "value": "N/A"}],
            system_reliability["details"],
        )
        self.assertIn("outage threshold", system_reliability["provenance"]["formula"])

        latency_rows = [
            sample("latency:one", "http_request_duration_seconds", "0.25", quantile=0.95),
            sample("latency:two", "api_request_latency_p95_ms", "350"),
            sample("latency:wrong-quantile", "api_request_latency_p95_ms", "900", quantile=0.5),
        ]
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=(latency_rows, None, 1)):
            performance = _metric_value(Mock(), project, "Performance", [])
            performance_metrics = _metric_value(Mock(), project, "Performance Metrics", [])
        self.assertEqual("350 ms", performance["metric"]["value"])
        self.assertEqual("worst selected p95 latency", performance["metric"]["label"])
        self.assertEqual(performance["metric"], performance_metrics["metric"])
        self.assertEqual("selected_prometheus_p95_latency_series", performance_metrics["provenance"]["source"])
        self.assertIn("p95", performance_metrics["provenance"]["formula"])

        query_sample_time = datetime.now(timezone.utc)
        query_rows = [
            SimpleNamespace(
                object_type="monitoring_metric", external_id="query:matched", resource_id="query-resource",
                source_created_at=query_sample_time,
                payload={
                    "source": "prometheus", "metric_name": "api_request_latency_p95_ms", "value": "42",
                    "quantile": None, "query_identity_matches": True, "query_mapping_fingerprint": "current-query-map",
                },
            ),
            SimpleNamespace(
                object_type="monitoring_metric", external_id="query:other", resource_id="query-resource",
                source_created_at=query_sample_time,
                payload={
                    "source": "prometheus", "metric_name": "api_request_latency_p95_ms", "value": "999",
                    "quantile": None, "query_identity_matches": False, "query_mapping_fingerprint": "current-query-map",
                },
            ),
        ]
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=(query_rows, None, 1)):
            query_performance = _metric_value(Mock(), project, "Query Performance", [])
        self.assertEqual("42 ms", query_performance["metric"]["value"])
        self.assertEqual("selected query p95 latency", query_performance["metric"]["label"])
        self.assertEqual("selected_prometheus_query_p95_latency_series", query_performance["provenance"]["source"])
        self.assertNotIn("query:other", str(query_performance["details"]))

        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=([], None, 1)):
            unmapped_query = _metric_value(Mock(), project, "Query Performance", [])
        self.assertEqual("N/A", unmapped_query["metric"]["value"])
        self.assertIn("exact query label", unmapped_query["description"])

        utilization_time = datetime.now(timezone.utc)
        utilization_rows = [
            SimpleNamespace(
                object_type="monitoring_metric", external_id="util:checkout", resource_id="util-resource",
                source_created_at=utilization_time,
                payload={
                    "source": "prometheus", "metric_name": "container_cpu_utilization_ratio",
                    "value": "0.92", "service_identity": "checkout-api",
                    "utilization_mapping_fingerprint": "current-utilization-map",
                },
            ),
            SimpleNamespace(
                object_type="monitoring_metric", external_id="util:catalog", resource_id="util-resource",
                source_created_at=utilization_time,
                payload={
                    "source": "prometheus", "metric_name": "container_cpu_utilization_ratio",
                    "value": "0.64", "service_identity": "catalog-api",
                    "utilization_mapping_fingerprint": "current-utilization-map",
                },
            ),
        ]
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=(utilization_rows, None, 1)), \
             patch(
                 "app.project_card_metrics._configured_prometheus_utilization_targets",
                 return_value=({"util-resource": 85.0}, None),
                 create=True,
             ):
            utilization = _metric_value(Mock(), project, "Service Utilization", [])
        self.assertEqual("92.0%", utilization["metric"]["value"], utilization)
        self.assertEqual("highest reported service utilization", utilization["metric"]["label"])
        self.assertIn({"label": "Services above target", "value": "1"}, utilization["details"])
        self.assertEqual("selected_prometheus_service_utilization_series", utilization["provenance"]["source"])

        stale_utilization_rows = [SimpleNamespace(
            object_type="monitoring_metric", external_id="util:stale", resource_id="util-resource",
            source_created_at=utilization_time - timedelta(minutes=16),
            payload={
                "source": "prometheus", "metric_name": "container_cpu_utilization_ratio",
                "value": "0.92", "service_identity": "checkout-api",
                "utilization_mapping_fingerprint": "current-utilization-map",
            },
        )]
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=(stale_utilization_rows, None, 1)), \
             patch(
                 "app.project_card_metrics._configured_prometheus_utilization_targets",
                 return_value=({"util-resource": 85.0}, None),
                 create=True,
             ):
            stale_utilization = _metric_value(Mock(), project, "Service Utilization", [])
        self.assertEqual("N/A", stale_utilization["metric"]["value"])
        self.assertIn("15-minute freshness limit", stale_utilization["description"])

        alert_rows = [
            sample("alert:firing", "ALERTS", "1", alert_state="firing"),
            sample("alert:pending", "ALERTS", "1", alert_state="pending"),
        ]
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=(alert_rows, None, 1)):
            alerts = _metric_value(Mock(), project, "Active Alerts", [])
        self.assertEqual("2", alerts["metric"]["value"])
        self.assertEqual("pending + firing alerts", alerts["metric"]["label"])
        self.assertTrue({"Firing series", "Pending series"}.issubset({item["label"] for item in alerts["details"]}))

        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=([], None, 1)):
            measured_zero = _metric_value(Mock(), project, "Active Alerts", [])
        self.assertEqual("0", measured_zero["metric"]["value"])
        with patch("app.project_card_metrics._current_prometheus_metric_records", return_value=([], "No selected Prometheus ALERTS metric is available.", 0)):
            unavailable = _metric_value(Mock(), project, "Active Alerts", [])
        self.assertEqual("N/A", unavailable["metric"]["value"])

    def test_performance_sla_uses_current_p95_against_explicit_objective_not_a_percentage(self) -> None:
        project = SimpleNamespace(id="prometheus-sla-project", workspace_id="prometheus-sla-workspace")
        sampled_at = datetime.now(timezone.utc)
        rows = [
            SimpleNamespace(
                object_type="monitoring_metric", external_id="latency:slow", resource_id="p95-resource",
                source_created_at=sampled_at,
                payload={
                    "source": "prometheus", "metric_name": "api_request_latency_p95_ms",
                    "value": "350", "service_label_key": "service", "service_identity": "checkout-api",
                },
            ),
            SimpleNamespace(
                object_type="monitoring_metric", external_id="latency:other-quantile", resource_id="p95-resource",
                source_created_at=sampled_at,
                payload={
                    "source": "prometheus", "metric_name": "api_request_latency_p95_ms",
                    "value": "20", "quantile": 0.5, "service_label_key": "service", "service_identity": "checkout-api",
                },
            ),
        ]
        def selected_rows_with_no_throughput(p95_result):
            def select_rows(_db, _project, _source_rows, workspace_scope_id=None, metric_kind="slo"):
                if metric_kind == "throughput":
                    return [], "No explicitly rate-named Prometheus throughput source is mapped.", 0
                return p95_result
            return select_rows

        with patch("app.project_card_metrics._current_prometheus_metric_records", side_effect=selected_rows_with_no_throughput((rows, None, 1))), \
             patch("app.project_card_metrics._configured_prometheus_p95_objectives", return_value=({"p95-resource": 300.0}, None)):
            result = _metric_value(Mock(), project, "Performance SLA", [])

        self.assertEqual("Outside objective", result["metric"]["value"])
        self.assertEqual("current p95 objective status", result["metric"]["label"])
        self.assertIn({"label": "Response Time", "value": "350 ms"}, result["details"])
        self.assertIn({"label": "api_request_latency_p95_ms · p95 objective", "value": "≤ 300 ms"}, result["details"])
        self.assertIn("N/A · No explicitly rate-named Prometheus throughput source is mapped", next(
            item["value"] for item in result["details"] if item["label"] == "Throughput"
        ))
        self.assertEqual("selected_prometheus_p95_series_vs_explicit_objectives", result["provenance"]["source"])
        self.assertFalse(result["provenance"]["performance_sla_snapshot"]["historical_sla_attainment_calculated"])
        self.assertIn("not historical SLA attainment", result["status_line"])

        stale_rows = [SimpleNamespace(
            object_type="monitoring_metric", external_id="latency:stale", resource_id="p95-resource",
            source_created_at=sampled_at - timedelta(minutes=16),
            payload={
                "source": "prometheus", "metric_name": "api_request_latency_p95_ms",
                "value": "350", "service_label_key": "service", "service_identity": "checkout-api",
            },
        )]
        with patch("app.project_card_metrics._current_prometheus_metric_records", side_effect=selected_rows_with_no_throughput((stale_rows, None, 1))), \
             patch("app.project_card_metrics._configured_prometheus_p95_objectives", return_value=({"p95-resource": 300.0}, None)):
            stale = _metric_value(Mock(), project, "Performance SLA", [])
        self.assertEqual("N/A", stale["metric"]["value"])
        self.assertIn("15-minute freshness limit", stale["description"])

        with patch("app.project_card_metrics._current_prometheus_metric_records", side_effect=selected_rows_with_no_throughput(([], "Configure a p95 objective.", 0))):
            unavailable = _metric_value(Mock(), project, "Performance SLA", [])
        self.assertEqual("N/A", unavailable["metric"]["value"])
        self.assertIn("Throughput", {detail["label"] for detail in unavailable["details"]})

    def test_performance_sla_reports_current_explicit_rate_without_changing_p95_status(self) -> None:
        project = SimpleNamespace(id="prometheus-rate-project", workspace_id="prometheus-rate-workspace")
        sampled_at = datetime.now(timezone.utc)
        p95_rows = [SimpleNamespace(
            object_type="monitoring_metric", external_id="p95:slow", resource_id="p95-resource",
            source_created_at=sampled_at,
            payload={
                "source": "prometheus", "metric_name": "api_request_latency_p95_ms",
                "value": "250", "quantile": 0.95,
                "service_label_key": "service", "service_identity": "checkout-api",
            },
        )]
        throughput_rows = [SimpleNamespace(
            object_type="monitoring_metric", external_id="rate:checkout", resource_id="rate-resource",
            source_created_at=sampled_at,
            payload={
                "source": "prometheus", "metric_name": "api_requests_per_second",
                "value": "12.5", "service_label_key": "service", "service_identity": "checkout-api",
                "throughput_unit": "requests_per_second",
            },
        )]

        def current_rows(_db, _project, _source_rows, workspace_scope_id=None, metric_kind="slo"):
            return (throughput_rows, None, 1) if metric_kind == "throughput" else (p95_rows, None, 1)

        with patch("app.project_card_metrics._current_prometheus_metric_records", side_effect=current_rows), \
             patch("app.project_card_metrics._configured_prometheus_p95_objectives", return_value=({"p95-resource": 300.0}, None)):
            result = _metric_value(Mock(), project, "Performance SLA", [])

        self.assertEqual("Within objective", result["metric"]["value"])
        self.assertEqual(
            "12.5 requests/s · peak selected series",
            next(item["value"] for item in result["details"] if item["label"] == "Throughput"),
        )
        self.assertEqual("api_requests_per_second · checkout-api", next(
            item["value"] for item in result["details"] if item["label"] == "Peak throughput source"
        ))
        self.assertEqual(
            "maximum_individual_current_rate_series_not_summed",
            result["provenance"]["performance_sla_snapshot"]["throughput"]["aggregation"],
        )

        stale_throughput_rows = [SimpleNamespace(
            **{**throughput_rows[0].__dict__, "source_created_at": sampled_at - timedelta(minutes=16)},
        )]

        def current_rows_with_stale_rate(_db, _project, _source_rows, workspace_scope_id=None, metric_kind="slo"):
            return (stale_throughput_rows, None, 1) if metric_kind == "throughput" else (p95_rows, None, 1)

        with patch("app.project_card_metrics._current_prometheus_metric_records", side_effect=current_rows_with_stale_rate), \
             patch("app.project_card_metrics._configured_prometheus_p95_objectives", return_value=({"p95-resource": 300.0}, None)):
            stale = _metric_value(Mock(), project, "Performance SLA", [])
        self.assertEqual("Within objective", stale["metric"]["value"])
        self.assertIn("15-minute freshness limit", next(
            item["value"] for item in stale["details"] if item["label"] == "Throughput"
        ))

        def current_rows_with_partial_rate_scope(_db, _project, _source_rows, workspace_scope_id=None, metric_kind="slo"):
            return (throughput_rows, None, 2) if metric_kind == "throughput" else (p95_rows, None, 1)

        with patch("app.project_card_metrics._current_prometheus_metric_records", side_effect=current_rows_with_partial_rate_scope), \
             patch("app.project_card_metrics._configured_prometheus_p95_objectives", return_value=({"p95-resource": 300.0}, None)):
            partial = _metric_value(Mock(), project, "Performance SLA", [])
        self.assertEqual("Within objective", partial["metric"]["value"])
        self.assertIn("partial throughput is withheld", next(
            item["value"] for item in partial["details"] if item["label"] == "Throughput"
        ))

    def test_performance_sla_reads_scoped_selected_prometheus_records(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="p95-sla-user", subject="p95-sla-user", display_name="SLA User", role="Admin")
            workspace = Workspace(id="p95-sla-workspace", name="SLA Workspace", slug="p95-sla-workspace")
            project = Project(id="p95-sla-project", workspace_id=workspace.id, name="SLA Project", slug="p95-sla-project")
            connection = IntegrationConnection(
                id="p95-sla-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="prometheus", external_account_id="p95-sla-account",
                auth_type="bearer_token", credential_ciphertext="encrypted", status="connected",
            )
            metadata = {
                "_engos_prometheus_service_label": "service",
                "_engos_prometheus_p95_objective_ms": 300.0,
            }
            resource = IntegrationResource(
                id="p95-sla-resource", connection_id=connection.id, resource_type="prometheus_metric",
                external_id="api_request_latency_p95_ms", name="API p95 latency", selected=True,
                metadata_json=metadata,
            )
            throughput_resource = IntegrationResource(
                id="p95-sla-throughput-resource", connection_id=connection.id, resource_type="prometheus_metric",
                external_id="api_requests_per_second", name="API requests per second", selected=True,
                metadata_json={
                    "_engos_prometheus_service_label": "service",
                    "_engos_prometheus_throughput_unit": "requests_per_second",
                },
            )
            sync_run = IntegrationSyncRun(
                id="p95-sla-sync", connection_id=connection.id, status="completed",
                started_at=now - timedelta(minutes=1), completed_at=now,
            )
            sample_id = "api_request_latency_p95_ms:" + "b" * 64
            marker = SourceRecord(
                id="p95-sla-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="prometheus_metric_sync",
                external_id=resource.id, title=resource.external_id, ingested_at=now,
                payload={
                    "source": "prometheus", "status": "completed", "metric_name": resource.external_id,
                    "service_label_key": "service", "sample_ids": [sample_id],
                    "samples_seen": 1, "inventory_complete": True,
                },
            )
            sample = SourceRecord(
                id="p95-sla-sample", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="monitoring_metric",
                external_id=sample_id, title=resource.external_id, source_created_at=now, ingested_at=now,
                payload={
                    "source": "prometheus", "metric_name": resource.external_id, "value": "350",
                    "service_label_key": "service", "service_identity": "checkout-api",
                },
            )
            throughput_sample_id = "api_requests_per_second:" + "c" * 64
            throughput_marker = SourceRecord(
                id="p95-sla-throughput-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=throughput_resource.id, object_type="prometheus_metric_sync",
                external_id=throughput_resource.id, title=throughput_resource.external_id, ingested_at=now,
                payload={
                    "source": "prometheus", "status": "completed", "metric_name": throughput_resource.external_id,
                    "service_label_key": "service", "throughput_unit": "requests_per_second",
                    "sample_ids": [throughput_sample_id], "samples_seen": 1, "inventory_complete": True,
                },
            )
            throughput_sample = SourceRecord(
                id="p95-sla-throughput-sample", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=throughput_resource.id, object_type="monitoring_metric",
                external_id=throughput_sample_id, title=throughput_resource.external_id,
                source_created_at=now, ingested_at=now,
                payload={
                    "source": "prometheus", "metric_name": throughput_resource.external_id, "value": "12.5",
                    "service_label_key": "service", "service_identity": "checkout-api",
                    "throughput_unit": "requests_per_second",
                },
            )
            db.add_all([
                user, workspace, project, connection, resource, throughput_resource, sync_run,
                marker, sample, throughput_marker, throughput_sample,
            ])
            db.flush()

            result = _metric_value(db, project, "Performance SLA", [])

        self.assertEqual("Outside objective", result["metric"]["value"])
        self.assertEqual("350 ms", next(item["value"] for item in result["details"] if item["label"] == "Response Time"))
        self.assertEqual("1", next(item["value"] for item in result["details"] if item["label"] == "Series above objective"))
        self.assertEqual(
            "12.5 requests/s · peak selected series",
            next(item["value"] for item in result["details"] if item["label"] == "Throughput"),
        )
        engine.dispose()

    def test_system_reliability_averages_only_complete_fresh_service_outage_history(self) -> None:
        from app.prometheus_semantics import (
            PROMETHEUS_HISTORY_EXPECTED_SAMPLES,
            PROMETHEUS_HISTORY_STEP_SECONDS,
            PROMETHEUS_HISTORY_WINDOW_SECONDS,
            prometheus_history_mapping_fingerprint,
        )
        from app.work_item_semantics import (
            incident_lifecycle_classification_fingerprint,
            incident_service_field_classification_fingerprint,
            incident_type_classification_fingerprint,
        )

        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now_epoch = int(datetime.now(timezone.utc).timestamp() // PROMETHEUS_HISTORY_STEP_SECONDS * PROMETHEUS_HISTORY_STEP_SECONDS)
        window_end = datetime.fromtimestamp(now_epoch, tz=timezone.utc)
        window_start = window_end - timedelta(seconds=PROMETHEUS_HISTORY_WINDOW_SECONDS)
        metadata = {
            "_engos_prometheus_service_label": "service",
            "_engos_prometheus_outage_threshold": 0.9,
        }
        metric_name = "service_availability_ratio"
        mapping_fingerprint = prometheus_history_mapping_fingerprint(metric_name, metadata)
        series_id = "a" * 64
        external_id = f"{metric_name}:{series_id}"
        service_identity = "checkout-api"
        outage_times = [
            window_start + timedelta(days=2),
            window_start + timedelta(days=3),
        ]
        outages = []
        for index, started_at in enumerate(outage_times):
            recovered_at = started_at + timedelta(seconds=(900 if index == 0 else 1800))
            outages.append({
                "failure_started_at": started_at.isoformat(),
                "failure_first_observed_at": (started_at + timedelta(seconds=450)).isoformat(),
                "recovery_at": recovered_at.isoformat(),
                "recovery_first_observed_at": (recovered_at + timedelta(seconds=450)).isoformat(),
                "recovery_duration_seconds": 900 if index == 0 else 1800,
                "onset_observed": True,
                "recovery_observed": True,
                "left_censored": False,
                "right_censored": False,
            })
        incident_metadata = {
            "_engos_incident_type_aliases": ["Incident"],
            "_engos_incident_lifecycle_state_mapping": {
                "started": ["Investigating"],
                "restored": ["Resolved"],
            },
            "_engos_incident_service_field": "serviceName",
        }
        incident_type_fingerprint = incident_type_classification_fingerprint(incident_metadata)
        incident_lifecycle_fingerprint = incident_lifecycle_classification_fingerprint(incident_metadata)
        incident_service_fingerprint = incident_service_field_classification_fingerprint(incident_metadata)
        history_payload = {
            "source": "prometheus",
            "metric_name": metric_name,
            "series_id": series_id,
            "service_label_key": "service",
            "service_identity": service_identity,
            "mapping_fingerprint": mapping_fingerprint,
            "window_start_at": window_start.isoformat(),
            "window_end_at": window_end.isoformat(),
            "window_seconds": PROMETHEUS_HISTORY_WINDOW_SECONDS,
            "sample_step_seconds": PROMETHEUS_HISTORY_STEP_SECONDS,
            "samples_seen": PROMETHEUS_HISTORY_EXPECTED_SAMPLES,
            "outage_operator": "lt",
            "outage_threshold": 0.9,
            "outages": outages,
        }
        marker_payload = {
            "source": "prometheus",
            "status": "completed",
            "history_complete": True,
            "metric_name": metric_name,
            "service_label_key": "service",
            "mapping_fingerprint": mapping_fingerprint,
            "window_start_at": window_start.isoformat(),
            "window_end_at": window_end.isoformat(),
            "window_seconds": PROMETHEUS_HISTORY_WINDOW_SECONDS,
            "sample_step_seconds": PROMETHEUS_HISTORY_STEP_SECONDS,
            "expected_samples_per_series": PROMETHEUS_HISTORY_EXPECTED_SAMPLES,
            "series_ids": [external_id],
            "series_seen": 1,
            "outages_seen": len(outages),
        }

        with Session(engine) as db:
            user = User(id="reliability-user", subject="reliability-user", display_name="Reliability User", role="Admin")
            workspace = Workspace(id="reliability-workspace", name="Reliability Workspace", slug="reliability-workspace")
            project = Project(id="reliability-project", workspace_id=workspace.id, name="Reliability Project", slug="reliability-project")
            connection = IntegrationConnection(
                id="reliability-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="prometheus", external_account_id="reliability-account",
                auth_type="bearer_token", credential_ciphertext="encrypted", status="connected",
            )
            incident_connection = IntegrationConnection(
                id="reliability-incident-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="jira", external_account_id="reliability-jira-account",
                auth_type="oauth", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="reliability-resource", connection_id=connection.id, resource_type="prometheus_metric",
                external_id=metric_name, name="Availability", selected=True, metadata_json=metadata,
            )
            incident_resource = IntegrationResource(
                id="reliability-incident-resource", connection_id=incident_connection.id,
                resource_type="board_project", external_id="ENG", name="Eng", selected=True,
                metadata_json=incident_metadata,
            )
            sync_run = IntegrationSyncRun(
                id="reliability-sync", connection_id=connection.id, status="completed",
                started_at=window_end - timedelta(minutes=3), completed_at=window_end,
            )
            incident_sync_run = IntegrationSyncRun(
                id="reliability-incident-sync", connection_id=incident_connection.id, status="completed",
                started_at=window_end - timedelta(minutes=3), completed_at=window_end,
            )
            history_marker = SourceRecord(
                id="reliability-history-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="prometheus_history_sync",
                external_id=resource.id, title=metric_name, payload=marker_payload, ingested_at=window_end,
            )
            history_record = SourceRecord(
                id="reliability-history-series", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="monitoring_metric_history",
                external_id=external_id, title=metric_name, payload=history_payload, ingested_at=window_end,
            )
            incident_items = [
                SourceRecord(
                    id=f"reliability-incident-{index + 1}", workspace_id=workspace.id, project_id=project.id,
                    connection_id=incident_connection.id, resource_id=incident_resource.id, object_type="work_item",
                    external_id=f"ENG-{index + 1}", title=f"Incident {index + 1}",
                    payload={
                        "source": "jira", "issue_type": "Incident",
                        "incident_type_classification_fingerprint": incident_type_fingerprint,
                        "incident_lifecycle_classification_fingerprint": incident_lifecycle_fingerprint,
                        "incident_service_field_fingerprint": incident_service_fingerprint,
                        "service_identity": service_identity,
                    },
                    ingested_at=window_end,
                )
                for index in range(len(outages))
            ]
            incident_inventory_marker = SourceRecord(
                id="reliability-incident-inventory", workspace_id=workspace.id, project_id=project.id,
                connection_id=incident_connection.id, resource_id=incident_resource.id, object_type="work_item_sync",
                external_id="ENG", title="Jira work-item inventory sync",
                payload={
                    "source": "jira", "status": "completed", "work_item_inventory_complete": True,
                    "work_item_ids": [item.external_id for item in incident_items],
                    "incident_type_classification_fingerprint": incident_type_fingerprint,
                    "incident_lifecycle_classification_fingerprint": incident_lifecycle_fingerprint,
                    "incident_service_field_fingerprint": incident_service_fingerprint,
                },
                source_updated_at=window_end, ingested_at=window_end,
            )
            incident_history_marker = SourceRecord(
                id="reliability-incident-history-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=incident_connection.id, resource_id=incident_resource.id,
                object_type="work_item_history_sync", external_id="ENG", title="Jira incident history sync",
                payload={"source": "jira", "status": "completed", "issues_seen": len(incident_items)},
                source_updated_at=window_end, ingested_at=window_end,
            )
            incident_transitions = []
            for index, outage in enumerate(outages):
                for suffix, state, field_name in (
                    ("started", "Investigating", "failure_started_at"),
                    ("restored", "Resolved", "recovery_at"),
                ):
                    changed_at = datetime.fromisoformat(outage[field_name])
                    incident_transitions.append(SourceRecord(
                        id=f"reliability-incident-{index + 1}-{suffix}",
                        workspace_id=workspace.id, project_id=project.id, connection_id=incident_connection.id,
                        resource_id=incident_resource.id, object_type="work_item_transition",
                        external_id=f"ENG-{index + 1}-{suffix}", title=f"Incident {suffix}",
                        source_created_at=changed_at,
                        payload={"work_item_id": f"ENG-{index + 1}", "to_status": state, "changed_at": changed_at.isoformat()},
                        ingested_at=window_end,
                    ))
            db.add_all([
                user, workspace, project, connection, resource, sync_run, history_marker, history_record,
                incident_connection, incident_resource, incident_sync_run, *incident_items,
                incident_inventory_marker, incident_history_marker, *incident_transitions,
            ])
            db.flush()

            result = _prometheus_reliability_history_metrics(db, project)
            self.assertTrue(result["available"])
            self.assertEqual("24.0 hr", result["mean_time_between_failures"])
            self.assertEqual("22.5 min", result["recovery_time"])
            self.assertEqual(2, result["incident_correlated_outage_count"])
            self.assertIn("15 minutes", result["status"])

            for item in incident_items:
                item.payload = {**item.payload, "service_identity": "Checkout-api"}
            db.flush()
            unmatched_service = _prometheus_reliability_history_metrics(db, project)
            self.assertTrue(unmatched_service["available"])
            self.assertEqual("N/A", unmatched_service["mean_time_between_failures"])
            self.assertEqual("N/A", unmatched_service["recovery_time"])
            self.assertEqual(0, unmatched_service["incident_correlated_outage_count"])
            self.assertIn("Exact service-identity", unmatched_service["status"])

            for item in incident_items:
                item.payload = {**item.payload, "service_identity": service_identity}
            db.flush()

            incident_resource.metadata_json = {
                **incident_metadata,
                "_engos_incident_service_field": "newServiceField",
            }
            stale_incident_mapping = _prometheus_reliability_history_metrics(db, project)
            self.assertFalse(stale_incident_mapping["available"])
            self.assertEqual("N/A", stale_incident_mapping["recovery_time"])
            self.assertIn("service-field mappings changed", stale_incident_mapping["status"])
            incident_resource.metadata_json = incident_metadata
            db.flush()

            resource.metadata_json = {"_engos_prometheus_service_label": "service", "_engos_prometheus_outage_threshold": 0.95}
            db.flush()
            stale_mapping = _prometheus_reliability_history_metrics(db, project)
            self.assertFalse(stale_mapping["available"])
            self.assertEqual("N/A", stale_mapping["mean_time_between_failures"])
            self.assertIn("mapping", stale_mapping["status"])

            resource.metadata_json = metadata
            history_marker.ingested_at = window_end - timedelta(hours=1)
            db.flush()
            stale_history = _prometheus_reliability_history_metrics(db, project)
            self.assertFalse(stale_history["available"])
            self.assertIn("stale", stale_history["status"])

            history_marker.ingested_at = window_end
            history_payload["outages"] = []
            history_record.payload = history_payload
            marker_payload["outages_seen"] = 0
            history_marker.payload = marker_payload
            db.flush()
            no_outage = _prometheus_reliability_history_metrics(db, project)
            self.assertTrue(no_outage["available"])
            self.assertEqual("N/A", no_outage["mean_time_between_failures"])
            self.assertEqual("N/A", no_outage["recovery_time"])
        engine.dispose()

    def test_deployment_sync_and_health_use_explicit_provider_fields(self) -> None:
        project = SimpleNamespace(id="project-1")
        latest_ingest = datetime(2026, 9, 30, 8, 30, tzinfo=timezone.utc)
        deployments = [
            SimpleNamespace(object_type="deployment", external_id="api-prod", title="api-prod", ingested_at=latest_ingest, payload={"source": "argocd", "sync_status": "Synced", "health_status": "Healthy", "revision": "abc123"}),
            SimpleNamespace(object_type="deployment", external_id="worker-prod", title="worker-prod", ingested_at=latest_ingest, payload={"source": "argocd", "sync_status": "OutOfSync", "health_status": "Degraded", "revision": "def456"}),
        ]

        sync = _metric_value(None, project, "Deployment Sync", deployments)
        self.assertEqual("2", sync["metric"]["value"])
        self.assertEqual("selected_deployment_records", sync["provenance"]["source"])
        self.assertIn({"label": "Sync status", "value": "Synced"}, sync["details"])
        self.assertIn({"label": "Revision", "value": "abc123"}, sync["details"])

        health = _metric_value(None, project, "Environment Health", deployments)
        self.assertEqual("1", health["metric"]["value"])
        self.assertEqual("healthy targets", health["metric"]["label"])
        self.assertIn({"label": "Targets with reported health", "value": "2"}, health["details"])
        self.assertEqual("N/A", _metric_value(None, project, "Environment Health", [SimpleNamespace(object_type="deployment", payload={"source": "argocd"})])["metric"]["value"])

        deployment_status = _metric_value(None, project, "Deployment Status", deployments)
        self.assertEqual(health["metric"], deployment_status["metric"])
        self.assertEqual(health["details"], deployment_status["details"])
        self.assertEqual(health["provenance"]["source"], deployment_status["provenance"]["source"])
        self.assertEqual(
            "N/A",
            _metric_value(None, project, "Deployment Status", [SimpleNamespace(object_type="deployment", payload={"source": "argocd"})])["metric"]["value"],
        )

    def test_recent_deployments_use_only_explicit_argocd_history(self) -> None:
        project = SimpleNamespace(id="deployment-history-project")
        history_rows = [
            SimpleNamespace(
                object_type="argocd_deployment_event",
                external_id="deployment-one",
                title="engos-api · sync 1",
                source_created_at=datetime(2026, 9, 29, 9, 0, tzinfo=timezone.utc),
                source_updated_at=datetime(2026, 9, 29, 9, 2, tzinfo=timezone.utc),
                ingested_at=datetime(2026, 10, 2, 9, 0, tzinfo=timezone.utc),
                payload={"source": "argocd", "application": "engos-api", "history_id": 1, "revision": "older-revision"},
            ),
            SimpleNamespace(
                object_type="argocd_deployment_event",
                external_id="deployment-two",
                title="engos-api · sync 2",
                source_created_at=datetime(2026, 9, 30, 8, 28, tzinfo=timezone.utc),
                source_updated_at=datetime(2026, 9, 30, 8, 30, tzinfo=timezone.utc),
                ingested_at=datetime(2026, 10, 2, 9, 0, tzinfo=timezone.utc),
                payload={"source": "argocd", "application": "engos-api", "history_id": 2, "revision": "current-revision"},
            ),
            SimpleNamespace(
                object_type="deployment", external_id="engos-api", title="engos-api",
                payload={"source": "argocd", "sync_status": "Synced"},
            ),
            SimpleNamespace(
                object_type="pipeline_run", external_id="pipeline-1", title="pipeline",
                payload={"source": "github_actions", "status": "completed"},
            ),
        ]

        result = _metric_value(None, project, "Recent Deployments", history_rows)

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("observed deployments", result["metric"]["label"])
        self.assertEqual("selected_argocd_deployment_history", result["provenance"]["source"])
        self.assertIn({"label": "Latest target", "value": "engos-api"}, result["details"])
        self.assertIn({"label": "Latest revision", "value": "current-revision"}, result["details"])
        self.assertIn("retained", result["provenance"]["formula"])
        self.assertEqual(2, result["deployment_history"]["total"])
        self.assertFalse(result["deployment_history"]["truncated"])
        self.assertEqual("current-revision", result["deployment_history"]["entries"][0]["revision"])
        self.assertIsNone(result["deployment_history"]["entries"][0]["status"])

        measured_zero = _metric_value(None, project, "Recent Deployments", [
            SimpleNamespace(
                object_type="argocd_deployment_history_sync", external_id="engos-api",
                payload={"source": "argocd", "inventory_complete": True, "event_ids": [], "history_entries_seen": 0},
            ),
        ])
        self.assertEqual("0", measured_zero["metric"]["value"])
        self.assertEqual([], measured_zero["deployment_history"]["entries"])

        unavailable = _metric_value(None, project, "Recent Deployments", [history_rows[-1]])
        self.assertEqual("N/A", unavailable["metric"]["value"])

    def test_gitlab_deployment_cards_use_deployable_outcomes_not_pipeline_status(self) -> None:
        project = SimpleNamespace(id="gitlab-deployments-project")
        observed_at = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
        records = []
        for identity, status, environment in (
            ("123#701", "success", "Staging"),
            ("123#702", "failed", "Production"),
            ("123#703", "running", "Preview"),
            ("123#704", "canceled", "QA"),
        ):
            records.append(SimpleNamespace(
                object_type="gitlab_deployment_attempt",
                external_id=identity,
                title=f"{environment} · main",
                source_created_at=observed_at - timedelta(minutes=4),
                source_updated_at=observed_at,
                payload={
                    "source": "gitlab", "project_id": "123", "deployment_id": identity.split("#")[1],
                    "status": status, "environment_name": environment, "revision": "abc123",
                    "deployed_at": observed_at.isoformat(),
                },
            ))
        records.append(SimpleNamespace(
            object_type="gitlab_deployment_sync",
            external_id="123",
            title="GitLab deployment attempt inventory",
            payload={
                "source": "gitlab", "project_id": "123", "status": "completed",
                "deployment_inventory_complete": True,
                "deployment_ids": [row.external_id for row in records],
                "deployments_seen": len(records), "pages_fetched": 1, "has_more": False,
            },
        ))
        records.append(SimpleNamespace(
            object_type="pipeline_run", external_id="gitlab-pipeline-1", title="Pipeline",
            payload={"source": "gitlab_ci", "status": "success"},
        ))

        success = _metric_value(None, project, "Deployment Success", records)
        self.assertEqual("50.0%", success["metric"]["value"])
        self.assertEqual("selected_gitlab_deployment_attempts", success["provenance"]["source"])
        self.assertIn({"label": "Completed denominator", "value": "2"}, success["details"])
        self.assertIn({"label": "Created / running", "value": "1"}, success["details"])
        self.assertIn({"label": "Canceled / blocked / inactive / unreported (excluded)", "value": "1"}, success["details"])
        release_success = _metric_value(None, project, "Success Rate", records)
        self.assertEqual(success["metric"], release_success["metric"])
        self.assertEqual(success["details"], release_success["details"])

        recent = _metric_value(None, project, "Recent Deployments", records)
        self.assertEqual("4", recent["metric"]["value"])
        self.assertEqual("observed deployments", recent["metric"]["label"])
        self.assertIn({"label": "Latest target", "value": "Staging"}, recent["details"])
        self.assertEqual("selected_gitlab_deployment_attempts", recent["provenance"]["source"])

        incomplete_marker = records[-2]
        incomplete_marker.payload = {**incomplete_marker.payload, "deployment_inventory_complete": False}
        self.assertEqual("N/A", _metric_value(None, project, "Deployment Success", records)["metric"]["value"])
        self.assertEqual("N/A", _metric_value(None, project, "Success Rate", records)["metric"]["value"])

        running_only = [records[0], records[-2]]
        running_only[0].payload = {**running_only[0].payload, "status": "running"}
        running_only[1].payload = {
            **running_only[1].payload,
            "deployment_ids": [records[0].external_id],
            "deployments_seen": 1,
            "deployment_inventory_complete": True,
        }
        self.assertEqual("N/A", _metric_value(None, project, "Deployment Success", running_only)["metric"]["value"])

    def test_deployment_success_calendar_months_use_terminal_dates_and_utc(self) -> None:
        project = SimpleNamespace(id="monthly-github-project")
        now = datetime(2026, 10, 12, 12, tzinfo=timezone.utc)
        rows = []
        for identity, status, finished in (
            ("1", "success", "2026-10-01T00:00:00Z"),
            ("2", "failed", "2026-10-02T00:00:00Z"),
            ("3", "success", "2026-09-01T00:00:00Z"),
            ("4", "failed", "2026-09-05T00:00:00Z"),
            ("5", "success", "2026-10-01T00:30:00+02:00"),
            ("6", "running", "2026-10-03T00:00:00Z"),
            ("7", "canceled", "2026-09-03T00:00:00Z"),
        ):
            rows.append(SimpleNamespace(
                object_type="github_deployment_attempt", external_id=f"example/engos#{identity}", title="Test",
                payload={"source": "github", "repository": "example/engos", "status": status,
                         "deployed_at": "2026-06-01T00:00:00Z", "finished_at": finished},
            ))
        marker = SimpleNamespace(object_type="github_deployment_sync", external_id="example/engos", payload={
            "source": "github", "repository": "example/engos", "status": "completed",
            "deployment_inventory_complete": True, "outcomes_complete": True,
            "deployment_ids": [row.external_id for row in rows], "deployments_seen": len(rows),
            "pages_fetched": 1, "has_more": False,
        })
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now
        with patch("app.project_card_metrics.datetime", Clock):
            result = _metric_value(None, project, "Success Rate", rows + [marker])
            details = {item["label"]: item["value"] for item in result["details"]}
            self.assertEqual("50.0%", details["This Month"])
            self.assertEqual("66.7%", details["Last Month"])
            self.assertEqual("1 successful / 2 completed", details["This Month outcomes"])
            self.assertEqual("2 successful / 3 completed", details["Last Month outcomes"])

            rows[0].payload["finished_at"] = "2026-11-01T00:00:00Z"
            invalid = _metric_value(None, project, "Success Rate", rows + [marker])
            invalid_details = {item["label"]: item["value"] for item in invalid["details"]}
            self.assertIn("future", invalid_details["This Month"])
            self.assertIn("future", invalid_details["Last Month"])
            rows[0].payload["finished_at"] = "2026-10-01T00:00:00Z"

            # A bounded window cannot claim an entire calendar month's rate.
            marker.payload.update(has_more=True, deployments_seen=50,
                                  deployment_ids=[f"example/engos#{index}" for index in range(1, 51)])
            expanded = rows + [SimpleNamespace(
                object_type="github_deployment_attempt", external_id=f"example/engos#{index}",
                title="Test", payload={**rows[0].payload},
            ) for index in range(8, 51)]
            limited = _metric_value(None, project, "Success Rate", expanded + [marker])
            details = {item["label"]: item["value"] for item in limited["details"]}
            self.assertIn("truncated", details["This Month"])
            self.assertIn("truncated", details["Last Month"])

    def test_deployment_success_months_handle_year_rollover_and_empty_month(self) -> None:
        project = SimpleNamespace(id="monthly-rollover-project")
        row = SimpleNamespace(object_type="github_deployment_attempt", external_id="example/engos#1", title="Test",
            payload={"source": "github", "repository": "example/engos", "status": "success",
                     "deployed_at": "2025-12-31T23:59:59Z", "finished_at": "2025-12-31T23:59:59Z"})
        marker = SimpleNamespace(object_type="github_deployment_sync", external_id="example/engos", payload={
            "source": "github", "repository": "example/engos", "status": "completed",
            "deployment_inventory_complete": True, "outcomes_complete": True,
            "deployment_ids": [row.external_id], "deployments_seen": 1, "pages_fetched": 1, "has_more": False,
        })
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 1, 1, tzinfo=timezone.utc)
        with patch("app.project_card_metrics.datetime", Clock):
            result = _metric_value(None, project, "Deployment Success", [row, marker])
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertEqual("No completed deployments", details["This Month"])
        self.assertEqual("100.0%", details["Last Month"])
        row.payload["status"] = "running"
        with patch("app.project_card_metrics.datetime", Clock):
            empty = _metric_value(None, project, "Success Rate", [row, marker])
        self.assertEqual("N/A", empty["metric"]["value"])
        details = {item["label"]: item["value"] for item in empty["details"]}
        self.assertEqual("No completed deployments", details["This Month"])
        self.assertEqual("No completed deployments", details["Last Month"])

    def test_deployment_velocity_uses_complete_explicit_success_durations_only(self) -> None:
        project = SimpleNamespace(id="deployment-velocity-project")
        started = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
        attempts = [
            SimpleNamespace(
                object_type="gitlab_deployment_attempt", external_id=external_id,
                title=external_id, source_updated_at=finished, payload={
                    "source": "gitlab", "project_id": "123", "deployment_id": external_id.split("#")[1],
                    "status": status, "deployed_at": finished.isoformat(),
                    "started_at": attempt_started.isoformat() if attempt_started else None,
                    "finished_at": finished.isoformat() if finished else None,
                },
            )
            for external_id, status, attempt_started, finished in (
                ("123#701", "success", started, started + timedelta(minutes=4)),
                ("123#702", "success", started, started + timedelta(minutes=8)),
                ("123#703", "failed", started, started + timedelta(minutes=9)),
                ("123#704", "running", started, started + timedelta(minutes=2)),
            )
        ]
        marker = SimpleNamespace(
            object_type="gitlab_deployment_sync", external_id="123", title="GitLab deployments",
            payload={
                "source": "gitlab", "project_id": "123", "status": "completed",
                "deployment_inventory_complete": True,
                "deployment_ids": [attempt.external_id for attempt in attempts],
                "deployments_seen": len(attempts), "pages_fetched": 1, "has_more": False,
            },
        )
        rows = [*attempts, marker]

        result = _metric_value(None, project, "Deployment Velocity", rows)
        details = {item["label"]: item["value"] for item in result["details"]}

        self.assertEqual("6.0 min", result["metric"]["value"])
        self.assertEqual("avg successful deployment runtime", result["metric"]["label"])
        self.assertEqual("selected_gitlab_deployment_attempts", result["provenance"]["source"])
        self.assertEqual("2", details["Successful deployments measured"])
        self.assertTrue(details["Fastest successful deployment"].startswith("4.0 min"))
        self.assertTrue(details["Slowest successful deployment"].startswith("8.0 min"))
        self.assertEqual("2", details["Failed / non-terminal attempts excluded"])

        workspace_result = _metric_value(
            None,
            SimpleNamespace(id="deployment-velocity-workspace", workspace_id="deployment-velocity-workspace"),
            "Deployment Velocity",
            rows,
            workspace_scope_id="deployment-velocity-workspace",
        )
        self.assertEqual(result["metric"], workspace_result["metric"])

        attempts[1].payload = {**attempts[1].payload, "started_at": None}
        missing_start = _metric_value(None, project, "Deployment Velocity", rows)
        self.assertEqual("N/A", missing_start["metric"]["value"])
        self.assertIn("provider start", missing_start["description"].casefold())

    def test_recent_deployments_require_current_complete_selected_argocd_snapshots(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="argo-history-user", subject="argo-history-user", email="argo-history@example.test", display_name="Argo History User", role="Admin"),
                    Workspace(id="argo-history-workspace", name="Argo History", slug="argo-history"),
                ])
                db.flush()
                project = Project(
                    id="argo-history-project", workspace_id="argo-history-workspace",
                    name="Argo History Project", slug="argo-history-project",
                )
                connection = IntegrationConnection(
                    id="argo-history-connection", workspace_id="argo-history-workspace", project_id=project.id,
                    created_by="argo-history-user", provider="argocd", external_account_id="argo-server",
                    auth_type="bearer_token", credential_ciphertext="encrypted-test-credential", status="connected",
                )
                resource = IntegrationResource(
                    id="argo-history-resource", connection_id=connection.id, resource_type="argocd_application",
                    external_id="engos-api", name="engos-api", selected=True,
                )
                sync_run = IntegrationSyncRun(
                    id="argo-history-run", connection_id=connection.id, status="completed",
                    started_at=now - timedelta(minutes=2), completed_at=now,
                )
                db.add_all([project, connection, resource, sync_run])
                db.flush()
                marker = SourceRecord(
                    id="argo-history-marker", workspace_id="argo-history-workspace", project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="argocd_deployment_history_sync", external_id="engos-api",
                    title="Argo CD deployment history",
                    payload={
                        "source": "argocd", "application": "engos-api", "inventory_complete": True,
                        "event_ids": ["argo-event-1"], "history_entries_seen": 1,
                    },
                    source_created_at=now, source_updated_at=now, ingested_at=now,
                )
                event = SourceRecord(
                    id="argo-event-row", workspace_id="argo-history-workspace", project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="argocd_deployment_event", external_id="argo-event-1",
                    title="engos-api · sync 1",
                    payload={
                        "source": "argocd", "application": "engos-api", "history_id": 1,
                        "revision": "abc123", "deployed_at": now.isoformat(),
                    },
                    source_created_at=now - timedelta(minutes=1), source_updated_at=now, ingested_at=now,
                )
                db.add_all([marker, event])
                db.flush()

                result = _metric_value(db, project, "Recent Deployments", db.scalars(select(SourceRecord)).all())
                self.assertEqual("1", result["metric"]["value"])

                marker.payload = {**marker.payload, "inventory_complete": False}
                db.flush()
                incomplete = _metric_value(db, project, "Recent Deployments", db.scalars(select(SourceRecord)).all())
                self.assertEqual("N/A", incomplete["metric"]["value"])

                marker.payload = {**marker.payload, "inventory_complete": True, "event_ids": []}
                db.delete(event)
                db.flush()
                measured_zero = _metric_value(db, project, "Recent Deployments", db.scalars(select(SourceRecord)).all())
                self.assertEqual("0", measured_zero["metric"]["value"])

                sync_run.started_at = now + timedelta(minutes=1)
                db.flush()
                stale = _metric_value(db, project, "Recent Deployments", db.scalars(select(SourceRecord)).all())
                self.assertEqual("N/A", stale["metric"]["value"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_gitlab_deployment_cards_require_latest_complete_project_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="gitlab-deploy-user", subject="gitlab-deploy-user", email="gitlab-deploy@example.test", display_name="GitLab Deploy User", role="Admin"),
                    Workspace(id="gitlab-deploy-workspace", name="GitLab Deployments", slug="gitlab-deployments"),
                ])
                db.flush()
                project = Project(
                    id="gitlab-deploy-project", workspace_id="gitlab-deploy-workspace",
                    name="GitLab Deploy Project", slug="gitlab-deploy-project",
                )
                connection = IntegrationConnection(
                    id="gitlab-deploy-connection", workspace_id="gitlab-deploy-workspace", project_id=project.id,
                    created_by="gitlab-deploy-user", provider="gitlab_ci", external_account_id="gitlab-account",
                    auth_type="personal_access_token", credential_ciphertext="encrypted-test-credential", status="connected",
                )
                resource = IntegrationResource(
                    id="gitlab-deploy-resource", connection_id=connection.id, resource_type="gitlab_project",
                    external_id="123", name="EngOS", selected=True,
                )
                sync_run = IntegrationSyncRun(
                    id="gitlab-deploy-run", connection_id=connection.id, status="completed",
                    started_at=now - timedelta(minutes=2), completed_at=now,
                )
                db.add_all([project, connection, resource, sync_run])
                db.flush()
                marker = SourceRecord(
                    id="gitlab-deploy-marker", workspace_id="gitlab-deploy-workspace", project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="gitlab_deployment_sync", external_id="123", title="GitLab deployments",
                    payload={
                        "source": "gitlab", "project_id": "123", "status": "completed",
                        "deployment_inventory_complete": True, "deployment_ids": ["123#1", "123#2"],
                        "deployments_seen": 2, "pages_fetched": 1, "has_more": False,
                    },
                    source_created_at=now, source_updated_at=now, ingested_at=now,
                )
                attempts = [
                    SourceRecord(
                        id=f"gitlab-deploy-attempt-{identity}", workspace_id="gitlab-deploy-workspace", project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id,
                        object_type="gitlab_deployment_attempt", external_id=f"123#{identity}",
                        title=f"Environment {identity}",
                        payload={
                            "source": "gitlab", "project_id": "123", "deployment_id": identity,
                            "status": status, "environment_name": f"Environment {identity}",
                            "revision": f"sha-{identity}", "deployed_at": now.isoformat(),
                            "started_at": (now - timedelta(minutes=5)).isoformat() if status == "success" else None,
                            "finished_at": (now - timedelta(minutes=1)).isoformat() if status == "success" else None,
                        },
                        source_created_at=now - timedelta(minutes=1), source_updated_at=now, ingested_at=now,
                    )
                    for identity, status in (("1", "success"), ("2", "failed"))
                ]
                db.add_all([marker, *attempts])
                db.flush()

                source_rows = db.scalars(select(SourceRecord)).all()
                success = _metric_value(db, project, "Deployment Success", source_rows)
                velocity = _metric_value(db, project, "Deployment Velocity", source_rows)
                workspace_velocity = _workspace_metric_value(db, db.get(Workspace, "gitlab-deploy-workspace"), "Deployment Velocity")
                recent = _metric_value(db, project, "Recent Deployments", source_rows)
                self.assertEqual("50.0%", success["metric"]["value"])
                self.assertEqual("4.0 min", velocity["metric"]["value"])
                self.assertEqual(velocity["metric"], workspace_velocity["metric"])
                self.assertEqual("2", recent["metric"]["value"])
                self.assertEqual({"success", "failed"}, {item["status"] for item in recent["deployment_history"]["entries"]})
                self.assertEqual({project.id}, {item["project_id"] for item in recent["deployment_history"]["entries"]})
                self.assertEqual({resource.id}, {item["resource_id"] for item in recent["deployment_history"]["entries"]})

                marker.payload = {**marker.payload, "deployment_inventory_complete": False}
                db.flush()
                source_rows = db.scalars(select(SourceRecord)).all()
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Success", source_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Velocity", source_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Recent Deployments", source_rows)["metric"]["value"])

                marker.payload = {
                    **marker.payload, "status": "completed", "deployment_inventory_complete": True,
                    "deployment_ids": [], "deployments_seen": 0,
                }
                for attempt in attempts:
                    db.delete(attempt)
                sync_run.started_at = now - timedelta(minutes=2)
                db.flush()
                source_rows = db.scalars(select(SourceRecord)).all()
                self.assertEqual("0", _metric_value(db, project, "Recent Deployments", source_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Success", source_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Velocity", source_rows)["metric"]["value"])

                marker.payload = {**marker.payload, "deployment_ids": ["123#1"], "deployments_seen": 1}
                sync_run.started_at = now + timedelta(minutes=1)
                db.flush()
                stale_rows = db.scalars(select(SourceRecord)).all()
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Success", stale_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Velocity", stale_rows)["metric"]["value"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_github_deployment_cards_require_latest_complete_repository_sync(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="github-deploy-user", subject="github-deploy-user", email="github-deploy@example.test", display_name="GitHub Deploy User", role="Admin"),
                    Workspace(id="github-deploy-workspace", name="GitHub Deployments", slug="github-deployments"),
                ])
                db.flush()
                project = Project(
                    id="github-deploy-project", workspace_id="github-deploy-workspace",
                    name="GitHub Deploy Project", slug="github-deploy-project",
                )
                connection = IntegrationConnection(
                    id="github-deploy-connection", workspace_id="github-deploy-workspace", project_id=project.id,
                    created_by="github-deploy-user", provider="github", external_account_id="github-account",
                    auth_type="personal_access_token", credential_ciphertext="encrypted-test-credential", status="connected",
                )
                resource = IntegrationResource(
                    id="github-deploy-resource", connection_id=connection.id, resource_type="repository",
                    external_id="example/engos", name="EngOS", selected=True,
                )
                sync_run = IntegrationSyncRun(
                    id="github-deploy-run", connection_id=connection.id, status="completed",
                    started_at=now - timedelta(minutes=2), completed_at=now,
                )
                db.add_all([project, connection, resource, sync_run])
                db.flush()
                marker = SourceRecord(
                    id="github-deploy-marker", workspace_id="github-deploy-workspace", project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id,
                    object_type="github_deployment_sync", external_id="example/engos", title="GitHub deployments",
                payload={
                    "source": "github", "status": "completed", "deployment_inventory_complete": True,
                    "outcomes_complete": True, "deployment_ids": ["example/engos#501", "example/engos#502"],
                    "production_commit_timestamp_version": 1, "production_commit_times_complete": True,
                    "deployments_seen": 2, "pages_fetched": 1, "has_more": False,
                    },
                    source_created_at=now, source_updated_at=now, ingested_at=now,
                )
                attempts = [
                    SourceRecord(
                        id=f"github-deploy-attempt-{identity}", workspace_id="github-deploy-workspace", project_id=project.id,
                        connection_id=connection.id, resource_id=resource.id,
                        object_type="github_deployment_attempt", external_id=f"example/engos#{identity}",
                        title=f"Environment {identity}",
                        payload={
                            "source": "github", "repository": "example/engos", "deployment_id": identity,
                            "status": status, "provider_status": status, "outcome_observed": True,
                            "environment_name": f"Environment {identity}", "revision": ("a" if status == "success" else "b") * 40,
                            "production_environment": status == "success", "transient_environment": False,
                            "revision_committed_at": (now - timedelta(minutes=5)).isoformat() if status == "success" else None,
                            "deployed_at": now.isoformat(),
                            "started_at": (now - timedelta(minutes=5)).isoformat() if status == "success" else None,
                            "finished_at": (now - timedelta(minutes=1)).isoformat() if status == "success" else None,
                        },
                        source_created_at=now - timedelta(minutes=1), source_updated_at=now, ingested_at=now,
                    )
                    for identity, status in (("501", "success"), ("502", "failed"))
                ]
                db.add_all([marker, *attempts])
                db.flush()

                source_rows = db.scalars(select(SourceRecord)).all()
                success = _metric_value(db, project, "Deployment Success", source_rows)
                velocity = _metric_value(db, project, "Deployment Velocity", source_rows)
                workspace_velocity = _workspace_metric_value(db, db.get(Workspace, "github-deploy-workspace"), "Deployment Velocity")
                recent = _metric_value(db, project, "Recent Deployments", source_rows)
                self.assertEqual("50.0%", success["metric"]["value"])
                self.assertEqual("4.0 min", velocity["metric"]["value"])
                self.assertEqual(velocity["metric"], workspace_velocity["metric"])
                self.assertEqual("2", recent["metric"]["value"])
                cycle_time = _metric_value(db, project, "Cycle Time", source_rows)
                history = recent["deployment_history"]
                self.assertEqual({project.id}, {row["project_id"] for row in history["entries"]})
                self.assertEqual({resource.id}, {row["resource_id"] for row in history["entries"]})
                self.assertEqual({"success", "failed"}, {row["status"] for row in history["entries"]})
                workspace_history = _workspace_metric_value(db, db.get(Workspace, "github-deploy-workspace"), "Recent Deployments")
                self.assertEqual(history, workspace_history["deployment_history"])
                workspace_cycle_time = _workspace_metric_value(db, db.get(Workspace, "github-deploy-workspace"), "Cycle Time")
                self.assertEqual("4.0 min", cycle_time["metric"]["value"])
                self.assertEqual(cycle_time["metric"], workspace_cycle_time["metric"])
                self.assertEqual(
                    [
                        {"label": "Code to Prod", "value": "4.0 min · 1 production deployment"},
                        {"label": "Hotfix", "value": "N/A · Exact deployment task classification is not configured for every selected GitHub repository."},
                    ],
                    cycle_time["details"],
                )

                resource.metadata_json = {GITHUB_HOTFIX_TASKS_METADATA_KEY: ["Deploy-Hotfix"]}
                marker.payload = {
                    **marker.payload,
                    "rollback_operation_metadata_version": 1,
                    "rollback_operation_metadata_complete": True,
                }
                attempts[0].payload = {**attempts[0].payload, "operation_kind": "task", "operation_name": "Deploy-Hotfix"}
                attempts[1].payload = {**attempts[1].payload, "operation_kind": "task", "operation_name": "Deploy-Hotfix-Canary"}
                db.flush()
                mapped_cycle_time = _metric_value(db, project, "Cycle Time", db.scalars(select(SourceRecord)).all())
                self.assertEqual("4.0 min", mapped_cycle_time["metric"]["value"])
                self.assertEqual("4.0 min · 1 production hotfix deployment", mapped_cycle_time["details"][1]["value"])

                marker.payload = {**marker.payload, "rollback_operation_metadata_complete": False}
                db.flush()
                incomplete_hotfix_time = _metric_value(db, project, "Cycle Time", db.scalars(select(SourceRecord)).all())
                self.assertEqual("4.0 min", incomplete_hotfix_time["metric"]["value"])
                self.assertTrue(incomplete_hotfix_time["details"][1]["value"].startswith("N/A ·"))

                resource.metadata_json = {}
                marker.payload = {
                    key: value for key, value in marker.payload.items()
                    if key not in {"rollback_operation_metadata_version", "rollback_operation_metadata_complete"}
                }
                attempts[0].payload = {
                    key: value for key, value in attempts[0].payload.items()
                    if key not in {"operation_kind", "operation_name"}
                }
                attempts[1].payload = {
                    key: value for key, value in attempts[1].payload.items()
                    if key not in {"operation_kind", "operation_name"}
                }
                db.flush()

                marker.payload = {**marker.payload, "production_commit_times_complete": False}
                db.flush()
                unavailable_cycle_time = _metric_value(db, project, "Cycle Time", db.scalars(select(SourceRecord)).all())
                self.assertEqual("N/A", unavailable_cycle_time["metric"]["value"])
                self.assertIn("committer timestamps", unavailable_cycle_time["description"].casefold())
                marker.payload = {**marker.payload, "production_commit_times_complete": True}
                db.flush()

                marker.payload = {**marker.payload, "outcomes_complete": False}
                db.flush()
                source_rows = db.scalars(select(SourceRecord)).all()
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Success", source_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Velocity", source_rows)["metric"]["value"])
                self.assertEqual("2", _metric_value(db, project, "Recent Deployments", source_rows)["metric"]["value"])

                marker.payload = {**marker.payload, "outcomes_complete": True, "deployment_ids": [], "deployments_seen": 0}
                for attempt in attempts:
                    db.delete(attempt)
                db.flush()
                source_rows = db.scalars(select(SourceRecord)).all()
                self.assertEqual("0", _metric_value(db, project, "Recent Deployments", source_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Success", source_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Velocity", source_rows)["metric"]["value"])

                marker.payload = {**marker.payload, "deployment_ids": ["example/engos#501"], "deployments_seen": 1}
                sync_run.started_at = now + timedelta(minutes=1)
                db.flush()
                stale_rows = db.scalars(select(SourceRecord)).all()
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Success", stale_rows)["metric"]["value"])
                self.assertEqual("N/A", _metric_value(db, project, "Deployment Velocity", stale_rows)["metric"]["value"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_environment_topology_counts_only_distinct_explicit_destinations(self) -> None:
        project = SimpleNamespace(id="project-1")
        deployments = [
            SimpleNamespace(
                object_type="deployment", external_id="api", title="api", payload={
                    "source": "argocd", "destination_cluster": "prod-cluster", "destination_namespace": "payments",
                    "sync_status": "Synced", "health_status": "Healthy", "revision": "abc123",
                },
            ),
            SimpleNamespace(
                object_type="deployment", external_id="worker", title="worker", payload={
                    "source": "argocd", "destination_cluster": "prod-cluster", "destination_namespace": "payments",
                    "sync_status": "OutOfSync", "health_status": "Degraded", "revision": "def456",
                },
            ),
            SimpleNamespace(
                object_type="deployment", external_id="preview", title="preview", payload={
                    "source": "argocd", "destination_cluster": "preview-cluster", "destination_namespace": "preview",
                },
            ),
            SimpleNamespace(
                object_type="deployment", external_id="unknown", title="unknown", payload={"source": "argocd"},
            ),
        ]

        result = _metric_value(None, project, "Environment Topology & Promotion Paths", deployments)
        environment_alias = _metric_value(None, project, "Environment Topology", deployments)

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual(result["metric"], environment_alias["metric"])
        self.assertEqual(result["provenance"]["source"], environment_alias["provenance"]["source"])
        self.assertEqual("environments", result["metric"]["label"])
        self.assertEqual("selected_argocd_destination_records", result["provenance"]["source"])
        self.assertIn({
            "label": "Environment · prod-cluster / payments",
            "value": "2 applications · 1/2 synced · 2/2 health reported (1 healthy)",
        }, result["details"])
        self.assertEqual("N/A", _metric_value(
            None, project, "Environment Topology & Promotion Paths",
            [SimpleNamespace(object_type="deployment", payload={"source": "argocd"})],
        )["metric"]["value"])

    def test_environment_topology_separates_github_and_gitlab_environment_names_from_argocd_destinations(self) -> None:
        project = SimpleNamespace(id="project-1")
        rows = [
            SimpleNamespace(
                object_type="deployment", external_id="app-prod", title="app-prod", resource_id="argocd-resource",
                payload={"source": "argocd", "destination_cluster": "prod-cluster", "destination_namespace": "payments", "sync_status": "Synced", "health_status": "Healthy"},
            ),
            SimpleNamespace(
                object_type="github_deployment_environment", external_id="example/engos#101", title="staging", resource_id="github-resource-a",
                payload={"source": "github", "repository": "example/engos", "environment_name": "staging", "production_environment": False, "transient_environment": True},
            ),
            SimpleNamespace(
                object_type="github_deployment_environment", external_id="example/engos#102", title="staging", resource_id="github-resource-a",
                payload={"source": "github", "repository": "example/engos", "environment_name": "staging", "production_environment": False, "transient_environment": True},
            ),
            SimpleNamespace(
                object_type="github_deployment_environment", external_id="example/worker#103", title="staging", resource_id="github-resource-b",
                payload={"source": "github", "repository": "example/worker", "environment_name": "staging", "production_environment": True, "transient_environment": False},
            ),
            SimpleNamespace(
                object_type="gitlab_deployment_environment", external_id="123#701", title="staging", resource_id="gitlab-resource-a",
                payload={"source": "gitlab", "project_id": "123", "environment_name": "staging"},
            ),
            SimpleNamespace(
                object_type="gitlab_deployment_environment", external_id="123#702", title="staging", resource_id="gitlab-resource-a",
                payload={"source": "gitlab", "project_id": "123", "environment_name": "staging"},
            ),
            SimpleNamespace(
                object_type="gitlab_deployment_environment", external_id="456#703", title="production", resource_id="gitlab-resource-b",
                payload={"source": "gitlab", "project_id": "456", "environment_name": "production"},
            ),
        ]

        result = _metric_value(None, project, "Environment Topology & Promotion Paths", rows)

        self.assertEqual("5", result["metric"]["value"])
        self.assertEqual("reported entries", result["metric"]["label"])
        self.assertEqual("selected_argocd_github_and_gitlab_environment_records", result["provenance"]["source"])
        self.assertIn({"label": "Argo CD destinations", "value": "1"}, result["details"])
        self.assertIn({"label": "GitHub repository/environment names", "value": "2"}, result["details"])
        self.assertIn({"label": "GitLab project/environment names", "value": "2"}, result["details"])
        self.assertTrue(any("example/engos · staging" in detail["label"] and "not a health" in detail["value"] for detail in result["details"]))
        self.assertTrue(any("example/worker · staging" in detail["label"] for detail in result["details"]))
        self.assertTrue(any("project 123" in detail["label"] and "staging" in detail["label"] and "not a health" in detail["value"] for detail in result["details"]))
        self.assertTrue(any("project 456" in detail["label"] and "production" in detail["label"] for detail in result["details"]))

    def test_environment_topology_requires_a_fresh_complete_selected_github_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine, tables=[
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ])
        with Session(engine) as db:
            user = User(id="topology-user", subject="topology-user", display_name="Topology User", role="Administrator")
            workspace = Workspace(id="topology-workspace", name="Topology Workspace", slug="topology-workspace")
            project = Project(id="topology-project", workspace_id=workspace.id, name="Topology Project", slug="topology-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="topology-github-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="github", external_account_id="topology-account",
                auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="topology-github-resource", connection_id=connection.id, resource_type="repository",
                external_id="example/engos", name="example/engos", selected=True,
            )
            sync_started = datetime(2026, 10, 1, 8, 0, tzinfo=timezone.utc)
            sync_run = IntegrationSyncRun(
                id="topology-github-sync", connection_id=connection.id, status="completed",
                started_at=sync_started, completed_at=sync_started + timedelta(minutes=1),
            )
            inventory_at = sync_started + timedelta(seconds=30)
            environment = SourceRecord(
                id="topology-github-deployment", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id,
                object_type="github_deployment_environment", external_id="example/engos#101",
                title="staging", payload={
                    "source": "github", "repository": "example/engos", "environment_name": "staging",
                    "production_environment": False, "transient_environment": True,
                }, source_updated_at=inventory_at, ingested_at=inventory_at,
            )
            marker = SourceRecord(
                id="topology-github-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id,
                object_type="github_deployment_environment_sync", external_id="example/engos",
                title="GitHub deployment environment inventory", payload={
                    "source": "github", "status": "completed", "environment_ids": ["example/engos#101"],
                    "environment_inventory_complete": True, "environments_seen": 1, "pages_fetched": 1,
                    "provider_total_count": 1, "has_more": False,
                }, source_updated_at=inventory_at, ingested_at=inventory_at,
            )
            db.add_all([connection, resource, sync_run, environment, marker])
            db.commit()

            source_rows = db.scalars(select(SourceRecord)).all()
            result = _metric_value(db, project, "Environment Topology & Promotion Paths", source_rows)
            self.assertEqual("1", result["metric"]["value"])
            selected_rows, error, covered = _current_github_deployment_environment_inventory(db, project, source_rows)
            self.assertIsNone(error)
            self.assertEqual(1, covered)
            self.assertEqual([environment.id], [row.id for row in selected_rows])

            db.delete(environment)
            marker.payload = {
                **marker.payload,
                "environment_ids": [],
                "environments_seen": 0,
                "provider_total_count": 0,
            }
            db.flush()
            empty_rows = db.scalars(select(SourceRecord)).all()
            empty_inventory = _metric_value(db, project, "Environment Topology & Promotion Paths", empty_rows)
            self.assertEqual("0", empty_inventory["metric"]["value"])

            marker.payload = {**marker.payload, "status": "unavailable", "environment_inventory_complete": False}
            db.flush()
            unavailable = _metric_value(db, project, "Environment Topology & Promotion Paths", empty_rows)
            self.assertEqual("N/A", unavailable["metric"]["value"])

    def test_environment_topology_requires_a_fresh_complete_selected_gitlab_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine, tables=[
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ])
        with Session(engine) as db:
            user = User(id="gitlab-topology-user", subject="gitlab-topology-user", display_name="Topology User", role="Administrator")
            workspace = Workspace(id="gitlab-topology-workspace", name="GitLab Topology Workspace", slug="gitlab-topology-workspace")
            project = Project(id="gitlab-topology-project", workspace_id=workspace.id, name="GitLab Topology Project", slug="gitlab-topology-project")
            db.add_all([user, workspace, project])
            db.flush()
            connection = IntegrationConnection(
                id="gitlab-topology-connection", workspace_id=workspace.id, project_id=project.id,
                created_by=user.id, provider="gitlab_ci", external_account_id="gitlab-topology-account",
                auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected",
            )
            resource = IntegrationResource(
                id="gitlab-topology-resource", connection_id=connection.id, resource_type="gitlab_project",
                external_id="123", name="EngOS", selected=True,
            )
            sync_started = datetime.now(timezone.utc) - timedelta(minutes=2)
            sync_run = IntegrationSyncRun(
                id="gitlab-topology-sync", connection_id=connection.id, status="completed",
                started_at=sync_started, completed_at=sync_started + timedelta(minutes=1),
            )
            inventory_at = sync_started + timedelta(seconds=30)
            environment = SourceRecord(
                id="gitlab-topology-environment", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id,
                object_type="gitlab_deployment_environment", external_id="123#701",
                title="staging", payload={
                    "source": "gitlab", "project_id": "123", "environment_name": "staging",
                }, source_updated_at=inventory_at, ingested_at=inventory_at,
            )
            marker = SourceRecord(
                id="gitlab-topology-marker", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id,
                object_type="gitlab_deployment_environment_sync", external_id="123",
                title="GitLab deployment environment inventory", payload={
                    "source": "gitlab", "status": "completed", "environment_ids": ["123#701"],
                    "environment_inventory_complete": True, "environments_seen": 1,
                    "pages_fetched": 1, "has_more": False,
                }, source_updated_at=inventory_at, ingested_at=inventory_at,
            )
            db.add_all([connection, resource, sync_run, environment, marker])
            db.commit()

            source_rows = db.scalars(select(SourceRecord)).all()
            result = _metric_value(db, project, "Environment Topology & Promotion Paths", source_rows)
            self.assertEqual("1", result["metric"]["value"])
            selected_rows, error, covered = _current_gitlab_deployment_environment_inventory(db, project, source_rows)
            self.assertIsNone(error)
            self.assertEqual(1, covered)
            self.assertEqual([environment.id], [row.id for row in selected_rows])

            db.delete(environment)
            marker.payload = {**marker.payload, "environment_ids": [], "environments_seen": 0}
            db.flush()
            empty_rows = db.scalars(select(SourceRecord)).all()
            empty_inventory = _metric_value(db, project, "Environment Topology & Promotion Paths", empty_rows)
            self.assertEqual("0", empty_inventory["metric"]["value"])

            sync_run.started_at = datetime.now(timezone.utc) + timedelta(minutes=5)
            db.flush()
            stale_inventory = _metric_value(
                db, project, "Environment Topology & Promotion Paths", db.scalars(select(SourceRecord)).all()
            )
            self.assertEqual("N/A", stale_inventory["metric"]["value"])

    def test_selected_work_management_and_ci_sources_supply_card_details(self) -> None:
        project = SimpleNamespace(id="project-1")
        updated_at = datetime(2026, 9, 30, 9, 0, tzinfo=timezone.utc)
        rows = [
            SimpleNamespace(id="wi-1", object_type="work_item", external_id="ENG-101", title="Add audit export", payload={"status": "In Progress", "issue_type": "Story", "priority": "High", "assignee": "Alex", "due_date": "2026-10-15"}, source_created_at=updated_at, source_updated_at=updated_at),
            SimpleNamespace(id="pr-1", object_type="pull_request", external_id="101", title="Add audit export", payload={"number": 101, "state": "open", "draft": True, "author": "Alex"}, source_created_at=updated_at, source_updated_at=updated_at),
            SimpleNamespace(id="run-1", object_type="pipeline_run", external_id="gh-101", resource_id="github-resource", title="Build and test", payload={"source": "github_actions", "status": "completed", "conclusion": "success", "branch": "main"}, source_created_at=updated_at, source_updated_at=updated_at),
            SimpleNamespace(id="github-run-sync", object_type="github_actions_run_sync", external_id="example/engos", resource_id="github-resource", title="GitHub Actions run inventory", payload={"source": "github_actions", "status": "completed", "run_ids": ["gh-101"], "run_window_complete": True, "run_history_complete": True, "runs_seen": 1, "provider_total_count": 1}, source_updated_at=updated_at, ingested_at=updated_at),
        ]

        work_item = _metric_value(None, project, "Story Inbox", rows)
        issue_tracking = _metric_value(None, project, "Issue Tracking", rows)
        self.assertEqual("N/A", work_item["metric"]["value"])
        self.assertIn("inventory", work_item["description"].casefold())
        self.assertEqual(work_item["metric"], issue_tracking["metric"])
        self.assertEqual(work_item["provenance"]["source"], issue_tracking["provenance"]["source"])
        pull_request = _metric_value(None, project, "Code Review Queue", rows)
        self.assertEqual("N/A", pull_request["metric"]["value"])
        self.assertIn("persisted selected-repository inventory", pull_request["description"])
        self.assertEqual("N/A", _metric_value(None, project, "My PRs", rows)["metric"]["value"])
        pipeline = _metric_value(None, project, "Pipeline Status", rows)
        self.assertEqual("1", pipeline["metric"]["value"])
        self.assertIn({"label": "Result", "value": "success"}, pipeline["details"])
        ci_pipeline = _metric_value(None, project, "CI Pipeline Status", rows)
        self.assertEqual("1", ci_pipeline["metric"]["value"])

    def test_github_pull_request_cards_use_current_complete_account_owned_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__, EvidenceArtifact.__table__, GitHubUserIdentity.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        principal = Principal(subject="github-pr-user", display_name="GitHub PR User", role="Admin")
        now = datetime.now(timezone.utc)
        card_titles = ["Code Review Queue", "My PRs", "Review Requests"]
        github_account_hash = hashlib.sha256(b"github-user:777").hexdigest()
        github_other_hash = hashlib.sha256(b"github-user:42").hexdigest()
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="github-pr-user", subject=principal.subject, email="pr-user@example.test", display_name=principal.display_name, role="Admin"),
                    Workspace(id="github-pr-workspace", name="GitHub PR Workspace", slug="github-pr-workspace"),
                ])
                db.flush()
                db.add_all([
                    WorkspaceMembership(id="github-pr-membership", workspace_id="github-pr-workspace", user_id="github-pr-user", role="Admin"),
                    Project(id="github-pr-project", workspace_id="github-pr-workspace", name="GitHub PR Project", slug="github-pr-project"),
                ])
                db.flush()
                db.add_all([
                    IntegrationConnection(
                        id="github-pr-connection", workspace_id="github-pr-workspace", project_id="github-pr-project",
                        created_by="github-pr-user", provider="github", external_account_id="777", external_account_name="github-user",
                        auth_type="personal_access_token", credential_ciphertext="encrypted-test-credential", status="connected",
                    ),
                    IntegrationResource(
                        id="github-pr-resource", connection_id="github-pr-connection", resource_type="repository",
                        external_id="example/engos", name="example/engos", url="https://github.com/example/engos", selected=True, metadata_json={"repository_id": 123},
                    ),
                    IntegrationSyncRun(
                        id="github-pr-sync", connection_id="github-pr-connection", status="completed",
                        started_at=now - timedelta(minutes=2), completed_at=now,
                    ),
                    IntegrationConnection(
                        id="gitlab-mr-connection", workspace_id="github-pr-workspace", project_id="github-pr-project",
                        created_by="github-pr-user", provider="gitlab_ci", external_account_id="gitlab-account",
                        auth_type="personal_access_token", credential_ciphertext="encrypted-test-credential", status="connected",
                    ),
                    IntegrationResource(
                        id="gitlab-mr-resource", connection_id="gitlab-mr-connection", resource_type="gitlab_project",
                        external_id="456", name="example/engos-gitlab", url="https://gitlab.com/example/engos-gitlab", selected=True,
                    ),
                    IntegrationSyncRun(
                        id="gitlab-mr-sync", connection_id="gitlab-mr-connection", status="completed",
                        started_at=now - timedelta(minutes=2), completed_at=now,
                    ),
                ])
                db.flush()
                db.add_all([
                    SourceRecord(
                        id="github-pr-marker", workspace_id="github-pr-workspace", project_id="github-pr-project",
                        connection_id="github-pr-connection", resource_id="github-pr-resource", object_type="github_pull_request_sync",
                        external_id="example/engos", title="GitHub pull-request inventory sync",
                        payload={
                            "source": "github", "status": "completed", "pull_request_ids": ["9001"],
                            "pull_request_inventory_complete": True, "records_seen": 1, "pages_fetched": 1, "has_more": False,
                        },
                        source_created_at=now, source_updated_at=now, ingested_at=now,
                    ),
                    SourceRecord(
                        id="github-pr-record", workspace_id="github-pr-workspace", project_id="github-pr-project",
                        connection_id="github-pr-connection", resource_id="github-pr-resource", object_type="pull_request",
                        external_id="9001", title="Review the access-control change", external_url="https://github.com/example/engos/pull/17",
                        payload={
                            "source": "github", "number": 17, "state": "open", "draft": False, "merged_at": None,
                            "author": "another-user", "author_identity_hash": github_other_hash,
                            "assignee_identity_hashes": [github_account_hash],
                            "requested_reviewer_identity_hashes": [github_account_hash],
                            "review_inventory_complete": True,
                            "review_decisions": [{
                                "reviewer_identity_hash": github_account_hash,
                                "state": "CHANGES_REQUESTED",
                                "submitted_at": now.isoformat(),
                            }],
                        },
                        source_created_at=now - timedelta(hours=1), source_updated_at=now - timedelta(minutes=1), ingested_at=now,
                    ),
                    SourceRecord(
                        id="gitlab-mr-marker", workspace_id="github-pr-workspace", project_id="github-pr-project",
                        connection_id="gitlab-mr-connection", resource_id="gitlab-mr-resource", object_type="gitlab_merge_request_sync",
                        external_id="456", title="GitLab merge-request inventory sync",
                        payload={
                            "source": "gitlab", "status": "completed", "merge_request_ids": ["45601"],
                            "merge_request_inventory_complete": True, "records_seen": 1, "pages_fetched": 1, "has_more": False,
                        },
                        source_created_at=now, source_updated_at=now, ingested_at=now,
                    ),
                    SourceRecord(
                        id="gitlab-mr-record", workspace_id="github-pr-workspace", project_id="github-pr-project",
                        connection_id="gitlab-mr-connection", resource_id="gitlab-mr-resource", object_type="pull_request",
                        external_id="45601", title="Review the deployment change", external_url="https://gitlab.com/example/engos-gitlab/-/merge_requests/21",
                        payload={
                            "source": "gitlab", "iid": 21, "state": "opened", "draft": False, "merged_at": None,
                            "approval_inventory_complete": True, "approvals_required": 2, "approvals_left": 1,
                        },
                        source_created_at=now - timedelta(hours=1), source_updated_at=now - timedelta(minutes=1), ingested_at=now,
                    ),
                ])
                db.flush()

                project_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=card_titles,
                    ),
                    principal,
                    db,
                )
                workspace_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id=None, workspace_id="github-pr-workspace", view="development", role="Admin", card_titles=card_titles,
                    ),
                    principal,
                    db,
                )
                by_title = {card["title"]: card for card in project_response["cards"]}
                self.assertEqual("2", by_title["Code Review Queue"]["metric"]["value"])
                self.assertEqual("1", by_title["My PRs"]["metric"]["value"])
                self.assertEqual("authored or assigned pull requests", by_title["My PRs"]["metric"]["label"])
                self.assertEqual("1", by_title["Review Requests"]["metric"]["value"])
                self.assertIn("example/engos", str(by_title["Review Requests"]["details"]))
                self.assertIn("Your decision: Changes requested", str(by_title["Review Requests"]["details"]))
                self.assertIn("1 changes requested", str(by_title["Code Review Queue"]["details"]))
                self.assertIn("Approvals: 1/2 required; 1 remaining", str(by_title["Code Review Queue"]["details"]))
                expected_review_urls = {
                    "https://github.com/example/engos/pull/17",
                    "https://gitlab.com/example/engos-gitlab/-/merge_requests/21",
                }
                self.assertEqual(expected_review_urls, {item["url"] for item in by_title["Code Review Queue"]["review_items"]})
                self.assertEqual(["https://github.com/example/engos/pull/17"], [item["url"] for item in by_title["Review Requests"]["review_items"]])
                workspace_by_title = {card["title"]: card for card in workspace_response["cards"]}
                self.assertEqual(expected_review_urls, {item["url"] for item in workspace_by_title["Code Review Queue"]["review_items"]})
                from app.integration_api import ReviewQueuePageInput, review_queue_page
                from fastapi import HTTPException
                page1 = review_queue_page(ReviewQueuePageInput(project_id="github-pr-project", title="Code Review Queue", limit=1), principal, db)
                page2 = review_queue_page(ReviewQueuePageInput(project_id="github-pr-project", title="Code Review Queue", offset=1, limit=1, revision=page1['revision']), principal, db)
                self.assertEqual(2, page1['total'])
                self.assertEqual(expected_review_urls, {page1['items'][0]['url'], page2['items'][0]['url']})
                personal = review_queue_page(ReviewQueuePageInput(project_id="github-pr-project", title="Review Requests"), principal, db)
                self.assertEqual(1, personal['total'])
                self.assertEqual("https://github.com/example/engos/pull/17", personal['items'][0]['url'])
                my_prs = review_queue_page(ReviewQueuePageInput(project_id="github-pr-project", title="My PRs"), principal, db)
                self.assertEqual(1, my_prs['total'])
                self.assertEqual("https://github.com/example/engos/pull/17", my_prs['items'][0]['url'])
                workspace_page = review_queue_page(ReviewQueuePageInput(workspace_id="github-pr-workspace", title="Code Review Queue"), principal, db)
                self.assertEqual(expected_review_urls, {item['url'] for item in workspace_page['items']})
                with self.assertRaises(HTTPException) as changed:
                    review_queue_page(ReviewQueuePageInput(project_id="github-pr-project", title="Code Review Queue", revision='0'*64), principal, db)
                self.assertEqual(409, changed.exception.status_code)
                with self.assertRaises(HTTPException):
                    review_queue_page(ReviewQueuePageInput(project_id="github-pr-project", title="Code Review Queue"), Principal(subject='outsider',display_name='Outsider',role='Developer'), db)
                with self.assertRaises(HTTPException):
                    review_queue_page(ReviewQueuePageInput(project_id="github-pr-project", workspace_id='foreign-workspace', title="Code Review Queue"), principal, db)
                from app.integration_api import GitHubPullRequestCIInput, github_pull_request_ci
                from unittest.mock import patch
                connection = db.get(IntegrationConnection, 'github-pr-connection')
                connection.auth_type = 'github_app'; db.flush()
                app_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=card_titles),
                    principal, db,
                )
                app_cards = {card["title"]: card for card in app_response["cards"]}
                self.assertEqual("2", app_cards["Code Review Queue"]["metric"]["value"])
                for title in ("My PRs", "Review Requests"):
                    self.assertEqual("N/A", app_cards[title]["metric"]["value"])
                    self.assertIn("does not identify your personal GitHub account", str(app_cards[title]))
                    self.assertNotIn("connection created by the signed-in EngOS user", str(app_cards[title]))
                identity = GitHubUserIdentity(connection_id=connection.id, user_id="github-pr-user", provider_identity_hash=github_account_hash, authorized_repository_ids=["123"])
                db.add(identity); db.flush()
                verified_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=card_titles),
                    principal, db,
                )
                verified_cards = {card["title"]: card for card in verified_response["cards"]}
                self.assertEqual("1", verified_cards["My PRs"]["metric"]["value"])
                self.assertEqual("1", verified_cards["Review Requests"]["metric"]["value"])
                self.assertNotIn(github_account_hash, str(verified_response))
                identity.authorized_repository_ids = ["999"]; db.flush()
                unavailable_response = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=card_titles),
                    principal, db,
                )
                self.assertIn("does not cover every selected repository", str(unavailable_response))
                db.delete(identity); db.flush()
                ci_input = GitHubPullRequestCIInput(project_id='github-pr-project', source_record_id='github-pr-record')
                with patch('app.integration_api.decrypt_credentials', return_value='{"auth_type":"github_app","installation_id":"123"}'), \
                     patch('app.integration_api.credentials_for_selected_repositories', return_value={'personal_access_token': 'secret'}), \
                     patch('app.integration_api.read_pull_request_ci', return_value={'head_sha': 'a' * 40, 'checks': [], 'statuses': []}) as read_ci:
                    result = github_pull_request_ci(ci_input, principal, db)
                    self.assertEqual('a' * 40, result['head_sha'])
                    self.assertNotIn('secret', str(result))
                    self.assertEqual('example/engos', read_ci.call_args.args[1])
                    with self.assertRaises(HTTPException):
                        github_pull_request_ci(GitHubPullRequestCIInput(project_id='github-pr-project', source_record_id='gitlab-mr-record'), principal, db)
                    with self.assertRaises(HTTPException):
                        github_pull_request_ci(ci_input, Principal(subject='outsider',display_name='Outsider',role='Developer'), db)
                    resource = db.get(IntegrationResource, 'github-pr-resource')
                    resource.selected = False; db.flush()
                    with self.assertRaises(HTTPException):
                        github_pull_request_ci(ci_input, principal, db)
                    resource.selected = True; db.flush()
                    def remove_selection_during_provider_read(*_args):
                        resource.selected = False; db.flush()
                        return {'head_sha': 'a' * 40, 'checks': [], 'statuses': []}
                    read_ci.side_effect = remove_selection_during_provider_read
                    with self.assertRaises(HTTPException):
                        github_pull_request_ci(ci_input, principal, db)
                    resource.selected = True; db.flush()
                connection.auth_type = 'personal_access_token'; db.flush()
                self.assertNotIn(github_account_hash, str(project_response))
                self.assertNotIn("encrypted-test-credential", str(project_response))
                self.assertEqual(
                    ["2", "1", "1"],
                    [card["metric"]["value"] for card in workspace_response["cards"]],
                )
                from app.project_card_metrics import _current_github_security_inventory
                security_marker = SourceRecord(
                    id="github-pr-security-marker", workspace_id="github-pr-workspace", project_id="github-pr-project",
                    connection_id="github-pr-connection", resource_id="github-pr-resource",
                    object_type="github_code_scanning_alert_sync", external_id="example/engos", title="Code scanning",
                    payload={"source": "github_code_scanning", "status": "completed", "alert_ids": [],
                             "alert_inventory_complete": True, "alerts_seen": 0},
                    source_updated_at=now, ingested_at=now,
                )
                db.add(security_marker)
                github_sync = db.get(IntegrationSyncRun, "github-pr-sync")
                for state in ("queued", "running"):
                    github_sync.status = state
                    db.flush()
                    pending_release = get_live_card_metrics(
                        LiveCardMetricsInput(project_id="github-pr-project", view="release", role="Admin", card_titles=["Release Plan"]),
                        principal, db,
                    )
                    self.assertEqual("N/A", pending_release["cards"][0]["metric"]["value"])
                    self.assertIn("queued or running", pending_release["cards"][0]["description"])
                    self.assertEqual(10, pending_release["retry_after_seconds"])
                    pending_release_workspace = get_live_card_metrics(
                        LiveCardMetricsInput(workspace_id="github-pr-workspace", view="release", role="Admin", card_titles=["Release Plan"]), principal, db,
                    )
                    self.assertEqual(10, pending_release_workspace["retry_after_seconds"])
                    with patch("app.integration_api.live_card_metrics", return_value=[{"title": "Release Plan", "metric": {"value": "0", "label": "releases"}}]):
                        ready = get_live_card_metrics(
                            LiveCardMetricsInput(project_id="github-pr-project", view="release", role="Admin", card_titles=["Release Plan"]), principal, db,
                        )
                    self.assertIsNone(ready["retry_after_seconds"])
                    _, security_reason, _, _ = _current_github_security_inventory(
                        db, db.get(Project, "github-pr-project"), [security_marker], record_type="security_finding",
                        marker_type="github_code_scanning_alert_sync", ids_key="alert_ids",
                        complete_key="alert_inventory_complete", count_key="alerts_seen",
                    )
                    self.assertIn("import is in progress; wait", security_reason)
                    pending = get_live_card_metrics(
                        LiveCardMetricsInput(project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=card_titles),
                        principal, db,
                    )
                    for card in pending["cards"]:
                        self.assertEqual("N/A", card["metric"]["value"])
                        self.assertIn("import is in progress; wait", card["description"])
                        self.assertNotIn("retry onboarding", card["description"])
                github_sync.status = "completed"
                db.flush()
                db.add(Project(id="other-retry-project", workspace_id="github-pr-workspace", name="Other retry project", slug="other-retry-project"))
                db.flush()
                db.add(IntegrationConnection(id="other-retry-connection", workspace_id="github-pr-workspace", project_id="other-retry-project", created_by="github-pr-user", provider="github", external_account_id="other", auth_type="personal_access_token", credential_ciphertext="encrypted", status="connected"))
                db.flush()
                db.add_all([
                    IntegrationResource(id="other-retry-resource", connection_id="other-retry-connection", resource_type="repository", external_id="example/other", name="Other", selected=True),
                    IntegrationSyncRun(id="other-retry-run", connection_id="other-retry-connection", status="running", started_at=now),
                ])
                db.flush()
                isolated = get_live_card_metrics(
                    LiveCardMetricsInput(project_id="github-pr-project", view="release", role="Admin", card_titles=["Release Plan"]), principal, db,
                )
                self.assertEqual("N/A", isolated["cards"][0]["metric"]["value"])
                self.assertIsNone(isolated["retry_after_seconds"])
                workspace_pending = get_live_card_metrics(
                    LiveCardMetricsInput(workspace_id="github-pr-workspace", view="release", role="Admin", card_titles=["Release Plan"]), principal, db,
                )
                self.assertEqual(10, workspace_pending["retry_after_seconds"])
                db.get(IntegrationResource, "other-retry-resource").selected = False
                db.flush()
                workspace_unselected = get_live_card_metrics(
                    LiveCardMetricsInput(workspace_id="github-pr-workspace", view="release", role="Admin", card_titles=["Release Plan"]), principal, db,
                )
                self.assertIsNone(workspace_unselected["retry_after_seconds"])
                gitlab_sync = db.get(IntegrationSyncRun, "gitlab-mr-sync")
                for state in ("queued", "running"):
                    gitlab_sync.status = state; db.flush()
                    pending = get_live_card_metrics(
                        LiveCardMetricsInput(project_id="github-pr-project", view="development", role="Admin", card_titles=["Code Review Queue"]),
                        principal, db,
                    )
                    self.assertEqual("N/A", pending["cards"][0]["metric"]["value"])
                    self.assertIn("GitLab import is in progress; wait", pending["cards"][0]["description"])
                    self.assertEqual(10, pending["retry_after_seconds"])
                gitlab_sync.status = "completed"; db.flush()
                github_resource = db.get(IntegrationResource, "github-pr-resource")
                github_resource.selected = False
                db.flush()
                gitlab_only_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=["Code Review Queue"],
                    ),
                    principal,
                    db,
                )
                self.assertEqual("1", gitlab_only_response["cards"][0]["metric"]["value"])
                self.assertIn("MR !21", str(gitlab_only_response["cards"][0]["details"]))
                github_resource.selected = True
                db.flush()
                gitlab_marker = db.get(SourceRecord, "gitlab-mr-marker")
                gitlab_marker.payload = {
                    **gitlab_marker.payload,
                    "merge_request_inventory_complete": False,
                    "status": "incomplete",
                }
                db.flush()
                incomplete_gitlab_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=["Code Review Queue"],
                    ),
                    principal,
                    db,
                )
                self.assertEqual("N/A", incomplete_gitlab_response["cards"][0]["metric"]["value"])
                gitlab_marker.payload = {
                    **gitlab_marker.payload,
                    "merge_request_inventory_complete": True,
                    "status": "completed",
                }
                db.flush()
                other_account_rows = db.scalars(
                    select(SourceRecord).where(SourceRecord.project_id == "github-pr-project")
                ).all()
                for title in ("My PRs", "Review Requests"):
                    other_account_card = _metric_value(
                        db,
                        db.get(Project, "github-pr-project"),
                        title,
                        other_account_rows,
                        principal_user_id="different-engos-user",
                    )
                    self.assertEqual("N/A", other_account_card["metric"]["value"])

                pull_request_record = db.get(SourceRecord, "github-pr-record")
                pull_request_record.payload = {
                    **pull_request_record.payload,
                    "review_inventory_complete": False,
                    "review_decisions": [],
                    "review_availability_reason": "GitHub review history is unavailable.",
                }
                gitlab_record = db.get(SourceRecord, "gitlab-mr-record")
                gitlab_record.payload = {
                    **gitlab_record.payload,
                    "approval_inventory_complete": False,
                    "approval_availability_reason": "GitLab approval state is unavailable.",
                }
                db.flush()
                review_history_unavailable = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=card_titles,
                    ),
                    principal,
                    db,
                )
                unavailable_by_title = {card["title"]: card for card in review_history_unavailable["cards"]}
                self.assertEqual("2", unavailable_by_title["Code Review Queue"]["metric"]["value"])
                self.assertEqual("1", unavailable_by_title["My PRs"]["metric"]["value"])
                self.assertEqual("1", unavailable_by_title["Review Requests"]["metric"]["value"])
                self.assertIn("Review decision N/A", str(unavailable_by_title["Review Requests"]["details"]))
                self.assertIn("Approval state N/A", str(unavailable_by_title["Code Review Queue"]["details"]))

                marker = db.get(SourceRecord, "github-pr-marker")
                marker.payload = {**marker.payload, "pull_request_inventory_complete": False, "status": "incomplete"}
                db.flush()
                incomplete_response = get_live_card_metrics(
                    LiveCardMetricsInput(
                        project_id="github-pr-project", workspace_id=None, view="development", role="Admin", card_titles=card_titles,
                    ),
                    principal,
                    db,
                )
                self.assertTrue(all(card["metric"]["value"] == "N/A" for card in incomplete_response["cards"]))
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_azure_devops_pull_request_queue_uses_fresh_selected_inventory(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__, IntegrationConnection.__table__, IntegrationResource.__table__,
            IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        now = datetime.now(timezone.utc)
        repository_id = "dddddddd-dddd-dddd-dddd-dddddddddddd"
        external_id = f"{repository_id}:42"
        try:
            with Session(engine) as db:
                db.add(User(id="ado-pr-user", subject="ado-pr-user", display_name="ADO PR User", role="Admin"))
                workspace = Workspace(id="ado-pr-workspace", name="ADO PR Workspace", slug="ado-pr-workspace")
                project = Project(id="ado-pr-project", workspace_id=workspace.id, name="ADO PR Project", slug="ado-pr-project")
                db.add_all([workspace, project])
                db.flush()
                db.add(WorkspaceMembership(id='ado-pr-membership',workspace_id=workspace.id,user_id='ado-pr-user',role='Admin'))
                connection = IntegrationConnection(
                    id="ado-pr-connection", workspace_id=workspace.id, project_id=project.id,
                    created_by="ado-pr-user", provider="azure_devops", external_account_id="ado-org", external_account_name="ADO Org",
                    auth_type="personal_access_token", credential_ciphertext="encrypted-test-credential", status="connected",
                    settings={"organization_url":"https://dev.azure.com/example"},
                )
                resource = IntegrationResource(
                    id="ado-pr-resource", connection_id=connection.id, resource_type="ado_project",
                    external_id="project-guid", name="project", selected=True,
                )
                sync_run = IntegrationSyncRun(
                    id="ado-pr-sync", connection_id=connection.id, status="completed",
                    started_at=now - timedelta(minutes=2), completed_at=now,
                )
                marker = SourceRecord(
                    id="ado-pr-marker", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="ado_pull_request_sync",
                    external_id="project-guid", title="Azure DevOps pull-request inventory sync",
                    payload={
                        "source": "azure_devops", "status": "completed", "pull_request_ids": [external_id],
                        "pull_request_inventory_complete": True, "records_seen": 1, "pages_fetched": 1, "has_more": False,
                    },
                    source_created_at=now, source_updated_at=now, ingested_at=now,
                )
                pull_request = SourceRecord(
                    id="ado-pr-record", workspace_id=workspace.id, project_id=project.id,
                    connection_id=connection.id, resource_id=resource.id, object_type="pull_request",
                    external_id=external_id, title="Review access-control change",
                    external_url="https://dev.azure.com/example/project/_git/engos-api/pullrequest/42",
                    payload={
                        "source": "azure_devops", "pull_request_id": 42, "repository_id": repository_id,
                        "repository_name": "engos-api", "state": "active", "draft": False,
                        "review_inventory_complete": True,
                        "review_vote_counts": {
                            "approved": 1, "approved_with_suggestions": 0, "no_vote": 0,
                            "waiting_for_author": 0, "rejected": 0,
                        },
                    },
                    source_created_at=now - timedelta(hours=1), source_updated_at=now, ingested_at=now,
                )
                db.add_all([connection, resource, sync_run, marker, pull_request])
                db.flush()

                result = _metric_value(db, project, "Code Review Queue", [], workspace_scope_id=None)
                self.assertEqual("1", result["metric"]["value"])
                self.assertIn("ADO PR #42", str(result["details"]))
                self.assertIn("1 approved", str(result["details"]))
                self.assertEqual("https://dev.azure.com/example/project/_git/engos-api/pullrequest/42", result["review_items"][0]["url"])
                self.assertNotIn("encrypted-test-credential", str(result))
                for invalid in ('https://dev.azure.com/foreign/project/_git/engos-api/pullrequest/42',
                                'https://dev.azure.com/example/foreign/_git/engos-api/pullrequest/42'):
                    pull_request.external_url = invalid
                    db.flush()
                    self.assertIsNone(_metric_value(db, project, "Code Review Queue", [], workspace_scope_id=None)["review_items"][0]["url"])
                pull_request.external_url = "https://dev.azure.com/example/project/_git/engos-api/pullrequest/42"
                db.flush()

                from app.integration_api import AzurePullRequestEvidenceInput, azure_pull_request_evidence
                from fastapi import HTTPException
                from unittest.mock import patch
                connection.auth_type = 'oauth_authorization_code'; db.flush()
                principal = Principal(subject='ado-pr-user',display_name='ADO PR User',role='Admin')
                payload = AzurePullRequestEvidenceInput(project_id=project.id,source_record_id='ado-pr-record')
                credentials = {'organization_url':'https://dev.azure.com/example','access_token':'secret-token'}
                with patch('app.integration_api.decrypt_credentials',return_value=json.dumps(credentials)), \
                     patch('app.integration_api.refresh_credentials',return_value=credentials), \
                     patch('app.integration_api.read_azure_pull_request_evidence',return_value={'head_sha':'a'*40,'policies':[],'statuses':[]}) as read_evidence:
                    result = azure_pull_request_evidence(payload,principal,db)
                    self.assertEqual('a'*40,result['head_sha'])
                    self.assertNotIn('secret-token',str(result))
                    self.assertEqual('project-guid',read_evidence.call_args.args[2])
                    with self.assertRaises(HTTPException):
                        azure_pull_request_evidence(payload,Principal(subject='outsider',display_name='Outsider',role='Developer'),db)
                    resource.selected=False; db.flush()
                    with self.assertRaises(HTTPException):
                        azure_pull_request_evidence(payload,principal,db)
                    resource.selected=True; db.flush()
                    def remove_selection_during_provider_read(*_args):
                        resource.selected=False; db.flush()
                        return {'head_sha':'a'*40,'policies':[],'statuses':[]}
                    read_evidence.side_effect=remove_selection_during_provider_read
                    with self.assertRaises(HTTPException):
                        azure_pull_request_evidence(payload,principal,db)
                    resource.selected=True; db.flush()
                    read_evidence.side_effect=None
                    with patch('app.integration_api.refresh_credentials',return_value={**credentials,'access_token':'rotated-token'}), \
                         patch('app.integration_api.encrypt_credentials',return_value='rotated-ciphertext'):
                        rotated=azure_pull_request_evidence(payload,principal,db)
                        self.assertEqual('rotated-ciphertext',db.get(IntegrationConnection,'ado-pr-connection').credential_ciphertext)
                        self.assertNotIn('rotated-token',str(rotated))
                connection.auth_type='personal_access_token'; db.flush()

                for state in ("queued", "running"):
                    sync_run.status = state; db.flush()
                    pending = _metric_value(db, project, "Code Review Queue", [], workspace_scope_id=None)
                    self.assertEqual("N/A", pending["metric"]["value"])
                    self.assertIn("import is in progress; wait", pending["description"])
                sync_run.status = "completed"; db.flush()

                pull_request.payload = {
                    **pull_request.payload,
                    "review_inventory_complete": False,
                    "review_vote_counts": None,
                }
                db.flush()
                incomplete_review = _metric_value(db, project, "Code Review Queue", [], workspace_scope_id=None)
                self.assertEqual("1", incomplete_review["metric"]["value"])
                self.assertIn("review status n/a", str(incomplete_review["details"]).casefold())

                marker.ingested_at = now - timedelta(minutes=5)
                db.flush()
                stale_inventory = _metric_value(db, project, "Code Review Queue", [], workspace_scope_id=None)
                self.assertEqual("N/A", stale_inventory["metric"]["value"])
                self.assertIn("predates", stale_inventory["description"].casefold())

                marker.ingested_at = now
                marker.payload = {
                    **marker.payload,
                    "status": "incomplete",
                    "pull_request_inventory_complete": False,
                    "availability_reason": "Azure DevOps inventory is incomplete.",
                }
                db.flush()
                incomplete_inventory = _metric_value(db, project, "Code Review Queue", [], workspace_scope_id=None)
                self.assertEqual("N/A", incomplete_inventory["metric"]["value"])
                self.assertEqual("Azure DevOps inventory is incomplete.", incomplete_inventory["description"])

                marker.payload = {**marker.payload, "availability_reason": "Azure DevOps did not return pull requests; grant Code: Read to the PAT and retry the project sync."}
                db.flush()
                legacy_inventory = _metric_value(db, project, "Code Review Queue", [], workspace_scope_id=None)
                self.assertEqual("N/A", legacy_inventory["metric"]["value"])
                self.assertIn("Reconnect with Code: Read access", legacy_inventory["description"])
                self.assertNotIn("PAT", legacy_inventory["description"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_pipeline_definitions_requires_complete_latest_selected_inventory_and_reports_revisions(self) -> None:
        project = SimpleNamespace(id="project-1")
        now = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        definition_rows = [
            SimpleNamespace(
                object_type="pipeline_definition", external_id="project-guid:42", title="Build & Test",
                resource_id="pipeline-resource", source_updated_at=now,
                payload={"source": "azure_pipelines", "revision": 7, "queue_status": "enabled", "path": "\\CI", "definition_type": "build"},
            ),
            SimpleNamespace(
                object_type="pipeline_definition", external_id="project-guid:43", title="Release",
                resource_id="pipeline-resource", source_updated_at=now,
                payload={"source": "azure_pipelines", "revision": 3, "queue_status": "paused", "path": "\\Release", "definition_type": "build"},
            ),
            SimpleNamespace(
                object_type="pipeline_definition", external_id="project-guid:stale", title="Removed pipeline",
                resource_id="pipeline-resource", source_updated_at=now,
                payload={"source": "azure_pipelines", "revision": 1, "queue_status": "enabled"},
            ),
        ]
        marker = SimpleNamespace(
            object_type="azure_pipeline_sync", resource_id="pipeline-resource", source_updated_at=now, ingested_at=now,
            payload={"source": "azure_pipelines", "status": "completed", "definition_ids": ["project-guid:42", "project-guid:43"], "definition_inventory_complete": True, "definitions_seen": 2},
        )
        sync = SimpleNamespace(connection_id="pipeline-connection", status="completed", started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc))
        db = Mock()
        db.execute.return_value.all.return_value = [("pipeline-resource", "pipeline-connection", "azure_pipelines")]
        db.scalars.return_value.all.return_value = [sync]

        result = _metric_value(db, project, "Pipeline Definitions", [*definition_rows, marker])

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("pipeline definitions", result["metric"]["label"])
        self.assertEqual("selected_pipeline_definitions", result["provenance"]["source"])
        self.assertIn({"label": "Build & Test", "value": "revision 7 · enabled · \\CI"}, result["details"])
        self.assertNotIn("Removed pipeline", str(result))

        marker.payload["definition_inventory_complete"] = False
        incomplete = _metric_value(db, project, "Pipeline Definitions", [*definition_rows, marker])
        self.assertEqual("N/A", incomplete["metric"]["value"])
        self.assertIn("incomplete", incomplete["description"].casefold())

        marker.payload["definition_inventory_complete"] = True
        db.scalars.return_value.all.return_value = [SimpleNamespace(
            connection_id="pipeline-connection", status="failed", started_at=datetime(2026, 9, 30, 12, 1, tzinfo=timezone.utc),
        )]
        failed_sync = _metric_value(db, project, "Pipeline Definitions", [*definition_rows, marker])
        self.assertEqual("N/A", failed_sync["metric"]["value"])
        self.assertIn("latest", failed_sync["description"].casefold())

        db.scalars.return_value.all.return_value = [sync]
        sync.started_at = datetime(2026, 9, 30, 12, 1, tzinfo=timezone.utc)
        stale_inventory = _metric_value(db, project, "Pipeline Definitions", [*definition_rows, marker])
        self.assertEqual("N/A", stale_inventory["metric"]["value"])
        self.assertIn("latest", stale_inventory["description"].casefold())

        sync.started_at = datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc)
        missing_definition = _metric_value(db, project, "Pipeline Definitions", [definition_rows[0], marker])
        self.assertEqual("N/A", missing_definition["metric"]["value"])
        self.assertIn("not available as persisted", missing_definition["description"])

        marker.payload = {**marker.payload, "definition_ids": [], "definitions_seen": 0}
        empty_inventory = _metric_value(db, project, "Pipeline Definitions", [marker])
        self.assertEqual("0", empty_inventory["metric"]["value"])
        self.assertIn("No pipeline definitions returned", str(empty_inventory["details"]))

    def test_github_actions_workflows_supply_pipeline_definition_card_versions(self) -> None:
        self._assert_github_workflow_definition_card("github_actions")

    def test_managed_github_app_supplies_pipeline_definition_card_versions(self) -> None:
        self._assert_github_workflow_definition_card("github")

    def _assert_github_workflow_definition_card(self, provider: str) -> None:
        project = SimpleNamespace(id="project-1")
        updated_at = "2026-09-29T09:30:00+00:00"
        workflow = SimpleNamespace(
            object_type="pipeline_definition", external_id="example/engos:101", title="CI",
            resource_id="github-actions-resource", source_updated_at=datetime.fromisoformat(updated_at),
            payload={
                "source": "github_actions", "workflow_id": "101", "workflow_path": ".github/workflows/ci.yml",
                "workflow_state": "active", "version_updated_at": updated_at,
            },
        )
        marker = SimpleNamespace(
            object_type="github_actions_workflow_sync", resource_id="github-actions-resource",
            source_updated_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc),
            ingested_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc),
            payload={
                "source": "github_actions", "status": "completed", "workflow_ids": ["example/engos:101"],
                "workflow_inventory_complete": True, "workflows_seen": 1,
            },
        )
        sync = SimpleNamespace(
            connection_id="github-actions-connection", status="completed",
            started_at=datetime(2026, 9, 30, 11, 59, tzinfo=timezone.utc),
        )
        db = Mock()
        db.get.return_value = SimpleNamespace(external_id="example/engos", name="example/engos")
        workflow.external_url = "https://github.com/example/engos/actions/workflows/ci.yml"
        db.execute.return_value.all.return_value = [(
            "github-actions-resource", "github-actions-connection", provider,
        )]
        db.scalars.return_value.all.return_value = [sync]

        result = _metric_value(db, project, "Pipeline Definitions", [workflow, marker])

        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual("selected_pipeline_definitions", result["provenance"]["source"])
        self.assertIn({"label": "CI", "value": "updated 2026-09-29 · active · .github/workflows/ci.yml"}, result["details"])
        self.assertEqual(result["pipeline_definitions"]["items"][0]["url"], workflow.external_url)
        workflow.external_url = "https://github.com/example/engos/blob/main/.github/workflows/ci.yml"
        self.assertEqual(_metric_value(db, project, "Pipeline Definitions", [workflow, marker])["pipeline_definitions"]["items"][0]["url"], workflow.external_url)
        workflow.external_url = "https://github.com/other/repo/actions/workflows/ci.yml"
        self.assertIsNone(_metric_value(db, project, "Pipeline Definitions", [workflow, marker])["pipeline_definitions"]["items"][0]["url"])
        workflow.external_url = "https://github.com/example/engos/actions/workflows/ci.yml?redirect=evil"
        self.assertIsNone(_metric_value(db, project, "Pipeline Definitions", [workflow, marker])["pipeline_definitions"]["items"][0]["url"])

    def test_gitlab_defect_trend_uses_mapped_label_snapshots_and_rejects_stale_history(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        previous_at = datetime(2026, 9, 28, 9, 1, tzinfo=timezone.utc)
        current_at = datetime(2026, 9, 30, 12, 1, 1, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                db.add(User(id="trend-user", subject="trend-user", display_name="Trend User", role="Admin"))
                db.add(Workspace(id="trend-workspace", name="Trend Workspace", slug="trend-workspace"))
                db.flush()
                project = Project(id="trend-project", workspace_id="trend-workspace", name="Trend Project", slug="trend-project")
                connection = IntegrationConnection(
                    id="trend-connection", workspace_id="trend-workspace", project_id="trend-project",
                    created_by="trend-user", provider="gitlab_ci", external_account_id="gitlab-trend",
                    auth_type="api_token", credential_ciphertext="encrypted-test-value", status="connected",
                )
                db.add_all([project, connection])
                db.flush()
                resource = IntegrationResource(
                    id="trend-resource", connection_id=connection.id, resource_type="gitlab_project",
                    external_id="123", name="Trend GitLab Project", selected=True,
                    metadata_json={"_engos_defect_label_aliases": ["security:bug"]},
                )
                classification_fingerprint = defect_type_classification_fingerprint(resource.metadata_json)
                db.add(resource)
                db.flush()
                db.add_all([
                    IntegrationSyncRun(
                        id="trend-prior-run", connection_id=connection.id, status="completed",
                        cursor={"selected_resources": 1}, started_at=datetime(2026, 9, 28, 9, 0, tzinfo=timezone.utc),
                        completed_at=datetime(2026, 9, 28, 9, 2, tzinfo=timezone.utc),
                    ),
                    IntegrationSyncRun(
                        id="trend-current-run", connection_id=connection.id, status="completed",
                        cursor={"selected_resources": 1}, started_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc),
                        completed_at=datetime(2026, 9, 30, 12, 2, tzinfo=timezone.utc),
                    ),
                ])
                db.flush()
                db.add_all([
                    SourceRecord(
                        id="trend-work-item", workspace_id="trend-workspace", project_id="trend-project",
                        connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                        external_id="123#1", title="Private defect title must not leak",
                        payload={"source": "gitlab", "issue_type": "issue", "labels": ["Security:Bug"], "status": "opened"},
                        source_updated_at=current_at,
                    ),
                    SourceRecord(
                        id="trend-work-item-marker", workspace_id="trend-workspace", project_id="trend-project",
                        connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                        external_id="123", title="Work item inventory",
                        payload={"source": "gitlab", "status": "completed", "work_item_ids": ["123#1"], "work_item_inventory_complete": True},
                        source_updated_at=current_at,
                    ),
                    SourceRecord(
                        id="trend-prior-snapshot", workspace_id="trend-workspace", project_id="trend-project",
                        connection_id=connection.id, resource_id=resource.id, object_type="defect_inventory_snapshot",
                        external_id="trend-resource:trend-prior-run", title="Defect inventory aggregate",
                        payload={
                            "source": "gitlab", "sync_run_id": "trend-prior-run", "captured_at": previous_at.isoformat(),
                            "inventory_complete": True, "work_item_count": 3, "defect_count": 2,
                            "open_defect_count": 2, "closed_defect_count": 0,
                            "type_classification_fingerprint": classification_fingerprint,
                        },
                        source_updated_at=previous_at,
                    ),
                    SourceRecord(
                        id="trend-current-snapshot", workspace_id="trend-workspace", project_id="trend-project",
                        connection_id=connection.id, resource_id=resource.id, object_type="defect_inventory_snapshot",
                        external_id="trend-resource:trend-current-run", title="Defect inventory aggregate",
                        payload={
                            "source": "gitlab", "sync_run_id": "trend-current-run", "captured_at": current_at.isoformat(),
                            "inventory_complete": True, "work_item_count": 1, "defect_count": 1,
                            "open_defect_count": 1, "closed_defect_count": 0,
                            "type_classification_fingerprint": classification_fingerprint,
                        },
                        source_updated_at=current_at,
                    ),
                    SourceRecord(
                        id="trend-current-marker", workspace_id="trend-workspace", project_id="trend-project",
                        connection_id=connection.id, resource_id=resource.id, object_type="defect_inventory_sync",
                        external_id="123", title="Defect inventory sync",
                        payload={
                            "source": "gitlab", "sync_run_id": "trend-current-run", "status": "completed",
                            "inventory_complete": True, "snapshot_id": "trend-resource:trend-current-run",
                            "type_classification_fingerprint": classification_fingerprint,
                        },
                        source_updated_at=current_at + timedelta(seconds=1),
                    ),
                ])
                db.flush()
                rows = db.scalars(select(SourceRecord)).all()

                result = _metric_value(db, project, "Defect Trend", rows)

                self.assertEqual("-1", result["metric"]["value"])
                self.assertEqual("open defect change", result["metric"]["label"])
                self.assertEqual("selected_defect_inventory_history", result["provenance"]["source"])
                self.assertEqual(2, result["provenance"]["record_count"])
                self.assertIn({"label": "Open defects before", "value": "2"}, result["details"])
                self.assertIn({"label": "Open defects now", "value": "1"}, result["details"])
                self.assertNotIn("Private defect title", str(result))

                resource.metadata_json = {"_engos_defect_label_aliases": ["customer-impact"]}
                db.flush()
                changed_mapping = _metric_value(db, project, "Defect Trend", rows)
                self.assertEqual("N/A", changed_mapping["metric"]["value"])
                self.assertIn("mapping changed", changed_mapping["description"].casefold())

                db.add(IntegrationSyncRun(
                    id="trend-failed-newer-run", connection_id=connection.id, status="failed",
                    cursor={"selected_resources": 1}, started_at=datetime(2026, 9, 30, 13, 0, tzinfo=timezone.utc),
                    completed_at=datetime(2026, 9, 30, 13, 1, tzinfo=timezone.utc),
                ))
                db.flush()
                failed = _metric_value(db, project, "Defect Trend", rows)
                self.assertEqual("N/A", failed["metric"]["value"])
                self.assertIn("latest", failed["description"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_workspace_defect_trend_shows_per_resource_changes_without_summing(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        prior_at = datetime(2026, 9, 28, 9, 1, tzinfo=timezone.utc)
        current_at = datetime(2026, 9, 30, 12, 1, tzinfo=timezone.utc)
        try:
            with Session(engine) as db:
                db.add_all([
                    User(id="workspace-trend-user", subject="workspace-trend-user", display_name="Trend User", role="Admin"),
                    Workspace(id="workspace-trend", name="Trend Workspace", slug="workspace-trend"),
                ])
                db.flush()
                project = Project(id="workspace-trend-project", workspace_id="workspace-trend", name="Project", slug="workspace-trend-project")
                connection = IntegrationConnection(
                    id="workspace-trend-connection", workspace_id="workspace-trend", project_id=project.id,
                    created_by="workspace-trend-user", provider="jira", external_account_id="jira-workspace-trend",
                    auth_type="api_token", credential_ciphertext="encrypted-test-value", status="connected",
                )
                db.add_all([project, connection])
                db.flush()
                resources = [
                    IntegrationResource(
                        id="workspace-trend-resource-1", connection_id=connection.id, resource_type="board_project",
                        external_id="ENG-A", name="Project A", selected=True,
                        metadata_json={"_engos_defect_type_aliases": ["Customer Incident"]},
                    ),
                    IntegrationResource(id="workspace-trend-resource-2", connection_id=connection.id, resource_type="board_project", external_id="ENG-B", name="Project B", selected=True),
                ]
                db.add_all(resources)
                db.flush()
                db.add_all([
                    IntegrationSyncRun(
                        id="workspace-trend-prior-run", connection_id=connection.id, status="completed",
                        cursor={"selected_resources": 2}, started_at=datetime(2026, 9, 28, 9, 0, tzinfo=timezone.utc),
                        completed_at=datetime(2026, 9, 28, 9, 2, tzinfo=timezone.utc),
                    ),
                    IntegrationSyncRun(
                        id="workspace-trend-current-run", connection_id=connection.id, status="completed",
                        cursor={"selected_resources": 2}, started_at=datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc),
                        completed_at=datetime(2026, 9, 30, 12, 2, tzinfo=timezone.utc),
                    ),
                ])
                db.flush()
                source_rows = []
                before_counts = {resources[0].id: (2, 2), resources[1].id: (0, 0)}
                after_counts = {resources[0].id: (1, 1), resources[1].id: (0, 1)}
                for index, resource in enumerate(resources, start=1):
                    work_item_id = f"ENG-{index}"
                    issue_type = "Customer Incident" if resource.id == resources[0].id else "Bug"
                    classification_fingerprint = defect_type_classification_fingerprint(resource.metadata_json)
                    current_open, current_defects = after_counts[resource.id]
                    prior_open, prior_defects = before_counts[resource.id]
                    source_rows.extend([
                        SourceRecord(
                            id=f"workspace-trend-work-item-{index}", workspace_id="workspace-trend", project_id=project.id,
                            connection_id=connection.id, resource_id=resource.id, object_type="work_item",
                            external_id=work_item_id, title="Current defect",
                            payload={"source": "jira", "issue_type": issue_type, "status": "Open" if current_open else "Done"},
                            source_updated_at=current_at,
                        ),
                        SourceRecord(
                            id=f"workspace-trend-work-marker-{index}", workspace_id="workspace-trend", project_id=project.id,
                            connection_id=connection.id, resource_id=resource.id, object_type="work_item_sync",
                            external_id=resource.external_id, title="Work item inventory",
                            payload={
                                "source": "jira", "status": "completed", "work_item_ids": [work_item_id],
                                "work_item_inventory_complete": True,
                                "type_classification_fingerprint": classification_fingerprint,
                            },
                            source_updated_at=current_at,
                        ),
                        SourceRecord(
                            id=f"workspace-trend-prior-snapshot-{index}", workspace_id="workspace-trend", project_id=project.id,
                            connection_id=connection.id, resource_id=resource.id, object_type="defect_inventory_snapshot",
                            external_id=f"{resource.id}:workspace-trend-prior-run", title="Defect inventory aggregate",
                            payload={
                                "source": "jira", "sync_run_id": "workspace-trend-prior-run", "captured_at": prior_at.isoformat(),
                                "inventory_complete": True, "work_item_count": max(prior_defects, 1), "defect_count": prior_defects,
                                "open_defect_count": prior_open, "closed_defect_count": prior_defects - prior_open,
                                "type_classification_fingerprint": classification_fingerprint,
                            },
                            source_updated_at=prior_at,
                        ),
                        SourceRecord(
                            id=f"workspace-trend-current-snapshot-{index}", workspace_id="workspace-trend", project_id=project.id,
                            connection_id=connection.id, resource_id=resource.id, object_type="defect_inventory_snapshot",
                            external_id=f"{resource.id}:workspace-trend-current-run", title="Defect inventory aggregate",
                            payload={
                                "source": "jira", "sync_run_id": "workspace-trend-current-run", "captured_at": current_at.isoformat(),
                                "inventory_complete": True, "work_item_count": 1, "defect_count": current_defects,
                                "open_defect_count": current_open, "closed_defect_count": current_defects - current_open,
                                "type_classification_fingerprint": classification_fingerprint,
                            },
                            source_updated_at=current_at,
                        ),
                        SourceRecord(
                            id=f"workspace-trend-defect-marker-{index}", workspace_id="workspace-trend", project_id=project.id,
                            connection_id=connection.id, resource_id=resource.id, object_type="defect_inventory_sync",
                            external_id=resource.external_id, title="Defect inventory sync",
                            payload={
                                "source": "jira", "sync_run_id": "workspace-trend-current-run", "status": "completed",
                                "inventory_complete": True, "snapshot_id": f"{resource.id}:workspace-trend-current-run",
                                "type_classification_fingerprint": classification_fingerprint,
                            },
                            source_updated_at=current_at + timedelta(seconds=1),
                        ),
                    ])
                db.add_all(source_rows)
                db.flush()

                result = _workspace_metric_value(db, db.get(Workspace, "workspace-trend"), "Defect Trend")

                self.assertEqual("N/A", result["metric"]["value"])
                self.assertEqual("API-calculated per-resource trends; aggregate withheld", result["status_line"])
                self.assertEqual(4, result["provenance"]["record_count"])
                self.assertIn({"label": "Project A · open defect change", "value": "-1"}, result["details"])
                self.assertIn({"label": "Project B · open defect change", "value": "+0"}, result["details"])
                self.assertNotIn("sum", result["description"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()

    def test_work_item_schedule_cards_require_a_persisted_selected_source_inventory(self) -> None:
        project = SimpleNamespace(id="project-1")
        epic = SimpleNamespace(
            id="epic-1", object_type="work_item", external_id="ENG-EPIC-4", title="Audit reporting",
            payload={"issue_type": "Epic", "status": "In Progress", "start_date": "2026-09-01", "due_date": "2026-10-15"},
            source_created_at=None, source_updated_at=None,
        )

        for title in ("Gantt Chart", "Delivery Timeline", "Milestone Roadmap"):
            with self.subTest(title=title):
                result = _metric_value(None, project, title, [epic])
                self.assertEqual("N/A", result["metric"]["value"])
                self.assertIn("complete persisted selected-source inventory", result["description"].casefold())

    def test_gantt_does_not_treat_work_item_creation_as_planned_start(self) -> None:
        project = SimpleNamespace(id="project-1")
        created_item = SimpleNamespace(
            id="wi-created-only", object_type="work_item", external_id="ENG-102", title="Unscheduled item",
            payload={"issue_type": "Story", "status": "To Do", "due_date": "2026-10-15"},
            source_created_at=datetime(2026, 9, 1, 9, 0, tzinfo=timezone.utc), source_updated_at=None,
        )

        db = Mock()
        db.execute.return_value.all.return_value = [("schedule-resource", "jira", "schedule-connection")]
        db.scalars.return_value.all.return_value = []
        now = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)
        inventory = SimpleNamespace(
            object_type="work_item_sync", resource_id="schedule-resource", source_updated_at=now, ingested_at=now,
            payload={"source": "jira", "status": "completed", "work_item_inventory_complete": True, "work_item_ids": ["ENG-102"]},
        )
        created_item.resource_id = "schedule-resource"
        created_item.payload = {**created_item.payload, "source": "jira"}
        for title in ("Gantt Chart", "Delivery Timeline"):
            with self.subTest(title=title):
                schedule = _metric_value(db, project, title, [created_item, inventory])
                self.assertEqual("N/A", schedule["metric"]["value"])
                self.assertIn("explicit planned start and end dates", schedule["description"])

    def test_gantt_uses_explicit_dates_from_complete_gitlab_issue_inventory(self) -> None:
        project = SimpleNamespace(id="gitlab-schedule-project")
        now = datetime.now(timezone.utc)
        item = SimpleNamespace(
            id="gitlab-scheduled-item", resource_id="gitlab-schedule-resource", object_type="work_item",
            external_id="9001", title="Implement scheduled change",
            payload={
                "source": "gitlab", "issue_type": "issue", "status": "opened",
                "start_date": "2026-10-01", "due_date": "2026-10-15",
            },
            source_created_at=None, source_updated_at=now,
        )
        inventory = SimpleNamespace(
            id="gitlab-schedule-inventory", resource_id="gitlab-schedule-resource", object_type="work_item_sync",
            source_updated_at=now, ingested_at=now,
            payload={
                "source": "gitlab", "status": "completed", "work_item_inventory_complete": True,
                "work_item_ids": ["9001"],
            },
        )
        db = Mock()
        db.execute.return_value.all.return_value = [
            ("gitlab-schedule-resource", "gitlab_ci", "gitlab-schedule-connection"),
        ]
        db.scalars.return_value.all.return_value = []

        for title in ("Gantt Chart", "Delivery Timeline"):
            with self.subTest(title=title):
                result = _metric_value(db, project, title, [item, inventory])

                self.assertEqual("1", result["metric"]["value"])
                self.assertEqual(
                    [{
                        "id": "gitlab-scheduled-item", "name": "Implement scheduled change",
                        "start": "2026-10-01", "end": "2026-10-15", "progress": None, "status": "opened",
                        "dependencies": None, "type": "task",
                    }],
                    result["tasks"],
                )
                if title == "Delivery Timeline":
                    self.assertIn("do not establish a project completion forecast", result["description"])
                    self.assertIn("no completion forecast", result["status_line"].casefold())
                for status in ("In Progress", "Done", "To Do", "Unknown"):
                    item.payload = {**item.payload, "status": status}
                    task = _metric_value(db, project, title, [item, inventory])["tasks"][0]
                    self.assertIsNone(task["progress"])
                    self.assertEqual(status, task["status"])
                item.payload = {**item.payload, "status": "opened"}

    @patch("app.project_card_metrics._count", side_effect=[1, 2])
    def test_ri_conflict_cards_include_persisted_conflict_details(self, _count_mock) -> None:
        project = SimpleNamespace(id="project-1")
        db = Mock()
        db.scalars.return_value.all.return_value = [
            SimpleNamespace(severity="high", summary="Requirement A and B specify different retention periods."),
            SimpleNamespace(severity="medium", summary="Requirement C conflicts with the approved access policy."),
        ]

        result = _metric_value(db, project, "Conflict Radar", [])
        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("persisted_ri_conflicts", result["provenance"]["source"])
        self.assertEqual(
            [
                {"label": "High conflict", "value": "Requirement A and B specify different retention periods."},
                {"label": "Medium conflict", "value": "Requirement C conflicts with the approved access policy."},
            ],
            result["details"],
        )

    def test_insight_conflict_counts_do_not_claim_blast_radius_or_drift(self) -> None:
        project = SimpleNamespace(id="project-1")
        db = Mock()
        db.scalars.return_value.all.return_value = [SimpleNamespace(severity="high", summary="Saved RI conflict")]
        for title in ("Blast Radius Analysis", "Drift Report"):
            with self.subTest(title=title), patch("app.project_card_metrics._count", side_effect=[1, 1]):
                result = _metric_value(db, project, title, [])
                self.assertEqual({"value":"1", "label":"open RI conflicts"}, result["metric"])
                self.assertIn("not measured", result["description"])
                self.assertEqual("Saved RI conflict", result["details"][0]["value"])


if __name__ == "__main__":
    unittest.main()
