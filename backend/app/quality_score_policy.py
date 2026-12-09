"""Explicit, evidence-only quality-score policy. No baseline or weight is inferred."""

import math
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

QualitySource = Literal['quality_trend', 'test_coverage']
PERCENT_SOURCES = {'quality_trend', 'test_coverage'}


class QualityInputPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: QualitySource
    weight: int = Field(strict=True, ge=1, le=100)
    baseline: float
    target: float
    max_age_hours: int = Field(strict=True, ge=1, le=720)

    @field_validator('baseline', 'target', mode='before')
    @classmethod
    def number_only(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or abs(value) > 1_000_000 or not math.isfinite(value):
            raise ValueError('Baseline and target must be finite numeric values.')
        return value

    @model_validator(mode='after')
    def bounds(self):
        maximum = 100 if self.source in PERCENT_SOURCES else 1_000_000
        if not 0 <= self.baseline <= maximum or not 0 <= self.target <= maximum or self.baseline == self.target:
            raise ValueError('Baseline and target must be distinct values within the source unit.')
        if self.source not in PERCENT_SOURCES and (not self.baseline.is_integer() or not self.target.is_integer()):
            raise ValueError('Count baselines and targets must be whole numbers.')
        return self


class QualityScorePolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    inputs: list[QualityInputPolicy] = Field(min_length=2, max_length=2)
    low_max: int = Field(strict=True, ge=0, le=98)
    high_min: int = Field(strict=True, ge=2, le=100)

    @model_validator(mode='after')
    def complete_policy(self):
        if len({row.source for row in self.inputs}) != len(self.inputs):
            raise ValueError('Every input source must be distinct.')
        if sum(row.weight for row in self.inputs) != 100:
            raise ValueError('Input weights must sum to 100.')
        if self.high_min <= self.low_max + 1:
            raise ValueError('Thresholds must leave a medium range.')
        return self


def calculate_quality_score(policy: QualityScorePolicy, evidence: dict, now: datetime) -> dict:
    """Use only complete, fresh server-derived observations; missing input never becomes zero."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('A timezone-aware evaluation time is required.')
    current = now.astimezone(timezone.utc)
    rows, missing = [], []
    for item in policy.inputs:
        observation = evidence.get(item.source)
        value = observation.get('value') if isinstance(observation, dict) else None
        observed_at = observation.get('observed_at') if isinstance(observation, dict) else None
        maximum = 100 if item.source in PERCENT_SOURCES else 1_000_000
        valid_value = not isinstance(value, bool) and isinstance(value, (int, float)) and 0 <= value <= maximum and math.isfinite(value)
        if item.source not in PERCENT_SOURCES and valid_value:
            valid_value = float(value).is_integer()
        valid_time = isinstance(observed_at, datetime) and observed_at.tzinfo is not None and observed_at.utcoffset() is not None
        if valid_time:
            observed_at = observed_at.astimezone(timezone.utc)
            valid_time = current - timedelta(hours=item.max_age_hours) <= observed_at <= current + timedelta(minutes=5)
        if not isinstance(observation, dict) or observation.get('complete') is not True or not valid_value or not valid_time:
            missing.append(item.source)
            continue
        normalized = min(100.0, max(0.0, (value - item.baseline) / (item.target - item.baseline) * 100))
        rows.append({'source':item.source, 'value':value, 'weight':item.weight, 'normalized':round(normalized, 2),
                     'observed_at':observed_at.isoformat()})
    if missing:
        return {'score':None, 'band':None, 'inputs':rows, 'missing':missing}
    score = round(sum(row['normalized'] * row['weight'] / 100 for row in rows), 2)
    band = 'low' if score <= policy.low_max else 'high' if score >= policy.high_min else 'medium'
    return {'score':score, 'band':band, 'inputs':rows, 'missing':[]}
