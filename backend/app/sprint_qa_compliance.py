"""Sprint-scoped evidence presence for explicitly selected project controls."""
from hashlib import sha256
from datetime import datetime, timezone
import json

from sqlalchemy import select

from app.compliance_evidence import clean_compliance_control_mappings, compliance_source_evidence
from app.models import EvidenceArtifact, IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord, SprintQAComplianceDeclaration, SprintQAEvidenceLink
from app.project_card_metrics import (_explicit_source_datetime, _selected_github_dependency_graphs_by_project,
    _sprint_sync_freshness_problem, _stored_utc_datetime)
from app.sprint_qa_scope import current_sprint_scope


def _hash(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def current_provider_compliance_records(db, project):
    """Current selected GitHub dependency graphs, without treating them as compliance."""
    states = _selected_github_dependency_graphs_by_project(db, {str(project.id)})
    state = states.get(str(project.id), {})
    if not state.get('complete'):
        return {}
    resources = db.execute(select(IntegrationResource, IntegrationConnection).join(IntegrationConnection,
        IntegrationConnection.id == IntegrationResource.connection_id).where(
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id,
        IntegrationConnection.provider == 'github', IntegrationConnection.status == 'connected',
        IntegrationResource.resource_type == 'repository', IntegrationResource.selected.is_(True)).order_by(IntegrationResource.id).limit(501)).all()
    if not resources or len(resources) > 500:
        return {}
    result = {}
    for resource, connection in resources:
        run = db.scalar(select(IntegrationSyncRun).where(IntegrationSyncRun.connection_id == connection.id)
            .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
        if not run or run.status != 'completed' or _sprint_sync_freshness_problem(run, 'Dependency graph'):
            return {}
        row = db.scalar(select(SourceRecord).where(SourceRecord.project_id == project.id,
            SourceRecord.workspace_id == project.workspace_id, SourceRecord.resource_id == resource.id,
            SourceRecord.connection_id == connection.id, SourceRecord.object_type == 'github_dependency_graph')
            .order_by(SourceRecord.ingested_at.desc(), SourceRecord.id.desc()).limit(1))
        ingested = _stored_utc_datetime(row.ingested_at) if row else None
        started = _stored_utc_datetime(run.started_at)
        if row is None or not ingested or not started or not started <= ingested <= datetime.now(timezone.utc):
            return {}
        result[str(row.id)] = row
    return result


def compliance_observation(db, project, policy, progress=None):
    declaration = db.scalar(select(SprintQAComplianceDeclaration).where(
        SprintQAComplianceDeclaration.project_id == project.id, SprintQAComplianceDeclaration.workspace_id == project.workspace_id,
        SprintQAComplianceDeclaration.policy_id == policy.id))
    def unavailable(reason):
        return {'available':False, 'reason':reason, 'declared':False, 'has_declaration':declaration is not None, 'controls':[]}
    scope, reason = current_sprint_scope(db, project, policy, progress)
    if scope is None:
        return unavailable(reason or 'Current sprint evidence is unavailable.')
    config = project.configuration if isinstance(project.configuration, dict) else {}
    try:
        mappings = clean_compliance_control_mappings(config.get('complianceControlMappings', []), config.get('compliance', []))
    except ValueError:
        return unavailable('The project compliance control mappings are invalid.')
    if not mappings:
        return unavailable('Configure project compliance control mappings before selecting sprint controls.')
    links = db.scalars(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.policy_id == policy.id,
        SprintQAEvidenceLink.project_id == project.id, SprintQAEvidenceLink.workspace_id == project.workspace_id,
        SprintQAEvidenceLink.evidence_kind.in_(('compliance_upload','security_provider'))).order_by(SprintQAEvidenceLink.id).limit(101)).all()
    if len(links) > 100:
        return unavailable('Too many compliance evidence associations to review.')
    artifacts, provider_records, identity_artifacts = [], [], []
    current_provider = current_provider_compliance_records(db, project) if any(link.evidence_kind == 'security_provider' for link in links) else {}
    ignored = 0
    for link in links:
        if link.evidence_kind == 'security_provider':
            record = db.scalar(select(SourceRecord).where(SourceRecord.id == link.provider_record_id,
                SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id))
            if record is None:
                return unavailable('An associated provider record is unavailable.')
            if record.object_type != 'github_dependency_graph':
                continue
            if str(record.id) not in current_provider:
                return unavailable('An associated GitHub dependency graph is not current; sync the selected repositories again.')
            report_time = _explicit_source_datetime((record.payload if isinstance(record.payload,dict) else {}).get('report_created_at'))
            if not report_time or not scope['start'] <= report_time <= scope['now']:
                ignored += 1
            else:
                provider_records.append(record)
            identity_artifacts.append({'link':str(link.id),'provider_record':str(record.id),'payload':record.payload,
                'source_updated_at':record.source_updated_at.isoformat() if record.source_updated_at else None})
            continue
        artifact = db.scalar(select(EvidenceArtifact).where(EvidenceArtifact.id == link.artifact_id,
            EvidenceArtifact.project_id == project.id, EvidenceArtifact.workspace_id == project.workspace_id))
        if artifact is None:
            return unavailable('An associated compliance artifact is unavailable.')
        created = _stored_utc_datetime(artifact.created_at)
        digest = str(artifact.sha256 or '')
        evidence_type = ('sarif_report' if artifact.kind == 'security_scan' and artifact.artifact_format == 'sarif'
                         else 'sbom' if artifact.kind == 'sbom_component' and artifact.artifact_format in {'cyclonedx','spdx'}
                         else None)
        valid = bool(created and scope['start'] <= created <= scope['now'] and len(digest) == 64
                     and all(c in '0123456789abcdef' for c in digest) and evidence_type
                     and compliance_source_evidence(evidence_type, [], [artifact])['available'])
        if valid:
            artifacts.append(artifact)
        else:
            ignored += 1
        identity_artifacts.append({'link':str(link.id),'artifact':str(artifact.id),'sha256':digest,
            'kind':artifact.kind,'format':artifact.artifact_format,'created_at':created.isoformat() if created else None,
            'summary':artifact.summary_json})
    rows = []
    for mapping in mappings:
        key = _hash({'framework':mapping['framework'].casefold(),'controlId':mapping['controlId'].casefold()})
        supported = mapping['evidenceSource'] in {'sarif_report', 'sbom'}
        observed = compliance_source_evidence(mapping['evidenceSource'], provider_records, artifacts) if supported else None
        rows.append({**mapping, 'key':key, 'supported':supported,
                     'evidence_present':observed['available'] if observed else None,
                     'evidence_count':observed['source_count'] if observed else None})
    identity = {'policy':str(policy.id),'policy_version':policy.version,'sprint':str(policy.sprint_record_id),
        'items':sorted([{'id':item['id'],'key':item.get('key'),'state':item['state'],'blocked':item.get('blocked')}
                        for item in scope['sprint']['items']], key=lambda item:item['id']),
        'work_items':[{'id':key,'updated_at':row.source_updated_at.isoformat() if row.source_updated_at else None,'payload':row.payload}
                      for key,row in sorted(scope['work_by_id'].items())],
        'mappings':sorted([{'id':str(link.id),'item':link.item_id,'requirement':str(requirement.id)}
                           for link,requirement in scope['mappings']], key=lambda row:row['id']),
        'requirements':[{'id':key,'title':row.title,'description':row.description,
                         'updated_at':row.updated_at.isoformat() if row.updated_at else None}
                        for key,row in sorted(scope['requirements'].items())],
        'criteria':sorted([{'id':str(row.id),'text':row.text,'status':row.status,
                            'approved_at':row.approved_at.isoformat() if row.approved_at else None}
                           for row in scope['criteria']], key=lambda row:row['id']),
        'controls':mappings,'artifacts':identity_artifacts}
    try:
        fingerprint = _hash(identity)
    except (TypeError, ValueError):
        return unavailable('The sprint or compliance evidence contains invalid values.')
    selected = declaration.control_keys if declaration and isinstance(declaration.control_keys, list) else []
    valid_keys = {row['key'] for row in rows if row['supported']}
    selected_valid = bool(selected and all(isinstance(key, str) for key in selected)
                          and len(selected) == len(set(selected)) and all(key in valid_keys for key in selected))
    declared_at = _stored_utc_datetime(declaration.declared_at) if declaration else None
    declared = bool(selected_valid and declaration.declared_by and declaration.fingerprint == _hash({'base':fingerprint,'controls':sorted(selected)})
                    and declared_at and declared_at <= scope['now'])
    selected_set = set(selected) if selected_valid else set()
    for row in rows:
        row['selected'] = row['key'] in selected_set
    missing = sum(row['selected'] and not row['evidence_present'] for row in rows) if selected_valid else None
    return {'available':True, 'fingerprint':fingerprint, 'controls':rows, 'declared':declared,
            'has_declaration':declaration is not None, 'selected_controls':len(selected_set), 'missing_controls':missing,
            'ignored_artifacts':ignored,
            'scope':'Evidence presence for explicitly selected project controls only; upload time is not evidence age, and control effectiveness and compliance are not assessed.'}
