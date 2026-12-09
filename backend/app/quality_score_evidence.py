"""Bounded GitHub CI evidence for an explicitly configured quality score."""
import hashlib
import json
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import IntegrationConnection, IntegrationResource, Project
from app.project_card_metrics import (_current_coverage_reports, _github_junit_quality_runs,
                                      _live_source_rows, _project_integration_syncs, _stored_utc_datetime)

LIMIT = ('Selected GitHub repository only: latest validated JUnit run and measured lines in the latest '
         'coverage report; reports may come from different runs. This is not whole-repository coverage, '
         'overall product quality, or release approval.')


def quality_score_evidence(db: Session, project: Project) -> tuple[dict, str, str | None]:
    selected = db.execute(select(IntegrationResource, IntegrationConnection).join(
        IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id).where(
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id,
        IntegrationConnection.provider == 'github', IntegrationConnection.status == 'connected',
        IntegrationResource.resource_type == 'repository', IntegrationResource.selected.is_(True)).limit(2)).all()
    if len(selected) != 1:
        return {}, '', 'Select exactly one connected GitHub repository for this score.'
    resource, connection = selected[0]
    _, latest_syncs = _project_integration_syncs(db, project.id)
    sync = latest_syncs.get(connection.id)
    if not sync or sync.status != 'completed' or not sync.started_at or not sync.completed_at:
        return {}, '', 'The selected repository needs a completed current import.'
    rows = _live_source_rows(db, project.id)
    if len(rows) >= 5000:
        return {}, '', 'The selected project exceeds the source inventory limit; narrow the source scope.'
    rows = [row for row in rows if row.workspace_id == project.workspace_id
            and row.connection_id == connection.id and row.resource_id == resource.id]
    if any(not isinstance(row.payload, dict) for row in rows if row.object_type in
           {'github_junit_sync','github_coverage_sync','test_result','coverage_report'}):
        return {}, '', 'The selected repository contains invalid report metadata; sync again.'
    junit, junit_error = _github_junit_quality_runs(db, project, rows)
    markers = [row for row in rows if row.object_type == 'github_coverage_sync']
    coverage, coverage_error = _current_coverage_reports(db, project, rows)
    if junit_error or coverage_error:
        return {}, '', junit_error or coverage_error
    if not junit or len(markers) != 1 or len(coverage) != 1 or coverage[0].payload.get('source') != 'github_actions_coverage':
        return {}, '', 'The selected repository needs a complete JUnit inventory and a validated coverage report.'
    test_row, tests, passed, test_time = junit[0]
    report = coverage[0]
    report_time = _stored_utc_datetime(report.source_updated_at or report.source_created_at)
    sync_time = _stored_utc_datetime(sync.completed_at)
    if not report_time or not sync_time or not test_time:
        return {}, '', 'The imported reports need verifiable completion timestamps.'
    if test_time > sync_time + timedelta(minutes=5) or report_time > sync_time + timedelta(minutes=5):
        return {}, '', 'An imported report has a completion time later than its sync.'
    payload = report.payload
    covered, total = payload['covered_lines'], payload['total_lines']
    observations = {
        'quality_trend': {'value':passed * 100 / tests, 'complete':True, 'observed_at':min(test_time,sync_time)},
        'test_coverage': {'value':covered * 100 / total, 'complete':True, 'observed_at':min(report_time,sync_time)},
    }
    identity = {'project_id':project.id, 'workspace_id':project.workspace_id, 'connection_id':connection.id,
        'resource_id':resource.id,
        'test_id':test_row.id, 'test_updated':test_time.isoformat(), 'passed':passed, 'tests':tests,
        'coverage_id':report.id, 'coverage_updated':report_time.isoformat(), 'covered':covered, 'total':total,
        'commit':payload.get('commit_sha'), 'run_id':payload.get('run_id'), 'run_attempt':payload.get('run_attempt')}
    fingerprint = hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
    return observations, fingerprint, None
