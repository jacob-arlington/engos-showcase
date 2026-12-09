"""Saved refinement checks shared by cards and the paginated review."""
from sqlalchemy import select, func, and_, or_
from app.models import Requirement, AcceptanceCriterion, AnalysisRun, Conflict


def refinement_conditions():
    narrative=and_(func.length(func.trim(Requirement.title))>0,func.length(func.trim(Requirement.description))>0)
    analysis=Requirement.id.in_(select(AnalysisRun.requirement_id).where(AnalysisRun.status=='completed'))
    criteria=Requirement.id.in_(select(AcceptanceCriterion.requirement_id).where(func.length(func.trim(AcceptanceCriterion.text))>0).distinct())
    conflict=Requirement.id.in_(select(Conflict.requirement_id).where(Conflict.status=='open').distinct())
    return narrative,analysis,criteria,conflict,or_(~narrative,~analysis,~criteria,conflict)


def refinement_gaps(narrative,analysis,criteria,conflict):
    return [label for missing,label in [(not narrative,'Missing title or narrative'),(not criteria,'No non-empty acceptance criteria'),(not analysis,'RI analysis not completed'),(conflict,'Open RI conflict')] if missing]
