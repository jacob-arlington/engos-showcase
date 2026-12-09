"""Fingerprint the exact bounded requirement context used by an RI analysis."""
import hashlib
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AnalysisRun, Conflict, Project, Requirement, RISession

ANALYSIS_INPUT_VERSION = 'requirement_context_v1'
RELATED_LIMIT = 20


def analysis_source_context(db: Session, project: Project, requirement: Requirement) -> dict:
    if requirement.project_id != project.id or requirement.workspace_id != project.workspace_id:
        raise ValueError('The requirement does not belong to this project.')
    related = db.scalars(select(Requirement).where(
        Requirement.project_id == project.id, Requirement.workspace_id == project.workspace_id,
        Requirement.id != requirement.id,
    ).order_by(Requirement.updated_at.desc(), Requirement.id.desc()).limit(RELATED_LIMIT)).all()
    return {
        'version': ANALYSIS_INPUT_VERSION,
        'project': {'id': project.id, 'workspace_id': project.workspace_id, 'name': project.name},
        'requirement': {'id': requirement.id, 'title': requirement.title, 'description': requirement.description},
        'related': [{'id': row.id, 'title': row.title, 'description': row.description} for row in related],
    }


def analysis_source_fingerprint(context: dict) -> str:
    payload = json.dumps(context, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def recommendation_source_fingerprint(analysis_fingerprint: str, conflict: Conflict) -> str:
    """Bind the suggestion to both its model inputs and its saved conflict evidence."""
    return analysis_source_fingerprint({'analysis_input_fingerprint': analysis_fingerprint,
        'summary': conflict.summary, 'severity': conflict.severity, 'recommendation': conflict.recommendation,
        'related_requirement_id': conflict.related_requirement_id})


def analysis_input_is_current(db: Session, run: AnalysisRun) -> bool:
    """Legacy runs without a source fingerprint are unknown, not current."""
    result = run.result if isinstance(run.result, dict) else {}
    fingerprint = result.get('analysis_input_fingerprint')
    if (run.status != 'completed' or result.get('analysis_input_version') != ANALYSIS_INPUT_VERSION
            or not isinstance(fingerprint, str) or not re.fullmatch(r'[0-9a-f]{64}', fingerprint)):
        return False
    session = db.get(RISession, run.session_id)
    requirement = db.get(Requirement, run.requirement_id)
    project = db.get(Project, session.project_id) if session else None
    if (not session or not requirement or not project or session.requirement_id != requirement.id
            or session.workspace_id != project.workspace_id or requirement.workspace_id != project.workspace_id
            or requirement.project_id != project.id):
        return False
    context = analysis_source_context(db, project, requirement)
    return (type(result.get('analysis_related_count')) is int
            and result['analysis_related_count'] == len(context['related'])
            and analysis_source_fingerprint(context) == fingerprint)


def conflict_analysis_input_status(db: Session, conflict: Conflict, cache: dict) -> str:
    if not conflict.analysis_run_id:
        return 'not_recorded'
    key = (conflict.analysis_run_id, conflict.requirement_id)
    if key not in cache:
        run = db.get(AnalysisRun, conflict.analysis_run_id)
        cache[key] = ('current' if run and run.requirement_id == conflict.requirement_id
                      and analysis_input_is_current(db, run) else 'changed_or_unknown')
    return cache[key]
