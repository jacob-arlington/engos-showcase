"""Explicit project risk-ranking policy; no inferred risk or default thresholds."""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Level = Annotated[int, Field(strict=True, ge=1, le=5)]


class RiskAssessmentPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')

    impact_labels: list[str] = Field(min_length=5, max_length=5)
    likelihood_labels: list[str] = Field(min_length=5, max_length=5)
    low_max: int = Field(strict=True, ge=1, le=23)
    high_min: int = Field(strict=True, ge=3, le=25)
    max_review_age_days: int = Field(strict=True, ge=1, le=365)

    @field_validator('impact_labels', 'likelihood_labels')
    @classmethod
    def validate_labels(cls, labels: list[str]) -> list[str]:
        cleaned = []
        for label in labels:
            if not isinstance(label, str) or any(ord(char) < 32 or ord(char) == 127 for char in label):
                raise ValueError('Each level needs a visible single-line label.')
            value = ' '.join(label.split())
            if not value or len(value) > 80:
                raise ValueError('Each level needs a label of at most 80 characters.')
            cleaned.append(value)
        if len({value.casefold() for value in cleaned}) != 5:
            raise ValueError('Each level label must be distinct.')
        return cleaned

    @model_validator(mode='after')
    def validate_bands(self):
        if not any(self.low_max < impact * likelihood < self.high_min
                   for impact in range(1, 6) for likelihood in range(1, 6)):
            raise ValueError('Thresholds must allow at least one medium level pair.')
        return self


class RiskReviewLevels(BaseModel):
    model_config = ConfigDict(extra='forbid')
    impact: Level
    likelihood: Level


def assess_risk(policy: RiskAssessmentPolicy, levels: RiskReviewLevels) -> dict:
    """Rank recorded ordinal levels according to this approved policy, not a prediction."""
    score = levels.impact * levels.likelihood
    band = 'low' if score <= policy.low_max else 'high' if score >= policy.high_min else 'medium'
    return {'impact': levels.impact, 'impact_label': policy.impact_labels[levels.impact - 1],
            'likelihood': levels.likelihood, 'likelihood_label': policy.likelihood_labels[levels.likelihood - 1],
            'score': score, 'band': band}


def review_is_current(policy: RiskAssessmentPolicy, reviewed_at: datetime, due_at: datetime,
                      now: datetime) -> bool:
    """Require timezone-aware evidence and both the policy age and owner's review date."""
    if any(not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None
           for value in (reviewed_at, due_at, now)):
        return False
    reviewed, due, current = (value.astimezone(timezone.utc) for value in (reviewed_at, due_at, now))
    if reviewed > current + timedelta(minutes=5) or due < reviewed:
        return False
    return current <= min(due, reviewed + timedelta(days=policy.max_review_age_days))
