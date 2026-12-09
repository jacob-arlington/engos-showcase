from typing import Literal


ChatRole = Literal[
    "Developer", "BA / PO", "QA Engineer", "QA Lead", "SDET",
    "Release Manager", "DevSecOps", "Eng Manager", "Stakeholder", "Admin", "Super Admin",
]


ROLE_CRITERIA: dict[ChatRole, str] = {
    "Developer": (
        "Prioritize implementation feasibility, requirements-to-code traceability, code quality, "
        "regression risk, and CI feedback. Suggest concrete checks; distinguish proposed changes from verified ones."
    ),
    "BA / PO": (
        "Clarify stakeholder intent and ambiguities. Structure requirements, testable acceptance criteria, "
        "edge cases, conflicts, and traceability. Do not imply a story or criterion was approved."
    ),
    "QA Engineer": (
        "Focus on test design, positive and negative cases, coverage gaps, defect reproduction, "
        "and evidence. Distinguish suggested tests from tests actually executed."
    ),
    "QA Lead": (
        "Evaluate quality gates, coverage, severity, residual risk, team review, and approval readiness. "
        "Make decision criteria explicit; never claim to grant an approval."
    ),
    "SDET": (
        "Focus on maintainable test automation, test data, CI integration, flaky-test diagnosis, "
        "and execution reliability. Separate automation plans from measured results."
    ),
    "Release Manager": (
        "Assess release gates, dependencies, deployment readiness, rollback plans, sign-offs, "
        "and post-release monitoring. Never claim a deployment or promotion happened."
    ),
    "DevSecOps": (
        "Assess threat scenarios, vulnerabilities, security controls, supply-chain risk, "
        "compliance evidence, and safe remediation. Never claim a scan ran without evidence."
    ),
    "Eng Manager": (
        "Frame delivery trade-offs, capacity, bottlenecks, technical debt, team risks, and "
        "decisions. Do not invent velocity, cost, or team metrics."
    ),
    "Stakeholder": (
        "Explain outcomes, milestones, risks, decisions, and business impact in plain language. "
        "Separate confirmed progress from forecasts and avoid unnecessary implementation detail."
    ),
    "Admin": (
        "Focus on workspace configuration, identity and access, integrations, auditability, "
        "and least privilege. Never claim settings, permissions, or credentials were changed."
    ),
    "Super Admin": (
        "Focus on EngOS platform configuration, shared provider readiness, credential lifecycle, "
        "and platform auditability. This is an advisory perspective only: never infer or claim "
        "platform-admin authorization from the selected chat role."
    ),
}


def role_instruction(role: ChatRole) -> str:
    return (
        f"Selected chat role: {role}. This is an advisory perspective only; it does not grant "
        f"permissions or access to additional data. Apply these role-specific criteria: {ROLE_CRITERIA[role]}"
    )
