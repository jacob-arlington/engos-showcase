import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, AlertTriangle, BarChart2, Calendar, CheckCircle, Eye, FileCode, FileText, GitCompare, Layers, LayoutDashboard, Lock, Map, Network, Package, PenTool, Play, Plus, RefreshCw, Scroll, Share2, SlidersHorizontal, TrendingUp, Zap } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAppStore } from '../store';
import type { ProjectCardSet } from '../types';
import { getInsightsCards } from '../data/insightsCards';
import { ProjectCardSections } from '../components/ui/ProjectCardSections';
import { PreviewOnlySurface } from '../components/ui/PreviewOnlySurface';
import { useCardSeeds } from '../components/ui/ApiSeedSurface';
import { FlowAnalysisModal } from '../components/modals/FlowAnalysisModal';
import { SprintEvidenceModal } from '../components/modals/SprintEvidenceModal';
import { ScheduleEvidenceModal } from '../components/modals/ScheduleEvidenceModal';
import { CollaborationReportModal } from '../components/modals/CollaborationReportModal';
import { TestRunHistoryModal } from '../components/modals/TestRunHistoryModal';
import { DependencyMapModal } from '../components/modals/DependencyMapModal';
import { CycleTimeEvidenceModal } from '../components/modals/CycleTimeEvidenceModal';
import { BAConflictModal } from '../components/modals/BAConflictModal';
import { ComplianceEvidenceModal } from '../components/modals/ComplianceEvidenceModal';
import { StaleTestEvidenceModal } from '../components/modals/StaleTestEvidenceModal';
import { AIModelEvidenceModal } from '../components/modals/AIModelEvidenceModal';
import { ProductRoadmapModal } from '../components/modals/ProductRoadmapModal';
import { EvidenceReportsModal, type EvidenceReportMode } from '../components/modals/EvidenceReportsModal';
import './views.css';
import './components.css';
import './executive-actions.css';

type ExecutiveActionStatus = 'open' | 'in_progress' | 'blocked' | 'done';

interface ExecutiveAction {
  id: string;
  source_type: 'conflict' | 'acceptance_criterion';
  project_id: string;
  project_name: string;
  title: string;
  summary: string;
  priority: string;
  source_fingerprint: string;
  workflow: {
    status: ExecutiveActionStatus;
    assigned_user_id: string | null;
    assigned_name: string;
    is_current: boolean;
    stale: boolean;
    updated_at: string | null;
  };
  can_update_status: boolean;
}

interface ExecutiveActionQueue {
  can_assign: boolean;
  viewer_user_id: string;
  assignees: Array<{ id: string; display_name: string; role: string }>;
  assignees_truncated: boolean;
  truncated: boolean;
  actions: ExecutiveAction[];
}

interface ExecutiveActionTarget {
  assigned_user_id: string;
  status: ExecutiveActionStatus;
}

const QUALITY_SCORE_CARD:ProjectCardSet={projectName:'Selected project',sections:[{id:'quality-score',cards:[{
  id:'configured-quality-score',title:'Quality Score',subtitle:'Configured CI evidence score',icon:'BarChart2',
  metric:{value:'N/A',label:'configured quality score'},actions:[{label:'Quality score evidence',icon:'BarChart2'}],
},{id:'recorded-risk-reduction',title:'Risk Reduction',subtitle:'Recorded mitigation outcomes',icon:'Shield',
  metric:{value:'N/A',label:'recorded lower risk reviews'},actions:[{label:'Mitigation outcomes',icon:'Shield'}],
},{id:'strategic-risk-assessment',title:'Strategic Risk Assessment',subtitle:'Recorded business risks',icon:'AlertTriangle',
  metric:{value:'N/A',label:'recorded strategic risk assessment'},actions:[{label:'Strategic risk register',icon:'FileText'}],
},{id:'ai-recommendations',title:'AI Recommendations',subtitle:'RI conflict suggestions',icon:'Lightbulb',
  metric:{value:'N/A',label:'current active suggestions'},actions:[{label:'Review suggestions',icon:'List'}],
}]}]};

export const InsightsView: React.FC = () => {
  const { currentProject, currentProjectId, currentWorkspaceId, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated } = useAppStore();
  const isAdmin = userRole === 'Admin' || userRole === 'Super Admin';
  const cardSeeds = useCardSeeds();
  const [roadmapOpen, setRoadmapOpen] = useState(false);
  const [reportOpen,setReportOpen]=useState<{mode:EvidenceReportMode;id?:string}|null>(null);
  const closeReports=useCallback(()=>setReportOpen(null),[]);
  const consumedReportLink=useRef('');
  const collaborationScope = JSON.stringify([currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated]);
  useEffect(()=>{
    const query=new URLSearchParams(window.location.hash.split('?')[1]||'');
    const id=query.get('report'),key=JSON.stringify([id,currentProjectId,currentWorkspaceId]);
    const projectPart=window.location.hash.split('?')[0].replace(/^#\/?insights\/?/,'');
    const projectSlug=currentProject?.toLowerCase().replace(/\s+/g,'-');
    const resolved=currentProjectId?(projectPart===encodeURIComponent(currentProjectId)||projectPart===encodeURIComponent(projectSlug||'')):!projectPart&&query.get('workspace')===currentWorkspaceId;
    if(currentWorkspaceId&&resolved
      &&id&&/^[0-9a-f-]{36}$/i.test(id)&&consumedReportLink.current!==key){
      consumedReportLink.current=key;setReportOpen({mode:'reports',id});
    }
  },[currentProjectId,currentProject,currentWorkspaceId]);
  const [collaborationReport, setCollaborationReport] = useState<{ scope: string; title: 'Team Collaboration' | 'Collaboration Rate' } | null>(null);
  const closeCollaborationReport = useCallback(() => setCollaborationReport(null), []);
  useEffect(() => setCollaborationReport(null), [collaborationScope]);
  const [testHistoryScope, setTestHistoryScope] = useState<string | null>(null);
  const closeTestHistory = useCallback(() => setTestHistoryScope(null), []);
  useEffect(() => setTestHistoryScope(null), [collaborationScope]);
  const [dependencyReport, setDependencyReport] = useState<{ scope: string; mode: 'map' | 'impact' } | null>(null);
  const closeDependencyReport = useCallback(() => setDependencyReport(null), []);
  useEffect(() => setDependencyReport(null), [collaborationScope]);
  const [conflictReviewScope, setConflictReviewScope] = useState<string | null>(null);
  useEffect(() => setConflictReviewScope(null), [collaborationScope]);
  const [complianceReviewScope, setComplianceReviewScope] = useState<string | null>(null);
  useEffect(() => setComplianceReviewScope(null), [collaborationScope]);
  const [staleReviewScope, setStaleReviewScope] = useState<string | null>(null);
  const closeStaleReview = useCallback(() => setStaleReviewScope(null), []);
  useEffect(() => setStaleReviewScope(null), [collaborationScope]);
  const flowScope = collaborationScope;
  const [flowAnalysisScope, setFlowAnalysisScope] = useState<string | null>(null);
  const [analysisMode, setAnalysisMode] = useState<'flow' | 'bottleneck' | 'velocity' | 'sprint' | 'current' | 'timeline'>('flow');
  const closeFlowAnalysis = useCallback(() => setFlowAnalysisScope(null), []);
  useEffect(() => setFlowAnalysisScope(null), [flowScope]);
  const liveCard = (title: string) => cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle[title] : undefined;
  const driftCandidate = cardSeeds?.status === 'ready' ? cardSeeds.cards['insights-drift-report'] : undefined;
  const driftCard = driftCandidate && (currentProjectId ? driftCandidate.provenance?.project_id === currentProjectId : currentWorkspaceId && driftCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || driftCandidate.provenance?.workspace_id === currentWorkspaceId) ? driftCandidate : undefined;
  const activityCandidate = liveCard('Value Realization');
  const activityCard = activityCandidate && (currentProjectId ? activityCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && activityCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || activityCandidate.provenance?.workspace_id === currentWorkspaceId) ? activityCandidate : undefined;
  const activityDetail = (label:string) => activityCard?.details?.find(detail=>detail.label===label)?.value ?? 'N/A';
  const staleCandidate = liveCard('Stale Tests');
  const staleCard = staleCandidate && (currentProjectId ? staleCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && staleCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || staleCandidate.provenance?.workspace_id === currentWorkspaceId) ? staleCandidate : undefined;
  const staleTotal = staleCard && /^\d+$/.test(staleCard.metric.value) ? Number(staleCard.metric.value) : null;
  const staleEvidence = staleCard?.stale_case_evidence;
  const staleValue = staleTotal !== null && Number.isSafeInteger(staleTotal) && staleEvidence
    && staleEvidence.total === staleTotal && Array.isArray(staleEvidence.items)
    && staleEvidence.truncated === (staleTotal > 50) && staleEvidence.items.length === Math.min(staleTotal, 50)
    ? staleCard!.metric.value : 'N/A';
  const [cycleScope, setCycleScope] = useState<string | null>(null);
  const closeCycle = useCallback(() => setCycleScope(null), []);
  useEffect(() => setCycleScope(null), [collaborationScope]);
  const cycleCandidate = liveCard('SDLC Cycle View');
  const cycleCard = cycleCandidate && (currentProjectId ? cycleCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && cycleCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || cycleCandidate.provenance?.workspace_id === currentWorkspaceId) ? cycleCandidate : undefined;
  const cyclePhase = (phase: string) => cycleCard?.details?.find(detail => detail.label === phase)?.value ?? 'N/A';
  const scopedModelCard = (title: string) => {
    const card = liveCard(title);
    return card && (currentProjectId ? card.provenance?.project_id === currentProjectId
      : currentWorkspaceId && card.provenance?.project_id == null)
      && (!currentWorkspaceId || card.provenance?.workspace_id === currentWorkspaceId) ? card : undefined;
  };
  const routeCard = scopedModelCard('AI Model Route');
  const usageCard = scopedModelCard('Usage & Billing');
  const modelDetail = (card: typeof routeCard, label: string) => card?.details?.find(detail => detail.label === label)?.value ?? 'N/A';
  const [modelEvidence, setModelEvidence] = useState<{scope: string; tab: 'route' | 'usage'} | null>(null);
  const closeModelEvidence = useCallback(() => setModelEvidence(null), []);
  useEffect(() => setModelEvidence(null), [collaborationScope]);
  const sprintMode = analysisMode === 'velocity' || analysisMode === 'sprint' || analysisMode === 'current';
  const flowCard = liveCard(analysisMode === 'timeline' ? 'Delivery Timeline' : analysisMode === 'current' ? 'Sprint / Release Orchestration' : sprintMode ? 'Team Velocity' : analysisMode === 'bottleneck' ? 'Bottleneck Analysis' : 'Flow Efficiency');
  const scopedFlowCard = flowCard && (currentProjectId
    ? flowCard?.provenance?.project_id === currentProjectId
    : currentWorkspaceId && flowCard?.provenance?.workspace_id === currentWorkspaceId) ? flowCard : undefined;
  const hasMeasuredValue = (title: string) => {
    const value = liveCard(title)?.metric.value;
    return value !== undefined && value !== 'N/A';
  };
  const liveDetail = (title: string, index: number, fallbackLabel: string) => {
    const detail = liveCard(title)?.details?.[index];
    return { label: detail?.label ?? fallbackLabel, value: detail?.value ?? 'N/A' };
  };
  const executiveActions = liveCard('Executive Actions');
  const executiveActionDetails = executiveActions?.details ?? [];
  const executiveActionDescription = executiveActions?.description ?? 'N/A · RI action evidence is unavailable.';
  const [cardSet, setCardSet] = useState<ProjectCardSet | null>(null);
  const [executiveActionQueue, setExecutiveActionQueue] = useState<ExecutiveActionQueue | null>(null);
  const [executiveActionLoading, setExecutiveActionLoading] = useState(false);
  const [executiveActionError, setExecutiveActionError] = useState('');
  const [executiveActionRevision, setExecutiveActionRevision] = useState(0);
  const [executiveActionTargets, setExecutiveActionTargets] = useState<Record<string, ExecutiveActionTarget>>({});
  const [executiveActionBusyId, setExecutiveActionBusyId] = useState<string | null>(null);
  const [showAllExecutiveActions, setShowAllExecutiveActions] = useState(false);
  const executiveActionScopePath = currentProjectId
    ? `/projects/${encodeURIComponent(currentProjectId)}/executive-actions`
    : currentWorkspaceId
      ? `/workspaces/${encodeURIComponent(currentWorkspaceId)}/executive-actions`
      : '';

  useEffect(() => {
    const project = currentProject || 'All Projects';
    getInsightsCards(project, userRole).then(setCardSet);
  }, [currentProject, userRole]);

  useEffect(() => {
    if (!executiveActionScopePath) {
      setExecutiveActionQueue(null);
      setExecutiveActionLoading(false);
      setExecutiveActionError('');
      return;
    }
    const controller = new AbortController();
    setExecutiveActionLoading(true);
    setExecutiveActionError('');
    void apiRequest<ExecutiveActionQueue>(executiveActionScopePath, { signal: controller.signal })
      .then(response => {
        if (!controller.signal.aborted) setExecutiveActionQueue(response);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setExecutiveActionQueue(null);
          setExecutiveActionError(reason instanceof Error ? reason.message : 'Could not load Executive Actions.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setExecutiveActionLoading(false);
      });
    return () => controller.abort();
  }, [executiveActionScopePath, executiveActionRevision]);

  const saveExecutiveAction = async (action: ExecutiveAction) => {
    const target = executiveActionTargets[action.id] ?? {
      assigned_user_id: action.workflow.assigned_user_id ?? '',
      status: action.workflow.status,
    };
    setExecutiveActionBusyId(action.id);
    setExecutiveActionError('');
    try {
      await apiRequest<{ action: ExecutiveAction }>(
        `/projects/${encodeURIComponent(action.project_id)}/executive-actions/${encodeURIComponent(action.id)}/workflow`,
        {
          method: 'POST',
          body: JSON.stringify({
            source_fingerprint: action.source_fingerprint,
            assigned_user_id: target.assigned_user_id || null,
            status: target.status,
          }),
        },
      );
      setExecutiveActionTargets(current => {
        const next = { ...current };
        delete next[action.id];
        return next;
      });
      setExecutiveActionRevision(revision => revision + 1);
      cardSeeds?.refresh();
    } catch (reason) {
      setExecutiveActionError(reason instanceof Error ? reason.message : 'Could not update this Executive Action.');
      setExecutiveActionRevision(revision => revision + 1);
    } finally {
      setExecutiveActionBusyId(null);
    }
  };

  const actionItemsToShow = executiveActionQueue
    ? (showAllExecutiveActions ? executiveActionQueue.actions : executiveActionQueue.actions.slice(0, 3))
    : [];

  const handleCardAction = (action: string) => {
    if (action === 'slack-collaboration-report' || action === 'teams-participation-report') {
      setCollaborationReport({ scope: collaborationScope, title: action === 'slack-collaboration-report' ? 'Team Collaboration' : 'Collaboration Rate' });
      return;
    }
    if (action === 'timeline-analysis') {
      setAnalysisMode('timeline');
      setFlowAnalysisScope(flowScope);
      return;
    }
    if (action === 'velocity-chart' || action === 'sprint-report' || action === 'current-sprints') {
      setAnalysisMode(action === 'velocity-chart' ? 'velocity' : action === 'current-sprints' ? 'current' : 'sprint');
      setFlowAnalysisScope(flowScope);
      return;
    }
    if (action === 'flow-analysis' || action === 'bottleneck-report') {
      setAnalysisMode(action === 'bottleneck-report' ? 'bottleneck' : 'flow');
      setFlowAnalysisScope(flowScope);
      return;
    }
    console.log('Card action:', action);
  };

  return (
    <PreviewOnlySurface className="view">
    <div className="top-actions" style={{paddingBottom: "2px"}}>
      <button className="low-btn" data-api-live-action="true" onClick={() => setRoadmapOpen(true)}>Product roadmap</button>
      <span className="tag"><Layers size={13}/> {currentProject||currentWorkspace||'Select scope'}</span>
      <button className="low-btn" data-api-live-action="true" onClick={()=>setReportOpen({mode:'reports'})}><LayoutDashboard size={13}/> Evidence reports</button>
      <span className="tag" title="Card metrics come from the API; unsupported or unavailable data is shown as N/A">Live project metrics · N/A where unavailable</span>
    </div>
    <div className="section-lbl"><span>Action</span></div>
    <section className="dashboard-grid">
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Executive Actions</div><div className="card-sub">RI follow-ups from persisted conflicts and criteria</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>{executiveActions?.metric.value ?? 'N/A'}</span>
        </div>
        {executiveActionQueue ? <>
          {executiveActionQueue.actions.length === 0 && <div className="action-item">
            <div className="action-dot" style={{background: "var(--muted-2)"}}></div>
            <div className="action-text">
              <div className="action-name">No current RI follow-ups</div>
              <div className="action-meta">The selected project scope has no open conflicts or draft/pending acceptance criteria.</div>
            </div>
            <div className="action-cta">Current</div>
          </div>}
          {actionItemsToShow.map(action => {
            const target = executiveActionTargets[action.id];
            const selectedOwner = target?.assigned_user_id ?? action.workflow.assigned_user_id ?? '';
            const selectedStatus = target?.status ?? action.workflow.status;
            const canAssign = executiveActionQueue.can_assign;
            const canUpdateStatus = action.can_update_status;
            const changed = action.workflow.stale
              || selectedOwner !== (action.workflow.assigned_user_id ?? '')
              || selectedStatus !== action.workflow.status;
            return <div className="action-item" key={action.id}>
              <div className="action-dot" style={{background: action.workflow.status === 'done' ? "var(--green)" : "var(--blue)"}}></div>
              <div className="action-text">
                <div className="action-name">{action.title}{currentWorkspaceId && !currentProjectId ? ` · ${action.project_name}` : ''}</div>
                <div className="action-meta">{action.summary}</div>
                <div className="action-meta executive-action-state">
                  Priority: {action.priority} · Status: {action.workflow.status.replace('_', ' ')} · Owner: {action.workflow.assigned_name || 'Unassigned'}
                  {action.workflow.stale ? ' · Source changed; re-triage required' : ''}
                </div>
                {(canAssign || canUpdateStatus) && <div className="executive-action-controls" data-api-live-action="true">
                  {canAssign && <label>
                    Owner
                    <select
                      aria-label={`Owner for ${action.title}`}
                      value={selectedOwner}
                      disabled={executiveActionBusyId === action.id}
                      onChange={event => setExecutiveActionTargets(current => ({
                        ...current,
                        [action.id]: {
                          assigned_user_id: event.target.value,
                          status: current[action.id]?.status ?? action.workflow.status,
                        },
                      }))}
                    >
                      <option value="">Unassigned</option>
                      {executiveActionQueue.assignees.map(person => <option key={person.id} value={person.id}>{person.display_name} · {person.role}</option>)}
                    </select>
                  </label>}
                  {canUpdateStatus && <label>
                    Follow-up status
                    <select
                      aria-label={`Status for ${action.title}`}
                      value={selectedStatus}
                      disabled={executiveActionBusyId === action.id}
                      onChange={event => setExecutiveActionTargets(current => ({
                        ...current,
                        [action.id]: {
                          assigned_user_id: current[action.id]?.assigned_user_id ?? action.workflow.assigned_user_id ?? '',
                          status: event.target.value as ExecutiveActionStatus,
                        },
                      }))}
                    >
                      <option value="open">Open</option>
                      <option value="in_progress">In progress</option>
                      <option value="blocked">Blocked</option>
                      <option value="done">Done</option>
                    </select>
                  </label>}
                  <button
                    type="button"
                    className="low-btn"
                    disabled={executiveActionBusyId === action.id || !changed}
                    onClick={() => void saveExecutiveAction(action)}
                  >
                    {executiveActionBusyId === action.id ? 'Saving…' : action.workflow.stale ? 'Re-triage' : 'Save'}
                  </button>
                </div>}
              </div>
              <div className="action-cta">RI evidence</div>
            </div>;
          })}
          {executiveActionQueue.actions.length > 3 && <button
            type="button"
            className="low-btn executive-action-expand"
            data-api-live-action="true"
            onClick={() => setShowAllExecutiveActions(value => !value)}
          >
            {showAllExecutiveActions ? 'Show first 3' : `Show all ${executiveActionQueue.actions.length} actions`}
          </button>}
          {executiveActionQueue.truncated && <div className="tiny executive-action-note">The API returned a bounded action list; refine the selected project scope to review additional actions.</div>}
          {executiveActionQueue.assignees_truncated && <div className="tiny executive-action-note">The owner selector shows the first 100 active workspace members.</div>}
        </> : <>
          {Array.from({ length: 3 }, (_, index) => {
            const detail = executiveActionDetails[index];
            return (
              <div className="action-item" key={detail?.label ?? `executive-action-${index}`}>
                <div className="action-dot" style={{background: detail ? "var(--blue)" : "var(--muted-2)"}}></div>
                <div className="action-text">
                  <div className="action-name">{detail?.label ?? (executiveActionLoading ? 'Loading RI action evidence…' : 'N/A · no RI follow-up detail')}</div>
                  <div className="action-meta">{detail?.value ?? executiveActionDescription}</div>
                </div>
                <div className="action-cta">{detail ? 'Evidence' : 'N/A'}</div>
              </div>
            );
          })}
        </>}
        {executiveActionError && <div className="tiny executive-action-error" role="alert">Executive Actions unavailable: {executiveActionError}</div>}
      </article>
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Org-wide Drift Dashboard</div><div className="card-sub">Organization-wide source data · not connected</div></div>
          <span className="mini-icon accent-amber"><AlertTriangle size={13}/></span>
        </div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.7rem", color: "var(--muted-2)"}}>{liveCard('Org-wide Drift Dashboard')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Org-wide Drift Dashboard')?.metric.label ?? 'drift alerts'}</div></div>
        <div style={{display: "flex", gap: "8px", marginTop: "10px"}}>
          <span className="tag">{liveDetail('Org-wide Drift Dashboard', 0, 'Critical').label}: {liveDetail('Org-wide Drift Dashboard', 0, 'Critical').value}</span><span className="tag">{liveDetail('Org-wide Drift Dashboard', 1, 'Warning').label}: {liveDetail('Org-wide Drift Dashboard', 1, 'Warning').value}</span><span className="tag">{liveDetail('Org-wide Drift Dashboard', 2, 'Info').label}: {liveDetail('Org-wide Drift Dashboard', 2, 'Info').value}</span>
        </div>
        <div className="tiny" style={{marginTop: "10px", lineHeight: "1.6", color: "#aebbe0"}}>{liveCard('Org-wide Drift Dashboard')?.description ?? 'N/A · organization-wide drift data is not connected.'}</div>
        <div className="flow-row"><span className="flow-name">RI source drift · {currentProjectId ? 'selected project' : 'selected workspace'}</span><span>{staleValue} stale generated tests</span></div>
        <div className="tiny">{staleCard?.description ?? 'Generated-test freshness is unavailable for this scope.'} This does not measure organization-wide or implementation drift.</div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" disabled={!currentProjectId && !currentWorkspaceId} onClick={() => setStaleReviewScope(collaborationScope)}><GitCompare size={13}/><span className="btn-label">Review stale tests</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()} disabled={!cardSeeds}>Refresh evidence</button>
        </div>
      </article>
    </section>
    <ProjectCardSections cardSet={QUALITY_SCORE_CARD}/>
    <ProjectCardSections
      liveActions={['flow-analysis', 'bottleneck-report', 'velocity-chart', 'sprint-report', 'current-sprints', 'timeline-analysis', 'slack-collaboration-report', 'teams-participation-report']}
      cardSet={cardSet}
      onAction={handleCardAction}
      omitTitles={userRole === 'Eng Manager' ? [
        'Quality Score',
        'Risk Reduction',
        'Strategic Risk Assessment',
        'AI Recommendations',
        'Quality Trends',
        'Value Realization',
        'Workflow Automation',
        'Sprint / Release Orchestration',
        'Cross-Project Dependency Map',
      ] : userRole === 'Stakeholder' ? [
        'Quality Score',
        'Risk Reduction',
        'Strategic Risk Assessment',
        'AI Recommendations',
        'Executive Summary',
        'Compliance Package',
        'Quality Certificates',
        'Org-wide Drift Report',
        'Engineering ROI',
      ] : ['Quality Score','Risk Reduction','Strategic Risk Assessment','AI Recommendations']}
    />
    <div className="section-lbl"><span>Executive overview</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">SDLC Cycle View</div><div className="card-sub">Completed work-item cycle time</div></div><span className="mini-icon"><RefreshCw size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.6rem"}}>{liveCard('SDLC Cycle View')?.metric.value ?? 'N/A'}</div><div className="metric-fade" style={{marginLeft: "6px"}}>{liveCard('SDLC Cycle View')?.metric.label ?? 'cycle time'}</div></div>
        <div className="sdlc-bar">
          <div className="sdlc-seg req" style={{flex: "1"}}>Req · {cyclePhase('Requirements')}</div>
          <div className="sdlc-seg dev" style={{flex: "1"}}>Dev · {cyclePhase('Development')}</div>
          <div className="sdlc-seg qa" style={{flex: "1"}}>QA · {cyclePhase('QA')}</div>
          <div className="sdlc-seg rel" style={{flex: "1"}}>Rel · {cyclePhase('Release')}</div>
        </div>
        <div className="sdlc-labels"><span>Req</span><span>Dev</span><span>QA</span><span>Rel</span></div>
        <div className="push-box" style={{marginTop: "10px"}}>{liveCard('SDLC Cycle View')?.description ?? 'N/A · state-transition history is not connected.'}</div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setCycleScope(collaborationScope)}><Calendar size={13}/><span className="btn-label">Review cycle evidence</span></button>
          <button className="wide-btn"><Zap size={13}/><span className="btn-label">Auto-allocate</span></button>
        </div>
        <div className="status-line" style={{marginTop: "10px"}}>Trend: N/A</div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Quality Trends</div><div className="card-sub">Test pass rate from provider and JUnit evidence</div></div><span className="mini-icon accent-blue"><TrendingUp size={13}/></span></div>
        <div className="big-num" style={{fontSize: "2.125rem", marginTop: "8px"}}>{liveCard('Quality Trends')?.metric.value ?? 'N/A'}</div>
        <div className="tiny">{liveCard('Quality Trends')?.metric.label ?? 'quality trend'}</div>
          {(liveCard('Quality Trends')?.details ?? []).slice(0, 7).map(detail => (
          <div className="line-item" key={detail.label}><span>{detail.label}</span><span>{detail.value}</span></div>
        ))}
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setTestHistoryScope(collaborationScope)}><Scroll size={13}/><span className="btn-label">Test run history</span></button>
          <button className="wide-btn" disabled title="AI judge batch execution is not implemented; test pass rate is not a judge score."><Play size={13}/><span className="btn-label">Judge batch unavailable</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">AI Model Route</div><div className="card-sub">Server-managed · read-only</div></div><span className="mini-icon accent-blue"><Layers size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.25rem"}}>{routeCard?.metric.value ?? 'N/A'}</div></div>
        <div className="line-item" style={{marginTop: "12px"}}><span>Provider</span><span>{modelDetail(routeCard, 'Provider')}</span></div>
        <div className="line-item"><span>Credentials</span><span>{modelDetail(routeCard, 'Credential status')}</span></div>
        <div className="line-item"><span>Alternate fallback</span><span>{modelDetail(routeCard, 'Fallback')}</span></div>
        <div className="line-item"><span>Recorded tokens</span><span>{modelDetail(usageCard, 'Total tokens')}</span></div>
        <div className="line-item"><span>Provider-reported cost</span><span>{modelDetail(usageCard, 'Provider-reported cost')}</span></div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setModelEvidence({scope:collaborationScope,tab:'usage'})}><Eye size={13}/><span className="btn-label">View Usage Status</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => setModelEvidence({scope:collaborationScope,tab:'route'})}><SlidersHorizontal size={13}/><span className="btn-label">Route Details</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Value Realization</div><div className="card-sub">Saved requirement-session activity · ROI not measured</div></div><span className="mini-icon accent-green"><TrendingUp size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.7rem", color: "var(--muted-2)"}}>{activityCard?.metric.value ?? 'N/A'}</div><div className="metric-fade">{activityCard?.metric.label ?? 'ROI not measured'}</div></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Saved user messages (30 days)</span><span>{activityDetail('Saved user messages (30 days)')}</span></div>
        <div className="line-item"><span>Saved RI replies (30 days)</span><span>{activityDetail('Saved RI replies (30 days)')}</span></div>
        <div className="line-item"><span>Sessions with saved messages (30 days)</span><span>{activityDetail('Sessions with saved messages (30 days)')}</span></div>
        <div className="tiny">{activityCard?.description ?? 'N/A · saved activity is unavailable for this scope.'}</div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh activity</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => setModelEvidence({scope:collaborationScope,tab:'usage'})}><BarChart2 size={13}/><span className="btn-label">Review provider usage</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Shared Dependency Map</div><div className="card-sub">Declared package relationships</div></div><span className="mini-icon accent-red"><Share2 size={13}/></span></div>
        <div className="big-num">{liveCard('Shared Dependency Map')?.metric.value ?? 'N/A'}</div>
        <div className="tiny">{liveCard('Shared Dependency Map')?.metric.label ?? 'dependency evidence'}</div>
        <div className="tiny" style={{marginTop: "8px", lineHeight: "1.6", color: "#aebbe0"}}>{liveCard('Shared Dependency Map')?.description ?? 'N/A · repository dependency graphs are not connected.'}</div>
        {liveCard('Shared Dependency Map')?.status_line && <div className="tiny">{liveCard('Shared Dependency Map')?.status_line}</div>}
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setDependencyReport({ scope: collaborationScope, mode: 'map' })}><Map size={13}/><span className="btn-label">Explore Map</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => setDependencyReport({ scope: collaborationScope, mode: 'impact' })}><Activity size={13}/><span className="btn-label">Impact Analysis</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Blast Radius Analysis</div><div className="card-sub">Saved RI conflicts; cross-project impact is not measured</div></div><span className="mini-icon accent-amber"><AlertTriangle size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.7rem", color: "var(--muted-2)"}}>{liveCard('Blast Radius Analysis')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Blast Radius Analysis')?.metric.label ?? 'project conflicts'}</div></div>
        <div className="tiny" style={{marginTop: "6px", lineHeight: "1.6", color: "#aebbe0"}}>{liveCard('Blast Radius Analysis')?.description ?? 'N/A · no project conflict records are available.'}</div>
        <div className="tiny">Cross-project blast radius: N/A. Saved conflicts are not impact measurements.</div>
        <div className="drift-alert-row" style={{marginTop: "8px"}}><span className="drift-level">{liveDetail('Blast Radius Analysis', 0, 'Conflict').label}</span><span style={{flex: "1", fontSize: "0.6875rem", color: "#c7d2f2"}}>{liveDetail('Blast Radius Analysis', 0, 'Conflict').value}</span></div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setDependencyReport({scope:collaborationScope,mode:'impact'})}><Network size={13}/><span className="btn-label">Review dependency impact</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => setConflictReviewScope(collaborationScope)}><Eye size={13}/><span className="btn-label">Review saved conflicts</span></button>
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>Traceability &amp; reporting</span></div>
    <section className="dashboard-grid">
      <article className="card span-3">
        <div className="card-head"><div><div className="card-title">Quality Certificate</div><div className="card-sub">Traceability · security · test exec</div></div></div>
        <div className="big-num" style={{fontSize: "2rem", marginTop: "10px"}}>{liveCard('Quality Certificate')?.metric.value ?? 'N/A'}</div>
        <div className="tiny">{liveCard('Quality Certificate')?.metric.label ?? 'certificates'}</div>
        <div className="status-line" style={{marginTop: "8px"}}>{liveCard('Quality Certificate')?.description ?? 'N/A · no verified certificate data is connected.'}</div>
        <div className="dual-row">
          <button className="low-btn"><CheckCircle size={13}/><span className="btn-label">Verify All</span></button>
          <button className="low-btn"><Plus size={13}/><span className="btn-label">Generate New</span></button>
          <button className="low-btn"><CheckCircle size={13}/><span className="btn-label">View Certs</span></button>
        </div>
      </article>
      <article className="card span-3">
        <div className="card-head"><div><div className="card-title">Compliance Package</div><div className="card-sub">Mapped control evidence · not an audit package</div></div></div>
        <div className="big-num" style={{fontSize: "2rem", marginTop: "10px"}}>{liveCard('Compliance Package')?.metric.value ?? 'N/A'}</div>
        <div className="pill-row" style={{marginTop: "8px"}}>
          <span className="comp-tag">{liveDetail('Compliance Package', 0, 'Frameworks').label}: {liveDetail('Compliance Package', 0, 'Frameworks').value}</span>
        </div>
        <div className="tiny" style={{marginTop: "8px", lineHeight: "1.6"}}>{liveCard('Compliance Package')?.description ?? 'N/A · compliance evidence is not connected.'}</div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setComplianceReviewScope(collaborationScope)}><Eye size={13}/><span className="btn-label">Review control evidence</span></button>
          <button className="wide-btn" disabled title="Auditable package assembly is not implemented."><Package size={13}/><span className="btn-label">Package unavailable</span></button>
        </div>
      </article>
      <article className="card span-3" data-card-id="insights-drift-report">
        <div className="card-head"><div><div className="card-title">Drift Report</div><div className="card-sub">Saved RI conflicts; implementation drift is not measured</div></div></div>
        <div className="big-num" style={{fontSize: "2rem", marginTop: "10px"}}>{driftCard?.metric.value ?? 'N/A'}</div>
        <div className="tiny">{driftCard?.metric.label ?? 'open RI conflicts'}</div>
        <div className="cert-row" style={{marginTop: "8px"}}><span>{driftCard?.details?.[0]?.label ?? 'Saved conflict'}</span><span>{driftCard?.details?.[0]?.value ?? 'N/A'}</span></div>
        <div className="tiny">Requirement-to-implementation drift: N/A. RI conflicts are not implementation comparisons.</div>
        <div className="tiny">{driftCard?.description ?? 'N/A · no saved conflict evidence is available.'}</div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setConflictReviewScope(collaborationScope)}><Eye size={13}/><span className="btn-label">Review saved conflicts</span></button>
        </div>
      </article>
      <article className="card span-3">
        <div className="card-head"><div><div className="card-title">Executive Summary</div><div className="card-sub">Board-level report generation</div></div><span className="mini-icon accent-purple"><Lock size={13}/></span></div>
        <div className="tiny" style={{marginTop: "10px", color: "#8291be", marginBottom: "4px"}}>Private saved evidence</div>
        <div style={{background: "rgba(18,28,54,0.9)", border: "1px solid rgba(111,135,204,.1)", borderRadius: "10px", padding: "10px 12px", marginBottom: "8px"}}>
          <div style={{fontSize: "0.75rem", fontWeight: "600", color: "#c8d4f0"}}>{liveCard('Executive Summary')?.metric.value??'N/A'} saved evidence summaries</div>
          <div className="tiny" style={{marginTop: "4px", lineHeight: "1.5"}}>{liveCard('Executive Summary')?.description ?? 'No project summary has been generated from connected data.'}</div>
        </div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={()=>setReportOpen({mode:'schedule'})}><Calendar size={13}/><span className="btn-label">Schedule</span></button>
          <button className="low-btn" data-api-live-action="true" onClick={()=>setReportOpen({mode:'generate'})}><FileText size={13}/><span className="btn-label">Generate PDF</span></button>
          <button className="low-btn" data-api-live-action="true" onClick={()=>setReportOpen({mode:'reports'})}><Share2 size={13}/><span className="btn-label">Preview &amp; Share</span></button>
        </div>
      </article>
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Release Decision Status</div><div className="card-sub">Read-only · owned by Release Manager</div></div>
        </div>
        <div className="metric-row" style={{marginTop:"8px"}}>
          <div className="metric-main">{liveCard('Release Decision Status')?.metric.value ?? 'N/A'}</div>
          <div className="metric-fade">{liveCard('Release Decision Status')?.metric.label ?? 'formal decision status'}</div>
        </div>
        <div className="tiny">{liveCard('Release Decision Status')?.description ?? 'N/A - live decision evidence and audit history are not connected yet.'}</div>
      </article>
    </section>
    <div className="section-lbl"><span>Orchestration &amp; automation</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Sprint / Release Orchestration</div><div className="card-sub">Cross-module tracking</div></div><div className={hasMeasuredValue('Sprint / Release Orchestration') ? 'card-sub accent-green' : 'card-sub'}>{hasMeasuredValue('Sprint / Release Orchestration') ? '● API data' : 'N/A'}</div></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.4rem"}}>{liveCard('Sprint / Release Orchestration')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Sprint / Release Orchestration')?.metric.label ?? 'active sprints'}</div></div>
        <div style={{marginTop: "10px"}}>
          <div className="sprint-row">
            <div className="sprint-name"><span>{liveDetail('Sprint / Release Orchestration', 0, 'Sprint').label}</span><span className="sprint-count">{liveDetail('Sprint / Release Orchestration', 0, 'Sprint').value}</span></div>
          </div>
          <div className="sprint-row">
            <div className="sprint-name"><span>{liveDetail('Sprint / Release Orchestration', 1, 'Sprint').label}</span><span className="sprint-count">{liveDetail('Sprint / Release Orchestration', 1, 'Sprint').value}</span></div>
          </div>
        </div>
        <div className="tiny" style={{marginTop: "8px", lineHeight: "1.6", color: "#8291be"}}>{liveCard('Sprint / Release Orchestration')?.description ?? 'N/A · sprint and release records are not connected.'}</div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => handleCardAction('current-sprints')}><Eye size={13}/><span className="btn-label">View Sprints</span></button>
          <button className="wide-btn"><Plus size={13}/><span className="btn-label">Create Sprint</span></button>
        </div>
        <div className="status-line" style={{marginTop: "10px"}}>Open View Sprints to review and manage release links.</div>
      </article>
      {userRole !== 'Stakeholder' && <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Workflow Automation</div><div className="card-sub">Cross-module triggers</div></div><span className="mini-icon accent-blue"><Zap size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.4rem"}}>{liveCard('Workflow Automation')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Workflow Automation')?.metric.label ?? 'active triggers'}</div></div>
        <div style={{marginTop: "10px"}}>
          <div className="trigger-row">
            <span>{liveDetail('Workflow Automation', 0, 'Automation definitions').label}</span>
            <span>{liveDetail('Workflow Automation', 0, 'Automation definitions').value}</span>
          </div>
          <div className="trigger-row">
            <span>{liveDetail('Workflow Automation', 1, 'Trigger state').label}</span>
            <span>{liveDetail('Workflow Automation', 1, 'Trigger state').value}</span>
          </div>
          <div className="trigger-row">
            <span>{liveDetail('Workflow Automation', 2, 'Execution history').label}</span>
            <span>{liveDetail('Workflow Automation', 2, 'Execution history').value}</span>
          </div>
        </div>
        <div className="tiny" style={{marginTop: "8px", lineHeight: "1.6", color: "#8291be"}}>{liveCard('Workflow Automation')?.description ?? 'N/A · automation definitions and executions are not connected.'}</div>
        <div className="dual-row">
          <button className="low-btn"><Scroll size={13}/><span className="btn-label">View Logs</span></button>
          {isAdmin
            ? <button className="wide-btn"><Plus size={13}/><span className="btn-label">Add Trigger</span></button>
            : <button className="wide-btn" disabled title="Automation changes are restricted to Admin">Read-only</button>}
        </div>
      </article>}
      {isAdmin && <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Custom Workflow Builder</div><div className="card-sub">Drag-and-drop canvas</div></div><span className="mini-icon"><Plus size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.4rem"}}>{liveCard('Custom Workflow Builder')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Custom Workflow Builder')?.metric.label ?? 'custom flows'}</div></div>
        <div style={{marginTop: "8px"}}>
          <div className="flow-row"><span className="flow-name">{liveDetail('Custom Workflow Builder', 0, 'Workflow definitions').label}</span><span>{liveDetail('Custom Workflow Builder', 0, 'Workflow definitions').value}</span></div>
          <div className="flow-row"><span className="flow-name">{liveDetail('Custom Workflow Builder', 1, 'Execution history').label}</span><span>{liveDetail('Custom Workflow Builder', 1, 'Execution history').value}</span></div>
          <div className="flow-draft">{liveCard('Custom Workflow Builder')?.description ?? 'No persisted custom workflows are available.'}</div>
        </div>
        <div className="dual-row">
          <button className="low-btn"><FileCode size={13}/><span className="btn-label">Import YAML</span></button>
          <button className="wide-btn"><PenTool size={13}/><span className="btn-label">Open Canvas</span></button>
        </div>
      </article>}
    </section>
    {roadmapOpen && <ProductRoadmapModal onClose={() => setRoadmapOpen(false)} />}
    {conflictReviewScope === collaborationScope && <BAConflictModal onClose={() => setConflictReviewScope(null)} />}
    {complianceReviewScope === collaborationScope && <ComplianceEvidenceModal onClose={() => setComplianceReviewScope(null)} />}
    {staleReviewScope === collaborationScope && <div data-api-live-action="true"><StaleTestEvidenceModal card={staleCard}
      scopeName={currentProject || currentWorkspace || 'Selected scope'} projectId={currentProjectId} workspaceId={currentWorkspaceId}
      loading={!cardSeeds || cardSeeds.status === 'loading'} error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeStaleReview} /></div>}
    {reportOpen&&<EvidenceReportsModal initialMode={reportOpen.mode} initialReportId={reportOpen.id} onClose={closeReports}/>}
    {dependencyReport?.scope === collaborationScope && <DependencyMapModal
      initialMode={dependencyReport.mode}
      card={(() => {
        const card = liveCard('Shared Dependency Map');
        return card && (currentProjectId ? card.provenance?.project_id === currentProjectId
          : currentWorkspaceId && card.provenance?.workspace_id === currentWorkspaceId) ? card : undefined;
      })()}
      scopeName={currentProject || currentWorkspace || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'} error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeDependencyReport}
    />}
    {testHistoryScope === collaborationScope && <TestRunHistoryModal
      card={(() => {
        const card = liveCard('Quality Trends');
        return card && (currentProjectId ? card.provenance?.project_id === currentProjectId
          : currentWorkspaceId && card.provenance?.workspace_id === currentWorkspaceId) ? card : undefined;
      })()}
      scopeName={currentProject || currentWorkspace || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'}
      error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeTestHistory}
    />}
    {collaborationReport?.scope === collaborationScope && <CollaborationReportModal
      cardTitle={collaborationReport.title}
      card={(() => {
        const card = liveCard(collaborationReport.title);
        return card && (currentProjectId ? card.provenance?.project_id === currentProjectId
          : currentWorkspaceId && card.provenance?.workspace_id === currentWorkspaceId) ? card : undefined;
      })()}
      scopeName={currentProject || currentWorkspace || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'}
      error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeCollaborationReport}
    />}
    {modelEvidence?.scope === collaborationScope && <AIModelEvidenceModal initialTab={modelEvidence.tab} route={routeCard} usage={usageCard}
      scopeName={currentProject || currentWorkspace || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'} error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeModelEvidence} />}
    {cycleScope === collaborationScope && <CycleTimeEvidenceModal card={cycleCard}
      scopeName={currentProject || currentWorkspace || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'} error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeCycle} />}
    {flowAnalysisScope === flowScope && analysisMode !== 'timeline' && !sprintMode && <FlowAnalysisModal
      mode={analysisMode === 'bottleneck' ? 'bottleneck' : 'flow'}
      card={scopedFlowCard}
      scopeName={currentProject || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'}
      error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()}
      onClose={closeFlowAnalysis}
    />}
    {flowAnalysisScope === flowScope && sprintMode && <SprintEvidenceModal
      mode={analysisMode === 'velocity' ? 'velocity' : analysisMode === 'current' ? 'current' : 'sprint'} card={scopedFlowCard}
      projectId={currentProjectId}
      scopeName={currentProject || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'}
      error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeFlowAnalysis}
    />}
    {flowAnalysisScope === flowScope && analysisMode === 'timeline' && <ScheduleEvidenceModal
      card={scopedFlowCard} scopeName={currentProject || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'}
      error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeFlowAnalysis}
    />}
  </PreviewOnlySurface>
);
};
