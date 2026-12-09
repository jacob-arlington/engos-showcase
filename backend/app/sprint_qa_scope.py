"""Current sprint items and their explicitly mapped requirements."""
from datetime import datetime, timezone
from sqlalchemy import select

from app.models import (AcceptanceCriterion, IntegrationSyncRun, Requirement, SourceRecord,
                        SprintQAItemRequirementLink)
from app.project_card_metrics import (_current_sprint_progress_inventory, _current_work_item_inventory,
    _explicit_source_datetime, _live_source_rows, _stored_utc_datetime)


def current_sprint_scope(db, project, policy, progress=None):
    source_rows = _live_source_rows(db, project.id)
    if progress is None:
        progress, reason, _ = _current_sprint_progress_inventory(db, project, source_rows)
        if reason or progress is None:
            return None, reason or 'Current sprint inventory is unavailable.'
    sprint = next((row for row in progress.get('sprint_scopes', []) if row.get('source_record_id') == policy.sprint_record_id), None)
    if sprint is None or not sprint['items']:
        return None, 'A current sprint with work items is required.'
    observed = _explicit_source_datetime(sprint.get('observed_at'))
    now = datetime.now(timezone.utc)
    snapshot = db.scalar(select(SourceRecord).where(SourceRecord.id == policy.sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id))
    start = _explicit_source_datetime((snapshot.payload if snapshot and isinstance(snapshot.payload, dict) else {}).get('start_date'))
    if observed is None or observed > now or start is None or start > now:
        return None, 'The sprint observation or start time is unavailable or in the future.'
    item_ids = sorted({item['id'] for item in sprint['items']})
    if len(item_ids) > 5000:
        return None, 'The sprint inventory is too large to verify its evidence scope.'
    work_items, work_error, _ = _current_work_item_inventory(db, project, source_rows,
        connection_id_scope=sprint['connection_id'], provider_scope={sprint['source']})
    if work_error:
        return None, work_error
    expected_work_ids = {str(item.get('key') or item['id']) for item in sprint['items']}
    work_by_id = {str(row.external_id): row for row in work_items if str(row.external_id) in expected_work_ids
                  and str(row.connection_id) == str(sprint['connection_id']) and row.workspace_id == project.workspace_id}
    latest_sync = db.scalar(select(IntegrationSyncRun).where(IntegrationSyncRun.connection_id == sprint['connection_id'])
        .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
    sync_started = _stored_utc_datetime(latest_sync.started_at) if latest_sync else None
    if (set(work_by_id) != expected_work_ids or sync_started is None
            or any(_stored_utc_datetime(row.ingested_at) is None or _stored_utc_datetime(row.ingested_at) < sync_started
                   or _stored_utc_datetime(row.ingested_at) > now for row in work_by_id.values())):
        return None, 'Every sprint item needs a current, complete work-item record from the latest sync.'
    mappings = []
    for offset in range(0, len(item_ids), 500):
        mappings.extend(db.execute(select(SprintQAItemRequirementLink, Requirement).join(Requirement,
            Requirement.id == SprintQAItemRequirementLink.requirement_id).where(
            SprintQAItemRequirementLink.policy_id == policy.id,
            SprintQAItemRequirementLink.project_id == project.id, SprintQAItemRequirementLink.workspace_id == project.workspace_id,
            Requirement.project_id == project.id, Requirement.workspace_id == project.workspace_id,
            SprintQAItemRequirementLink.item_id.in_(item_ids[offset:offset + 500])).limit(5001 - len(mappings))).all())
        if len(mappings) > 5000:
            return None, 'The sprint mappings are too large to verify their evidence scope.'
    if {str(link.item_id) for link, _ in mappings} != set(item_ids):
        return None, 'Map every current sprint item to its saved requirements first.'
    requirements = {str(requirement.id): requirement for _, requirement in mappings}
    criteria, requirement_ids = [], sorted(requirements)
    for offset in range(0, len(requirement_ids), 500):
        criteria.extend(db.scalars(select(AcceptanceCriterion).where(
            AcceptanceCriterion.requirement_id.in_(requirement_ids[offset:offset + 500])).limit(5001 - len(criteria))).all())
        if len(criteria) > 5000:
            return None, 'The sprint criteria are too large to verify their evidence scope.'
    if ({str(row.requirement_id) for row in criteria} != set(requirements)
            or any(not str(row.text or '').strip() or row.status not in {'draft', 'pending', 'approved', 'rejected'}
                   or (row.status == 'approved' and (_stored_utc_datetime(row.approved_at) is None
                       or _stored_utc_datetime(row.approved_at) > now)) for row in criteria)):
        return None, 'Every mapped requirement needs valid, non-empty saved acceptance criteria.'
    return {'sprint': sprint, 'start': start, 'now': now, 'work_by_id': work_by_id,
            'mappings': mappings, 'requirements': requirements, 'requirement_ids': requirement_ids,
            'criteria': criteria}, None
