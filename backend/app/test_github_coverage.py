import unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
import httpx
from unittest.mock import patch
from app.github_junit import read_coverage_artifact
from app.test_github_junit import GitHubJUnitTests
from app.project_card_metrics import _metric_value


class GitHubCoverageTests(unittest.TestCase):
    def test_integration_workflow_coverage_is_imported_but_unknown_workflows_are_not(self):
        from app.integration_ingestion import _github_records, IngestedRecord
        timestamp = "2026-10-13T09:00:00Z"
        summary = {"total_lines": 96, "covered_lines": 96, "file_count": 2,
            "line_coverage_percent": 100.0, "total_branches": 48, "covered_branches": 40,
            "branch_coverage_percent": 83.33}
        artifact = IngestedRecord("artifact", "artifact-1", "Coverage", None, {
            "run_id": "7", "artifact_id": "8", "artifact_name": "engos-coverage-lcov-7-1",
            "size_bytes": 100, "expired": False})
        marker = IngestedRecord("github_actions_artifact_sync", "example/repo", "Inventory", None,
            {"artifact_inventory_complete": True})
        for name in ("EngOS Coverage", "EngOS Integration Regressions", "Other Workflow"):
            with self.subTest(name=name):
                run = {"id": 7, "name": name, "status": "completed", "conclusion": "success",
                    "head_sha": "a" * 40, "run_attempt": 1, "created_at": timestamp,
                    "updated_at": timestamp, "run_started_at": timestamp}
                with patch("app.integration_ingestion._github_actions_workflow_records", return_value=[]), \
                        patch("app.integration_ingestion._json_with_response", return_value=({"total_count": 1, "workflow_runs": [run]}, httpx.Response(200))), \
                        patch("app.integration_ingestion._github_actions_artifact_records", return_value=([artifact], marker)), \
                        patch("app.integration_ingestion.read_coverage_artifact", return_value=summary):
                    rows = _github_records(None, SimpleNamespace(external_id="example/repo"), {}, actions=True)
                reports = [row for row in rows if row.object_type == "coverage_report"]
                if name == "Other Workflow":
                    self.assertEqual([], reports)
                else:
                    self.assertEqual(1, len(reports))
                    self.assertEqual("completed", reports[0].payload["status"])
                    self.assertEqual(96, reports[0].payload["total_lines"])

    def test_one_real_lcov_report_and_token_not_forwarded(self):
        archive = GitHubJUnitTests().archive("lcov.info", b"SF:src/example.ts\nLF:10\nLH:7\nend_of_record\n")
        def handler(request):
            if request.url.host == "api.github.com":
                return httpx.Response(302, headers={"Location": "https://productionresultssa1.blob.core.windows.net/test"})
            self.assertNotIn("Authorization", request.headers)
            return httpx.Response(200, content=archive)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = read_coverage_artifact(client, "example/repo", "1", {"Authorization": "Bearer test-only"}, "lcov")
        self.assertEqual(70, result["line_coverage_percent"])
        self.assertEqual(1, result["file_count"])
        self.assertNotIn("paths", result)

    def test_latest_coverage_not_historical_sum_and_failure_does_not_fallback(self):
        now = datetime.now(timezone.utc)
        reports = []
        for run, covered, created in (("1", 9, now - timedelta(minutes=1)), ("2", 3, now)):
            reports.append(SimpleNamespace(object_type="coverage_report", resource_id="repo", external_id=run,
                source_created_at=created, source_updated_at=created, ingested_at=now,
                payload={"source": "github_actions_coverage", "status": "completed", "run_attempt": "1",
                         "run_id": run, "repository": "example/repo", "commit_sha": "a" * 40,
                         "total_lines": 10, "covered_lines": covered, "file_count": 1}))
        marker = SimpleNamespace(object_type="github_coverage_sync", resource_id="repo",
            payload={"status": "completed", "coverage_ids": ["1", "2"]})
        project = SimpleNamespace(id="test-project")
        for ordered in (reports, list(reversed(reports))):
            card = _metric_value(None, project, "Test Coverage", ordered + [marker], evidence_rows=[])
            self.assertEqual("30.0%", card["metric"]["value"])
            self.assertEqual("3 / 10", next(item["value"] for item in card["details"] if item["label"] == "Covered / total lines"))
        for state in ("pending", "failed", "invalid_report", "report_unavailable"):
            reports[-1].payload["status"] = state
            self.assertEqual("N/A", _metric_value(None, project, "Test Coverage", reports + [marker], evidence_rows=[])["metric"]["value"])
        self.assertEqual("N/A", _metric_value(None, project, "Test Coverage", [], evidence_rows=[])["metric"]["value"])

    def test_bad_or_incomplete_coverage_counts_fail_closed(self):
        from app.project_card_metrics import _current_coverage_reports
        marker = SimpleNamespace(object_type="github_coverage_sync", resource_id="repo",
            payload={"status": "incomplete", "coverage_ids": ["1"]})
        self.assertIsNotNone(_current_coverage_reports(None, SimpleNamespace(id="p"), [marker])[1])
        marker.payload["coverage_ids"] = [{}]
        self.assertIsNotNone(_current_coverage_reports(None, SimpleNamespace(id="p"), [marker])[1])
        marker.payload["status"] = "completed"
        self.assertIsNotNone(_current_coverage_reports(None, SimpleNamespace(id="p"), [marker])[1])

    def test_cobertura_and_malformed_reports(self):
        def read(content, filename, fmt):
            archive = GitHubJUnitTests().archive(filename, content)
            def handler(request):
                if request.url.host == "api.github.com":
                    return httpx.Response(302, headers={"Location": "https://productionresultssa1.blob.core.windows.net/test"})
                return httpx.Response(200, content=archive)
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                return read_coverage_artifact(client, "example/repo", "1", {}, fmt)
        self.assertEqual(75.0, read(b'<coverage lines-valid="4" lines-covered="3"/>', 'coverage.xml', 'cobertura')["line_coverage_percent"])
        for report in (b"LF:0\nLH:0\n", b"LF:1\nLH:2\n", b"LF:1\nLH:-1\n"):
            with self.assertRaises(ValueError):
                read(report, 'lcov.info', 'lcov')
        with self.assertRaises(ValueError):
            read(b"LF:1\nLH:1\n", '../lcov.info', 'lcov')
