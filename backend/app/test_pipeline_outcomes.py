"""Provider outcomes must not turn non-verdict runs into a passing gate."""
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.project_card_metrics import _development_actions_metric_value, _metric_value, _pipeline_run_outcome, _trusted_pipeline_run_url
from app.release_gate_evaluation import _release_gate_metric_value


class PipelineOutcomeTests(unittest.TestCase):
    def test_pipeline_links_match_exact_selected_provider_resource_and_run(self):
        cases = [
            ("github_actions", "example/repo", "repo", None, "https://github.com/example/repo/actions/runs/42", "example/repo"),
            ("gitlab_ci", "123", "repo", "https://gitlab.com/group/sub/repo", "https://gitlab.com/group/sub/repo/-/pipelines/42", "group/sub/repo"),
            ("azure_pipelines", "guid", "My Project", "https://dev.azure.com/org/_apis/projects/guid", "https://dev.azure.com/org/My%20Project/_build/results?buildId=42&view=results", "org/My Project"),
        ]
        for provider, resource_id, name, resource_url, url, identity in cases:
            with self.subTest(provider=provider):
                run = SimpleNamespace(external_id="42", external_url=url)
                self.assertEqual((url, identity), _trusted_pipeline_run_url(run, provider, resource_id, name, resource_url))
                self.assertEqual((None, None), _trusted_pipeline_run_url(SimpleNamespace(external_id="43", external_url=url), provider, resource_id, name, resource_url))
                self.assertEqual((None, None), _trusted_pipeline_run_url(SimpleNamespace(external_id="42", external_url=url.replace("https://", "https://attacker@")), provider, resource_id, name, resource_url))
                self.assertEqual((None, None), _trusted_pipeline_run_url(SimpleNamespace(external_id="42", external_url=url + "#fragment"), provider, resource_id, name, resource_url))
        self.assertEqual((None, None), _trusted_pipeline_run_url(SimpleNamespace(external_id="42", external_url="https://github.com/other/repo/actions/runs/42"), "github_actions", "example/repo", "repo", None))
        self.assertEqual((None, None), _trusted_pipeline_run_url(SimpleNamespace(external_id="42", external_url="https://dev.azure.com/org/My%20Project/_build/results?buildId=42&token=secret"), "azure_pipelines", "guid", "My Project", "https://dev.azure.com/org/_apis/projects/guid"))

    def test_failure_queue_excludes_cancelled_and_other_non_verdict_runs(self):
        outcomes = ("success", "failure", "cancelled", "skipped", "neutral", "stale")
        evidence = [{"provider": "github", "source_record": SimpleNamespace(
            project_id="pipeline-test", external_id=outcome,
            source_updated_at=datetime(2026, 10, 25, tzinfo=timezone.utc),
            payload={"source": "github_actions", "status": "completed", "conclusion": outcome},
        )} for outcome in outcomes]
        with patch("app.project_card_metrics.current_provider_pipeline_run_evidence", return_value=(evidence, [{"status": "current"}])):
            result = _development_actions_metric_value(
                Mock(), SimpleNamespace(id="pipeline-test", name="Test"), "Development Actions", "", "", "actions",
            )
        self.assertEqual("1", result["metric"]["value"])
        self.assertEqual(["failure"], [item["run_id"] for item in result["items"]])

    def test_explicit_non_verdict_outcomes_are_terminal_and_separate(self):
        for reported, expected in (
            ("cancelled", "cancelled"), ("canceled", "cancelled"),
            ("skipped", "skipped"), ("neutral", "neutral"), ("stale", "stale"),
        ):
            for field in ("conclusion", "result"):
                with self.subTest(reported=reported, field=field):
                    outcome = _pipeline_run_outcome({"status": "completed", field: reported})
                    self.assertEqual(expected, outcome)
                    self.assertNotIn(outcome, ("failed", "passing", "in_progress"))
        for payload in ({"status": "completed"}, {"conclusion": "future_outcome"}):
            self.assertIsNone(_pipeline_run_outcome(payload))

    def test_complete_window_partitions_outcomes_and_does_not_count_old_runs(self):
        now = datetime(2026, 10, 25, tzinfo=timezone.utc)
        outcomes = ("success", "failure", "cancelled", "skipped", "neutral", "stale")
        rows = [SimpleNamespace(
            object_type="pipeline_run", external_id=str(index), resource_id="repo", title="Test run",
            source_updated_at=now,
            payload={"source": "github_actions", "status": "completed", "conclusion": outcome, "event": "push"},
        ) for index, outcome in enumerate(outcomes)]
        marker = SimpleNamespace(
            object_type="github_actions_run_sync", external_id="test/repo", resource_id="repo",
            source_updated_at=now, ingested_at=now,
            payload={"source": "github_actions", "status": "completed", "run_ids": [row.external_id for row in rows],
                     "run_window_complete": True, "run_history_complete": True,
                     "runs_seen": len(rows), "provider_total_count": len(rows)},
        )
        rows.append(SimpleNamespace(
            object_type="pipeline_run", external_id="old", resource_id="repo", title="Old run",
            source_updated_at=now, payload={"source": "github_actions", "status": "custom_state"},
        ))
        project = SimpleNamespace(id="pipeline-test")
        labels = ("Passing runs", "Failed runs", "In-progress runs", "Cancelled runs", "Skipped runs", "Neutral runs", "Stale runs")
        for title in ("Pipeline Status", "Pipeline Health"):
            with self.subTest(title=title):
                result = _metric_value(None, project, title, [*rows, marker])
                details = {item["label"]: item["value"] for item in result["details"]}
                self.assertEqual("6", result["metric"]["value"])
                self.assertEqual(["1", "1", "0", "1", "1", "1", "1"], [details[label] for label in labels])
                self.assertIsNone(_release_gate_metric_value("pipeline_success_rate", result, "percent"))
        active = _metric_value(None, project, "Pipeline Run Status", [*rows, marker])
        self.assertEqual("0", active["metric"]["value"])

        rows[0].payload["conclusion"] = "future_outcome"
        unknown = _metric_value(None, project, "Pipeline Status", [*rows, marker])
        details = {item["label"]: item["value"] for item in unknown["details"]}
        self.assertTrue(all(details[label].startswith("N/A") for label in labels))
        self.assertEqual("N/A", _metric_value(None, project, "Pipeline Run Status", [*rows, marker])["metric"]["value"])
        marker.payload["run_window_complete"] = False
        self.assertEqual("N/A", _metric_value(None, project, "Pipeline Status", [*rows, marker])["metric"]["value"])

    def test_workflow_telemetry_requires_every_selected_inventory_and_reports_run_evidence(self):
        now = datetime(2026, 10, 25, tzinfo=timezone.utc)
        outcomes = ("success", "failure", "cancelled", "skipped")
        evidence = [{"provider":"github_actions", "resource_name":"example/repo", "title":f"Run {index}",
            "source_record":SimpleNamespace(id=f"source-{index}",project_id="pipeline-test",external_id=str(index+1),source_updated_at=now,
                payload={"source":"github_actions","status":"completed","conclusion":outcome})} for index,outcome in enumerate(outcomes)]
        inventories = [{"status":"current","resource_name":"example/repo"}]
        project = SimpleNamespace(id="pipeline-test", workspace_id="workspace-test", name="Test")
        with patch("app.project_card_metrics.current_provider_pipeline_run_evidence", return_value=(evidence,inventories)):
            result = _metric_value(Mock(), project, "Workflow Execution Telemetry", [])
        details = {item["label"]:item["value"] for item in result["details"]}
        self.assertEqual("4", result["metric"]["value"])
        self.assertEqual("50.0% · 1 failed of 2 decisive observed runs", details["Observed failure rate"])
        self.assertEqual({"success", "failure", "cancelled", "skipped"}, {row["result"] for row in result["workflow_runs"]["items"]})
        with patch("app.project_card_metrics.current_provider_pipeline_run_evidence", return_value=(evidence,[*inventories,{"status":"unavailable","reason":"Latest sync failed"}])):
            result = _metric_value(Mock(), project, "Workflow Execution Telemetry", [])
        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("Latest sync failed", result["description"])
        self.assertFalse(result.get("workflow_runs", {}).get("items"))
        evidence[0]["source_record"].payload["conclusion"] = "unknown"
        with patch("app.project_card_metrics.current_provider_pipeline_run_evidence", return_value=(evidence,inventories)):
            result = _metric_value(Mock(), project, "Workflow Execution Telemetry", [])
        self.assertTrue(next(item["value"] for item in result["details"] if item["label"] == "Observed failure rate").startswith("N/A"))
        with patch("app.project_card_metrics.current_provider_pipeline_run_evidence", return_value=([],inventories)):
            empty = _metric_value(Mock(), project, "Workflow Execution Telemetry", [])
        self.assertEqual("0", empty["metric"]["value"])
        self.assertTrue(next(item["value"] for item in empty["details"] if item["label"] == "Observed failure rate").startswith("N/A"))
        many = [dict(evidence[1], source_record=SimpleNamespace(id=f"source-{i}",project_id="pipeline-test",external_id=str(i+1),source_updated_at=now,payload={"source":"github_actions","status":"completed","conclusion":"success"})) for i in range(51)]
        with patch("app.project_card_metrics.current_provider_pipeline_run_evidence", return_value=(many,inventories)):
            bounded = _metric_value(Mock(), project, "Workflow Execution Telemetry", [])
        self.assertEqual(51, bounded["workflow_runs"]["total"])
        self.assertTrue(bounded["workflow_runs"]["truncated"])
        self.assertEqual(50, len(bounded["workflow_runs"]["items"]))

    def test_gate_requires_zero_unscored_runs_and_explicit_counts(self):
        counts = {"Passing runs": "9", "Failed runs": "1", "In-progress runs": "0",
                  "Cancelled runs": "0", "Skipped runs": "0", "Neutral runs": "0", "Stale runs": "0"}

        def value(values):
            return _release_gate_metric_value("pipeline_success_rate", {
                "details": [{"label": label, "value": count} for label, count in values.items()],
            }, "percent")

        self.assertEqual(90, value(counts))
        for label in ("In-progress runs", "Cancelled runs", "Skipped runs", "Neutral runs", "Stale runs"):
            for count in ("1", "N/A", None):
                with self.subTest(label=label, count=count):
                    self.assertIsNone(value({**counts, label: count}))
            self.assertIsNone(value({key: count for key, count in counts.items() if key != label}))
        self.assertIsNone(value({**counts, "Passing runs": "0", "Failed runs": "0"}))
