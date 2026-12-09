from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.api import ensure_user, require_ri_project, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.models import now_utc
from app.schemas import Principal
from app.traceability_review import review_inventory

router = APIRouter(prefix='/api')


def response(project_id, workspace_id, summary, items, next_cursor, gaps_only):
    return {'project_id':project_id,'workspace_id':workspace_id,'calculated_at':now_utc().isoformat(),
        'source':'persisted_requirement_criterion_links','summary':summary,'requirements':items,'next_cursor':next_cursor,
        'gaps_only':gaps_only,'freshness_available':False,
        'freshness_reason':'Requirement-to-criterion links have no persisted source-version fingerprint or approved age threshold. Structural coverage does not prove that criteria reflect the latest requirement text.',
        'read_only':True}


@router.get('/projects/{project_id}/traceability-review')
def get_traceability_review(project_id: str, after: str | None = Query(default=None, max_length=36), gaps_only: bool = False,
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    project = require_ri_project(db, user, project_id)
    summary, items, next_cursor = review_inventory(db, project_id, after=after, gaps_only=gaps_only)
    return response(project_id, project.workspace_id, summary, items, next_cursor, gaps_only)


@router.get('/workspaces/{workspace_id}/traceability-review')
def get_workspace_traceability_review(workspace_id: str, after: str | None = Query(default=None,max_length=36), gaps_only: bool = False,
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db,principal)
    if not user.is_active:
        raise HTTPException(403,'An active account is required.')
    require_workspace_access(db,user,workspace_id)
    summary,items,next_cursor = review_inventory(db,workspace_id=workspace_id,after=after,gaps_only=gaps_only)
    return response(None,workspace_id,summary,items,next_cursor,gaps_only)
