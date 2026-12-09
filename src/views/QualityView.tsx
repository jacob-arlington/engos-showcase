import React, { useCallback, useEffect, useState } from 'react';
import { Activity, CheckCircle, Download, Eye, FileText, Gauge, GitBranch, Layers, List, Network, Package, PackageCheck, Plus, RefreshCw, Scale, Scroll, Search, Send, ShieldAlert, ShieldCheck, Sparkles, UserPlus, Users, Zap } from 'lucide-react';
import { useAppStore } from '../store';
import type { ProjectCardSet } from '../types';
import { getQualityCards } from '../data/qualityCards';
import { ProjectCardSections } from '../components/ui/ProjectCardSections';
import { useCardSeeds } from '../components/ui/ApiSeedSurface';
import { QUALITY_EVIDENCE_CATEGORIES, qualitySnapshotCsv } from '../components/ui/qualitySnapshotExport';
import { AskRIButton } from '../components/ui/AskRIButton';
import { QATestModal } from '../components/modals/QATestModal';
import { UATSessionModal } from '../components/modals/UATSessionModal';
import { SecurityModal } from '../components/modals/SecurityModal';
import { SecurityFindingsModal } from '../components/modals/SecurityFindingsModal';
import { FreshnessCoverageModal } from '../components/modals/FreshnessCoverageModal';
import { ComplianceEvidenceModal } from '../components/modals/ComplianceEvidenceModal';
import { PortfolioModal } from '../components/modals/PortfolioModal';
import { DefectModal } from '../components/modals/DefectModal';
import { TraceabilityModal } from '../components/modals/TraceabilityModal';
import { ACCoverageModal } from '../components/modals/ACCoverageModal';
import { TestReviewModal } from '../components/modals/TestReviewModal';
import { GeneratedTestCaseReviewModal } from '../components/modals/GeneratedTestCaseReviewModal';
import { TestRunHistoryModal } from '../components/modals/TestRunHistoryModal';
import './views.css';
import './components.css';

export const QualityView: React.FC = () => {
  const { currentProject, currentProjectId, currentWorkspace, currentWorkspaceId, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated } = useAppStore();
  const cardSeeds = useCardSeeds();
  const liveCard = (title: string) => cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle[title] : undefined;
  const liveDetail = (title: string, label: string) => liveCard(title)?.details?.find((detail) => detail.label === label)?.value ?? 'N/A';
  const executionCandidate = liveCard('Automated Execution');
  const executionCard = executionCandidate && (currentProjectId ? executionCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && executionCandidate.provenance?.workspace_id === currentWorkspaceId) ? executionCandidate : undefined;
  const uatSessionCard = liveCard('UAT Sessions');
  const uatSignoffProgress = liveDetail('UAT Results & Sign-off', 'Sign-off progress');
  const uatProgressWidth = /^\d{1,3}%$/.test(uatSignoffProgress) ? uatSignoffProgress : '0%';
  const uatSignoffCard = liveCard('UAT Results & Sign-off');
  const uatSignoffValue = uatSignoffCard?.metric.value ?? 'N/A';
  const uatSignoffContext = uatSignoffCard?.description ?? 'N/A · no persisted UAT decisions are available.';
  const complianceCandidate = liveCard('Regulatory Compliance');
  const complianceEvidenceCard = complianceCandidate && (currentProjectId
    ? complianceCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && complianceCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || complianceCandidate.provenance?.workspace_id === currentWorkspaceId) ? complianceCandidate : undefined;
  const complianceEvidenceValue = complianceEvidenceCard?.metric.value ?? 'N/A';
  const complianceEvidenceContext = complianceEvidenceCard?.description ?? 'N/A · verified control evidence is not connected.';
  const qualityActionsCard = liveCard('Quality Actions');
  const uatSessionPreviews = uatSessionCard?.uat_sessions ?? [];
  const testQueueCases = liveCard('My Test Queue')?.test_cases ?? [];
  const pipelineRunMetric = liveCard('Pipeline Runs')?.metric.value;
  const qualityPipelineRuns = pipelineRunMetric;
  const automatedScanCard = liveCard('Automated Scanning');
  const automatedScanDetails = automatedScanCard?.details ?? [];
  const pipelineDriftCard = liveCard('Pipeline Drift');
  const pipelineDriftValue = pipelineDriftCard?.metric.value ?? 'N/A';
  const pipelineDriftContext = pipelineDriftCard?.description
    ?? pipelineDriftCard?.status_line
    ?? 'N/A · test-to-requirement change history is not connected.';
  const qualityCandidate = cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle['Quality Evidence Snapshot'] : undefined;
  const qualityEvidenceSeed = qualityCandidate && (currentProjectId
    ? qualityCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && qualityCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || qualityCandidate.provenance?.workspace_id === currentWorkspaceId) ? qualityCandidate : undefined;
  const qualityEvidenceRows = QUALITY_EVIDENCE_CATEGORIES.map((label) => ({
    label,
    value: qualityEvidenceSeed?.details?.find((detail) => detail.label === label)?.value ?? 'N/A',
  }));
  const qualityExport = qualitySnapshotCsv(qualityEvidenceSeed, currentProjectId, currentWorkspaceId,
    currentProjectId ? currentProject || 'Selected project' : currentWorkspace || 'Selected workspace');
  const exportQualitySnapshot = () => {
    if (!qualityExport) return;
    const url = URL.createObjectURL(new Blob([qualityExport], {type:'text/csv;charset=utf-8'}));
    const link = document.createElement('a'); link.href = url; link.download = 'quality-evidence-snapshot.csv'; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const [cardSet, setCardSet] = useState<ProjectCardSet | null>(null);
  const [qaModalOpen, setQaModalOpen] = useState(false);
  const executionScope = JSON.stringify([currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated]);
  const [executionEvidenceScope, setExecutionEvidenceScope] = useState<string | null>(null);
  const closeExecutionEvidence = useCallback(() => setExecutionEvidenceScope(null), []);
  useEffect(() => setExecutionEvidenceScope(null), [executionScope]);
  const [generatedCaseReviewScope, setGeneratedCaseReviewScope] = useState<string | null>(null);
  useEffect(() => setGeneratedCaseReviewScope(null), [executionScope]);
  const [traceabilityReview, setTraceabilityReview] = useState<{scope: string; tab: 'coverage' | 'scan'} | null>(null);
  useEffect(() => setTraceabilityReview(null), [executionScope]);
  const [complianceReviewScope, setComplianceReviewScope] = useState<string | null>(null);
  useEffect(() => setComplianceReviewScope(null), [executionScope]);
  const [qaModalTab, setQaModalTab] = useState<'coverage' | 'queue' | 'pipeline'>('coverage');
  const [uatModalOpen, setUatModalOpen] = useState(false);
  const [uatModalScope, setUatModalScope] = useState<string | null>(null);
  useEffect(() => { setUatModalOpen(false); setUatModalScope(null); }, [executionScope]);
  const [uatModalTab, setUatModalTab] = useState<'sessions' | 'create'>('sessions');
  const [uatProjectId, setUatProjectId] = useState<string | undefined>();
  const [securityModalOpen, setSecurityModalOpen] = useState(false);
  const [scanReportOpen, setScanReportOpen] = useState(false);
  const scanCandidate = liveCard('Security Scan Results');
  const scanResultsCard = scanCandidate && (currentProjectId
    ? scanCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && scanCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || scanCandidate.provenance?.workspace_id === currentWorkspaceId) ? scanCandidate : undefined;
  const scanSeverity = (label: string) => scanResultsCard && !scanResultsCard.metric.value.startsWith('N/A')
    ? scanResultsCard.details?.find(detail => detail.label === label)?.value ?? 'N/A'
    : 'N/A';
  const sbomCandidate = liveCard('SBOM Management');
  const sbomInventory = sbomCandidate && (currentProjectId
    ? sbomCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && sbomCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || sbomCandidate.provenance?.workspace_id === currentWorkspaceId) ? sbomCandidate : undefined;
  const attestationCandidate = liveCard('Artifact Cryptography');
  const releaseAttestations = attestationCandidate && (currentProjectId
    ? attestationCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && attestationCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || attestationCandidate.provenance?.workspace_id === currentWorkspaceId) ? attestationCandidate : undefined;
  const refreshQualityEvidence = cardSeeds?.refresh;
  useEffect(() => {
    if (!refreshQualityEvidence) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') refreshQualityEvidence();
    }, 30000);
    return () => window.clearInterval(timer);
  }, [refreshQualityEvidence]);
  const [portfolioModalOpen, setPortfolioModalOpen] = useState(false);
  const [defectModalScope, setDefectModalScope] = useState<string | null>(null);
  useEffect(() => setDefectModalScope(null), [executionScope]);
  const defectCandidate = liveCard('Open Defects');
  const defectCard = defectCandidate && (currentProjectId
    ? defectCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && defectCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || defectCandidate.provenance?.workspace_id === currentWorkspaceId) ? defectCandidate : undefined;
  const [defectModalTab, setDefectModalTab] = useState<'defects' | 'triage'>('defects');
  const [traceModalOpen, setTraceModalOpen] = useState(false);
  const [traceModalTab, setTraceModalTab] = useState<'matrix' | 'gaps'>('matrix');
  const [acModalOpen, setACModalOpen] = useState(false);
  const [acModalTab, setACModalTab] = useState<'coverage' | 'details' | 'generate'>('coverage');
  const [testReviewModalOpen, setTestReviewModalOpen] = useState(false);
  const [testReviewScope, setTestReviewScope] = useState<string | null>(null);
  useEffect(() => { setTestReviewModalOpen(false); setTestReviewScope(null); }, [executionScope]);
  const [testReviewModalTab, setTestReviewModalTab] = useState<'queue' | 'history'>('queue');
  const testReviewCard = liveCard('Test Review Record');

  const openTestReviewModal = (tab: 'queue' | 'history') => {
    setTestReviewModalTab(tab);
    setTestReviewScope(executionScope);
    setTestReviewModalOpen(true);
  };

  const openUatModal = (tab: 'sessions' | 'create') => {
    setUatModalTab(tab);
    setUatProjectId(currentProjectId ?? undefined);
    setUatModalScope(executionScope);
    setUatModalOpen(true);
  };

  useEffect(() => {
    const project = currentProject || 'All Projects';
    getQualityCards(project, userRole).then(setCardSet);
  }, [currentProject, userRole]);

  const handleCardAction = (action: string) => {
    if (action === 'qa-security') { setScanReportOpen(true); return; }
    if (action === 'qa-run-scan') { cardSeeds?.refresh(); return; }
    const qaTabActions: Record<string, 'coverage' | 'queue' | 'pipeline'> = {
      'qa-coverage': 'coverage',
      'qa-run-scan': 'coverage',
      'qa-review': 'queue',
      'qa-stale-review': 'queue',
      'qa-review-all': 'queue',
      'qa-pipeline': 'pipeline',
      'qa-regenerate': 'pipeline',
      'qa-regenerate-stale': 'pipeline',
      'qa-sync-pipeline': 'pipeline',
      'qa-rerun-failed': 'pipeline',
      'qa-trigger-manual': 'pipeline',
    };

    const defectActions: Record<string, 'defects' | 'triage'> = {
      'qa-defects': 'defects',
      'qa-defects-triage': 'triage',
    };

    const traceActions: Record<string, 'matrix' | 'gaps'> = {
      'qa-trace': 'matrix',
      'qa-tc-review': 'gaps',
    };

    const acActions: Record<string, 'coverage' | 'details' | 'generate'> = {
      'qa-ac-map': 'coverage',
      'qa-ac-details': 'details',
      'qa-ac-generate': 'generate',
    };

    const dsoActions = ['dso-audit', 'dso-rotate', 'dso-autofix'];
    const stakeholderActions = ['stakeholder-portfolio', 'stakeholder-board-pack'];

    if (action.includes('tc-review') || action.includes('tc-approve') || action.includes('review-drafts')) {
      setGeneratedCaseReviewScope(executionScope);
      return;
    }
    if (qaTabActions[action]) { setQaModalTab(qaTabActions[action]); setQaModalOpen(true); return; }
    if (defectActions[action]) { setDefectModalTab(defectActions[action]); setDefectModalScope(executionScope); return; }
    if (traceActions[action]) { setTraceModalTab(traceActions[action]); setTraceModalOpen(true); return; }
    if (acActions[action]) { setACModalTab(acActions[action]); setACModalOpen(true); return; }
    if (dsoActions.includes(action)) { setSecurityModalOpen(true); return; }
    if (stakeholderActions.includes(action)) { setPortfolioModalOpen(true); return; }

    // Fallback: try prefix matching for project-specific cards
    const key = action.split('--')[0];
    if (
      key === 'freshness-coverage' ||
      key.startsWith('quality-') ||
      key.startsWith('ba-') ||
      key.startsWith('sdet-') ||
      key.includes('qa') ||
      key.includes('sdet') ||
      key.startsWith('fp-') ||
      key.startsWith('sm-') ||
      key.startsWith('se-') ||
      key.startsWith('ur-') ||
      key.startsWith('md-') ||
      key.startsWith('govgrants-') ||
      key.startsWith('sq-') ||
      key.startsWith('sqtp-') ||
      key.startsWith('erp-')
    ) {
      let qaTab: 'coverage' | 'queue' | 'pipeline' = 'coverage';
      if (
        action.includes('pipeline') ||
        action.includes('schedule') ||
        action.includes('perf') ||
        action.includes('runtime') ||
        action.includes('execution') ||
        action.includes('build') ||
        action.includes('run')
      ) {
        qaTab = 'pipeline';
      } else if (
        action.includes('review') ||
        action.includes('approve') ||
        action.includes('triage') ||
        action.includes('stale') ||
        action.includes('regen') ||
        action.includes('defect') ||
        action.includes('queue') ||
        action.includes('tc-') ||
        action.includes('flaky') ||
        action.includes('stabilise') ||
        action.includes('stabilize') ||
        action.includes('heal') ||
        action.includes('script') ||
        action.includes('generate') ||
        action.includes('framework') ||
        action.includes('health') ||
        action.includes('check')
      ) {
        qaTab = 'queue';
      }
      setQaModalTab(qaTab);
      setQaModalOpen(true);
    } else {
      console.log('Card action:', action);
    }
  };

  return (
    <div className="view">
    <div className="top-actions" style={{paddingBottom: "2px"}}>
      <span className="tag"><Layers size={13}/> {currentProjectId ? currentProject : currentWorkspaceId ? 'All Projects' : 'No project selected'}</span>
      <button className="tag" data-api-live-action="true" style={{color: "var(--blue)", cursor: 'pointer'}} onClick={() => setScanReportOpen(true)}><ShieldCheck size={13}/> Review scan findings</button>
      <span className="tag" title="Quality metrics are derived from connected project records; unsupported measures stay N/A">Live project data · N/A when unavailable</span>
    </div>
    <div className="section-lbl"><span>Action</span></div>
    <section className="dashboard-grid">
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Quality Actions</div><div className="card-sub">Actions derived from project test and evidence data</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>{qualityActionsCard?.metric.value ?? 'N/A'}</span>
        </div>
        <button type="button" className="action-item" data-api-live-action="true" onClick={() => openUatModal('sessions')} style={{cursor: 'pointer', width: '100%', background: 'transparent', border: 0, textAlign: 'left', color: 'inherit', font: 'inherit'}}>
          <div className="action-dot" style={{background: "var(--muted-2)"}}></div>
          <div className="action-text"><div className="action-name">UAT sign-off status</div><div className="action-meta">{uatSignoffContext}</div></div>
          <div className="action-cta">{uatSignoffValue}</div>
        </button>
        <button type="button" className="action-item" data-api-live-action="true" onClick={() => setComplianceReviewScope(executionScope)} style={{cursor:'pointer',width:'100%',background:'transparent',border:0,textAlign:'left',color:'inherit',font:'inherit'}}>
          <div className="action-dot" style={{background: "var(--muted-2)"}}></div>
          <div className="action-text"><div className="action-name">Compliance evidence</div><div className="action-meta">{complianceEvidenceContext}</div></div>
          <div className="action-cta">{complianceEvidenceValue}</div>
        </button>
        <button type="button" className="action-item" data-api-live-action="true" onClick={() => setGeneratedCaseReviewScope(executionScope)} style={{cursor: 'pointer', width: '100%', background: 'transparent', border: 0, textAlign: 'left', color: 'inherit', font: 'inherit'}}>
          <div className="action-dot" style={{background: "var(--muted-2)"}}></div>
          <div className="action-text"><div className="action-name">Test drift</div><div className="action-meta">{pipelineDriftContext}</div></div>
          <div className="action-cta">{pipelineDriftValue}</div>
        </button>
      </article>
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Quality Evidence Snapshot</div><div className="card-sub">Testing and traceability evidence · not a release decision</div></div>
          <span className="go-badge">{qualityEvidenceSeed ? 'LIVE API' : 'N/A · API DATA'}</span>
        </div>
        <div style={{display: "flex", alignItems: "baseline", gap: "8px", marginTop: "10px"}}>
          <div className="metric-main" style={{fontSize: "1.6rem"}}>{qualityEvidenceSeed?.metric.value ?? 'N/A'}</div>
          <div className="metric-fade">{qualityEvidenceSeed?.metric.label ?? 'quality evidence'}</div>
        </div>
        <div className="prog-list" style={{marginTop: "12px"}}>
          {qualityEvidenceRows.map(({ label, value }) => {
            const hasEvidence = value.startsWith('Evidence present');
            return (
              <div className="prog-item" key={label}>
                <span>{label}</span>
                <span title={value} style={{maxWidth: '58%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}>{value}</span>
                <div className="prog-bar" title="Indicator shows evidence presence only, not completeness or quality" aria-hidden="true">
                  <span style={{width: hasEvidence ? '100%' : '0%'}}></span>
                </div>
              </div>
            );
          })}
        </div>
        <div className="tiny" style={{marginTop: "8px"}}>{qualityEvidenceSeed?.description ?? 'Quality evidence is not connected to this view yet.'}</div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setExecutionEvidenceScope(executionScope)}><Eye size={13}/><span className="btn-label">Review Tests</span></button>
          <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh Evidence</span></button>
          <button className="wide-btn" data-api-live-action="true" disabled={!qualityExport} title={!qualityExport ? 'Current scoped quality evidence is unavailable or incomplete.' : 'Download the current evidence snapshot'} onClick={exportQualitySnapshot}><Package size={13}/><span className="btn-label">Export CSV</span></button>
        </div>
      </article>
    </section>
    <ProjectCardSections
      cardSet={cardSet}
      onAction={handleCardAction}
      omitTitles={['Test Execution', 'Security Scan', 'Security Scan Results', 'Compliance']}
    />
    <div className="section-lbl"><span>Quality pipeline</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">AI Test Generation</div><div className="card-sub">Test Forge pipeline</div></div><span className="mini-icon accent-blue"><Sparkles size={13}/></span></div>
        <div className="pipeline-stages">
          <span className="stage-pill">INGEST</span><span className="stage-arrow">→</span>
          <span className="stage-pill">FORGE</span><span className="stage-arrow">→</span>
          <span className="stage-pill">CERTIFY</span><span className="stage-arrow">→</span>
          <span className="stage-pill">DRIFT</span>
        </div>
        <div className="metric-row" style={{marginTop: "10px"}}><div className="metric-main" style={{fontSize: "1.4rem"}}>{liveCard('AI Test Generation')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('AI Test Generation')?.metric.label ?? 'active tests'}</div></div>
        <div className="line-item" style={{marginTop: "6px"}}><span>Generated today</span><span>{liveDetail('AI Test Generation', 'Generated today (UTC)')}</span></div>
        <div className="line-item"><span>LLM-as-Judge score</span><span>{liveDetail('AI Test Generation', 'LLM-as-Judge score')}</span></div>
        <div className="line-item"><span>Golden vs challenger</span><span>{liveDetail('AI Test Generation', 'Golden vs challenger')}</span></div>
        <div className="test-states">
          <span className="ts">DRAFT {liveDetail('AI Test Generation', 'Draft')}</span>
          <span className="ts">ACTIVE {liveDetail('AI Test Generation', 'Active')}</span>
          <span className="ts">STALE {liveDetail('AI Test Generation', 'Stale')}</span>
          <span className="ts">ARCHIVED {liveDetail('AI Test Generation', 'Archived')}</span>
        </div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setGeneratedCaseReviewScope(executionScope)}><Eye size={13}/><span className="btn-label">Review drafts</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh evidence</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Automated Execution</div><div className="card-sub">{executionCard?.description ?? 'Current imported test-run evidence is unavailable for this scope.'}</div></div><span className="mini-icon accent-green"><Zap size={13}/></span></div>
        <div className="big-num" style={{fontSize: "2rem", marginTop: "10px"}}>{executionCard?.metric.value ?? 'N/A'}</div>
        <div className="tiny">{executionCard?.metric.label ?? 'test execution results'}</div>
        {(executionCard?.details ?? []).filter(detail => ['Latest run', 'Source', 'Test cases', 'Passed', 'Failed', 'Skipped'].includes(detail.label)).map((detail, index) => (
          <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>
        ))}
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setExecutionEvidenceScope(executionScope)}><List size={13}/><span className="btn-label">View test evidence</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh results</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Non-Functional Quality</div><div className="card-sub">Load · accessibility · visual</div></div><span className="mini-icon accent-purple"><Gauge size={13}/></span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Load SLA (k6)</span><span>N/A</span></div>
        <div className="line-item"><span>Accessibility (WCAG)</span><span>N/A</span></div>
        <div className="line-item"><span>Visual regressions</span><span>N/A</span></div>
        <div className="tiny" style={{marginTop: "10px", color: "#8291be"}}>N/A · load, accessibility, and visual test sources are not connected.</div>
        <div className="dual-row">
          <button className="low-btn" disabled title="A load-test execution integration is not configured"><Activity size={13}/><span className="btn-label">Load test unavailable</span></button>
          <button className="wide-btn" disabled title="An accessibility scan integration is not configured"><Eye size={13}/><span className="btn-label">Accessibility scan unavailable</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Test Review Record</div><div className="card-sub">QA review history · release decision lives in Release</div></div><span className="mini-icon"><CheckCircle size={13}/></span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Review status</span><span>{testReviewCard?.details?.find((detail) => detail.label === 'Review status')?.value ?? 'N/A'}</span></div>
        <div className="line-item"><span>Reviewer</span><span>{testReviewCard?.details?.find((detail) => detail.label === 'Reviewer')?.value ?? 'N/A'}</span></div>
        <div className="line-item"><span>Recorded at</span><span>{testReviewCard?.details?.find((detail) => detail.label === 'Recorded at')?.value ?? 'N/A'}</span></div>
        <div className="push-box" style={{marginTop: "10px"}}>
          <div style={{fontSize: "0.625rem", color: "var(--muted-2)", marginBottom: "4px"}}>Record source</div>
          <div style={{lineHeight: "1.6"}}>{testReviewCard?.details?.find((detail) => detail.label === 'Record source')?.value ?? testReviewCard?.description ?? 'N/A · no current test evidence'}</div>
          <div className="tiny" style={{marginTop: "5px"}}>Open · {testReviewCard?.details?.find((detail) => detail.label === 'Open review items')?.value ?? 'N/A'} · Reviewed · {testReviewCard?.details?.find((detail) => detail.label === 'Current review coverage')?.value ?? 'N/A'}</div>
        </div>
        <div className="dual-row">
          <button className="low-btn" onClick={() => openTestReviewModal('queue')}><Scroll size={13}/><span className="btn-label">Open Review Queue</span></button>
          <button className="wide-btn" onClick={() => openTestReviewModal('history')}><ShieldAlert size={13}/><span className="btn-label">View Audit</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Pipeline Drift</div><div className="card-sub">Stale test detection</div></div><span className="mini-icon accent-amber"><GitBranch size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.4rem", color: "var(--muted-2)"}}>{pipelineDriftCard?.metric.value ?? 'N/A'}</div><div className="metric-fade">{pipelineDriftCard?.metric.label ?? 'stale generated tests'}</div></div>
        <div className="prog-list" style={{marginTop: "8px"}}>
          <div className="line-item"><span>Generated cases checked</span><span>{liveDetail('Pipeline Drift', 'Generated cases checked')}</span></div>
          <div className="line-item"><span>Latest stale case</span><span title={liveDetail('Pipeline Drift', 'Latest stale case')}>{liveDetail('Pipeline Drift', 'Latest stale case')}</span></div>
          <div className="line-item"><span>Drift history</span><span>{liveDetail('Pipeline Drift', 'Drift history')}</span></div>
        </div>
        <div className="line-item" style={{marginTop: "4px"}}><span>Self-healed events</span><span>{liveDetail('Pipeline Drift', 'Self-healed events')}</span></div>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setGeneratedCaseReviewScope(executionScope)}><Layers size={13}/><span className="btn-label">Review test cases</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh drift</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Traceability Summary</div><div className="card-sub">Project requirement links</div></div><span style={{fontSize: "0.625rem", padding: "3px 9px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "700"}}>{liveCard('Traceability Summary')?.metric.value ?? 'N/A'} {liveCard('Traceability Summary')?.metric.value && liveCard('Traceability Summary')?.metric.value !== 'N/A' ? 'LINKED' : 'MAPPED'}</span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Orphaned commits</span><span>{liveDetail('Traceability Summary', 'Orphaned commits')}</span></div>
        <div className="line-item"><span>Unlinked defects</span><span>{liveDetail('Traceability Summary', 'Unlinked defects')}</span></div>
        <div className="line-item"><span>Executions traced</span><span>{liveDetail('Traceability Summary', 'Executions traced')}</span></div>
        <div className="line-item"><span>Active generated cases</span><span>{liveDetail('AI Test Generation', 'Active')}</span></div>
        <button className="wide-btn" data-api-live-action="true" style={{marginTop: "auto"}} onClick={() => setTraceabilityReview({scope: executionScope, tab: 'coverage'})}><List size={13}/><span className="btn-label">Review requirement links</span></button>
      </article>
    </section>
    <div className="section-lbl"><span>Security &amp; compliance</span></div>
    <section className="dashboard-grid">
      <article className="card span-6">
        <div className="card-head"><div><div className="card-title">Security Scan Results</div><div className="card-sub">{scanResultsCard?.description ?? 'Import a SARIF report or connect a supported scanner.'}</div></div><ShieldCheck size={16} /></div>
        <div className="metric-row"><div className="metric-main">{scanResultsCard?.metric.value ?? 'N/A'}</div><div className="metric-fade">{scanResultsCard?.metric.label ?? 'reported findings'}</div></div>
        {(scanResultsCard?.details ?? []).filter(detail => ['Scan status', 'Commit', 'Scan started', 'Analysis tools', 'Scanner warnings / errors', 'Tracked source coverage', 'Missing tracked source files', 'Scanner errors', 'Latest report', 'Coverage boundary'].includes(detail.label)).map(detail => (
          <div className="line-item" key={detail.label} style={{ display: 'grid', gridTemplateColumns: '1fr 2fr', gap: 12, alignItems: 'start' }}><span>{detail.label}</span><span style={{ overflowWrap: 'anywhere' }}>{detail.value}</span></div>
        ))}
        <div className="btn-row"><button className="low-btn" data-api-live-action="true" onClick={() => setScanReportOpen(true)}><FileText size={13} /><span>Scan Report</span></button><button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span>Refresh Results</span></button><AskRIButton title="Security Scan Results" /></div>
      </article>
    </section>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Portfolio Risk Grade</div><div className="card-sub">{liveCard('Portfolio Risk Grade')?.description ?? 'A risk grade is not available for this scope.'}</div></div></div>
        <div style={{display: "flex", alignItems: "center", gap: "16px", marginTop: "10px"}}>
          <div className="risk-grade" style={{color: "var(--muted-2)"}}>{liveCard('Portfolio Risk Grade')?.metric.value ?? 'N/A'}</div>
          <div style={{display: "flex", flexDirection: "column", gap: "6px"}}>
            <div className="risk-dot" style={{color: "var(--muted-2)"}}>Critical findings · {scanSeverity('Critical findings')}</div>
            <div className="risk-dot" style={{color: "var(--muted-2)"}}>High findings · {scanSeverity('High findings')}</div>
            <div className="risk-dot" style={{color: "var(--muted-2)"}}>Medium / low · {scanSeverity('Medium / low findings')}</div>
          </div>
        </div>
        <p className="tiny">Severity counts are from the latest imported scan in the selected scope; they are not a portfolio grade or a complete security assessment.</p>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setScanReportOpen(true)}><FileText size={13}/><span className="btn-label">View scan findings</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh evidence</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Automated Scanning</div><div className="card-sub">{automatedScanCard?.description ?? 'N/A · no selected scan source or imported SARIF report is available.'}</div></div><span className="mini-icon accent-amber"><ShieldCheck size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "6px"}}><div className="metric-main" style={{fontSize: "1.2rem"}}>{automatedScanCard?.metric.value ?? 'N/A'}</div><div className="metric-fade">{automatedScanCard?.metric.label ?? 'completed scans'}</div></div>
        {automatedScanDetails.length > 0
          ? automatedScanDetails.slice(0, 4).map((detail, index) => <div className="scan-row" key={`${detail.label}-${index}`}><span>{detail.label}</span><span title={detail.value}>{detail.value}</span></div>)
          : <div className="scan-row"><span>Scan details</span><span>N/A</span></div>}
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => setScanReportOpen(true)}><FileText size={13}/><span className="btn-label">View imported scan findings</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh evidence</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Supply Chain Integrity</div><div className="card-sub">Selected GitHub release attestations and repository inventory</div></div><span className="mini-icon accent-amber"><PackageCheck size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "6px"}}><div className="metric-main" style={{fontSize: "1.2rem"}}>{releaseAttestations?.metric.value ?? 'N/A'}</div><div className="metric-fade">{releaseAttestations?.metric.label ?? 'verified releases'}</div></div>
        <p className="tiny">{releaseAttestations?.description ?? 'No current release attestation inventory is available.'} Release attestations do not verify every artifact or container image.</p>
        <div className="scan-row"><span>SBOM inventory components</span><span>{sbomInventory?.metric.value ?? 'N/A'}</span></div>
        <p className="tiny">{sbomInventory?.description ?? 'No current SBOM component inventory is available.'} A component inventory does not verify build provenance or container images.</p>
        {(sbomInventory?.details ?? []).slice(0, 4).map((detail, index) => <div className="scan-row" key={`${detail.label}-${index}`}><span>{detail.label}</span><span title={detail.value}>{detail.value}</span></div>)}
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh inventory</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Regulatory Compliance</div><div className="card-sub">{complianceEvidenceContext}</div></div><span className="mini-icon accent-purple"><Scale size={13}/></span></div>
        <div className="metric-row"><div className="metric-main">{complianceEvidenceValue}</div><div className="metric-fade">{complianceEvidenceCard?.metric.label ?? 'mapped controls with evidence'}</div></div>
        {(complianceEvidenceCard?.details ?? []).map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span style={{overflowWrap: 'anywhere'}}>{detail.value}</span></div>)}
        <p className="tiny">Evidence presence is not a compliance determination or an assessment of control effectiveness.</p>
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh evidence</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => setComplianceReviewScope(executionScope)}><Eye size={13}/><span className="btn-label">Review control evidence</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">UAT Sessions</div><div className="card-sub">Business user assignments</div></div><span className="mini-icon accent-blue"><Users size={13}/></span></div>
        <div className="kpi-grid" style={{marginTop: "8px"}}>
          <div className="kpi-item"><div className="kpi-val">{liveCard('UAT Sessions')?.metric.value ?? 'N/A'}</div><div className="kpi-label">{liveCard('UAT Sessions')?.metric.label ?? 'active sessions'}</div></div>
          <div className="kpi-item"><div className="kpi-val">{liveDetail('UAT Sessions', 'Users assigned')}</div><div className="kpi-label">Users assigned</div></div>
        </div>
        <div style={{marginTop: "10px"}}>
          {uatSessionPreviews.length > 0 ? uatSessionPreviews.map((session) => {
            const progress = session.assignment_count > 0
              ? Math.round((session.signoff_count / session.assignment_count) * 100)
              : 0;
            return (
              <div className="uat-session-row" key={session.id}>
                <div className="uat-session-name">{session.title} · {session.status.replace('_', ' ')}</div>
                <div className="uat-session-meta">Users · {session.assignment_count} · Due date · {session.due_on ?? 'N/A'}</div>
                <div className="uat-prog" aria-label={`Sign-off progress ${session.assignment_count ? `${progress}%` : 'N/A'}`}><div className="uat-prog-fill" style={{width: `${progress}%`}}></div></div>
              </div>
            );
          }) : (
            <div className="uat-session-row">
              <div className="uat-session-name">Session · N/A</div>
              <div className="uat-session-meta">{uatSessionCard?.description ?? 'N/A · no persisted UAT session data'}</div>
              <div className="uat-prog" aria-label="Sign-off progress unavailable"><div className="uat-prog-fill" style={{width: "0%"}}></div></div>
            </div>
          )}
        </div>
        <div className="dual-row">
          <button className="low-btn" onClick={() => openUatModal('create')}><Plus size={13}/><span className="btn-label">Create Session</span></button>
          <button className="wide-btn" onClick={() => openUatModal('sessions')}><UserPlus size={13}/><span className="btn-label">Assign User</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">UAT Results &amp; Sign-off</div><div className="card-sub">{liveCard('UAT Results & Sign-off')?.description ?? 'N/A · no persisted UAT decisions are available.'}</div></div></div>
        <div className="kpi-grid" style={{marginTop: "8px"}}>
          <div className="kpi-item"><div className="kpi-val">{liveDetail('UAT Results & Sign-off', 'Approved')}</div><div className="kpi-label">Approved</div></div>
          <div className="kpi-item"><div className="kpi-val">{liveDetail('UAT Results & Sign-off', 'Rejected')}</div><div className="kpi-label">Rejected</div></div>
        </div>
        <div className="prog-list" style={{marginTop: "10px"}}>
          <div className="prog-item"><span>Sign-off progress</span><span>{uatSignoffProgress}</span><div className="prog-bar"><span style={{width: uatProgressWidth}}></span></div></div>
        </div>
        <div style={{marginTop: "10px"}}>
          <div className="signoff-row"><span>Approver</span><span className="tiny">{liveDetail('UAT Results & Sign-off', 'Approver')}</span></div>
          <div className="signoff-row"><span>Decision</span><span>{liveDetail('UAT Results & Sign-off', 'Decision')}</span></div>
          <div className="signoff-row"><span>Recorded at</span><span>{liveDetail('UAT Results & Sign-off', 'Recorded at')}</span></div>
        </div>
        <div className="dual-row">
          <button className="low-btn" onClick={() => openUatModal('sessions')}><Eye size={13}/><span className="btn-label">View Results</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => openUatModal('sessions')}><Send size={13}/><span className="btn-label">Review sign-offs</span></button>
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>End-to-end traceability</span></div>
    <section className="dashboard-grid">
      <article className="card span-12">
        <div className="card-head"><div><div className="card-title">Traceability Matrix</div><div className="card-sub">Independent scope totals; stage-to-stage links are not inferred.</div></div></div>
        <div className="trace-flow">
          <div className="trace-node"><div className="trace-num accent-blue">{liveDetail('Traceability Matrix', 'Requirements')}</div><div className="trace-lbl">Persisted</div><div className="trace-lbl">requirements</div></div>
          <div className="trace-arrow">→</div>
          <div className="trace-node"><div className="trace-num accent-purple">{liveDetail('AI Test Generation', 'Active')}</div><div className="trace-lbl">Active RI</div><div className="trace-lbl">test cases</div></div>
          <div className="trace-arrow">→</div>
          <div className="trace-node"><div className="trace-num" style={{color: "#dde8ff"}}>{liveCard('Automated Execution')?.metric.value ?? 'N/A'}</div><div className="trace-lbl">Automated</div><div className="trace-lbl">executions</div></div>
          <div className="trace-arrow">→</div>
          <div className="trace-node"><div className="trace-num accent-green">{liveDetail('Automated Execution', 'Passed')}</div><div className="trace-lbl">Passed in</div><div className="trace-lbl">latest run</div></div>
          <div className="trace-arrow">→</div>
          <div className="trace-node"><div className="trace-num accent-amber">{liveCard('Open Defects')?.metric.value ?? 'N/A'}</div><div className="trace-lbl">Current open</div><div className="trace-lbl">defects</div></div>
        </div>
        <div className="dual-row" style={{paddingTop: "14px"}}>
          <button className="low-btn" data-api-live-action="true" onClick={() => setTraceabilityReview({scope: executionScope, tab: 'coverage'})}><Network size={13}/><span className="btn-label">Review requirement links</span></button>
          <button className="low-btn" data-api-live-action="true" onClick={() => setTraceabilityReview({scope: executionScope, tab: 'scan'})}><Search size={13}/><span className="btn-label">Review saved gaps</span></button>
          <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13}/><span className="btn-label">Refresh evidence</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => setTraceabilityReview({scope: executionScope, tab: 'coverage'})}><Download size={13}/><span className="btn-label">Export saved traceability</span></button>
        </div>
      </article>
    </section>
    {qaModalOpen && <QATestModal onClose={() => setQaModalOpen(false)} initialTab={qaModalTab} tests={testQueueCases} stats={{
      coverageValue: liveCard('Test Coverage')?.metric.value,
      coverageLabel: liveCard('Test Coverage')?.metric.label,
      assignedCases: liveCard('My Test Queue')?.metric.value,
      pipelineRuns: qualityPipelineRuns,
    }} />}
    {executionEvidenceScope === executionScope && <TestRunHistoryModal
      card={executionCard}
      scopeName={currentProject || currentWorkspace || 'Authorized workspace'}
      loading={!cardSeeds || cardSeeds.status === 'loading'}
      error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
      onRefresh={() => cardSeeds?.refresh()} onClose={closeExecutionEvidence}
    />}
    {generatedCaseReviewScope === executionScope && <GeneratedTestCaseReviewModal
      projectId={currentProjectId}
      workspaceId={currentWorkspaceId}
      onClose={() => setGeneratedCaseReviewScope(null)}
      onChanged={() => cardSeeds?.refresh()}
    />}
    {uatModalOpen && uatModalScope === executionScope && <UATSessionModal
      projectId={uatProjectId}
      initialTab={uatModalTab}
      onClose={() => setUatModalOpen(false)}
      onChanged={() => cardSeeds?.refresh()}
    />}
    {traceabilityReview?.scope === executionScope && <FreshnessCoverageModal initialTab={traceabilityReview.tab} onClose={() => setTraceabilityReview(null)} />}
    {complianceReviewScope === executionScope && <ComplianceEvidenceModal onClose={() => setComplianceReviewScope(null)} />}
    {securityModalOpen && <SecurityModal onClose={() => setSecurityModalOpen(false)} />}
    {scanReportOpen && <SecurityFindingsModal cardTitle="Security Scan Results" onClose={() => setScanReportOpen(false)} />}
    {portfolioModalOpen && <PortfolioModal onClose={() => setPortfolioModalOpen(false)} />}
    {defectModalScope === executionScope && <DefectModal
      onClose={() => setDefectModalScope(null)}
      initialTab={defectModalTab}
      defects={defectCard?.defects}
      projectId={currentProjectId}
      workspaceId={currentWorkspaceId ?? defectCard?.provenance?.workspace_id ?? null}
      metricValue={defectCard?.metric.value ?? 'N/A'}
      description={defectCard?.description}
      scopeName={currentProject || currentWorkspace || 'Selected scope'}
    />}
    {traceModalOpen && <TraceabilityModal onClose={() => setTraceModalOpen(false)} initialTab={traceModalTab} />}
    {acModalOpen && <ACCoverageModal onClose={() => setACModalOpen(false)} initialTab={acModalTab} />}
    {testReviewModalOpen && testReviewScope === executionScope && <TestReviewModal
      projectId={currentProjectId ?? undefined}
      workspaceId={currentWorkspaceId ?? undefined}
      initialTab={testReviewModalTab}
      onClose={() => setTestReviewModalOpen(false)}
      onChanged={() => cardSeeds?.refresh()}
    />}
  </div>
);
};
