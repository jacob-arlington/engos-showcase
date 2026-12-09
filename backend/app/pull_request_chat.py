"""Conservative answers from the selected pull-request evidence snapshot."""

import json
import re
from datetime import datetime

PREFIX = 'Pull-request evidence from the selected snapshot (rule-based):'
_SAFE_NAME = re.compile(r'^[^\x00-\x1f\x7f]{1,140}$')


def grounded_pull_request(question: str, snapshot: str | None, previous_question: str | None = None) -> str | None:
    if not snapshot or not snapshot.startswith(('Selected card: CI Gate Status\n', 'Selected card: Pre-PR Checklist\n')):
        return None
    current = question.casefold()
    referential = bool(re.search(r'\b(?:those|these|them|ones|it|that|they)\b', current))
    intent = current + (' ' + previous_question.casefold() if referential and previous_question else '')
    if not re.search(r'\b(?:checks?|ci|polic(?:y|ies)|statuses|status|failed|failures|rejected|passing|merge|gate|approval)\b', intent):
        return None
    if not re.search(r'\b(?:what|which|list|show|name|how|are|is|any|did|do|tell|summari[sz]e|explain)\b', current):
        return None
    lines = snapshot.splitlines()
    meta_lines = [line.removeprefix('Selected pull request evidence: ') for line in lines if line.startswith('Selected pull request evidence: ')]
    if len(meta_lines) != 1:
        return f'{PREFIX}\nNo selected pull-request evidence is available in this chat. Select a pull request and review its evidence first.'
    try:
        meta = json.loads(meta_lines[0])
        provider, repository, number, sha = meta['provider'], meta['repository'], meta['number'], meta['source_sha']
        observed = meta['observed_at']
        observed_at = datetime.fromisoformat(observed.replace('Z', '+00:00'))
        if (provider not in {'github', 'azure_devops'} or not isinstance(repository, str) or not 1 <= len(repository) <= 255
                or any(ord(c) < 32 for c in repository) or type(number) is not int or number < 1
                or not isinstance(sha, str) or re.fullmatch(r'[0-9a-f]{40}', sha) is None
                or observed_at.tzinfo is None or observed_at.utcoffset() is None
                or meta['main_kind'] != ('check runs' if provider == 'github' else 'policy evaluations')):
            raise ValueError
        main_total, main_returned = meta['main_total'], meta['main_returned']
        status_total, status_returned = meta['statuses_total'], meta['statuses_returned']
        for total, returned in ((main_total, main_returned), (status_total, status_returned)):
            if (total is not None and (type(total) is not int or not 0 <= total <= 100)) or type(returned) is not int or not 0 <= returned <= 20:
                raise ValueError
            if (total is None and returned != 0) or (total is not None and returned > total):
                raise ValueError
        main_prefix = 'PR check runs: ' if provider == 'github' else 'PR policy evaluations: '
        main = [json.loads(line.removeprefix(main_prefix)) for line in lines if line.startswith(main_prefix)]
        statuses = [json.loads(line.removeprefix('PR status: ')) for line in lines if line.startswith('PR status: ')]
        if len(main) != main_returned or len(statuses) != status_returned:
            raise ValueError
        for row in main:
            if not isinstance(row, dict) or not isinstance(row.get('name'), str) or not _SAFE_NAME.fullmatch(row['name']):
                raise ValueError
            if provider == 'github':
                if row.get('status') not in {'queued','in_progress','completed','waiting','requested','pending'} or row.get('conclusion') not in {None,'success','failure','neutral','cancelled','skipped','timed_out','action_required','stale','startup_failure'}:
                    raise ValueError
                if (row['status'] == 'completed') != (row.get('conclusion') is not None):
                    raise ValueError
            elif row.get('status') not in {'queued','running','approved','rejected','notApplicable','broken','notSet'} or (row.get('blocking') is not None and type(row.get('blocking')) is not bool):
                raise ValueError
        status_states = {'pending','success','failure','error'} if provider == 'github' else {'notSet','pending','succeeded','failed','error','notApplicable'}
        for row in statuses:
            if not isinstance(row, dict) or not isinstance(row.get('name'), str) or not _SAFE_NAME.fullmatch(row['name']) or row.get('state') not in status_states:
                raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        return f'{PREFIX}\nThe selected pull-request snapshot is incomplete or invalid. Refresh the evidence before asking again.'

    failure_question = bool(re.search(r'\b(?:fail(?:ed|ing|ure|ures)?|reject(?:ed|ion)?|broken|errors?)\b', intent))
    why_question = bool(re.search(r'\b(?:why|cause|reason|fix|resolve)\b', current))
    pieces = [PREFIX, f'{provider} · {repository} PR #{number} · {"head" if provider == "github" else "last merge source (may lag)"} {sha} · observed {observed}.']

    if provider == 'github':
        failed_main = [row for row in main if row['status'] == 'completed' and row['conclusion'] in {'failure','timed_out','action_required','startup_failure'}]
        main_description = lambda row: f"{row['name']}: {row['status']}" + (f" · {row['conclusion']}" if row['conclusion'] else '')
    else:
        failed_main = [row for row in main if row['status'] in {'rejected','broken'}]
        main_description = lambda row: f"{row['name']}: {row['status']} · " + ('blocking' if row['blocking'] is True else 'non-blocking' if row['blocking'] is False else 'blocking unknown')
    failed_statuses = [row for row in statuses if row['state'] in ({'failure','error'} if provider == 'github' else {'failed','error'})]
    for label, total, rows, failed_rows, describe in (
        (meta['main_kind'], main_total, main, failed_main, main_description),
        ('commit statuses' if provider == 'github' else 'PR statuses', status_total, statuses, failed_statuses, lambda row: f"{row['name']}: {row['state']}"),
    ):
        if total is None:
            pieces.append(f'{label.capitalize()}: unavailable in this snapshot.')
            continue
        if not rows:
            pieces.append(f'{label.capitalize()}: {"none reported" if total == 0 else "no rows included"}.')
            continue
        selected = failed_rows if failure_question else rows
        if failure_question and not selected:
            pieces.append(f'{label.capitalize()}: no failures among the {len(rows)} included rows.')
        elif failure_question:
            pieces.append(f'{label.capitalize()}: {len(selected)} failure(s) among {len(rows)} included: ' + '; '.join(describe(row) for row in selected) + '.')
        else:
            pieces.append(f'{label.capitalize()} ({len(rows)} included): ' + '; '.join(describe(row) for row in selected) + '.')
        if len(rows) < total:
            pieces.append(f'Only {len(rows)} of {total} {label} are included; omitted rows cannot be assessed.')
    if why_question:
        pieces.append('The snapshot does not include failure causes or a verified fix.')
    if provider == 'azure_devops' and statuses:
        pieces.append('Azure PR status records can include earlier iterations or superseded updates; their current applicability is not established here.')
    pieces.append('This is a point-in-time snapshot, not a merge or release authorization.')
    return '\n'.join(pieces)
