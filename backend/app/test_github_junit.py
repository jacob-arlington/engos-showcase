import io
import logging
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx

from app.github_junit import read_junit_artifact, _redact_signed_downloads
from app.project_card_metrics import CARD_METRIC_RULES, _format_quality_pass_rate, _github_junit_quality_runs, _metric_value, _workspace_evidence_metric_value, normalize_title
from app.integration_ingestion import _github_records


class GitHubJUnitTests(unittest.TestCase):
    def ingest_history(self, shard_counts, *, invalid=False, expired=False, complete=True, bad_artifact=None, expired_run=None, flaky_shards=None, timing_shards=None):
        runs = [{"id": i + 1, "name": "Tests", "status": "completed", "conclusion": "success",
                 "created_at": f"2026-10-{20-i:02d}T09:00:00Z", "updated_at": f"2026-10-{20-i:02d}T09:05:00Z"}
                for i in range(len(shard_counts))]
        artifacts = [SimpleNamespace(object_type="pipeline_artifact", external_id=f"artifact-{run['id']}-{shard}", payload={
            "artifact_name": f"junit-{shard}", "artifact_id": f"{run['id']}-{shard}",
            "run_id": str(run['id']), "size_bytes": 100, "expired": (expired and run['id'] == 1) or run['id'] == expired_run})
            for run, count in zip(runs, shard_counts) for shard in range(count)]
        def read_summary(client, repo, artifact_id, headers, **kwargs):
            if invalid or artifact_id == bad_artifact:
                raise ValueError("junit_report_invalid")
            result = {"tests": 4, "passed": 3, "failures": 1, "errors": 0, "skipped": 0}
            if flaky_shards is not None:
                result["_flaky_case_keys"] = flaky_shards.get(artifact_id)
            if timing_shards is not None:
                result["_duration_samples"] = timing_shards.get(artifact_id)
            return result
        with patch("app.integration_ingestion._github_actions_workflow_records", return_value=[]), \
             patch("app.integration_ingestion._json_with_response", return_value=(
                 {"total_count": len(runs), "workflow_runs": list(reversed(runs))}, httpx.Response(200))), \
             patch("app.integration_ingestion._github_actions_artifact_records", return_value=(
                 list(reversed(artifacts)), SimpleNamespace(object_type="github_actions_artifact_sync", payload={"artifact_inventory_complete": complete}))), \
             patch("app.integration_ingestion.read_junit_artifact", side_effect=read_summary) as read:
            records = _github_records(None, SimpleNamespace(external_id="example/repo"), {}, actions=True)
        marker = next(row for row in records if row.object_type == "github_junit_sync")
        return records, marker.payload, read.call_count

    def test_junit_timing_shards_produce_scoped_aggregates_without_case_data(self):
        records, _, _ = self.ingest_history([2], timing_shards={'1-0': [1., 2., 3., 4.], '1-1': [5., 6., 7., 8.]})
        run = next(row for row in records if row.object_type == 'test_result')
        self.assertTrue(run.payload['case_duration_complete'])
        self.assertEqual(8, run.payload['case_duration_count'])
        self.assertEqual(4.5, run.payload['case_duration_mean_seconds'])
        self.assertEqual(8., run.payload['case_duration_p95_seconds'])
        self.assertNotIn('_duration_samples', str(run.payload))
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
                title=row.title, resource_id='repo', source_updated_at=row.source_updated_at, ingested_at=now)
                for row in records if row.object_type in {'test_result', 'github_junit_sync'}]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', rows)
        self.assertEqual('4.5 sec', result['metric']['value'])
        self.assertEqual('avg test-case duration', result['metric']['label'])
        self.assertEqual('github_actions_junit_test_case_durations', result['provenance']['source'])
        self.assertIn({'label': 'P95 test-case duration', 'value': '8.0 sec'}, result['details'])

    def test_incomplete_github_junit_timing_is_not_silently_averaged(self):
        records, _, _ = self.ingest_history([2], timing_shards={'1-0': [1., 2., 3., 4.], '1-1': None})
        run = next(row for row in records if row.object_type == 'test_result')
        self.assertFalse(run.payload['case_duration_complete'])
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
                title=row.title, resource_id='repo', source_updated_at=row.source_updated_at, ingested_at=now)
                for row in records if row.object_type in {'test_result', 'github_junit_sync'}]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', rows)
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('duration', result['provenance']['reason'].lower())

    def test_newest_github_run_without_timing_does_not_use_an_older_run(self):
        records, _, _ = self.ingest_history([1, 1], timing_shards={'1-0': None, '2-0': [1., 2., 3., 4.]})
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
                title=row.title, resource_id='repo', source_updated_at=row.source_updated_at, ingested_at=now)
                for row in records if row.object_type in {'test_result', 'github_junit_sync'}]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', rows)
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('duration', result['provenance']['reason'].lower())

    def test_junit_archive_timing_samples_are_transient_and_complete(self):
        def read(xml):
            output = io.BytesIO()
            with zipfile.ZipFile(output, 'w') as archive:
                archive.writestr('report.xml', xml)
            def handler(request):
                if request.url.host == 'api.github.com':
                    return httpx.Response(302, headers={'Location':'https://productionresultssa1.blob.core.windows.net/test'})
                return httpx.Response(200, content=output.getvalue())
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                return read_junit_artifact(client, 'example/repo', '1', {}, include_timing_samples=True)
        complete = read('<testsuite><testcase name="private" time="0.2"/><testcase name="hidden" time="1.0"/></testsuite>')
        self.assertEqual([0.2, 1.0], complete['_duration_samples'])
        self.assertNotIn('private', str(complete))
        missing = read('<testsuite><testcase name="private" time="0.2"/><testcase name="hidden"/></testsuite>')
        self.assertIsNone(missing['_duration_samples'])

    def test_real_junit_zip_ingestion_populates_execution_performance(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as archive:
            archive.writestr('report.xml', '<testsuite><testcase name="private" time="0.2"/><testcase name="hidden" time="1.0"/></testsuite>')
        run = {'id': 1, 'name': 'Tests', 'status': 'completed', 'conclusion': 'success',
               'created_at': '2026-11-14T09:00:00Z', 'updated_at': '2026-11-14T09:05:00Z'}
        artifact = SimpleNamespace(object_type='pipeline_artifact', external_id='artifact-1',
                                   payload={'artifact_name': 'junit-1', 'artifact_id': '1', 'run_id': '1',
                                            'size_bytes': 100, 'expired': False})
        def handler(request):
            if request.url.host == 'api.github.com':
                return httpx.Response(302, headers={'Location':'https://productionresultssa1.blob.core.windows.net/test'})
            return httpx.Response(200, content=output.getvalue())
        with httpx.Client(transport=httpx.MockTransport(handler)) as client, \
             patch('app.integration_ingestion._github_actions_workflow_records', return_value=[]), \
             patch('app.integration_ingestion._json_with_response', return_value=({'total_count': 1, 'workflow_runs': [run]}, httpx.Response(200))), \
             patch('app.integration_ingestion._github_actions_artifact_records', return_value=([artifact],
                   SimpleNamespace(object_type='github_actions_artifact_sync', payload={'artifact_inventory_complete': True}))):
            records = _github_records(client, SimpleNamespace(external_id='example/repo'), {}, actions=True)
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
                title=row.title, resource_id='repo', source_updated_at=row.source_updated_at, ingested_at=now)
                for row in records if row.object_type in {'test_result', 'github_junit_sync'}]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', rows)
        self.assertEqual('0.6 sec', result['metric']['value'])
        self.assertEqual(2, result['provenance']['record_count'])
        self.assertNotIn('private', str(rows))
        self.assertNotIn('hidden', str(rows))

    def test_flaky_junit_shards_deduplicate_without_storing_test_identities(self):
        duplicate, other = 'a' * 64, 'b' * 64
        records, marker, _ = self.ingest_history([2], flaky_shards={'1-0': {duplicate, other}, '1-1': {duplicate}})
        self.assertEqual('completed', marker['status'])
        run = next(row for row in records if row.object_type == 'test_result')
        self.assertEqual(2, run.payload['explicit_flaky_count'])
        self.assertTrue(run.payload['flaky_metadata_available'])
        self.assertNotIn(duplicate, str(run.payload))
        self.assertNotIn(other, str(run.payload))
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
            title=row.title, resource_id='repo', source_updated_at=row.source_updated_at, ingested_at=now)
            for row in records if row.object_type in {'test_result', 'github_junit_sync'}]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', rows)
        self.assertEqual('2', result['metric']['value'])
        self.assertEqual('github_actions_junit_retry_annotations', result['provenance']['source'])
        self.assertNotIn(duplicate, str(result))

    def test_flaky_junit_incomplete_or_unannotated_run_is_not_zero(self):
        for shards in ({'1-0': {'a' * 64}, '1-1': None}, {'1-0': set(), '1-1': set()}):
            records, _, _ = self.ingest_history([2], flaky_shards=shards)
            now = datetime.now(timezone.utc)
            rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
                title=row.title, resource_id='repo', source_updated_at=row.source_updated_at, ingested_at=now)
                for row in records if row.object_type in {'test_result', 'github_junit_sync'}]
            result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', rows)
            self.assertEqual('N/A', result['metric']['value'])
            self.assertIn('not evidence of zero', result['provenance']['reason'])

    def test_flaky_junit_never_substitutes_an_older_positive_run(self):
        records, _, _ = self.ingest_history([1, 1], flaky_shards={'1-0': set(), '2-0': {'a' * 64}})
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
            title=row.title, resource_id='repo', source_updated_at=row.source_updated_at, ingested_at=now)
            for row in records if row.object_type in {'test_result', 'github_junit_sync'}]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', rows)
        self.assertEqual('N/A', result['metric']['value'])

    def test_flaky_junit_archive_deduplicates_and_handles_unidentified_cases(self):
        def read(xml):
            output = io.BytesIO()
            with zipfile.ZipFile(output, 'w') as archive:
                archive.writestr('first.xml', xml)
                archive.writestr('second.xml', xml)
            def handler(request):
                if request.url.host == 'api.github.com':
                    return httpx.Response(302, headers={'Location':'https://productionresultssa1.blob.core.windows.net/test'})
                return httpx.Response(200, content=output.getvalue())
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                return read_junit_artifact(client, 'example/repo', '1', {}, include_flaky_keys=True)
        named = read('<testsuite><testcase classname="Example" name="retry"><flakyFailure/></testcase></testsuite>')
        self.assertEqual(1, len(named['_flaky_case_keys']))
        self.assertNotIn('Example', str(named))
        anonymous = read('<testsuite><testcase><flakyFailure/></testcase></testsuite>')
        self.assertIsNone(anonymous['_flaky_case_keys'])

    def test_invalid_older_run_keeps_only_complete_newer_runs_without_crossing_gap(self):
        records, marker, calls = self.ingest_history([2, 3, 2], bad_artifact="2-1")
        self.assertEqual("completed", marker["status"])
        self.assertEqual(["example/repo#1"], marker["test_run_ids"])
        self.assertEqual(["artifact-1-1", "artifact-1-0"], marker["artifact_ids"])
        self.assertEqual(4, calls)
        self.assertTrue(marker["history_truncated"])
        self.assertEqual("2", marker["history_boundary"]["run_id"])
        result = next(row for row in records if row.object_type == "test_result")
        self.assertEqual(8, result.payload["tests"])
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id,
            payload=row.payload, title=row.title, resource_id="repo", source_updated_at=row.source_updated_at,
            ingested_at=now) for row in records if row.object_type in {"test_result", "github_junit_sync"}]
        quality = _metric_value(None, SimpleNamespace(id="test-project"), "Quality Trends", rows)
        details = {item["label"]: item["value"] for item in quality["details"]}
        self.assertEqual("75.0%", quality["metric"]["value"])
        self.assertTrue(details["Prior pipeline run pass rate"].startswith("N/A"))

    def test_invalid_newest_shard_never_falls_back_or_retains_partial_totals(self):
        records, marker, calls = self.ingest_history([3, 2], bad_artifact="1-1")
        self.assertEqual("incomplete", marker["status"])
        self.assertEqual([], marker["test_run_ids"])
        self.assertEqual([], marker["artifact_ids"])
        self.assertEqual(2, calls)
        self.assertFalse(any(row.object_type == "test_result" for row in records))

    def test_expired_older_run_stops_history_without_invalidating_newer_counts(self):
        _, marker, calls = self.ingest_history([2, 2, 2], expired_run=2)
        self.assertEqual("completed", marker["status"])
        self.assertEqual(["example/repo#1"], marker["test_run_ids"])
        self.assertEqual(2, calls)
        self.assertTrue(marker["history_truncated"])

    def test_history_boundary_is_disclosed_and_cannot_include_runs_across_the_gap(self):
        records, payload, _ = self.ingest_history([2, 2, 2], bad_artifact="3-1")
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id,
            payload=row.payload, title=row.title, resource_id="repo", source_updated_at=row.source_updated_at,
            ingested_at=now) for row in records if row.object_type in {"test_result", "github_junit_sync"}]
        project = SimpleNamespace(id="test-project", name="Test Project")
        quality = _metric_value(None, project, "Quality Trends", rows)
        self.assertEqual("75.0%", quality["metric"]["value"])
        details = {item["label"]: item["value"] for item in quality["details"]}
        self.assertIn("unavailable older run", details["JUnit history scope"])
        self.assertEqual("75.0%", details["Prior pipeline run pass rate"])
        execution = _metric_value(None, project, "Test Execution", rows)
        self.assertEqual("2", execution["metric"]["value"])
        self.assertEqual("github_actions_junit_test_run_summaries", execution["provenance"]["source"])
        self.assertIn("GitHub Actions JUnit", execution["provenance"]["formula"])
        self.assertIn({"label": "Passed", "value": "6"}, execution["details"])
        self.assertIn({"label": "Failed", "value": "2"}, execution["details"])
        self.assertIn({"label": "Skipped", "value": "0"}, execution["details"])
        self.assertTrue(any(item["label"] == "JUnit history scope" and "unavailable older run" in item["value"]
                            for item in execution["details"]))
        db = Mock()
        db.scalars.return_value.all.return_value = [project]
        parsed_runs, error = _github_junit_quality_runs(None, project, rows)
        self.assertIsNone(error)
        with patch("app.project_card_metrics._live_source_rows", return_value=rows), \
             patch("app.project_card_metrics._github_junit_quality_runs", return_value=(parsed_runs, None)), \
             patch("app.project_card_metrics._current_testrail_quality_runs", return_value=([], None)):
            workspace = _workspace_evidence_metric_value(db, SimpleNamespace(id="workspace"), "Quality Trends",
                *CARD_METRIC_RULES[normalize_title("Quality Trends")])
        self.assertEqual("75.0%", workspace["metric"]["value"])
        self.assertTrue(any(item["label"] == "Projects with limited GitHub JUnit history" for item in workspace["details"]))
        for bad_time in ("not-a-date", "2027-01-01T00:00:00Z"):
            payload["history_boundary"]["completed_at"] = bad_time
            self.assertEqual("N/A", _metric_value(None, project, "Quality Trends", rows)["metric"]["value"])

    def test_bounded_history_keeps_complete_newest_runs_instead_of_failing_after_ten_artifacts(self):
        records, marker, calls = self.ingest_history([2] * 7)
        self.assertEqual("completed", marker["status"])
        self.assertTrue(marker["history_truncated"])
        self.assertEqual(10, calls)
        self.assertEqual([f"example/repo#{i}" for i in range(1, 6)], marker["test_run_ids"])
        results = [row.payload for row in records if row.object_type == "test_result"]
        self.assertEqual(5, len(results))
        self.assertTrue(all(row["tests"] == 8 and row["passed"] == 6 for row in results))

    def test_automated_execution_identifies_mixed_github_and_azure_runs(self):
        records, _, _ = self.ingest_history([1])
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id,
            payload=row.payload, title=row.title, resource_id="repo", source_updated_at=row.source_updated_at,
            ingested_at=now) for row in records if row.object_type in {"test_result", "github_junit_sync"}]
        rows.extend([
            SimpleNamespace(object_type="azure_pipeline_sync", external_id="azure-project", resource_id="azure",
                source_updated_at=now, payload={"source": "azure_pipelines", "status": "completed", "test_run_ids": ["301"],
                                                "test_run_inventory_complete": True, "test_run_inventory_validation_version": 1}),
            SimpleNamespace(object_type="test_result", external_id="301", resource_id="azure", title="Azure test run",
                source_updated_at=now, payload={"source": "azure_pipelines", "state": "completed", "automated": True,
                    "tests": 3, "passed": 2, "failed": 1}),
        ])
        result = _metric_value(None, SimpleNamespace(id="test-project"), "Automated Execution", rows)
        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("selected_azure_pipelines_and_github_actions_junit_test_runs", result["provenance"]["source"])
        self.assertIn({"label": "Latest run", "value": "Azure test run"}, result["details"])

    def test_history_budget_never_includes_half_a_sharded_run(self):
        _, marker, calls = self.ingest_history([3] * 4)
        self.assertEqual("completed", marker["status"])
        self.assertEqual(9, calls)
        self.assertEqual(3, len(marker["test_run_ids"]))
        self.assertTrue(marker["history_truncated"])

    def test_oversized_latest_run_is_not_skipped_for_an_older_success(self):
        _, marker, calls = self.ingest_history([11, 1])
        self.assertEqual("incomplete", marker["status"])
        self.assertEqual([], marker["test_run_ids"])
        self.assertEqual(0, calls)

    def test_selected_invalid_expired_or_incomplete_inventory_stays_unavailable(self):
        for options in ({"invalid": True}, {"expired": True}, {"complete": False}):
            with self.subTest(options=options):
                _, marker, _ = self.ingest_history([2, 2], **options)
                self.assertEqual("incomplete", marker["status"])

    def test_distinct_runs_are_ordered_and_compared_not_merged(self):
        now = datetime.now(timezone.utc)
        rows = []
        for run_id, passed, completed in (("1", 3, now - timedelta(minutes=1)), ("2", 4, now)):
            rows.append(SimpleNamespace(object_type="test_result", external_id=f"example/repo#{run_id}",
                resource_id="repo", source_updated_at=completed, ingested_at=now,
                payload={"source": "github_actions", "state": "completed", "summary_complete": True,
                         "tests": 4, "passed": passed, "failures": 4 - passed, "errors": 0, "skipped": 0}))
        marker = SimpleNamespace(object_type="github_junit_sync", resource_id="repo", source_updated_at=now,
            payload={"status": "completed", "test_run_ids": [row.external_id for row in rows]})
        for ordered in (rows, list(reversed(rows))):
            result = _metric_value(None, SimpleNamespace(id="test-project"), "Quality Trends", ordered + [marker])
            details = {item["label"]: item["value"] for item in result["details"]}
            self.assertEqual("100.0%", result["metric"]["value"])
            self.assertEqual("4 / 4", details["Latest run passed / total"])
            self.assertEqual("75.0%", details["Prior pipeline run pass rate"])
            self.assertEqual("+25.0 percentage points", details["Change vs prior pipeline run"])
            self.assertIn("Newest whole runs", details["JUnit history scope"])
            self.assertIn("GitHub Actions JUnit", result["description"])

    def test_empty_successful_inventory_explains_missing_junit_without_claiming_sync_failed(self):
        now = datetime.now(timezone.utc)
        marker = SimpleNamespace(object_type="github_junit_sync", resource_id="repo", source_updated_at=now,
            payload={"status": "completed", "test_run_ids": []})
        project = SimpleNamespace(id="test-project")
        for title in ("Recent Executions", "Automated Execution"):
            result = _metric_value(None, project, title, [marker])
            self.assertEqual("N/A", result["metric"]["value"])
            self.assertIn("found no usable JUnit reports", result["description"])
            self.assertNotIn("sync again", result["description"])
        upload = SimpleNamespace(kind="test_result", artifact_format="junit", file_name="local.xml", created_at=now,
            summary_json={"tests": 4, "passed": 3, "failures": 1, "errors": 0, "skipped": 0})
        uploaded = _metric_value(None, project, "Recent Executions", [marker], [upload])
        self.assertEqual("1", uploaded["metric"]["value"])
        self.assertEqual("ingested_junit_reports", uploaded["provenance"]["source"])
        marker.payload["status"] = "incomplete"
        result = _metric_value(None, project, "Recent Executions", [marker])
        self.assertIn("unavailable or incomplete", result["description"])

    def test_nearly_perfect_junit_run_is_not_displayed_as_all_passing(self):
        now = datetime.now(timezone.utc)
        rows = []
        for run_id, passed, total, completed in (("1", 2074, 2075, now - timedelta(minutes=1)), ("2", 2076, 2077, now)):
            rows.append(SimpleNamespace(object_type="test_result", external_id=f"example/repo#{run_id}",
                resource_id="repo", source_updated_at=completed, ingested_at=now,
                payload={"source": "github_actions", "state": "completed", "summary_complete": True,
                         "tests": total, "passed": passed, "failures": total - passed, "errors": 0, "skipped": 0}))
        marker = SimpleNamespace(object_type="github_junit_sync", resource_id="repo", source_updated_at=now,
            payload={"status": "completed", "test_run_ids": [row.external_id for row in rows]})
        result = _metric_value(None, SimpleNamespace(id="test-project"), "Quality Trends", rows + [marker])
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertEqual("99.95%", result["metric"]["value"])
        self.assertEqual("99.95%", details["Prior pipeline run pass rate"])
        self.assertIn("99.95% (2076/2077)", details["Recent run history (oldest first)"])
        self.assertEqual("100.0%", _format_quality_pass_rate(2077, 2077))
        self.assertEqual("0.0%", _format_quality_pass_rate(0, 100000))
        self.assertEqual("0.001%", _format_quality_pass_rate(1, 100000))
        self.assertEqual("99.999%", _format_quality_pass_rate(99999, 100000))

    def archive(self, filename="results.xml", xml=b'<testsuite><testcase/><testcase><failure/></testcase><testcase><skipped/></testcase></testsuite>'):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr(filename, xml)
        return output.getvalue()

    def test_archive_counts_and_token_never_forwarded(self):
        def handler(request):
            if request.url.host == "api.github.com":
                self.assertEqual("Bearer test-only", request.headers["Authorization"])
                return httpx.Response(302, headers={"Location": "https://productionresultssa1.blob.core.windows.net/test?sig=test-only"})
            self.assertNotIn("Authorization", request.headers)
            return httpx.Response(200, content=self.archive())
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = read_junit_artifact(client, "example/repo", "1", {"Authorization": "Bearer test-only"})
        self.assertEqual({"tests": 3, "passed": 1, "failures": 1, "errors": 0, "skipped": 1}, result)
        self.assertNotIn("test_cases", result)

    def test_junit_archive_can_contain_bounded_diagnostics_but_needs_a_report(self):
        def fetch(entries):
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as archive:
                for path, data in entries:
                    archive.writestr(path, data)
            def handler(request):
                if request.url.host == "api.github.com":
                    return httpx.Response(302, headers={"Location": "https://productionresultssa1.blob.core.windows.net/test"})
                return httpx.Response(200, content=output.getvalue())
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                return read_junit_artifact(client, "example/repo", "1", {})
        xml = b'<testsuite><testcase/><testcase><failure/></testcase></testsuite>'
        self.assertEqual(2, fetch([('results.xml', xml), ('rendered-catalog.json', b'{}'), ('screen.png', b'diagnostic')])['tests'])
        with self.assertRaises(ValueError):
            fetch([('screen.png', b'diagnostic')])
        with self.assertRaises(ValueError):
            fetch([('results.xml', xml), ('../unsafe.png', b'diagnostic')])

    def test_signed_url_is_redacted_from_http_logs(self):
        record = logging.LogRecord("httpx", logging.INFO, "test", 1, "%s", (
            "HTTP GET https://productionresultssa1.blob.core.windows.net/test?sig=secret",), None)
        _redact_signed_downloads(record)
        self.assertNotIn("secret", record.getMessage())
        sbom_record = logging.LogRecord("httpx", logging.INFO, "test", 1, "%s", (
            "HTTP GET https://dgpproduction.blob.core.windows.net/test?sig=sbom-secret",), None)
        _redact_signed_downloads(sbom_record)
        self.assertNotIn("sbom-secret", sbom_record.getMessage())

    def test_unsafe_redirect_and_archive_entries_rejected(self):
        for location, content in (
            ("https://evil.example/test", self.archive()),
            ("https://productionresultssa1.blob.core.windows.net/test", self.archive("../results.xml")),
            ("https://productionresultssa1.blob.core.windows.net/test", self.archive(xml=b'<!DOCTYPE testsuite><testsuite><testcase/></testsuite>')),
        ):
            def handler(request):
                if request.url.host == "api.github.com":
                    return httpx.Response(302, headers={"Location": location})
                return httpx.Response(200, content=content)
            with httpx.Client(transport=httpx.MockTransport(handler)) as client, self.assertRaises(ValueError):
                read_junit_artifact(client, "example/repo", "1", {})

    def test_quality_uses_test_counts_and_rejects_incomplete_or_stale_inventory(self):
        now = datetime.now(timezone.utc)
        report = SimpleNamespace(object_type="test_result", external_id="example/repo#1", resource_id="repo",
            source_updated_at=now, ingested_at=now, payload={"source": "github_actions", "state": "completed",
                "summary_complete": True, "tests": 4, "passed": 3, "failures": 1, "errors": 0, "skipped": 0})
        marker = SimpleNamespace(object_type="github_junit_sync", resource_id="repo", source_updated_at=now,
            ingested_at=now, payload={"status": "completed", "test_run_ids": [report.external_id]})
        project = SimpleNamespace(id="test-project")
        result = _metric_value(None, project, "Quality Trends", [report, marker])
        self.assertEqual("75.0%", result["metric"]["value"])
        self.assertEqual("github_actions_junit_test_run_summaries", result["provenance"]["source"])
        marker.payload["status"] = "incomplete"
        self.assertEqual("N/A", _metric_value(None, project, "Quality Trends", [report, marker])["metric"]["value"])
        marker.payload["status"] = "completed"
        report.ingested_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
        self.assertEqual("N/A", _metric_value(None, project, "Quality Trends", [report, marker])["metric"]["value"])
