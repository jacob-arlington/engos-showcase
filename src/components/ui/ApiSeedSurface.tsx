import React, { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { apiRequest } from '../../api/client';
import { browserRecoveryRevision, subscribeBrowserRecovery } from '../../api/browserRequestGate';
import { useAppStore } from '../../store';
import { createPortal } from 'react-dom';
import { AskRIButton } from './AskRIButton';
import { cardChatContext } from './cardChatContext';
import { hasValidSBOMAttestations, isScopedSBOMCard } from './sbomAttestationEvidence';
import { hasValidRiskAssessmentCard } from './riskAssessmentCardEvidence';
import { hasValidQualityScoreCard } from './qualityScoreCardEvidence';
import { hasValidRiskReductionCard } from './riskReductionCardEvidence';
import { hasValidTestQueue } from './testQueueEvidence';
import type { PullRequestEvidence } from '../modals/CodeReviewQueueModal';

export interface SeedTask {
  id: string;
  name: string;
  start: string;
  end: string;
  progress: number | null;
  status?: string | null;
  dependencies: string[] | null;
  type: 'task' | 'milestone';
}

export interface SeedCard {
  id: string;
  card_instance_id?: string;
  title: string;
  metric: { value: string; label: string };
  description: string;
  status_line: string;
  tasks?: SeedTask[];
  items?: Array<{ title: string; description: string; cta: string; run_id?: string; provider_code?: string; source_record_id?: string; source_resource?: string | null; url?: string | null }>;
  details?: Array<{ label: string; value: string }>;
  sbom_attestations?: Array<{
    project_id: string; workspace_id: string; project_name: string; repository: string; tag_name: string;
    release_id: string; asset_id: string; asset_name: string; sha256: string; sbom_format: string;
    format_version: string; component_count: number; signer: string; verified_at: string;
  }>;
  sbom_attestations_total?: number;
  sbom_attestations_truncated?: boolean;
  deployment_history?: {
    total: number; truncated: boolean;
    entries: Array<{ project_id: string; resource_id: string; source: string; deployment_id: string; target: string; observed_at: string; revision: string | null; status: string | null }>;
  };
  review_items?: Array<{ label: string; url: string | null }>;
  incident_evidence?: { total: number; truncated: boolean; review_coverage_known: boolean; items: Array<{ id: string; source_record_id: string; project_id: string; workspace_id: string; title: string; provider: string; state: string; url: string | null; reviews: Array<{ id: string; source_record_id: string; title: string; provider: string; url: string | null }>; reviews_truncated: boolean }> };
  pipeline_definitions?: { total: number; truncated: boolean; items: Array<{ source_record_id: string; project_id: string; workspace_id: string; provider: string; name: string; resource: string; repository: string | null; workflow_path: string | null; metadata: string; url: string | null }> };
  release_inventory?: { total: number; truncated: boolean; items: Array<{ source_record_id: string; project_id: string; workspace_id: string; provider: string; name: string; status: string; resource: string; repository: string | null; tag: string | null; url: string | null }> };
  milestone_items?: Array<{ id: string; name: string; planned_date: string | null; status: string | null }>;
  dependency_analysis?: {
    projects_truncated: boolean;
    projects: Array<{
      id: string; name: string; source: string;
      nodes: Array<{ id: string; name: string; version: string; type: string; group: string; ecosystem: string }>;
      edges: Array<{ from: string; to: string }>;
      relationships_declared: boolean; nodes_truncated: boolean; edges_truncated: boolean;
    }>;
  };
  dependency_change_history?: {
    untracked_repositories: string[];
    repositories: Array<{
      repository: string; tracked_since: string; last_compared_at: string | null; comparisons: number;
      entries: Array<{
        observed_at: string; previous_observed_at: string; comparable?: false; reason?: string;
        added_count?: number; removed_count?: number; version_changed_count?: number;
        added?: string[]; removed?: string[]; version_changed?: Array<{ package: string; from: string; to: string }>;
      }>;
    }>;
  };
  velocity_analysis?: {
    unit: string;
    history_truncated: boolean;
    history: Array<{ source: string; resource_id: string; sprint_id: string; name: string; team: string; completed_points: number; completed_at: string; boundary_basis: string }>;
    current: { summary: string; sprint_count: number | null; completed_items: number | null; carryover_count: number | null };
  };
  bottleneck_analysis?: {
    phases: Array<{ phase: string; label: string; mean_seconds: number | null; duration: string; longest: boolean }>;
  };
  flow_analysis?: {
    active_seconds: number;
    waiting_seconds: number;
    cycles_truncated: boolean;
    cycles: Array<{
      source: string;
      project_id: string;
      resource_id: string;
      work_item_id: string;
      completed_at: string;
      active_seconds: number;
      waiting_seconds: number;
      active_time: string;
      waiting_time: string;
    }>;
  };
  test_cases?: Array<{ id: string; title: string; project: string; status: string; source_record_id: string; project_id: string; workspace_id: string; provider: string; url: string | null }>;
  defects?: Array<{ id: string; title: string; project: string; status: string; priority: string; source: string; source_record_id: string; project_id: string; workspace_id: string; url: string | null }>;
  qa_stories?: { total: number; truncated: boolean; items: Array<{ id: string; title: string; status: string; provider: string; source_project: string; project: string }> };
  stale_case_evidence?: { total: number; truncated: boolean; items: Array<{ id: string; title: string; requirement: string; criterion: string; project: string; source_session_id: string | null; source_fingerprint: string }> };
  workflow_runs?: { total: number; truncated: boolean; items: Array<{ source_record_id: string; id: string; title: string; project: string; provider: string; resource: string; status: string; result: string; updated_at: string | null; url: string | null; source_resource: string | null }> };
  uat_sessions?: Array<{
    id: string;
    title: string;
    status: string;
    due_on: string | null;
    assignment_count: number;
    result_count: number;
    signoff_count: number;
  }>;
  ri_sessions?: Array<{
    id: string;
    title: string;
    status: string;
    updated_at: string;
    project_name: string;
  }>;
  source: 'project_live_data';
  provenance?: { source: string; formula?: string; reason?: string; mapping_status?: 'mapped' | 'unmapped'; record_count?: number | null; project_id?: string; workspace_id?: string; calculated_at?: string; sprint_status_counts?: { total: number; completed: number | null; unfinished: number | null; in_progress: number | null; not_started: number | null; blocked: number | null; carryover: number | null }; sprint_item_evidence?: {items: Array<{id: string; title: string | null}>; complete: boolean; story_points: number | null; completed_items?: Array<{id: string; title: string | null}>; completed_complete?: boolean; completed_story_points?: number | null; in_progress_items?: Array<{id: string; title: string | null}>; in_progress_complete?: boolean; in_progress_story_points?: number | null; not_started_items?: Array<{id: string; title: string | null}>; not_started_complete?: boolean; not_started_story_points?: number | null; blocked_items?: Array<{id: string; title: string | null}>; blocked_complete?: boolean; blocked_total?: number | null; blocked_story_points?: number | null; carryover_items?: Array<{id: string; title: string | null}>; carryover_complete?: boolean; carryover_detail?: {items: Array<{id: string; title: string | null; state: string | null; blocked: boolean | null; story_points: number | null; estimate_required: boolean}>; complete: boolean}}; sprint_evidence?: Array<{ source: string; name: string; available: boolean; reasons: string[]; deadline?: string }> };
}

interface SeedResponse {
  source: 'project_live_data';
  project_id: string | null;
  workspace_id: string | null;
  retry_after_seconds?: number | null;
  cards: SeedCard[];
}

const SUPPORTING_CARD_TITLES_BY_VIEW: Record<string, string[]> = {
  dashboard: ['Sprint Health', 'Automated Execution', 'Release Pipeline', 'Code Review Queue', 'Code Health', 'Delivery Timeline', 'Branch & Version Health', 'Release Timeline', 'My Story', 'Test Coverage', 'AI Suggestions', 'Team Collaboration', 'Compliance Tags'],
  intelligence: ['Requirements Inventory', 'Completeness Score', 'Conflict Radar', 'Enhancement Queue', 'Compliance Tags', 'Meeting Intelligence', 'Team Collaboration'],
  insights: ['Bottleneck Analysis'],
  development: ['Release Status', 'Code Review Queue', 'Code Health', 'Delivery Timeline', 'Branch & Version Health', 'Release Timeline', 'My Story', 'Test Coverage', 'AI Suggestions', 'Team Collaboration', 'Compliance Tags'],
  quality: ['My Test Queue', 'Pipeline Runs', 'Open Defects', 'SBOM Management', 'Artifact Cryptography', 'Compliance Tags'],
  release: ['Pending Approvals', 'Go / No-Go Decision', 'Release Plan', 'Promotion Gate Status', 'Security Gate Status', 'Quality Gates', 'Freshness & Coverage', 'Incident Command'],
};

interface CardTarget {
  element: HTMLElement;
  id: string;
  title: string;
  hasAskRI: boolean;
}

export type SeedState =
  | { key: string; status: 'loading'; refresh: () => void }
  | { key: string; status: 'ready'; cards: Record<string, SeedCard>; cardsByTitle: Record<string, SeedCard>; refresh: () => void }
  | { key: string; status: 'error'; message: string; refresh: () => void };

const CardSeedContext = createContext<SeedState | null>(null);
const PullRequestEvidenceContext = createContext<(evidence: PullRequestEvidence | null) => void>(() => {});

export const useCardSeeds = () => useContext(CardSeedContext);
export const useRegisterPullRequestEvidence = () => useContext(PullRequestEvidenceContext);

export const useLiveCard = (title: string) => {
  const state = useCardSeeds();
  const card = state?.status === 'ready' ? state.cards[title] ?? state.cardsByTitle[title] : undefined;
  return {
    card,
    value: card?.metric.value ?? 'N/A',
    label: card?.metric.label ?? 'project data unavailable',
    description: card?.description ?? (state?.status === 'error' ? 'The live metrics API is unavailable.' : 'No mapped project data is available.'),
    statusLine: card?.status_line ?? 'N/A · no mapped project data',
    tasks: card?.tasks ?? [],
    items: card?.items ?? [],
  };
};

/** Fetches project-scoped API metrics while preserving every card's existing UI. */
export const ApiSeedSurface: React.FC<{ children: React.ReactNode; refreshSignal?: number }> = ({ children, refreshSignal = 0 }) => {
  const surfaceRef = useRef<HTMLDivElement>(null);
  const [targets, setTargets] = useState<CardTarget[]>([]);
  const [seedState, setSeedState] = useState<SeedState | null>(null);
  const [refreshRevision, setRefreshRevision] = useState(0);
  const refresh = useCallback(() => setRefreshRevision((revision) => revision + 1), []);
  const recoveryRevision = useSyncExternalStore(subscribeBrowserRecovery, browserRecoveryRevision, browserRecoveryRevision);
  const { activeView, currentWorkspaceId, currentProjectId, currentWorkspace, currentProject, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated, setChatOverride, setChatHidden } = useAppStore();
  const workspaceId = currentWorkspaceId ?? '';
  const projectId = currentProjectId ?? '';

  useLayoutEffect(() => {
    const surface = surfaceRef.current;
    if (!surface) return;

    const scan = () => {
      const next = Array.from(surface.querySelectorAll<HTMLElement>('article.card'))
        .map((element, index) => {
          const title = element.querySelector<HTMLElement>('.card-title')?.textContent?.trim() || '';
          const id = element.dataset.cardId?.trim() || `legacy-${activeView}-${userRole}-${index}-${title.toLocaleLowerCase()}`;
          const hasAskRI = Array.from(element.querySelectorAll<HTMLButtonElement>('button:not([data-card-ask-ri="generated"])'))
            .some(button => /\bask\s*ri\b/i.test(button.getAttribute('aria-label') || button.textContent || ''));
          return { element, id, title, hasAskRI };
        })
        .filter((target) => target.title);
      setTargets((previous) => previous.length === next.length && previous.every((target, index) =>
        target.element === next[index].element && target.id === next[index].id && target.title === next[index].title && target.hasAskRI === next[index].hasAskRI,
      ) ? previous : next);
    };

    scan();
    const observer = new MutationObserver(scan);
    observer.observe(surface, { childList: true, characterData: true, subtree: true });
    return () => observer.disconnect();
  }, [activeView, userRole]);

  const supportingCardTitles = [
    ...(SUPPORTING_CARD_TITLES_BY_VIEW[activeView] ?? []),
    ...(activeView === 'dashboard' && ['Admin','Super Admin'].includes(userRole) ? ['Platform Health','Workspace Overview','Workspace Members','Integrations'] : []),
    ...(targets.some(target => ['Sprint Health', 'Squad Capacity', 'Engineer Allocation', 'Team Capacity'].includes(target.title))
      ? ['Team Velocity', 'Sprint Health', 'Sprint Progress', 'Team Capacity', 'Engineer Allocation', 'AI Suggestions'] : []),
    ...(targets.some(target => target.title === 'Delivery Status') ? ['Sprint / Release Orchestration'] : []),
    ...(targets.some(target => target.title === 'Org-wide Drift Dashboard') ? ['Stale Tests'] : []),
    ...(targets.some(target => ['AI Model Route', 'AI Cost Centre', 'AI Budget', 'AI Spend & Budget', 'Usage & Billing'].includes(target.title))
      ? ['AI Model Route', 'Usage & Billing'] : []),
  ];
  const requestedCardTitles = [...new Set([...targets.map((target) => target.title), ...supportingCardTitles])];
  const instanceKey = targets.map((target) => `${target.id}\u001e${target.title}`).join('\u001f');
  const titleKey = requestedCardTitles.join('\u001f');
  const requestKey = JSON.stringify([activeView, projectId, workspaceId, userRole, userName, authSubject, authMode, isAuthenticated, currentEnvironment, instanceKey, titleKey, recoveryRevision, refreshSignal]);
  const current = seedState?.key === requestKey ? seedState : null;
  const selectedPullRequest = useRef<{key:string; evidence:PullRequestEvidence} | null>(null);
  const registerPullRequest = useCallback((evidence: PullRequestEvidence | null) => {
    selectedPullRequest.current = evidence ? {key:requestKey,evidence} : null;
  }, [requestKey]);

  const handleAskRI = (event: React.MouseEvent<HTMLDivElement>) => {
    const button = (event.target as Element).closest('button');
    if (!button || !/\bask\s*ri\b/i.test(button.getAttribute('aria-label') || button.textContent || '')) return;
    const target = targets.find(item => item.element === button.closest('article.card'));
    if (!target) return;
    event.preventDefault();
    event.stopPropagation();
    // Exact card instance, not DOM text or handwritten fixture props, is the evidence boundary.
    const card = current?.status === 'ready' ? current.cards[target.id] : undefined;
    const status = current?.status === 'error' ? current.message : current?.status ?? 'loading';
    const selected = selectedPullRequest.current;
    const evidence = current?.status === 'ready' && selected?.key === requestKey && selected.evidence.project_id === projectId
      && ['CI Gate Status', 'Pre-PR Checklist'].includes(target.title) ? selected.evidence : undefined;
    const related = current?.status === 'ready' && target.title === 'Org-wide Drift Dashboard' ? current.cardsByTitle['Stale Tests'] : undefined;
    const scopedRelated = related && (projectId ? related.provenance?.project_id === projectId
      : workspaceId && related.provenance?.project_id == null)
      && (!workspaceId || related.provenance?.workspace_id === workspaceId) ? related : undefined;
    setChatOverride(cardChatContext(target.title, card, status, `${currentWorkspace} / ${currentProject} / ${currentEnvironment} / ${activeView}`, evidence, scopedRelated));
    setChatHidden(false);
  };

  useEffect(() => {
    if (targets.length === 0) return;
    const controller = new AbortController();
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    setSeedState({ key: requestKey, status: 'loading', refresh });
    void apiRequest<SeedResponse>('/cards/live', {
      method: 'POST',
      signal: controller.signal,
      body: JSON.stringify({
        project_id: projectId || null,
        workspace_id: workspaceId || null,
        view: activeView,
        role: userRole,
        card_titles: supportingCardTitles.filter((title) => !targets.some((target) => target.title === title)),
        card_instances: targets.map(({ id, title }) => ({ id, title })),
      }),
    }).then((response) => {
      if (controller.signal.aborted) return;
      response.cards = response.cards.map(card => card.title === 'My Test Queue' && !hasValidTestQueue(card, projectId || null, workspaceId || null)
        ? { ...card, metric: { value: 'N/A', label: 'open assigned test cases' }, description: 'Test case rows are unavailable for the selected scope.', status_line: 'N/A', details: [], test_cases: [] }
        : card);
      for (const card of response.cards) {
        if (card.title === 'Risk Reduction' && !hasValidRiskReductionCard(card, projectId || null, workspaceId || null)) {
          throw new Error('Risk reduction response does not match the current scope or evidence contract.');
        }
        if (card.title === 'Quality Score' && !hasValidQualityScoreCard(card, projectId || null, workspaceId || null)) {
          throw new Error('Quality score response does not match the current scope or evidence contract.');
        }
        if (['Risk Assessment','Strategic Risk Assessment'].includes(card.title) && !hasValidRiskAssessmentCard(card, projectId || null, workspaceId || null)) {
          throw new Error('Risk assessment response does not match the current scope or evidence contract.');
        }
        if (card.title === 'SBOM Attestation' && (!isScopedSBOMCard(card, projectId || null, workspaceId || null)
            || typeof card.metric?.value !== 'string'
            || !card.metric.value.startsWith('N/A') && !hasValidSBOMAttestations(card, projectId || null, workspaceId || null))) {
          throw new Error('SBOM verification response does not match the current scope or evidence contract.');
        }
      }
      const cardsByTitle: Record<string, SeedCard> = Object.fromEntries(
        response.cards.filter((card) => !card.card_instance_id).map((card) => [card.title, card]),
      );
      const instancesByTitle = new Map<string, SeedCard[]>();
      for (const card of response.cards) {
        if (!card.card_instance_id) continue;
        const matches = instancesByTitle.get(card.title) ?? [];
        matches.push(card);
        instancesByTitle.set(card.title, matches);
      }
      for (const [title, matches] of instancesByTitle) {
        if (matches.length === 1) cardsByTitle[title] = matches[0];
      }
      setSeedState({
        key: requestKey,
        status: 'ready',
        cards: Object.fromEntries(response.cards.filter((card) => card.card_instance_id).map((card) => [card.card_instance_id!, card])),
        cardsByTitle,
        refresh,
      });
      const retryScopeMatches = projectId
        ? response.project_id === projectId && (!workspaceId || response.workspace_id === workspaceId)
        : !!workspaceId && response.project_id === null && response.workspace_id === workspaceId;
      if (retryScopeMatches && Number.isInteger(response.retry_after_seconds)
          && response.retry_after_seconds! >= 1 && response.retry_after_seconds! <= 60) {
        retryTimer = setTimeout(refresh, response.retry_after_seconds! * 1000);
      }
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      setSeedState({
        key: requestKey,
        status: 'error',
        message: error instanceof Error ? error.message : 'Live card metrics API is unavailable.',
        refresh,
      });
    });
    return () => { controller.abort(); if (retryTimer) clearTimeout(retryTimer); };
  }, [activeView, projectId, userRole, requestKey, targets.length, refreshRevision, refresh]);

  return (
    <div ref={surfaceRef} className="api-seed-surface" onClickCapture={handleAskRI}>
      <PullRequestEvidenceContext.Provider value={registerPullRequest}><CardSeedContext.Provider value={current}>
        <div className="api-seed-status" role="status" aria-live="polite">
          {current?.status === 'error'
            ? `Live metrics unavailable: ${current.message}`
            : current?.status === 'ready'
              ? projectId ? 'Project selected · mapped API data is shown; unavailable metrics remain N/A' : workspaceId ? 'Workspace selected · mapped source-health data is shown; unsupported project metrics remain N/A' : 'No matching API project or workspace selected · unavailable metrics are shown as N/A'
              : 'Loading project metrics from the API…'}
        </div>
        {children}
        {targets.filter(target => !target.hasAskRI).map(target => createPortal(
          <AskRIButton title={target.title} cardId={target.id} generated style={{ marginTop: 8 }} />,
          target.element.querySelector('.btn-row') ?? target.element,
          target.id,
        ))}
      </CardSeedContext.Provider></PullRequestEvidenceContext.Provider>
    </div>
  );
};
