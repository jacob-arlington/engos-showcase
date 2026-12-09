"""Individual sprint QA observations; these are not a gate verdict."""
from datetime import datetime, timezone

from pydantic import ValidationError
from sqlalchemy import select

from app.models import IntegrationSyncRun, SprintQAEvidenceLink, UATAssignment, UATSession
from app.project_card_metrics import (_current_sprint_progress_inventory, _explicit_source_datetime,
                                      _github_junit_quality_runs, _live_source_rows, _stored_utc_datetime,
                                      _trusted_execution_timestamp)
from app.provider_evidence import current_provider_security_evidence, current_provider_test_evidence
from app.sprint_qa_api import Criteria


def blocked_observation(db, project, policy):
    try:
        criteria = Criteria.model_validate(policy.criteria)
    except ValidationError:
        return {"available": False, "reason": "Saved sprint QA criteria are invalid; review them before evaluating."}
    progress, reason, _ = _current_sprint_progress_inventory(db, project, _live_source_rows(db, project.id))
    if reason or progress is None:
        return {"available": False, "reason": reason or "Sprint inventory is unavailable."}
    sprint = next((row for row in progress.get("sprint_scopes", []) if row["source_record_id"] == policy.sprint_record_id), None)
    if sprint is None:
        return {"available": False, "reason": "This sprint is not in the selected current inventory."}
    observed = _explicit_source_datetime(sprint.get("observed_at"))
    if observed is None or observed > datetime.now(timezone.utc):
        return {"available": False, "reason": "The sprint observation time is invalid or in the future; sync again."}
    items = sprint["items"]
    if not sprint["blocked_mapping_available"] or any(type(item.get("blocked")) is not bool for item in items):
        return {"available": False, "reason": "Map blocked states for this sprint source and sync again."}
    blocked = sum(item["blocked"] for item in items)
    return {"available": True, "blocked_items": blocked, "maximum": criteria.max_blocked_items,
            "within_limit": blocked <= criteria.max_blocked_items, "observed_at": sprint["observed_at"],
            "scope": "all work items in this sprint, as of the last sync"}


def uploaded_test_observation(artifact):
    if artifact is None or artifact.kind != "test_result" or artifact.artifact_format != "junit":
        return {"available": False, "reason": "The associated uploaded JUnit report is unavailable."}
    summary = artifact.summary_json if isinstance(artifact.summary_json, dict) else {}
    counts = [summary.get(name) for name in ("tests", "passed", "failures", "errors", "skipped")]
    if any(type(value) is not int or value < 0 for value in counts) or counts[0] == 0 or sum(counts[1:]) != counts[0]:
        return {"available": False, "reason": "The saved JUnit outcome counts are incomplete or inconsistent."}
    started = _trusted_execution_timestamp(summary)
    if started is not None and started > datetime.now(timezone.utc):
        return {"available": False, "reason": "The report execution time is in the future."}
    return {"available": True, "tests": counts[0], "passed": counts[1],
            "failed_or_error": counts[2] + counts[3], "skipped": counts[4],
            "execution_started_at": started.isoformat() if started else None,
            "scope": "this associated report only; sprint coverage has not been established"}


def current_provider_test_observations(db, project):
    """Return individual validated runs, never an aggregate or a sprint verdict."""
    output = {}
    now = datetime.now(timezone.utc)
    github_runs, github_error = _github_junit_quality_runs(db, project, _live_source_rows(db, project.id))
    if not github_error:
        for row, tests, passed, completed in github_runs:
            if completed > now:
                continue
            payload = row.payload
            output[str(row.id)] = {"available": True, "tests": tests, "passed": passed,
                "failed_or_error": payload['failures'] + payload['errors'], "skipped": payload['skipped'],
                "completed_at": completed.isoformat(), "source": "GitHub Actions JUnit",
                "scope": "this associated run only; sprint coverage has not been established"}
    provider_rows, _ = current_provider_test_evidence(db, [project])
    for item in provider_rows:
        row = item['source_record']
        payload = row.payload if isinstance(row.payload, dict) else {}
        completed = _stored_utc_datetime(row.source_updated_at)
        if completed is None or completed > now or type(payload.get('tests')) is not int or payload['tests'] <= 0:
            continue
        output[str(row.id)] = {"available": True, "tests": payload['tests'], "passed": payload['passed'],
            "completed_at": completed.isoformat(), "source": str(item['provider']),
            "scope": "this associated run only; sprint coverage has not been established"}
    return output


def current_provider_security_observations(db, project):
    """Return individual current GitHub findings, not a sprint-wide security verdict."""
    from app.project_card_metrics import _sprint_sync_freshness_problem

    evidence, _ = current_provider_security_evidence(db, [project])
    connections = {str(item['source_record'].connection_id) for item in evidence}
    latest = {}
    for connection_id in connections:
        latest[connection_id] = db.scalar(select(IntegrationSyncRun).where(
            IntegrationSyncRun.connection_id == connection_id)
            .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
    now = datetime.now(timezone.utc)
    result = {}
    for item in evidence:
        row = item['source_record']
        run = latest[str(row.connection_id)]
        ingested, started, changed = (_stored_utc_datetime(row.ingested_at),
            _stored_utc_datetime(run.started_at) if run else None, _stored_utc_datetime(row.source_updated_at))
        if (not run or run.status != 'completed' or _sprint_sync_freshness_problem(run, 'Security provider')
                or not ingested or not started or ingested < started or ingested > now or not changed or changed > now):
            continue
        result[str(row.id)] = {'available': True, 'state': row.payload['state'],
            'source': row.payload['source'], 'resource_name': item['resource_name'],
            'updated_at': changed.isoformat(), 'scope': 'This finding only; sprint-wide security coverage is not established.'}
    return result


def uat_observations(db, project, session_ids):
    """Summarize associated sessions without treating them as sprint-wide sign-off."""
    if not session_ids:
        return {}
    sessions = db.scalars(select(UATSession).where(UATSession.id.in_(session_ids),
        UATSession.project_id == project.id, UATSession.workspace_id == project.workspace_id)).all()
    assignments = db.scalars(select(UATAssignment).where(UATAssignment.session_id.in_([session.id for session in sessions]))
        .order_by(UATAssignment.id).limit(5001)).all()
    if len(assignments) > 5000:
        return {str(session.id): {'available': False, 'reason': 'The associated UAT assignment inventory is too large to summarize.'} for session in sessions}
    by_session = {str(session.id): [] for session in sessions}
    for assignment in assignments:
        by_session[str(assignment.session_id)].append(assignment)
    now = datetime.now(timezone.utc)
    result = {}
    for session in sessions:
        rows = by_session[str(session.id)]
        invalid = session.status not in {'active', 'completed'}
        for row in rows:
            executed = _stored_utc_datetime(row.executed_at)
            signed = _stored_utc_datetime(row.signed_off_at)
            terminal = row.execution_status in {'passed', 'failed', 'blocked'}
            if (row.execution_status not in {'not_started', 'in_progress', 'passed', 'failed', 'blocked'}
                    or row.signoff_decision not in {None, 'approved', 'rejected'}
                    or (executed is not None and executed > now) or (signed is not None and signed > now)
                    or (row.execution_status != 'not_started' and executed is None)
                    or (row.signoff_decision is None and signed is not None)
                    or (row.signoff_decision is not None and (not terminal or signed is None or executed is None or signed < executed))
                    or (row.signoff_decision == 'approved' and row.execution_status != 'passed')):
                invalid = True
                break
        if session.status == 'completed' and (not rows or any(row.signoff_decision is None for row in rows)):
            invalid = True
        if invalid:
            result[str(session.id)] = {'available': False, 'reason': 'The saved UAT session or assignment states are inconsistent.'}
            continue
        approved = sum(row.signoff_decision == 'approved' for row in rows)
        rejected = sum(row.signoff_decision == 'rejected' for row in rows)
        result[str(session.id)] = {'available': True, 'status': session.status, 'participants': len(rows),
            'approved': approved, 'rejected': rejected, 'pending': len(rows) - approved - rejected,
            'scope': 'this associated UAT session only; sprint-wide sign-off has not been established'}
    return result


def sprint_uat_observation(db, project, policy, progress=None):
    """Evaluate associated requirement-bound UAT sign-offs without inventing acceptance."""
    from app.sprint_qa_scope import current_sprint_scope

    def unavailable(reason):
        return {'available': False, 'reason': reason}

    try:
        criteria = Criteria.model_validate(policy.criteria)
    except ValidationError:
        return unavailable('Saved sprint QA criteria are invalid.')
    if not criteria.require_uat_signoff:
        return {'available': True, 'status': 'not_required'}
    scope, reason = current_sprint_scope(db, project, policy, progress)
    if scope is None:
        return unavailable(reason or 'Current sprint evidence is unavailable.')
    baselines = {key: _stored_utc_datetime(requirement.updated_at) for key, requirement in scope['requirements'].items()}
    for row in scope['criteria']:
        approved = _stored_utc_datetime(row.approved_at)
        if row.status != 'approved' or approved is None or approved > scope['now']:
            return unavailable('Approve the wording of every mapped criterion before evaluating UAT sign-offs.')
        key = str(row.requirement_id)
        if baselines[key] is None:
            return unavailable('A mapped requirement has no valid update time.')
        baselines[key] = max(baselines[key], approved)
    items = {item['id']: item for item in scope['sprint']['items']}
    for link, requirement in scope['mappings']:
        item = items[link.item_id]
        work = scope['work_by_id'][str(item.get('key') or item['id'])]
        changed = _stored_utc_datetime(work.source_updated_at)
        key = str(requirement.id)
        if changed is None or changed > scope['now']:
            return unavailable('A mapped work item has no valid source update time.')
        baselines[key] = max(baselines[key], changed, scope['start'])
    links = db.scalars(select(SprintQAEvidenceLink).where(SprintQAEvidenceLink.policy_id == policy.id,
        SprintQAEvidenceLink.project_id == project.id, SprintQAEvidenceLink.workspace_id == project.workspace_id,
        SprintQAEvidenceLink.evidence_kind == 'uat').order_by(SprintQAEvidenceLink.id).limit(101)).all()
    if not links or len(links) > 100:
        return unavailable('Associate one to 100 requirement-bound UAT sessions with this sprint.')
    session_ids = [str(link.uat_session_id) for link in links if link.uat_session_id]
    sessions = db.scalars(select(UATSession).where(UATSession.id.in_(session_ids),
        UATSession.project_id == project.id, UATSession.workspace_id == project.workspace_id)).all()
    if len(sessions) != len(links) or any(str(row.requirement_id) not in baselines for row in sessions):
        return unavailable('Each associated UAT session must belong to a requirement mapped to this sprint.')
    observations = uat_observations(db, project, session_ids)
    assignments = db.scalars(select(UATAssignment).where(UATAssignment.session_id.in_(session_ids)).limit(5001)).all()
    if len(assignments) > 5000:
        return unavailable('The associated UAT assignment inventory is too large to evaluate.')
    by_session = {str(session.id): [] for session in sessions}
    for row in assignments:
        by_session[str(row.session_id)].append(row)
    covered, rejected, pending = set(), 0, 0
    for session in sessions:
        observation = observations.get(str(session.id), {})
        if not observation.get('available'):
            return unavailable('An associated UAT session has invalid or inconsistent sign-off records.')
        session_created = _stored_utc_datetime(session.created_at)
        if session_created is None or session_created > scope['now']:
            return unavailable('An associated UAT session has an invalid creation time.')
        baseline = max(baselines[str(session.requirement_id)], session_created)
        rows = by_session[str(session.id)]
        for row in rows:
            if row.signoff_decision is not None:
                executed, signed, assigned = (_stored_utc_datetime(row.executed_at),
                    _stored_utc_datetime(row.signed_off_at), _stored_utc_datetime(row.created_at))
                if (executed is None or signed is None or assigned is None or assigned > executed
                        or executed < baseline or signed < executed or signed > scope['now']):
                    return unavailable('A UAT sign-off predates the current requirement, work item or assignment; review it again.')
        rejected += observation['rejected']
        if (session.status == 'completed' and rows and observation['approved'] == len(rows)
                and not observation['rejected'] and not observation['pending']):
            covered.add(str(session.requirement_id))
        else:
            pending += 1
    status = 'rejected' if rejected else 'approved' if covered == set(baselines) and not pending else 'pending'
    return {'available': True, 'status': status, 'requirements': len(baselines),
            'approved_requirements': len(covered), 'rejected_signoffs': rejected, 'pending_sessions': pending,
            'scope': 'Explicitly associated UAT sessions for the current mapped requirements; all selected sessions are considered.'}
