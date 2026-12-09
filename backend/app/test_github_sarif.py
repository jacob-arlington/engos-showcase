import io
import json
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch
import httpx
from app.github_junit import read_sarif_artifact
from app.project_card_metrics import _github_sarif_automated_scanning, _github_sarif_metric_value, _metric_value


class GitHubSarifTests(unittest.TestCase):
    def test_automated_scanning_uses_current_ci_sarif_when_code_scanning_unavailable(self):
        now = datetime.now(timezone.utc)
        valid_summary = {'findings_total': 0, 'suppressed_findings': 0,
                         'by_severity': {'critical': 0, 'high': 0, 'medium': 0, 'low': 0}}
        complete = SimpleNamespace(object_type='sarif_scan', external_id='complete', resource_id='repo',
            source_created_at=now, source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'run_id': '2', 'run_attempt': '1',
                     'repository': 'example/repo', 'summary': valid_summary})
        missing = SimpleNamespace(object_type='sarif_scan', external_id='missing', resource_id='repo',
            source_created_at=now.replace(year=now.year-1), source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'report_unavailable', 'run_id': '1', 'run_attempt': '1'})
        marker = SimpleNamespace(object_type='github_sarif_sync', external_id='repo', resource_id='repo',
            source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': ['complete', 'missing'],
                     'sarif_inventory_complete': True, 'scans_seen': 2})
        code_marker = SimpleNamespace(object_type='github_code_scanning_analysis_sync', external_id='repo', resource_id='repo',
            source_updated_at=now, ingested_at=now, payload={'source': 'github_code_scanning', 'status': 'unavailable'})
        rows = [marker, code_marker, complete, missing]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Automated Scanning', rows)
        self.assertEqual('1', result['metric']['value'])
        self.assertEqual('github_actions_sarif_completed_reports', result['provenance']['source'])
        self.assertIn({'label': 'Completed / observed attempts', 'value': '1 / 2'}, result['details'])
        self.assertIn({'label': 'Attempts without usable reports', 'value': '1'}, result['details'])
        self.assertIn('not GitHub Code Scanning', result['description'])
        complete.payload['status'] = 'pending'
        result = _metric_value(None, SimpleNamespace(id='project'), 'Automated Scanning', rows)
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('pending', result['provenance']['reason'])
        complete.payload['status'] = 'completed'
        complete.payload['summary'] = {'findings_total': 1}
        result = _metric_value(None, SimpleNamespace(id='project'), 'Automated Scanning', rows)
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('invalid summary', result['provenance']['reason'])

    def test_automated_scanning_withholds_missing_or_unvalidated_sarif_inventory(self):
        now = datetime.now(timezone.utc)
        marker = SimpleNamespace(object_type='github_sarif_sync', external_id='repo', resource_id='repo',
            source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': ['missing'],
                     'sarif_inventory_complete': True, 'scans_seen': 1})
        result = _metric_value(None, SimpleNamespace(id='project'), 'Automated Scanning', [marker])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('not persisted', result['provenance']['reason'])
        marker.payload.pop('sarif_inventory_complete')
        result = _metric_value(None, SimpleNamespace(id='project'), 'Automated Scanning', [marker])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('incomplete', result['provenance']['reason'])

    def test_ci_sarif_requires_every_selected_repository_and_a_current_sync(self):
        now = datetime.now(timezone.utc)
        marker = SimpleNamespace(object_type='github_sarif_sync', external_id='repo', resource_id='repo',
            connection_id='connection', source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': [],
                     'sarif_inventory_complete': True, 'scans_seen': 0})
        db = Mock()
        db.execute.return_value.all.return_value = [('repo', 'connection'), ('other-repo', 'other-connection')]
        result = _github_sarif_automated_scanning(db, SimpleNamespace(id='project'), 'Automated Scanning', [marker])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('no Actions SARIF inventory', result['provenance']['reason'])
        result = _github_sarif_metric_value(db, SimpleNamespace(id='project'), 'SAST Results', [marker])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('no Actions SARIF inventory', result['provenance']['reason'])
        db.execute.return_value.all.return_value = [('repo', 'connection')]
        db.scalars.return_value.all.return_value = [SimpleNamespace(connection_id='connection', status='completed',
                                                                  started_at=now + timedelta(minutes=1))]
        result = _github_sarif_automated_scanning(db, SimpleNamespace(id='project'), 'Automated Scanning', [marker])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('no matching current', result['provenance']['reason'])
        result = _github_sarif_metric_value(db, SimpleNamespace(id='project'), 'SAST Results', [marker])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('no matching current', result['provenance']['reason'])

    def test_scan_details_order_sqlite_utc_timestamps_before_attempt_ids(self):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        summary = {'findings_total': 0, 'suppressed_findings': 0,
                   'by_severity': {'critical': 0, 'high': 0, 'medium': 0, 'low': 0}}
        recent = SimpleNamespace(object_type='sarif_scan', external_id='a-recent', resource_id='repo',
            source_created_at=now, source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'run_attempt': '1', 'summary': summary})
        old = SimpleNamespace(object_type='sarif_scan', external_id='z-old', resource_id='repo',
            source_created_at=now-timedelta(days=1), source_updated_at=now-timedelta(days=1), ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'report_unavailable', 'run_attempt': '1'})
        marker = SimpleNamespace(object_type='github_sarif_sync', resource_id='repo', source_updated_at=now, ingested_at=now,
                                 payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': ['a-recent', 'z-old'], 'sarif_inventory_complete': True, 'scans_seen': 2})
        card = _metric_value(None, SimpleNamespace(id='project'), 'Security Scan Results', [marker, old, recent])
        self.assertEqual('0', card['metric']['value'])

    def test_ci_sarif_zip_import_populates_automated_scanning(self):
        from app.integration_ingestion import _github_records
        document = {'version': '2.1.0', 'runs': [{'tool': {'driver': {'name': 'Semgrep OSS'}},
                                                  'results': [], 'invocations': [{'executionSuccessful': True}]}]}
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as zipped:
            zipped.writestr('semgrep.sarif', json.dumps(document))
        def handler(request):
            if request.url.host == 'api.github.com':
                return httpx.Response(302, headers={'location': 'https://productionresultssa1.blob.core.windows.net/report?sig=test'})
            self.assertNotIn('Authorization', request.headers)
            return httpx.Response(200, content=archive.getvalue())
        run = {'id': 1, 'name': 'EngOS Semgrep', 'status': 'completed', 'conclusion': 'success',
               'run_attempt': 1, 'head_sha': 'a' * 40, 'created_at': '2026-11-14T09:00:00Z',
               'updated_at': '2026-11-14T09:05:00Z'}
        artifact = SimpleNamespace(object_type='pipeline_artifact', external_id='artifact-1',
            payload={'artifact_name': 'engos-sarif-1-1', 'artifact_id': '1', 'run_id': '1', 'expired': False})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client, \
             patch('app.integration_ingestion._github_actions_workflow_records', return_value=[]), \
             patch('app.integration_ingestion._json_with_response', return_value=({'total_count': 1, 'workflow_runs': [run]}, httpx.Response(200))), \
             patch('app.integration_ingestion._github_actions_artifact_records', return_value=([artifact],
                   SimpleNamespace(object_type='github_actions_artifact_sync', payload={'artifact_inventory_complete': True}))):
            records = _github_records(client, SimpleNamespace(external_id='example/repo'), {}, actions=True)
        now = datetime.now(timezone.utc)
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id, payload=row.payload,
                title=row.title, resource_id='repo', source_created_at=row.source_created_at,
                source_updated_at=row.source_updated_at, ingested_at=now)
                for row in records if row.object_type in {'sarif_scan', 'github_sarif_sync'}]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Automated Scanning', rows)
        self.assertEqual('1', result['metric']['value'])
        self.assertEqual('github_actions_sarif_completed_reports', result['provenance']['source'])

    def test_bounded_private_download_and_failed_scan_rejection(self):
        document = {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "Semgrep OSS"}},
            "results": [], "invocations": [{"executionSuccessful": True}]}]}
        for failed in (False, True):
            document["runs"][0]["invocations"][0]["executionSuccessful"] = not failed
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("semgrep.sarif", json.dumps(document))
            def handler(request):
                if request.url.host == "api.github.com":
                    return httpx.Response(302, headers={"location": "https://productionresultssa1.blob.core.windows.net/report?sig=test"})
                self.assertNotIn("Authorization", request.headers)
                return httpx.Response(200, content=archive.getvalue())
            with httpx.Client(transport=httpx.MockTransport(handler), headers={"Authorization": "Bearer test"}) as client:
                if failed:
                    with self.assertRaises(ValueError):
                        read_sarif_artifact(client, "example/repo", "1", {})
                else:
                    self.assertEqual(0, read_sarif_artifact(client, "example/repo", "1", {})["findings_total"])

    def test_pending_failed_repeat_and_missing_results_never_reuse_old_zero(self):
        now = datetime.now(timezone.utc)
        scan = SimpleNamespace(object_type="sarif_scan", external_id="sarif:repo#1:1", resource_id="repo",
            source_created_at=now, source_updated_at=now, ingested_at=now, payload={"source": "github_actions_sarif", "status": "completed",
                "run_id": "1", "run_attempt": "1", "commit_sha": "a" * 40, "repository": "example/repo",
                "summary": {"findings_total": 0, "suppressed_findings": 0, "by_severity": {"critical": 0, "high": 0, "medium": 0, "low": 0}}})
        marker = SimpleNamespace(object_type="github_sarif_sync", resource_id="repo", source_updated_at=now, ingested_at=now,
            payload={"source": "github_actions_sarif", "status": "completed", "scan_ids": [scan.external_id], "sarif_inventory_complete": True, "scans_seen": 1})
        for _ in range(2):
            card = _metric_value(None, SimpleNamespace(id="test"), "Security Scan Results", [scan, marker])
            self.assertEqual("0", card["metric"]["value"])
            self.assertEqual("github_actions_sarif", card["provenance"]["source"])
        for state in ("pending", "failed", "invalid_report", "report_unavailable"):
            scan.payload["status"] = state
            self.assertEqual("N/A", _metric_value(None, SimpleNamespace(id="test"), "Security Scan Results", [scan, marker])["metric"]["value"])
        self.assertEqual("N/A", _metric_value(None, SimpleNamespace(id="test"), "Security Scan Results", [marker])["metric"]["value"])
        marker.payload['sarif_inventory_complete'] = False
        card = _metric_value(None, SimpleNamespace(id='test'), 'SAST Results', [scan, marker])
        self.assertEqual('N/A', card['metric']['value'])
        self.assertIn('incomplete', card['provenance']['reason'])

    def test_vulnerability_dashboard_separates_dependabot_and_ci_sarif(self):
        now = datetime.now(timezone.utc)
        dependabot = SimpleNamespace(object_type='github_dependabot_alert_sync', resource_id='repo', external_id='example/repo',
            source_updated_at=now, ingested_at=now,
            payload={'source': 'github_dependabot', 'status': 'completed', 'alert_ids': [],
                     'alert_inventory_complete': True, 'alerts_seen': 0})
        sarif = SimpleNamespace(object_type='sarif_scan', resource_id='repo', external_id='run-1',
            source_created_at=now, source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'run_attempt': '1',
                     'summary': {'findings_total': 25, 'suppressed_findings': 0,
                                 'by_severity': {'critical': 0, 'high': 25, 'medium': 0, 'low': 0}}})
        marker = SimpleNamespace(object_type='github_sarif_sync', resource_id='repo', external_id='example/repo',
            source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': ['run-1'],
                     'sarif_inventory_complete': True, 'scans_seen': 1})
        for title in ('Vulnerability Dashboard', 'Policy Violations'):
            with self.subTest(title=title):
                card = _metric_value(None, SimpleNamespace(id='project'), title, [dependabot, marker, sarif])
                self.assertEqual({'value': '0', 'label': 'open Dependabot alerts'}, card['metric'])
                self.assertIn({'label': 'Latest GitHub Actions SARIF findings (separate)', 'value': '25'}, card['details'])
                self.assertIn('not all security findings', card['description'])
        marker.payload['sarif_inventory_complete'] = False
        card = _metric_value(None, SimpleNamespace(id='project'), 'Vulnerability Dashboard', [dependabot, marker, sarif])
        separate = next(d['value'] for d in card['details'] if d['label'].startswith('Latest GitHub Actions SARIF'))
        self.assertTrue(separate.startswith('N/A ·'))

    def test_newer_incomplete_inventory_does_not_reuse_old_sarif_success(self):
        now = datetime.now(timezone.utc)
        scan = SimpleNamespace(object_type='sarif_scan', resource_id='repo', external_id='old-run',
            source_created_at=now, source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'run_attempt': '1',
                     'summary': {'findings_total': 0, 'suppressed_findings': 0,
                                 'by_severity': {'critical': 0, 'high': 0, 'medium': 0, 'low': 0}}})
        old = SimpleNamespace(object_type='github_sarif_sync', resource_id='repo', source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': ['old-run'],
                     'sarif_inventory_complete': True, 'scans_seen': 1})
        new = SimpleNamespace(object_type='github_sarif_sync', resource_id='repo',
            source_updated_at=now + timedelta(minutes=1), ingested_at=now + timedelta(minutes=1),
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': [],
                     'sarif_inventory_complete': False, 'scans_seen': 0})
        card = _metric_value(None, SimpleNamespace(id='project'), 'SAST Results', [old, scan, new])
        self.assertEqual('N/A', card['metric']['value'])
        self.assertIn('incomplete', card['provenance']['reason'])

    def test_scheduler_skips_disconnected_or_busy_sources_without_new_secrets(self):
        from app.worker import poll_github_artifacts
        from unittest.mock import MagicMock
        db = MagicMock()
        db.scalars.return_value.all.return_value = [SimpleNamespace(id="busy"), SimpleNamespace(id="unselected")]
        db.scalar.side_effect = ["resource", "active-run", None]
        with patch("app.worker.SessionLocal") as session, patch("app.worker.sync_integration.delay") as enqueue:
            session.return_value.__enter__.return_value = db
            self.assertEqual({"queued": 0}, poll_github_artifacts())
            enqueue.assert_not_called()

    def test_prometheus_scheduler_queues_only_connected_selected_prometheus_sources(self):
        from app.worker import poll_github_artifacts
        from unittest.mock import MagicMock
        db = MagicMock()
        db.scalars.return_value.all.return_value = [SimpleNamespace(id="prometheus-connection")]
        db.scalar.side_effect = ["resource", None]
        with patch("app.worker.SessionLocal") as session, patch("app.worker.sync_integration.delay") as enqueue:
            session.return_value.__enter__.return_value = db
            self.assertEqual({"queued": 1}, poll_github_artifacts(provider="prometheus"))
            enqueue.assert_called_once()
            query = str(db.scalars.call_args_list[0].args[0].compile(compile_kwargs={"literal_binds": True}))
            self.assertIn("'prometheus'", query)
        self.assertEqual({"queued": 0}, poll_github_artifacts(provider="jira"))

    def test_late_task_delivery_does_not_restart_a_finished_or_running_import(self):
        from app.worker import sync_integration
        from unittest.mock import MagicMock
        for state in ("completed", "failed", "running"):
            db = MagicMock()
            db.execute.return_value.scalar_one_or_none.return_value = SimpleNamespace(status=state)
            with patch("app.worker.SessionLocal", return_value=db):
                self.assertEqual({"status": "skipped", "run_status": state}, sync_integration("test-run"))
                db.commit.assert_not_called()
