"""Provider-specific credential verification and first resource discovery."""

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
import re
# Audited XML import: exception type only; AWS response parsing uses defusedxml with DTD forbidden.
from xml.etree.ElementTree import ParseError
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlencode, urlparse

import httpx
import jwt

from app.bamboohr_workforce import BAMBOOHR_WORKFORCE_FIELDS, clean_bamboohr_company_domain
from app.posthog_analytics import posthog_content_property_sql_expression
from app.settings import APP_ENV, INTEGRATION_ALLOWED_HOSTS
from app.surveymonkey_feedback import (
    MAX_SURVEYMONKEY_RATING_QUESTIONS,
    MAX_SURVEYMONKEY_SURVEYS,
    SURVEYMONKEY_RATING_QUESTIONS_KEY,
    discover_numeric_rating_questions,
)


class ConnectorError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DiscoveredResource:
    resource_type: str
    external_id: str
    name: str
    url: str | None = None
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class VerifiedAccount:
    external_id: str
    name: str
    resources: tuple[DiscoveredResource, ...]
    safe_settings: dict[str, Any]


def _require(values: dict[str, str], *keys: str) -> None:
    if any(not values.get(key, "").strip() for key in keys):
        raise ConnectorError("missing_configuration", "Complete the required connection fields and try again.")


def _custom_url(value: str, *, provider: str, allowed_suffixes: tuple[str, ...] = ()) -> str:
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme != "https" or not host or parsed.username or parsed.password or parsed.port not in (None, 443):
        if not (APP_ENV == "development" and parsed.scheme == "http" and host in {"localhost", "127.0.0.1"}):
            raise ConnectorError("invalid_endpoint", "Use an HTTPS provider URL without embedded credentials or a custom port.")
    allowed_hosts = {entry.strip().lower() for entry in INTEGRATION_ALLOWED_HOSTS if entry.strip()}
    suffix_allowed = any(host == suffix or host.endswith("." + suffix) for suffix in allowed_suffixes)
    if not suffix_allowed and host not in allowed_hosts and not (APP_ENV == "development" and host in {"localhost", "127.0.0.1"}):
        raise ConnectorError("endpoint_not_allowed", f"This {provider} host is not allow-listed by the EngOS administrator.")
    return value.strip().rstrip("/")


def _prometheus_private_url(value: str) -> str:
    """Accept only a Prometheus server on a private network: no secrets, no public or metadata addresses.

    The host must resolve exclusively to private (RFC 1918 / unique-local) or loopback addresses; link-local
    ranges such as cloud metadata endpoints are refused. Checked at connect time and again before every sync.
    """
    import ipaddress
    import socket

    raw = (value or "").strip()
    try:
        parsed = urlparse(raw)
        port = parsed.port
    except ValueError:
        raise ConnectorError("invalid_endpoint", "Enter the Prometheus URL as http(s)://host:port without credentials.") from None
    host = (parsed.hostname or "").lower().rstrip(".")
    if (parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.params):
        raise ConnectorError("invalid_endpoint", "Enter the Prometheus URL as http(s)://host:port without a path, query or credentials.")
    try:
        infos = socket.getaddrinfo(host, port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except OSError:
        raise ConnectorError("endpoint_unreachable", "The Prometheus host could not be resolved from the EngOS server.") from None
    addresses = {ipaddress.ip_address(info[4][0].split("%")[0]) for info in infos}
    if not addresses or any(
        address.is_link_local or address.is_multicast or address.is_unspecified or address.is_reserved
        or not (address.is_private or address.is_loopback)
        for address in addresses
    ):
        raise ConnectorError("endpoint_not_allowed", "Prometheus must be on a private network address; public and link-local addresses are not accepted.")
    netloc = host if port is None else f"{host}:{port}"
    if ":" in host and not host.startswith("["):
        netloc = f"[{host}]" if port is None else f"[{host}]:{port}"
    return f"{parsed.scheme}://{netloc}"


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False, headers={"User-Agent": "EngOS-Integration/1.0"})


def _celonis_base(value: str) -> str:
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ConnectorError("invalid_endpoint", "Enter the Celonis team URL only, without a path, query, or fragment.")
    if host == "celonis.cloud" or not host.endswith(".celonis.cloud"):
        raise ConnectorError("endpoint_not_allowed", "Use your Celonis team URL on the celonis.cloud domain.")
    return _custom_url(value, provider="Celonis", allowed_suffixes=("celonis.cloud",))


def _posthog_base(value: str) -> str:
    try:
        parsed = urlparse(value.strip())
        port = parsed.port
    except ValueError:
        raise ConnectorError("invalid_endpoint", "Use the official PostHog Cloud URL without a malformed port.") from None
    host = (parsed.hostname or "").lower().rstrip(".")
    if (
        parsed.scheme != "https"
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
        or port not in (None, 443)
        or host not in {"us.posthog.com", "eu.posthog.com"}
    ):
        raise ConnectorError("endpoint_not_allowed", "Use the official US or EU PostHog Cloud API URL without a path or embedded credentials.")
    return f"https://{host}"


def _surveymonkey_base(value: str) -> str:
    try:
        parsed = urlparse(value.strip())
        port = parsed.port
    except ValueError:
        raise ConnectorError("invalid_endpoint", "Use an official SurveyMonkey API region URL without a malformed port.") from None
    host = (parsed.hostname or "").lower().rstrip(".")
    if (
        parsed.scheme != "https"
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
        or port not in (None, 443)
        or host not in {"api.surveymonkey.com", "api.eu.surveymonkey.com", "api.surveymonkey.ca"}
    ):
        raise ConnectorError("endpoint_not_allowed", "Use the official US, EU, or Canada SurveyMonkey API URL without a path or embedded credentials.")
    return f"https://{host}"


def _surveymonkey_survey_resources(
    client: httpx.Client,
    base: str,
    headers: dict[str, str],
) -> tuple[tuple[DiscoveredResource, ...], bool, int]:
    listing = _json(
        client,
        "GET",
        f"{base}/v3/surveys",
        headers=headers,
        params={"page": 1, "per_page": 100},
    )
    if not isinstance(listing, dict) or not isinstance(listing.get("data"), list):
        raise ConnectorError("provider_invalid_response", "SurveyMonkey did not return its survey inventory.")
    surveys = [item for item in listing["data"] if isinstance(item, dict)]
    total_value = listing.get("total")
    total = total_value if isinstance(total_value, int) and not isinstance(total_value, bool) and total_value >= 0 else len(surveys)
    resources: list[DiscoveredResource] = []
    for survey in surveys[:MAX_SURVEYMONKEY_SURVEYS]:
        survey_id = str(survey.get("id") or "")
        if not re.fullmatch(r"[0-9]{1,20}", survey_id):
            continue
        details = _json(client, "GET", f"{base}/v3/surveys/{survey_id}/details", headers=headers)
        rating_questions = discover_numeric_rating_questions(details)
        detail_question_count = details.get("question_count") if isinstance(details, dict) else None
        question_count = (
            detail_question_count
            if isinstance(detail_question_count, int) and not isinstance(detail_question_count, bool) and detail_question_count >= 0
            else None
        )
        resources.append(DiscoveredResource(
            resource_type="surveymonkey_survey",
            external_id=survey_id,
            name=str(survey.get("title") or f"Survey {survey_id}")[:255],
            metadata={
                SURVEYMONKEY_RATING_QUESTIONS_KEY: rating_questions,
                "question_count": question_count,
                "rating_question_inventory_capped": len(rating_questions) >= MAX_SURVEYMONKEY_RATING_QUESTIONS,
            },
        ))
    partial = total > MAX_SURVEYMONKEY_SURVEYS or len(surveys) > MAX_SURVEYMONKEY_SURVEYS
    return tuple(resources), partial, total


def _bamboohr_base(value: str) -> str:
    try:
        company_domain = clean_bamboohr_company_domain(value)
    except ValueError as error:
        raise ConnectorError("invalid_configuration", str(error)) from None
    return f"https://{company_domain}.bamboohr.com"


def _bamboohr_verify_employee_dataset(
    client: httpx.Client,
    base: str,
    auth: httpx.Auth | None,
    headers: dict[str, str] | None = None,
) -> None:
    request_headers = {"Accept": "application/json", **(headers or {})}
    field_names: set[str] = set()
    page_size = 1000
    maximum_pages = 5
    expected_pages: int | None = None
    for page in range(1, maximum_pages + 1):
        response = _json(
            client,
            "GET",
            f"{base}/api/v1_2/datasets/employee/fields",
            auth=auth,
            headers=request_headers,
            params={"page": page, "page_size": page_size},
        )
        items = response.get("fields") if isinstance(response, dict) else None
        meta = response.get("meta") if isinstance(response, dict) else None
        if not isinstance(items, list) or not isinstance(meta, dict):
            raise ConnectorError("provider_invalid_response", "BambooHR returned an incomplete employee-field catalog.")
        total_pages = meta.get("totalPages")
        current_page = meta.get("page")
        if (
            isinstance(total_pages, bool)
            or not isinstance(total_pages, int)
            or total_pages < 1
            or isinstance(current_page, bool)
            or not isinstance(current_page, int)
            or current_page != page
        ):
            raise ConnectorError("provider_invalid_response", "BambooHR returned inconsistent employee-field pagination metadata.")
        if expected_pages is None:
            expected_pages = total_pages
        elif expected_pages != total_pages:
            raise ConnectorError("provider_incomplete_inventory", "BambooHR employee-field pagination changed during discovery.")
        for item in items:
            name = item.get("name") if isinstance(item, dict) else None
            if isinstance(name, str) and name and len(name) <= 255:
                field_names.add(name)
        if page >= total_pages:
            break
        if page == maximum_pages:
            raise ConnectorError("provider_incomplete_inventory", "BambooHR employee-field discovery exceeded its safe page limit.")
    if not set(BAMBOOHR_WORKFORCE_FIELDS).issubset(field_names):
        raise ConnectorError("unsupported_schema", "The BambooHR employee dataset does not expose the required eeid and status fields.")

    sample = _json(
        client,
        "POST",
        f"{base}/api/v2/datasets/employee/data",
        auth=auth,
        headers=request_headers,
        json={"fields": list(BAMBOOHR_WORKFORCE_FIELDS), "page": 1, "pageSize": 1},
    )
    rows = sample.get("data") if isinstance(sample, dict) else None
    meta = sample.get("meta") if isinstance(sample, dict) else None
    if not isinstance(rows, list) or len(rows) > 1 or not isinstance(meta, dict):
        raise ConnectorError("provider_invalid_response", "BambooHR returned an invalid employee-dataset sample.")
    total_items = meta.get("totalItems")
    if isinstance(total_items, bool) or not isinstance(total_items, int) or total_items < 0:
        raise ConnectorError("provider_invalid_response", "BambooHR did not report a valid employee-dataset size.")
    if total_items == 0:
        if rows:
            raise ConnectorError("provider_invalid_response", "BambooHR returned rows for an empty employee dataset.")
        return
    if len(rows) != 1 or not isinstance(rows[0], dict):
        raise ConnectorError("provider_invalid_response", "BambooHR did not return a readable employee-dataset sample.")
    row = rows[0]
    fields = row.get("fields")
    restricted = row.get("_restrictedFields")
    restricted_names = set(restricted) if isinstance(restricted, list) and all(isinstance(name, str) for name in restricted) else set()
    if (
        not isinstance(fields, dict)
        or any(name in restricted_names or f"employee_{name}" in restricted_names for name in BAMBOOHR_WORKFORCE_FIELDS)
        or not isinstance(fields.get("eeid"), (str, int))
        or isinstance(fields.get("eeid"), bool)
        or not str(fields.get("eeid", "")).strip()
        or not isinstance(fields.get("status"), str)
        or fields["status"].strip().casefold() not in {"active", "inactive"}
    ):
        raise ConnectorError("insufficient_permissions", "The BambooHR API key must be able to read the employee dataset's eeid and status fields.")


def _posthog_event_definitions(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[str], bool, int | None]:
    page_size = 100
    max_pages = 5
    names: list[str] = []
    seen: set[str] = set()
    reported_count: int | None = None
    complete = True
    for page in range(max_pages):
        body = _json(
            client,
            "GET",
            f"{base}/api/projects/{project_id}/event_definitions/",
            headers=headers,
            params={"limit": page_size, "offset": page * page_size, "exclude_stale": "true"},
        )
        if isinstance(body, list):
            items = body
            count = None
            count_is_capped = False
        elif isinstance(body, dict):
            items = body.get("results")
            raw_count = body.get("count")
            count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count >= 0 else None
            count_is_capped = body.get("count_is_capped") is True
            if raw_count is not None and count is None:
                complete = False
        else:
            raise ConnectorError("provider_invalid_response", "PostHog returned an invalid event-definition inventory.")
        if not isinstance(items, list) or len(items) > page_size:
            raise ConnectorError("provider_invalid_response", "PostHog returned an incomplete event-definition page.")
        if reported_count is None:
            reported_count = count
        elif count is not None and count != reported_count:
            complete = False
        for item in items:
            if not isinstance(item, dict):
                complete = False
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 200 or any(ord(char) < 32 for char in name):
                complete = False
                continue
            normalized = name
            if normalized not in seen:
                seen.add(normalized)
                names.append(normalized)
        if count_is_capped:
            complete = False
        if count is not None and len(names) >= count:
            break
        if len(items) < page_size:
            if count is not None and len(names) < count:
                complete = False
            break
    else:
        complete = False
    if reported_count is not None and len(names) < reported_count:
        complete = False
    if len(names) > 500:
        complete = False
    return names[:500], complete, reported_count


def _posthog_event_properties(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[str], bool, int | None]:
    """Discover only safe event-property names; provider values are never retained."""
    page_size = 100
    max_pages = 5
    safe_names: list[str] = []
    observed_names: set[str] = set()
    reported_count: int | None = None
    complete = True
    for page in range(max_pages):
        body = _json(
            client,
            "GET",
            f"{base}/api/projects/{project_id}/property_definitions/",
            headers=headers,
            params={
                "limit": page_size,
                "offset": page * page_size,
                "type": "event",
                "exclude_core_properties": "true",
                "exclude_hidden": "true",
                "exclude_restricted": "true",
            },
        )
        if isinstance(body, list):
            items = body
            count = None
            count_is_capped = False
        elif isinstance(body, dict):
            items = body.get("results")
            raw_count = body.get("count")
            count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count >= 0 else None
            count_is_capped = body.get("count_is_capped") is True
            if raw_count is not None and count is None:
                complete = False
        else:
            raise ConnectorError("provider_invalid_response", "PostHog returned an invalid event-property inventory.")
        if not isinstance(items, list) or len(items) > page_size:
            raise ConnectorError("provider_invalid_response", "PostHog returned an incomplete event-property page.")
        if reported_count is None:
            reported_count = count
        elif count is not None and count != reported_count:
            complete = False
        for item in items:
            if not isinstance(item, dict):
                complete = False
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 200 or any(ord(char) < 32 for char in name):
                complete = False
                continue
            if name in observed_names:
                continue
            observed_names.add(name)
            try:
                posthog_content_property_sql_expression(name)
            except ValueError:
                # PII-like or non-identifier properties are intentionally not selectable.
                continue
            safe_names.append(name)
        if count_is_capped:
            complete = False
        if count is not None and len(observed_names) >= count:
            break
        if len(items) < page_size:
            if count is not None and len(observed_names) < count:
                complete = False
            break
    else:
        complete = False
    if reported_count is not None and len(observed_names) < reported_count:
        complete = False
    return safe_names[:500], complete and len(safe_names) <= 500, reported_count


POSTHOG_PROJECT_PAGE_SIZE = 100
POSTHOG_PROJECT_MAX = 200


def _posthog_project_resources(
    client: httpx.Client,
    base: str,
    headers: dict[str, str],
) -> tuple[tuple[DiscoveredResource, ...], bool]:
    projects: list[dict[str, Any]] = []
    reported_count: int | None = None
    complete = True
    for page in range(2):
        offset = page * POSTHOG_PROJECT_PAGE_SIZE
        body = _json(
            client,
            "GET",
            f"{base}/api/projects/",
            headers=headers,
            params={"limit": POSTHOG_PROJECT_PAGE_SIZE, "offset": offset},
        )
        if isinstance(body, list):
            items = body
            count = None
        elif isinstance(body, dict):
            items = body.get("results")
            raw_count = body.get("count")
            count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count >= 0 else None
            if raw_count is not None and count is None:
                complete = False
        else:
            raise ConnectorError("provider_invalid_response", "PostHog returned an invalid project inventory.")
        if not isinstance(items, list) or len(items) > POSTHOG_PROJECT_PAGE_SIZE:
            raise ConnectorError("provider_invalid_response", "PostHog returned an incomplete project inventory page.")
        if reported_count is None:
            reported_count = count
        elif count is not None and count != reported_count:
            complete = False
        projects.extend(item for item in items if isinstance(item, dict))
        if len(projects) > POSTHOG_PROJECT_MAX:
            projects = projects[:POSTHOG_PROJECT_MAX]
            complete = False
            break
        if count is not None and len(projects) >= count:
            break
        if len(items) < POSTHOG_PROJECT_PAGE_SIZE:
            if count is not None and len(projects) < count:
                complete = False
            break
    else:
        complete = False

    resources: list[DiscoveredResource] = []
    seen: set[str] = set()
    for item in projects[:POSTHOG_PROJECT_MAX]:
        raw_id = item.get("id")
        project_id = str(raw_id) if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
        if not re.fullmatch(r"[1-9][0-9]{0,17}", project_id) or project_id in seen:
            complete = False
            continue
        seen.add(project_id)
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            name = f"PostHog project {project_id}"
        resources.append(DiscoveredResource(
            resource_type="posthog_project",
            external_id=project_id,
            name=name.strip()[:255],
            url=f"{base}/project/{project_id}",
            metadata={
                "project_id": project_id,
                "event_names": [],
                "event_inventory_status": "not_loaded",
                "event_property_names": [],
                "event_property_inventory_status": "not_loaded",
            },
        ))
    if reported_count is not None and len(resources) < reported_count:
        complete = False
    return tuple(resources), complete


def posthog_project_analytics_metadata(
    base_url: str,
    project_id: str,
    access_token: str,
) -> dict[str, Any]:
    base = _posthog_base(base_url)
    if not re.fullmatch(r"[1-9][0-9]{0,17}", project_id):
        raise ConnectorError("invalid_configuration", "The PostHog project selection is invalid.")
    headers = _bearer(access_token)
    with _client() as client:
        event_names, event_complete, event_count = _posthog_event_definitions(client, base, project_id, headers)
        properties: list[str] = []
        property_complete = False
        property_status = "unavailable"
        property_count: int | None = None
        try:
            properties, property_complete, property_count = _posthog_event_properties(client, base, project_id, headers)
            property_status = "complete" if property_complete else "incomplete"
        except ConnectorError as error:
            property_status = "permission_unavailable" if error.code == "invalid_credentials" else "unavailable"
        return {
            "event_names": event_names,
            "event_inventory_complete": event_complete,
            "event_inventory_status": "complete" if event_complete else "incomplete",
            "event_count": event_count,
            "event_property_names": properties,
            "event_property_inventory_complete": property_complete,
            "event_property_inventory_status": property_status,
            "event_property_count": property_count,
        }


def _celonis_token(client: httpx.Client, base: str, values: dict[str, str]) -> str:
    _require(values, "client_id", "client_secret")
    body, _response = _json_with_response(
        client,
        "POST",
        f"{base}/oauth2/token",
        files={
            "client_id": (None, values["client_id"].strip()),
            "client_secret": (None, values["client_secret"]),
            "grant_type": (None, "client_credentials"),
            "scope": (None, "intelligence.knowledge-models:read"),
        },
    )
    token = body.get("access_token") if isinstance(body, dict) else None
    token_type = body.get("token_type", "Bearer") if isinstance(body, dict) else ""
    if not isinstance(token, str) or not token.strip() or len(token) > 8192 or str(token_type).casefold() != "bearer":
        raise ConnectorError("provider_invalid_response", "Celonis did not return a usable OAuth bearer token.")
    return token.strip()


def _celonis_page_items(body: Any) -> tuple[list[dict[str, Any]], int | None]:
    """Normalize the paged collection envelopes used by Celonis schema endpoints."""
    if isinstance(body, list):
        return [item for item in body if isinstance(item, dict)], None
    if not isinstance(body, dict):
        raise ConnectorError("provider_invalid_response", "Celonis returned an incomplete Knowledge Model inventory.")
    content = body.get("content")
    candidates: Any = content
    if isinstance(content, dict):
        candidates = next((content[key] for key in ("data", "items", "records", "knowledgeModels") if isinstance(content.get(key), list)), None)
    if not isinstance(candidates, list):
        candidates = next((body[key] for key in ("items", "records", "knowledgeModels", "data") if isinstance(body.get(key), list)), None)
    if not isinstance(candidates, list):
        raise ConnectorError("provider_invalid_response", "Celonis returned an incomplete Knowledge Model inventory.")
    total = body.get("total")
    if total is None and isinstance(content, dict):
        total = content.get("total")
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        total = None
    return [item for item in candidates if isinstance(item, dict)], total


def _celonis_schema_fields(body: Any) -> list[dict[str, str]]:
    if not isinstance(body, dict):
        raise ConnectorError("provider_invalid_response", "Celonis returned an invalid record schema.")
    schema = body.get("content") if isinstance(body.get("content"), dict) else body
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for collection in ("attributes", "augmentedAttributes", "flags", "fields"):
        values = schema.get(collection)
        if not isinstance(values, list):
            continue
        for field in values:
            if not isinstance(field, dict):
                continue
            field_id = field.get("id")
            if not isinstance(field_id, str) or not field_id or len(field_id) > 255 or field_id in seen:
                continue
            field_name = field.get("name")
            field_type = field.get("type")
            if not isinstance(field_type, str) or not field_type.strip():
                continue
            seen.add(field_id)
            result.append({
                "id": field_id,
                "name": str(field_name or field_id)[:255],
                "type": field_type.strip()[:40],
            })
            if len(result) >= 300:
                return result
    return result


def _celonis_discovered_resources(
    client: httpx.Client,
    base: str,
    token: str,
) -> tuple[tuple[DiscoveredResource, ...], bool]:
    headers = _bearer(token)
    api = f"{base}/intelligence/api"
    page_size = 100
    max_model_pages = 3
    max_resources = 100
    models: list[dict[str, Any]] = []
    model_total: int | None = None
    partial = False
    for page in range(max_model_pages):
        body = _json(client, "GET", f"{api}/knowledge-models", headers=headers, params={"page": page, "pageSize": page_size})
        items, total = _celonis_page_items(body)
        if model_total is None:
            model_total = total
        models.extend(items)
        if (model_total is not None and len(models) >= model_total) or len(items) < page_size:
            break
    if model_total is not None and len(models) < model_total:
        partial = True
    elif model_total is None and len(models) >= page_size * max_model_pages:
        partial = True

    resources: list[DiscoveredResource] = []
    for model in models:
        model_id = model.get("id")
        if not isinstance(model_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,255}", model_id):
            partial = True
            continue
        model_name = str(model.get("name") or model_id)[:180]
        model_records: list[dict[str, Any]] = []
        record_total: int | None = None
        for page in range(2):
            body = _json(
                client, "GET", f"{api}/knowledge-models/{quote(model_id, safe='')}/records",
                headers=headers, params={"page": page, "pageSize": page_size},
            )
            items, total = _celonis_page_items(body)
            if record_total is None:
                record_total = total
            model_records.extend(items)
            if (record_total is not None and len(model_records) >= record_total) or len(items) < page_size:
                break
        if record_total is not None and len(model_records) < record_total:
            partial = True
        elif record_total is None and len(model_records) >= page_size * 2:
            partial = True

        for record in model_records:
            if len(resources) >= max_resources:
                partial = True
                break
            record_id = record.get("id")
            if not isinstance(record_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,255}", record_id):
                partial = True
                continue
            external_id = f"{model_id}:{record_id}"
            if len(external_id) > 255:
                partial = True
                continue
            schema_body = _json(
                client, "GET",
                f"{api}/knowledge-models/{quote(model_id, safe='')}/records/{quote(record_id, safe='')}",
                headers=headers,
            )
            fields = _celonis_schema_fields(schema_body)
            resources.append(DiscoveredResource(
                resource_type="celonis_process_record",
                external_id=external_id,
                name=f"{model_name} / {str(record.get('name') or record_id)[:180]}"[:255],
                metadata={
                    "knowledge_model_id": model_id,
                    "knowledge_model_name": model_name,
                    "record_id": record_id,
                    "record_name": str(record.get("name") or record_id)[:180],
                    "fields": fields,
                },
            ))
        if len(resources) >= max_resources:
            break
    return tuple(resources), partial


def _json_with_response(
    client: httpx.Client,
    method: str,
    url: str,
    **kwargs: Any,
) -> tuple[dict[str, Any] | list[Any], httpx.Response]:
    try:
        response = client.request(method, url, **kwargs)
    except httpx.TimeoutException:
        raise ConnectorError("provider_timeout", "The provider did not respond in time.") from None
    except httpx.HTTPError:
        raise ConnectorError("provider_unreachable", "EngOS could not reach the provider endpoint.") from None
    if response.is_redirect:
        raise ConnectorError("provider_redirect", "The provider redirected the request; verify the configured provider URL.")
    if response.status_code in (401, 403):
        raise ConnectorError("invalid_credentials", "The provider rejected these credentials or their permissions are insufficient.")
    if response.status_code == 429:
        raise ConnectorError("provider_rate_limited", "The provider is rate limiting this connection. Retry later.")
    if response.status_code >= 400:
        raise ConnectorError("provider_request_failed", f"The provider returned HTTP {response.status_code}.")
    try:
        body = response.json()
    except ValueError:
        raise ConnectorError("provider_invalid_response", "The provider returned an unexpected response.") from None
    if not isinstance(body, (dict, list)):
        raise ConnectorError("provider_invalid_response", "The provider returned an unexpected response.")
    return body, response


def _json(client: httpx.Client, method: str, url: str, **kwargs: Any) -> dict[str, Any] | list[Any]:
    body, _response = _json_with_response(client, method, url, **kwargs)
    return body


def _resources(items: list[dict[str, Any]], kind: str, *, id_field: str, name_field: str, url_field: str | None = None) -> tuple[DiscoveredResource, ...]:
    result: list[DiscoveredResource] = []
    for item in items:
        external_id = item.get(id_field)
        if external_id is None:
            continue
        raw_name = item.get(name_field) or str(external_id)
        result.append(DiscoveredResource(
            resource_type=kind,
            external_id=str(external_id)[:255],
            name=str(raw_name)[:255],
            url=str(item[url_field])[:2000] if url_field and item.get(url_field) else None,
            metadata={key: item[key] for key in ("key", "state", "visibility", "path", "full_name", "projectKey", "projectId", "orgIdentifier") if key in item},
        ))
    return tuple(result[:500])


def _jira_scrum_board_resources(
    client: httpx.Client,
    base: str,
    auth: httpx.Auth,
    projects: list[dict[str, Any]],
) -> tuple[tuple[DiscoveredResource, ...], bool]:
    """Discover project-scoped Scrum boards without mixing other project scope."""
    project_refs = [
        (str(item.get("key") or item.get("id") or ""), str(item.get("key") or ""), str(item.get("id") or ""), str(item.get("name") or ""))
        for item in projects[:100]
        if isinstance(item, dict)
    ]
    project_refs = [item for item in project_refs if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", item[0])]

    def discover(project: tuple[str, str, str, str]) -> tuple[list[DiscoveredResource], bool]:
        project_ref, project_key, project_id, project_name = project
        try:
            response = _json(
                client,
                "GET",
                f"{base}/rest/agile/1.0/board",
                auth=auth,
                params={"projectKeyOrId": project_ref, "type": "scrum", "startAt": 0, "maxResults": 100},
            )
        except ConnectorError:
            return [], True
        values = response.get("values") if isinstance(response, dict) else None
        if not isinstance(values, list):
            return [], True
        partial = isinstance(response, dict) and isinstance(response.get("total"), int) and response["total"] > len(values)
        discovered: list[DiscoveredResource] = []
        for board in values:
            if not isinstance(board, dict) or str(board.get("type") or "").casefold() != "scrum":
                continue
            board_id = board.get("id")
            if board_id is None or not re.fullmatch(r"\d{1,12}", str(board_id)):
                continue
            board_name = str(board.get("name") or board_id)[:220]
            discovered.append(DiscoveredResource(
                resource_type="jira_board",
                external_id=str(board_id),
                name=f"{project_key or project_name or project_ref} · {board_name}"[:255],
                url=str(board.get("self"))[:2000] if board.get("self") else None,
                metadata={
                    "project_ref": project_ref,
                    "project_key": project_key,
                    "project_id": project_id,
                    "board_type": "scrum",
                },
            ))
        return discovered, partial

    if not project_refs:
        return (), False
    results: list[DiscoveredResource] = []
    partial = False
    with ThreadPoolExecutor(max_workers=min(5, len(project_refs))) as executor:
        for discovered, failed_or_truncated in executor.map(discover, project_refs):
            partial = partial or failed_or_truncated
            results.extend(discovered)
    by_board_id: dict[str, DiscoveredResource] = {}
    for resource in results:
        by_board_id.setdefault(resource.external_id, resource)
    ordered = sorted(by_board_id.values(), key=lambda item: (item.name.casefold(), item.external_id))
    return tuple(ordered[:300]), partial or len(ordered) > 300


def _ado_team_resources(
    client: httpx.Client,
    base: str,
    auth: httpx.Auth,
    projects: list[dict[str, Any]],
) -> tuple[tuple[DiscoveredResource, ...], bool]:
    """Discover teams under the verified Azure DevOps projects."""
    project_scopes = [
        (str(item.get("id") or ""), str(item.get("name") or ""))
        for item in projects[:100]
        if isinstance(item, dict)
    ]
    project_scopes = [item for item in project_scopes if re.fullmatch(r"[A-Fa-f0-9-]{36}", item[0])]

    def discover(project: tuple[str, str]) -> tuple[list[DiscoveredResource], bool]:
        project_id, project_name = project
        try:
            response = _json(
                client,
                "GET",
                f"{base}/_apis/projects/{quote(project_id, safe='')}/teams",
                auth=auth,
                params={"api-version": "7.1", "$top": 100, "$skip": 0},
            )
        except ConnectorError:
            return [], True
        values = response.get("value") if isinstance(response, dict) else None
        if not isinstance(values, list):
            return [], True
        count = response.get("count") if isinstance(response, dict) else None
        partial = isinstance(count, int) and not isinstance(count, bool) and count > len(values)
        discovered: list[DiscoveredResource] = []
        for team in values:
            if not isinstance(team, dict):
                continue
            team_id = str(team.get("id") or "")
            if not re.fullmatch(r"[A-Fa-f0-9-]{36}", team_id):
                continue
            team_name = str(team.get("name") or team_id)[:180]
            discovered.append(DiscoveredResource(
                resource_type="ado_team",
                external_id=team_id,
                name=f"{project_name or project_id} · {team_name}"[:255],
                url=str(team.get("url"))[:2000] if team.get("url") else None,
                metadata={
                    "project_id": project_id,
                    "project_name": project_name[:180],
                    "team_name": team_name,
                },
            ))
        return discovered, partial

    if not project_scopes:
        return (), False
    results: list[DiscoveredResource] = []
    partial = False
    with ThreadPoolExecutor(max_workers=min(5, len(project_scopes))) as executor:
        for discovered, failed_or_truncated in executor.map(discover, project_scopes):
            partial = partial or failed_or_truncated
            results.extend(discovered)
    by_team_id: dict[str, DiscoveredResource] = {}
    for resource in results:
        by_team_id.setdefault(resource.external_id, resource)
    ordered = sorted(by_team_id.values(), key=lambda item: (item.name.casefold(), item.external_id))
    return tuple(ordered[:300]), partial or len(ordered) > 300


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token.strip()}"}


class _BearerAuth(httpx.Auth):
    def __init__(self, token: str):
        self.token = token.strip()

    def auth_flow(self, request: httpx.Request):
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


def _basic(user: str, password: str) -> httpx.BasicAuth:
    return httpx.BasicAuth(user, password)


def _jira_api_base(credentials: dict[str, str]) -> str:
    cloud_id = credentials.get("cloud_id", "").strip()
    if cloud_id:
        if not re.fullmatch(r"[A-Fa-f0-9-]{16,80}", cloud_id):
            raise ConnectorError("invalid_configuration", "The authorized Jira site identifier is invalid.")
        return f"https://api.atlassian.com/ex/jira/{quote(cloud_id, safe='')}"
    return _custom_url(credentials.get("base_url", ""), provider="Jira", allowed_suffixes=("atlassian.net",))


def _jira_web_base(credentials: dict[str, str]) -> str:
    site_url = credentials.get("jira_site_url", "") or credentials.get("base_url", "")
    return _custom_url(site_url, provider="Jira", allowed_suffixes=("atlassian.net",))


def _jira_auth(credentials: dict[str, str]) -> httpx.Auth:
    access_token = credentials.get("access_token", "").strip()
    if access_token:
        return _BearerAuth(access_token)
    return _basic(credentials.get("email", ""), credentials.get("api_token", ""))


def _ado_auth(credentials: dict[str, str]) -> httpx.Auth:
    access_token = credentials.get("access_token", "").strip()
    if access_token:
        return _BearerAuth(access_token)
    return _basic("", credentials.get("personal_access_token", ""))


def _testrail_api_url(base: str, method: str) -> str:
    return f"{base.rstrip('/')}/index.php?/api/v2/{method.lstrip('/')}"


def _testrail_project_resources(
    client: httpx.Client,
    base: str,
    auth: httpx.BasicAuth,
) -> tuple[tuple[DiscoveredResource, ...], bool]:
    page_size = 250
    maximum = 500
    offset = 0
    resources: list[DiscoveredResource] = []
    seen_ids: set[str] = set()
    complete = True
    while offset < maximum:
        limit = min(page_size, maximum - offset)
        query = urlencode({"is_completed": 0, "limit": limit, "offset": offset})
        response = _json(
            client,
            "GET",
            f"{_testrail_api_url(base, 'get_projects')}&{query}",
            auth=auth,
        )
        items = response.get("projects") if isinstance(response, dict) else response
        if not isinstance(items, list):
            raise ConnectorError("provider_invalid_response", "TestRail returned an invalid project inventory.")
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            raw_id = item.get("id")
            if isinstance(raw_id, bool) or not re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_id or "")):
                continue
            project_id = str(raw_id)
            if project_id in seen_ids:
                continue
            seen_ids.add(project_id)
            project_name = str(item.get("name") or f"TestRail project {project_id}")[:255]
            resources.append(DiscoveredResource(
                resource_type="testrail_project",
                external_id=project_id,
                name=project_name,
                url=f"{base}/index.php?/projects/overview/{project_id}",
                metadata={"suite_mode": item.get("suite_mode")} if isinstance(item.get("suite_mode"), int) else {},
            ))
        if isinstance(response, dict):
            links = response.get("_links") if isinstance(response.get("_links"), dict) else {}
            has_next = isinstance(links.get("next"), str) and bool(links["next"].strip())
        else:
            has_next = len(items) >= limit
        if not has_next or len(items) < limit:
            break
        offset += len(items)
        if offset >= maximum:
            complete = False
    return tuple(resources), complete


def _google_token(values: dict[str, str]) -> str:
    token = values.get("access_token", "").strip()
    if token:
        return token
    raise ConnectorError("missing_configuration", "A Google OAuth access token is required. Reconnect after authorizing the Google account.")


def _microsoft_token(values: dict[str, str]) -> str:
    token = values.get("access_token", "").strip()
    if token:
        return token
    raise ConnectorError("missing_configuration", "A Microsoft Graph access token is required. Reconnect after authorizing the Microsoft account.")


def _aws_signed_request(values: dict[str, str], target: str, body: str, *, service: str, region: str) -> str:
    """Sign and send an AWS JSON protocol request without logging credentials."""
    _require(values, "access_key_id", "secret_access_key")
    host = f"{service}.{region}.amazonaws.com"
    endpoint = f"https://{host}/"
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    content_type = "application/x-amz-json-1.1"
    payload_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
    canonical_headers = f"content-type:{content_type}\nhost:{host}\nx-amz-date:{amz_date}\nx-amz-target:{target}\n"
    signed_headers = "content-type;host;x-amz-date;x-amz-target"
    canonical_request = f"POST\n/\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
    scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "AWS4-HMAC-SHA256\n" + amz_date + "\n" + scope + "\n" + hashlib.sha256(canonical_request.encode()).hexdigest()
    secret = values["secret_access_key"].encode("utf-8")
    date_key = hmac.new(b"AWS4" + secret, date_stamp.encode(), hashlib.sha256).digest()
    region_key = hmac.new(date_key, region.encode(), hashlib.sha256).digest()
    service_key = hmac.new(region_key, service.encode(), hashlib.sha256).digest()
    signing_key = hmac.new(service_key, b"aws4_request", hashlib.sha256).digest()
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    authorization = (
        f"AWS4-HMAC-SHA256 Credential={values['access_key_id']}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    try:
        response = httpx.post(endpoint, content=body, timeout=12.0, follow_redirects=False, headers={
            "Content-Type": content_type,
            "Host": host,
            "X-Amz-Date": amz_date,
            "X-Amz-Target": target,
            "Authorization": authorization,
        })
    except httpx.HTTPError:
        raise ConnectorError("provider_unreachable", "EngOS could not reach the AWS API.") from None
    if response.status_code in (401, 403):
        raise ConnectorError("invalid_credentials", "AWS rejected these credentials or permissions.")
    if response.status_code >= 400:
        raise ConnectorError("provider_request_failed", f"AWS returned HTTP {response.status_code}.")
    return response.text


def _aws_account(values: dict[str, str]) -> tuple[str, str]:
    region = values.get("region", "us-east-1").strip() or "us-east-1"
    if not re.fullmatch(r"[a-z]{2}(?:-gov)?-[a-z]+-\d", region):
        raise ConnectorError("invalid_configuration", "Enter a valid AWS region.")
    body = urlencode({"Action": "GetCallerIdentity", "Version": "2011-06-15"})
    host = f"sts.{region}.amazonaws.com"
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    content_type = "application/x-www-form-urlencoded; charset=utf-8"
    payload_hash = hashlib.sha256(body.encode()).hexdigest()
    headers = f"content-type:{content_type}\nhost:{host}\nx-amz-date:{amz_date}\n"
    signed = "content-type;host;x-amz-date"
    canonical = f"POST\n/\n\n{headers}\n{signed}\n{payload_hash}"
    scope = f"{date_stamp}/{region}/sts/aws4_request"
    to_sign = "AWS4-HMAC-SHA256\n" + amz_date + "\n" + scope + "\n" + hashlib.sha256(canonical.encode()).hexdigest()
    secret = values["secret_access_key"].encode()
    key = hmac.new(b"AWS4" + secret, date_stamp.encode(), hashlib.sha256).digest()
    key = hmac.new(key, region.encode(), hashlib.sha256).digest()
    key = hmac.new(key, b"sts", hashlib.sha256).digest()
    key = hmac.new(key, b"aws4_request", hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    auth = f"AWS4-HMAC-SHA256 Credential={values['access_key_id']}/{scope}, SignedHeaders={signed}, Signature={signature}"
    try:
        response = httpx.post(f"https://{host}/", content=body, timeout=12.0, follow_redirects=False, headers={
            "Content-Type": content_type, "Host": host, "X-Amz-Date": amz_date, "Authorization": auth,
        })
    except httpx.HTTPError:
        raise ConnectorError("provider_unreachable", "EngOS could not reach AWS STS.") from None
    if response.status_code in (401, 403):
        raise ConnectorError("invalid_credentials", "AWS rejected these credentials or permissions.")
    if response.status_code >= 400:
        raise ConnectorError("provider_request_failed", f"AWS STS returned HTTP {response.status_code}.")
    try:
        root = fromstring(response.text, forbid_dtd=True)
        account = root.findtext(".//Account") or ""
        arn = root.findtext(".//Arn") or ""
    except (ParseError, DefusedXmlException):
        account = arn = ""
    if not account:
        raise ConnectorError("provider_invalid_response", "AWS STS did not return an account identity.")
    return account, arn


def _gcp_token(values: dict[str, str]) -> str:
    raw = values.get("service_account_json", "").strip()
    if raw:
        try:
            service_account = json.loads(raw)
            email = service_account["client_email"]
            private_key = service_account["private_key"]
            token_url = service_account.get("token_uri", "https://oauth2.googleapis.com/token")
            if token_url != "https://oauth2.googleapis.com/token":
                raise ConnectorError("invalid_credentials", "The Google service-account token endpoint is not supported.")
            now = int(datetime.now(timezone.utc).timestamp())
            assertion = jwt.encode({
                "iss": email,
                "scope": "https://www.googleapis.com/auth/cloud-platform",
                "aud": token_url,
                "iat": now,
                "exp": now + 3600,
            }, private_key, algorithm="RS256", headers={"kid": service_account.get("private_key_id", "")})
        except (KeyError, ValueError, TypeError, jwt.PyJWTError):
            raise ConnectorError("invalid_credentials", "The Google service-account JSON is invalid.") from None
        try:
            response = httpx.post(token_url, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}, timeout=12.0, follow_redirects=False)
            response.raise_for_status()
            token = response.json().get("access_token")
        except (httpx.HTTPError, ValueError):
            raise ConnectorError("invalid_credentials", "Google could not exchange this service-account credential.") from None
        if not token:
            raise ConnectorError("provider_invalid_response", "Google did not issue an access token.")
        return str(token)
    if values.get("access_token", "").strip():
        return values["access_token"].strip()
    raise ConnectorError("missing_configuration", "A Google service-account JSON key or OAuth access token is required.")


def _azure_token(values: dict[str, str]) -> str:
    _require(values, "tenant_id", "client_id", "client_secret")
    tenant = quote(values["tenant_id"].strip(), safe="")
    try:
        response = httpx.post(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            data={"grant_type": "client_credentials", "client_id": values["client_id"], "client_secret": values["client_secret"], "scope": "https://management.azure.com/.default"},
            timeout=12.0,
            follow_redirects=False,
        )
        if response.status_code >= 400:
            raise ConnectorError("invalid_credentials", "Microsoft Entra ID rejected these service-principal credentials.")
        return str(response.json().get("access_token", ""))
    except ConnectorError:
        raise
    except (httpx.HTTPError, ValueError):
        raise ConnectorError("provider_unreachable", "EngOS could not obtain an Azure management token.") from None


def verify_and_discover(provider: str, credentials: dict[str, str]) -> VerifiedAccount:
    """Verify credentials against the source before saving them and expose resources."""
    if not isinstance(credentials, dict) or len(credentials) > 32:
        raise ConnectorError("invalid_configuration", "The connection configuration is invalid.")
    clean = {str(key): str(value)[:16000] for key, value in credentials.items() if value is not None}
    with _client() as client:
        if provider == "testrail":
            _require(clean, "base_url", "email", "api_key")
            base = _custom_url(clean["base_url"], provider="TestRail", allowed_suffixes=("testrail.io",))
            auth = _basic(clean["email"].strip(), clean["api_key"].strip())
            resources, project_discovery_complete = _testrail_project_resources(client, base, auth)
            host = urlparse(base).hostname or "TestRail"
            return VerifiedAccount(
                base,
                host[:255],
                resources,
                {"base_url": base, "project_discovery_status": "complete" if project_discovery_complete else "partial"},
            )

        if provider == "jira":
            if clean.get("access_token"):
                _require(clean, "access_token", "cloud_id", "base_url")
            else:
                _require(clean, "base_url", "email", "api_token")
            base = _jira_api_base(clean)
            auth = _jira_auth(clean)
            account = _json(client, "GET", f"{base}/rest/api/3/myself", auth=auth)
            projects = _json(client, "GET", f"{base}/rest/api/3/project/search", auth=auth, params={"maxResults": 100})
            items = projects.get("values", []) if isinstance(projects, dict) else []
            resources = _resources(items, "board_project", id_field="id", name_field="name", url_field="self")
            scrum_boards, board_discovery_partial = _jira_scrum_board_resources(client, base, auth, items)
            safe_settings = {
                "base_url": _jira_web_base(clean),
                "sprint_board_discovery_status": "partial" if board_discovery_partial else "complete",
            }
            if clean.get("cloud_id"):
                safe_settings["cloud_id"] = clean["cloud_id"]
            return VerifiedAccount(
                str(account.get("accountId", account.get("emailAddress", "jira-account"))),
                str(account.get("displayName", account.get("emailAddress", "Jira account"))),
                resources + scrum_boards,
                safe_settings,
            )

        if provider in {"azure_devops", "azure_pipelines"}:
            _require(clean, "organization_url", "access_token" if provider == "azure_devops" and clean.get("access_token") else "personal_access_token")
            base = _custom_url(clean["organization_url"], provider="Azure DevOps", allowed_suffixes=("dev.azure.com", "visualstudio.com"))
            auth = _ado_auth(clean) if provider == "azure_devops" else _basic("", clean["personal_access_token"])
            response = _json(client, "GET", f"{base}/_apis/projects", auth=auth, params={"api-version": "7.1", "$top": 100})
            items = response.get("value", []) if isinstance(response, dict) else []
            resources = _resources(items, "ado_project", id_field="id", name_field="name", url_field="url")
            safe_settings = {"organization_url": base}
            if provider == "azure_devops":
                teams, partial_team_discovery = _ado_team_resources(client, base, auth, items)
                resources = resources + teams
                safe_settings["team_discovery_status"] = "partial" if partial_team_discovery else "complete"
            account_id = urlparse(base).path.strip("/").split("/")[-1] or urlparse(base).hostname or "ado-account"
            return VerifiedAccount(str(account_id), str(account_id), resources, safe_settings)

        if provider in {"github", "github_actions"}:
            _require(clean, "personal_access_token")
            headers = _bearer(clean["personal_access_token"])
            account = _json(client, "GET", "https://api.github.com/user", headers=headers)
            repos = _json(client, "GET", "https://api.github.com/user/repos", headers=headers, params={"per_page": 100, "sort": "updated", "affiliation": "owner,collaborator,organization_member"})
            resources = _resources(repos if isinstance(repos, list) else [], "repository", id_field="full_name", name_field="full_name", url_field="html_url")
            return VerifiedAccount(str(account.get("id", "github-user")), str(account.get("login", "GitHub user")), resources, {})

        if provider == "celonis":
            _require(clean, "base_url", "client_id", "client_secret")
            base = _celonis_base(clean["base_url"])
            token = _celonis_token(client, base, clean)
            resources, discovery_partial = _celonis_discovered_resources(client, base, token)
            host = urlparse(base).hostname or "Celonis"
            return VerifiedAccount(
                host[:255],
                f"Celonis ({host})"[:255],
                resources,
                {
                    "base_url": base,
                    "process_discovery_status": "partial" if discovery_partial else "complete",
                },
            )

        if provider == "bamboohr":
            _require(clean, "company_domain", "access_token" if clean.get("access_token") else "api_key")
            base = _bamboohr_base(clean["company_domain"])
            company_domain = base.removeprefix("https://").removesuffix(".bamboohr.com")
            if clean.get("access_token"):
                _bamboohr_verify_employee_dataset(
                    client,
                    base,
                    None,
                    headers=_bearer(clean["access_token"].strip()),
                )
            else:
                _bamboohr_verify_employee_dataset(client, base, _basic(clean["api_key"].strip(), "x"))
            resource = DiscoveredResource(
                resource_type="bamboohr_employee_roster",
                external_id="employee",
                name="BambooHR employee roster",
                url=f"{base}/home/company",
                metadata={"company_domain": company_domain, "dataset": "employee"},
            )
            return VerifiedAccount(
                company_domain,
                f"BambooHR · {company_domain}"[:255],
                (resource,),
                {"company_domain": company_domain},
            )

        if provider == "posthog":
            if clean.get("access_token"):
                _require(clean, "base_url", "access_token")
                base = _posthog_base(clean["base_url"])
                headers = _bearer(clean["access_token"].strip())
                identity = _json(client, "GET", f"{base}/oauth/userinfo/", headers=headers)
                subject = identity.get("sub") if isinstance(identity, dict) else None
                if not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
                    raise ConnectorError("provider_invalid_response", "PostHog did not return a valid connected account identity.")
                resources, project_discovery_complete = _posthog_project_resources(client, base, headers)
                if not resources:
                    raise ConnectorError("no_accessible_projects", "No accessible PostHog projects were found for this account.")
                region = "EU" if urlparse(base).hostname == "eu.posthog.com" else "US"
                account_hash = hashlib.sha256(subject.encode("utf-8")).hexdigest()[:40]
                return VerifiedAccount(
                    f"posthog-{region.casefold()}-{account_hash}",
                    f"PostHog {region} Cloud account",
                    resources,
                    {
                        "base_url": base,
                        "project_discovery_status": "complete" if project_discovery_complete else "partial",
                    },
                )

            _require(clean, "base_url", "project_id", "personal_api_key")
            base = _posthog_base(clean["base_url"])
            project_id = clean["project_id"].strip()
            if not re.fullmatch(r"[1-9][0-9]{0,17}", project_id):
                raise ConnectorError("invalid_configuration", "Enter a numeric PostHog project ID.")
            headers = _bearer(clean["personal_api_key"])
            event_names, inventory_complete, event_count = _posthog_event_definitions(
                client, base, project_id, headers,
            )
            event_property_names: list[str] = []
            property_inventory_complete = False
            property_inventory_status = "unavailable"
            property_count: int | None = None
            try:
                event_property_names, property_inventory_complete, property_count = _posthog_event_properties(
                    client, base, project_id, headers,
                )
                property_inventory_status = "complete" if property_inventory_complete else "incomplete"
            except ConnectorError as error:
                property_inventory_status = "permission_unavailable" if error.code == "invalid_credentials" else "unavailable"
            resource = DiscoveredResource(
                resource_type="posthog_project",
                external_id=project_id,
                name=f"PostHog project {project_id}",
                url=f"{base}/project/{project_id}",
                metadata={
                    "project_id": project_id,
                    "event_names": event_names,
                    "event_inventory_complete": inventory_complete,
                    "event_count": event_count,
                    "event_property_names": event_property_names,
                    "event_property_inventory_complete": property_inventory_complete,
                    "event_property_inventory_status": property_inventory_status,
                    "event_property_count": property_count,
                },
            )
            return VerifiedAccount(
                project_id,
                f"PostHog project {project_id}",
                (resource,),
                {"base_url": base, "project_id": project_id},
            )

        if provider == "surveymonkey":
            _require(clean, "base_url", "access_token")
            base = _surveymonkey_base(clean["base_url"])
            resources, discovery_partial, survey_total = _surveymonkey_survey_resources(
                client,
                base,
                {**_bearer(clean["access_token"].strip()), "Accept": "application/json"},
            )
            return VerifiedAccount(
                "surveymonkey-account",
                "SurveyMonkey",
                resources,
                {
                    "base_url": base,
                    "survey_discovery_status": "partial" if discovery_partial else "complete",
                    "survey_count": min(survey_total, MAX_SURVEYMONKEY_SURVEYS),
                },
            )

        if provider == "sonarqube":
            _require(clean, "base_url", "api_token")
            base = _custom_url(
                clean["base_url"],
                provider="SonarQube",
                allowed_suffixes=("sonarcloud.io", "sonarqube.us"),
            )
            host = (urlparse(base).hostname or "").lower()
            organization = clean.get("organization", "").strip()
            cloud_host = host == "sonarcloud.io" or host.endswith(".sonarcloud.io") or host == "sonarqube.us"
            if cloud_host and not organization:
                raise ConnectorError("missing_configuration", "Enter the SonarQube Cloud organization key.")
            if organization and not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", organization):
                raise ConnectorError("invalid_configuration", "The SonarQube organization key is invalid.")
            headers = _bearer(clean["api_token"])
            auth_data = _json(client, "GET", f"{base}/api/authentication/validate", headers=headers)
            if not isinstance(auth_data, dict) or auth_data.get("valid") is not True:
                raise ConnectorError("invalid_credentials", "SonarQube rejected this token or it lacks access to the selected projects.")

            resources: list[DiscoveredResource] = []
            seen_keys: set[str] = set()
            page_size = 100
            max_pages = 5
            page_count = 1
            partial = False
            for page in range(1, max_pages + 1):
                params: dict[str, Any] = {"qualifiers": "TRK", "p": page, "ps": page_size}
                if organization:
                    params["organization"] = organization
                response = _json(client, "GET", f"{base}/api/projects/search", headers=headers, params=params)
                components = response.get("components") if isinstance(response, dict) else None
                paging = response.get("paging") if isinstance(response, dict) else None
                if not isinstance(components, list) or not isinstance(paging, dict):
                    raise ConnectorError("provider_invalid_response", "SonarQube returned an incomplete project inventory.")
                reported_pages = paging.get("pageCount")
                if type(reported_pages) is int and reported_pages >= 1:
                    page_count = reported_pages
                for item in components:
                    if not isinstance(item, dict):
                        partial = True
                        continue
                    key = item.get("key")
                    if item.get("qualifier") != "TRK":
                        continue
                    if not isinstance(key, str) or len(key) > 255 or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,255}", key):
                        partial = True
                        continue
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    name = str(item.get("name") or key)[:255]
                    resources.append(DiscoveredResource(
                        resource_type="sonarqube_project",
                        external_id=key,
                        name=name,
                        url=f"{base}/dashboard?id={quote(key, safe='')}",
                        metadata={"projectKey": key, "visibility": item.get("visibility")},
                    ))
                if page >= page_count:
                    break
                if page == max_pages:
                    partial = True
            if page_count > max_pages:
                partial = True
            return VerifiedAccount(
                f"{host}:{organization}"[:255],
                organization or host or "SonarQube",
                tuple(resources),
                {
                    "base_url": base,
                    "organization": organization,
                    "project_discovery_status": "partial" if partial else "complete",
                },
            )

        if provider == "slack":
            _require(clean, "bot_token")
            headers = _bearer(clean["bot_token"])
            account = _json(client, "POST", "https://slack.com/api/auth.test", headers=headers)
            if not account.get("ok"):
                raise ConnectorError("invalid_credentials", "Slack rejected this bot token or its scopes.")
            channel_data = _json(client, "GET", "https://slack.com/api/conversations.list", headers=headers, params={"limit": 200, "types": "public_channel,private_channel"})
            if not channel_data.get("ok"):
                raise ConnectorError("insufficient_permissions", "The Slack token cannot list channels.")
            resources = _resources(channel_data.get("channels", []), "channel", id_field="id", name_field="name")
            return VerifiedAccount(str(account.get("team_id", "slack-team")), str(account.get("team", account.get("user", "Slack workspace"))), resources, {})

        if provider in {"microsoft_teams", "outlook"}:
            token = _microsoft_token(clean)
            headers = _bearer(token)
            me = _json(client, "GET", "https://graph.microsoft.com/v1.0/me", headers=headers, params={"$select": "id,displayName,userPrincipalName"})
            if provider == "microsoft_teams":
                data = _json(client, "GET", "https://graph.microsoft.com/v1.0/me/joinedTeams", headers=headers, params={"$select": "id,displayName"})
                resources = _resources(data.get("value", []) if isinstance(data, dict) else [], "team", id_field="id", name_field="displayName")
            else:
                data = _json(client, "GET", "https://graph.microsoft.com/v1.0/me/mailFolders", headers=headers, params={"$select": "id,displayName", "$top": 100})
                resources = _resources(data.get("value", []) if isinstance(data, dict) else [], "mail_folder", id_field="id", name_field="displayName")
            return VerifiedAccount(str(me.get("id", "microsoft-user")), str(me.get("userPrincipalName", me.get("displayName", "Microsoft account"))), resources, {})

        if provider == "gmail":
            token = _google_token(clean)
            headers = _bearer(token)
            profile = _json(client, "GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile", headers=headers)
            labels = _json(client, "GET", "https://gmail.googleapis.com/gmail/v1/users/me/labels", headers=headers)
            resources = _resources(labels.get("labels", []) if isinstance(labels, dict) else [], "mail_label", id_field="id", name_field="name")
            return VerifiedAccount(str(profile.get("emailAddress", "google-user")), str(profile.get("emailAddress", "Google account")), resources, {})

        if provider == "google_meet":
            token = _google_token(clean)
            headers = _bearer(token)
            account = _json(client, "GET", "https://www.googleapis.com/oauth2/v3/userinfo", headers=headers)
            records = _json(client, "GET", "https://meet.googleapis.com/v2/conferenceRecords", headers=headers, params={"pageSize": 100})
            resources = _resources(records.get("conferenceRecords", []) if isinstance(records, dict) else [], "meeting_record", id_field="name", name_field="name")
            return VerifiedAccount(str(account.get("sub", account.get("email", "google-user"))), str(account.get("email", "Google account")), resources, {})

        if provider == "zoom":
            _require(clean, "access_token")
            headers = _bearer(clean["access_token"])
            account = _json(client, "GET", "https://api.zoom.us/v2/users/me", headers=headers)
            meetings = _json(client, "GET", "https://api.zoom.us/v2/users/me/meetings", headers=headers, params={"type": "scheduled", "page_size": 100})
            resources = _resources(meetings.get("meetings", []) if isinstance(meetings, dict) else [], "meeting", id_field="id", name_field="topic")
            return VerifiedAccount(str(account.get("id", "zoom-user")), str(account.get("email", account.get("first_name", "Zoom account"))), resources, {})

        if provider == "figma":
            if clean.get("access_token"):
                _require(clean, "access_token")
                headers = _bearer(clean["access_token"])
            else:
                _require(clean, "personal_access_token")
                headers = {"X-Figma-Token": clean["personal_access_token"]}
            account = _json(client, "GET", "https://api.figma.com/v1/me", headers=headers)
            resources: tuple[DiscoveredResource, ...] = ()
            team_id = clean.get("team_id", "").strip()
            if team_id:
                projects = _json(client, "GET", f"https://api.figma.com/v1/teams/{quote(team_id, safe='')}/projects", headers=headers)
                resources = _resources(projects.get("projects", []) if isinstance(projects, dict) else [], "figma_project", id_field="id", name_field="name")
            return VerifiedAccount(str(account.get("id", "figma-user")), str(account.get("email", account.get("handle", "Figma account"))), resources, {"team_id": team_id} if team_id else {})

        if provider == "aws":
            _require(clean, "access_key_id", "secret_access_key")
            account_id, arn = _aws_account(clean)
            region = clean.get("region", "us-east-1").strip() or "us-east-1"
            resources = (DiscoveredResource("aws_account", account_id, arn or account_id, metadata={"region": region}),)
            return VerifiedAccount(account_id, arn or account_id, resources, {"region": region})

        if provider == "gcp":
            token = _gcp_token(clean)
            projects = _json(client, "GET", "https://cloudresourcemanager.googleapis.com/v1/projects", headers=_bearer(token), params={"pageSize": 100})
            items = projects.get("projects", []) if isinstance(projects, dict) else []
            resources = _resources(items, "gcp_project", id_field="projectId", name_field="displayName")
            account_id = clean.get("project_id") or (resources[0].external_id if resources else "gcp-account")
            return VerifiedAccount(str(account_id), str(account_id), resources, {"project_id": clean.get("project_id", "")})

        if provider == "azure":
            token = _azure_token(clean)
            subscriptions = _json(client, "GET", "https://management.azure.com/subscriptions", headers=_bearer(token), params={"api-version": "2022-12-01"})
            items = subscriptions.get("value", []) if isinstance(subscriptions, dict) else []
            resources = _resources(items, "azure_subscription", id_field="subscriptionId", name_field="displayName")
            tenant = clean["tenant_id"].strip()
            return VerifiedAccount(tenant, tenant, resources, {"tenant_id": tenant})

        if provider == "jenkins":
            _require(clean, "base_url", "username", "api_token")
            base = _custom_url(clean["base_url"], provider="Jenkins")
            data = _json(client, "GET", f"{base}/api/json", auth=_basic(clean["username"], clean["api_token"]), params={"tree": "jobs[name,url,color]"})
            resources = _resources(data.get("jobs", []) if isinstance(data, dict) else [], "jenkins_job", id_field="url", name_field="name", url_field="url")
            return VerifiedAccount(base, urlparse(base).hostname or "Jenkins", resources, {"base_url": base, "username": clean["username"]})

        if provider == "circleci":
            _require(clean, "personal_access_token")
            headers = {"Circle-Token": clean["personal_access_token"]}
            account = _json(client, "GET", "https://circleci.com/api/v2/me", headers=headers)
            resources: tuple[DiscoveredResource, ...] = ()
            slug = clean.get("project_slug", "").strip()
            if slug:
                if len(slug) > 240 or not re.fullmatch(r"(?:gh|bb)/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", slug):
                    raise ConnectorError("invalid_configuration", "Enter a CircleCI project slug such as gh/organization/repository.")
                project = _json(client, "GET", f"https://circleci.com/api/v2/project/{quote(slug, safe='/')}", headers=headers)
                resources = (DiscoveredResource(
                    "circleci_project",
                    slug,
                    str(project.get("name", slug))[:300],
                    metadata={key: project[key] for key in ("slug", "name", "organization_name", "organization_slug", "provider_type") if key in project},
                ),)
            account_id = str(account.get("id", account.get("login", "circleci-account")))
            return VerifiedAccount(account_id, str(account.get("login", "CircleCI account")), resources, {"project_slug": slug} if slug else {})

        if provider == "gitlab_ci":
            base = _custom_url(clean.get("base_url", "https://gitlab.com"), provider="GitLab", allowed_suffixes=("gitlab.com",))
            if clean.get("access_token", "").strip():
                headers = _bearer(clean["access_token"])
            else:
                _require(clean, "personal_access_token")
                headers = {"PRIVATE-TOKEN": clean["personal_access_token"]}
            account = _json(client, "GET", f"{base}/api/v4/user", headers=headers)
            projects = _json(client, "GET", f"{base}/api/v4/projects", headers=headers, params={"membership": "true", "simple": "true", "per_page": 100, "order_by": "last_activity_at"})
            resources = _resources(projects if isinstance(projects, list) else [], "gitlab_project", id_field="id", name_field="path_with_namespace", url_field="web_url")
            return VerifiedAccount(str(account.get("id", "gitlab-user")), str(account.get("username", "GitLab account")), resources, {"base_url": base})

        if provider == "argocd":
            _require(clean, "base_url", "auth_token")
            base = _custom_url(clean["base_url"], provider="Argo CD")
            data = _json(client, "GET", f"{base}/api/v1/applications", headers=_bearer(clean["auth_token"]))
            apps = data.get("items", []) if isinstance(data, dict) else []
            resources = tuple(DiscoveredResource(
                "argocd_application",
                str(item.get("metadata", {}).get("name", ""))[:255],
                str(item.get("metadata", {}).get("name", "Argo CD application"))[:255],
                metadata={"sync": item.get("status", {}).get("sync", {}).get("status"), "health": item.get("status", {}).get("health", {}).get("status")},
            ) for item in apps if item.get("metadata", {}).get("name"))
            return VerifiedAccount(base, urlparse(base).hostname or "Argo CD", resources, {"base_url": base})

        if provider == "harness":
            _require(clean, "account_id", "api_key")
            base = _custom_url(clean.get("base_url", "https://app.harness.io"), provider="Harness", allowed_suffixes=("harness.io",))
            headers = {"x-api-key": clean["api_key"]}
            projects = _json(client, "GET", f"{base}/ng/api/projects", headers=headers, params={"accountIdentifier": clean["account_id"], "pageIndex": 0, "pageSize": 100})
            items = projects.get("data", {}).get("content", []) if isinstance(projects, dict) else []
            resources = _resources(items, "harness_project", id_field="identifier", name_field="name")
            return VerifiedAccount(clean["account_id"], clean["account_id"], resources, {"base_url": base, "account_id": clean["account_id"]})

        if provider == "prometheus":
            _require(clean, "base_url")
            base = _prometheus_private_url(clean["base_url"])
            data = _json(client, "GET", f"{base}/api/v1/label/__name__/values", params={"limit": 500})
            values = data.get("data", []) if isinstance(data, dict) else []
            resources = tuple(DiscoveredResource("prometheus_metric", str(item)[:255], str(item)[:255]) for item in values if isinstance(item, str))
            return VerifiedAccount(base, urlparse(base).hostname or "Prometheus", resources, {"base_url": base})

    raise ConnectorError("unsupported_provider", "This integration provider is not supported.")
