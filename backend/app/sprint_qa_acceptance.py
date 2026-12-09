"""Explicit delivery acceptance for the current, mapped sprint criteria."""
from hashlib import sha256
import json

from sqlalchemy import select

from app.models import SprintQACriterionDecision
from app.project_card_metrics import _stored_utc_datetime
from app.sprint_qa_scope import current_sprint_scope


def _fingerprint(identity):
    return sha256(json.dumps(identity, sort_keys=True, separators=(',', ':'), allow_nan=False, default=str).encode()).hexdigest()


def acceptance_observation(db, project, policy, progress=None):
    scope, reason = current_sprint_scope(db, project, policy, progress)
    if scope is None:
        return {'available': False, 'reason': reason or 'Current sprint evidence is unavailable.', 'criteria': []}
    decisions = db.scalars(select(SprintQACriterionDecision).where(
        SprintQACriterionDecision.policy_id == policy.id, SprintQACriterionDecision.project_id == project.id,
        SprintQACriterionDecision.workspace_id == project.workspace_id).limit(5001)).all()
    if len(decisions) > 5000:
        return {'available': False, 'reason': 'Too many acceptance decisions to evaluate.', 'criteria': []}
    by_criterion = {str(row.criterion_id): row for row in decisions}
    rows = []
    items = {item['id']: item for item in scope['sprint']['items']}
    links_by_requirement = {key: [] for key in scope['requirements']}
    for link, requirement in scope['mappings']:
        links_by_requirement[str(requirement.id)].append(link)
    bases = {}
    for key, requirement in scope['requirements'].items():
        changed = _stored_utc_datetime(requirement.updated_at)
        mappings, source_dates = [], []
        for link in links_by_requirement[key]:
            item = items[link.item_id]
            work = scope['work_by_id'][str(item.get('key') or item['id'])]
            source_dates.append(_stored_utc_datetime(work.source_updated_at))
            mappings.append({'link': str(link.id), 'item': str(link.item_id), 'work': str(work.id),
                             'updated_at': work.source_updated_at.isoformat() if work.source_updated_at else None,
                             'payload': work.payload})
        valid_dates = bool(changed and changed <= scope['now'] and source_dates
                           and all(date is not None and date <= scope['now'] for date in source_dates))
        basis = {'policy': str(policy.id), 'sprint': str(policy.sprint_record_id),
                 'requirement': {'id': key, 'title': requirement.title, 'description': requirement.description,
                                 'updated_at': requirement.updated_at.isoformat() if requirement.updated_at else None},
                 'mappings': sorted(mappings, key=lambda row: (row['item'], row['link']))}
        bases[key] = (_fingerprint(basis) if valid_dates else None, max([changed, *source_dates]) if valid_dates else None)
    for criterion in sorted(scope['criteria'], key=lambda row: (str(row.requirement_id), str(row.id))):
        approved = _stored_utc_datetime(criterion.approved_at)
        requirement = scope['requirements'][str(criterion.requirement_id)]
        wording_approved = bool(criterion.status == 'approved' and approved and approved <= scope['now'])
        basis, baseline = bases[str(requirement.id)]
        current = bool(wording_approved and basis)
        fingerprint = _fingerprint({'basis': basis, 'criterion': {'id': str(criterion.id), 'text': criterion.text,
            'status': criterion.status, 'approved_at': criterion.approved_at.isoformat()}}) if current else None
        decision = by_criterion.get(str(criterion.id))
        decided = _stored_utc_datetime(decision.decided_at) if decision else None
        valid = bool(current and decision and decision.decided_by and decision.fingerprint == fingerprint
                     and decision.decision in {'accepted', 'not_accepted'} and decided
                     and max(approved, baseline) <= decided <= scope['now'])
        rows.append({'id': str(criterion.id), 'requirement_id': str(criterion.requirement_id),
                     'requirement_title': scope['requirements'][str(criterion.requirement_id)].title,
                     'text': criterion.text, 'wording_approved': wording_approved, 'fingerprint': fingerprint,
                     'unavailable_reason': None if current else ('Approve criterion wording first.' if not wording_approved else 'Mapped source update times are unavailable or invalid.'),
                     'decision': decision.decision if valid else None, 'stale': bool(decision and not valid)})
    accepted = sum(row['decision'] == 'accepted' for row in rows)
    pending = sum(row['decision'] is None for row in rows)
    return {'available': True, 'complete': pending == 0, 'total': len(rows), 'accepted': accepted,
            'pending': pending, 'criteria': rows,
            'scope': 'Explicit human delivery decisions for the current mapped criteria; not independent proof of delivery.'}
