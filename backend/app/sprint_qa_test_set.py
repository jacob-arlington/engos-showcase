"""Evaluate only an explicitly declared, current set of sprint test reports."""
from hashlib import sha256
import json

from pydantic import ValidationError
from sqlalchemy import select

from app.models import (EvidenceArtifact, IntegrationConnection, IntegrationResource, IntegrationSyncRun,
                        SourceRecord, SprintQAEvidenceLink, SprintQATestSetDeclaration)
from app.project_card_metrics import _explicit_source_datetime, _sprint_sync_freshness_problem, _stored_utc_datetime
from app.provider_evidence import provider_evidence_fingerprint
from app.sprint_qa_checks import current_provider_test_observations, uploaded_test_observation
from app.sprint_qa_api import Criteria
from app.sprint_qa_scope import current_sprint_scope


def test_set_observation(db, project, policy, progress=None):
    declaration = db.scalar(select(SprintQATestSetDeclaration).where(
        SprintQATestSetDeclaration.policy_id == policy.id, SprintQATestSetDeclaration.project_id == project.id,
        SprintQATestSetDeclaration.workspace_id == project.workspace_id))

    def unavailable(reason):
        return {'available': False, 'reason': reason, 'declared': False, 'has_declaration': declaration is not None}

    try:
        Criteria.model_validate(policy.criteria)
    except ValidationError:
        return unavailable('The saved sprint QA criteria are invalid.')
    links = db.scalars(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.policy_id == policy.id,
        SprintQAEvidenceLink.project_id == project.id, SprintQAEvidenceLink.workspace_id == project.workspace_id,
        SprintQAEvidenceLink.evidence_kind.in_(('test_upload', 'test_provider')))
        .order_by(SprintQAEvidenceLink.id).limit(101)).all()
    if not links or len(links) > 100:
        return unavailable('Associate between one and 100 valid test reports with this sprint.')
    scope, reason = current_sprint_scope(db, project, policy, progress)
    if scope is None:
        return unavailable(reason or 'Current sprint evidence is unavailable.')
    sprint, start, now = scope['sprint'], scope['start'], scope['now']
    work_by_id, mapping_rows = scope['work_by_id'], scope['mappings']
    requirements, requirement_ids, criteria = scope['requirements'], scope['requirement_ids'], scope['criteria']

    provider = current_provider_test_observations(db, project) if any(link.evidence_kind == 'test_provider' for link in links) else {}
    reports, digests = [], set()
    for link in links:
        if link.evidence_kind == 'test_upload':
            artifact = db.scalar(select(EvidenceArtifact).where(EvidenceArtifact.id == link.artifact_id,
                EvidenceArtifact.project_id == project.id, EvidenceArtifact.workspace_id == project.workspace_id))
            observation = uploaded_test_observation(artifact)
            if not observation.get('available'):
                return unavailable('An associated uploaded test report is invalid or unavailable.')
            digest = str(artifact.sha256 or '')
            if len(digest) != 64 or any(char not in '0123456789abcdef' for char in digest) or digest in digests:
                return unavailable('Associated uploaded test reports have invalid or duplicate content identities.')
            digests.add(digest)
            execution = _explicit_source_datetime(observation.get('execution_started_at'))
            identity = {'kind': link.evidence_kind, 'id': str(artifact.id), 'sha256': digest}
        else:
            record = db.scalar(select(SourceRecord).join(IntegrationConnection, IntegrationConnection.id == SourceRecord.connection_id)
                .join(IntegrationResource, IntegrationResource.id == SourceRecord.resource_id).where(
                    SourceRecord.id == link.provider_record_id, SourceRecord.project_id == project.id,
                    SourceRecord.workspace_id == project.workspace_id, IntegrationConnection.project_id == project.id,
                    IntegrationConnection.workspace_id == project.workspace_id, IntegrationConnection.status == 'connected',
                    IntegrationResource.connection_id == IntegrationConnection.id, IntegrationResource.selected.is_(True)))
            observation = provider.get(str(link.provider_record_id), {})
            if record is None or not observation.get('available'):
                return unavailable('An associated provider test run is not in a complete current inventory.')
            latest = db.scalar(select(IntegrationSyncRun).where(IntegrationSyncRun.connection_id == record.connection_id)
                .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
            if latest is None or latest.status != 'completed' or _sprint_sync_freshness_problem(latest, 'Test provider'):
                return unavailable('An associated provider test inventory is stale or incomplete.')
            execution = _explicit_source_datetime(observation.get('completed_at'))
            identity = {'kind': link.evidence_kind, 'id': str(record.id), 'fingerprint': provider_evidence_fingerprint(record)}
        if execution is None or execution < start or execution > now:
            return unavailable('Every associated report needs a valid execution time within the current sprint.')
        tests, passed = observation.get('tests'), observation.get('passed')
        if type(tests) is not int or tests <= 0 or type(passed) is not int or not 0 <= passed <= tests:
            return unavailable('An associated test report has inconsistent outcome counts.')
        reports.append({**identity, 'link_id': str(link.id), 'tests': tests, 'passed': passed,
                        'execution': execution.isoformat()})

    identity = {'version': 1, 'project_id': str(project.id), 'policy_id': str(policy.id),
        'policy_version': policy.version, 'policy_criteria': policy.criteria, 'sprint_id': str(policy.sprint_record_id),
        'sprint_start': start.isoformat(),
        'items': sorted([{'id': item['id'], 'key': item.get('key'), 'title': item.get('title'),
                          'state': item['state'], 'blocked': item.get('blocked')}
                         for item in sprint['items']], key=lambda item: item['id']),
        'work_items': [{'id': key, 'title': work_by_id[key].title, 'payload': work_by_id[key].payload,
                        'source_updated_at': work_by_id[key].source_updated_at.isoformat() if work_by_id[key].source_updated_at else None}
                       for key in sorted(work_by_id)],
        'mappings': sorted([{'item_id': str(link.item_id), 'requirement_id': str(requirement.id)}
                            for link, requirement in mapping_rows], key=lambda row: (row['item_id'], row['requirement_id'])),
        'requirements': [{'id': key, 'title': requirements[key].title, 'description': requirements[key].description,
                          'external_key': requirements[key].external_key} for key in requirement_ids],
        'criteria': sorted([{'id': str(row.id), 'requirement_id': str(row.requirement_id), 'text': row.text,
                             'status': row.status, 'approved_at': row.approved_at.isoformat() if row.approved_at else None}
                            for row in criteria], key=lambda row: row['id']),
        'reports': reports}
    try:
        fingerprint = sha256(json.dumps(identity, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    except (TypeError, ValueError):
        return unavailable('The sprint or test evidence contains an invalid value; sync and review it again.')
    tests = sum(report['tests'] for report in reports)
    passed = sum(report['passed'] for report in reports)
    declared = bool(declaration and declaration.declared_by and declaration.fingerprint == fingerprint
                    and _stored_utc_datetime(declaration.declared_at) is not None
                    and _stored_utc_datetime(declaration.declared_at) <= now)
    return {'available': True, 'fingerprint': fingerprint, 'declared': declared,
        'has_declaration': declaration is not None,
        'reports': len(reports), 'tests': tests, 'passed': passed,
        'declared_at': declaration.declared_at.isoformat() if declared else None,
        'scope': 'Associated reports only; a manager declares the complete non-overlapping test set for this policy. Coverage is not independently verified.'}
