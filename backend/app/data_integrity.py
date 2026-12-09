"""Cross-source integrity checks over a project's own synced GitHub records.

Rules are versioned in code (DATA_INTEGRITY_RULES_VERSION). Each check reconciles one synced
inventory against another; a check without enough current data is reported as not run, never
as passed.
"""
from datetime import datetime, timedelta, timezone

DATA_INTEGRITY_RULES_VERSION = 'engos-data-integrity-v1'
SOURCE = 'selected_github_inventories_cross_checked'
LIMIT = ('Reconciles synced GitHub pull requests, workflow definitions and Actions runs against each other. '
         'It checks EngOS\'s copy of the data, not the correctness of the code or of GitHub itself.')
CI_START_GRACE = timedelta(hours=1)


def _aware(value):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _latest(rows, object_type):
    found = [row for row in rows if row.object_type == object_type and isinstance(row.payload, dict)]
    return max(found, key=lambda row: (_aware(row.source_updated_at) or datetime.min.replace(tzinfo=timezone.utc), str(row.id)), default=None)


def integrity_checks(rows, now=None):
    """Return a list of checks: {key, label, status: pass|gap|not_run, detail}."""
    from app.project_card_metrics import _current_github_actions_run_records
    now = now or datetime.now(timezone.utc)
    checks = []
    run_marker = _latest(rows, 'github_actions_run_sync')
    pr_marker = _latest(rows, 'github_pull_request_sync')
    workflow_marker = _latest(rows, 'github_actions_workflow_sync')
    runs = _current_github_actions_run_records(rows, [row for row in rows if row.object_type == 'pipeline_run'
        and isinstance(row.payload, dict) and row.payload.get('source') == 'github_actions'])

    runs_complete = bool(run_marker and run_marker.payload.get('run_window_complete') is True and runs)
    checks.append({'key': 'run_inventory', 'label': 'Actions run window complete',
        'status': 'pass' if runs_complete else 'gap',
        'detail': f"{len(runs)} runs in the latest synced window" if runs_complete else 'The latest Actions run window is missing or incomplete.'})

    pr_ids = set(pr_marker.payload.get('pull_request_ids') or []) if pr_marker else set()
    prs_complete = bool(pr_marker and pr_marker.payload.get('pull_request_inventory_complete') is True)
    checks.append({'key': 'pull_request_inventory', 'label': 'Pull request inventory complete',
        'status': 'pass' if prs_complete else 'gap',
        'detail': f"{len(pr_ids)} pull requests" if prs_complete else 'The latest pull-request inventory is missing or incomplete.'})

    definitions = {str((row.payload or {}).get('workflow_id')) for row in rows if row.object_type == 'pipeline_definition'
                   and isinstance(row.payload, dict) and row.payload.get('source') == 'github_actions'}
    workflows_complete = bool(workflow_marker and workflow_marker.payload.get('workflow_inventory_complete') is True)
    if not workflows_complete or not runs_complete:
        checks.append({'key': 'runs_have_workflows', 'label': 'Every run belongs to a synced workflow', 'status': 'not_run',
            'detail': 'Needs complete workflow and run inventories.'})
    else:
        orphans = sorted({str(row.payload.get('workflow_id')) for row in runs if str(row.payload.get('workflow_id')) not in definitions})
        checks.append({'key': 'runs_have_workflows', 'label': 'Every run belongs to a synced workflow',
            'status': 'gap' if orphans else 'pass',
            'detail': f"{len(orphans)} workflow id(s) seen on runs but missing from the workflow inventory: {', '.join(orphans[:5])}" if orphans
                      else f"{len(runs)} runs across {len(definitions)} synced workflows"})

    if not prs_complete or not runs_complete:
        checks.append({'key': 'merged_prs_have_ci', 'label': 'Every merged PR has a CI run on its merge commit', 'status': 'not_run',
            'detail': 'Needs complete pull-request and run inventories.'})
    else:
        push_runs = [row for row in runs if row.payload.get('event') == 'push']
        starts = [_aware(row.source_created_at) for row in push_runs if _aware(row.source_created_at)]
        if not starts:
            checks.append({'key': 'merged_prs_have_ci', 'label': 'Every merged PR has a CI run on its merge commit', 'status': 'not_run',
                'detail': 'No push runs in the synced window.'})
        else:
            window_start = min(starts)
            prs = [row for row in rows if row.object_type == 'pull_request' and str(row.external_id) in pr_ids and isinstance(row.payload, dict)]
            in_scope, missing, untracked = [], [], 0
            for row in prs:
                merged = _aware(row.payload.get('merged_at'))
                if merged is None or merged < window_start or merged > now - CI_START_GRACE:
                    continue
                sha, branch = row.payload.get('merge_commit_sha'), row.payload.get('base_branch')
                if not sha or not branch:
                    untracked += 1
                    continue
                in_scope.append(row)
                if not any(run.payload.get('head_sha') == sha and run.payload.get('branch') == branch for run in push_runs):
                    missing.append(row)
            if untracked:
                checks.append({'key': 'merged_prs_have_ci', 'label': 'Every merged PR has a CI run on its merge commit', 'status': 'not_run',
                    'detail': 'Some merged pull requests predate merge-commit tracking; sync again.'})
            elif not in_scope:
                checks.append({'key': 'merged_prs_have_ci', 'label': 'Every merged PR has a CI run on its merge commit', 'status': 'not_run',
                    'detail': 'No pull requests were merged inside the synced run window.'})
            else:
                numbers = ', '.join(f"#{row.payload.get('number')}" for row in sorted(missing, key=lambda row: row.payload.get('number') or 0)[:5])
                checks.append({'key': 'merged_prs_have_ci', 'label': 'Every merged PR has a CI run on its merge commit',
                    'status': 'gap' if missing else 'pass',
                    'detail': f"{len(in_scope) - len(missing)} of {len(in_scope)} merged PRs have a push run on their merge commit"
                              + (f"; missing: {numbers}" if missing else '')})
    return checks


def data_integrity_card(title, rows, *, project_id=None, workspace_id=None):
    from app.project_card_metrics import _na
    if not project_id:
        result = _na(title, 'Select a project; integrity checks reconcile one project\'s synced sources.', 'data_integrity', source=SOURCE,
                     label='integrity checks passed')
        result['provenance'].update(project_id=None, workspace_id=workspace_id)
        return result
    if not any(row.object_type in {'github_actions_run_sync', 'github_pull_request_sync'} for row in rows):
        result = _na(title, 'Connect GitHub and sync a repository to run integrity checks.', 'data_integrity', source=SOURCE,
                     label='integrity checks passed')
        result['provenance'].update(project_id=project_id, workspace_id=workspace_id)
        return result
    checks = integrity_checks(rows)
    ran = [check for check in checks if check['status'] != 'not_run']
    passed = [check for check in ran if check['status'] == 'pass']
    if not ran:
        result = _na(title, 'No integrity check had enough current data to run; sync again.', 'data_integrity', source=SOURCE, label='integrity checks passed')
        result['provenance'].update(project_id=project_id, workspace_id=workspace_id)
        return result
    status_word = {'pass': 'Pass', 'gap': 'Gap', 'not_run': 'Not run'}
    return {'id': 'data_integrity', 'title': title,
        'metric': {'value': f"{len(passed)} of {len(ran)}" if ran else 'N/A', 'label': 'integrity checks passed'},
        'description': LIMIT,
        'status_line': f"Rules {DATA_INTEGRITY_RULES_VERSION}; {len(checks) - len(ran)} check(s) not run" if len(ran) < len(checks)
                       else f"Rules {DATA_INTEGRITY_RULES_VERSION}; all checks ran",
        'details': [{'label': check['label'], 'value': f"{status_word[check['status']]} · {check['detail']}"} for check in checks],
        'source': 'project_live_data',
        'provenance': {'source': SOURCE, 'formula': 'count checks that passed / checks that had enough current data to run',
            'rules_version': DATA_INTEGRITY_RULES_VERSION, 'project_id': project_id, 'workspace_id': workspace_id,
            'record_count': len(rows), 'calculated_at': datetime.now(timezone.utc).isoformat()}}
