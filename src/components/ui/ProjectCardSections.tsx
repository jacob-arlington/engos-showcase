import React, { useCallback, useEffect, useState } from 'react';
import {RISessionHistoryModal,type HistoryMode} from '../modals/RISessionHistoryModal';
import * as Icons from 'lucide-react';
import type { ProjectCardSet } from '../../types';
import { AskRIButton } from './AskRIButton';
import { useCardSeeds } from './ApiSeedSurface';
import { CoverageReportModal } from '../modals/CoverageReportModal';
import { ReleasePipelineModal } from '../modals/ReleasePipelineModal';
import { DefectTrendModal } from '../modals/DefectTrendModal';
import { QAStoryQueueModal } from '../modals/QAStoryQueueModal';
import { StaleTestEvidenceModal } from '../modals/StaleTestEvidenceModal';
import { UATSessionModal } from '../modals/UATSessionModal';
import { SprintQAGateModal } from '../modals/SprintQAGateModal';
import { TestRunHistoryModal } from '../modals/TestRunHistoryModal';
import { BDDExecutionModal } from '../modals/BDDExecutionModal';
import { SBOMAttestationsModal } from '../modals/SBOMAttestationsModal';
import { RiskAssessmentsModal } from '../modals/RiskAssessmentsModal';
import { RiskReductionModal } from '../modals/RiskReductionModal';
import { QualityScoreModal } from '../modals/QualityScoreModal';
import { CIPolicyModal } from '../modals/CIPolicyModal';
import { AutomationBaselineModal } from '../modals/AutomationBaselineModal';
import { AIRecommendationsModal } from '../modals/AIRecommendationsModal';
import { SecurityFindingsModal } from '../modals/SecurityFindingsModal';
import { HandoffSignalsModal } from '../modals/HandoffSignalsModal';
import { ConfidenceScoringModal } from '../modals/ConfidenceScoringModal';
import { DeploymentLogModal } from '../modals/DeploymentLogModal';
import { BDDScenariosModal } from '../modals/BDDScenariosModal';
import { DomainPatternsModal } from '../modals/DomainPatternsModal';
import { BoardSyncModal } from '../modals/BoardSyncModal';
import { ActiveBlockersModal } from '../modals/ActiveBlockersModal';
import { TeamVelocityModal } from '../modals/TeamVelocityModal';
import { SprintEvidenceModal } from '../modals/SprintEvidenceModal';
import { AIModelEvidenceModal } from '../modals/AIModelEvidenceModal';
import { ReleaseReviewModal } from '../release/ReleaseReviewModal';
import { PolicyExceptionsModal } from '../release/PolicyExceptionsModal';
import { GateOverridesModal } from '../release/GateOverridesModal';
import { ProductRoadmapModal } from '../modals/ProductRoadmapModal';
import { EvidenceReportsModal, type EvidenceReportMode } from '../modals/EvidenceReportsModal';
import { GeneratedTestCaseReviewModal } from '../modals/GeneratedTestCaseReviewModal';
import { ComplianceTagsModal } from '../modals/ComplianceTagsModal';
import { ProjectEvidenceInventoryModal } from '../modals/ProjectEvidenceInventoryModal';
import { useAppStore } from '../../store';
import { isSBOMAttestationTitle } from './sbomAttestationEvidence';

const IconMap = Icons as unknown as Record<string, React.ComponentType<{ size?: number; className?: string }>>;
const evidenceDetailCards = ['CI Pipeline Status', 'Flaky Test Register', 'Framework Health', 'Execution Performance'];
const automationReviewCards = ['Script Generation Queue', 'Script Review Queue', 'Automation Coverage', 'Automation Coverage Map'];
const structuralReviewCards = ['AC Test Coverage', 'Test Traceability'];
const aiUsageCards = ['AI Cost Centre', 'AI Budget', 'AI Spend & Budget', 'Usage & Billing'];

interface ProjectCardSectionsProps {
  cardSet: ProjectCardSet | null;
  onAction?: (action: string) => void;
  omitTitles?: readonly string[];
  liveActions?: readonly string[];
}

export const ProjectCardSections: React.FC<ProjectCardSectionsProps> = ({ cardSet, onAction, omitTitles = [], liveActions = [] }) => {
  const [sessionMode,setSessionMode]=useState<HistoryMode|null>(null);
  const closeSessions=useCallback(()=>setSessionMode(null),[]);
  const seedState = useCardSeeds();
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated, activeView } = useAppStore();
  const scope = JSON.stringify([currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated, activeView]);
  const [coverageReport, setCoverageReport] = useState<{ id: string; scope: string } | null>(null);
  const [pipelineReport, setPipelineReport] = useState<{ id: string; scope: string } | null>(null);
  const closePipelineReport = useCallback(() => setPipelineReport(null), []);
  const [defectTrendReport, setDefectTrendReport] = useState<{ id: string; scope: string } | null>(null);
  const closeDefectTrendReport = useCallback(() => setDefectTrendReport(null), []);
  const [qaStoryReport, setQAStoryReport] = useState<{ id: string; scope: string } | null>(null);
  const closeQAStoryReport = useCallback(() => setQAStoryReport(null), []);
  const [staleTestReport, setStaleTestReport] = useState<{ id: string; title: string; scope: string } | null>(null);
  const closeStaleTestReport = useCallback(() => setStaleTestReport(null), []);
  const [uatScope, setUatScope] = useState<string | null>(null);
  const [sprintQAGateScope, setSprintQAGateScope] = useState<string | null>(null);
  const [regressionReport, setRegressionReport] = useState<{id:string; scope:string} | null>(null);
  const closeRegressionReport = useCallback(() => setRegressionReport(null), []);
  const [bddExecutionReport, setBDDExecutionReport] = useState<{id:string; scope:string} | null>(null);
  const closeBDDExecutionReport = useCallback(() => setBDDExecutionReport(null), []);
  const [blockerReport, setBlockerReport] = useState<{ id: string; scope: string } | null>(null);
  const [sprintReport, setSprintReport] = useState<{ id: string; scope: string } | null>(null);
  const [capacityReport, setCapacityReport] = useState<{ id: string; title: string; scope: string } | null>(null);
  const [velocityReport, setVelocityReport] = useState<{ id: string; scope: string } | null>(null);
  const closeVelocityReport = useCallback(() => setVelocityReport(null), []);
  const [deliveryReportScope, setDeliveryReportScope] = useState<string | null>(null);
  const closeDeliveryReport = useCallback(() => setDeliveryReportScope(null), []);
  const [aiUsageScope, setAiUsageScope] = useState<string | null>(null);
  const closeAiUsage = useCallback(() => setAiUsageScope(null), []);
  const closeBlockerReport = useCallback(() => setBlockerReport(null), []);
  const [scriptReviewScope, setScriptReviewScope] = useState<string | null>(null);
  const [sbomReport, setSbomReport] = useState<{ id: string; title: string } | null>(null);
  const closeSbomReport = useCallback(() => setSbomReport(null), []);
  const sbomCard = seedState?.status === 'ready' && sbomReport ? seedState.cards[sbomReport.id] ?? seedState.cardsByTitle[sbomReport.title] : undefined;
  const [securityReport, setSecurityReport] = useState<'Static Analysis' | 'Security Findings' | 'Policy Violations' | null>(null);
  const [deploymentLog, setDeploymentLog] = useState(false);
  const [handoffsOpen, setHandoffsOpen] = useState(false);
  const [complianceOpen, setComplianceOpen] = useState(false);
  const [confidenceOpen,setConfidenceOpen]=useState(false);
  const [riskOpen,setRiskOpen]=useState(false);
  const [strategicRiskOpen,setStrategicRiskOpen]=useState(false);
  const closeStrategicRisk=useCallback(()=>setStrategicRiskOpen(false),[]);
  const [riskReductionOpen,setRiskReductionOpen]=useState(false);
  const closeRiskReduction=useCallback(()=>setRiskReductionOpen(false),[]);
  const [qualityOpen,setQualityOpen]=useState(false);
  const [ciPolicyOpen,setCIPolicyOpen]=useState(false);
  const [baselineOpen,setBaselineOpen]=useState(false);
  const closeBaseline=useCallback(()=>setBaselineOpen(false),[]);
  const closeCIPolicy=useCallback(()=>setCIPolicyOpen(false),[]);
  const closeQuality=useCallback(()=>setQualityOpen(false),[]);
  const [recommendationsOpen,setRecommendationsOpen]=useState(false);
  const closeRecommendations=useCallback(()=>setRecommendationsOpen(false),[]);
  const closeRisk=useCallback(()=>setRiskOpen(false),[]);
  const closeConfidence=useCallback(()=>setConfidenceOpen(false),[]);
  const closeHandoffs = useCallback(() => setHandoffsOpen(false), []);
  const [bddTab, setBddTab] = useState<'scenarios' | 'generate' | null>(null);
  const [patternTab, setPatternTab] = useState<'patterns' | 'train' | null>(null);
  const [boardTab, setBoardTab] = useState<'pending' | 'connection' | 'history' | null>(null);
  const [releaseReviewOpen, setReleaseReviewOpen] = useState(false);
  const [policyExceptionsOpen, setPolicyExceptionsOpen] = useState(false);
  const [waiverTab,setWaiverTab]=useState<'requests'|'active'|'policy'|null>(null);
  const [roadmapOpen, setRoadmapOpen] = useState(false);
  const [evidenceReportMode,setEvidenceReportMode]=useState<EvidenceReportMode|null>(null);
  const [evidenceInventoryOpen,setEvidenceInventoryOpen]=useState(false);
  const closeEvidenceInventory=useCallback(()=>setEvidenceInventoryOpen(false),[]);
  const closeEvidenceReports=useCallback(()=>setEvidenceReportMode(null),[]);
  const closeDeploymentLog = useCallback(() => setDeploymentLog(false), []);
  const closeSecurityReport = useCallback(() => setSecurityReport(null), []);
  const closeCoverageReport = useCallback(() => setCoverageReport(null), []);
  useEffect(() => { setCoverageReport(null); setPipelineReport(null); setDefectTrendReport(null); setQAStoryReport(null); setStaleTestReport(null); setUatScope(null); setSprintQAGateScope(null); setRegressionReport(null); setBDDExecutionReport(null); setBlockerReport(null); setSprintReport(null); setCapacityReport(null); setVelocityReport(null); setDeliveryReportScope(null); setAiUsageScope(null); setScriptReviewScope(null); setSecurityReport(null); setDeploymentLog(false); }, [scope]);
  const candidate = seedState?.status === 'ready' && coverageReport ? seedState.cards[coverageReport.id] ?? seedState.cardsByTitle['Test Coverage'] : undefined;
  const coverageCard = candidate?.title === 'Test Coverage' && (currentProjectId
    ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.workspace_id === currentWorkspaceId)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  const pipelineCandidate = seedState?.status === 'ready' && pipelineReport ? seedState.cards[pipelineReport.id] ?? seedState.cardsByTitle['Pipeline Run Status'] : undefined;
  const pipelineCard = pipelineCandidate?.title === 'Pipeline Run Status' && (currentProjectId
    ? pipelineCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && pipelineCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || pipelineCandidate.provenance?.workspace_id === currentWorkspaceId) ? pipelineCandidate : undefined;
  const blockerCandidate = seedState?.status === 'ready' && blockerReport ? seedState.cards[blockerReport.id] : undefined;
  const blockerCard = blockerCandidate?.title === 'Active Blockers' && (currentProjectId
    ? blockerCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && blockerCandidate.provenance?.workspace_id === currentWorkspaceId)
    && (!currentWorkspaceId || blockerCandidate.provenance?.workspace_id === currentWorkspaceId) ? blockerCandidate : undefined;
  const scopedSprintCard = (title: string, id?: string) => {
    const card = seedState?.status === 'ready' ? (id ? seedState.cards[id] : seedState.cardsByTitle[title]) : undefined;
    return card?.title === title && (currentProjectId ? card.provenance?.project_id === currentProjectId
      : currentWorkspaceId && card.provenance?.project_id == null)
      && (!currentWorkspaceId || card.provenance?.workspace_id === currentWorkspaceId) ? card : undefined;
  };
  if (!cardSet) return null;
  const omittedTitles = new Set(omitTitles.map((title) => title.trim().toLocaleLowerCase()));
  const normalizedCardSet: ProjectCardSet = {
    ...cardSet,
    sections: cardSet.sections.map((section) => ({
      ...section,
      cards: section.cards.filter((card) => !omittedTitles.has(card.title.trim().toLocaleLowerCase())).map((card) => {
        const seed = seedState?.status === 'ready' ? seedState.cards[card.id] ?? seedState.cardsByTitle[card.title] : undefined;
        const unavailable = seedState?.status === 'error' ? 'Live metric unavailable' : 'N/A';
        const liveDescription = seed?.description ?? unavailable;
        return {
          ...card,
          actions: card.title === 'Test Coverage' ? [{label:'Coverage Report',icon:'BarChart3'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'Self-Healing Activity' ? [] : card.title === 'Digital Transformation' ? [{label:'Review transformation initiatives',icon:'Map'}] : card.title === 'Sprint Health' ? [{label:'Review sprint evidence',icon:'Activity'}] : card.title === 'Compliance Tags' ? [{label:'View configured frameworks',icon:'ShieldCheck',onClick:'compliance-tags-audit'}] : card.title === 'Channel Monitoring' ? [{label:'View Slack activity',icon:'MessageSquare',onClick:'channel-monitor-feed'}] : card.title === 'Story Inbox' ? [{label:'Review saved requirements',icon:'FileText',onClick:'ba-story-inbox--triage'}] : ['AC Generator','AC Review Queue'].includes(card.title) ? [{label:'Review saved criteria',icon:'FileText',onClick:card.title === 'AC Generator' ? 'ac-generator-review' : 'ba-ac-review--review-all'}] : structuralReviewCards.includes(card.title) ? [{label:'Review saved requirement links',icon:'Link2',onClick:card.title === 'AC Test Coverage' ? 'qa-ac-map' : 'qa-trace'}] : automationReviewCards.includes(card.title) ? [{label:card.title === 'Script Generation Queue' ? 'Review generation jobs' : card.title === 'Script Review Queue' ? 'Review scripts' : 'Review automation evidence',icon:'FileCode'}] : evidenceDetailCards.includes(card.title) ? [{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'AI Recommendations' ? [{label:'Review suggestions',icon:'List'}] : card.title === 'Strategic Risk Assessment' ? [{label:'Strategic risk register',icon:'FileText'}] : card.title === 'Risk Reduction' ? [{label:'Mitigation outcomes',icon:'Shield'}] : card.title === 'Quality Score' ? [{label:'Quality score evidence',icon:'BarChart2'}] : card.title === 'Risk Assessment' ? [{label:'Risk register',icon:'FileText'}] : card.title === 'Policy Compliance Score' ? [{label:'Review CI policy',icon:'ShieldCheck'}] : card.title === 'Automation Impact' ? [{label:'Review automation baseline',icon:'Timer'}] : isSBOMAttestationTitle(card.title) ? [{label:'Review SBOM attestations',icon:'PackageCheck'}] : card.title === 'Confidence Scoring' ? [{label:'Evidence rubric',icon:'BarChart2'}] : card.title === 'Handoff Signals' ? [{ label: 'QA handoff reviews', icon: 'Send' }] : card.title === 'Policy Exceptions' ? [{ label: 'Policy exceptions', icon: 'FileWarning' }] : card.title === 'Release Review' ? [{ label: 'Post-release reviews', icon: 'BookOpen' }] : card.actions,
          subtitle: card.subtitle ? liveDescription : card.subtitle,
          metric: card.metric ? {
            ...card.metric,
            value: seed?.metric.value ?? 'N/A',
            label: seed?.metric.label ?? unavailable,
            color: undefined,
          } : card.metric,
          description: card.description ? liveDescription : card.description,
          statusLine: card.statusLine ? seed?.status_line ?? unavailable : card.statusLine,
          extraRows: seed?.details ?? [],
          highlightBox: undefined,
        };
      }),
    })).filter((section) => section.cards.length > 0),
  };

  return (
    <>
      {normalizedCardSet.sections.map((section) => (
        <section key={section.id} className="dashboard-grid">
          {section.title && <div className="section-lbl"><span>{section.title}</span></div>}
          {section.cards.map((card) => (
            <article key={card.id} data-card-id={card.id} className={`card span-${card.span || 4}`}>
              <div className="card-head">
                <div>
                  <div className="card-title">{card.title}</div>
                  {card.subtitle && <div className="card-sub">{card.subtitle}</div>}
                </div>
                <span className={`mini-icon ${card.iconColor || ''}`}>
                  {React.createElement(IconMap[card.icon] || Icons.Sparkles, { size: 13 })}
                </span>
              </div>
              {card.metric && (
                <div className="metric-row" style={{ marginTop: '8px' }}>
                <div className="metric-main" style={card.metric.color ? { color: card.metric.color } : {}}>
                    {card.metric.value}
                  </div>
                  <div className="metric-fade">{card.metric.label}</div>
                </div>
              )}
              {card.description && (
                <div className="tiny" style={{ marginTop: '8px', lineHeight: '1.6' }}>
                  {card.description}
                </div>
              )}
              {card.statusLine && <div className="status-line" style={{ marginTop: '8px' }}>{card.statusLine}</div>}
              {card.highlightBox && (
                <div
                  className="push-box"
                  style={{
                    marginTop: '10px',
                    background: `rgba(${card.highlightBox.color === 'amber' ? '211,163,79' : card.highlightBox.color === 'red' ? '229,108,115' : card.highlightBox.color === 'green' ? '108,180,140' : '108,140,200'},0.06)`,
                    borderColor: `rgba(${card.highlightBox.color === 'amber' ? '211,163,79' : card.highlightBox.color === 'red' ? '229,108,115' : card.highlightBox.color === 'green' ? '108,180,140' : '108,140,200'},0.14)`,
                  }}
                >
                  <span className={`accent-${card.highlightBox.color}`}>{card.highlightBox.text}</span>
                </div>
              )}
              {card.extraRows && card.extraRows.map((row, i) => (
                <div className="line-item" key={i} style={i === 0 ? { marginTop: '8px' } : {}}>
                  <span>{row.label}</span>
                  <span>{row.value}</span>
                </div>
              ))}
              <div className="btn-row">
                {(['Evidence Coverage','Unlinked Evidence','Review & Audit Coverage'].includes(card.title) ? [{label:'Review project evidence',icon:'Eye'}] : ['Stale Test Register', 'Stale Tests'].includes(card.title) ? [{label:'Review stale tests',icon:'Eye'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'BDD Execution Status' ? [{label:'Review BDD execution',icon:'ClipboardCheck'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'Regression Suites' ? [{label:'Review regression results',icon:'ClipboardCheck'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'Sprint QA Gate' ? [{label:'Review sprint QA evidence',icon:'ShieldCheck'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'UAT Sign-off Status' ? [{label:'Review UAT sessions',icon:'Users'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'Stories in QA' ? [{label:'Review QA stories',icon:'ListChecks'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'Defect Trend' ? [{label:'Review defect trend',icon:'BarChart3'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'Pipeline Run Status' ? [{label:'Review pipeline evidence',icon:'Activity'},{label:'Refresh evidence',icon:'RefreshCw'}] : card.title === 'Velocity Trends' ? [{label:'Review velocity history',icon:'BarChart3'}] : card.title === 'Squad Capacity' || card.title === 'Engineer Allocation' ? [{label:'Review capacity and allocation',icon:'Users'}] : card.actions)?.filter((_action, index) => card.title !== 'Product Roadmap' || index === 0).map((action, i) => {
                  const evidenceInventoryAction = ['Evidence Coverage','Unlinked Evidence','Review & Audit Coverage'].includes(card.title) && action.label === 'Review project evidence';
                  const evidenceRefreshAction = evidenceDetailCards.includes(card.title) || (['Test Coverage', 'Pipeline Run Status', 'Defect Trend', 'Stories in QA', 'Stale Test Register', 'Stale Tests', 'UAT Sign-off Status', 'Sprint QA Gate', 'Regression Suites', 'BDD Execution Status'].includes(card.title) && action.label === 'Refresh evidence');
                  const bddExecutionAction = card.title === 'BDD Execution Status' && action.label === 'Review BDD execution';
                  const regressionAction = card.title === 'Regression Suites' && action.label === 'Review regression results';
                  const sprintQAGateAction = card.title === 'Sprint QA Gate' && action.label === 'Review sprint QA evidence';
                  const uatAction = card.title === 'UAT Sign-off Status' && action.label === 'Review UAT sessions';
                  const staleTestAction = ['Stale Test Register', 'Stale Tests'].includes(card.title) && action.label === 'Review stale tests';
                  const qaStoryAction = card.title === 'Stories in QA' && action.label === 'Review QA stories';
                  const defectTrendAction = card.title === 'Defect Trend' && action.label === 'Review defect trend';
                  const pipelineAction = card.title === 'Pipeline Run Status' && action.label === 'Review pipeline evidence';
                  const blockerAction = card.title === 'Active Blockers' && action.label === 'Blocker Board';
                  const sprintAction = card.title === 'Sprint Health' && action.label === 'Review sprint evidence';
                  const capacityAction = ['Squad Capacity', 'Engineer Allocation'].includes(card.title);
                  const velocityAction = card.title === 'Velocity Trends';
                  const scriptReviewAction = automationReviewCards.includes(card.title);
                  const coverageAction = card.title === 'Test Coverage' && action.label === 'Coverage Report';
                  const sbomAction = isSBOMAttestationTitle(card.title);
                  const securityAction = card.title === 'Static Analysis' && action.label === 'Analysis Report'
                    || card.title === 'Security Findings' && action.label === 'View Issues'
                    || card.title === 'Policy Violations';
                  const deploymentAction = card.title === 'Recent Deployments' && action.label === 'Deployment Log'
                    || card.title === 'Deployment Success' && action.label === 'Deployment Logs';
                  const bddAction = card.title === 'BDD Scenarios' && ['Browse', 'Generate'].includes(action.label);
                  const retrospectiveAction = card.title === 'Release Review' || action.label === 'Post-Release Review';
                  const policyExceptionAction = card.title === 'Policy Exceptions';
                  const waiverAction = ['Gate Override Log','Override Signal Log'].includes(card.title);
                  const handoffAction = card.title === 'Handoff Signals';
                  const confidenceAction = card.title === 'Confidence Scoring';
                  const riskAction = card.title === 'Risk Assessment';
                  const strategicRiskAction = card.title === 'Strategic Risk Assessment';
                  const riskReductionAction = card.title === 'Risk Reduction';
                  const qualityAction = card.title === 'Quality Score';
                  const ciPolicyAction = card.title === 'Policy Compliance Score';
                  const baselineAction = card.title === 'Automation Impact';
                  const recommendationsAction = card.title === 'AI Recommendations';
                  const roadmapAction = ['Product Roadmap','Digital Transformation'].includes(card.title);
                  const complianceAction = card.title === 'Compliance Tags';
                  const evidenceReportAction=['Executive Summary','Board Report'].includes(card.title);
                  const sessionAction=['Active Sessions','Session History'].includes(card.title)&&!/fleet/i.test(action.label);
                  const sessionLearningAction=card.title === 'Session Learning';
                  const patternAction = card.title === 'Domain Patterns' && ['domain-patterns-browse', 'domain-patterns-train', 'domain-patterns-validate'].includes(action.onClick || '');
                  const boardKey = action.onClick || `${card.id}--${action.label.toLowerCase().replace(/\s+/g, '-')}`;
                  const boardAction = ['board-sync','board-sync-connection','board-sync-history','ba-push-to-board--sync-all','ba-push-to-board--configure','ba-board-sync--test-connection','ba-board-sync--sync-logs'].includes(boardKey);
                  const boardSection = /history|sync-logs/.test(boardKey) ? 'history' : /connection|configure/.test(boardKey) ? 'connection' : 'pending';
                  const actionLabel = bddAction ? action.label === 'Generate' ? 'Review generation source' : 'Review saved scenarios' : sessionLearningAction ? action.onClick === 'session-learning-history' ? 'View saved RI sessions' : 'Review saved rule proposals' : card.title === 'Policy Violations' ? 'Review imported findings' : roadmapAction ? 'Product roadmap' : boardAction ? boardSection==='history'?'Import history':boardSection==='connection'?'Connections':'Publishing availability' : patternAction && action.onClick === 'domain-patterns-train' ? 'Review extraction sources' : patternAction && action.onClick === 'domain-patterns-validate' ? 'Review saved status' : action.label;
                  return (
                  <button
                    key={i}
                    className="low-btn"
                    title={retrospectiveAction ? 'Post-release reviews' : actionLabel}
                    aria-label={retrospectiveAction ? 'Post-release reviews' : actionLabel}
                    data-api-live-action={evidenceInventoryAction || bddExecutionAction || regressionAction || sprintQAGateAction || uatAction || staleTestAction || qaStoryAction || defectTrendAction || pipelineAction || velocityAction || capacityAction || sprintAction || blockerAction || sessionLearningAction || complianceAction || scriptReviewAction || evidenceRefreshAction || recommendationsAction || strategicRiskAction || riskReductionAction || qualityAction || ciPolicyAction || baselineAction || riskAction || sbomAction || waiverAction || confidenceAction || handoffAction || sessionAction || evidenceReportAction || roadmapAction || policyExceptionAction || retrospectiveAction || coverageAction || securityAction || deploymentAction || bddAction || patternAction || boardAction || action.onClick && liveActions.includes(action.onClick) ? 'true' : undefined}
                    onClick={() => {
                      if (evidenceInventoryAction) { setEvidenceInventoryOpen(true); return; }
                      if (scriptReviewAction) { setScriptReviewScope(scope); return; }
                      if (evidenceRefreshAction) { seedState?.refresh(); return; }
                      if (sprintQAGateAction) { setSprintQAGateScope(scope); return; }
                      if (regressionAction) { setRegressionReport({id:card.id,scope}); return; }
                      if (bddExecutionAction) { setBDDExecutionReport({id:card.id,scope}); return; }
                      if (uatAction) { setUatScope(scope); return; }
                      if (sbomAction) { setSbomReport({ id: card.id, title: card.title }); return; }
                      if(waiverAction){setWaiverTab(/policy/i.test(action.label)?'policy':/revoke|active/i.test(action.label)?'active':'requests');return;}
                      if(sessionLearningAction){if(action.onClick==='session-learning-history')setSessionMode('history');else setPatternTab('patterns');return;}
                      if(sessionAction){setSessionMode(/audit/i.test(action.label)?'audit':/analytics|summary/i.test(action.label)?'summary':card.title==='Active Sessions'&&!/history/i.test(action.label)?'active':'history');return;}
                      if(evidenceReportAction){setEvidenceReportMode(/schedule/i.test(action.label)?'schedule':/generate|pdf/i.test(action.label)?'generate':'reports');return;}
                      if (retrospectiveAction) { setReleaseReviewOpen(true); return; }
                      if (policyExceptionAction) { setPolicyExceptionsOpen(true); return; }
                      if (handoffAction) { setHandoffsOpen(true); return; }
                      if (confidenceAction) { setConfidenceOpen(true); return; }
                      if (riskAction) { setRiskOpen(true); return; }
                      if (strategicRiskAction) { setStrategicRiskOpen(true); return; }
                      if (riskReductionAction) { setRiskReductionOpen(true); return; }
                      if (qualityAction) { setQualityOpen(true); return; }
                      if (ciPolicyAction) { setCIPolicyOpen(true); return; }
                      if (baselineAction) { setBaselineOpen(true); return; }
                      if (recommendationsAction) { setRecommendationsOpen(true); return; }
                      if (roadmapAction) { setRoadmapOpen(true); return; }
                      if (complianceAction) { setComplianceOpen(true); return; }
                      if (coverageAction) { setCoverageReport({ id: card.id, scope }); return; }
                      if (pipelineAction) { setPipelineReport({ id: card.id, scope }); return; }
                      if (defectTrendAction) { setDefectTrendReport({ id: card.id, scope }); return; }
                      if (qaStoryAction) { setQAStoryReport({ id: card.id, scope }); return; }
                      if (staleTestAction) { setStaleTestReport({ id: card.id, title: card.title, scope }); return; }
                      if (sprintAction) { setSprintReport({ id: card.id, scope }); return; }
                      if (capacityAction) { setCapacityReport({ id: card.id, title: card.title, scope }); return; }
                      if (velocityAction) { setVelocityReport({ id: card.id, scope }); return; }
                      if (blockerAction) { setBlockerReport({ id: card.id, scope }); return; }
                      if (securityAction) { setSecurityReport(card.title as 'Static Analysis' | 'Security Findings' | 'Policy Violations'); return; }
                      if (deploymentAction) { setDeploymentLog(true); return; }
                      if (bddAction) { setBddTab(action.label === 'Generate' ? 'generate' : 'scenarios'); return; }
                      if (patternAction) { setPatternTab(action.onClick === 'domain-patterns-train' ? 'train' : 'patterns'); return; }
                      if (boardAction) { setBoardTab(boardSection); return; }
                      const key = action.onClick || `${card.id}--${action.label.toLowerCase().replace(/\s+/g, '-')}`;
                      onAction?.(key);
                    }}
                  >
                    {React.createElement(IconMap[action.icon] || Icons.Sparkles, { size: 13 })}
                    <span className="btn-label">{retrospectiveAction ? 'Post-release reviews' : actionLabel}</span>
                  </button>
                );
                })}
                {card.title === 'Delivery Status' && <button className="low-btn" data-api-live-action="true"
                  onClick={() => setDeliveryReportScope(scope)}><Icons.Link2 size={13} /> <span className="btn-label">Review sprint releases</span></button>}
                {aiUsageCards.includes(card.title) && <button className="low-btn" data-api-live-action="true"
                  onClick={() => setAiUsageScope(scope)}><Icons.BarChart3 size={13} /> <span className="btn-label">Review AI usage</span></button>}
                <AskRIButton
                  title={card.title}
                  cardId={card.id}
                  subtitle={card.subtitle}
                  metric={card.metric ? `${card.metric.value} ${card.metric.label}` : undefined}
                  context={card.description || card.statusLine}
                />
              </div>
            </article>
          ))}
        </section>
      ))}
      {coverageReport?.scope === scope && <CoverageReportModal card={coverageCard}
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={closeCoverageReport} />}
      {pipelineReport?.scope === scope && <ReleasePipelineModal title="Pipeline run evidence" card={pipelineCard}
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={closePipelineReport} />}
      {defectTrendReport?.scope === scope && <DefectTrendModal card={scopedSprintCard('Defect Trend', defectTrendReport.id)}
        scopeName={currentProject || currentWorkspace || 'Selected scope'} loading={!seedState || seedState.status === 'loading'}
        error={seedState?.status === 'error' ? seedState.message : undefined} onRefresh={() => seedState?.refresh()} onClose={closeDefectTrendReport} />}
      {qaStoryReport?.scope === scope && <QAStoryQueueModal card={scopedSprintCard('Stories in QA', qaStoryReport.id)}
        scopeName={currentProject || currentWorkspace || 'Selected scope'} loading={!seedState || seedState.status === 'loading'}
        error={seedState?.status === 'error' ? seedState.message : undefined} onRefresh={() => seedState?.refresh()} onClose={closeQAStoryReport} />}
      {uatScope === scope && <UATSessionModal projectId={currentProjectId ?? undefined} initialTab="sessions"
        onClose={() => setUatScope(null)} onChanged={() => seedState?.refresh()} />}
      {sprintQAGateScope === scope && <SprintQAGateModal projectId={currentProjectId}
        onClose={() => setSprintQAGateScope(null)} onChanged={() => seedState?.refresh()} />}
      {regressionReport?.scope === scope && <TestRunHistoryModal mode="regression" card={scopedSprintCard('Regression Suites', regressionReport.id)}
        scopeName={currentProject || currentWorkspace || 'Selected scope'} loading={!seedState || seedState.status === 'loading'}
        error={seedState?.status === 'error' ? seedState.message : undefined} onRefresh={() => seedState?.refresh()} onClose={closeRegressionReport} />}
      {bddExecutionReport?.scope === scope && <BDDExecutionModal projectId={currentProjectId} card={scopedSprintCard('BDD Execution Status', bddExecutionReport.id)}
        scopeName={currentProject || currentWorkspace || 'Selected scope'} loading={!seedState || seedState.status === 'loading'}
        error={seedState?.status === 'error' ? seedState.message : undefined} onRefresh={() => seedState?.refresh()} onClose={closeBDDExecutionReport} />}
      {staleTestReport?.scope === scope && <StaleTestEvidenceModal card={scopedSprintCard(staleTestReport.title, staleTestReport.id)}
        scopeName={currentProject || currentWorkspace || 'Selected scope'} projectId={currentProjectId} workspaceId={currentWorkspaceId} loading={!seedState || seedState.status === 'loading'}
        error={seedState?.status === 'error' ? seedState.message : undefined} onRefresh={() => seedState?.refresh()} onClose={closeStaleTestReport} />}
      {blockerReport?.scope === scope && <ActiveBlockersModal card={blockerCard}
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={closeBlockerReport} />}
      {sprintReport?.scope === scope && <TeamVelocityModal initialTab="sprint"
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        sprint={scopedSprintCard('Sprint Health', sprintReport.id)} velocity={scopedSprintCard('Team Velocity')}
        progress={scopedSprintCard('Sprint Progress')} capacity={scopedSprintCard('Team Capacity')} allocation={scopedSprintCard('Engineer Allocation')}
        suggestions={scopedSprintCard('AI Suggestions')}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={() => setSprintReport(null)} />}
      {capacityReport?.scope === scope && <TeamVelocityModal initialTab="capacity"
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        sprint={scopedSprintCard('Sprint Health')} velocity={scopedSprintCard('Team Velocity')}
        progress={scopedSprintCard('Sprint Progress')}
        capacity={capacityReport.title === 'Squad Capacity' ? scopedSprintCard('Squad Capacity', capacityReport.id) : scopedSprintCard('Team Capacity')}
        allocation={capacityReport.title === 'Engineer Allocation' ? scopedSprintCard('Engineer Allocation', capacityReport.id) : scopedSprintCard('Engineer Allocation')}
        suggestions={scopedSprintCard('AI Suggestions')}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={() => setCapacityReport(null)} />}
      {velocityReport?.scope === scope && <SprintEvidenceModal mode="velocity"
        card={scopedSprintCard('Velocity Trends', velocityReport.id)} projectId={currentProjectId}
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={closeVelocityReport} />}
      {deliveryReportScope === scope && <SprintEvidenceModal mode="current"
        card={scopedSprintCard('Sprint / Release Orchestration')} projectId={currentProjectId}
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={closeDeliveryReport} />}
      {aiUsageScope === scope && <AIModelEvidenceModal initialTab="usage"
        route={scopedSprintCard('AI Model Route')} usage={scopedSprintCard('Usage & Billing')}
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={closeAiUsage} />}
      {scriptReviewScope === scope && <GeneratedTestCaseReviewModal initialTab="automation" projectId={currentProjectId} workspaceId={currentWorkspaceId}
        onClose={() => setScriptReviewScope(null)} onChanged={() => seedState?.refresh()} />}
      {sbomReport && <SBOMAttestationsModal card={sbomCard}
        loading={!seedState || seedState.status === 'loading'} error={seedState?.status === 'error' ? seedState.message : undefined}
        onRefresh={() => seedState?.refresh()} onClose={closeSbomReport} />}
      {sessionMode&&<RISessionHistoryModal initialMode={sessionMode} onClose={closeSessions}/>}
      {securityReport && <SecurityFindingsModal cardTitle={securityReport} onClose={closeSecurityReport} />}
      {deploymentLog && <DeploymentLogModal onClose={closeDeploymentLog} />}
      {handoffsOpen && <HandoffSignalsModal onClose={closeHandoffs} />}
      {complianceOpen && <ComplianceTagsModal onClose={() => setComplianceOpen(false)} />}
      {confidenceOpen && <ConfidenceScoringModal onClose={closeConfidence} />}
      {riskOpen && <RiskAssessmentsModal onClose={closeRisk} />}
      {strategicRiskOpen && <RiskAssessmentsModal onClose={closeStrategicRisk} domain="strategic" />}
      {riskReductionOpen && <RiskReductionModal onClose={closeRiskReduction} onOpenRegister={()=>{setRiskReductionOpen(false);setRiskOpen(true);}} />}
      {qualityOpen && <QualityScoreModal onClose={closeQuality} />}
      {ciPolicyOpen && <CIPolicyModal onClose={closeCIPolicy} />}
      {baselineOpen && <AutomationBaselineModal onClose={closeBaseline} />}
      {recommendationsOpen && <AIRecommendationsModal onClose={closeRecommendations} />}
      {bddTab && <BDDScenariosModal initialTab={bddTab} onClose={() => setBddTab(null)} />}
      {patternTab && <DomainPatternsModal initialTab={patternTab} onClose={() => setPatternTab(null)} />}
      {boardTab && <BoardSyncModal initialTab={boardTab} onClose={() => setBoardTab(null)} />}
      {releaseReviewOpen && <ReleaseReviewModal onClose={() => setReleaseReviewOpen(false)} />}
      {policyExceptionsOpen && <PolicyExceptionsModal onClose={() => setPolicyExceptionsOpen(false)} />}
      {waiverTab && <GateOverridesModal initialTab={waiverTab} onClose={()=>setWaiverTab(null)}/>}
      {roadmapOpen && <ProductRoadmapModal onClose={() => setRoadmapOpen(false)} />}
      {evidenceReportMode&&<EvidenceReportsModal initialMode={evidenceReportMode} onClose={closeEvidenceReports}/>}
      {evidenceInventoryOpen&&<ProjectEvidenceInventoryModal onClose={closeEvidenceInventory}/>}
    </>
  );
};
