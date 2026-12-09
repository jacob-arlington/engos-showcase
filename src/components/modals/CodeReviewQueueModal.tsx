import React, { useEffect, useRef, useState } from 'react';
import { GitPullRequest } from 'lucide-react';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';
import { apiRequest } from '../../api/client';
import { GitHubUserIdentityConnect } from './GitHubUserIdentityConnect';

type ReviewPage = { available: boolean; project_id: string | null; workspace_id: string | null; reason?: string;
  offset?: number; limit?: number; total?: number; revision?: string; items?: Array<{label:string; value:string; url:string | null; provider?:string; source_record_id?:string}> };

export type PullRequestCI = {provider:'github'; project_id:string; source_record_id:string; repository:string; number:number; head_sha:string; observed_at:string;
  checks:Array<{name:string; status:string; conclusion:string | null}>; check_reason:string | null;
  statuses:Array<{name:string; state:string}>; status_reason:string | null};
export type AzurePullRequestEvidence = {provider:'azure_devops'; project_id:string; source_record_id:string; repository:string; number:number; head_sha:string; observed_at:string;
  policies:Array<{name:string; status:string; blocking:boolean | null}>; policy_reason:string | null;
  statuses:Array<{name:string; genre:string; state:string}>; status_reason:string | null};
export type PullRequestEvidence = PullRequestCI | AzurePullRequestEvidence;

const safeReviewUrl = (value: string | null) => {
  if (!value) return null;
  try {
    const url = new URL(value);
    const host = url.hostname.toLowerCase();
    return url.protocol === 'https:' && !url.username && !url.password && (!url.port || url.port === '443')
      && !url.search && !url.hash && (host === 'github.com' || host === 'gitlab.com' || host === 'dev.azure.com' || host.endsWith('.visualstudio.com'))
      ? url.href : null;
  } catch { return null; }
};

export const CodeReviewQueueModal: React.FC<{
  initialTab?: 'queue' | 'approved' | 'stale'; cardTitle?: 'Code Review Queue' | 'Review Requests' | 'My PRs'; onClose: () => void;
  onCISelected?: (result: PullRequestEvidence | null) => void;
}> = ({ initialTab = 'queue', cardTitle = 'Code Review Queue', onClose, onCISelected }) => {
  const [tab, setTab] = useState(initialTab);
  const state = useCardSeeds();
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, userRole, currentEnvironment, userName, authSubject, authMode, isAuthenticated } = useAppStore();
  const scope = JSON.stringify([currentProjectId, currentWorkspaceId, userRole, currentEnvironment, userName, authSubject, authMode, isAuthenticated]);
  const [openedScope] = useState(scope);
  const [pageRequest, setPageRequest] = useState<{offset:number; revision?:string}>({offset:0});
  const [page, setPage] = useState<ReviewPage | null>(null);
  const [pageError, setPageError] = useState('');
  const [pageLoading, setPageLoading] = useState(false);
  const [selectedCI, setSelectedCI] = useState<{id:string; provider:'github' | 'azure_devops'} | null>(null);
  const [ciAttempt, setCIAttempt] = useState(0);
  const [ci, setCI] = useState<PullRequestEvidence | null>(null);
  const [ciError, setCIError] = useState('');
  const [ciLoading, setCILoading] = useState(false);
  const dialog = useRef<HTMLDivElement>(null);
  const candidate = state?.status === 'ready' ? state.cardsByTitle[cardTitle] : undefined;
  const card = candidate && (currentProjectId ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.project_id == null)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  const loading = !state || state.status === 'loading';
  const unavailable = !card || card.metric.value.startsWith('N/A');
  useEffect(() => { if (scope !== openedScope) onClose(); }, [scope, openedScope, onClose]);
  useEffect(() => { setSelectedCI(null); setCI(null); setCIError(''); }, [scope, tab, pageRequest.offset, pageRequest.revision, loading]);
  useEffect(() => {
    let active = true;
    setCI(null); setCIError('');
    if (!selectedCI || !currentProjectId || scope !== openedScope || tab !== 'queue' || loading) { setCILoading(false); return () => { active = false; }; }
    setCILoading(true);
    const endpoint = selectedCI.provider === 'github' ? '/cards/github-pull-request-ci' : '/cards/azure-pull-request-evidence';
    apiRequest<PullRequestEvidence>(endpoint, {method:'POST', body:JSON.stringify({project_id:currentProjectId,source_record_id:selectedCI.id})})
      .then(result => {
        if (!active) return;
        if (result.provider !== selectedCI.provider || result.project_id !== currentProjectId || result.source_record_id !== selectedCI.id || !/^[0-9a-f]{40}$/.test(result.head_sha || '')
          || typeof result.repository !== 'string' || !Number.isInteger(result.number) || result.number < 1 || typeof result.observed_at !== 'string'
          || !Array.isArray(result.statuses) || result.statuses.length > 100
          || result.statuses.some(status => !status || typeof status.name !== 'string' || typeof status.state !== 'string')
          || (result.status_reason !== null && typeof result.status_reason !== 'string')
          || (result.provider === 'github' && (!Array.isArray(result.checks) || result.checks.length > 100
            || result.checks.some(check => !check || typeof check.name !== 'string' || typeof check.status !== 'string' || (check.conclusion !== null && typeof check.conclusion !== 'string'))
            || (result.check_reason !== null && typeof result.check_reason !== 'string')))
          || (result.provider === 'azure_devops' && (!Array.isArray(result.policies) || result.policies.length > 100
            || result.policies.some(policy => !policy || typeof policy.name !== 'string' || typeof policy.status !== 'string' || (policy.blocking !== null && typeof policy.blocking !== 'boolean'))
            || result.statuses.some(status => typeof status.genre !== 'string')
            || (result.policy_reason !== null && typeof result.policy_reason !== 'string')))) throw new Error('Check results did not match the selected pull request. Refresh and retry.');
        setCI(result);
        onCISelected?.(result);
      }).catch(reason => { if (active) setCIError(reason instanceof Error ? reason.message : 'Pull-request checks are unavailable.'); })
      .finally(() => { if (active) setCILoading(false); });
    return () => { active = false; };
  }, [selectedCI, ciAttempt, currentProjectId, scope, openedScope, tab, loading, onCISelected]);
  useEffect(() => {
    let active = true;
    setPage(null); setPageError('');
    if (scope !== openedScope || tab !== 'queue' || loading || unavailable) { setPageLoading(false); return () => { active = false; }; }
    setPageLoading(true);
    apiRequest<ReviewPage>('/cards/review-queue', {method:'POST', body:JSON.stringify({project_id:currentProjectId ?? null,
      workspace_id:currentWorkspaceId ?? null, title:cardTitle, offset:pageRequest.offset, limit:20, revision:pageRequest.revision ?? null})})
      .then(result => {
        if (!active) return;
        if (result.project_id !== (currentProjectId ?? null) || (currentWorkspaceId && result.workspace_id !== currentWorkspaceId)) throw new Error('Review results did not match the selected scope. Refresh evidence.');
        if (!result.available) { setPageError(result.reason || 'Review inventory unavailable.'); return; }
        if (result.offset !== pageRequest.offset || result.limit !== 20 || !Number.isInteger(result.total) || (result.total ?? -1) < 0
          || !Array.isArray(result.items) || result.items.length !== Math.min(20, Math.max(0, (result.total ?? 0) - pageRequest.offset))
          || result.items.some(item => !item || typeof item.label !== 'string' || typeof item.value !== 'string' || (item.url !== null && typeof item.url !== 'string'))
          || !/^[0-9a-f]{64}$/.test(result.revision || '')
          || (pageRequest.revision && result.revision !== pageRequest.revision)) throw new Error('Review results changed or were incomplete. Refresh evidence.');
        if (String(result.total) !== card?.metric.value) throw new Error('Review inventory changed. Refresh evidence to continue.');
        setPage(result);
      }).catch(reason => { if (active) setPageError(reason instanceof Error ? reason.message : 'Review inventory unavailable.'); })
      .finally(() => { if (active) setPageLoading(false); });
    return () => { active = false; };
  }, [scope, openedScope, tab, loading, unavailable, card?.metric.value, cardTitle, currentProjectId, currentWorkspaceId, pageRequest.offset, pageRequest.revision]);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary') ?? []);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); previous?.focus(); };
  }, [onClose]);
  if (scope !== openedScope) return null;
  const dialogTitle = cardTitle === 'My PRs' ? 'My pull requests' : cardTitle;
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label={dialogTitle} tabIndex={-1} data-api-live-action="true">
    <ModalShell title={dialogTitle} icon={<GitPullRequest size={16} />}
      tabs={[{ id: 'queue', label: 'Queue' }, { id: 'approved', label: 'Approval history' }, { id: 'stale', label: 'Stale branches' }]}
      activeTab={tab} onTabChange={value => setTab(value as typeof tab)} onClose={onClose}>
      <p>{currentProject || currentWorkspace || 'No selected scope'} - {cardTitle} - read-only synced review evidence</p>
      <button className="low-btn" disabled={loading} onClick={() => { setPageRequest({offset:0}); state?.refresh(); }}>Refresh evidence</button>
      {cardTitle !== 'Code Review Queue' && currentProjectId && <GitHubUserIdentityConnect projectId={currentProjectId} onChanged={() => state?.refresh()} />}
      {loading ? <p role="status">Loading current review evidence...</p>
        : state?.status === 'error' ? <p role="alert">{state.message}</p>
        : tab === 'approved' ? <p role="status">N/A - Approval and merge history are not returned by this card. No approval action is available in EngOS; review and approve in the provider.</p>
        : tab === 'stale' ? <p role="status">N/A - Stale-branch age, merge conflicts and safe deletion are not measured. No branch changes can be made here.</p>
        : unavailable ? <p role="status">{card?.provenance?.reason || card?.description || 'Select an authorized project or workspace and sync its code resources.'}</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3>
          <p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table">
            <caption>Current selected review inventory - up to five recent requests</caption>
            <thead><tr><th scope="col">Evidence</th><th scope="col">Provider value</th></tr></thead>
            <tbody>{(card.details ?? []).map((detail, index) => <tr key={`${detail.label}:${index}`}>
              <th scope="row" style={{ overflowWrap: 'anywhere' }}>{detail.label}</th><td>{detail.value}</td>
            </tr>)}</tbody>
          </table>
          <h4>Open provider reviews</h4>
          {pageLoading ? <p role="status">Loading review page...</p> : pageError ? <p role="alert">{pageError}</p> : page?.items && <>
            <p>{page.total === 0 ? 'No open reviews in the selected inventory.' : `Showing ${page.offset! + 1}–${page.offset! + page.items.length} of ${page.total} open reviews.`}</p>
            <ul>{page.items.map((item, index) => {
              const url = safeReviewUrl(item.url);
              return <li key={`${item.label}-${index}`}>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{item.label}</a>
                : <span>{item.label} · provider link unavailable</span>}<div>{item.value}</div>
                {currentProjectId && (item.provider === 'github' || item.provider === 'azure_devops') && item.source_record_id && <button className="low-btn" onClick={() => {onCISelected?.(null); setSelectedCI({id:item.source_record_id!,provider:item.provider as 'github' | 'azure_devops'}); setCIAttempt(value => value + 1);}}>Review {item.provider === 'github' ? 'CI checks' : 'policy evidence'} for {item.label}</button>}
              </li>;
            })}</ul>
            <button className="low-btn" disabled={page.offset === 0} onClick={() => setPageRequest({offset:Math.max(0, page.offset! - 20),revision:page.revision})}>Previous reviews</button>
            <button className="low-btn" disabled={page.offset! + page.items.length >= page.total!} onClick={() => setPageRequest({offset:page.offset! + 20,revision:page.revision})}>Next reviews</button>
          </>}
          {selectedCI && <section aria-label="Selected pull request CI checks">
            <h4>Selected pull request CI checks</h4>
            {ciLoading ? <p role="status">Loading current GitHub checks...</p> : ciError ? <p role="alert">{ciError}</p> : ci && <>
              <p>{ci.repository} · PR #{ci.number} · {ci.provider === 'github' ? 'head' : 'last merge source'} {ci.head_sha} · observed {ci.observed_at}</p>
              <p>{ci.provider === 'github' ? 'These are provider-reported checks for this exact head commit. They do not establish required policy, mergeability, or release authorization.' : 'These are provider-reported PR policy evaluations and statuses. The last merge source may lag the source branch; this snapshot does not establish mergeability or release authorization.'}</p>
              {ci.provider === 'github' ? (ci.check_reason ? <p>{ci.check_reason}</p> : ci.checks.length ? <ul>{ci.checks.map((check,index)=><li key={`${check.name}-${index}`}>{check.name}: {check.status}{check.conclusion ? ` · ${check.conclusion}` : ''}</li>)}</ul> : <p>No check runs reported for this commit.</p>)
                : (ci.policy_reason ? <p>{ci.policy_reason}</p> : ci.policies.length ? <ul>{ci.policies.map((policy,index)=><li key={`${policy.name}-${index}`}>{policy.name}: {policy.status} · {policy.blocking === null ? 'blocking unknown' : policy.blocking ? 'blocking' : 'non-blocking'}</li>)}</ul> : <p>No policy evaluations reported for this pull request.</p>)}
              {ci.status_reason ? <p>{ci.status_reason}</p> : ci.statuses.length ? <ul>{ci.statuses.map((status,index)=><li key={`${status.name}-${index}`}>{status.name}: {status.state}</li>)}</ul> : <p>No {ci.provider === 'github' ? 'commit statuses reported for this commit' : 'statuses reported for this pull request'}.</p>}
              {ci.provider === 'azure_devops' && ci.statuses.length > 0 && <p>PR status records may include earlier iterations or superseded updates; current applicability is not established here.</p>}
            </>}
          </section>}
          <details><summary>Source and limitations</summary><p>{card.provenance?.formula}</p>
            <p>Source: {card.provenance?.source}</p>
            <p>Only imported provider review states are shown. An open request is not proof of approval, passing CI, mergeability, or release authorization.</p>
          </details>
        </>}
    </ModalShell>
  </div>;
};
