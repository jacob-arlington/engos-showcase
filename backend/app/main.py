from fastapi import FastAPI

from app.api import router
from app.agent_tasks_api import router as agent_tasks_router
from app.automation_api import router as automation_router
from app.integration_api import router as integration_router
from app.uat_api import router as uat_router
from app.test_review_api import router as test_review_router
from app.release_governance_api import router as release_governance_router
from app.workspace_admin_api import router as workspace_admin_router
from app.executive_actions_api import router as executive_actions_router
from app.platform_credentials_api import router as platform_credentials_router
from app.browser_auth_api import router as browser_auth_router
from app.meeting_api import router as meeting_router
from app.traceability_api import router as traceability_router
from app.compliance_review_api import router as compliance_review_router
from app.conflict_review_api import router as conflict_review_router
from app.refinement_review_api import router as refinement_review_router
from app.bdd_review_api import router as bdd_review_router
from app.domain_pattern_review_api import router as domain_pattern_review_router
from app.board_review_api import router as board_review_router
from app.release_review_api import router as release_review_router
from app.policy_exception_api import router as policy_exception_router
from app.roadmap_api import router as roadmap_router
from app.evidence_report_api import router as evidence_report_router
from app.ri_history_api import router as ri_history_router
from app.handoff_api import router as handoff_router
from app.confidence_api import router as confidence_router
from app.gate_override_api import router as gate_override_router
from app.risk_assessment_api import router as risk_assessment_router
from app.quality_score_api import router as quality_score_router
from app.ci_policy_api import router as ci_policy_router
from app.stakeholder_signoff_api import router as stakeholder_signoff_router
from app.automation_baseline_api import router as automation_baseline_router
from app.http_metrics import metrics_middleware, router as http_metrics_router
from app.risk_reduction_api import router as risk_reduction_router
from app.ai_recommendation_api import router as ai_recommendation_router
from app.sprint_release_api import router as sprint_release_router
from app.sprint_qa_api import router as sprint_qa_router
from app.sprint_qa_evidence_api import router as sprint_qa_evidence_router
from app.sprint_qa_items_api import router as sprint_qa_items_router
from app.model_route_api import router as model_route_router


app = FastAPI(title="EngOS API", version="1.0.0")
app.include_router(router)
app.include_router(compliance_review_router)
app.include_router(agent_tasks_router)
app.include_router(automation_router)
app.include_router(integration_router)
app.include_router(uat_router)
app.include_router(test_review_router)
app.include_router(release_governance_router)
app.include_router(workspace_admin_router)
app.include_router(executive_actions_router)
app.include_router(platform_credentials_router)
app.include_router(browser_auth_router)
app.include_router(meeting_router)
app.include_router(traceability_router)
app.include_router(conflict_review_router)
app.include_router(refinement_review_router)
app.include_router(bdd_review_router)
app.include_router(domain_pattern_review_router)
app.include_router(board_review_router)
app.include_router(release_review_router)
app.include_router(policy_exception_router)
app.include_router(roadmap_router)
app.include_router(evidence_report_router)
app.include_router(ri_history_router)
app.include_router(handoff_router)
app.include_router(confidence_router)
app.include_router(gate_override_router)
app.include_router(risk_assessment_router)
app.include_router(quality_score_router)
app.include_router(ci_policy_router)
app.include_router(stakeholder_signoff_router)
app.include_router(automation_baseline_router)
app.include_router(http_metrics_router)
app.middleware("http")(metrics_middleware)
app.include_router(risk_reduction_router)
app.include_router(ai_recommendation_router)
app.include_router(sprint_release_router)
app.include_router(sprint_qa_router)
app.include_router(sprint_qa_evidence_router)
app.include_router(sprint_qa_items_router)
app.include_router(model_route_router)


@app.get("/health")
def liveness() -> dict:
    return {"status": "ok"}
