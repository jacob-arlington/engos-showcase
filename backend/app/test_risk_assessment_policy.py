"""Risk ranking is based only on explicit validated policy and current recorded reviews."""
from datetime import datetime, timedelta, timezone
import unittest

from pydantic import ValidationError
from app.risk_assessment_policy import RiskAssessmentPolicy, RiskReviewLevels, assess_risk, review_is_current


def policy_data():
    return {'impact_labels': ['I1', 'I2', 'I3', 'I4', 'I5'],
            'likelihood_labels': ['L1', 'L2', 'L3', 'L4', 'L5'],
            'low_max': 4, 'high_min': 15, 'max_review_age_days': 30}


class RiskAssessmentPolicyTests(unittest.TestCase):
    def test_all_level_pairs_follow_explicit_bands_and_labels(self):
        policy = RiskAssessmentPolicy.model_validate(policy_data())
        for impact in range(1, 6):
            for likelihood in range(1, 6):
                row = assess_risk(policy, RiskReviewLevels(impact=impact, likelihood=likelihood))
                score = impact * likelihood
                self.assertEqual(score, row['score'])
                self.assertEqual('low' if score <= 4 else 'high' if score >= 15 else 'medium', row['band'])
                self.assertEqual(f'I{impact}', row['impact_label'])
                self.assertEqual(f'L{likelihood}', row['likelihood_label'])

    def test_missing_malformed_or_ambiguous_policy_never_produces_a_default(self):
        cases = [{}, {**policy_data(), 'low_max': 14, 'high_min': 15},
                 {**policy_data(), 'low_max': 18, 'high_min': 20},
                 {**policy_data(), 'impact_labels': ['same'] * 5},
                 {**policy_data(), 'likelihood_labels': ['x', 'y', 'z', 'a', '  ']},
                 {**policy_data(), 'impact_labels': ['I1', 'I2', 'I3', 'I4', 'I5\n']},
                 {**policy_data(), 'low_max': True}, {**policy_data(), 'max_review_age_days': 0},
                 {**policy_data(), 'unknown': 1}]
        for candidate in cases:
            with self.subTest(candidate=candidate), self.assertRaises(ValidationError):
                RiskAssessmentPolicy.model_validate(candidate)

    def test_review_levels_reject_boolean_coercion_and_out_of_range_values(self):
        for impact, likelihood in ((True, 2), ('3', 2), (0, 2), (5, 6)):
            with self.subTest(impact=impact, likelihood=likelihood), self.assertRaises(ValidationError):
                RiskReviewLevels(impact=impact, likelihood=likelihood)

    def test_current_review_respects_both_owner_due_date_and_policy_max_age(self):
        policy = RiskAssessmentPolicy.model_validate(policy_data())
        now = datetime(2026, 10, 27, tzinfo=timezone.utc)
        self.assertTrue(review_is_current(policy, now - timedelta(days=30), now, now))
        self.assertFalse(review_is_current(policy, now - timedelta(days=30, seconds=1), now, now))
        self.assertFalse(review_is_current(policy, now - timedelta(days=1), now - timedelta(seconds=1), now))
        self.assertFalse(review_is_current(policy, now + timedelta(minutes=6), now + timedelta(days=1), now))
        self.assertFalse(review_is_current(policy, now, now - timedelta(seconds=1), now))
        self.assertFalse(review_is_current(policy, now.replace(tzinfo=None), now, now))
        self.assertFalse(review_is_current(policy, None, now, now))


if __name__ == '__main__':
    unittest.main()
