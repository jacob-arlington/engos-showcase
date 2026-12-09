"""Structural requirement/criterion coverage, not approval or inferred freshness."""
from sqlalchemy import and_, case, exists, func, select
from app.models import AcceptanceCriterion, Project, Requirement, RISession, TraceabilityLink


def valid_link_condition():
    return and_(TraceabilityLink.relation_type == 'acceptance_criterion', exists(select(AcceptanceCriterion.id).where(
        AcceptanceCriterion.id == TraceabilityLink.acceptance_criterion_id,
        AcceptanceCriterion.requirement_id == TraceabilityLink.requirement_id)))


def traceability_counts(db, requirement_ids):
    links, requirements = db.execute(select(func.count(TraceabilityLink.id), func.count(func.distinct(TraceabilityLink.requirement_id)))
        .where(TraceabilityLink.requirement_id.in_(requirement_ids), valid_link_condition())).one()
    return int(links), int(requirements)


def requirement_inventory(project_id=None, workspace_id=None):
    criteria = select(func.count(AcceptanceCriterion.id)).where(AcceptanceCriterion.requirement_id == Requirement.id).correlate(Requirement).scalar_subquery()
    approved = select(func.count(AcceptanceCriterion.id)).where(AcceptanceCriterion.requirement_id == Requirement.id, AcceptanceCriterion.status == 'approved').correlate(Requirement).scalar_subquery()
    links = select(func.count(TraceabilityLink.id)).where(TraceabilityLink.requirement_id == Requirement.id, valid_link_condition()).correlate(Requirement).scalar_subquery()
    total_links = select(func.count(TraceabilityLink.id)).where(TraceabilityLink.requirement_id == Requirement.id).correlate(Requirement).scalar_subquery()
    session_id = select(RISession.id).where(RISession.requirement_id == Requirement.id, RISession.project_id == Requirement.project_id).correlate(Requirement).scalar_subquery()
    scope = Requirement.project_id == project_id if project_id else Project.workspace_id == workspace_id
    return select(Requirement.id, Requirement.title, Requirement.status, Requirement.project_id, Project.name.label('project_name'), Requirement.updated_at, criteria.label('criteria'), approved.label('approved'),
        links.label('links'), (total_links-links).label('invalid_links'), session_id.label('session_id')).join(Project, Project.id == Requirement.project_id).where(scope).subquery()


def review_inventory(db, project_id=None, *, workspace_id=None, after=None, gaps_only=False):
    if not project_id and not workspace_id:
        raise ValueError('An authorized project or workspace is required')
    inventory = requirement_inventory(project_id, workspace_id)
    summary_query = select(func.count(inventory.c.id).label('requirements'),
        func.coalesce(func.sum(case((inventory.c.criteria > 0, 1), else_=0)), 0).label('requirements_with_criteria'),
        func.coalesce(func.sum(case((inventory.c.links > 0, 1), else_=0)), 0).label('linked_requirements'),
        func.coalesce(func.sum(inventory.c.criteria), 0).label('criteria'),
        func.coalesce(func.sum(inventory.c.approved), 0).label('approved_criteria'),
        func.coalesce(func.sum(inventory.c.links), 0).label('valid_links'),
        func.coalesce(func.sum(inventory.c.invalid_links), 0).label('invalid_links'))
    summary = {key: int(value) for key, value in db.execute(summary_query).mappings().one().items()}
    summary['requirements_without_criteria'] = summary['requirements']-summary['requirements_with_criteria']
    summary['unlinked_criteria'] = summary['criteria']-summary['valid_links']
    summary['coverage_percent'] = round(summary['linked_requirements']*100/summary['requirements']) if summary['requirements'] else None
    query = select(inventory)
    if after:
        query = query.where(inventory.c.id > after)
    if gaps_only:
        query = query.where((inventory.c.criteria == 0) | (inventory.c.links < inventory.c.criteria) | (inventory.c.invalid_links > 0))
    rows = db.execute(query.order_by(inventory.c.id).limit(51)).mappings().all()
    items = [{**dict(row), 'updated_at': row['updated_at'].isoformat(), 'unlinked_criteria': row['criteria']-row['links']} for row in rows[:50]]
    return summary, items, rows[49]['id'] if len(rows)>50 else None
