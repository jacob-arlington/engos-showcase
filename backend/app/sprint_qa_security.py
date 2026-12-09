"""A declared subset of current provider findings relevant to one sprint."""
from hashlib import sha256
import json

from sqlalchemy import select

from app.models import IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord, SprintQAEvidenceLink, SprintQASecurityDeclaration
from app.project_card_metrics import _sprint_sync_freshness_problem, _stored_utc_datetime
from app.provider_evidence import current_provider_security_evidence, provider_evidence_fingerprint
from app.sprint_qa_checks import current_provider_security_observations
from app.sprint_qa_scope import current_sprint_scope


def security_set_observation(db, project, policy, progress=None):
    declaration = db.scalar(select(SprintQASecurityDeclaration).where(
        SprintQASecurityDeclaration.project_id == project.id, SprintQASecurityDeclaration.workspace_id == project.workspace_id,
        SprintQASecurityDeclaration.policy_id == policy.id))
    def unavailable(reason):
        return {'available': False, 'reason': reason, 'declared': False, 'has_declaration': declaration is not None}
    scope, reason = current_sprint_scope(db, project, policy, progress)
    if scope is None:
        return unavailable(reason or 'Current sprint evidence is unavailable.')
    repositories = db.execute(select(IntegrationResource, IntegrationConnection).join(IntegrationConnection,
        IntegrationConnection.id == IntegrationResource.connection_id).where(
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id,
        IntegrationConnection.status == 'connected', IntegrationConnection.provider == 'github',
        IntegrationResource.resource_type == 'repository', IntegrationResource.selected.is_(True))
        .order_by(IntegrationResource.id).limit(501)).all()
    if not repositories or len(repositories) > 500:
        return unavailable('Select between one and 500 GitHub repositories with current security inventories.')
    for connection_id in {str(connection.id) for _, connection in repositories}:
        latest = db.scalar(select(IntegrationSyncRun).where(IntegrationSyncRun.connection_id == connection_id)
            .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
        if not latest or latest.status != 'completed' or _sprint_sync_freshness_problem(latest, 'Security provider'):
            return unavailable('A selected GitHub security inventory is stale or incomplete; sync again.')
    findings, inventories = current_provider_security_evidence(db, [project])
    current = current_provider_security_observations(db, project)
    selected_ids = {str(resource.id) for resource, _ in repositories}
    current_sources = [item for item in inventories if item['status'] == 'current' and str(item['resource_id']) in selected_ids]
    expected_sources = {(resource_id, source) for resource_id in selected_ids for source in ('github_code_scanning','github_dependabot')}
    actual_sources = {(str(item['resource_id']), item['evidence_kind']) for item in current_sources}
    complete_scope_available = actual_sources == expected_sources and len(current_sources) == len(expected_sources)
    if {str(item['resource_id']) for item in current_sources} != selected_ids:
        return unavailable('Every selected repository needs at least one current GitHub security finding inventory.')
    if any(str(item['source_record'].id) not in current for item in findings):
        return unavailable('A finding is missing from the latest complete security sync.')
    valid = {str(item['source_record'].id): item['source_record'] for item in findings}
    links = db.scalars(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.policy_id == policy.id,
        SprintQAEvidenceLink.project_id == project.id, SprintQAEvidenceLink.workspace_id == project.workspace_id,
        SprintQAEvidenceLink.evidence_kind == 'security_provider').order_by(SprintQAEvidenceLink.id).limit(101)).all()
    if len(links) > 100:
        return unavailable('There are too many security evidence associations to review.')
    linked = []
    for link in links:
        record = db.scalar(select(SourceRecord).where(SourceRecord.id == link.provider_record_id,
            SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id))
        if record is None:
            return unavailable('An associated provider security record is unavailable.')
        if record.object_type in {'security_scan', 'github_dependency_graph'}:
            continue
        if str(record.id) not in valid:
            return unavailable('An associated finding is no longer in a complete current security inventory.')
        linked.append({'link':str(link.id), 'record':str(record.id), 'fingerprint':provider_evidence_fingerprint(record),
                       'state':record.payload['state']})
    identity = {'policy':str(policy.id), 'policy_version':policy.version, 'sprint':str(policy.sprint_record_id),
        'items':sorted([{'id':item['id'], 'key':item.get('key'), 'state':item['state'], 'blocked':item.get('blocked')}
                        for item in scope['sprint']['items']], key=lambda row:row['id']),
        'work_items':[{'id':key, 'updated_at':row.source_updated_at.isoformat() if row.source_updated_at else None,
                       'payload':row.payload} for key,row in sorted(scope['work_by_id'].items())],
        'mappings':sorted([{'id':str(link.id),'item':link.item_id,'requirement':str(requirement.id)}
                           for link,requirement in scope['mappings']], key=lambda row:row['id']),
        'requirements':[{'id':key,'title':row.title,'description':row.description,
                         'updated_at':row.updated_at.isoformat() if row.updated_at else None}
                        for key,row in sorted(scope['requirements'].items())],
        'criteria':sorted([{'id':str(row.id),'requirement':str(row.requirement_id),'text':row.text,'status':row.status,
                            'approved_at':row.approved_at.isoformat() if row.approved_at else None}
                           for row in scope['criteria']], key=lambda row:row['id']),
        'inventories':sorted([{'resource':str(item['resource_id']), 'source':item['evidence_kind'], 'status':item['status']}
                              for item in inventories], key=lambda row:(row['resource'],row['source'])),
        'findings':sorted([{'id':key,'fingerprint':provider_evidence_fingerprint(row)} for key,row in valid.items()], key=lambda row:row['id']),
        'linked':linked}
    try:
        fingerprint = sha256(json.dumps(identity, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    except (TypeError, ValueError):
        return unavailable('The sprint or security evidence contains an invalid value; sync again.')
    declared_at = _stored_utc_datetime(declaration.declared_at) if declaration else None
    declared = bool(declaration and declaration.declared_by and declaration.fingerprint == fingerprint
                    and declared_at and declared_at <= scope['now'])
    return {'available':True, 'fingerprint':fingerprint, 'declared':declared, 'has_declaration':declaration is not None,
            'complete_scope_available':complete_scope_available,
            'complete_scope':bool(declared and declaration.complete_scope and complete_scope_available),
            'open_findings':sum(item['state'] == 'open' for item in linked), 'linked_findings':len(linked),
            'current_sources':len(current_sources), 'unavailable_sources':len(inventories)-len(current_sources),
            'scope':'Associated findings declared relevant from available GitHub inventories; other sources and security coverage are not verified.'}
