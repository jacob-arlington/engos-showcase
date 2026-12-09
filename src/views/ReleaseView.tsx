import React, { useCallback, useEffect, useState } from 'react';
import { Activity, ArrowUpRight, Check, Clock, Copy, Download, Eye, GitCompare, Layers, Lock, Octagon, Plus, RefreshCw, RotateCcw } from 'lucide-react';
import { useAppStore } from '../store';
import type { ProjectCardSet } from '../types';
import { getReleaseCards } from '../data/releaseCards';
import { ProjectCardSections } from '../components/ui/ProjectCardSections';
import { PreviewOnlySurface } from '../components/ui/PreviewOnlySurface';
import { useCardSeeds } from '../components/ui/ApiSeedSurface';
import { ReleaseGovernanceModal } from '../components/release/ReleaseGovernanceModal';
import { ReleaseReviewModal } from '../components/release/ReleaseReviewModal';
import { PolicyExceptionsModal } from '../components/release/PolicyExceptionsModal';
import { GateOverridesModal } from '../components/release/GateOverridesModal';
import { HandoffSignalsModal } from '../components/modals/HandoffSignalsModal';
import { RollbackPlanModal } from '../components/release/RollbackPlanModal';
import { ReleasePipelineModal } from '../components/modals/ReleasePipelineModal';
import { FreshnessCoverageModal } from '../components/modals/FreshnessCoverageModal';
import { trustedWorkItemUrl } from '../components/ui/trustedWorkItemUrl';
import './views.css';
import './components.css';

type TopologyEnvironment = { name: string; sourceLabel: string; value: string };

const trustedWorkflowUrl = (item: {provider: string; repository: string | null; workflow_path: string | null; url: string | null}): string | null => {
  if (item.provider !== 'github_actions' || !item.url || !item.repository || !item.workflow_path ||
    !/^[A-Za-z0-9_-][A-Za-z0-9_.-]*\/[A-Za-z0-9_-][A-Za-z0-9_.-]*$/.test(item.repository) ||
    !/^\.github\/workflows\/[A-Za-z0-9_-][A-Za-z0-9_.-]*$/.test(item.workflow_path)) return null;
  try {
    const url = new URL(item.url);
    const expected = `/${item.repository}/actions/workflows/${item.workflow_path.split('/').at(-1)}`;
    const path = decodeURIComponent(url.pathname).toLowerCase();
    const filePrefix = `/${item.repository}/blob/`.toLowerCase();
    const fileSuffix = `/${item.workflow_path}`.toLowerCase();
    const branch = path.startsWith(filePrefix) && path.endsWith(fileSuffix) ? path.slice(filePrefix.length, -fileSuffix.length) : '';
    const matchesFile = /^[a-z0-9_-][a-z0-9_.-]*$/.test(branch);
    return url.protocol === 'https:' && url.hostname === 'github.com' && !url.username && !url.password && !url.port && !url.search && !url.hash && (path === expected.toLowerCase() || matchesFile) ? url.href : null;
  } catch { return null; }
};

const trustedReleaseUrl = (item: {provider: string; repository: string | null; tag: string | null; url: string | null}): string | null => {
  if (item.provider !== 'github' || !item.url || !item.repository || !item.tag ||
    !/^[A-Za-z0-9_-][A-Za-z0-9_.-]*\/[A-Za-z0-9_-][A-Za-z0-9_.-]*$/.test(item.repository)) return null;
  try {
    const url = new URL(item.url);
    return url.protocol === 'https:' && url.hostname === 'github.com' && !url.username && !url.password && !url.port && !url.search && !url.hash &&
      decodeURIComponent(url.pathname) === `/${item.repository}/releases/tag/${item.tag}` ? url.href : null;
  } catch { return null; }
};

const topologyEnvironmentCards = (details: ReadonlyArray<{ label: string; value: string }>): TopologyEnvironment[] => {
  const separator = ` ${String.fromCharCode(183)} `;
  const sources = [
    { prefix: `Environment${separator}`, label: 'Argo CD destination' },
    { prefix: `GitHub${separator}`, label: 'GitHub configured environment' },
    { prefix: `GitLab${separator}`, label: 'GitLab configured environment' },
  ];

  return details.flatMap((detail) => {
    const source = sources.find((candidate) => detail.label.startsWith(candidate.prefix));
    return source
      ? [{ name: detail.label.slice(source.prefix.length), sourceLabel: source.label, value: detail.value }]
      : [];
  });
};

export const ReleaseView: React.FC = () => {
  const { currentProject, currentProjectId, currentWorkspaceId, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated } = useAppStore();
  const cardSeeds = useCardSeeds();
  const liveCard = (title: string) => cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle[title] : undefined;
  const topologyCard = liveCard('Environment Topology & Promotion Paths');
  const observedEnvironments = topologyEnvironmentCards(topologyCard?.details ?? []);
  const pipelineCandidate = liveCard('Pipeline Definitions');
  const pipelineCard = pipelineCandidate && (currentProjectId ? pipelineCandidate.provenance?.project_id === currentProjectId : currentWorkspaceId && pipelineCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || pipelineCandidate.provenance?.workspace_id === currentWorkspaceId) ? pipelineCandidate : undefined;
  const pipelineDefinitions = pipelineCard?.pipeline_definitions;
  const pipelineEvidenceValid = !!pipelineDefinitions && Number.isSafeInteger(pipelineDefinitions.total) && pipelineDefinitions.total >= 0 &&
    typeof pipelineDefinitions.truncated === 'boolean' && Array.isArray(pipelineDefinitions.items) &&
    pipelineDefinitions.total === Number(pipelineCard?.metric.value) && pipelineDefinitions.items.length <= pipelineDefinitions.total &&
    (pipelineDefinitions.truncated ? pipelineDefinitions.items.length < pipelineDefinitions.total : pipelineDefinitions.items.length === pipelineDefinitions.total) &&
    pipelineDefinitions.items.every(item => item && typeof item.source_record_id === 'string' && !!item.source_record_id && typeof item.name === 'string' && typeof item.resource === 'string' && typeof item.metadata === 'string') &&
    new Set(pipelineDefinitions.items.map(item => item.source_record_id)).size === pipelineDefinitions.items.length &&
    pipelineDefinitions.items.every(item => (!currentProjectId || item.project_id === currentProjectId) && (!currentWorkspaceId || item.workspace_id === currentWorkspaceId));
  const pipelineDefinitionDetails = pipelineCard?.details?.slice(2).filter((detail) => detail.label !== 'Inventory result') ?? [];
  const pipelineInventoryResult = pipelineCard?.details?.find((detail) => detail.label === 'Inventory result');
  const pipelineSample = pipelineDefinitionDetails[0];
  const releaseCandidate = cardSeeds?.status === 'ready' ? cardSeeds.cards['release-provider-timeline'] : undefined;
  const releaseCard = releaseCandidate && (currentProjectId ? releaseCandidate.provenance?.project_id === currentProjectId : currentWorkspaceId && releaseCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || releaseCandidate.provenance?.workspace_id === currentWorkspaceId) ? releaseCandidate : undefined;
  const releaseInventory = releaseCard?.release_inventory;
  const releaseInventoryValid = !!releaseInventory && Number.isSafeInteger(releaseInventory.total) && releaseInventory.total >= 0 &&
    typeof releaseInventory.truncated === 'boolean' && Array.isArray(releaseInventory.items) && releaseInventory.total === Number(releaseCard?.metric.value) &&
    (releaseInventory.truncated ? releaseInventory.items.length < releaseInventory.total : releaseInventory.items.length === releaseInventory.total) &&
    releaseInventory.items.every(item => item && typeof item.source_record_id === 'string' && !!item.source_record_id && typeof item.name === 'string' && typeof item.status === 'string' && typeof item.resource === 'string' &&
      (!currentProjectId || item.project_id === currentProjectId) && (!currentWorkspaceId || item.workspace_id === currentWorkspaceId)) &&
    new Set(releaseInventory.items.map(item => item.source_record_id)).size === releaseInventory.items.length;
  const scheduleCandidate = liveCard('Release Plan');
  const scheduleCard = scheduleCandidate && (currentProjectId ? scheduleCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && scheduleCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || scheduleCandidate.provenance?.workspace_id === currentWorkspaceId) ? scheduleCandidate : undefined;
  const rollbackPlanCard = liveCard('Rollback Plan');
  const releaseSummaryLabels = ['Release records observed', 'Selected complete release sources'];
  const releaseDetails = releaseCard?.details?.filter((detail) => !releaseSummaryLabels.includes(detail.label)) ?? [];
  const releaseInventoryCount = releaseCard?.details?.find((detail) => detail.label === 'Release records observed')?.value;
  const approvalCard = liveCard('Pending Approvals');
  const decisionCard = liveCard('Go / No-Go Decision');
  const scopedGate = (title: string) => {
    const card = liveCard(title);
    return card && currentProjectId && card.provenance?.project_id === currentProjectId &&
      (!currentWorkspaceId || card.provenance?.workspace_id === currentWorkspaceId) ? card : undefined;
  };
  const promotionGate = scopedGate('Promotion Gate Status');
  const gateFamilies = [
    { name: 'Promotion gates', card: promotionGate },
    { name: 'Security gates', card: scopedGate('Security Gate Status') },
    { name: 'Quality gates', card: scopedGate('Quality Gates') },
  ];
  const sloCard = liveCard('SLO Burn & Synthetic');
  const sloBurnSample = sloCard?.details?.find((detail) => detail.label.startsWith('SLO burn-rate sample · '));
  const sloBudgetSample = sloCard?.details?.find((detail) => detail.label.startsWith('Error-budget sample · '));
  const syntheticProbeSample = sloCard?.details?.find((detail) => detail.label.startsWith('Synthetic probe sample · '));
  const sloLatestSample = sloCard?.details?.find((detail) => detail.label === 'Latest sample');
  const workflowCandidate = liveCard('Workflow Execution Telemetry');
  const workflowCard = workflowCandidate && (currentProjectId ? workflowCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && workflowCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || workflowCandidate.provenance?.workspace_id === currentWorkspaceId) ? workflowCandidate : undefined;
  const workflowFailureRate = workflowCard?.details?.find(detail => detail.label === 'Observed failure rate')?.value ?? 'N/A';
  const workflowDetails = workflowCard?.details?.filter(detail => detail.label !== 'Observed failure rate') ?? [];
  const traceCandidate = liveCard('Freshness & Coverage');
  const traceCard = traceCandidate && (currentProjectId ? traceCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && traceCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || traceCandidate.provenance?.workspace_id === currentWorkspaceId) ? traceCandidate : undefined;
  const incidentCandidate = liveCard('Incident Command');
  const incidentCard = incidentCandidate && (currentProjectId ? incidentCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && incidentCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || incidentCandidate.provenance?.workspace_id === currentWorkspaceId) ? incidentCandidate : undefined;
  const incidents = incidentCard?.incident_evidence;
  const incidentItemsValid = !!incidents && Number.isSafeInteger(incidents.total) && incidents.total >= 0 &&
    incidents.total === Number(incidentCard?.metric.value) && incidents.items.length <= incidents.total &&
    (incidents.truncated ? incidents.items.length < incidents.total : incidents.items.length === incidents.total) &&
    new Set(incidents.items.map(item => item.source_record_id)).size === incidents.items.length &&
    incidents.items.every(item => (!currentProjectId || item.project_id === currentProjectId) &&
      (!currentWorkspaceId || item.workspace_id === currentWorkspaceId));
  const [cardSet, setCardSet] = useState<ProjectCardSet | null>(null);
  const [releaseGovernanceOpen, setReleaseGovernanceOpen] = useState(false);
  const [releaseReviewOpen, setReleaseReviewOpen] = useState(false);
  const [policyExceptionsOpen, setPolicyExceptionsOpen] = useState(false);
  const [gateWaiversOpen,setGateWaiversOpen]=useState(false);
  const [handoffReviewsOpen,setHandoffReviewsOpen]=useState(false);
  const [rollbackPlanOpen, setRollbackPlanOpen] = useState(false);
  const [workflowEvidenceScope, setWorkflowEvidenceScope] = useState<string | null>(null);
  const [traceabilityScope, setTraceabilityScope] = useState<string | null>(null);
  const workflowScope = JSON.stringify([currentProjectId, currentWorkspaceId, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated]);
  const closeWorkflowEvidence = useCallback(() => setWorkflowEvidenceScope(null), []);
  useEffect(() => setWorkflowEvidenceScope(null), [workflowScope]);
  useEffect(() => setTraceabilityScope(null), [workflowScope]);

  useEffect(() => {
    const project = currentProject || 'All Projects';
    getReleaseCards(project, userRole).then(setCardSet);
  }, [currentProject, userRole]);

  const handleCardAction = (action: string) => {
    if (action === 'release-governance--open') setReleaseGovernanceOpen(true);
  };

  return (
    <PreviewOnlySurface className="view">
<div className="top-actions" style={{paddingBottom: "2px"}}>
      <button data-api-live-action="true" className="ghost" onClick={() => setReleaseReviewOpen(true)}>Post-release reviews</button>
      <button data-api-live-action="true" className="ghost" onClick={() => setPolicyExceptionsOpen(true)}>Policy exceptions</button>
      <button data-api-live-action="true" className="ghost" onClick={() => setHandoffReviewsOpen(true)}>QA handoff reviews</button>
      <span className="tag"><Layers size={13}/> {currentProject || 'Select a project'}</span>
      <button className="freeze-tag" disabled><Octagon size={13}/> Freeze Promotions · unavailable</button>
      <span className="tag" title="Release cards are calculated from connected project integrations and persisted decisions">Live project data · N/A when unavailable</span>
    </div>
    <div className="section-lbl"><span>Action</span></div>
    <section className="dashboard-grid">
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Release Actions</div><div className="card-sub">Evidence-backed project release actions</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>Evidence summary</span>
        </div>
        <div className="action-item">
          <div className="action-dot" style={{background: "var(--red)", boxShadow: "0 0 6px var(--red)"}}></div>
          <div className="action-text"><div className="action-name">Promotion gate evaluation</div><div className="action-meta">{promotionGate?.metric.value === 'N/A' ? promotionGate.description : promotionGate?.status_line ?? 'N/A · no current project gate evidence is available.'}</div></div>
          <button data-api-live-action="true" className="ghost" onClick={() => setReleaseGovernanceOpen(true)}>Review gates</button>
        </div>
        <div className="action-item">
          <div className="action-dot" style={{background: "var(--amber)", boxShadow: "0 0 6px var(--amber)"}}></div>
          <div className="action-text"><div className="action-name">Release plan</div><div className="action-meta">{scheduleCard?.description ?? 'N/A · release plan evidence is unavailable.'}</div></div>
          <div className="action-cta" style={{cursor:'default'}}>{scheduleCard?.metric.value ?? 'N/A'}</div>
        </div>
        <div className="action-item">
          <div className="action-dot" style={{background: "var(--blue)", boxShadow: "0 0 6px var(--blue)"}}></div>
          <div className="action-text"><div className="action-name">Feature flag review</div><div className="action-meta">{liveCard('Feature Flag Lifecycle')?.description ?? 'N/A · no feature-flag source is connected.'}</div></div>
          <div className="action-cta" style={{cursor:'default'}}>{liveCard('Feature Flag Lifecycle')?.metric.value ?? 'N/A'}</div>
        </div>
      </article>
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Promotion Gate Status</div><div className="card-sub">Configured policy and persisted gate evaluations</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "700"}}>{promotionGate?.metric.value ?? 'N/A'}</span>
        </div>
        <div style={{display: "grid", gridTemplateColumns: "1fr 1fr", gap: "8px", marginTop: "10px"}}>
          {gateFamilies.map(({name, card}) => {
            const count = card?.provenance?.record_count ?? 0;
            const gates = (card?.details ?? []).slice(0, Math.min(count, 8));
            return <div className="gate-card" key={name} aria-label={name}>
              <div className="gate-card-head"><span className="gate-card-name">{name}</span><span className="gate-score">{card?.metric.value ?? 'N/A'}</span></div>
              <div className="gate-policy">{card?.metric.value === 'N/A' ? card.description : card?.status_line ?? 'Select a project to inspect current gate evidence.'}</div>
              {gates.map((gate,index) => <div className="gate-last" key={`${gate.label}-${index}`}>{gate.label} · {gate.value}</div>)}
              {count > gates.length && <div className="gate-last">Showing {gates.length} of {count} configured gates; review all in the release workflow.</div>}
              <div className="gate-last">Gate results do not authorize a release.</div>
            </div>;
          })}
          <div className="gate-card" style={{borderColor: "rgba(211,163,79,.2)"}}>
            <div className="gate-card-head"><span className="gate-card-name">Manual Approval</span><span className="gate-score">{approvalCard?.metric.value ?? 'N/A'}</span></div>
            <div className="gate-policy">Pending · {approvalCard?.metric.value ?? 'N/A'}</div>
            <div className="gate-last">Decision · {decisionCard?.metric.value ?? 'N/A'}</div>
            <div style={{display: "flex", gap: "6px", marginTop: "6px"}}>
              <button data-api-live-action="true" className="primary" style={{fontSize: "0.625rem"}} onClick={() => setReleaseGovernanceOpen(true)} title="Open persisted approval requests"><Check size={13}/><span className="btn-label">Approval Queue</span></button>
              <button data-api-live-action="true" className="ghost" style={{fontSize:"0.625rem"}} onClick={()=>setGateWaiversOpen(true)}>Gate waivers</button>
              <button className="ghost" style={{fontSize: "0.625rem"}} disabled><ArrowUpRight size={13}/><span className="btn-label">Escalation unavailable</span></button>
            </div>
          </div>
        </div>
      </article>
    </section>
    <ProjectCardSections
      cardSet={cardSet}
      onAction={handleCardAction}
      liveActions={['release-governance--open']}
      omitTitles={userRole === 'Release Manager' ? [
        'Environment Topology',
        'Promotion Gate Status',
        'Active Releases',
        'SLO Burn & Budget',
        'Drift Detection',
        'Pipeline Templates',
        'Feature Flag Lifecycle',
        'SBOM Management',
        'Artifact Cryptography',
        'Incident Command',
      ] : []}
    />
    <div className="section-lbl"><span>Environments &amp; pipeline</span></div>
    <section className="dashboard-grid">
      <article className="card span-12">
        <div className="card-head">
          <div><div className="card-title">Environment Topology &amp; Promotion Paths</div><div className="card-sub">Selected project · {topologyCard?.metric.value ?? 'N/A'} {topologyCard?.metric.label ?? 'environments'} · promotion paths N/A</div></div>
          <button className="ghost" style={{fontSize: "0.625rem"}} disabled title="Promotion-path records are not available from the connected sources"><Lock size={13}/><span className="btn-label">Promotion Paths · N/A</span></button>
        </div>
        <div className="env-flow">
          {observedEnvironments.length > 0 ? observedEnvironments.map((environment) => (
            <div className="env-card" key={`${environment.sourceLabel}:${environment.name}`}>
              <div style={{display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px"}}>
                <div className="env-name">{environment.name}</div>
                <span className="soft-pill">Observed</span>
              </div>
              <div className="env-ver">{environment.sourceLabel}</div>
              <div className="env-deployed">{environment.value}</div>
              <div className="env-stats">
                <div className="env-stat"><div className="env-stat-val">N/A</div>SLO</div>
                <div className="env-stat"><div className="env-stat-val">N/A</div>Drift</div>
                <div className="env-stat"><div className="env-stat-val">N/A</div>Promotion path</div>
              </div>
              <button className="low-btn wide-btn" style={{marginTop: "10px"}} disabled title="No explicit promotion-path data is connected"><Lock size={13}/><span className="btn-label">Promotion path · N/A</span></button>
            </div>
          )) : (
            <div className="env-card">
              <div className="env-name">No observed environment destinations</div>
              <div className="env-ver">{topologyCard?.description ?? 'N/A · connect Argo CD and select applications with explicit cluster and namespace destinations.'}</div>
              <div className="env-deployed">Sync · N/A &nbsp; Health · N/A</div>
              <div className="env-stats">
                <div className="env-stat"><div className="env-stat-val">N/A</div>SLO</div>
                <div className="env-stat"><div className="env-stat-val">N/A</div>Drift</div>
                <div className="env-stat"><div className="env-stat-val">N/A</div>Promotion path</div>
              </div>
              <button className="low-btn wide-btn" style={{marginTop: "10px"}} disabled><Lock size={13}/><span className="btn-label">Promotion path · N/A</span></button>
            </div>
          )}
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head">
          <div><div className="card-title">Pipeline Definitions</div><div className="card-sub">{pipelineCard?.metric.value ?? 'N/A'} definitions from connected CI sources{pipelineEvidenceValid && pipelineDefinitions.truncated ? ` · showing ${pipelineDefinitions.items.length} of ${pipelineDefinitions.total}` : ''}</div></div>
          <button className="ghost" style={{fontSize: "0.625rem"}} disabled title="Historical definition versions are not retained"><Clock size={13}/><span className="btn-label">Version History · N/A</span></button>
        </div>
        <div style={{marginTop: "8px"}}>
          {pipelineEvidenceValid && pipelineDefinitions.items.length > 0 ? pipelineDefinitions.items.map((definition) => {
            const href = trustedWorkflowUrl(definition);
            return <div className="template-row" key={definition.source_record_id}>
              <div><div className="template-name">{definition.name}</div><div style={{fontSize: "0.625rem", color: "var(--muted-2)"}}>{definition.resource} · {definition.metadata}</div></div>
              {href ? <a data-api-live-action="true" className="use-btn" href={href} target="_blank" rel="noopener noreferrer">Open workflow</a> : <span className="tiny">Read-only</span>}
            </div>;
          }) : (
            <div className="template-row">
              <div><div className="template-name">No synchronized definition details</div><div style={{fontSize: "0.625rem", color: "var(--muted-2)"}}>{pipelineEvidenceValid && pipelineDefinitions.total === 0 ? 'The completed provider inventory returned no definitions.' : pipelineCard?.metric.value !== 'N/A' && pipelineCard ? 'Definition details are unavailable; refresh the selected inventory.' : pipelineInventoryResult?.value ?? pipelineCard?.description ?? 'Select a project with a complete connected CI inventory.'}</div></div>
              <button className="use-btn" disabled>N/A</button>
            </div>
          )}
        </div>
        <div className="card-head" style={{marginTop: "12px", marginBottom: "6px"}}>
          <div className="card-sub">Definition metadata preview · {pipelineSample?.label ?? 'N/A'}</div>
          <span style={{fontSize: "0.625rem", padding: "3px 8px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>Compliance · N/A</span>
        </div>
        <div className="pipeline-code">
          <span className="code-comment"># Provider metadata only · workflow content is not retained</span><br />
          <span className="code-key">Definition</span>: <span className="code-val">{pipelineSample?.label ?? 'N/A'}</span><br />
          <span className="code-key">Version / state / path</span>: <span className="code-val">{pipelineSample?.value ?? 'N/A'}</span>
        </div>
        <div className="dual-row">
          <button className="low-btn" disabled title="Definition history is not retained"><GitCompare size={13}/><span className="btn-label">Diff · N/A</span></button>
          <button className="wide-btn" disabled><RotateCcw size={13}/><span className="btn-label">Rollback unavailable</span></button>
        </div>
      </article>
      <article className="card span-4" data-card-id="release-provider-timeline">
        <div className="card-head">
          <div><div className="card-title">Release Timeline</div><div className="card-sub">{releaseCard?.metric.value ?? 'N/A'} synchronized releases{releaseDetails.length > 3 ? ` · showing 3 of ${releaseCard?.metric.value ?? releaseDetails.length}` : ''}</div></div>
          <button className="ghost" style={{fontSize: "0.625rem"}} disabled title="Release scheduling is not connected"><Plus size={13}/><span className="btn-label">Schedule · N/A</span></button>
        </div>
        <div style={{marginTop: "8px"}}>
          {releaseDetails.length > 0 ? releaseDetails.slice(0, 3).map((release) => (
            <div className="release-row" key={release.label}>
              <span className="release-ver" title={release.label}>{release.label}</span>
              <div className="release-info">
                <div className="release-name">Provider release</div>
                <div className="release-meta">{release.value}</div>
              </div>
              <span className="blast-badge" title="Blast-radius data is not connected">N/A</span>
            </div>
          )) : (
            <div className="release-row">
              <span className="release-ver">{releaseCard?.metric.value === '0' ? '0' : 'N/A'}</span>
              <div className="release-info">
                <div className="release-name">{releaseCard?.metric.value === '0' ? 'No release records returned' : 'Release details unavailable'}</div>
                <div className="release-meta">{releaseInventoryCount === '0' ? 'The completed provider inventory returned no releases.' : releaseCard?.description ?? 'Select a project with a completed GitHub, Jira, or Azure DevOps release inventory.'}</div>
              </div>
              <span className="blast-badge" title="Blast-radius data is not connected">N/A</span>
            </div>
          )}
        </div>
        {releaseInventoryValid && releaseInventory.items.length > 0 && <details data-api-live-action="true" style={{marginTop:'10px'}}>
          <summary>Review synchronized releases{releaseInventory.truncated ? ` · showing ${releaseInventory.items.length} of ${releaseInventory.total}` : ''}</summary>
          {releaseInventory.items.map(item => {
            const url = trustedReleaseUrl(item);
            return <div className="release-row" key={item.source_record_id}>
              <div className="release-info"><div className="release-name">{url ? <a href={url} target="_blank" rel="noopener noreferrer">{item.name}</a> : item.name}</div>
                <div className="release-meta">{item.provider} · {item.resource || 'selected source'} · {item.status}</div></div>
            </div>;
          })}
          <p className="tiny">These are provider release records; they do not establish deployment or approval.</p>
        </details>}
        <div className="tiny" style={{marginTop:'10px'}}><strong>Provider release plans · {scheduleCard?.metric.value ?? 'N/A'}</strong><br />{scheduleCard?.description ?? 'Release plan evidence is unavailable.'}</div>
        {(scheduleCard?.details ?? []).map((detail,index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>)}
        <div className="dual-row">
          <button data-api-live-action="true" className="wide-btn" onClick={() => setRollbackPlanOpen(true)} title={rollbackPlanCard?.description ?? 'Open project rollback plans and independently verified exercise records'}><RotateCcw size={13}/><span className="btn-label">Rollback plan · {rollbackPlanCard?.metric.value ?? 'N/A'}</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head">
          <div><div className="card-title">Feature Flag Lifecycle</div><div className="card-sub">{liveCard('Feature Flag Lifecycle')?.metric.value ?? 'N/A'} synchronized feature flags</div></div>
          <button className="ghost" style={{fontSize: "0.625rem"}}><Plus size={13}/><span className="btn-label">New Flag</span></button>
        </div>
        <div style={{marginTop: "8px"}}>
          <div className="flag-row">
            <span className="flag-header">Flag</span>
            <span className="flag-header">Status</span>
            <span className="flag-header">Req</span>
            <span className="flag-header">Stale</span>
            <span className="flag-header">Guardrail</span>
            <span></span>
          </div>
          <div className="flag-row">
            <span className="flag-name">Feature flag · N/A</span>
            <span>N/A</span>
            <span style={{fontSize: "0.625rem"}}>Requirement · N/A</span>
            <span style={{fontSize: "0.625rem"}}>Stale · N/A</span>
            <span style={{fontSize: "0.625rem", color: "var(--muted-2)"}}>Guardrail · N/A</span>
            <button className="flag-disable" disabled>Unavailable</button>
          </div>
          <div className="flag-row">
            <span className="flag-name">Feature flag · N/A</span>
            <span>N/A</span>
            <span style={{fontSize: "0.625rem", color: "var(--muted-2)"}}>Requirement · N/A</span>
            <span style={{fontSize: "0.625rem"}}>Stale · N/A</span>
            <span style={{fontSize: "0.625rem", color: "var(--muted-2)"}}>Cleanup policy · N/A</span>
            <button className="flag-cleanup" disabled>Unavailable</button>
          </div>
        </div>
        <div className="tiny" style={{marginTop: "10px", color: "#8291be", lineHeight: "1.6"}}>{liveCard('Feature Flag Lifecycle')?.description ?? 'N/A · feature-flag lifecycle data is not connected.'}</div>
      </article>
    </section>
    <div className="section-lbl"><span>Observability &amp; supply chain</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">SLO Burn &amp; Synthetic</div><div className="card-sub">{sloCard?.metric.value ?? 'N/A'} {sloCard?.metric.label ?? 'mapped SLO / probe series'}</div></div><span className="mini-icon"><Activity size={13}/></span></div>
        <div style={{display: "flex", alignItems: "baseline", gap: "8px", marginTop: "10px"}}>
          <div className="slo-big">{sloCard?.metric.value ?? 'N/A'}</div>
          <div className="tiny">{sloCard?.metric.label ?? 'mapped SLO / probe series'}</div>
        </div>
        <div className="line-item" style={{marginTop: "10px"}}><span title={sloBurnSample?.label}>{sloBurnSample?.label.replace('SLO burn-rate sample · ', '') ?? 'Burn rate'}</span><span>{sloBurnSample?.value ?? 'N/A'}</span></div>
        <div className="line-item"><span title={sloBudgetSample?.label}>{sloBudgetSample?.label.replace('Error-budget sample · ', '') ?? 'Error budget'}</span><span>{sloBudgetSample?.value ?? 'N/A'}</span></div>
        <div className="line-item"><span title={syntheticProbeSample?.label}>{syntheticProbeSample?.label.replace('Synthetic probe sample · ', '') ?? 'Synthetic probe'}</span><span>{syntheticProbeSample?.value ?? 'N/A'}</span></div>
        <div className="line-item"><span>Latest sample</span><span>{sloLatestSample?.value ?? 'N/A'}</span></div>
        <button className="wide-btn" style={{marginTop: "auto"}} disabled title="Metrics are read-only; probe controls are not connected"><Eye size={13}/><span className="btn-label">Prometheus samples · read-only</span></button>
      </article>
      <article className="card span-4">
        <div className="card-head">
          <div><div className="card-title">Drift Detection</div><div className="card-sub">Infrastructure baseline comparison</div></div>
          <span style={{fontSize: "0.625rem", padding: "3px 9px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>N/A</span>
        </div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.4rem"}}>{liveCard('Drift Detection')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Drift Detection')?.metric.label ?? 'drift findings'}</div></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Tolerance policy</span><span>N/A</span></div>
        <div className="line-item"><span>Auto-reconcile IaC</span><span>N/A</span></div>
        <div className="dual-row">
          <button className="low-btn"><GitCompare size={13}/><span className="btn-label">View Diff</span></button>
          <button className="wide-btn"><RefreshCw size={13}/><span className="btn-label">Reconcile Now</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Incident Command</div><div className="card-sub">Mapped incidents and directly linked reviews</div></div><span className="gate-pill" style={{fontSize: "0.625rem"}}>{incidentCard?.metric.value ?? 'N/A'}</span></div>
        <p className="tiny">{incidentCard?.description ?? 'Select a project or workspace with current incident mappings.'}</p>
        {(incidentCard?.details ?? []).slice(0,3).map(detail => <div className="line-item" key={detail.label}><span>{detail.label}</span><span>{detail.value}</span></div>)}
        {incidents && incidentItemsValid ? <>
          {incidents.items.length === 0 && <p className="tiny">No active incidents in the mapped current inventories.</p>}
          {incidents.items.map(item => {
            const url = trustedWorkItemUrl({key:item.id,provider:item.provider,url:item.url});
            return <div className="line-item" key={item.source_record_id} style={{display:'block',marginTop:'8px'}}>
              <div>{url ? <a data-api-live-action="true" href={url} target="_blank" rel="noopener noreferrer">{item.id} · {item.title}</a> : <span>{item.id} · {item.title} · provider link unavailable</span>} · {item.state}</div>
              <div className="tiny">Directly linked reviews: {item.reviews.length ? item.reviews.map((review,index) => {
                const reviewUrl = trustedWorkItemUrl({key:review.id,provider:review.provider,url:review.url});
                return <React.Fragment key={review.source_record_id}>{index > 0 && ', '}{reviewUrl ? <a data-api-live-action="true" href={reviewUrl} target="_blank" rel="noopener noreferrer">{review.id} · {review.title}</a> : <span>{review.id} · {review.title} · provider link unavailable</span>}</React.Fragment>;
              }) : incidents.review_coverage_known ? 'None in the selected inventory' : 'N/A · some linked targets are outside the selected inventory'}{item.reviews_truncated && ' · additional reviews not shown'}</div>
            </div>;
          })}
          {incidents.truncated && <p className="tiny">Showing {incidents.items.length} of {incidents.total} active incidents.</p>}
        </> : incidentCard?.metric.value !== 'N/A' && incidentCard && <p className="tiny">Incident details are unavailable; refresh the selected inventory.</p>}
        <p className="tiny">Links show provider work items only; requirement, test, deployment and drift relationships are not inferred.</p>
      </article>
      <article className="card span-4">
        <div className="card-head">
          <div><div className="card-title">SBOM Management</div><div className="card-sub">Software bill of materials · connected source data</div></div>
          <span style={{fontSize: "0.625rem", padding: "3px 9px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.18)", fontWeight: "600"}}>{liveCard('SBOM Management')?.metric.value ?? 'N/A'}</span>
        </div>
        <div className="big-num" style={{fontSize: "1.75rem", marginTop: "10px"}}>{liveCard('SBOM Management')?.metric.value ?? 'N/A'}</div>
        <div className="tiny">{liveCard('SBOM Management')?.metric.label ?? 'SBOM components'}</div>
        <p className="card-sub">{liveCard('SBOM Management')?.description ?? 'Sync a selected GitHub repository to collect its SPDX dependency inventory.'}</p>
        {liveCard('SBOM Management')?.details?.map(item => (
          <div className="line-item" key={item.label} style={{display: 'grid', gridTemplateColumns: 'minmax(0, .8fr) minmax(0, 1.2fr)', gap: '8px', alignItems: 'start'}}><span>{item.label}</span><span style={{overflowWrap: 'anywhere'}}>{item.value}</span></div>
        ))}
      </article>
      <article className="card span-4">
        <div className="card-head">
          <div><div className="card-title">Artifact Cryptography</div><div className="card-sub">Verified GitHub release attestations</div></div>
          <span style={{fontSize: "0.625rem", padding: "3px 9px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>{liveCard('Artifact Cryptography')?.metric.value ?? 'N/A'}</span>
        </div>
        <p className="card-sub">{liveCard('Artifact Cryptography')?.description ?? 'Sync a selected GitHub repository to verify its release attestations.'}</p>
        {liveCard('Artifact Cryptography')?.details?.map(item => (
          <div className="line-item" key={item.label}><span>{item.label}</span><span>{item.value}</span></div>
        ))}
      </article>
      <article className="card span-12">
        <div className="card-head">
          <div><div className="card-title">Compliance Package · Traceability Chain</div><div className="card-sub">A complete compliance package and end-to-end evidence chain are unavailable. Saved requirement-to-criterion links can be reviewed separately.</div></div>
          <span style={{fontSize:"0.625rem",padding:"3px 9px",borderRadius:"99px",background:"rgba(130,145,190,.1)",color:"var(--muted-2)",border:"1px solid rgba(130,145,190,.2)",fontWeight:"600"}}>Package · N/A</span>
        </div>
        <div className="tiny" style={{marginTop:'8px'}}>Saved structural coverage · {traceCard?.metric.value ?? 'N/A'} {traceCard?.metric.label ?? 'requirements linked'}. This does not prove approval, test execution, deployment or compliance.</div>
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(180px,1fr))',gap:'8px',marginTop:'12px'}}>
          {['Requirements', 'Requirements with criterion links', 'Requirement-to-criterion links'].map(label => <div className="line-item" key={label}><span>{label}</span><span>{traceCard?.details?.find(detail => detail.label === label)?.value ?? 'N/A'}</span></div>)}
        </div>
        <div className="tiny" style={{marginTop:'8px'}}>{traceCard?.metric.value === 'N/A' ? traceCard.description : traceCard?.status_line ?? 'Select a project or workspace to review saved links.'}</div>
        <div className="dual-row" style={{marginTop:'8px'}}>
          <button className="low-btn" data-api-live-action="true" disabled={!currentWorkspaceId} onClick={() => setTraceabilityScope(workflowScope)}><Eye size={13}/><span className="btn-label">Review saved requirement links</span></button>
          <button className="wide-btn" data-api-live-action="true" disabled={!currentWorkspaceId} onClick={() => setTraceabilityScope(workflowScope)}><Download size={13}/><span className="btn-label">Export requirement summary</span></button>
        </div>
      </article>
      <article className="card span-12">
        <div className="card-head">
          <div><div className="card-title">Workflow Execution Telemetry</div><div className="card-sub">{workflowCard?.metric.value ?? 'N/A'} {workflowCard?.metric.label ?? 'pipeline runs from connected sources'}</div></div>
          <div style={{display: "flex", gap: "8px", alignItems: "center"}}>
            <span className="tiny">Observed failure rate · {workflowFailureRate}</span>
            <span className="tiny">Cost · N/A</span>
            <button className="ghost" data-api-live-action="true" style={{fontSize: "0.625rem"}} onClick={() => setWorkflowEvidenceScope(workflowScope)} disabled={!currentProjectId && !currentWorkspaceId}><Eye size={13}/><span className="btn-label">Review observed runs</span></button>
            <button className="ghost" style={{fontSize: "0.625rem"}} disabled title="Pipeline template cloning is not connected"><Copy size={13}/><span className="btn-label">Clone · N/A</span></button>
          </div>
        </div>
        {workflowDetails.length > 0 ? (
          <div style={{display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))", gap: "8px", marginTop: "8px"}}>
            {workflowDetails.map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`} title={`${detail.label}: ${detail.value}`}><span>{detail.label}</span><span style={{textAlign: "right", maxWidth: "60%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap"}}>{detail.value}</span></div>)}
          </div>
        ) : (
          <div className="tiny" style={{marginTop: "8px"}}>{workflowCard?.description ?? 'N/A · no synchronized pipeline-run details are available.'}</div>
        )}
        <div className="tiny" style={{marginTop: "8px"}}>Failure rate covers explicitly passing and failed runs in the selected imported observations. Other outcomes are excluded; provider windows can be bounded and other sources may be unavailable.</div>
        <div style={{marginTop: "10px"}}>
          <button className="ghost" style={{fontSize: "0.625rem"}} disabled><RotateCcw size={13}/><span className="btn-label">Replay unavailable</span></button>
        </div>
      </article>
    </section>
    {releaseReviewOpen && <ReleaseReviewModal onClose={() => setReleaseReviewOpen(false)} />}
    {policyExceptionsOpen && <PolicyExceptionsModal onClose={() => setPolicyExceptionsOpen(false)} />}
    {gateWaiversOpen && <GateOverridesModal onClose={()=>setGateWaiversOpen(false)}/>}
    {handoffReviewsOpen && <HandoffSignalsModal onClose={() => setHandoffReviewsOpen(false)}/>}
    {releaseGovernanceOpen && (
      <ReleaseGovernanceModal
        projectId={currentProjectId}
        onClose={() => setReleaseGovernanceOpen(false)}
        onChanged={() => cardSeeds?.refresh()}
      />
    )}
    {rollbackPlanOpen && (
      <RollbackPlanModal
        projectId={currentProjectId}
        onClose={() => setRollbackPlanOpen(false)}
        onChanged={() => cardSeeds?.refresh()}
      />
    )}
    {workflowEvidenceScope === workflowScope && <div data-api-live-action="true"><ReleasePipelineModal title="Workflow execution evidence" card={workflowCard} scopeName={currentProject || 'Selected workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'} error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeWorkflowEvidence} /></div>}
    {traceabilityScope === workflowScope && <FreshnessCoverageModal notice="These saved requirement-to-criterion links do not constitute a compliance package or establish links to tests, deployments, incidents or approvals." onClose={() => setTraceabilityScope(null)} />}
  </PreviewOnlySurface>
);
};
