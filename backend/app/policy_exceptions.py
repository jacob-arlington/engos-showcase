"""Current authority and policy checks for explicitly recorded gate-policy exceptions."""
from collections import Counter
from sqlalchemy import select
from app.models import PolicyException, Project, User, WorkspaceMembership, now_utc
from app.authorization_policy import POLICY_EXCEPTION_MANAGERS
from app.release_governance_api import _saved_release_gate_policies
from app.release_gate_evaluation import release_gate_policy_fingerprint
from app.release_reviews import utc


def members(db, workspace_id):
    return {user.id: {'id': user.id, 'name': user.display_name, 'role': membership.role}
        for user, membership in db.execute(select(User, WorkspaceMembership).join(
            WorkspaceMembership, WorkspaceMembership.user_id == User.id).where(
            WorkspaceMembership.workspace_id == workspace_id, User.is_active.is_(True)))}


def policy_options(project):
    return [dict(policy=policy, fingerprint=release_gate_policy_fingerprint([policy]))
        for policy in _saved_release_gate_policies(project)]


def state(row, policies, active_members, at):
    if row.status in {'rejected', 'revoked'}: return row.status
    if utc(row.expires_at) <= at: return 'expired'
    if not any(item['fingerprint'] == row.policy_fingerprint and item['policy'] == row.policy_snapshot for item in policies): return 'policy_changed'
    approver = active_members.get(row.approver_id)
    if row.requested_by is None or row.approver_id in {row.owner_id, row.requested_by} or row.owner_id not in active_members or not approver or approver['role'].strip().casefold() not in POLICY_EXCEPTION_MANAGERS:
        return 'authority_unavailable'
    return row.status


def query_scope(workspace_id, project_id=None):
    return select(PolicyException).join(Project, Project.id == PolicyException.project_id).where(
        PolicyException.workspace_id == workspace_id, Project.workspace_id == workspace_id,
        PolicyException.project_id == project_id if project_id else True)


def summary(db, workspace_id, project_id=None, *, at=None):
    active_members = members(db, workspace_id)
    policies = {}
    counts = Counter()
    at = at or now_utc()
    for row in db.scalars(query_scope(workspace_id, project_id)).yield_per(200):
        if row.project_id not in policies: policies[row.project_id] = policy_options(db.get(Project, row.project_id))
        counts[state(row, policies[row.project_id], active_members, at)] += 1
    return {key: counts[key] for key in ['pending', 'approved', 'rejected', 'revoked', 'expired', 'policy_changed', 'authority_unavailable']}


def exception_card(db, title, *, project_id=None, workspace_id=None):
    from fastapi import HTTPException
    from app.project_card_metrics import _na
    if db is None:
        return _na(title, 'A database-backed exception register is required.', 'policy_exceptions', 'count approved current unexpired recorded exceptions', 'persisted_gate_policy_exceptions', 'approved unexpired exception records')
    workspace_id = workspace_id or db.get(Project, project_id).workspace_id
    at = now_utc()
    try: counts = summary(db, workspace_id, project_id, at=at)
    except HTTPException as error:
        return _na(title, str(error.detail), 'policy_exceptions', 'count approved current unexpired recorded exceptions', 'persisted_gate_policy_exceptions', 'approved unexpired exception records')
    return dict(id='policy_exceptions', title=title, source='project_live_data',
        metric={'value': str(counts['approved']), 'label': 'approved unexpired exception records'},
        description='Counts recorded approvals for unchanged configured EngOS release-gate policies with current owners and approvers. This register never bypasses gates and does not cover external policy exceptions.',
        details=[{'label': key.replace('_', ' ').capitalize(), 'value': str(value)} for key, value in counts.items()],
        provenance={'source': 'persisted_gate_policy_exceptions', 'project_id': project_id, 'workspace_id': workspace_id,
            'formula': 'count approved unexpired recorded requests whose saved policy fingerprint still matches and owner/assigned approver remain authorized; no gate waiver or compliance verdict',
            'record_count': sum(counts.values()), 'mapping_status': 'mapped', 'calculated_at': at.isoformat()})
