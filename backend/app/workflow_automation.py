"""Workflow Automation card: synced GitHub Actions workflow definitions and their measured runs.

A workflow definition is an automation the selected repository declares; its runs are the
provider-reported execution telemetry. Nothing here is inferred or estimated.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from app.ci_policy_api import workflow_inventory

SOURCE = "selected_github_actions_workflow_definitions_and_runs"
WINDOW_DAYS = 30
LIMIT = ("Active GitHub Actions workflows in the selected repositories' latest synced inventory, with the runs GitHub "
         "reported for each in the last 30 days of the latest complete synced run window. It counts automations and "
         "their executions; it is not a time-saved, cost or reliability figure.")
_FAILED = {"failure", "timed_out", "startup_failure"}


def _aware(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def workflow_automation_card(title, rows, *, project_id=None, workspace_id=None, now=None):
    from app.project_card_metrics import _current_github_actions_run_records, _latest_github_actions_run_syncs, _na

    def unavailable(reason):
        result = _na(title, reason, "workflow_automation", source=SOURCE, label="active workflows")
        result["provenance"].update(project_id=project_id, workspace_id=workspace_id)
        return result

    if not project_id:
        return unavailable("Select a project; workflow inventories are synced per project repository.")
    workflows = workflow_inventory(rows)
    if not workflows:
        return unavailable("No GitHub Actions workflow definitions are in this project's synced repository inventory; select a repository and sync it.")
    active = {key: item for key, item in workflows.items() if item.get("state") == "active"}
    if not active:
        return unavailable("Every synced GitHub Actions workflow is disabled; there are no active automations to report.")
    markers = _latest_github_actions_run_syncs(rows)
    resources = {item["resource_id"] for item in active.values()}
    if any(resource not in markers for resource in resources):
        return unavailable("Sync the selected GitHub repository to load its Actions runs.")
    runs = _current_github_actions_run_records(rows, [row for row in rows if row.object_type == "pipeline_run"
        and isinstance(row.payload, dict) and row.payload.get("source") == "github_actions"])
    if not {str(row.resource_id) for row in runs} >= resources:
        return unavailable("A selected repository has no complete current Actions run window; sync again.")

    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)
    by_identity = {(item["resource_id"], key.rsplit(":", 1)[1]): key for key, item in active.items()}
    per_workflow = defaultdict(Counter)
    events = Counter()
    for row in runs:
        created = _aware(row.source_created_at)
        if created is None or created < since:
            continue
        payload = row.payload
        workflow_key = by_identity.get((str(row.resource_id), str(payload.get("workflow_id") or "")))
        if workflow_key is None:
            continue
        counts = per_workflow[workflow_key]
        counts["runs"] += 1
        if payload.get("status") != "completed":
            counts["running"] += 1
        elif payload.get("conclusion") == "success":
            counts["success"] += 1
        elif payload.get("conclusion") in _FAILED:
            counts["failed"] += 1
        else:
            counts["other"] += 1
        event = payload.get("event")
        if isinstance(event, str) and event:
            events[event] += 1

    total_runs = sum(item["runs"] for item in per_workflow.values())
    exercised = sum(1 for key in active if per_workflow[key]["runs"])
    ordered = sorted(active.items(), key=lambda pair: (-per_workflow[pair[0]]["runs"], (pair[1]["name"] or "").casefold()))
    details = [
        {"label": "Active workflows that ran in the last 30 days", "value": f"{exercised} of {len(active)}"},
        {"label": "Runs in the last 30 days", "value": str(total_runs)},
        {"label": "Disabled workflows (not counted)", "value": str(len(workflows) - len(active))},
    ]
    if events:
        details.append({"label": "Run triggers", "value": ", ".join(f"{name} {count}" for name, count in events.most_common())})
    for key, item in ordered:
        counts = per_workflow[key]
        details.append({"label": f"Workflow: {item['name']}", "value": (
            f"{counts['runs']} runs · {counts['success']} succeeded · {counts['failed']} failed"
            + (f" · {counts['other']} cancelled/skipped" if counts["other"] else "")
            + (f" · {counts['running']} in progress" if counts["running"] else "")
            + (f" · {item['path']}" if item.get("path") else ""))})
    return {
        "id": "workflow_automation", "title": title,
        "metric": {"value": str(len(active)), "label": "active workflows"},
        "description": LIMIT,
        "status_line": f"{exercised} of {len(active)} active workflows ran {total_runs} times in the last {WINDOW_DAYS} days",
        "details": details, "source": "project_live_data",
        "provenance": {"source": SOURCE,
                       "formula": "count active GitHub Actions workflow definitions in the latest synced inventory; per workflow, count provider-reported runs created in the last 30 days of the latest complete run window",
                       "project_id": project_id, "workspace_id": workspace_id, "record_count": len(active),
                       "calculated_at": now.isoformat()},
    }
