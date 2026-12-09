"""GitHub Projects (v2) as an explicitly mapped sprint source on the GitHub connection.

Only provider facts are persisted: iteration dates from the mapped Iteration field,
item membership from each item's value in that field, explicit Status option
mappings, and (optionally) the current value of an explicitly mapped number field.
GitHub Projects keeps no field history, so nothing here is reconstructed at a past
boundary; payloads say so and cards label it.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.integration_connectors import ConnectorError, DiscoveredResource, _json

GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
GITHUB_PROJECT_RESOURCE_TYPE = "github_project"
GITHUB_PROJECT_SOURCE = "github_projects"
GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY = "_engos_github_project_sprint_mapping"
GITHUB_PROJECT_ESTIMATE_UNITS = ("SP", "Effort", "Size")
GITHUB_PROJECT_ITEM_COUNT_UNIT = "Items"
GITHUB_PROJECT_ESTIMATE_BASIS = "github_projects_current_field_value"
GITHUB_PROJECT_ITEM_COUNT_BASIS = "github_projects_item_count"

MAX_GITHUB_PROJECTS_DISCOVERED = 50
MAX_GITHUB_PROJECT_FIELDS = 50
MAX_GITHUB_PROJECT_OPTIONS = 50
MAX_GITHUB_PROJECT_ITEM_PAGES = 5
GITHUB_PROJECT_ITEM_PAGE_SIZE = 100
MAX_GITHUB_PROJECT_ITEMS = MAX_GITHUB_PROJECT_ITEM_PAGES * GITHUB_PROJECT_ITEM_PAGE_SIZE
MAX_GITHUB_PROJECT_ITEM_FIELD_VALUES = 30
MAX_GITHUB_PROJECT_ITEM_LABELS = 20
MAX_GITHUB_PROJECT_COMPLETED_ITERATIONS = 12
MAX_GITHUB_PROJECT_CURRENT_ITERATIONS = 12
MAX_GITHUB_PROJECT_ITERATION_DAYS = 366
MAX_GITHUB_PROJECT_STATUS_EVENTS_PER_ITEM = 100
MAX_GITHUB_PROJECT_STATUS_EVENTS = 5000
GITHUB_PROJECT_HISTORY_STATUS_FIELD_NAME = "status"

_PROJECT_ID = re.compile(r"PVT_[A-Za-z0-9_-]{1,120}")
_NODE_ID = re.compile(r"[A-Za-z0-9_=-]{1,160}")
_ITERATION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")

_FIELD_SELECTION = f"""
fields(first: {MAX_GITHUB_PROJECT_FIELDS}) {{
  totalCount
  nodes {{
    __typename
    ... on ProjectV2IterationField {{ id name dataType }}
    ... on ProjectV2SingleSelectField {{ id name dataType options {{ id name }} }}
    ... on ProjectV2Field {{ id name dataType }}
  }}
}}
"""

_DISCOVERY_QUERY = """
query($login: String!, $first: Int!) {
  OWNER(login: $login) {
    projectsV2(first: $first, orderBy: {field: UPDATED_AT, direction: DESC}) {
      totalCount
      nodes { id number title url closed FIELDS }
    }
  }
}
"""

_CONFIGURATION_QUERY = """
query($id: ID!) {
  node(id: $id) {
    ... on ProjectV2 {
      id number title url closed
      fields(first: %d) {
        totalCount
        nodes {
          __typename
          ... on ProjectV2IterationField {
            id name
            configuration {
              duration startDay
              iterations { id title startDate duration }
              completedIterations { id title startDate duration }
            }
          }
          ... on ProjectV2SingleSelectField { id name options { id name } }
          ... on ProjectV2Field { id name dataType }
        }
      }
    }
  }
}
""" % MAX_GITHUB_PROJECT_FIELDS

_ITEMS_QUERY = """
query($id: ID!, $after: String) {
  node(id: $id) {
    ... on ProjectV2 {
      items(first: %d, after: $after) {
        totalCount
        pageInfo { hasNextPage endCursor }
        nodes {
          id type isArchived
          content {
            __typename
            ... on Issue {
              id number title url state stateReason closedAt
              repository { nameWithOwner }
              labels(first: %d) { totalCount nodes { name } }
              timelineItems(itemTypes: [PROJECT_V2_ITEM_STATUS_CHANGED_EVENT], first: %d) {
                pageInfo { hasNextPage }
                nodes { ... on ProjectV2ItemStatusChangedEvent { id createdAt previousStatus status project { id } } }
              }
            }
            ... on PullRequest {
              id number title url state merged mergedAt closedAt
              repository { nameWithOwner }
              labels(first: %d) { totalCount nodes { name } }
              timelineItems(itemTypes: [PROJECT_V2_ITEM_STATUS_CHANGED_EVENT], first: %d) {
                pageInfo { hasNextPage }
                nodes { ... on ProjectV2ItemStatusChangedEvent { id createdAt previousStatus status project { id } } }
              }
            }
            ... on DraftIssue { id title }
          }
          fieldValues(first: %d) {
            totalCount
            nodes {
              __typename
              ... on ProjectV2ItemFieldIterationValue { iterationId field { ... on ProjectV2IterationField { id } } }
              ... on ProjectV2ItemFieldSingleSelectValue { optionId field { ... on ProjectV2SingleSelectField { id } } }
              ... on ProjectV2ItemFieldNumberValue { number field { ... on ProjectV2Field { id } } }
            }
          }
        }
      }
    }
  }
}
""" % (
    GITHUB_PROJECT_ITEM_PAGE_SIZE,
    MAX_GITHUB_PROJECT_ITEM_LABELS,
    MAX_GITHUB_PROJECT_STATUS_EVENTS_PER_ITEM,
    MAX_GITHUB_PROJECT_ITEM_LABELS,
    MAX_GITHUB_PROJECT_STATUS_EVENTS_PER_ITEM,
    MAX_GITHUB_PROJECT_ITEM_FIELD_VALUES,
)


def _graphql(client: httpx.Client, token: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
    """POST a GraphQL query and fail closed on any GraphQL error."""
    body = _json(
        client,
        "POST",
        GITHUB_GRAPHQL_URL,
        headers={"Authorization": f"Bearer {token.strip()}", "Accept": "application/vnd.github+json"},
        json={"query": query, "variables": variables},
    )
    if not isinstance(body, dict):
        raise ConnectorError("provider_invalid_response", "GitHub returned an invalid GraphQL response.")
    errors = body.get("errors")
    if errors:
        types = {
            str(error.get("type") or "").upper()
            for error in errors if isinstance(error, dict)
        } if isinstance(errors, list) else set()
        if types & {"FORBIDDEN", "INSUFFICIENT_SCOPES"}:
            raise ConnectorError(
                "github_project_access_denied",
                "GitHub denied access to the project. Grant the EngOS GitHub App Projects: read on the owning organization.",
            )
        if "NOT_FOUND" in types:
            raise ConnectorError("github_project_not_found", "The selected GitHub Project is no longer available.")
        raise ConnectorError("provider_invalid_response", "GitHub returned an error for the project query.")
    data = body.get("data")
    if not isinstance(data, dict):
        raise ConnectorError("provider_invalid_response", "GitHub returned an invalid GraphQL response.")
    return data


def _field_inventory(raw_fields: Any) -> tuple[dict[str, list[dict[str, Any]]], bool]:
    inventory: dict[str, list[dict[str, Any]]] = {"iteration": [], "single_select": [], "number": []}
    if not isinstance(raw_fields, dict) or not isinstance(raw_fields.get("nodes"), list):
        return inventory, False
    nodes = raw_fields["nodes"]
    total = raw_fields.get("totalCount")
    complete = type(total) is int and total == len(nodes)
    seen: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict):
            complete = False
            continue
        field_id, name = node.get("id"), node.get("name")
        if not isinstance(field_id, str) or not _NODE_ID.fullmatch(field_id) or field_id in seen:
            complete = False
            continue
        if not isinstance(name, str) or not name.strip():
            complete = False
            continue
        seen.add(field_id)
        clean_name = " ".join(name.split())[:120]
        kind = node.get("__typename")
        if kind == "ProjectV2IterationField":
            inventory["iteration"].append({"id": field_id, "name": clean_name})
        elif kind == "ProjectV2SingleSelectField":
            options = node.get("options")
            if not isinstance(options, list) or len(options) > MAX_GITHUB_PROJECT_OPTIONS:
                complete = False
                continue
            clean_options = []
            option_ids: set[str] = set()
            for option in options:
                option_id = option.get("id") if isinstance(option, dict) else None
                option_name = option.get("name") if isinstance(option, dict) else None
                if (
                    not isinstance(option_id, str) or not _NODE_ID.fullmatch(option_id) or option_id in option_ids
                    or not isinstance(option_name, str) or not option_name.strip()
                ):
                    complete = False
                    continue
                option_ids.add(option_id)
                clean_options.append({"id": option_id, "name": " ".join(option_name.split())[:120]})
            inventory["single_select"].append({"id": field_id, "name": clean_name, "options": clean_options})
        elif kind == "ProjectV2Field" and node.get("dataType") == "NUMBER":
            inventory["number"].append({"id": field_id, "name": clean_name})
    return inventory, complete


def discover_github_projects(
    client: httpx.Client,
    token: str,
    owner_login: str,
    owner_type: str,
) -> tuple[tuple[DiscoveredResource, ...], str]:
    """Discover open Projects (v2) owned by the installation account.

    Returns the resources and a discovery status: complete, partial, or unavailable.
    Access problems never fail repository discovery.
    """
    if not _LOGIN.fullmatch(owner_login or ""):
        return (), "unavailable"
    owner_field = "organization" if str(owner_type).casefold() == "organization" else "user"
    query = _DISCOVERY_QUERY.replace("OWNER", owner_field).replace("FIELDS", _FIELD_SELECTION)
    try:
        data = _graphql(client, token, query, {"login": owner_login, "first": MAX_GITHUB_PROJECTS_DISCOVERED})
    except ConnectorError:
        return (), "unavailable"
    owner = data.get(owner_field)
    projects = owner.get("projectsV2") if isinstance(owner, dict) else None
    nodes = projects.get("nodes") if isinstance(projects, dict) else None
    if not isinstance(nodes, list):
        return (), "unavailable"
    total = projects.get("totalCount")
    complete = type(total) is int and total == len(nodes)
    resources: list[DiscoveredResource] = []
    for node in nodes:
        if not isinstance(node, dict):
            complete = False
            continue
        project_id, number, title = node.get("id"), node.get("number"), node.get("title")
        if (
            not isinstance(project_id, str) or not _PROJECT_ID.fullmatch(project_id)
            or type(number) is not int or number < 1
            or not isinstance(title, str) or not title.strip()
        ):
            complete = False
            continue
        if node.get("closed") is True:
            continue
        fields, fields_complete = _field_inventory(node.get("fields"))
        url = node.get("url")
        resources.append(DiscoveredResource(
            resource_type=GITHUB_PROJECT_RESOURCE_TYPE,
            external_id=project_id,
            name=f"{' '.join(title.split())[:200]} (#{number})",
            url=url if isinstance(url, str) and url.startswith("https://github.com/") else None,
            metadata={
                "owner_login": owner_login[:100],
                "owner_type": owner_field,
                "number": number,
                "fields": fields,
                "field_inventory_complete": fields_complete,
            },
        ))
    return tuple(resources), "complete" if complete else "partial"


def _clean_id_list(value: Any, allowed: set[str], label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_GITHUB_PROJECT_OPTIONS:
        raise ValueError(f"Choose valid {label} Status options.")
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str) or item not in allowed:
            raise ValueError(f"Choose {label} Status options from the selected Status field.")
        if item not in cleaned:
            cleaned.append(item)
    return cleaned


def clean_github_project_sprint_mapping(raw: Any, metadata: dict[str, Any]) -> dict[str, Any]:
    """Validate an explicit sprint mapping against the discovered project fields.

    An empty mapping clears it. A non-empty mapping must name an Iteration field, a
    Status single-select field and at least one done option. The optional estimate
    field must be a number field and needs an explicit unit; without one, velocity
    counts completed items.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("Enter a valid GitHub Project sprint mapping.")
    allowed_keys = {
        "iteration_field_id", "status_field_id", "done_option_ids", "in_progress_option_ids",
        "not_started_option_ids", "blocked_option_ids", "estimate_field_id", "estimate_unit",
    }
    if set(raw) - allowed_keys:
        raise ValueError("The GitHub Project sprint mapping contains unsupported settings.")
    if not any(raw.get(key) for key in allowed_keys):
        return {}
    fields = metadata.get("fields") if isinstance(metadata.get("fields"), dict) else {}
    iteration_fields = {
        field["id"] for field in fields.get("iteration", [])
        if isinstance(field, dict) and isinstance(field.get("id"), str)
    }
    status_fields = {
        field["id"]: {option["id"] for option in field.get("options", []) if isinstance(option, dict) and isinstance(option.get("id"), str)}
        for field in fields.get("single_select", [])
        if isinstance(field, dict) and isinstance(field.get("id"), str)
    }
    number_fields = {
        field["id"] for field in fields.get("number", [])
        if isinstance(field, dict) and isinstance(field.get("id"), str)
    }
    iteration_field_id = raw.get("iteration_field_id")
    if not isinstance(iteration_field_id, str) or iteration_field_id not in iteration_fields:
        raise ValueError("Choose the GitHub Project Iteration field that defines sprints.")
    status_field_id = raw.get("status_field_id")
    if not isinstance(status_field_id, str) or status_field_id not in status_fields:
        raise ValueError("Choose the GitHub Project single-select Status field.")
    options = status_fields[status_field_id]
    done = _clean_id_list(raw.get("done_option_ids"), options, "done")
    in_progress = _clean_id_list(raw.get("in_progress_option_ids"), options, "in-progress")
    not_started = _clean_id_list(raw.get("not_started_option_ids"), options, "not-started")
    blocked = _clean_id_list(raw.get("blocked_option_ids"), options, "blocked")
    if not done:
        raise ValueError("Map at least one GitHub Project Status option as done.")
    groups = [set(done), set(in_progress), set(not_started), set(blocked)]
    if sum(len(group) for group in groups) != len(set().union(*groups)):
        raise ValueError("Each GitHub Project Status option can be mapped to only one of done, in progress, not started, or blocked.")
    estimate_field_id = raw.get("estimate_field_id") or ""
    estimate_unit = raw.get("estimate_unit") or ""
    if not isinstance(estimate_field_id, str) or not isinstance(estimate_unit, str):
        raise ValueError("Enter a valid GitHub Project estimate field.")
    if estimate_field_id:
        if estimate_field_id not in number_fields:
            raise ValueError("Choose a GitHub Project number field for estimates, or leave it blank to count items.")
        if estimate_unit not in GITHUB_PROJECT_ESTIMATE_UNITS:
            raise ValueError("Choose whether the GitHub Project estimate field records Story Points, Effort, or Size.")
    elif estimate_unit:
        raise ValueError("Choose a GitHub Project estimate field before choosing its unit.")
    return {
        "iteration_field_id": iteration_field_id,
        "status_field_id": status_field_id,
        "done_option_ids": done,
        "in_progress_option_ids": in_progress,
        "not_started_option_ids": not_started,
        "blocked_option_ids": blocked,
        "estimate_field_id": estimate_field_id,
        "estimate_unit": estimate_unit,
    }


def github_project_mapping_fingerprint(mapping: Any) -> str | None:
    if not isinstance(mapping, dict) or not mapping:
        return None
    return hashlib.sha256(json.dumps(mapping, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _iteration_window(value: Any) -> dict[str, Any] | None:
    """Return a date-only GitHub iteration as UTC boundaries; end_date is its last day."""
    if not isinstance(value, dict):
        return None
    iteration_id, title, start_text, duration = value.get("id"), value.get("title"), value.get("startDate"), value.get("duration")
    if (
        not isinstance(iteration_id, str) or not _ITERATION_ID.fullmatch(iteration_id)
        or not isinstance(start_text, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start_text)
        or type(duration) is not int or not 1 <= duration <= MAX_GITHUB_PROJECT_ITERATION_DAYS
    ):
        return None
    try:
        start = datetime.strptime(start_text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    boundary = start + timedelta(days=duration)
    return {
        "id": iteration_id,
        "title": " ".join(str(title or "").split())[:128] or f"Iteration {start_text}",
        "start": start,
        "boundary": boundary,
        "last_day": boundary - timedelta(days=1),
        "duration": duration,
    }


def _configuration(client: httpx.Client, token: str, project_id: str) -> dict[str, Any]:
    data = _graphql(client, token, _CONFIGURATION_QUERY, {"id": project_id})
    node = data.get("node")
    if not isinstance(node, dict) or node.get("id") != project_id:
        raise ConnectorError("github_project_not_found", "The selected GitHub Project is no longer available.")
    return node


def _project_items(client: httpx.Client, token: str, project_id: str) -> tuple[list[dict[str, Any]], bool]:
    items: list[dict[str, Any]] = []
    after: str | None = None
    complete = True
    total: int | None = None
    seen_cursors: set[str] = set()
    for page in range(MAX_GITHUB_PROJECT_ITEM_PAGES):
        data = _graphql(client, token, _ITEMS_QUERY, {"id": project_id, "after": after})
        node = data.get("node")
        connection = node.get("items") if isinstance(node, dict) else None
        nodes = connection.get("nodes") if isinstance(connection, dict) else None
        page_info = connection.get("pageInfo") if isinstance(connection, dict) else None
        if not isinstance(nodes, list) or not isinstance(page_info, dict):
            raise ConnectorError("provider_invalid_response", "GitHub returned an invalid project item inventory.")
        page_total = connection.get("totalCount")
        if type(page_total) is not int or (total is not None and page_total != total):
            complete = False
        total = page_total if type(page_total) is int else total
        items.extend(node_item for node_item in nodes)
        if page_info.get("hasNextPage") is not True:
            break
        cursor = page_info.get("endCursor")
        if not isinstance(cursor, str) or not cursor or cursor in seen_cursors:
            complete = False
            break
        seen_cursors.add(cursor)
        if page == MAX_GITHUB_PROJECT_ITEM_PAGES - 1:
            complete = False
            break
        after = cursor
    if total is None or total != len(items):
        complete = False
    return items, complete


def _normalized_item(raw: Any, mapping: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize one project item; None means the item itself is unreadable."""
    if not isinstance(raw, dict):
        return None
    item_id = raw.get("id")
    if not isinstance(item_id, str) or not _NODE_ID.fullmatch(item_id):
        return None
    values = raw.get("fieldValues")
    value_nodes = values.get("nodes") if isinstance(values, dict) else None
    values_complete = (
        isinstance(value_nodes, list)
        and type(values.get("totalCount")) is int
        and values["totalCount"] == len(value_nodes)
    )
    iteration_id = None
    option_id = None
    estimate = None
    for value in value_nodes if isinstance(value_nodes, list) else []:
        if not isinstance(value, dict):
            values_complete = False
            continue
        field = value.get("field") if isinstance(value.get("field"), dict) else {}
        field_id = field.get("id")
        kind = value.get("__typename")
        if kind == "ProjectV2ItemFieldIterationValue" and field_id == mapping["iteration_field_id"]:
            iteration_id = value.get("iterationId") if isinstance(value.get("iterationId"), str) else None
        elif kind == "ProjectV2ItemFieldSingleSelectValue" and field_id == mapping["status_field_id"]:
            option_id = value.get("optionId") if isinstance(value.get("optionId"), str) else None
        elif kind == "ProjectV2ItemFieldNumberValue" and mapping.get("estimate_field_id") and field_id == mapping["estimate_field_id"]:
            number = value.get("number")
            if isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number) and number >= 0:
                estimate = float(number)

    content = raw.get("content") if isinstance(raw.get("content"), dict) else None
    item_type = str(raw.get("type") or "")
    kind = content.get("__typename") if content else None
    redacted = item_type == "REDACTED" or kind not in {"Issue", "PullRequest", "DraftIssue"}
    key = None
    title = None
    labels_complete = True
    labels: list[str] = []
    completed_at = None
    completion_known = False
    if not redacted and content is not None:
        title = " ".join(str(content.get("title") or "").split())[:180] or None
        if kind in {"Issue", "PullRequest"}:
            repository = content.get("repository") if isinstance(content.get("repository"), dict) else {}
            name_with_owner = repository.get("nameWithOwner")
            number = content.get("number")
            if isinstance(name_with_owner, str) and type(number) is int:
                key = f"{name_with_owner[:200]}#{number}"
            label_connection = content.get("labels")
            label_nodes = label_connection.get("nodes") if isinstance(label_connection, dict) else None
            labels_complete = (
                isinstance(label_nodes, list)
                and type(label_connection.get("totalCount")) is int
                and label_connection["totalCount"] == len(label_nodes)
                and all(isinstance(node, dict) and isinstance(node.get("name"), str) for node in label_nodes)
            )
            labels = [node["name"] for node in label_nodes if isinstance(node, dict) and isinstance(node.get("name"), str)] if isinstance(label_nodes, list) else []
            if kind == "Issue":
                completion_known = True
                if content.get("state") == "CLOSED" and content.get("stateReason") == "COMPLETED":
                    completed_at = _timestamp(content.get("closedAt"))
                    completion_known = completed_at is not None
            else:
                completion_known = True
                if content.get("merged") is True:
                    completed_at = _timestamp(content.get("mergedAt"))
                    completion_known = completed_at is not None
    if option_id in mapping["done_option_ids"]:
        state = "completed"
    elif option_id in mapping["not_started_option_ids"]:
        state = "not_started"
    elif option_id in mapping["in_progress_option_ids"] or option_id in mapping["blocked_option_ids"]:
        state = "in_progress"
    else:
        state = "unknown"
    blocked = option_id in mapping["blocked_option_ids"] or any(label.strip().casefold() == "blocked" for label in labels)
    return {
        "id": item_id,
        "key": key,
        "title": title,
        "iteration_id": iteration_id,
        "state": state,
        "blocked": blocked,
        "estimate": estimate,
        "archived": raw.get("isArchived") is True,
        "redacted": redacted,
        "values_complete": values_complete,
        "labels_complete": labels_complete,
        "content_kind": kind,
        "completed_at": completed_at,
        "completion_known": completion_known,
        "url": content.get("url") if content and isinstance(content.get("url"), str) else None,
        "timeline": content.get("timelineItems") if content and kind in {"Issue", "PullRequest"} else None,
    }


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _progress_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "total_items": len(items),
        "completed_items": sum(item["state"] == "completed" for item in items),
        "in_progress_items": sum(item["state"] == "in_progress" for item in items),
        "not_started_items": sum(item["state"] == "not_started" for item in items),
        "unmapped_items": sum(item["state"] == "unknown" for item in items),
        "blocked_items": sum(item["blocked"] is True for item in items),
    }


def github_project_sprint_records(
    client: httpx.Client,
    resource: Any,
    token: str,
    *,
    now: datetime | None = None,
) -> list[Any]:
    """Build sprint progress, velocity, and blocker records for one mapped GitHub Project."""
    from app.integration_ingestion import _record

    observed = now or datetime.now(timezone.utc)
    observed_text = observed.isoformat()
    project_id = str(getattr(resource, "external_id", "") or "")
    metadata = resource.metadata_json if isinstance(getattr(resource, "metadata_json", None), dict) else {}
    mapping = metadata.get(GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY)
    resource_name = str(getattr(resource, "name", "") or "GitHub Project")[:255]
    resource_url = getattr(resource, "url", None)

    def markers(reason: str, *, status: str = "unmapped") -> list[Any]:
        base = {"source": GITHUB_PROJECT_SOURCE, "status": status, "project_id": project_id,
                "sprint_ids": [], "inventory_complete": False, "availability_reason": reason}
        return [record for record in (
            _record("sprint_progress_sync", project_id, resource_name, dict(base), resource_url, updated=observed_text),
            _record("sprint_velocity_sync", project_id, resource_name, dict(base), resource_url, updated=observed_text),
            _record("github_project_item_sync", project_id, resource_name, {**base, "blocker_item_ids": []}, resource_url, updated=observed_text),
            _record("work_item_history_sync", project_id, resource_name, {
                "source": GITHUB_PROJECT_SOURCE, "status": "unavailable", "issues_seen": 0, "events_seen": 0,
                "availability_reason": reason,
            }, resource_url, observed_text, observed_text),
        ) if record is not None]

    if not _PROJECT_ID.fullmatch(project_id):
        raise ConnectorError("invalid_source_resource", "The selected GitHub Project identifier is invalid.")
    if not isinstance(mapping, dict) or not mapping:
        return markers("Map the GitHub Project Iteration field, Status field, and done statuses in onboarding before using sprint cards.")

    configuration = _configuration(client, token, project_id)
    if configuration.get("closed") is True:
        return markers("The selected GitHub Project is closed; select an open project for current sprint data.", status="completed")
    fields = configuration.get("fields") if isinstance(configuration.get("fields"), dict) else {}
    field_nodes = fields.get("nodes") if isinstance(fields.get("nodes"), list) else []
    fields_complete = type(fields.get("totalCount")) is int and fields["totalCount"] == len(field_nodes)
    by_id = {node.get("id"): node for node in field_nodes if isinstance(node, dict) and isinstance(node.get("id"), str)}
    iteration_field = by_id.get(mapping.get("iteration_field_id"))
    status_field = by_id.get(mapping.get("status_field_id"))
    estimate_field_id = mapping.get("estimate_field_id") or ""
    estimate_field = by_id.get(estimate_field_id) if estimate_field_id else None
    status_options = {
        option.get("id") for option in (status_field or {}).get("options") or [] if isinstance(option, dict)
    }
    mapped_options = set(mapping.get("done_option_ids") or []) | set(mapping.get("in_progress_option_ids") or []) \
        | set(mapping.get("not_started_option_ids") or []) | set(mapping.get("blocked_option_ids") or [])
    if (
        not isinstance(iteration_field, dict) or iteration_field.get("__typename") != "ProjectV2IterationField"
        or not isinstance(status_field, dict) or status_field.get("__typename") != "ProjectV2SingleSelectField"
        or not mapped_options <= status_options
        or (estimate_field_id and (not isinstance(estimate_field, dict) or estimate_field.get("dataType") != "NUMBER"))
    ):
        return markers("The mapped GitHub Project fields or Status options changed; update the sprint mapping in onboarding and sync again.")

    config = iteration_field.get("configuration") if isinstance(iteration_field.get("configuration"), dict) else {}
    raw_iterations = config.get("iterations")
    raw_completed = config.get("completedIterations")
    iteration_inventory_complete = fields_complete and isinstance(raw_iterations, list) and isinstance(raw_completed, list)
    upcoming: list[dict[str, Any]] = []
    completed: list[dict[str, Any]] = []
    for raw_list, target in ((raw_iterations or [], upcoming), (raw_completed or [], completed)):
        for raw in raw_list if isinstance(raw_list, list) else []:
            window = _iteration_window(raw)
            if window is None:
                iteration_inventory_complete = False
                continue
            target.append(window)
    today = observed.replace(hour=0, minute=0, second=0, microsecond=0)
    current = [window for window in upcoming if window["start"] <= observed < window["boundary"]]
    current.sort(key=lambda window: (window["start"], window["id"]))
    if len(current) > MAX_GITHUB_PROJECT_CURRENT_ITERATIONS:
        iteration_inventory_complete = False
        current = current[:MAX_GITHUB_PROJECT_CURRENT_ITERATIONS]
    # GitHub moves an iteration to completedIterations once its dates pass.
    past = [window for window in completed + upcoming if window["boundary"] <= today]
    past = list({window["id"]: window for window in past}.values())
    past.sort(key=lambda window: (window["boundary"], window["id"]), reverse=True)
    past = past[:MAX_GITHUB_PROJECT_COMPLETED_ITERATIONS]

    raw_items, items_complete = _project_items(client, token, project_id)
    items: list[dict[str, Any]] = []
    unreadable_items = False
    for raw in raw_items:
        item = _normalized_item(raw, mapping)
        if item is None:
            unreadable_items = True
            continue
        if item["archived"]:
            continue
        items.append(item)
    if len({item["id"] for item in items}) != len(items):
        items_complete = False
    inventory_complete = items_complete and not unreadable_items and iteration_inventory_complete
    # Items whose iteration value cannot be read could belong to any sprint.
    unknown_membership = any(not item["values_complete"] for item in items)

    def members(iteration_id: str) -> tuple[list[dict[str, Any]], bool]:
        selected = [item for item in items if item["iteration_id"] == iteration_id]
        complete = inventory_complete and not unknown_membership and not any(item["redacted"] for item in selected)
        return selected, complete

    estimate_unit = mapping.get("estimate_unit") if estimate_field_id else None
    fingerprint = github_project_mapping_fingerprint(mapping)
    phase_mapping_available = bool(mapping.get("in_progress_option_ids") or mapping.get("blocked_option_ids"))
    records: list[Any] = []
    sprint_ids: list[str] = []
    labels_complete_for_all = True
    for window in current:
        external_id = f"{project_id}:{window['id']}"
        sprint_ids.append(external_id)
        selected, membership_complete = members(window["id"])
        labels_complete = all(item["labels_complete"] for item in selected)
        labels_complete_for_all = labels_complete_for_all and labels_complete
        payload_items = [{
            "id": item["id"], "key": item["key"], "title": item["title"],
            "state": item["state"], "blocked": item["blocked"],
            "estimate": item["estimate"] if estimate_field_id else None,
            "estimate_unit_code": estimate_unit,
        } for item in selected]
        counts = _progress_counts(payload_items)
        snapshot = _record(
            "sprint_progress_snapshot", external_id, window["title"], {
                "source": GITHUB_PROJECT_SOURCE,
                "project_id": project_id,
                "iteration_id": window["id"],
                "state": "active",
                "start_date": window["start"].isoformat(),
                # Last scheduled day, inclusive, matching the Azure DevOps finish-day convention.
                "end_date": window["last_day"].isoformat(),
                "items": payload_items,
                "membership_complete": membership_complete,
                "done_mapping_available": True,
                "not_started_mapping_available": bool(mapping.get("not_started_option_ids")),
                "phase_mapping_available": phase_mapping_available,
                "blocked_mapping_available": membership_complete and labels_complete,
                "state_mapping_complete": counts["unmapped_items"] == 0,
                "carryover_available": False,
                "carryover_item_ids": [],
                "carryover_basis": "unavailable_github_projects_keep_no_field_history",
                "mapping_fingerprint": fingerprint,
                **counts,
            }, configuration.get("url"), window["start"].isoformat(), observed_text,
        )
        if snapshot is not None:
            records.append(snapshot)
    progress_marker = _record("sprint_progress_sync", project_id, resource_name, {
        "source": GITHUB_PROJECT_SOURCE,
        "status": "completed",
        "project_id": project_id,
        "sprint_ids": sprint_ids,
        "inventory_complete": inventory_complete,
        "done_mapping_available": True,
        "not_started_mapping_available": bool(mapping.get("not_started_option_ids")),
        "phase_mapping_available": phase_mapping_available,
        "blocked_mapping_available": inventory_complete and labels_complete_for_all,
        "mapping_fingerprint": fingerprint,
        "records_seen": len(records),
    }, resource_url, updated=observed_text)
    if progress_marker is not None:
        records.append(progress_marker)

    velocity_ids: list[str] = []
    for window in past:
        external_id = f"{project_id}:{window['id']}"
        velocity_ids.append(external_id)
        selected, membership_complete = members(window["id"])
        committed = 0.0
        completed_value = 0.0
        estimated = 0
        completed_count = 0
        completion_unknown = 0
        for item in selected:
            if estimate_field_id and item["estimate"] is not None:
                estimated += 1
                committed += item["estimate"]
            if item["state"] != "completed":
                continue
            if item["content_kind"] == "DraftIssue" or not item["completion_known"]:
                completion_unknown += 1
                continue
            finished = item["completed_at"]
            if finished is not None and finished < window["boundary"]:
                completed_count += 1
                completed_value += item["estimate"] if estimate_field_id and item["estimate"] is not None else (0.0 if estimate_field_id else 1.0)
            elif finished is None:
                # Done in the project but the issue/PR is still open: no completion evidence.
                completion_unknown += 1
        reasons: list[str] = []
        if not inventory_complete:
            reasons.append("incomplete_sprint_inventory")
        if not membership_complete:
            reasons.append("incomplete_sprint_membership")
        if not selected:
            reasons.append("empty_sprint_membership")
        if estimate_field_id and estimated < len(selected):
            reasons.append("missing_effort_estimates")
        if completion_unknown:
            reasons.append("missing_completion_timestamps")
        snapshot = _record("sprint_snapshot", external_id, window["title"], {
            "source": GITHUB_PROJECT_SOURCE,
            "project_id": project_id,
            "project_name": resource_name,
            "sprint_id": window["id"],
            "state": "closed",
            "start_date": window["start"].isoformat(),
            "end_date": window["last_day"].isoformat(),
            # Scheduled end of the iteration's last day; GitHub records no actual close event.
            "complete_date": window["boundary"].isoformat(),
            "issue_count": len(selected),
            "estimated_issue_count": estimated if estimate_field_id else len(selected),
            "completed_issue_count": completed_count,
            "completion_date_unknown_count": completion_unknown,
            "committed_points": round(committed if estimate_field_id else float(len(selected)), 4),
            "completed_points": round(completed_value, 4),
            "estimate_unit_code": estimate_unit or GITHUB_PROJECT_ITEM_COUNT_UNIT,
            "estimate_field_id": estimate_field_id or None,
            "estimate_field_name": (estimate_field or {}).get("name") if estimate_field_id else None,
            "estimate_snapshot_basis": GITHUB_PROJECT_ESTIMATE_BASIS if estimate_field_id else GITHUB_PROJECT_ITEM_COUNT_BASIS,
            "estimate_snapshot_complete": True,
            "membership_complete": membership_complete,
            "sprint_inventory_complete": inventory_complete,
            "velocity_eligible": not reasons,
            "eligibility_reasons": reasons,
            "mapping_fingerprint": fingerprint,
        }, configuration.get("url"), window["start"].isoformat(), window["boundary"].isoformat())
        if snapshot is not None:
            records.append(snapshot)
    velocity_marker = _record("sprint_velocity_sync", project_id, resource_name, {
        "source": GITHUB_PROJECT_SOURCE,
        "status": "completed",
        "project_id": project_id,
        "sprint_ids": velocity_ids,
        "inventory_complete": inventory_complete,
        "estimate_unit_code": estimate_unit or GITHUB_PROJECT_ITEM_COUNT_UNIT,
        "mapping_fingerprint": fingerprint,
        "records_seen": len(velocity_ids),
    }, resource_url, updated=observed_text)
    if velocity_marker is not None:
        records.append(velocity_marker)

    blocker_ids: list[str] = []
    labels_complete_project = all(item["labels_complete"] for item in items)
    for item in items:
        if item["state"] == "completed" or not item["blocked"] or item["redacted"]:
            continue
        external_id = f"{project_id}:{item['id']}"
        blocker_ids.append(external_id)
        title = " · ".join(filter(None, [item["key"], item["title"]])) or "Blocked project item"
        blocker = _record("github_project_blocker", external_id, title, {
            "source": GITHUB_PROJECT_SOURCE, "project_id": project_id, "item_id": item["id"],
            "key": item["key"], "title": item["title"], "state": item["state"], "blocked": True,
        }, item["url"], updated=observed_text)
        if blocker is not None:
            records.append(blocker)
    item_marker = _record("github_project_item_sync", project_id, resource_name, {
        "source": GITHUB_PROJECT_SOURCE,
        "status": "completed",
        "project_id": project_id,
        "inventory_complete": inventory_complete and not unknown_membership and not any(item["redacted"] for item in items),
        "labels_complete": labels_complete_project,
        "unmapped_unfinished_items": sum(item["state"] == "unknown" for item in items),
        "blocker_item_ids": blocker_ids,
        "item_count": len(items),
        "mapping_fingerprint": fingerprint,
    }, resource_url, updated=observed_text)
    if item_marker is not None:
        records.append(item_marker)
    records.extend(_status_history_records(
        project_id, resource_name, resource_url, status_field, mapping, items, inventory_complete, observed_text, _record,
    ))
    return records


def github_project_history_status_label(option_name: str, mapping: dict[str, Any], options: list[dict[str, Any]]) -> str:
    """Translate a recorded Status name into its explicitly mapped category.

    Categories use names the cycle-time contract already understands; an unmapped
    status is kept recognizably unmapped so no default name matching applies to it.
    """
    option_ids = [option.get("id") for option in options if isinstance(option, dict)
                  and isinstance(option.get("name"), str) and option["name"].strip().casefold() == option_name.strip().casefold()]
    if len(option_ids) == 1:
        option_id = option_ids[0]
        if option_id in (mapping.get("done_option_ids") or []):
            return "done"
        if option_id in (mapping.get("in_progress_option_ids") or []) or option_id in (mapping.get("blocked_option_ids") or []):
            return "in progress"
        if option_id in (mapping.get("not_started_option_ids") or []):
            return "to do"
    return "unmapped github status"


def _status_history_records(
    project_id: str,
    resource_name: str,
    resource_url: Any,
    status_field: dict[str, Any],
    mapping: dict[str, Any],
    items: list[dict[str, Any]],
    inventory_complete: bool,
    observed_text: str,
    record_factory: Any,
) -> list[Any]:
    """Persist ProjectV2ItemStatusChangedEvent transitions for issue and pull-request items.

    GitHub records these events only for the project's built-in Status field, so history is
    available only when that field is the mapped Status field. Draft issues have no timeline.
    """
    records: list[Any] = []
    field_name = " ".join(str(status_field.get("name") or "").split()).casefold()
    def marker(payload: dict[str, Any]) -> list[Any]:
        row = record_factory("work_item_history_sync", project_id, f"{resource_name} status history", {
            "source": GITHUB_PROJECT_SOURCE, "basis": "github_projectv2_item_status_changed_events",
            "mapping_fingerprint": github_project_mapping_fingerprint(mapping), **payload,
        }, resource_url, observed_text, observed_text)
        return [row] if row is not None else []

    if field_name != GITHUB_PROJECT_HISTORY_STATUS_FIELD_NAME:
        return marker({
            "status": "unavailable", "issues_seen": 0, "events_seen": 0,
            "availability_reason": "GitHub records status-change history only for the project's built-in Status field; map that field to use SDLC cycle time.",
        })
    options = status_field.get("options") if isinstance(status_field.get("options"), list) else []
    tracked = [item for item in items if item["content_kind"] in {"Issue", "PullRequest"} and item["key"]]
    complete_ids: list[str] = []
    events_seen = 0
    truncated = not inventory_complete
    for item in tracked:
        timeline = item.get("timeline")
        nodes = timeline.get("nodes") if isinstance(timeline, dict) else None
        page_info = timeline.get("pageInfo") if isinstance(timeline, dict) else None
        # totalCount on a timeline counts every event type, not just the filtered Status changes,
        # so completeness comes from pagination.
        item_complete = (
            isinstance(nodes, list) and len(nodes) <= MAX_GITHUB_PROJECT_STATUS_EVENTS_PER_ITEM
            and isinstance(page_info, dict) and page_info.get("hasNextPage") is False
        )
        item_records: list[Any] = []
        for node in nodes if isinstance(nodes, list) else []:
            if not isinstance(node, dict):
                item_complete = False
                continue
            project = node.get("project") if isinstance(node.get("project"), dict) else None
            if project is None:
                # Without the project we cannot tell whether this change belongs to this board.
                item_complete = False
                continue
            if project.get("id") != project_id:
                continue
            event_id, changed_at, to_status = node.get("id"), _timestamp(node.get("createdAt")), node.get("status")
            from_status = node.get("previousStatus")
            if not isinstance(event_id, str) or not event_id or changed_at is None or not isinstance(to_status, str):
                item_complete = False
                continue
            if events_seen + len(item_records) >= MAX_GITHUB_PROJECT_STATUS_EVENTS:
                item_complete = False
                truncated = True
                break
            to_label = github_project_history_status_label(to_status, mapping, options) if to_status.strip() else "unmapped github status"
            from_label = github_project_history_status_label(from_status, mapping, options) if isinstance(from_status, str) and from_status.strip() else ""
            row = record_factory("work_item_transition", f"{project_id}:{event_id}", f"{item['key']} status change", {
                "source": GITHUB_PROJECT_SOURCE,
                "work_item_id": item["key"],
                "from_status": from_label,
                "to_status": to_label,
                "provider_from_status": " ".join(str(from_status or "").split())[:120],
                "provider_to_status": " ".join(to_status.split())[:120],
                "changed_at": changed_at.isoformat(),
            }, item.get("url"), changed_at.isoformat(), changed_at.isoformat())
            if row is not None:
                item_records.append(row)
        records.extend(item_records)
        events_seen += len(item_records)
        if item_complete:
            complete_ids.append(item["key"])
        else:
            truncated = True
    payload: dict[str, Any] = {
        "issues_seen": len(tracked),
        "events_seen": events_seen,
        "status": "partial" if truncated else "completed",
        "draft_items_without_history": sum(item["content_kind"] == "DraftIssue" for item in items),
    }
    if truncated:
        payload["truncated"] = True
        payload["complete_work_item_ids"] = complete_ids
    return records + marker(payload)
