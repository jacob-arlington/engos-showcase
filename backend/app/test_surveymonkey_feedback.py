from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.integration_api import ResourceSelectionInput, select_integration_resources
from app.integration_connectors import ConnectorError, _surveymonkey_base, verify_and_discover
from app.integration_ingestion import _surveymonkey_feedback_records
from app.models import IntegrationConnection, IntegrationResource, Project, SourceRecord, User, Workspace
from app.surveymonkey_feedback import (
    SURVEYMONKEY_MAPPING_METADATA_KEY,
    SURVEYMONKEY_RATING_QUESTIONS_KEY,
    aggregate_surveymonkey_rating_rollup,
    clean_surveymonkey_feedback_mapping,
    discover_numeric_rating_questions,
    surveymonkey_mapping_fingerprint,
)
from app.project_card_metrics import _metric_value


def survey_details() -> dict:
    return {
        "id": "3001",
        "question_count": 2,
        "pages": [{
            "id": "4001",
            "questions": [
                {
                    "id": "5001",
                    "family": "single",
                    "headings": {"heading": "How satisfied are you?"},
                    "answers": {"choices": [
                        {"id": "1", "text": "1"},
                        {"id": "2", "text": "3"},
                        {"id": "3", "text": "5"},
                    ]},
                },
                {
                    "id": "5002",
                    "family": "open_ended",
                    "headings": {"heading": "Tell us why"},
                    "answers": {},
                },
            ],
        }],
    }


class SurveyMonkeyMappingTests(unittest.TestCase):
    def test_only_numeric_single_choice_questions_are_discovered(self) -> None:
        questions = discover_numeric_rating_questions(survey_details())
        self.assertEqual(1, len(questions))
        self.assertEqual("5001", questions[0]["question_id"])
        self.assertEqual([1, 3, 5], [choice["value"] for choice in questions[0]["choices"]])
        self.assertEqual("How satisfied are you?", questions[0]["heading"])

    def test_mapping_uses_discovered_values_and_requires_privacy_attestation(self) -> None:
        questions = discover_numeric_rating_questions(survey_details())
        with self.assertRaisesRegex(ValueError, "consent and retention"):
            clean_surveymonkey_feedback_mapping(
                {"page_id": "4001", "question_id": "5001"},
                questions,
            )
        mapping = clean_surveymonkey_feedback_mapping(
            {"page_id": "4001", "question_id": "5001", "privacy_acknowledged": True, "choice_values": {"1": 100}},
            questions,
        )
        self.assertIsNotNone(mapping)
        assert mapping is not None
        self.assertEqual({"1": 1, "2": 3, "3": 5}, mapping["choice_values"])
        self.assertEqual(64, len(surveymonkey_mapping_fingerprint(mapping)))
        with self.assertRaisesRegex(ValueError, "exact numeric rating question"):
            clean_surveymonkey_feedback_mapping(
                {"page_id": "4001", "question_id": "9999", "privacy_acknowledged": True},
                questions,
            )

    def test_rollup_computes_only_weighted_numeric_aggregates(self) -> None:
        result = aggregate_surveymonkey_rating_rollup(
            {"data": [{
                "id": "5001",
                "summary": {"answered": 3, "skipped": 2},
                "choices": [{"id": "1", "count": 1}, {"id": "2", "count": 0}, {"id": "3", "count": 2}],
                "other_answered": 0,
            }]},
            question_id="5001",
            choice_values={"1": 1, "2": 3, "3": 5},
        )
        self.assertEqual({"answered": 3, "skipped": 2, "rating_sum": 11, "rating_count": 3}, result)
        with self.assertRaisesRegex(ValueError, "denominator"):
            aggregate_surveymonkey_rating_rollup(
                {"data": [{"id": "5001", "summary": {"answered": 2, "skipped": 0}, "choices": [{"id": "1", "count": 1}]}]},
                question_id="5001",
                choice_values={"1": 1, "2": 3},
            )

    def test_region_url_is_exactly_allow_listed(self) -> None:
        self.assertEqual("https://api.eu.surveymonkey.com", _surveymonkey_base("https://api.eu.surveymonkey.com/"))
        with self.assertRaises(ConnectorError):
            _surveymonkey_base("https://surveymonkey.example/v3")


class SurveyMonkeyProviderTests(unittest.TestCase):
    def test_discovery_uses_authorized_api_and_retains_only_rating_schema(self) -> None:
        token = "survey-token-test-only"

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual("Bearer " + token, request.headers.get("authorization"))
            if request.url.path == "/v3/surveys":
                return httpx.Response(200, json={"total": 1, "data": [{"id": "3001", "title": "Project feedback"}]})
            if request.url.path == "/v3/surveys/3001/details":
                return httpx.Response(200, json=survey_details())
            self.fail(f"Unexpected SurveyMonkey endpoint: {request.url.path}")
            return httpx.Response(404)

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", return_value=client):
            verified = verify_and_discover("surveymonkey", {
                "base_url": "https://api.surveymonkey.com",
                "access_token": token,
            })
        self.assertEqual("surveymonkey-account", verified.external_id)
        self.assertEqual("surveymonkey_survey", verified.resources[0].resource_type)
        self.assertEqual(1, len(verified.resources[0].metadata[SURVEYMONKEY_RATING_QUESTIONS_KEY]))
        self.assertNotIn(token, repr(verified))
        self.assertNotIn("free_text", repr(verified.resources[0].metadata))

    def test_ingestion_requests_only_30_day_completed_rollups_and_persists_no_answers(self) -> None:
        questions = discover_numeric_rating_questions(survey_details())
        mapping = clean_surveymonkey_feedback_mapping(
            {"page_id": "4001", "question_id": "5001", "privacy_acknowledged": True},
            questions,
        )
        assert mapping is not None
        token = "survey-token-test-only"
        paths: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            paths.append(request.url.path)
            self.assertEqual("Bearer " + token, request.headers.get("authorization"))
            if request.url.path == "/v3/surveys/3001/details":
                return httpx.Response(200, json=survey_details())
            if request.url.path == "/v3/surveys/3001/rollups":
                self.assertEqual("completed", request.url.params.get("status"))
                self.assertTrue(request.url.params.get("start_created_at"))
                self.assertTrue(request.url.params.get("end_created_at"))
                return httpx.Response(200, json={"data": [{
                    "id": "5001",
                    "summary": {"answered": 3, "skipped": 1},
                    "choices": [{"id": "1", "count": 1}, {"id": "2", "count": 0}, {"id": "3", "count": 2}],
                    "other_answered": 0,
                }]})
            self.fail(f"Unexpected SurveyMonkey endpoint: {request.url.path}")
            return httpx.Response(404)

        client = httpx.Client(transport=httpx.MockTransport(respond))
        resource = SimpleNamespace(
            id="resource-3001",
            external_id="3001",
            resource_type="surveymonkey_survey",
            metadata_json={
                SURVEYMONKEY_RATING_QUESTIONS_KEY: questions,
                SURVEYMONKEY_MAPPING_METADATA_KEY: mapping,
            },
        )
        connection = SimpleNamespace(settings={"base_url": "https://api.surveymonkey.com"})
        records = _surveymonkey_feedback_records(
            client,
            connection,
            resource,
            {"base_url": "https://api.surveymonkey.com", "access_token": token},
        )
        self.assertEqual(["/v3/surveys/3001/details", "/v3/surveys/3001/rollups"], paths)
        self.assertEqual("surveymonkey_feedback", records[0].object_type)
        self.assertEqual(11, records[0].payload["rating_sum"])
        self.assertEqual(3, records[0].payload["rating_count"])
        serialized = repr(records[0].payload).casefold()
        self.assertNotIn("respondent", serialized)
        self.assertNotIn("email", serialized)
        self.assertNotIn("answer text", serialized)


class SurveyMonkeyOnboardingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.questions = discover_numeric_rating_questions(survey_details())
        self.connection = SimpleNamespace(id="survey-connection", project_id="project-1", provider="surveymonkey")
        self.resource = SimpleNamespace(
            id="survey-resource",
            connection_id=self.connection.id,
            resource_type="surveymonkey_survey",
            selected=False,
            metadata_json={SURVEYMONKEY_RATING_QUESTIONS_KEY: self.questions},
        )
        self.db = Mock()
        self.db.get.return_value = self.connection
        self.db.scalars.return_value.all.return_value = [self.resource]

    def _save(self, mapping: dict[str, str | bool]) -> None:
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="user-1"), None, None)), \
             patch("app.integration_api.record_audit"), \
             patch("app.integration_api._connection_dict", return_value={"id": self.connection.id}):
            select_integration_resources(
                self.connection.id,
                ResourceSelectionInput(
                    resource_ids=[self.resource.id],
                    surveymonkey_feedback_mappings={self.resource.id: mapping},
                ),
                SimpleNamespace(),
                self.db,
            )

    def test_saves_only_discovered_question_ids_and_privacy_attestation(self) -> None:
        self._save({"page_id": "4001", "question_id": "5001", "privacy_acknowledged": True})
        saved = self.resource.metadata_json[SURVEYMONKEY_MAPPING_METADATA_KEY]
        self.assertEqual({"1": 1, "2": 3, "3": 5}, saved["choice_values"])
        self.assertTrue(saved["privacy_acknowledged"])
        self.assertTrue(self.resource.selected)
        self.db.commit.assert_called_once()

    def test_rejects_unconfirmed_or_unknown_rating_mapping(self) -> None:
        with self.assertRaises(HTTPException) as error:
            self._save({"page_id": "4001", "question_id": "5001", "privacy_acknowledged": False})
        self.assertEqual(422, error.exception.status_code)
        self.db.commit.assert_not_called()


class SurveyMonkeyCardMetricTests(unittest.TestCase):
    def test_project_card_uses_fresh_mapped_aggregate_and_rejects_stale_data(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        questions = discover_numeric_rating_questions(survey_details())
        mapping = clean_surveymonkey_feedback_mapping(
            {"page_id": "4001", "question_id": "5001", "privacy_acknowledged": True},
            questions,
        )
        assert mapping is not None
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            user = User(id="user-1", subject="feedback-user", display_name="Feedback User", role="Admin")
            workspace = Workspace(id="workspace-1", name="Workspace", slug="workspace")
            project = Project(id="project-1", workspace_id=workspace.id, name="Feedback Project", slug="feedback-project")
            connection = IntegrationConnection(
                id="connection-1", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                provider="surveymonkey", external_account_id="account", external_account_name="SurveyMonkey",
                auth_type="oauth_access_token", credential_ciphertext="encrypted", settings={"base_url": "https://api.surveymonkey.com"},
                status="connected",
            )
            resource = IntegrationResource(
                id="resource-1", connection_id=connection.id, resource_type="surveymonkey_survey",
                external_id="3001", name="Project feedback", selected=True,
                metadata_json={SURVEYMONKEY_RATING_QUESTIONS_KEY: questions, SURVEYMONKEY_MAPPING_METADATA_KEY: mapping},
            )
            payload = {
                "source": "surveymonkey", "survey_id": "3001", "page_id": "4001", "question_id": "5001",
                "mapping_fingerprint": surveymonkey_mapping_fingerprint(mapping), "window_days": 30,
                "measured_at": now.isoformat(), "rating_min": 1, "rating_max": 5,
                "privacy_acknowledged": True, "aggregate_complete": True,
                "answered": 3, "skipped": 1, "rating_sum": 11, "rating_count": 3,
            }
            row = SourceRecord(
                id="record-1", workspace_id=workspace.id, project_id=project.id,
                connection_id=connection.id, resource_id=resource.id, object_type="surveymonkey_feedback",
                external_id=resource.id, title="SurveyMonkey numeric feedback aggregate", payload=payload,
                source_created_at=now, source_updated_at=now, ingested_at=now,
            )
            db.add_all([user, workspace, project, connection, resource, row])
            db.commit()

            metric = _metric_value(db, project, "User Feedback", [row])
            self.assertEqual("3.67", metric["metric"]["value"], metric)
            self.assertEqual("3", metric["details"][0]["value"])
            self.assertIn("no exact release link", metric["details"][3]["value"])

            stale_time = now - timedelta(days=8)
            row.source_updated_at = stale_time
            row.payload = {**payload, "measured_at": stale_time.isoformat()}
            db.commit()
            stale_metric = _metric_value(db, project, "User Feedback", [row])
            self.assertEqual("N/A", stale_metric["metric"]["value"])

        engine.dispose()


if __name__ == "__main__":
    unittest.main()
