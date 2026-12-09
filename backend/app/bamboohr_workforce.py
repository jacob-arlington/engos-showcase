from __future__ import annotations

import re
from typing import Any


BAMBOOHR_WORKFORCE_SNAPSHOT = "bamboohr_workforce_snapshot"
BAMBOOHR_WORKFORCE_SYNC = "bamboohr_workforce_sync"
BAMBOOHR_WORKFORCE_FIELDS = ("eeid", "status")
BAMBOOHR_WORKFORCE_MAX_PAGES = 20
BAMBOOHR_WORKFORCE_PAGE_SIZE = 1000
BAMBOOHR_WORKFORCE_MAX_EMPLOYEES = BAMBOOHR_WORKFORCE_MAX_PAGES * BAMBOOHR_WORKFORCE_PAGE_SIZE


def clean_bamboohr_company_domain(value: Any) -> str:
    """Accept only a BambooHR company subdomain, never an arbitrary URL or host."""
    if not isinstance(value, str):
        raise ValueError("Enter the company subdomain from its BambooHR URL.")
    domain = value.strip().casefold()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", domain):
        raise ValueError("Enter only the BambooHR company subdomain, without a URL or domain suffix.")
    return domain


def aggregate_employee_roster(rows: Any, *, expected_total: Any) -> dict[str, Any]:
    """Count a BambooHR roster in memory and return aggregate-only data."""
    expected_valid = isinstance(expected_total, int) and not isinstance(expected_total, bool) and expected_total >= 0
    expected = expected_total if expected_valid else None
    complete = expected_valid and isinstance(rows, list)
    seen_ids: set[str] = set()
    active = 0
    inactive = 0
    unknown_status = 0
    restricted_status = 0

    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            complete = False
            continue
        fields = row.get("fields")
        if not isinstance(fields, dict):
            complete = False
            continue
        restricted = row.get("_restrictedFields")
        restricted_names = set(restricted) if isinstance(restricted, list) and all(isinstance(name, str) for name in restricted) else set()
        if any(name in restricted_names for name in ("status", "employee_status", "employee_eeid", "eeid")):
            complete = False
            restricted_status += 1
            continue

        raw_id = fields.get("eeid")
        employee_id = str(raw_id).strip() if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
        if not re.fullmatch(r"[1-9][0-9]{0,19}", employee_id):
            complete = False
            continue
        if employee_id in seen_ids:
            complete = False
            continue
        seen_ids.add(employee_id)

        status = fields.get("status")
        normalized_status = status.strip().casefold() if isinstance(status, str) else ""
        if normalized_status == "active":
            active += 1
        elif normalized_status == "inactive":
            inactive += 1
        else:
            complete = False
            unknown_status += 1

    observed = len(rows) if isinstance(rows, list) else 0
    employee_count = len(seen_ids)
    if expected is None or observed != expected or employee_count != expected:
        complete = False

    return {
        "inventory_complete": complete,
        "employee_count": employee_count,
        "active_employee_count": active,
        "inactive_employee_count": inactive,
        "unknown_status_count": unknown_status,
        "restricted_status_count": restricted_status,
        "source_total_items": expected,
        "observed_records": observed,
    }
