"""Read bounded, provider-reported policy and status evidence for one Azure PR."""

import re
from datetime import datetime, timezone
from urllib.parse import urlparse
from uuid import UUID

import httpx


class AzurePullRequestEvidenceError(Exception):
    pass


def _base(value: str) -> str:
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or '').lower()
        path = parsed.path.strip('/')
        valid = (parsed.scheme == 'https' and not parsed.username and not parsed.password and parsed.port in (None, 443)
                 and not parsed.query and not parsed.fragment
                 and ((host == 'dev.azure.com' and re.fullmatch(r'[A-Za-z0-9_-]+', path))
                      or (re.fullmatch(r'[a-z0-9-]+\.visualstudio\.com', host) and not path)))
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise AzurePullRequestEvidenceError('The authorized Azure DevOps organization URL is invalid.')
    return f'https://{host}' + (f'/{path}' if path else '')


def _guid(value: str) -> str:
    try:
        result = str(UUID(value))
    except (TypeError, ValueError, AttributeError):
        raise AzurePullRequestEvidenceError('The selected Azure DevOps project or repository is invalid.') from None
    return result


def _get(client: httpx.Client, url: str, token: str, params: dict) -> httpx.Response | None:
    try:
        response = client.get(url, params=params, headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json'})
    except httpx.HTTPError:
        return None
    return response if response.status_code == 200 else None


def _head(response: httpx.Response | None, repository: str, number: int) -> str:
    try:
        if response is None:
            raise ValueError
        body = response.json()
        sha = body['lastMergeSourceCommit']['commitId']
        repo = _guid(body['repository']['id'])
        if (type(body['pullRequestId']) is not int or body['pullRequestId'] != number or body['status'] != 'active'
                or repo != repository or not isinstance(sha, str) or re.fullmatch(r'[0-9a-fA-F]{40}', sha) is None):
            raise ValueError
        return sha.lower()
    except (ValueError, TypeError, KeyError, AzurePullRequestEvidenceError):
        raise AzurePullRequestEvidenceError('Azure DevOps could not verify this active pull request and its source commit. Refresh and retry.') from None


def read_azure_pull_request_evidence(client: httpx.Client, organization_url: str, project: str,
                                     repository: str, number: int, token: str) -> dict:
    base, project, repository = _base(organization_url), _guid(project), _guid(repository)
    if type(number) is not int or number < 1 or not isinstance(token, str) or not token:
        raise AzurePullRequestEvidenceError('The selected pull request is invalid.')
    project_url = f'{base}/{project}'
    pr_url = f'{project_url}/_apis/git/repositories/{repository}/pullRequests/{number}'
    sha = _head(_get(client, pr_url, token, {'api-version': '7.1'}), repository, number)
    artifact = f'vstfs:///CodeReview/CodeReviewId/{project}/{number}'
    policy_response = _get(client, f'{project_url}/_apis/policy/evaluations', token,
                           {'artifactId': artifact, 'includeNotApplicable': 'true', '$top': 101, 'api-version': '7.1-preview.1'})
    status_response = _get(client, f'{pr_url}/statuses', token, {'api-version': '7.1'})

    policies, policy_reason = [], None
    try:
        if policy_response is None:
            raise ValueError
        body = policy_response.json()
        rows = body['value']
        if (not isinstance(rows, list) or len(rows) > 100 or type(body.get('count')) is not int or body.get('count') != len(rows)
                or policy_response.headers.get('x-ms-continuationtoken')):
            raise ValueError
        for row in rows:
            config, status = row['configuration'], row['status']
            name = config['type']['displayName']
            blocking = config.get('isBlocking')
            if (row.get('artifactId', artifact).casefold() != artifact.casefold()
                    or not isinstance(name, str) or not name.strip() or len(name) > 255 or any(ord(c) < 32 for c in name)
                    or status not in {'queued', 'running', 'approved', 'rejected', 'notApplicable', 'broken', 'notSet'}
                    or (blocking is not None and type(blocking) is not bool)):
                raise ValueError
            policies.append({'name': name.strip(), 'status': status, 'blocking': blocking})
    except (ValueError, TypeError, KeyError, AttributeError):
        policies = []
        policy_reason = 'Azure DevOps policy evaluations are unavailable or incomplete. Check Code: Read access and retry.'

    statuses, status_reason = [], None
    try:
        if status_response is None:
            raise ValueError
        body = status_response.json()
        rows = body['value']
        if (not isinstance(rows, list) or len(rows) > 100 or type(body.get('count')) is not int or body.get('count') != len(rows)
                or status_response.headers.get('x-ms-continuationtoken')):
            raise ValueError
        for row in rows:
            name, state = row['context']['name'], row['state']
            genre = row['context'].get('genre') or ''
            if (not isinstance(name, str) or not name.strip() or len(name) > 255 or any(ord(c) < 32 for c in name)
                    or not isinstance(genre, str) or len(genre) > 255 or any(ord(c) < 32 for c in genre)
                    or state not in {'notSet', 'pending', 'succeeded', 'failed', 'error', 'notApplicable'}):
                raise ValueError
            statuses.append({'name': name.strip(), 'genre': genre.strip(), 'state': state})
    except (ValueError, TypeError, KeyError):
        statuses = []
        status_reason = 'Azure DevOps pull-request statuses are unavailable or incomplete. Check Code: Read access and retry.'
    if _head(_get(client, pr_url, token, {'api-version': '7.1'}), repository, number) != sha:
        raise AzurePullRequestEvidenceError('The pull-request source commit changed while evidence was loading. Refresh and retry.')
    return {'number': number, 'head_sha': sha, 'observed_at': datetime.now(timezone.utc).isoformat(),
            'policies': policies, 'policy_reason': policy_reason, 'statuses': statuses, 'status_reason': status_reason}
