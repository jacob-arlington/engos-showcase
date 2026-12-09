"""Shared role-gated API policy definitions used by guards and the Admin card."""

from dataclasses import dataclass


GENERATED_CASE_REVIEWER_ROLES = frozenset({"qa engineer", "qa lead", "admin", "administrator"})
GENERATED_CASE_APPROVER_ROLES = frozenset({"qa lead", "admin", "administrator"})
GENERATED_CASE_ASSIGNER_ROLES = GENERATED_CASE_APPROVER_ROLES
EVIDENCE_REVIEWERS = GENERATED_CASE_REVIEWER_ROLES
EVIDENCE_REVIEW_APPROVERS = GENERATED_CASE_APPROVER_ROLES
AUTOMATION_GENERATOR_ROLES = GENERATED_CASE_REVIEWER_ROLES | frozenset({"sdet", "developer"})
AUTOMATION_REVIEW_ASSIGNERS = GENERATED_CASE_ASSIGNER_ROLES
UAT_MANAGEMENT_ROLES = frozenset({"qa lead", "admin", "administrator", "super admin"})
RELEASE_GOVERNANCE_MANAGERS = frozenset({"admin", "administrator", "release manager", "eng manager"})
RELEASE_REVIEWERS = RELEASE_GOVERNANCE_MANAGERS | frozenset({"ba / po", "ba/po"})
POLICY_EXCEPTION_MANAGERS = RELEASE_GOVERNANCE_MANAGERS | frozenset({"devsecops"})
GATE_OVERRIDE_MANAGERS = POLICY_EXCEPTION_MANAGERS
PRODUCT_ROADMAP_MANAGERS = frozenset({'admin', 'administrator', 'ba / po', 'ba/po', 'project manager', 'eng manager'})
EVIDENCE_REPORT_MANAGERS = RELEASE_GOVERNANCE_MANAGERS | frozenset({'project manager', 'stakeholder', 'executive'})
HANDOFF_REQUESTERS = RELEASE_GOVERNANCE_MANAGERS | frozenset({'developer', 'qa engineer', 'qa lead', 'sdet', 'ba / po', 'ba/po', 'devsecops'})
HANDOFF_REVIEWERS = RELEASE_GOVERNANCE_MANAGERS | frozenset({'qa engineer', 'qa lead', 'sdet'})
ROLLBACK_EXERCISE_ROLES = RELEASE_GOVERNANCE_MANAGERS | frozenset({"developer", "devsecops"})
ROLLBACK_VERIFIER_ROLES = RELEASE_GOVERNANCE_MANAGERS | frozenset({"qa lead", "devsecops"})
WORKSPACE_INVITATION_MANAGERS = frozenset({"admin", "administrator"})
WORKSPACE_PROJECT_MANAGERS = WORKSPACE_INVITATION_MANAGERS
ASSIGNEE_MAPPING_MANAGERS = frozenset({"admin", "administrator", "qa lead"})
CARD_READINESS_ADMINS = WORKSPACE_INVITATION_MANAGERS
EXECUTIVE_ACTION_ASSIGNERS = frozenset({
    "admin", "administrator", "eng manager", "project manager", "release manager", "ba/po", "qa lead",
})


@dataclass(frozen=True)
class PermissionRule:
    action: str
    roles: frozenset[str]
    qualifier: str = ""


PERMISSION_RULES: tuple[PermissionRule, ...] = (
    PermissionRule("Review generated test cases", GENERATED_CASE_REVIEWER_ROLES),
    PermissionRule("Approve or reject generated test cases", GENERATED_CASE_APPROVER_ROLES),
    PermissionRule("Assign generated test cases", GENERATED_CASE_ASSIGNER_ROLES),
    PermissionRule("Review uploaded or provider evidence", EVIDENCE_REVIEWERS),
    PermissionRule("Approve or reject evidence", EVIDENCE_REVIEW_APPROVERS),
    PermissionRule("Generate automation drafts", AUTOMATION_GENERATOR_ROLES),
    PermissionRule("Review automation drafts", GENERATED_CASE_REVIEWER_ROLES),
    PermissionRule("Assign automation reviewers", AUTOMATION_REVIEW_ASSIGNERS),
    PermissionRule("Approve or reject automation drafts", GENERATED_CASE_APPROVER_ROLES),
    PermissionRule("Link execution evidence to automation", GENERATED_CASE_APPROVER_ROLES),
    PermissionRule("Assign Executive Action owners", EXECUTIVE_ACTION_ASSIGNERS),
    PermissionRule(
        "Update Executive Action status",
        EXECUTIVE_ACTION_ASSIGNERS,
        qualifier="The current assigned owner may also update status but cannot change ownership.",
    ),
    PermissionRule("Manage UAT sessions and sign-off", UAT_MANAGEMENT_ROLES),
    PermissionRule("Manage release governance", RELEASE_GOVERNANCE_MANAGERS),
    PermissionRule('Manage confidence rubrics and evaluations', RELEASE_GOVERNANCE_MANAGERS, qualifier='Approve immutable evidence-coverage rubric versions and save source-fingerprinted observations; not a calibrated prediction or release authorization.'),
    PermissionRule('Request QA handoff reviews', HANDOFF_REQUESTERS, qualifier='Current mapped provider items only; the assigned independent reviewer acknowledges receipt. No gate bypass or provider write.'),
    PermissionRule('Acknowledge QA handoff reviews', HANDOFF_REVIEWERS, qualifier='Only the assigned independent reviewer; acceptance needs a current source snapshot, while stale requests may be returned. Receipt is not QA sign-off or release authorization.'),
    PermissionRule("Record post-release reviews", RELEASE_REVIEWERS, qualifier="Manual retrospective observations; no approval, deployment or gate bypass."),
    PermissionRule("Manage recorded policy exceptions", POLICY_EXCEPTION_MANAGERS, qualifier="Only the assigned independent reviewer may decide; no automatic gate bypass."),
    PermissionRule('Approve explicit gate-waiver policies', GATE_OVERRIDE_MANAGERS, qualifier='Immutable project versions; only explicitly selected gate/status/reviewer-role/duration rules. No default waiver authority.'),
    PermissionRule('Request and review scoped gate waivers', GATE_OVERRIDE_MANAGERS, qualifier='Only the assigned independent allowed-role reviewer may approve current source-bound requests; exact release/environment and expiry required. Waived is distinct from passed; no provider execution or human approval bypass.'),
    PermissionRule("Manage product roadmap initiatives", PRODUCT_ROADMAP_MANAGERS, qualifier="Project-scoped manual planning records; no provider writes or automatic business-impact claims."),
    PermissionRule('Manage risk assessment policies and assignments', PRODUCT_ROADMAP_MANAGERS, qualifier='Approve versioned project policies and maintain owned project risks; no provider writes or release authorization.'),
    PermissionRule('Review assigned risk assessments', PRODUCT_ROADMAP_MANAGERS, qualifier='The current active owner may also record a review of an assigned risk; policy and review freshness remain required.'),
    PermissionRule("Generate and schedule evidence reports", EVIDENCE_REPORT_MANAGERS, qualifier="Private saved observations only; no outbound delivery, approvals or provider writes."),
    PermissionRule("Record rollback exercises", ROLLBACK_EXERCISE_ROLES),
    PermissionRule("Verify rollback exercises", ROLLBACK_VERIFIER_ROLES),
    PermissionRule("Manage workspace invitations", WORKSPACE_INVITATION_MANAGERS),
    PermissionRule("Create or configure workspace projects", WORKSPACE_PROJECT_MANAGERS),
    PermissionRule(
        "Manage provider identity mappings",
        ASSIGNEE_MAPPING_MANAGERS,
        qualifier="The integration owner is also authorized for their connection.",
    ),
    PermissionRule("View project card-readiness reports", CARD_READINESS_ADMINS),
)

_ROLE_LABELS = {
    "qa engineer": "QA Engineer",
    "qa lead": "QA Lead",
    "admin": "Admin",
    "administrator": "Administrator",
    "super admin": "Super Admin",
    "developer": "Developer",
    "sdet": "SDET",
    "release manager": "Release Manager",
    "eng manager": "Eng Manager",
    "devsecops": "DevSecOps",
    "project manager": "Project Manager",
    "ba/po": "BA/PO",
    "ba / po": "BA/PO",
    "stakeholder": "Stakeholder",
    "executive": "Executive",
}
_ROLE_DISPLAY_ORDER = tuple(_ROLE_LABELS)


def permission_matrix_details() -> list[dict[str, str]]:
    """Return safe, deterministic labels for the exact role sets used by API guards."""
    details = [
        {"label": "Matrix status", "value": f"Defined · {len(PERMISSION_RULES)} API action rules"},
        {"label": "Session timeout", "value": "N/A"},
        {"label": "IP allowlist", "value": "N/A"},
        {"label": "MFA", "value": "N/A"},
        {"label": "SSO provider", "value": "N/A"},
    ]
    for rule in PERMISSION_RULES:
        labels = list(dict.fromkeys(_ROLE_LABELS[role] for role in _ROLE_DISPLAY_ORDER if role in rule.roles))
        value = ", ".join(labels)
        if rule.qualifier:
            value = f"{value}; {rule.qualifier}"
        details.append({"label": f"Permission: {rule.action}", "value": value})
    return details
