from __future__ import annotations

import unittest

from app import authorization_policy as policy
from app import automation_api, executive_actions_api, generated_case_review, integration_api, release_governance_api, release_review_api, policy_exception_api, roadmap_api, evidence_report_api, handoff_api, risk_assessment_api, uat_api, workspace_admin_api
from app.project_card_metrics import live_card_metrics


class AuthorizationPolicyTests(unittest.TestCase):
    def test_enforcement_modules_import_the_shared_role_sets(self) -> None:
        self.assertIs(generated_case_review.GENERATED_CASE_REVIEWER_ROLES, policy.GENERATED_CASE_REVIEWER_ROLES)
        self.assertIs(generated_case_review.GENERATED_CASE_APPROVER_ROLES, policy.GENERATED_CASE_APPROVER_ROLES)
        self.assertIs(generated_case_review.GENERATED_CASE_ASSIGNER_ROLES, policy.GENERATED_CASE_ASSIGNER_ROLES)
        self.assertIs(automation_api.AUTOMATION_GENERATOR_ROLES, policy.AUTOMATION_GENERATOR_ROLES)
        self.assertIs(automation_api.AUTOMATION_REVIEW_ASSIGNERS, policy.AUTOMATION_REVIEW_ASSIGNERS)
        self.assertIs(executive_actions_api.EXECUTIVE_ACTION_ASSIGNERS, policy.EXECUTIVE_ACTION_ASSIGNERS)
        self.assertIs(integration_api.EVIDENCE_REVIEWERS, policy.EVIDENCE_REVIEWERS)
        self.assertIs(integration_api.EVIDENCE_REVIEW_APPROVERS, policy.EVIDENCE_REVIEW_APPROVERS)
        self.assertIs(integration_api.WORKSPACE_PROJECT_MANAGERS, policy.WORKSPACE_PROJECT_MANAGERS)
        self.assertIs(release_governance_api.RELEASE_GOVERNANCE_MANAGERS, policy.RELEASE_GOVERNANCE_MANAGERS)
        self.assertIs(release_review_api.RELEASE_REVIEWERS, policy.RELEASE_REVIEWERS)
        self.assertIs(policy_exception_api.POLICY_EXCEPTION_MANAGERS, policy.POLICY_EXCEPTION_MANAGERS)
        self.assertIs(roadmap_api.PRODUCT_ROADMAP_MANAGERS, policy.PRODUCT_ROADMAP_MANAGERS)
        self.assertIs(evidence_report_api.EVIDENCE_REPORT_MANAGERS, policy.EVIDENCE_REPORT_MANAGERS)
        self.assertIs(handoff_api.HANDOFF_REQUESTERS, policy.HANDOFF_REQUESTERS)
        self.assertIs(handoff_api.HANDOFF_REVIEWERS, policy.HANDOFF_REVIEWERS)
        self.assertIs(risk_assessment_api.PRODUCT_ROADMAP_MANAGERS, policy.PRODUCT_ROADMAP_MANAGERS)
        self.assertIs(release_governance_api.ROLLBACK_EXERCISE_ROLES, policy.ROLLBACK_EXERCISE_ROLES)
        self.assertIs(release_governance_api.ROLLBACK_VERIFIER_ROLES, policy.ROLLBACK_VERIFIER_ROLES)
        self.assertIs(uat_api.UAT_MANAGEMENT_ROLES, policy.UAT_MANAGEMENT_ROLES)
        self.assertIs(workspace_admin_api.WORKSPACE_INVITATION_MANAGERS, policy.WORKSPACE_INVITATION_MANAGERS)

    def test_matrix_discloses_exact_role_gates_and_keeps_unmeasured_controls_na(self) -> None:
        details = policy.permission_matrix_details()
        by_label = {item["label"]: item["value"] for item in details}

        self.assertEqual(31, len(policy.PERMISSION_RULES))
        self.assertEqual("Defined · 31 API action rules", by_label["Matrix status"])
        self.assertEqual("Admin, Administrator", by_label["Permission: Create or configure workspace projects"])
        self.assertEqual("QA Engineer, QA Lead, Admin, Administrator", by_label["Permission: Review generated test cases"])
        self.assertIn("BA/PO", by_label["Permission: Assign Executive Action owners"])
        self.assertIn("current assigned owner", by_label["Permission: Update Executive Action status"].casefold())
        self.assertIn("integration owner", by_label["Permission: Manage provider identity mappings"].casefold())
        self.assertIn('current active owner', by_label['Permission: Review assigned risk assessments'].casefold())
        for control in ("Session timeout", "IP allowlist", "MFA", "SSO provider"):
            self.assertEqual("N/A", by_label[control])

    def test_global_policy_card_is_available_without_project_or_workspace_selection(self) -> None:
        card = live_card_metrics(None, None, ["Permission Matrix"])[0]

        self.assertEqual("31", card["metric"]["value"])
        self.assertEqual("shared_application_authorization_policy", card["provenance"]["source"])
        self.assertIn({"label": "Matrix status", "value": "Defined · 31 API action rules"}, card["details"])


if __name__ == "__main__":
    unittest.main()
