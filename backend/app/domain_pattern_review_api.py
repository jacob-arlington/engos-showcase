"""Read-only generated business rule proposals; no training or validation mutation."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.api import ensure_user, require_ri_project, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.models import now_utc
from app.schemas import Principal
from app.project_card_metrics import _generated_ri_artifact_metric_value

router = APIRouter(prefix='/api')


def review(db, workspace_id, project_id, after):
    card = _generated_ri_artifact_metric_value(
        db, 'Domain Patterns', 'domain_patterns', 'Current versioned RI business rule proposals',
        'persisted_ri_generated_domain_patterns', 'current extracted patterns',
        **({'project_id': project_id} if project_id else {'workspace_id': workspace_id}),
        include_patterns=True,
    )
    inventory = card.pop('patterns', None)
    card.setdefault('details', [])
    rows = sorted(inventory or [], key=lambda row: row['id'])
    if after:
        rows = [row for row in rows if row['id'] > after]
    return {'project_id': project_id, 'workspace_id': workspace_id,
            'read_only': True, 'calculated_at': now_utc().isoformat(), 'card': card,
            'patterns': rows[:50], 'total': len(inventory) if inventory is not None else None,
            'next_cursor': rows[49]['id'] if len(rows) > 50 else None}


@router.get('/projects/{project_id}/domain-pattern-review')
def project_review(project_id: str, after: str | None = Query(default=None, max_length=36),
                   principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    project = require_ri_project(db, user, project_id)
    return review(db, project.workspace_id, project_id, after)


@router.get('/workspaces/{workspace_id}/domain-pattern-review')
def workspace_review(workspace_id: str, after: str | None = Query(default=None, max_length=36),
                     principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    if not user.is_active:
        raise HTTPException(403, 'An active account is required.')
    require_workspace_access(db, user, workspace_id)
    return review(db, workspace_id, None, after)
