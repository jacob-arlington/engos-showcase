"""Read-only, scoped review of configured control-to-evidence mappings."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import ensure_user, require_ri_project, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.handoff_api import private_response
from app.models import EvidenceArtifact, Project, now_utc
from app.project_card_metrics import _compliance_evidence_metric_value, _live_source_rows
from app.schemas import Principal

router = APIRouter(prefix='/api', dependencies=[Depends(private_response)])


def _project_review(db: Session, project: Project) -> dict:
    artifacts = db.scalars(select(EvidenceArtifact).where(
        EvidenceArtifact.workspace_id == project.workspace_id,
        EvidenceArtifact.project_id == project.id,
    ).order_by(EvidenceArtifact.created_at.desc(), EvidenceArtifact.id.desc()).limit(1000)).all()
    card = _compliance_evidence_metric_value(project, 'Regulatory Compliance',
        'presence of a saved mapped source only', _live_source_rows(db, project.id), list(artifacts), include_controls=True)
    return {'project_id': project.id, 'project_name': project.name,
            'metric': card['metric'], 'description': card['description'], 'controls': card.get('controls', [])}


def _response(workspace_id: str, project_id: str | None, projects: list[dict], next_cursor: str | None) -> dict:
    return {'workspace_id': workspace_id, 'project_id': project_id, 'projects': projects,
            'next_cursor': next_cursor, 'read_only': True, 'calculated_at': now_utc().isoformat(),
            'source': 'project_compliance_control_mappings_and_selected_evidence',
            'boundary': 'Evidence presence only; not control effectiveness, compliance, certification, or an audit package. Each project uses up to 5,000 selected source records and 1,000 recent saved artifacts.'}


@router.get('/projects/{project_id}/compliance-review')
def project_compliance_review(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    project = require_ri_project(db, ensure_user(db, principal), project_id)
    return _response(project.workspace_id, project.id, [_project_review(db, project)], None)


@router.get('/workspaces/{workspace_id}/compliance-review')
def workspace_compliance_review(workspace_id: str, after: str | None = Query(default=None, max_length=36),
                                principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    if not user.is_active:
        raise HTTPException(403, 'An active account is required.')
    require_workspace_access(db, user, workspace_id)
    query = select(Project).where(Project.workspace_id == workspace_id)
    if after:
        query = query.where(Project.id > after)
    projects = db.scalars(query.order_by(Project.id).limit(21)).all()
    return _response(workspace_id, None, [_project_review(db, project) for project in projects[:20]],
                     projects[19].id if len(projects) > 20 else None)
