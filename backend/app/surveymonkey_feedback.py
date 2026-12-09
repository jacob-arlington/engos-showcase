"""Privacy-minimal SurveyMonkey rating mapping and aggregate validation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any


SURVEYMONKEY_MAPPING_METADATA_KEY = "_engos_surveymonkey_feedback_mapping"
SURVEYMONKEY_RATING_QUESTIONS_KEY = "rating_questions"
SURVEYMONKEY_FEEDBACK_WINDOW_DAYS = 30
MAX_SURVEYMONKEY_SURVEYS = 25
MAX_SURVEYMONKEY_RATING_QUESTIONS = 100


def _numeric_choice_value(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,2})", normalized):
        return None
    number = int(normalized)
    return number if 0 <= number <= 100 else None


def _question_heading(question: dict[str, Any]) -> str:
    heading = question.get("heading")
    headings = question.get("headings")
    if isinstance(headings, dict):
        heading = headings.get("heading", heading)
    elif isinstance(headings, list) and headings:
        first = headings[0]
        if isinstance(first, dict):
            heading = first.get("heading", heading)
    if not isinstance(heading, str):
        return "Rating question"
    return " ".join(heading.split())[:300] or "Rating question"


def discover_numeric_rating_questions(survey_details: Any) -> list[dict[str, Any]]:
    """Retain only numeric, single-choice question metadata needed for mapping."""
    if not isinstance(survey_details, dict):
        return []
    pages = survey_details.get("pages")
    if not isinstance(pages, list):
        return []

    discovered: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for page in pages:
        if not isinstance(page, dict):
            continue
        page_id = str(page.get("id") or "")
        questions = page.get("questions")
        if not re.fullmatch(r"[0-9]{1,20}", page_id) or not isinstance(questions, list):
            continue
        for question in questions:
            if not isinstance(question, dict) or str(question.get("family") or "").casefold() != "single":
                continue
            question_id = str(question.get("id") or "")
            identity = (page_id, question_id)
            if not re.fullmatch(r"[0-9]{1,20}", question_id) or identity in seen:
                continue
            answers = question.get("answers")
            choices = answers.get("choices") if isinstance(answers, dict) else None
            if not isinstance(choices, list) or len(choices) < 2 or len(choices) > 101:
                continue
            normalized_choices: list[dict[str, Any]] = []
            seen_choice_ids: set[str] = set()
            valid = True
            for choice in choices:
                if not isinstance(choice, dict):
                    valid = False
                    break
                choice_id = str(choice.get("id") or "")
                choice_text = choice.get("text")
                score = _numeric_choice_value(choice_text)
                if (
                    not re.fullmatch(r"[0-9]{1,20}", choice_id)
                    or choice_id in seen_choice_ids
                    or score is None
                    or not isinstance(choice_text, str)
                ):
                    valid = False
                    break
                seen_choice_ids.add(choice_id)
                normalized_choices.append({"id": choice_id, "label": choice_text.strip()[:100], "value": score})
            values = [item["value"] for item in normalized_choices]
            if not valid or len(set(values)) != len(values) or len(values) < 2:
                continue
            normalized_choices.sort(key=lambda item: item["value"])
            discovered.append({
                "page_id": page_id,
                "question_id": question_id,
                "heading": _question_heading(question),
                "min_value": min(values),
                "max_value": max(values),
                "choices": normalized_choices,
            })
            seen.add(identity)
            if len(discovered) >= MAX_SURVEYMONKEY_RATING_QUESTIONS:
                return discovered
    return discovered


def clean_surveymonkey_feedback_mapping(
    raw: Any,
    rating_questions: Any,
) -> dict[str, Any] | None:
    """Resolve IDs against discovered schema; never trust client-supplied scores."""
    if not isinstance(raw, dict):
        raise ValueError("Select a discovered SurveyMonkey numeric rating question.")
    question_id = str(raw.get("question_id") or "").strip()
    page_id = str(raw.get("page_id") or "").strip()
    if not question_id and not page_id:
        return None
    if raw.get("privacy_acknowledged") is not True:
        raise ValueError("Confirm the survey's consent and retention policy before enabling feedback metrics.")
    if not isinstance(rating_questions, list):
        raise ValueError("SurveyMonkey rating questions are unavailable; rediscover the survey.")
    matches = [
        item for item in rating_questions
        if isinstance(item, dict)
        and str(item.get("page_id") or "") == page_id
        and str(item.get("question_id") or "") == question_id
    ]
    if len(matches) != 1:
        raise ValueError("Select an exact numeric rating question discovered from this survey.")
    question = matches[0]
    choices = question.get("choices")
    if not isinstance(choices, list) or len(choices) < 2:
        raise ValueError("The selected SurveyMonkey question no longer has a supported numeric scale.")
    choice_values: dict[str, int] = {}
    for choice in choices:
        if not isinstance(choice, dict):
            raise ValueError("The selected SurveyMonkey scale is invalid; rediscover the survey.")
        choice_id = str(choice.get("id") or "")
        score = choice.get("value")
        if not re.fullmatch(r"[0-9]{1,20}", choice_id) or isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100:
            raise ValueError("The selected SurveyMonkey scale is invalid; rediscover the survey.")
        choice_values[choice_id] = score
    if len(choice_values) != len(choices) or len(set(choice_values.values())) < 2:
        raise ValueError("The selected SurveyMonkey scale is ambiguous; rediscover the survey.")
    scores = list(choice_values.values())
    return {
        "page_id": page_id,
        "question_id": question_id,
        "choice_values": choice_values,
        "min_value": min(scores),
        "max_value": max(scores),
        "privacy_acknowledged": True,
    }


def surveymonkey_mapping_fingerprint(mapping: dict[str, Any]) -> str:
    canonical = {
        "page_id": mapping.get("page_id"),
        "question_id": mapping.get("question_id"),
        "choice_values": {
            str(key): value
            for key, value in sorted((mapping.get("choice_values") or {}).items())
        },
        "privacy_acknowledged": mapping.get("privacy_acknowledged") is True,
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def aggregate_surveymonkey_rating_rollup(
    body: Any,
    *,
    question_id: str,
    choice_values: dict[str, int],
) -> dict[str, int]:
    """Extract a single question's numeric distribution from aggregate rollups."""
    if not isinstance(body, dict):
        raise ValueError("SurveyMonkey returned an invalid aggregate rollup.")
    data = body.get("data", body)
    question: dict[str, Any] | None = None
    if isinstance(data, list):
        question = next((item for item in data if isinstance(item, dict) and str(item.get("id") or "") == question_id), None)
    elif isinstance(data, dict):
        if str(data.get("id") or "") == question_id and isinstance(data.get("summary"), dict):
            question = data
        elif question_id in data and isinstance(data[question_id], dict):
            question = data[question_id]
        elif isinstance(data.get("summary"), dict):
            question = data
        else:
            question = next((item for item in data.values() if isinstance(item, dict) and str(item.get("id") or "") == question_id), None)
    if question is None:
        raise ValueError("SurveyMonkey did not return aggregate data for the mapped rating question.")
    if question.get("id") is not None and str(question.get("id")) != question_id:
        raise ValueError("SurveyMonkey returned a different question than the mapped rating question.")

    summary = question.get("summary")
    choices = question.get("choices")
    if not isinstance(summary, dict) or not isinstance(choices, (dict, list)):
        raise ValueError("SurveyMonkey returned an incomplete rating rollup.")
    answered = summary.get("answered")
    skipped = summary.get("skipped", 0)
    other_answered = question.get("other_answered", 0)
    for count in (answered, skipped, other_answered):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("SurveyMonkey returned invalid response counts.")

    if isinstance(choices, dict):
        choice_items = choices.get("data")
        if not isinstance(choice_items, list):
            choice_items = choices.get("choices")
        if isinstance(choice_items, list):
            items = choice_items
        else:
            items = []
            for key, value in choices.items():
                if key in {"total", "count", "answered"}:
                    continue
                if isinstance(value, dict):
                    items.append({"id": value.get("id", key), "count": value.get("count", value.get("answered"))})
                else:
                    items.append({"id": key, "count": value})
    else:
        items = choices
    counts_by_score = {score: 0 for score in choice_values.values()}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("SurveyMonkey returned an invalid choice aggregate.")
        choice_id = str(item.get("id") or item.get("choice_id") or "")
        count = item.get("count")
        if count is None and isinstance(item.get("summary"), dict):
            count = item["summary"].get("answered")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("SurveyMonkey returned invalid choice counts.")
        if choice_id not in choice_values:
            if count:
                raise ValueError("The current SurveyMonkey answer choices differ from the mapped numeric scale.")
            continue
        counts_by_score[choice_values[choice_id]] += count

    scored_count = sum(counts_by_score.values())
    if other_answered != 0 or scored_count != answered:
        raise ValueError("The response denominator does not match the mapped numeric rating choices.")
    if answered == 0:
        rating_sum = 0
    else:
        rating_sum = sum(score * count for score, count in counts_by_score.items())
    if not math.isfinite(float(rating_sum)):
        raise ValueError("SurveyMonkey returned invalid rating aggregates.")
    return {
        "answered": answered,
        "skipped": skipped,
        "rating_sum": rating_sum,
        "rating_count": scored_count,
    }
