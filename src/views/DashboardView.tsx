import React, { useCallback, useState, useEffect } from 'react';
import { Activity, AlertTriangle, ArrowRight, BarChart2, BarChart3, BookOpen, Bot, Brain, BrainCircuit, Briefcase, Bug, Calendar, CheckCircle, CheckSquare, Clock, Download, Eye, FileCode, FileText, FolderOpen, GitBranch, GitCommitHorizontal, GitPullRequest, Inbox, Layers, Link2, ListChecks, ListFilter, Mail, Map, Mic, Network, Play, RefreshCw, RotateCcw, RotateCw, Scroll, ScrollText, Send, Settings, Share2, Shield, ShieldCheck, Shuffle, Sparkles, Target, TrendingUp, Upload, UserCheck, UserPlus, Users, Wand2, Wrench, Zap } from 'lucide-react';
import { useAppStore } from '../store';
import type { ProjectCardSet, ViewId } from '../types';
import { getProjectCards } from '../data/projectCards';
import { StakeholderSignoffModal } from '../components/modals/StakeholderSignoffModal';
import { AskRIButton } from '../components/ui/AskRIButton';
import { useCardSeeds, useRegisterPullRequestEvidence } from '../components/ui/ApiSeedSurface';
import type { SeedCard } from '../components/ui/ApiSeedSurface';
import { SparklineChart } from '../components/ui/SparklineChart';
import { AgentFleetModal } from '../components/ri/AgentFleetModal';
import type { FleetTab } from '../components/ri/AgentFleetModal';
import { GovernanceGatesModal } from '../components/ri/GovernanceGatesModal';
import type { GovernanceTab } from '../components/ri/GovernanceGatesModal';
import { CodeDeliveryModal } from '../components/ri/CodeDeliveryModal';
import type { CodeDeliveryTab } from '../components/ri/CodeDeliveryModal';
import { HandoffDeliveryModal } from '../components/ri/HandoffDeliveryModal';
import type { HandoffTab } from '../components/ri/HandoffDeliveryModal';
import { DevStatusModal } from '../components/ri/DevStatusModal';
import type { DevStatusTab } from '../components/ri/DevStatusModal';
import { GovernanceHandoffModal } from '../components/ri/GovernanceHandoffModal';
import { PolicyViolationsModal } from '../components/modals/PolicyViolationsModal';
import type { GovernanceHandoffTab } from '../components/ri/GovernanceHandoffModal';
import {
  BAStoryModal,
  BACompletenessModal,
  BAConflictModal,
  QATestModal,
  ReleasePipelineModal,
  TeamVelocityModal,
  SecurityModal,
  PortfolioModal,
  PlatformModal,
  ACGeneratorModal,
  KnowledgeBaseModal,
  StakeholderModal,
} from '../components/modals';
import { EnhancementQueueModal } from '../components/modals/EnhancementQueueModal';
import { ComplianceTagsModal } from '../components/modals/ComplianceTagsModal';
import { NewStoryModal } from '../components/modals/NewStoryModal';
import type { ImportedRIDraft } from '../components/modals/NewStoryModal';
import { StoryInboxItemsModal } from '../components/modals/StoryInboxItemsModal';
import { BDDScenariosModal } from '../components/modals/BDDScenariosModal';
import { BoardSyncModal } from '../components/modals/BoardSyncModal';
import { MeetingIntelligenceModal } from '../components/modals/MeetingIntelligenceModal';
import { FreshnessCoverageModal } from '../components/modals/FreshnessCoverageModal';
import { ChannelMonitoringModal } from '../components/modals/ChannelMonitoringModal';
import { DependencyGraphModal } from '../components/modals/DependencyGraphModal';
import { DomainPatternsModal } from '../components/modals/DomainPatternsModal';
import { DefectModal } from '../components/modals/DefectModal';
import { DefectTrendModal } from '../components/modals/DefectTrendModal';
import { TraceabilityModal } from '../components/modals/TraceabilityModal';
import { ACCoverageModal } from '../components/modals/ACCoverageModal';
import { WorkspaceMembersDialog } from '../components/admin/WorkspaceMembersDialog';
import { CodeReviewQueueModal } from '../components/modals/CodeReviewQueueModal';
import type { PullRequestEvidence } from '../components/modals/CodeReviewQueueModal';
import { BranchVersionHealthModal } from '../components/modals/BranchVersionHealthModal';
import { GeneratedTestCaseReviewModal } from '../components/modals/GeneratedTestCaseReviewModal';
import { TestRunHistoryModal } from '../components/modals/TestRunHistoryModal';
import { EvidenceReportsModal } from '../components/modals/EvidenceReportsModal';
import { CycleTimeEvidenceModal } from '../components/modals/CycleTimeEvidenceModal';
import { AIModelEvidenceModal } from '../components/modals/AIModelEvidenceModal';
import { SprintQAGateModal } from '../components/modals/SprintQAGateModal';
import { UpcomingEvidenceModal } from '../components/modals/UpcomingEvidenceModal';
import { ReleaseGovernanceModal } from '../components/release/ReleaseGovernanceModal';
import type { TeamVelocityTab } from '../components/modals/TeamVelocityModal';
import { normalizeActionKey } from '../utils/normalizeActionKey';
import './views.css';
import './components.css';

const NotificationCard: React.FC<{card?: SeedCard}> = ({card}) => <article className="card span-6">
  <div className="card-head"><div><div className="card-title">Notifications</div><div className="card-sub">{card?.description ?? 'Notification delivery is not connected.'}</div></div></div>
  <div className="metric-row"><div className="metric-main">{card?.metric.value ?? 'N/A'}</div><div className="metric-fade">{card?.metric.label ?? 'notification delivery'}</div></div>
  <p className="tiny">The notification inbox and mark-as-read action are not connected.</p>
</article>;

const CardEvidenceDetails: React.FC<{card?: SeedCard}> = ({card}) => <div className="prog-list" style={{marginTop: '8px'}}>
  {(card?.details ?? []).map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span style={{minWidth: 0, overflowWrap: 'anywhere', textAlign: 'right'}}>{detail.value}</span></div>)}
</div>;

const MeetingSyncCard: React.FC<{title: string; card?: SeedCard; canOpen: boolean; onOpen: () => void}> = ({title, card, canOpen, onOpen}) => <article className="card span-6">
  <div className="card-head"><div><div className="card-title">{title}</div><div className="card-sub">{card?.description ?? 'Meeting evidence is unavailable.'}</div></div></div>
  <div className="metric-row"><div className="metric-main">{card?.metric.value ?? 'N/A'}</div><div className="metric-fade">{card?.metric.label ?? 'meeting evidence'}</div></div>
  <div className="prog-list">{(card?.details ?? []).map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>)}</div>
  <p className="tiny">Saved transcript proposals require review; the count does not establish meeting type, attendance, assigned actions or approved requirements.</p>
  <div className="btn-row"><button className="low-btn" data-api-live-action="true" disabled={!canOpen} onClick={onOpen}><Scroll size={13} /><span className="btn-label">Review saved transcripts</span></button>
    <AskRIButton className="low-btn" title={title} subtitle={card?.description ?? 'N/A'} metric={card?.metric.value ?? 'N/A'} context={[card?.description ?? 'Meeting evidence is unavailable.', ...(card?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
  </div>
</article>;

const SprintProgressCard: React.FC<{card?: SeedCard; onOpen: () => void}> = ({card, onOpen}) => <article className="card span-4">
  <div className="card-head"><div><div className="card-title">Sprint Progress</div><div className="card-sub">{card?.description ?? 'N/A · sprint snapshots are not connected'}</div></div><span className="mini-icon"><CheckSquare size={13} /></span></div>
  <div className="metric-row"><div className="metric-main">{card?.metric.value ?? 'N/A'}</div><div className="metric-fade">{card?.metric.label ?? 'current sprint progress'}</div></div>
  <div className="prog-list" style={{marginTop: '12px'}}>{(card?.details ?? []).map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>)}</div>
  <div className="btn-row"><button className="wide-btn" data-api-live-action="true" onClick={onOpen}><BarChart2 size={13} /><span className="btn-label">Review sprint evidence</span></button>
    <AskRIButton className="wide-btn" title="Sprint Progress" subtitle={card?.description ?? 'N/A'} metric={card?.metric.value ?? 'N/A'} context={[card?.description ?? 'No live sprint-progress data is available.', ...(card?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
  </div>
</article>;

const getDynamicCardSet = (
  originalCardSet: ProjectCardSet | null,
  userRole: string | undefined
): ProjectCardSet | null => {
  if (!originalCardSet) return null;
  if (userRole === 'QA Engineer' || userRole === 'QA Lead' || userRole === 'SDET') {
    const cards = originalCardSet.sections.flatMap(section => section.cards);
    const wanted = userRole === 'QA Lead'
      ? [/approval (?:queue|backlog)/i, /test coverage/i, /team workload/i, /ai spend/i, /defect trend/i]
      : userRole === 'QA Engineer'
        ? [/test coverage/i, /generation queue/i, /open defects/i, /sprint qa gate/i]
        : [/automation coverage/i, /ci pipeline/i, /flaky test/i, /script review/i];
    const summary = wanted
      .map(pattern => cards.find(card => pattern.test(card.title)))
      .filter((card): card is NonNullable<typeof card> => Boolean(card));
    for (const card of cards) {
      if (summary.length >= wanted.length) break;
      if (!summary.some(selected => selected.id === card.id)) summary.push(card);
    }
    if (userRole === 'QA Engineer' && !summary.some(card => card.title === 'My Test Queue')) {
      summary.splice(1, 0, { id: 'qa-my-test-queue', title: 'My Test Queue', subtitle: 'Open test cases assigned to your account', icon: 'FileText', metric: { value: 'N/A', label: 'open assigned test cases' }, actions: [{ label: 'Review All', icon: 'FileText', onClick: 'qa-review' }] });
    }
    return {
      ...originalCardSet,
      sections: [{ id: 'quality-dashboard-summary', title: 'At a glance · full card set in Quality & Security', cards: summary }],
    };
  }
  return originalCardSet;
};

export const DashboardView: React.FC = () => {
const { currentWorkspace, currentWorkspaceId, currentProject, currentProjectId, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated, setView } = useAppStore();
const cardSeeds = useCardSeeds();
const registerPullRequestEvidence = useRegisterPullRequestEvidence();
const liveCard = (title: string, cardId?: string) => cardSeeds?.status === 'ready'
  ? (cardId ? cardSeeds.cards[cardId] : undefined) ?? cardSeeds.cardsByTitle[title]
  : undefined;
const scopedSprintCard = (title: string) => {
  const card = liveCard(title);
  return card && (currentProjectId ? card.provenance?.project_id === currentProjectId
    : currentWorkspaceId && card.provenance?.project_id == null)
    && (!currentWorkspaceId || card.provenance?.workspace_id === currentWorkspaceId) ? card : undefined;
};
const liveCardDetail = (title: string, label: string) => liveCard(title)?.details?.find((detail) => detail.label === label)?.value ?? 'N/A';
const sprintCards = cardSeeds?.status === 'ready' && currentProjectId
  ? [cardSeeds.cardsByTitle['Sprint Health'], ...Object.values(cardSeeds.cards).filter(card => card.title === 'Sprint Health')].filter(card => card != null)
  : [];
const sprintCounts = sprintCards.map(card => card.provenance?.project_id === currentProjectId
  ? card.details?.find(detail => detail.label === 'Active sprint')?.value
  : undefined);
const sprintSummary = sprintCounts.length && sprintCounts.every(value => value === sprintCounts[0])
  && /^(?:1 current sprint \/ iteration|(?:[2-9]|[1-9]\d+) current sprints \/ iterations)$/.test(sprintCounts[0] ?? '')
  ? sprintCounts[0] : 'N/A';
const memberRoleRows = liveCard('Workspace Members')?.details?.filter(detail => detail.label.startsWith('Role: ') || detail.label === 'Additional roles') ?? [];
const assignedRoleRows = liveCard('RBAC & Security')?.details ?? [];
const integrationStatusRows = liveCard('Integration Health')?.details ?? [];
const [membersDirectoryOpen, setMembersDirectoryOpen] = useState(false);
const [evidenceReportsOpen, setEvidenceReportsOpen] = useState(false);
const [sprintQAGateScope, setSprintQAGateScope] = useState<string | null>(null);
const sprintSuggestionContent = () => {
  const suggestion = liveCard('AI Suggestions');
  return <>
    {(suggestion?.details?.length ? suggestion.details : [{ label: 'Sprint evidence unavailable', value: suggestion?.description ?? 'Select and sync Jira boards, Azure DevOps teams, or mapped GitHub Projects to review sprint suggestions.' }]).map((detail, index) => (
      <div className="push-box" style={{ marginTop: index ? '7px' : undefined }} key={`${detail.label}-${index}`}>
        <strong>{detail.label}</strong><br />
        <span className="tiny" style={{ color: '#8c9ecc' }}>{detail.value}</span>
      </div>
    ))}
  </>;
};
const sprintSuggestionContext = () => {
  const suggestion = liveCard('AI Suggestions');
  if (!suggestion) return 'Current sprint evidence is unavailable.';
  return [
    ...(suggestion.details ?? []).map(detail => `${detail.label}: ${detail.value}`),
    `Calculated at: ${suggestion.provenance?.calculated_at ?? 'unavailable'}`,
    ...(suggestion.provenance?.sprint_evidence ?? []).map(sprint =>
      `${sprint.source === 'jira' ? 'Jira' : 'Azure DevOps'}: ${sprint.name}; ${sprint.available ? sprint.reasons.join(', ') || 'no blocked/overdue risk signals' : 'risk evidence unavailable'}; deadline: ${sprint.deadline ?? 'unavailable'}`),
  ].join('\n');
};
const testQueueDetail = (label: string) => liveCard('My Test Queue')?.details?.find((detail) => detail.label === label)?.value ?? 'N/A';
const testQueueCases = liveCard('My Test Queue')?.test_cases ?? [];
const pipelineRunMetric = liveCard('Pipeline Runs')?.metric.value;
const dashboardPipelineRuns = pipelineRunMetric;
const sdlcVelocityPhase = (phase: string) => liveCard('SDLC Velocity')?.details?.find((detail) => detail.label === phase)?.value ?? 'N/A';
  const isBA = userRole === 'BA / PO';
  const isDeveloper = userRole === 'Developer';
  const isStakeholder = userRole === 'Stakeholder';
  const isQA = userRole === 'QA Engineer' || userRole === 'QA Lead';
  const isSDET = userRole === 'SDET';
  const isReleaseManager = userRole === 'Release Manager';
  const isDevSecOps = userRole === 'DevSecOps';
  const isEngManager = userRole === 'Eng Manager';
  const isAdmin = userRole === 'Admin' || userRole === 'Super Admin';
  const [cardSet, setCardSet] = useState<ProjectCardSet | null>(null);
  const scriptReviewScope = JSON.stringify([currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated]);
  const [branchEvidenceScope, setBranchEvidenceScope] = useState<string | null>(null);
  const [prePrReviewScope, setPrePrReviewScope] = useState<string | null>(null);
  const [selectedCiSnapshot, setSelectedCiSnapshot] = useState<{scope:string; evidence:PullRequestEvidence} | null>(null);
  const acceptSelectedCI = useCallback((evidence:PullRequestEvidence | null) => setSelectedCiSnapshot(evidence ? {scope:scriptReviewScope,evidence} : null), [scriptReviewScope]);
  useEffect(() => setBranchEvidenceScope(null), [scriptReviewScope]);
  useEffect(() => setPrePrReviewScope(null), [scriptReviewScope]);
  useEffect(() => setSelectedCiSnapshot(null), [scriptReviewScope]);
  useEffect(() => { if (cardSeeds?.status !== 'ready') setSelectedCiSnapshot(null); }, [cardSeeds?.status]);
  const selectedCi = cardSeeds?.status === 'ready' && selectedCiSnapshot?.scope === scriptReviewScope ? selectedCiSnapshot.evidence : null;
  useEffect(() => { registerPullRequestEvidence(selectedCi); return () => registerPullRequestEvidence(null); }, [registerPullRequestEvidence, selectedCi]);
  const branchEvidence = scopedSprintCard('Branch & Version Health');
  const prePrReviewEvidence = scopedSprintCard('Code Review Queue');
  const prePrReviewSummary = prePrReviewEvidence?.metric.value ?? 'N/A';
  const branchCheckSummary = branchEvidence?.details?.find(detail => detail.label === 'Current required-check outcomes (default branch tips)')?.value
    ?? branchEvidence?.description ?? 'N/A · default-branch check evidence is unavailable.';
  useEffect(() => setSprintQAGateScope(null), [scriptReviewScope]);
  const [cycleEvidenceScope, setCycleEvidenceScope] = useState<string | null>(null);
  const [aiUsageScope, setAiUsageScope] = useState<string | null>(null);
  const closeAiUsage = useCallback(() => setAiUsageScope(null), []);
  useEffect(() => setAiUsageScope(null), [scriptReviewScope]);
  const closeCycleEvidence = useCallback(() => setCycleEvidenceScope(null), []);
  useEffect(() => setCycleEvidenceScope(null), [scriptReviewScope]);
  const cycleCandidate = liveCard('SDLC Velocity');
  const cycleCard = cycleCandidate && (currentProjectId ? cycleCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && cycleCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || cycleCandidate.provenance?.workspace_id === currentWorkspaceId) ? cycleCandidate : undefined;
  const [openScriptReviewScope, setOpenScriptReviewScope] = useState<string | null>(null);
  useEffect(() => setOpenScriptReviewScope(null), [scriptReviewScope]);
  const [testHistoryScope, setTestHistoryScope] = useState<string | null>(null);
  const [recentHistoryScope, setRecentHistoryScope] = useState<string | null>(null);
  const [generatedReviewScope, setGeneratedReviewScope] = useState<string | null>(null);
  const closeTestHistory = useCallback(() => setTestHistoryScope(null), []);
  const closeRecentHistory = useCallback(() => setRecentHistoryScope(null), []);
  useEffect(() => { setTestHistoryScope(null); setRecentHistoryScope(null); setGeneratedReviewScope(null); }, [scriptReviewScope]);
  const executionCandidate = liveCard('Automated Execution');
  const executionCard = executionCandidate && (currentProjectId
    ? executionCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && executionCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || executionCandidate.provenance?.workspace_id === currentWorkspaceId) ? executionCandidate : undefined;
  const recentCandidate = liveCard('Recent Executions');
  const recentCard = recentCandidate && (currentProjectId
    ? recentCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && recentCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || recentCandidate.provenance?.workspace_id === currentWorkspaceId) ? recentCandidate : undefined;
  const [releasePipelineScope, setReleasePipelineScope] = useState<string | null>(null);
  const [pipelineStatusScope, setPipelineStatusScope] = useState<string | null>(null);
  const [upcomingScope, setUpcomingScope] = useState<string | null>(null);
  const closeReleasePipeline = useCallback(() => setReleasePipelineScope(null), []);
  const closePipelineStatus = useCallback(() => setPipelineStatusScope(null), []);
  const closeUpcoming = useCallback(() => setUpcomingScope(null), []);
  useEffect(() => setReleasePipelineScope(null), [scriptReviewScope]);
  useEffect(() => setPipelineStatusScope(null), [scriptReviewScope]);
  useEffect(() => setUpcomingScope(null), [scriptReviewScope]);
  const pipelineCandidate = liveCard('Release Pipeline');
  const pipelineCard = pipelineCandidate && (currentProjectId
    ? pipelineCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && pipelineCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || pipelineCandidate.provenance?.workspace_id === currentWorkspaceId) ? pipelineCandidate : undefined;
  const [fleetModalOpen, setFleetModalOpen] = useState(false);
  const [fleetModalTab, setFleetModalTab] = useState<FleetTab>('sessions');
  const [govModalOpen, setGovModalOpen] = useState(false);
  const [govModalTab, setGovModalTab] = useState<GovernanceTab>('gates');
  const [cdmModalOpen, setCdmModalOpen] = useState(false);
  const [cdmModalTab, setCdmModalTab] = useState<CodeDeliveryTab>('prs');
  const [cdmModalTitle, setCdmModalTitle] = useState('Code & Delivery');
  const [hdmModalOpen, setHdmModalOpen] = useState(false);
  const [hdmModalTab, setHdmModalTab] = useState<HandoffTab>('signals');
  const [hdmModalTitle, setHdmModalTitle] = useState('Handoff & Delivery');
  const [dsmModalOpen, setDsmModalOpen] = useState(false);
  const [dsmModalTab, setDsmModalTab] = useState<DevStatusTab>('kpi');
  const [dsmModalSection, setDsmModalSection] = useState<string>('');
  const [dsmCoverageOnly, setDsmCoverageOnly] = useState(false);
  const [dsmModalTitle, setDsmModalTitle] = useState('Development Status');

  const dsmTitleFor = (action: string): string => {
    const map: Record<string, string> = {
      'dsm-kpi': 'Development Brief',
      'dsm-milestones': 'Milestone Roadmap',
      'dsm-sessions': 'Agent Activity',
      'dsm-history': 'Session History',
      'dsm-violations': 'Policy Violations',
      'dsm-review': 'Issues Review',
      'dsm-cves': 'Security Fixes',
      'dsm-suggestions': 'AI Suggestions Review',
      'dsm-blockers': 'PR Blocker Fixes',
    };
    return map[action] ?? 'Development Status';
  };
  const cdmTitleFor = (action: string): string => {
    const map: Record<string, string> = {
      'cdm-prs': 'PR Queue',
      'cdm-approve-all': 'PR Queue',
      'cdm-health': 'Code Health',
      'cdm-fix': 'Code Health',
      'cdm-trace': 'Traceability',
      'cdm-fix-links': 'Traceability',
      'dev-prs': 'PR Queue',
      'dev-review': 'Review Queue',
    };
    return map[action] ?? 'Code & Delivery';
  };
  const hdmTitleFor = (action: string): string => {
    const map: Record<string, string> = {
      'hdm-signals': 'Handoff Signals',
      'hdm-view-all': 'Handoff Signals',
      'hdm-branches': 'Branch Management',
      'hdm-branch-map': 'Branch Management',
      'hdm-milestones': 'Milestone Timeline',
      'hdm-unblock': 'Milestone Timeline',
    };
    return map[action] ?? 'Handoff & Delivery';
  };
  const [ghmModalOpen, setGhmModalOpen] = useState(false);
  const [ghmModalTab, setGhmModalTab] = useState<GovernanceHandoffTab>('branches');
  const [baStoryOpen, setBaStoryOpen] = useState(false);
  const [storyItemsOpen, setStoryItemsOpen] = useState(false);
  const [baCompletenessOpen, setBaCompletenessOpen] = useState(false);
  const [baCompletenessTab, setBaCompletenessTab] = useState<'overview' | 'by-project' | 'gaps'>('overview');
  const [baConflictOpen, setBaConflictOpen] = useState(false);
  const [signoffsOpen, setSignoffsOpen] = useState(false);
  const [qaTestOpen, setQaTestOpen] = useState(false);
  const [qaTestTab, setQaTestTab] = useState<'coverage' | 'queue' | 'pipeline'>('coverage');
  const [releaseGovernanceOpen, setReleaseGovernanceOpen] = useState(false);
  const [teamVelocityScope, setTeamVelocityScope] = useState<string | null>(null);
  useEffect(() => setTeamVelocityScope(null), [scriptReviewScope]);
  const [teamVelocityTab, setTeamVelocityTab] = useState<TeamVelocityTab>('velocity');
  const [teamGateGovernanceOpen, setTeamGateGovernanceOpen] = useState(false);
  const [securityOpen, setSecurityOpen] = useState(false);
  const [portfolioOpen, setPortfolioOpen] = useState(false);
  const [platformOpen, setPlatformOpen] = useState(false);
  const [policyViolationsModalOpen, setPolicyViolationsModalOpen] = useState(false);
  const [acGeneratorOpen, setAcGeneratorOpen] = useState(false);
  const [acGeneratorTab, setAcGeneratorTab] = useState<'pending' | 'batch' | 'history'>('pending');
  const [knowledgeBaseOpen, setKnowledgeBaseOpen] = useState(false);
  const [newRequirementOpen, setNewRequirementOpen] = useState(false);
  const [importedDraft, setImportedDraft] = useState<ImportedRIDraft | undefined>();
  const [enhancementOpen, setEnhancementOpen] = useState(false);
  const [complianceTagsOpen, setComplianceTagsOpen] = useState(false);
  const [complianceTagsTab, setComplianceTagsTab] = useState<'overview' | 'audit' | 'manage'>('overview');
  const [bddOpen, setBddOpen] = useState(false);
  const [bddTab, setBddTab] = useState<'scenarios' | 'generate' | 'health'>('scenarios');
  const [boardSyncOpen, setBoardSyncOpen] = useState(false);
  const [boardSyncTab, setBoardSyncTab] = useState<'pending' | 'connection' | 'history'>('pending');
  const [meetingIntelOpen, setMeetingIntelOpen] = useState(false);
  const [meetingIntelTab, setMeetingIntelTab] = useState<'queue' | 'signals' | 'upload'>('queue');
  const [freshnessOpen, setFreshnessOpen] = useState(false);
  const [freshnessTab, setFreshnessTab] = useState<'coverage' | 'scan' | 'report'>('coverage');
  const [channelMonitorOpen, setChannelMonitorOpen] = useState(false);
  const [channelMonitorTab, setChannelMonitorTab] = useState<'feed' | 'triage' | 'configure'>('feed');
  const [depGraphOpen, setDepGraphOpen] = useState(false);
  const [depGraphTab, setDepGraphTab] = useState<'graph' | 'conflicts' | 'monitor'>('graph');
  const [domainPatternsOpen, setDomainPatternsOpen] = useState(false);
  const [domainPatternsTab, setDomainPatternsTab] = useState<'patterns' | 'train' | 'validate'>('patterns');
  const [defectModalScope, setDefectModalScope] = useState<string | null>(null);
  const [defectTrendScope, setDefectTrendScope] = useState<string | null>(null);
  const closeDefectTrend = useCallback(() => setDefectTrendScope(null), []);
  useEffect(() => setDefectTrendScope(null), [scriptReviewScope]);
  useEffect(() => setDefectModalScope(null), [scriptReviewScope]);
  const defectCandidate = liveCard('Open Defects');
  const defectCard = defectCandidate && (currentProjectId
    ? defectCandidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && defectCandidate.provenance?.project_id == null)
    && (!currentWorkspaceId || defectCandidate.provenance?.workspace_id === currentWorkspaceId) ? defectCandidate : undefined;
  const [defectTab, setDefectTab] = useState<'defects' | 'triage'>('defects');
  const [traceModalOpen, setTraceModalOpen] = useState(false);
  const [traceTab, setTraceTab] = useState<'matrix' | 'gaps'>('matrix');
  const [acCoverageOpen, setAcCoverageOpen] = useState(false);
  const [acCoverageTab, setAcCoverageTab] = useState<'coverage' | 'details' | 'generate'>('coverage');
  const [codeReviewOpen, setCodeReviewOpen] = useState(false);
  const [codeReviewTab, setCodeReviewTab] = useState<'queue' | 'approved' | 'stale'>('queue');
  const [codeReviewTitle, setCodeReviewTitle] = useState<'Review Requests' | 'My PRs'>('Review Requests');
  const [stakeholderModalOpen, setStakeholderModalOpen] = useState(false);

  useEffect(() => {
    const project = currentProject || 'All Projects';
    getProjectCards(project, userRole).then((originalCardSet) => {
      const dynamicCardSet = getDynamicCardSet(originalCardSet, userRole);
      setCardSet(dynamicCardSet);
    });
  }, [currentWorkspace, currentProject, userRole]);

  const goTo = (view: ViewId) => () => setView(view);

  const isQaAction = (actionKey: string): boolean => {
    const normalized = normalizeActionKey(actionKey);
    return (
      normalized.startsWith('qa-') ||
      normalized.includes('-qa-') ||
      normalized.includes('sdet')
    );
  };

  const openModal = (action: string) => {
    const normalizedAction = normalizeActionKey(action);
    const baStoryActions = ['ba-story-inbox--triage', 'ba-story-inbox--assign', 'ba-open-inbox', 'ba-draft-acs', 'ba-generate-prd'];
    const baReadinessActions = ['ba-readiness-detail'];
    const baCompletenessActions = ['ba-completeness-score--detail-report', 'ba-completeness-score--fix-lowest', 'ba-generate-acs'];
    const baConflictActions = ['ba-conflict-radar--resolve-all', 'ba-conflict-radar--dependency-graph'];
    const sdetActions = ['sdet-framework'];
    const emActions = ['em-velocity', 'em-squad', 'em-blockers', 'em-sprint'];
    const dsoActions = ['dso-audit', 'dso-rotate', 'dso-autofix'];
    const adminActions = ['admin-workspace', 'admin-report', 'admin-users'];
    const stakeholderActions = ['stakeholder-portfolio', 'stakeholder-board-pack'];
    const devActions = ['dev-coverage', 'dev-prs', 'dev-review', 'dev-timeline', 'dev-code-health', 'dev-security'];
    const stakeholderAlignmentActions = ['stakeholder-send-reminder', 'stakeholder-schedule-review'];

    if (normalizedAction === 'qa-run-scan' || normalizedAction === 'sdet-run-scan') { setTestHistoryScope(scriptReviewScope); return true; }
    if (normalizedAction === 'qa-recent-history') { setRecentHistoryScope(scriptReviewScope); return true; }
    if (normalizedAction === 'qa-regenerate' || normalizedAction === 'sdet-regenerate') { setGeneratedReviewScope(scriptReviewScope); return true; }
    if (baStoryActions.includes(normalizedAction)) { setBaStoryOpen(true); return true; }
    if (baReadinessActions.includes(normalizedAction)) { setBaCompletenessTab('overview'); setBaCompletenessOpen(true); return true; }
    if (baCompletenessActions.includes(normalizedAction)) { setBaCompletenessTab(normalizedAction === 'ba-completeness-score--fix-lowest' ? 'gaps' : 'by-project'); setBaCompletenessOpen(true); return true; }
    if (baConflictActions.includes(normalizedAction)) { setBaConflictOpen(true); return true; }
    if (sdetActions.includes(normalizedAction)) { setQaTestTab('coverage'); setQaTestOpen(true); return true; }
    if (isQaAction(normalizedAction)) {
      if (normalizedAction.includes('bdd')) { setBddTab(normalizedAction.includes('generate') ? 'generate' : 'scenarios'); setBddOpen(true); return true; }
      if (normalizedAction.includes('security') || normalizedAction.includes('cve') || normalizedAction.includes('sast') || normalizedAction.includes('pci')) { setSecurityOpen(true); return true; }
      if (normalizedAction.includes('gate') || normalizedAction.includes('uat')) { setGovModalTab(normalizedAction.includes('fix') || normalizedAction.includes('violation') ? 'violations' : 'gates'); setGovModalOpen(true); return true; }
      // Defects → dedicated DefectModal (bugs, not test cases)
      if (normalizedAction.includes('defect')) { setDefectTab(normalizedAction.includes('triage') ? 'triage' : 'defects'); setDefectModalScope(scriptReviewScope); return true; }
      // AC test coverage (AC → test mapping) → ACCoverageModal
      if (normalizedAction.includes('ac-coverage') || normalizedAction.includes('ac-map') || normalizedAction.includes('ac-generate')) {
        setAcCoverageTab(normalizedAction.includes('generate') ? 'generate' : normalizedAction.includes('detail') ? 'details' : 'coverage');
        setAcCoverageOpen(true); return true;
      }
      // Test traceability (REQ → TC matrix) → TraceabilityModal
      if (normalizedAction.includes('trace')) { setTraceTab(/gap|link|missing/.test(normalizedAction) ? 'gaps' : 'matrix'); setTraceModalOpen(true); return true; }
      // Review persisted generated test cases and their recorded decisions.
      if (normalizedAction.includes('approv') || normalizedAction.includes('tc-review') || normalizedAction.includes('review-queue') || normalizedAction.includes('review-batch') || normalizedAction.includes('review-all')) {
        setGeneratedReviewScope(scriptReviewScope); return true;
      }
      let qaTab: 'coverage' | 'queue' | 'pipeline' = 'coverage';
      if (
        normalizedAction.includes('pipeline') ||
        normalizedAction.includes('schedule') ||
        normalizedAction.includes('perf') ||
        normalizedAction.includes('runtime') ||
        normalizedAction.includes('execution') ||
        normalizedAction.includes('build') ||
        normalizedAction.includes('run')
      ) {
        qaTab = 'pipeline';
      } else if (
        normalizedAction.includes('review') ||
        normalizedAction.includes('approve') ||
        normalizedAction.includes('triage') ||
        normalizedAction.includes('stale') ||
        normalizedAction.includes('regen') ||
        normalizedAction.includes('defect') ||
        normalizedAction.includes('queue') ||
        normalizedAction.includes('tc-') ||
        normalizedAction.includes('flaky') ||
        normalizedAction.includes('stabilise') ||
        normalizedAction.includes('stabilize') ||
        normalizedAction.includes('heal') ||
        normalizedAction.includes('script') ||
        normalizedAction.includes('generate') ||
        normalizedAction.includes('framework') ||
        normalizedAction.includes('health') ||
        normalizedAction.includes('check')
      ) {
        qaTab = 'queue';
      }
      setQaTestTab(qaTab); setQaTestOpen(true); return true;
    }
    if (normalizedAction === 'rm-pipeline') { setReleasePipelineScope(scriptReviewScope); return true; }
    if (normalizedAction === 'rm-gates' || normalizedAction === 'rm-review-gate') { setReleaseGovernanceOpen(true); return true; }
    if (emActions.includes(normalizedAction)) {
      setTeamVelocityTab(normalizedAction === 'em-squad' ? 'capacity' : normalizedAction === 'em-blockers' || normalizedAction === 'em-sprint' ? 'sprint' : 'velocity');
      setTeamVelocityScope(scriptReviewScope); return true;
    }
    if (dsoActions.includes(normalizedAction)) { setSecurityOpen(true); return true; }
    if (adminActions.includes(normalizedAction)) { setPlatformOpen(true); return true; }
    if (stakeholderActions.includes(normalizedAction)) { setPortfolioOpen(true); return true; }
    if (stakeholderAlignmentActions.includes(normalizedAction)) { setStakeholderModalOpen(true); return true; }
    if (normalizedAction === 'dev-review-requests' || normalizedAction === 'dev-prs') {
      setCodeReviewTitle(normalizedAction === 'dev-prs' ? 'My PRs' : 'Review Requests'); setCodeReviewTab('queue'); setCodeReviewOpen(true); return true;
    }
    if (devActions.includes(normalizedAction)) {
      if (normalizedAction === 'dev-coverage') { setDsmModalTab('kpi'); setDsmModalTitle('Coverage by Story'); setDsmCoverageOnly(true); setDsmModalOpen(true); return true; }
      if (normalizedAction === 'dev-prs' || normalizedAction === 'dev-review') { setCdmModalTab('prs'); setCdmModalTitle(cdmTitleFor(normalizedAction)); setCdmModalOpen(true); return true; }
      if (normalizedAction === 'dev-timeline') { setHdmModalTab('milestones'); setHdmModalTitle('Milestone Timeline'); setHdmModalOpen(true); return true; }
      // New developer actions
      if (normalizedAction === 'dev-code-health') { setCdmModalTab('health'); setCdmModalTitle('Code Health'); setCdmModalOpen(true); return true; }
      if (normalizedAction === 'dev-security') { setPolicyViolationsModalOpen(true); return true; }
    }

    const fleetTabMap: Record<string, FleetTab> = {
      'fleet-sessions': 'sessions',
      'fleet-manage': 'sessions',
      'fleet-history': 'history',
      'fleet-cost': 'history',
      'fleet-policies': 'policies',
      'fleet-audit': 'policies',
    };
    const govTabMap: Record<string, GovernanceTab> = {
      'gov-gates': 'gates',
      'gov-overrides': 'gates',
      'gov-fix': 'violations',
      'gov-review': 'violations',
      'gov-reports': 'reports',
      'gov-improve': 'reports',
    };
    const cdmTabMap: Record<string, CodeDeliveryTab> = {
      'cdm-prs': 'prs',
      'cdm-approve-all': 'prs',
      'cdm-health': 'health',
      'cdm-fix': 'health',
      'cdm-trace': 'trace',
      'cdm-fix-links': 'trace',
    };
    const hdmTabMap: Record<string, HandoffTab> = {
      'hdm-signals': 'signals',
      'hdm-view-all': 'signals',
      'hdm-branches': 'branches',
      'hdm-branch-map': 'branches',
      'hdm-milestones': 'milestones',
      'hdm-unblock': 'milestones',
    };
    const dsmTabMap: Record<string, DevStatusTab> = {
      'dsm-kpi': 'kpi',
      'dsm-milestones': 'kpi',
      'dsm-sessions': 'activity',
      'dsm-history': 'activity',
      'dsm-violations': 'issues',
      'dsm-review': 'issues',
      'dsm-cves': 'issues',
      'dsm-suggestions': 'issues',
      'dsm-blockers': 'issues',
    };
    const dsmSectionMap: Record<string, string> = {
      'dsm-cves': 'security-cves',
      'dsm-suggestions': 'ai-suggestions',
      'dsm-blockers': 'policy-violations',
      'dsm-kpi': 'coverage',
    };
    const ghmTabMap: Record<string, GovernanceHandoffTab> = {
      'ghm-branches': 'branches',
      'ghm-clean': 'branches',
      'ghm-gates': 'gates',
      'ghm-audit': 'gates',
      'ghm-signals': 'signals',
      'ghm-handoff': 'signals',
    };
    const fleetTab = fleetTabMap[normalizedAction];
    const govTab = govTabMap[normalizedAction];
    const cdmTab = cdmTabMap[normalizedAction];
    const hdmTab = hdmTabMap[normalizedAction];
    const dsmTab = dsmTabMap[normalizedAction];
    const ghmTab = ghmTabMap[normalizedAction];
    if (fleetTab) { setFleetModalTab(fleetTab); setFleetModalOpen(true); return true; }
    if (govTab) { setGovModalTab(govTab); setGovModalOpen(true); return true; }
    if (cdmTab) { setCdmModalTab(cdmTab); setCdmModalTitle(cdmTitleFor(normalizedAction)); setCdmModalOpen(true); return true; }
    if (hdmTab) { setHdmModalTab(hdmTab); setHdmModalTitle(hdmTitleFor(normalizedAction)); setHdmModalOpen(true); return true; }
    if (dsmTab) { setDsmModalTab(dsmTab); setDsmModalSection(dsmSectionMap[normalizedAction] ?? ''); setDsmModalTitle(dsmTitleFor(normalizedAction)); setDsmModalOpen(true); return true; }
    if (ghmTab) { setGhmModalTab(ghmTab); setGhmModalOpen(true); return true; }

    // BA card actions — AC Review Queue
    if (normalizedAction === 'ba-ac-review--review-all') { setAcGeneratorTab('pending'); setAcGeneratorOpen(true); return true; }
    if (normalizedAction === 'ba-ac-review--batch-approve') { setAcGeneratorTab('batch'); setAcGeneratorOpen(true); return true; }
    // Enhancement Queue
    if (normalizedAction === 'ba-enhancement-queue--process-queue' || normalizedAction === 'ba-enhancement-queue--auto-generate') { setEnhancementOpen(true); return true; }
    // Compliance Tags
    if (normalizedAction === 'ba-compliance-tags--tag-all') { setComplianceTagsTab('manage'); setComplianceTagsOpen(true); return true; }
    if (normalizedAction === 'ba-compliance-tags--audit-report') { setComplianceTagsTab('audit'); setComplianceTagsOpen(true); return true; }
    // BDD Scenarios
    if (normalizedAction === 'ba-bdd-scenarios--browse') { setBddTab('scenarios'); setBddOpen(true); return true; }
    if (normalizedAction === 'ba-bdd-scenarios--generate') { setBddTab('generate'); setBddOpen(true); return true; }
    // Push to Board / Board Sync
    if (normalizedAction === 'ba-push-to-board--sync-all') { setBoardSyncTab('pending'); setBoardSyncOpen(true); return true; }
    if (normalizedAction === 'ba-push-to-board--configure' || normalizedAction === 'ba-board-sync--test-connection') { setBoardSyncTab('connection'); setBoardSyncOpen(true); return true; }
    if (normalizedAction === 'ba-board-sync--sync-logs') { setBoardSyncTab('history'); setBoardSyncOpen(true); return true; }
    // Meeting Intelligence
    if (normalizedAction === 'meeting-intel-analyse') { setMeetingIntelTab('queue'); setMeetingIntelOpen(true); return true; }
    if (normalizedAction === 'meeting-intel-upload') { setMeetingIntelTab('upload'); setMeetingIntelOpen(true); return true; }
    // Freshness & Coverage
    if (normalizedAction === 'freshness-coverage-scan') { setFreshnessTab('scan'); setFreshnessOpen(true); return true; }
    if (normalizedAction === 'freshness-coverage-report') { setFreshnessTab('report'); setFreshnessOpen(true); return true; }
    // Channel Monitoring
    if (normalizedAction === 'channel-monitor-feed') { setChannelMonitorTab('feed'); setChannelMonitorOpen(true); return true; }
    if (normalizedAction === 'channel-monitor-triage') { setChannelMonitorTab('triage'); setChannelMonitorOpen(true); return true; }
    if (normalizedAction === 'channel-monitor-configure') { setChannelMonitorTab('configure'); setChannelMonitorOpen(true); return true; }
    // Dependency Graph (Conflict Radar)
    if (normalizedAction === 'dependency-graph-explore' || normalizedAction === 'ba-conflict-radar--dependency-graph') { setDepGraphTab('graph'); setDepGraphOpen(true); return true; }
    if (normalizedAction === 'dependency-graph-conflicts') { setDepGraphTab('conflicts'); setDepGraphOpen(true); return true; }
    // Domain Patterns (BA Business Knowledge)
    if (normalizedAction === 'domain-patterns-browse') { setDomainPatternsTab('patterns'); setDomainPatternsOpen(true); return true; }
    if (normalizedAction === 'domain-patterns-validate') { setDomainPatternsTab('validate'); setDomainPatternsOpen(true); return true; }
    if (normalizedAction === 'domain-patterns-train') { setDomainPatternsTab('train'); setDomainPatternsOpen(true); return true; }

    return false;
  };

  const handleCardAction = (action: string) => {
    if (openModal(action)) return;
    const cardId = action.split('--')[0];
    const prefixMap: Record<string, ViewId> = {
      qa: 'quality',
      sdet: 'quality',
      rm: 'release',
      admin: 'admin',
      dso: 'quality',
      em: 'development',
      ba: 'intelligence',
      dev: 'development',
    };
    const explicitMap: Record<string, ViewId> = {
      'story-pipeline': 'development',
      'completeness': 'development',
      'compliance-tags': 'quality',
      'ac-generator': 'intelligence',
      'bdd-scenarios': 'quality',
      'push-to-board': 'development',
      'board-sync': 'development',
      'enhancement-queue': 'intelligence',
      'sync-health': 'development',
      'freshness-coverage': 'quality',
      'meeting-intelligence': 'intelligence',
      'channel-monitoring': 'intelligence',
      'domain-patterns': 'intelligence',
      'dependency-graph': 'development',
      'session-learning': 'development',
    };

    let target: ViewId | undefined = explicitMap[cardId];
    if (!target) {
      const prefix = cardId.split('-')[0];
      target = prefixMap[prefix];
    }
    if (target) {
      setView(target);
    } else {
      console.log('Dashboard card action:', action);
    }
  };

  return (
    <div className="view">
      <div className="top-actions" style={{ paddingBottom: "2px" }}>
        <span className="tag"><Calendar size={13} /> Today</span>
        <span className="tag" data-testid="dashboard-sprint-label" aria-live="polite"><GitCommitHorizontal size={13} /><span>Sprint · {sprintSummary}</span></span>
        <span className="tag"><BarChart2 size={13} /> Analyse</span>
        <span className="tag">Live API data · N/A where unavailable</span>
      </div>
      {isBA ? (
      <section className="dashboard-grid">
        {cardSet ? (
          cardSet.sections.map((section) => (
            <React.Fragment key={section.id}>
              {section.title && <div className="section-lbl"><span>{section.title}</span></div>}
              {section.cards.map((card) => (
                <article key={card.id} data-card-id={card.id} className={`card span-${card.span || 4}`}>
                  <div className="card-head">
                    <div>
                      <div className="card-title">{card.title}</div>
                      <div className="card-sub">{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project data'}</div>
                    </div>
                    <span className="mini-icon">
                      {(() => {
                        const Icons: Record<string, React.ComponentType<{ size?: number }>> = {
                          Inbox: Inbox, Target: Target, GitBranch: GitBranch,
                          Wand2: Wand2, FileCode: FileCode, ShieldCheck: ShieldCheck,
                          Brain: Brain, Users: Users, Mic: Mic,
                          RotateCcw: RotateCcw, BarChart2: BarChart2,
                          AlertTriangle: AlertTriangle, Briefcase: Briefcase,
                          Layers: Layers, Link2: Link2, Play: Play,
                          Eye: Eye, FileText: FileText,
                        };
                        const IconComp = Icons[card.icon] || AlertTriangle;
                        return <IconComp size={13} />;
                      })()}
                    </span>
                  </div>
                  {(
                    <div className="metric-row" style={{ marginTop: "8px" }}>
                      <div className="metric-main" style={{ fontSize: "1.3rem" }}>
                        {liveCard(card.title, card.id)?.metric.value ?? 'N/A'}
                      </div>
                      <div className="metric-fade">{liveCard(card.title, card.id)?.metric.label ?? 'unmapped project metric'}</div>
                    </div>
                  )}
                  {(
                    <div className="tiny" style={{ marginTop: "3px", lineHeight: "1.6" }}>{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project data'}</div>
                  )}
                  {(
                    <div className="status-line" style={{ marginTop: "8px" }}>{liveCard(card.title, card.id)?.status_line ?? 'N/A · no mapped project status'}</div>
                  )}
                  {card.highlightBox && (
                    <div className="push-box" style={{
                      marginTop: "10px",
                      background: 'rgba(108,140,200,0.06)',
                      borderColor: 'rgba(108,140,200,0.14)'
                    }}>
                      <span style={{color: 'var(--muted-2)'}}>{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project evidence'}</span>
                    </div>
                  )}
                  {liveCard(card.title, card.id)?.details?.map((row, i) => (
                    <div className="line-item" key={`${row.label}-${i}`} style={i === 0 ? { marginTop: "8px" } : {}}>
                      <span>{row.label}</span><span>{row.value}</span>
                    </div>
                  ))}
                  {card.title === 'Compliance Tags' ? (
                    <div className="btn-row"><button className="wide-btn" onClick={() => { setComplianceTagsTab('overview'); setComplianceTagsOpen(true); }}><ShieldCheck size={13} /><span className="btn-label">View configured frameworks</span></button></div>
                  ) : card.title === 'Conflict Radar' ? (
                    <div className="btn-row"><button className="wide-btn" onClick={() => setBaConflictOpen(true)}><Eye size={13} /><span className="btn-label">Review saved conflicts</span></button></div>
                  ) : card.title === 'Dependency Graph' ? (
                    <div className="btn-row"><button className="wide-btn" onClick={() => { setDepGraphTab('conflicts'); setDepGraphOpen(true); }}><Eye size={13} /><span className="btn-label">Review saved conflicts</span></button></div>
                  ) : card.title === 'Channel Monitoring' ? (
                    <div className="btn-row"><button className="wide-btn" onClick={() => { setChannelMonitorTab('feed'); setChannelMonitorOpen(true); }}><Mail size={13} /><span className="btn-label">View Slack activity</span></button></div>
                  ) : card.title === 'AC Review Queue' ? (
                    <div className="btn-row"><button className="wide-btn" onClick={() => { setAcGeneratorTab('pending'); setAcGeneratorOpen(true); }}><FileText size={13} /><span className="btn-label">Review saved criteria</span></button></div>
                  ) : card.title === 'Story Inbox' ? (
                    <div className="btn-row"><button className="wide-btn" data-api-live-action="true" onClick={() => setStoryItemsOpen(true)}><Inbox size={13} /><span className="btn-label">View imported work items</span></button><button className="wide-btn" onClick={() => setBaStoryOpen(true)}><FileText size={13} /><span className="btn-label">Review saved requirements</span></button><button className="wide-btn" data-api-live-action="true" onClick={() => setNewRequirementOpen(true)}><FileText size={13} /><span className="btn-label">Create RI requirement</span></button></div>
                  ) : card.title === 'Stakeholder Alignment' ? (
                    <div className="btn-row"><button className="wide-btn" data-api-live-action="true" onClick={() => setStakeholderModalOpen(true)}><Eye size={13} /><span className="btn-label">Review sign-off evidence</span></button><button className="wide-btn" data-api-live-action="true" onClick={() => setSignoffsOpen(true)}><Eye size={13} /><span className="btn-label">Requirement sign-offs</span></button></div>
                  ) : card.title === 'Completeness Score' ? (
                    <div className="dual-row"><button className="low-btn" data-api-live-action="true" onClick={() => { setBaCompletenessTab('by-project'); setBaCompletenessOpen(true); }}><BarChart3 size={13} /><span className="btn-label">Review readiness</span></button><button className="wide-btn" data-api-live-action="true" onClick={() => { setBaCompletenessTab('gaps'); setBaCompletenessOpen(true); }}><Eye size={13} /><span className="btn-label">Review refinement gaps</span></button></div>
                  ) : card.title === 'Enhancement Queue' ? (
                    <div className="btn-row"><button className="wide-btn" data-api-live-action="true" onClick={() => setEnhancementOpen(true)}><Eye size={13} /><span className="btn-label">Review saved refinement</span></button></div>
                  ) : card.title === 'BDD Scenarios' ? (
                    <div className="dual-row"><button className="low-btn" data-api-live-action="true" onClick={() => { setBddTab('scenarios'); setBddOpen(true); }}><Eye size={13} /><span className="btn-label">Review saved scenarios</span></button><button className="wide-btn" data-api-live-action="true" onClick={() => { setBddTab('generate'); setBddOpen(true); }}><FileText size={13} /><span className="btn-label">Review generation source</span></button></div>
                  ) : card.title === 'Push to Board' ? (
                    <div className="dual-row"><button className="low-btn" data-api-live-action="true" onClick={() => { setBoardSyncTab('pending'); setBoardSyncOpen(true); }}><Upload size={13} /><span className="btn-label">Publishing availability</span></button><button className="wide-btn" data-api-live-action="true" onClick={() => { setBoardSyncTab('connection'); setBoardSyncOpen(true); }}><Link2 size={13} /><span className="btn-label">Connections</span></button></div>
                  ) : card.title === 'Board Sync Health' ? (
                    <div className="dual-row"><button className="low-btn" data-api-live-action="true" onClick={() => { setBoardSyncTab('connection'); setBoardSyncOpen(true); }}><Link2 size={13} /><span className="btn-label">Connections</span></button><button className="wide-btn" data-api-live-action="true" onClick={() => { setBoardSyncTab('history'); setBoardSyncOpen(true); }}><FileText size={13} /><span className="btn-label">Import history</span></button></div>
                  ) : card.actions && card.actions.length > 0 && (
                    <div className={card.actions.length === 1 ? 'btn-row' : 'dual-row'} style={card.actions.length === 1 ? { marginTop: "auto" } : {}}>
                      {card.actions.map((action, i) => (
                        <button
                          key={i}
                          className={card.actions!.length === 1 ? 'wide-btn' : (i === 0 ? 'low-btn' : 'wide-btn')}
                          style={card.actions!.length === 1 ? { marginTop: "auto" } : {}}
                          onClick={() => {
                            const key = action.onClick ? String(action.onClick) : `${card.id}--${action.label.toLowerCase().replace(/\s+/g, '-')}`;
                            handleCardAction(key);
                          }}
                        >
                          {(() => {
                            const Icons: Record<string, React.ComponentType<{ size?: number }>> = {
                              ListFilter: ListFilter, UserPlus: UserPlus, CheckCircle: CheckCircle,
                              Target: Target, Sparkles: Sparkles, Zap: Zap, Eye: Eye,
                              Wand2: Wand2, FolderOpen: FolderOpen, Bot: Bot,
                              Play: Play, Upload: Upload, RefreshCw: RefreshCw,
                              Settings: Settings, Share2: Share2, Link2: Link2,
                              Send: Send, Calendar: Calendar, Mail: Mail,
                              BarChart3: BarChart3, FileText: FileText,
                              ScrollText: ScrollText, ShieldCheck: ShieldCheck,
                              AlertTriangle: AlertTriangle, RotateCcw: RotateCcw,
                              Layers: Layers, BookOpen: BookOpen,
                            };
                            const IconComp = Icons[action.icon] || Sparkles;
                            return <IconComp size={13} />;
                          })()}
                          <span className="btn-label">{action.label}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </React.Fragment>
          ))
        ) : (
          // Fallback: static hardcoded cards while loading
          <>
            <article className="card span-6">
              <div className="card-head">
                <div><div className="card-title">Story Inbox</div><div className="card-sub">Pending triage · this sprint</div></div>
                <span className="mini-icon"><RotateCw size={13} /></span>
              </div>
              <div className="big-num">— <span className="unit">stories</span></div>
              <div className="tiny">Loading card data…</div>
            </article>
            <article className="card span-3">
              <div className="card-head">
                <div><div className="card-title">AC Coverage</div><div className="card-sub accent-amber">Loading…</div></div>
                <span className="mini-icon"><Target size={13} /></span>
              </div>
              <div className="metric-row" style={{ marginTop: "12px" }}>
                <div className="metric-main" style={{ fontSize: "1.3rem" }}>—</div>
                <div className="metric-fade">%</div>
              </div>
            </article>
            <article className="card span-3">
              <div className="card-head"><div><div className="card-title">Conflict Radar</div><div className="card-sub accent-red">Loading…</div></div></div>
              <div className="metric-row"><div className="metric-main">—</div><div className="metric-fade">active</div></div>
            </article>
          </>
        )}
      </section>
      ) : isStakeholder ? (
      <section className="dashboard-grid">
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Portfolio Health</div><div className="card-sub">Project KPI roll-up · mapped portfolio evidence</div></div>
            <span className="mini-icon"><RefreshCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Portfolio Health')?.metric.value ?? 'N/A'} <span className="unit">{liveCard('Portfolio Health')?.metric.label ?? 'portfolio metric'}</span></div>
          <div className="tiny">{liveCard('Portfolio Health')?.description ?? 'N/A · project KPI definitions and source values are not connected.'}</div>
          <div className="large-chart">
            <SparklineChart gradientId="lg-exec" startColor="#8291be" endColor="#8291be" path="M20 50 L110 50 L175 50 L258 50 L334 50 L417 50 L480 50 L582 50" />
          </div>
          <div className="status-line">Portfolio trend · N/A</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('stakeholder-portfolio')}><Briefcase size={13} /><span className="btn-label">Portfolio View</span></button>
            <button className="ghost" disabled title="Board pack generation is not connected"><Download size={13} /><span className="btn-label">Board pack unavailable</span></button>
            <AskRIButton className="ghost" title="Portfolio Health" subtitle="Project KPI roll-up" metric={liveCard('Portfolio Health')?.metric.value ?? 'N/A'} context={liveCard('Portfolio Health')?.description ?? 'N/A · portfolio telemetry is not connected'} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head">
            <div><div className="card-title">Risk Snapshot</div><div className="card-sub">{liveCard('Risk Snapshot')?.description ?? 'N/A · security findings are unavailable'}</div></div>
            <span className="mini-icon accent-red"><AlertTriangle size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Risk Snapshot')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Risk Snapshot')?.metric.label ?? 'open findings'}</div>
          </div>
          {liveCard('Risk Snapshot')?.status_line && <div className="status-line">{liveCard('Risk Snapshot')?.status_line}</div>}
          <div className="prog-list" style={{ marginTop: "8px" }}>
            {liveCard('Risk Snapshot')?.details?.map((row, index) => <div className="line-item" key={`${row.label}-${index}`}><span>{row.label}</span><span style={{minWidth: 0, overflowWrap: 'anywhere', textAlign: 'right'}}>{row.value}</span></div>)}
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head"><div><div className="card-title">Compliance</div><div className="card-sub">{liveCard('Compliance')?.description ?? 'N/A · no mapped control evidence'}</div></div></div>
          <div className="metric-row"><div className="metric-main">{liveCard('Compliance')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Compliance')?.metric.label ?? 'mapped controls with evidence'}</div></div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            {liveCard('Compliance')?.details?.map((row, index) => <div className="line-item" key={`${row.label}-${index}`}><span>{row.label}</span><span style={{minWidth: 0, overflowWrap: 'anywhere', textAlign: 'right'}}>{row.value}</span></div>)}
          </div>
        </article>
      </section>
      ) : isQA ? (
      cardSet ? (
      <section className="dashboard-grid">
        {cardSet.sections.map((section) => (
          <React.Fragment key={section.id}>
            {section.title && <div className="section-lbl"><span>{section.title}</span></div>}
            {section.cards.map((card) => (
              <article key={card.id} data-card-id={card.id} className={`card span-${card.span || 4}`}>
                <div className="card-head">
                  <div>
                    <div className="card-title">{card.title}</div>
                    <div className="card-sub">{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project data'}</div>
                  </div>
                  <span className="mini-icon">
                    {(() => {
                      const Icons: Record<string, React.ComponentType<{ size?: number }>> = {
                        Inbox: Inbox, Target: Target, GitBranch: GitBranch,
                        Wand2: Wand2, FileCode: FileCode, ShieldCheck: ShieldCheck,
                        Brain: Brain, Users: Users, Mic: Mic,
                        RotateCcw: RotateCcw, BarChart2: BarChart2,
                        AlertTriangle: AlertTriangle, Briefcase: Briefcase,
                        Layers: Layers, Link2: Link2, Play: Play,
                        Eye: Eye, FileText: FileText,
                        Network: Network, Bug: Bug, Shield: Shield,
                        UserCheck: UserCheck, Shuffle: Shuffle,
                      };
                      const IconComp = Icons[card.icon] || AlertTriangle;
                      return <IconComp size={13} />;
                    })()}
                  </span>
                </div>
                {(
                  <div className="metric-row" style={{ marginTop: "8px" }}>
                    <div className="metric-main" style={{ fontSize: "1.3rem" }}>
                      {liveCard(card.title, card.id)?.metric.value ?? 'N/A'}
                    </div>
                    <div className="metric-fade">{liveCard(card.title, card.id)?.metric.label ?? 'unmapped project metric'}</div>
                  </div>
                )}
                {(
                  <div className="tiny" style={{ marginTop: "3px", lineHeight: "1.6" }}>{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project data'}</div>
                )}
                {(
                  <div className="status-line" style={{ marginTop: "8px" }}>{liveCard(card.title, card.id)?.status_line ?? 'N/A · no mapped project status'}</div>
                )}
                {card.highlightBox && (
                  <div className="push-box" style={{
                    marginTop: "10px",
                    background: 'rgba(108,140,200,0.06)',
                    borderColor: 'rgba(108,140,200,0.14)'
                  }}>
                    <span style={{color: 'var(--muted-2)'}}>{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project evidence'}</span>
                  </div>
                )}
                {liveCard(card.title, card.id)?.details?.map((row, i) => (
                  <div className="line-item" key={`${row.label}-${i}`} style={i === 0 ? { marginTop: "8px" } : {}}>
                    <span>{row.label}</span><span>{row.value}</span>
                  </div>
                ))}
                {card.title === 'Defect Trend' ? (
                  <div className="btn-row"><button className="wide-btn" data-api-live-action="true" onClick={() => setDefectTrendScope(scriptReviewScope)}><BarChart3 size={13} /><span className="btn-label">Review defect trend</span></button><button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span className="btn-label">Refresh evidence</span></button></div>
                ) : card.title === 'Sprint QA Gate' ? (
                  <div className="btn-row"><button className="wide-btn" disabled={!currentProjectId} onClick={() => setSprintQAGateScope(scriptReviewScope)}><ShieldCheck size={13} /><span className="btn-label">Configure sprint QA evidence</span></button><button className="low-btn" onClick={() => handleCardAction('qa-gate')}><Eye size={13} /><span className="btn-label">Review separate release gates</span></button></div>
                ) : ['AC Test Coverage', 'Test Traceability'].includes(card.title) ? (
                  <div className="btn-row"><button className="wide-btn" onClick={() => {
                    if (card.title === 'AC Test Coverage') { setAcCoverageTab('coverage'); setAcCoverageOpen(true); }
                    else { setTraceTab('matrix'); setTraceModalOpen(true); }
                  }}><Link2 size={13} /><span className="btn-label">Review saved requirement links</span></button></div>
                ) : /(?:approval queue|approval backlog|test review queue)/i.test(card.title) ? (
                  <div className="btn-row"><button className="wide-btn" onClick={() => setGeneratedReviewScope(scriptReviewScope)}><FileText size={13} /><span className="btn-label">Review generated cases</span></button></div>
                ) : card.title === 'Test Coverage' ? (
                  <div className="btn-row">
                    <button className="wide-btn" onClick={() => setTestHistoryScope(scriptReviewScope)}><Eye size={13} /><span className="btn-label">View test evidence</span></button>
                    <button className="wide-btn" onClick={() => setGeneratedReviewScope(scriptReviewScope)}><FileText size={13} /><span className="btn-label">Review generated cases</span></button>
                  </div>
                ) : card.actions && card.actions.length > 0 && (
                  <div className={card.actions.length === 1 ? 'btn-row' : 'dual-row'} style={card.actions.length === 1 ? { marginTop: "auto" } : {}}>
                    {card.actions.map((action, i) => (
                      <button
                        key={i}
                        className={card.actions!.length === 1 ? 'wide-btn' : (i === 0 ? 'low-btn' : 'wide-btn')}
                        style={card.actions!.length === 1 ? { marginTop: "auto" } : {}}
                        onClick={() => {
                          const key = action.onClick ? String(action.onClick) : `${card.id}--${action.label.toLowerCase().replace(/\s+/g, '-')}`;
                          handleCardAction(key);
                        }}
                      >
                        {(() => {
                          const Icons: Record<string, React.ComponentType<{ size?: number }>> = {
                            ListFilter: ListFilter, UserPlus: UserPlus, CheckCircle: CheckCircle,
                            Target: Target, Sparkles: Sparkles, Zap: Zap, Eye: Eye,
                            Wand2: Wand2, FolderOpen: FolderOpen, Bot: Bot,
                            Play: Play, Upload: Upload, RefreshCw: RefreshCw,
                            Settings: Settings, Share2: Share2, Link2: Link2,
                            Send: Send, Calendar: Calendar, Mail: Mail,
                            BarChart3: BarChart3, FileText: FileText,
                            ScrollText: ScrollText, ShieldCheck: ShieldCheck,
                            AlertTriangle: AlertTriangle, RotateCcw: RotateCcw,
                            Layers: Layers, BookOpen: BookOpen,
                          };
                          const IconComp = Icons[action.icon] || Sparkles;
                          return <IconComp size={13} />;
                        })()}
                        <span className="btn-label">{action.label}</span>
                      </button>
                    ))}
                  </div>
                )}
                {card.title === 'AI Spend & Budget' && <div className="btn-row"><button className="wide-btn" data-api-live-action="true"
                  onClick={() => setAiUsageScope(scriptReviewScope)}><BarChart3 size={13} /><span className="btn-label">Review AI usage</span></button></div>}
              </article>
            ))}
          </React.Fragment>
        ))}
      </section>
      ) : (
      <section className="dashboard-grid">
        <article className="card span-6">
            <div className="card-head">
            <div><div className="card-title">Test Coverage</div><div className="card-sub">Coverage reports from connected test sources</div></div>
            <span className="mini-icon"><RotateCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Test Coverage')?.metric.value ?? 'N/A'}</div>
          <div className="tiny">{liveCard('Test Coverage')?.description ?? 'N/A · coverage reports are not connected.'}</div>
          <div className="large-chart">
            <SparklineChart gradientId="lg-qa" startColor="#8291be" endColor="#8291be" path="M20 50 L110 50 L175 50 L258 50 L334 50 L417 50 L480 50 L582 50" />
          </div>
          <div className="status-line">Test trend and stale-test history · N/A</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('qa-run-scan')}><Eye size={13} /><span className="btn-label">View test evidence</span></button>
            <button className="ghost" onClick={() => handleCardAction('qa-regenerate')}><FileText size={13} /><span className="btn-label">Review generated cases</span></button>
            <AskRIButton className="ghost" title="Test Coverage" subtitle="Coverage reports from connected sources" metric={liveCard('Test Coverage')?.metric.value ?? 'N/A'} context={liveCard('Test Coverage')?.description ?? 'N/A · coverage reports are not connected'} />
          </div>
        </article>

        <article className="card span-3">
            <div className="card-head">
            <div><div className="card-title">My Test Queue</div><div className="card-sub">Open test cases assigned to your account</div></div>
            <span className="mini-icon"><ListChecks size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('My Test Queue')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('My Test Queue')?.metric.label ?? 'assigned tests'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Test case</span><span>{testQueueDetail('Test case')}</span></div>
            <div className="line-item"><span>Test state</span><span>{testQueueDetail('Test state')}</span></div>
            <div className="line-item"><span>Assignee</span><span>{testQueueDetail('Assignee')}</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('qa-review')}><FileText size={13} /><span className="btn-label">Review All</span></button>
            <AskRIButton className="wide-btn" title="My Test Queue" subtitle="Open test cases assigned to your account" metric={liveCard('My Test Queue')?.metric.value ?? 'N/A'} context={liveCard('My Test Queue')?.description ?? 'N/A · test-case assignments are not connected'} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head"><div><div className="card-title">Pipeline Status</div><div className="card-sub">Connected CI execution records</div></div></div>
          <div className="metric-row"><div className="metric-main">{liveCard('Pipeline Status')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Pipeline Status')?.metric.label ?? 'pipeline runs'}</div></div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Scheduled</span><span>{liveCardDetail('Pipeline Status', 'Scheduled')}</span></div>
            <div className="line-item"><span>Triggered</span><span>{liveCardDetail('Pipeline Status', 'Triggered')}</span></div>
            <div className="line-item"><span>Manual</span><span>{liveCardDetail('Pipeline Status', 'Manual')}</span></div>
            <div className="line-item"><span>Last pass rate</span><span>{liveCardDetail('Pipeline Status', 'Last pass rate')}</span></div>
          </div>
        </article>
      </section>
      )
      ) : isReleaseManager ? (
      <section className="dashboard-grid">
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Release Pipeline</div><div className="card-sub">Connected CI/CD pipeline activity</div></div>
            <span className="mini-icon"><RotateCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Release Pipeline')?.metric.value ?? 'N/A'} <span className="unit">{liveCard('Release Pipeline')?.metric.label ?? 'pipeline runs'}</span></div>
          <div className="tiny">{liveCard('Release Pipeline')?.description ?? 'N/A · release records and decisions are not connected.'}</div>
          <CardEvidenceDetails card={liveCard('Release Pipeline')} />
          <div className="status-line">{liveCard('Release Pipeline')?.status_line ?? 'No current pipeline evidence returned.'}</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('rm-pipeline')}><ArrowRight size={13} /><span className="btn-label">View Pipeline</span></button>
            <button className="ghost" onClick={() => handleCardAction('rm-gates')}><ShieldCheck size={13} /><span className="btn-label">Check Gates</span></button>
            <AskRIButton className="ghost" title="Release Pipeline" subtitle="Connected CI/CD pipeline activity" metric={liveCard('Release Pipeline')?.metric.value ?? 'N/A'} context={[liveCard('Release Pipeline')?.description ?? 'N/A · pipeline records are not connected', ...(liveCard('Release Pipeline')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head">
            <div><div className="card-title">Promotion Gates</div><div className="card-sub">{liveCard('Promotion Gates')?.description ?? 'No current promotion-gate evaluation is available.'}</div></div>
            <span className="mini-icon accent-amber"><ShieldCheck size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Promotion Gates')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Promotion Gates')?.metric.label ?? 'evaluated gates'}</div>
          </div>
          <CardEvidenceDetails card={liveCard('Promotion Gates')} />
          <div className="tiny">{liveCard('Promotion Gates')?.status_line ?? 'No measured value returned.'}</div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('rm-review-gate')}><ArrowRight size={13} /><span className="btn-label">Review Gate</span></button>
            <AskRIButton className="wide-btn" title="Promotion Gates" subtitle="Persisted policy evaluations" metric={liveCard('Promotion Gates')?.metric.value ?? 'N/A'} context={[liveCard('Promotion Gates')?.description ?? 'N/A · promotion-gate evidence is not connected', ...(liveCard('Promotion Gates')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head"><div><div className="card-title">Environment Health</div><div className="card-sub">{liveCard('Environment Health')?.description ?? 'N/A · environment telemetry is not connected'}</div></div></div>
          <div className="metric-row"><div className="metric-main">{liveCard('Environment Health')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Environment Health')?.metric.label ?? 'environment status'}</div></div>
          <CardEvidenceDetails card={liveCard('Environment Health')} />
        </article>
      </section>
      ) : isEngManager ? (
      <section className="dashboard-grid">
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Team Velocity</div><div className="card-sub">{liveCard('Team Velocity')?.description ?? 'N/A · work-item transition history is not connected'}</div></div>
            <span className="mini-icon"><RotateCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Team Velocity')?.metric.value ?? 'N/A'} <span className="unit">{liveCard('Team Velocity')?.metric.label ?? 'velocity'}</span></div>
          <div className="tiny">{liveCard('Team Velocity')?.description ?? 'N/A · work-item transition history is not connected'}</div>
          <div className="large-chart">
            <SparklineChart gradientId="lg-em" startColor="#e56c73" endColor="#f0a0a5" path="M20 50 L110 50 L175 50 L258 50 L334 50 L417 50 L480 50 L582 50" />
          </div>
          <div className="status-line">{liveCard('Team Velocity')?.status_line ?? 'No measured value returned'}</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('em-velocity')}><BarChart2 size={13} /><span className="btn-label">Velocity Report</span></button>
            <button className="ghost" onClick={() => handleCardAction('em-squad')}><Users size={13} /><span className="btn-label">Squad View</span></button>
            <AskRIButton className="ghost" title="Team Velocity" subtitle={liveCard('Team Velocity')?.description ?? 'N/A'} metric={liveCard('Team Velocity')?.metric.value ?? 'N/A'} context={liveCard('Team Velocity')?.description ?? 'No live velocity data is available.'} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head">
            <div><div className="card-title">Sprint Health</div><div className="card-sub">{liveCard('Sprint Health')?.description ?? 'N/A · sprint snapshots are not connected'}</div></div>
            <span className="mini-icon accent-amber"><AlertTriangle size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Sprint Health')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Sprint Health')?.metric.label ?? 'sprint health'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Active sprint</span><span>{liveCardDetail('Sprint Health', 'Active sprint')}</span></div>
            <div className="line-item"><span>At-risk sprints</span><span>{liveCardDetail('Sprint Health', 'At-risk sprints')}</span></div>
            <div className="line-item"><span>Blockers</span><span>{liveCardDetail('Sprint Health', 'Blockers')}</span></div>
            <div className="line-item"><span>Carry-over items</span><span>{liveCardDetail('Sprint Health', 'Carry-over items')}</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('em-blockers')}><Zap size={13} /><span className="btn-label">Review sprint blockers</span></button>
            <AskRIButton className="wide-btn" title="Sprint Health" subtitle={liveCard('Sprint Health')?.description ?? 'N/A'} metric={liveCard('Sprint Health')?.metric.value ?? 'N/A'} context={liveCard('Sprint Health')?.description ?? 'No live sprint-health data is available.'} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head"><div><div className="card-title">Team Capacity</div><div className="card-sub">{liveCard('Team Capacity')?.description ?? 'N/A · team capacity inputs are not connected'}</div></div></div>
          <div className="metric-row"><div className="metric-main">{liveCard('Team Capacity')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Team Capacity')?.metric.label ?? 'capacity'}</div></div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Configured capacity</span><span>{liveCardDetail('Team Capacity', 'Configured capacity') ?? 'N/A'}</span></div>
            <div className="line-item"><span>Allocated capacity</span><span>{liveCardDetail('Team Capacity', 'Allocated capacity') ?? 'N/A'}</span></div>
            <div className="line-item"><span>Team availability</span><span>{liveCardDetail('Team Capacity', 'Team availability') ?? 'N/A'}</span></div>
            <div className="line-item"><span>Capacity period</span><span>{liveCardDetail('Team Capacity', 'Capacity period') ?? 'N/A'}</span></div>
          </div>
        </article>
      </section>
      ) : isAdmin ? (
      <section className="dashboard-grid">
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Platform Health</div><div className="card-sub">{liveCard('Platform Health')?.description ?? 'N/A · platform telemetry is not connected'}</div></div>
            <span className="mini-icon"><RotateCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Platform Health')?.metric.value ?? 'N/A'} <span className="unit">{liveCard('Platform Health')?.metric.label ?? 'platform status'}</span></div>
          <div className="tiny">{liveCard('Platform Health')?.description ?? 'N/A · platform telemetry is not connected'}</div>
          <div className="large-chart">
            <SparklineChart gradientId="lg-admin" startColor="#f472b6" endColor="#c084fc" path="M20 50 L110 50 L175 50 L258 50 L334 50 L417 50 L480 50 L582 50" />
          </div>
          <div className="status-line">{liveCard('Platform Health')?.status_line ?? 'No measured value returned'}</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('admin-workspace')}><Briefcase size={13} /><span className="btn-label">Review platform evidence</span></button>
            <button className="ghost" disabled title="A platform-wide report is not available"><Download size={13} /><span className="btn-label">Platform report unavailable</span></button>
            <AskRIButton className="ghost" title="Platform Health" subtitle={liveCard('Platform Health')?.description ?? 'N/A'} metric={liveCard('Platform Health')?.metric.value ?? 'N/A'} context={liveCard('Platform Health')?.description ?? 'No live platform-health data is available.'} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head">
            <div><div className="card-title">Workspace Members</div><div className="card-sub">{liveCard('Workspace Members')?.description ?? 'N/A · workspace membership is unavailable'}</div></div>
            <span className="mini-icon"><Users size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Workspace Members')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Workspace Members')?.metric.label ?? 'workspace members'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Active members</span><span>{liveCardDetail('Workspace Members', 'Active members')}</span></div>
            <div className="line-item"><span>Inactive members</span><span>{liveCardDetail('Workspace Members', 'Inactive members')}</span></div>
            <div className="line-item"><span>Pending invitations</span><span>{liveCardDetail('Workspace Members', 'Pending invitations')}</span></div>
            {memberRoleRows.length ? memberRoleRows.map((row, index) => <div className="line-item" key={`${row.label}-${index}`}><span>{row.label}</span><span>{row.value}</span></div>) : <div className="line-item"><span>Role assignments</span><span>N/A</span></div>}
          </div>
          <p className="tiny">Active means saved account status, not recent activity. Memberships are stored by EngOS, not a directory-sync timestamp.</p>
          <div className="btn-row">
            <button className="wide-btn" disabled={!currentWorkspaceId} onClick={() => setMembersDirectoryOpen(true)}><Users size={13} /><span className="btn-label">View members</span></button>
            <AskRIButton className="wide-btn" title="Workspace Members" subtitle={liveCard('Workspace Members')?.description ?? 'N/A'} metric={liveCard('Workspace Members')?.metric.value ?? 'N/A'} context={liveCard('Workspace Members')?.description ?? 'No live workspace membership data is available.'} />
          </div>
        </article>

        <article className="card span-3">
        <div className="card-head"><div><div className="card-title">System Status</div><div className="card-sub">{liveCard('System Status')?.description ?? 'N/A · system health is unavailable'}</div></div></div>
          <div className="metric-row" style={{ flexWrap: 'wrap' }}><div className="metric-main">{liveCard('System Status')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('System Status')?.metric.label ?? 'system status'}</div></div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            {['API health', 'Database health', 'Redis queue/cache', 'Integration sync', 'Usage telemetry'].map(label => (
              <div className="line-item" key={label}><span>{label}</span><span>{liveCardDetail('System Status', label)}</span></div>
            ))}
          </div>
        </article>
      </section>
      ) : isSDET ? (
      cardSet ? (
      <section className="dashboard-grid">
        {cardSet.sections.map((section) => (
          <React.Fragment key={section.id}>
            {section.title && <div className="section-lbl"><span>{section.title}</span></div>}
            {section.cards.map((card) => (
              <article key={card.id} data-card-id={card.id} className={`card span-${card.span || 4}`}>
                <div className="card-head">
                  <div>
                    <div className="card-title">{card.title}</div>
                    <div className="card-sub">{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project data'}</div>
                  </div>
                  <span className="mini-icon">
                    {(() => {
                      const Icons: Record<string, React.ComponentType<{ size?: number }>> = {
                        Inbox: Inbox, Target: Target, GitBranch: GitBranch,
                        Wand2: Wand2, FileCode: FileCode, ShieldCheck: ShieldCheck,
                        Brain: Brain, Users: Users, Mic: Mic,
                        RotateCcw: RotateCcw, BarChart2: BarChart2,
                        AlertTriangle: AlertTriangle, Briefcase: Briefcase,
                        Layers: Layers, Link2: Link2, Play: Play,
                        Eye: Eye, FileText: FileText,
                        Network: Network, Bug: Bug, Shield: Shield,
                        UserCheck: UserCheck, Shuffle: Shuffle,
                        Bot: Bot, Activity: Activity, RefreshCw: RefreshCw,
                        Zap: Zap, ListChecks: ListChecks, CheckSquare: CheckSquare,
                      };
                      const IconComp = Icons[card.icon] || AlertTriangle;
                      return <IconComp size={13} />;
                    })()}
                  </span>
                </div>
                {(
                  <div className="metric-row" style={{ marginTop: "8px" }}>
                    <div className="metric-main" style={{ fontSize: "1.3rem" }}>
                      {liveCard(card.title, card.id)?.metric.value ?? 'N/A'}
                    </div>
                    <div className="metric-fade">{liveCard(card.title, card.id)?.metric.label ?? 'unmapped project metric'}</div>
                  </div>
                )}
                {(
                  <div className="tiny" style={{ marginTop: "3px", lineHeight: "1.6" }}>{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project data'}</div>
                )}
                {(
                  <div className="status-line" style={{ marginTop: "8px" }}>{liveCard(card.title, card.id)?.status_line ?? 'N/A · no mapped project status'}</div>
                )}
                {card.highlightBox && !['CI Pipeline Status', 'Flaky Test Register'].includes(card.title) && (
                  <div className="push-box" style={{
                    marginTop: "10px",
                    background: 'rgba(108,140,200,0.06)',
                    borderColor: 'rgba(108,140,200,0.14)'
                  }}>
                    <span style={{color: 'var(--muted-2)'}}>{liveCard(card.title, card.id)?.description ?? 'N/A · no mapped project evidence'}</span>
                  </div>
                )}
                {liveCard(card.title, card.id)?.details?.map((row, i) => (
                  <div className="line-item" key={`${row.label}-${i}`} style={i === 0 ? { marginTop: "8px" } : {}}>
                    <span>{row.label}</span><span>{row.value}</span>
                  </div>
                ))}
                {['Script Review Queue', 'Automation Coverage'].includes(card.title) ? (
                  <div className="btn-row">
                    <button className="wide-btn" data-api-live-action="true" onClick={() => setOpenScriptReviewScope(scriptReviewScope)}><FileCode size={13} /><span className="btn-label">{card.title === 'Script Review Queue' ? 'Review scripts' : 'Review automation evidence'}</span></button>
                    {card.title === 'Automation Coverage' && <button className="wide-btn" onClick={() => setGeneratedReviewScope(scriptReviewScope)}><FileText size={13} /><span className="btn-label">Review generated cases</span></button>}
                  </div>
                ) : ['CI Pipeline Status', 'Flaky Test Register'].includes(card.title) ? (
                  <div className="btn-row">
                    <button className="wide-btn" disabled={!cardSeeds || cardSeeds.status === 'loading'} onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span className="btn-label">Refresh evidence</span></button>
                    <button className="wide-btn" onClick={() => setView('quality')}><BarChart2 size={13} /><span className="btn-label">View quality evidence</span></button>
                    {card.title === 'CI Pipeline Status' && <button className="wide-btn" onClick={() => setTestHistoryScope(scriptReviewScope)}><Eye size={13} /><span className="btn-label">View test evidence</span></button>}
                  </div>
                ) : card.actions && card.actions.length > 0 && (
                  <div className={card.actions.length === 1 ? 'btn-row' : 'dual-row'} style={card.actions.length === 1 ? { marginTop: "auto" } : {}}>
                    {card.actions.map((action, i) => (
                      <button
                        key={i}
                        className={card.actions!.length === 1 ? 'wide-btn' : (i === 0 ? 'low-btn' : 'wide-btn')}
                        style={card.actions!.length === 1 ? { marginTop: "auto" } : {}}
                        onClick={() => {
                          const key = action.onClick ? String(action.onClick) : `${card.id}--${action.label.toLowerCase().replace(/\s+/g, '-')}`;
                          handleCardAction(key);
                        }}
                      >
                        {(() => {
                          const Icons: Record<string, React.ComponentType<{ size?: number }>> = {
                            ListFilter: ListFilter, UserPlus: UserPlus, CheckCircle: CheckCircle,
                            Target: Target, Sparkles: Sparkles, Zap: Zap, Eye: Eye,
                            Wand2: Wand2, FolderOpen: FolderOpen, Bot: Bot,
                            Play: Play, Upload: Upload, RefreshCw: RefreshCw,
                            Settings: Settings, Share2: Share2, Link2: Link2,
                            Send: Send, Calendar: Calendar, Mail: Mail,
                            BarChart3: BarChart3, FileText: FileText,
                            ScrollText: ScrollText, ShieldCheck: ShieldCheck,
                            AlertTriangle: AlertTriangle, RotateCcw: RotateCcw,
                            Layers: Layers, BookOpen: BookOpen, Search: Sparkles,
                            Wrench: Wrench,
                          };
                          const IconComp = Icons[action.icon] || Sparkles;
                          return <IconComp size={13} />;
                        })()}
                        <span className="btn-label">{action.label}</span>
                      </button>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </React.Fragment>
        ))}
      </section>
      ) : (
      <section className="dashboard-grid">
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Test Automation Health</div><div className="card-sub">{liveCard('Test Automation Health')?.description ?? 'N/A · test-run and coverage sources are not connected'}</div></div>
            <span className="mini-icon"><RotateCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Test Automation Health')?.metric.value ?? 'N/A'} <span className="unit">{liveCard('Test Automation Health')?.metric.label ?? 'test health'}</span></div>
          <div className="tiny">{liveCard('Test Automation Health')?.description ?? 'N/A · test-run and coverage sources are not connected'}</div>
          <div className="large-chart">
            <SparklineChart gradientId="lg-sdet" startColor="#38bdf8" endColor="#7dd3fc" path="M20 50 L110 50 L175 50 L258 50 L334 50 L417 50 L480 50 L582 50" />
          </div>
          <div className="status-line">{liveCard('Test Automation Health')?.status_line ?? 'No measured value returned'}</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('sdet-run-scan')}><Eye size={13} /><span className="btn-label">View test evidence</span></button>
            <button className="ghost" onClick={() => handleCardAction('sdet-regenerate')}><FileText size={13} /><span className="btn-label">Review generated cases</span></button>
            <AskRIButton className="ghost" title="Test Automation Health" subtitle={liveCard('Test Automation Health')?.description ?? 'N/A'} metric={liveCard('Test Automation Health')?.metric.value ?? 'N/A'} context={liveCard('Test Automation Health')?.description ?? 'No live test automation data is available.'} />
          </div>
        </article>
        <article className="card span-3">
          <div className="card-head">
            <div><div className="card-title">Framework Status</div><div className="card-sub">{liveCard('Framework Status')?.description ?? 'N/A · framework evaluation data is not connected'}</div></div>
            <span className="mini-icon accent-green"><Zap size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Framework Status')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Framework Status')?.metric.label ?? 'framework status'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Framework evaluation</span><span>N/A</span></div>
            <div className="line-item"><span>Golden-set comparison</span><span>N/A</span></div>
            <div className="line-item"><span>Self-healing events</span><span>N/A</span></div>
            <div className="line-item"><span>Flake rate</span><span>N/A</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('sdet-framework')}><ScrollText size={13} /><span className="btn-label">Framework Report</span></button>
            <AskRIButton className="wide-btn" title="Framework Status" subtitle={liveCard('Framework Status')?.description ?? 'N/A'} metric={liveCard('Framework Status')?.metric.value ?? 'N/A'} context={liveCard('Framework Status')?.description ?? 'No live framework-evaluation data is available.'} />
          </div>
        </article>
        <article className="card span-3">
          <div className="card-head"><div><div className="card-title">Pipeline Runs</div><div className="card-sub">{liveCard('Pipeline Runs')?.description ?? 'N/A · pipeline execution records are not connected'}</div></div></div>
          <div className="metric-row"><div className="metric-main">{liveCard('Pipeline Runs')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Pipeline Runs')?.metric.label ?? 'pipeline runs'}</div></div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Scheduled runs</span><span>{liveCardDetail('Pipeline Runs', 'Scheduled runs')}</span></div>
            <div className="line-item"><span>Triggered runs</span><span>{liveCardDetail('Pipeline Runs', 'Triggered runs')}</span></div>
            <div className="line-item"><span>Manual runs</span><span>{liveCardDetail('Pipeline Runs', 'Manual runs')}</span></div>
            <div className="line-item"><span>Provider-generated (trigger unspecified)</span><span>{liveCardDetail('Pipeline Runs', 'Provider-generated runs (trigger unspecified)')}</span></div>
            <div className="line-item"><span>Test pass rate (Quality Trends)</span><span>{liveCardDetail('Pipeline Runs', 'Test pass rate (Quality Trends)')}</span></div>
            <div className="line-item"><span>Average duration</span><span>{liveCardDetail('Pipeline Runs', 'Average duration')}</span></div>
          </div>
        </article>
      </section>
      )) : isDevSecOps ? (
      <section className="dashboard-grid">
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Security &amp; Compliance</div><div className="card-sub">{liveCard('Security & Compliance')?.description ?? 'N/A · security and control evidence is not connected'}</div></div>
            <span className="mini-icon"><RotateCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Security & Compliance')?.metric.value ?? 'N/A'} <span className="unit">{liveCard('Security & Compliance')?.metric.label ?? 'security posture'}</span></div>
          <div className="prog-list">
            {['Security findings', 'Static analysis', 'Secret scanning', 'Control mappings'].map((label) => (
              <div className="line-item" key={label}><span>{label}</span><span>{liveCardDetail('Security & Compliance', label)}</span></div>
            ))}
          </div>
          <div className="status-line">{liveCard('Security & Compliance')?.status_line ?? 'No measured value returned'}</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('dso-audit')}><ShieldCheck size={13} /><span className="btn-label">View scan findings</span></button>
            <button className="ghost" disabled title="Secret rotation is not connected"><RefreshCw size={13} /><span className="btn-label">Rotation unavailable</span></button>
            <AskRIButton className="ghost" title="Security & Compliance" subtitle={liveCard('Security & Compliance')?.description ?? 'N/A'} metric={liveCard('Security & Compliance')?.metric.value ?? 'N/A'} context={liveCard('Security & Compliance')?.description ?? 'No live security evidence is available.'} />
          </div>
        </article>
        <article className="card span-3">
          <div className="card-head">
            <div><div className="card-title">Compliance Posture</div><div className="card-sub">{liveCard('Compliance Posture')?.description ?? 'N/A · mapped control evidence is not connected'}</div></div>
            <span className="mini-icon accent-amber"><ShieldCheck size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Compliance Posture')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Compliance Posture')?.metric.label ?? 'verified controls'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Configured frameworks</span><span>{liveCardDetail('Compliance Posture', 'Configured frameworks')}</span></div>
            <div className="line-item"><span>Mapped controls</span><span>{liveCardDetail('Compliance Posture', 'Mapped controls')}</span></div>
            <div className="line-item"><span>Controls with evidence</span><span>{liveCardDetail('Compliance Posture', 'Controls with evidence')}</span></div>
            <div className="line-item"><span>Last audit time</span><span>N/A</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" disabled title="Compliance remediation is not connected"><RefreshCw size={13} /><span className="btn-label">Remediation unavailable</span></button>
            <AskRIButton className="wide-btn" title="Compliance Posture" subtitle={liveCard('Compliance Posture')?.description ?? 'N/A'} metric={liveCard('Compliance Posture')?.metric.value ?? 'N/A'} context={liveCard('Compliance Posture')?.description ?? 'No mapped compliance evidence is available.'} />
          </div>
        </article>
        <article className="card span-3">
          <div className="card-head"><div><div className="card-title">Secrets &amp; Keys</div><div className="card-sub">{liveCard('Secrets & Keys')?.description ?? 'N/A · secret-manager metadata is not connected'}</div></div></div>
          <div className="metric-row"><div className="metric-main">{liveCard('Secrets & Keys')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Secrets & Keys')?.metric.label ?? 'managed secrets'}</div></div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Secret manager</span><span>{liveCardDetail('Secrets & Keys', 'Secret manager')}</span></div>
            <div className="line-item"><span>Encryption at rest</span><span>{liveCardDetail('Secrets & Keys', 'Encryption at rest')}</span></div>
            <div className="line-item"><span>Auto-rotation</span><span>{liveCardDetail('Secrets & Keys', 'Auto-rotation')}</span></div>
            <div className="line-item"><span>SSO / SAML</span><span>{liveCardDetail('Secrets & Keys', 'SSO / SAML')}</span></div>
          </div>
        </article>
      </section>
      ) : (
      <section className="dashboard-grid">
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">AC Coverage</div><div className="card-sub">{liveCard('AC Coverage')?.description ?? 'N/A · persisted acceptance criteria are not available'}</div></div>
            <span className="mini-icon"><RotateCw size={13} /></span>
          </div>
          <div className="big-num">{liveCard('AC Coverage')?.metric.value ?? 'N/A'} <span className="unit">{liveCard('AC Coverage')?.metric.label ?? 'requirements with criteria'}</span></div>
          <div className="tiny">{liveCard('AC Coverage')?.description ?? 'N/A · persisted acceptance criteria are not available'}</div>
          <div className="large-chart">
            <SparklineChart gradientId="lg1" startColor="#4f79ea" endColor="#43d49f" path="M20 50 L110 50 L175 50 L258 50 L334 50 L417 50 L480 50 L582 50" />
          </div>
          <div className="status-line">{liveCard('AC Coverage')?.status_line ?? 'No measured value returned'}</div>
          <div className="btn-row">
            <button className="primary" onClick={() => handleCardAction('dev-coverage')}><Map size={13} /><span className="btn-label">Coverage Map</span></button>
            <button className="ghost" onClick={() => handleCardAction('dev-prs')}><GitPullRequest size={13} /><span className="btn-label">All PRs</span></button>
            <AskRIButton className="ghost" title="AC Coverage" subtitle={liveCard('AC Coverage')?.description ?? 'N/A'} metric={liveCard('AC Coverage')?.metric.value ?? 'N/A'} context={liveCard('AC Coverage')?.description ?? 'No live acceptance-criteria coverage data is available.'} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head">
            <div><div className="card-title">My Story</div><div className="card-sub">{liveCard('My Story')?.description ?? 'N/A · user-assigned work items are not available'}</div></div>
            <span className="mini-icon"><BookOpen size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "10px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('My Story')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('My Story')?.metric.label ?? 'assigned work item'}</div>
          </div>
          <div className="tiny" style={{ marginTop: "3px" }}>{liveCard('My Story')?.status_line ?? 'No measured value returned'}</div>
          <CardEvidenceDetails card={liveCard('My Story')} />
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('dsm-kpi')}><FileText size={13} /><span className="btn-label">Open Dev Brief</span></button>
            <AskRIButton className="wide-btn" title="My Story" subtitle={liveCard('My Story')?.description ?? 'N/A'} metric={liveCard('My Story')?.metric.value ?? 'N/A'} context={liveCard('My Story')?.description ?? 'No user-assigned work item is available.'} />
          </div>
        </article>

        <article className="card span-3">
          <div className="card-head"><div><div className="card-title">Code Health</div><div className="card-sub">{liveCard('Code Health')?.description ?? 'N/A · repository analysis results are not connected'}</div></div></div>
          <div className="metric-row"><div className="metric-main">{liveCard('Code Health')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Code Health')?.metric.label ?? 'health score'}</div></div>
          <CardEvidenceDetails card={liveCard('Code Health')} />
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('dev-code-health')}><BarChart2 size={13} /><span className="btn-label">View Code Health</span></button>
          </div>
        </article>
      </section>
      )}

      {(isDeveloper || isDevSecOps || isAdmin) && (
      <>
      <section className="dashboard-grid">
        <div className="section-lbl"><span>Monitoring</span></div>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Policy Findings</div><div className="card-sub">{liveCard('Policy Findings')?.description ?? 'N/A · security findings are not connected'}</div></div>
            <span className="mini-icon accent-red"><AlertTriangle size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Policy Findings')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Policy Findings')?.metric.label ?? 'open findings'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            {['Critical findings', 'High findings', 'Medium / low findings', 'Latest scan observed'].map(label => (
              <div className="line-item" key={label}><span>{label}</span><span style={{ minWidth: 0, overflowWrap: 'anywhere', textAlign: 'right' }}>{liveCardDetail('Policy Findings', label)}</span></div>
            ))}
          </div>
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" onClick={() => handleCardAction('dev-security')}><ShieldCheck size={13} /><span className="btn-label">Review imported findings</span></button>
            <AskRIButton className="wide-btn" title="Policy Findings" subtitle={liveCard('Policy Findings')?.description ?? 'N/A'} metric={liveCard('Policy Findings')?.metric.value ?? 'N/A'} context={liveCard('Policy Findings')?.description ?? 'No live policy findings are available.'} />
          </div>
        </article>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Pipeline Status</div><div className="card-sub">{liveCard('Pipeline Status')?.description ?? 'N/A · pipeline runs are not connected'}</div></div>
            <span className="mini-icon accent-blue"><Layers size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Pipeline Status')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Pipeline Status')?.metric.label ?? 'pipeline runs'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Passing runs</span><span>{liveCardDetail('Pipeline Status', 'Passing runs')}</span></div>
            <div className="line-item"><span>Failed runs</span><span>{liveCardDetail('Pipeline Status', 'Failed runs')}</span></div>
            <div className="line-item"><span>In-progress runs</span><span>{liveCardDetail('Pipeline Status', 'In-progress runs')}</span></div>
            <div className="line-item"><span>Gate evaluations</span><span>{liveCardDetail('Pipeline Status', 'Gate evaluations')}</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" onClick={() => setPipelineStatusScope(scriptReviewScope)}><Layers size={13} /><span className="btn-label">Review pipeline runs</span></button>
            <AskRIButton className="wide-btn" title="Pipeline Status" subtitle={liveCard('Pipeline Status')?.description ?? 'N/A'} metric={liveCard('Pipeline Status')?.metric.value ?? 'N/A'} context={liveCard('Pipeline Status')?.description ?? 'No live pipeline status is available.'} />
          </div>
        </article>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">AI Route &amp; Telemetry</div><div className="card-sub">{liveCard('AI Route & Telemetry')?.description ?? 'N/A · server route configuration is unavailable'}</div></div>
            <span className="mini-icon accent-purple"><Activity size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('AI Route & Telemetry')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('AI Route & Telemetry')?.metric.label ?? 'configured model'}</div>
          </div>
          <CardEvidenceDetails card={liveCard('AI Route & Telemetry')} />
          <div className="tiny">{liveCard('AI Route & Telemetry')?.status_line ?? 'Model configuration is unavailable.'}</div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => goTo('intelligence')}><Brain size={13} /><span className="btn-label">Open RI Chat</span></button>
            <AskRIButton className="wide-btn" title="AI Route & Telemetry" subtitle={liveCard('AI Route & Telemetry')?.description ?? 'N/A'} metric={liveCard('AI Route & Telemetry')?.metric.value ?? 'N/A'} context={liveCard('AI Route & Telemetry')?.description ?? 'Usage and cost telemetry is not available.'} />
          </div>
        </article>
      </section>
      {isDeveloper && <section className="dashboard-grid">
        <div className="section-lbl"><span>My Queue</span></div>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">My PRs</div><div className="card-sub">{liveCard('My PRs')?.description ?? 'N/A · user assignment data is not connected'}</div></div>
            <span className="mini-icon accent-blue"><GitPullRequest size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('My PRs')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('My PRs')?.metric.label ?? 'authored or assigned pull requests'}</div>
          </div>
          <CardEvidenceDetails card={liveCard('My PRs')} />
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" onClick={() => handleCardAction('dev-prs')}><GitPullRequest size={13} /><span className="btn-label">View my pull requests</span></button>
          </div>
        </article>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Review Requests</div><div className="card-sub">{liveCard('Review Requests')?.description ?? 'N/A · reviewer assignment data is not connected'}</div></div>
            <span className="mini-icon accent-green"><CheckSquare size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Review Requests')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Review Requests')?.metric.label ?? 'pending reviews'}</div>
          </div>
          <CardEvidenceDetails card={liveCard('Review Requests')} />
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" onClick={() => handleCardAction('dev-review-requests')}><Eye size={13} /><span className="btn-label">View review queue</span></button>
          </div>
        </article>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Upcoming</div><div className="card-sub">{liveCard('Upcoming')?.description ?? 'N/A · project schedule dates are not connected'}</div></div>
            <span className="mini-icon accent-red"><Clock size={13} /></span>
          </div>
          <div className="metric-row"><div className="metric-main">{liveCard('Upcoming')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Upcoming')?.metric.label ?? 'upcoming items'}</div></div>
          <CardEvidenceDetails card={liveCard('Upcoming')} />
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" onClick={() => setUpcomingScope(scriptReviewScope)}><Calendar size={13} /><span className="btn-label">Review upcoming items</span></button>
          </div>
        </article>
      </section>}
      </>
      )}

      {isBA ? (
      <>
      <section className="dashboard-grid">
        <SprintProgressCard card={liveCard('Sprint Progress')} onOpen={() => handleCardAction('em-sprint')} />
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">AI Suggestions</div><div className="card-sub">{liveCard('AI Suggestions')?.description ?? 'N/A · persisted RI suggestions are not available'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('AI Suggestions')?.metric.value ?? 'N/A'}</span>
          </div>
          {sprintSuggestionContent()}
          <div className="btn-row">
            <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span className="btn-label">Refresh suggestions</span></button>
            <AskRIButton className="low-btn" title="AI Suggestions" subtitle={liveCard('AI Suggestions')?.description ?? 'N/A'} metric={liveCard('AI Suggestions')?.metric.value ?? 'N/A'} context={sprintSuggestionContext()} />
          </div>
        </article>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Traceability</div><div className="card-sub">{liveCard('Traceability')?.description ?? 'N/A · requirement traceability is not available'}</div></div>
            <div className="card-sub">{liveCard('Traceability')?.metric.value ?? 'N/A'}</div>
          </div>
          <div className="tiny">{liveCard('Traceability')?.metric.label ?? 'requirements linked'}</div>
          {(liveCard('Traceability')?.details ?? []).map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>)}
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('ba-story-inbox--triage')}><Link2 size={13} /><span className="btn-label">Review saved requirement links</span></button>
            <AskRIButton className="wide-btn" title="Traceability" subtitle={liveCard('Traceability')?.description ?? 'N/A'} metric={liveCard('Traceability')?.metric.value ?? 'N/A'} context={liveCard('Traceability')?.description ?? 'No live traceability data is available.'} />
          </div>
        </article>

        <NotificationCard card={liveCard('Notifications')} />
        <MeetingSyncCard title="Design & BA Sync" card={liveCard('Design & BA Sync')} canOpen={!!currentProjectId && !!currentWorkspaceId} onOpen={() => {setMeetingIntelTab('queue');setMeetingIntelOpen(true);}} />
      </section>

      <section className="dashboard-grid">
        <div className="section-lbl"><span>Intelligence</span></div>
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Requirements Readiness</div><div className="card-sub">{liveCard('Requirements Readiness')?.description ?? 'N/A · readiness rubric is not configured'}</div></div>
            <span className="mini-icon accent-blue"><Target size={13} /></span>
          </div>
          <div className="big-num">{liveCard('Requirements Readiness')?.metric.value ?? 'N/A'}<span className="unit">{liveCard('Requirements Readiness')?.metric.label ?? ''}</span></div>
          <div className="tiny">{liveCard('Requirements Readiness')?.description ?? 'N/A · readiness rubric is not configured'}</div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            {(liveCard('Requirements Readiness')?.details ?? []).map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>)}
          </div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('ba-readiness-detail')}><BarChart2 size={13} /><span className="btn-label">View Details</span></button>
            <AskRIButton className="wide-btn" title="Requirements Readiness" subtitle={liveCard('Requirements Readiness')?.description ?? 'N/A'} metric={liveCard('Requirements Readiness')?.metric.value ?? 'N/A'} context={liveCard('Requirements Readiness')?.description ?? 'No configured readiness calculation is available.'} />
          </div>
        </article>
        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Knowledge Base</div><div className="card-sub">{liveCard('Knowledge Base')?.description ?? 'N/A · persisted knowledge artifacts are not connected'}</div></div>
            <span className="mini-icon accent-purple"><BrainCircuit size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "8px" }}>
            <div className="metric-main" style={{ fontSize: "1.3rem" }}>{liveCard('Knowledge Base')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Knowledge Base')?.metric.label ?? 'knowledge artifacts'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "6px" }}>
            <div className="line-item"><span>Requirement patterns</span><span>N/A</span></div>
            <div className="line-item"><span>Business rules catalogued</span><span>N/A</span></div>
            <div className="line-item"><span>Conflict patterns</span><span>N/A</span></div>
            <div className="line-item"><span>Quality trend snapshots</span><span>N/A</span></div>
          </div>
          <div className="tiny" style={{ marginTop: "8px", lineHeight: "1.6", color: "var(--muted-2)" }}>
            {liveCard('Knowledge Base')?.description ?? 'N/A · RI chat sessions are not treated as persisted knowledge artifacts.'}
          </div>
          <div className="btn-row">
            <button className="low-btn" data-api-live-action="true" onClick={() => setKnowledgeBaseOpen(true)}><Brain size={13} /><span className="btn-label">Review saved rule proposals</span></button>
            <button className="wide-btn" onClick={goTo('intelligence')}><BrainCircuit size={13} /><span className="btn-label">Open RI Chat</span></button>
            <AskRIButton className="wide-btn" title="Knowledge Base" subtitle={liveCard('Knowledge Base')?.description ?? 'N/A'} metric={liveCard('Knowledge Base')?.metric.value ?? 'N/A'} context={liveCard('Knowledge Base')?.description ?? 'No persisted knowledge artifacts are available.'} />
          </div>
        </article>
      </section>
      </>
      ) : isStakeholder ? (
      <section className="dashboard-grid">
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">SDLC Velocity</div><div className="card-sub">{liveCard('SDLC Velocity')?.description ?? 'N/A · work-item state transitions are not connected'}</div></div>
            <span className="mini-icon"><Activity size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.4rem" }}>{liveCard('SDLC Velocity')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade" style={{ marginLeft: "6px" }}>{liveCard('SDLC Velocity')?.metric.label ?? 'cycle time'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Requirements</span><span>{sdlcVelocityPhase('Requirements')}</span></div>
            <div className="line-item"><span>Development</span><span>{sdlcVelocityPhase('Development')}</span></div>
            <div className="line-item"><span>QA</span><span>{sdlcVelocityPhase('QA')}</span></div>
            <div className="line-item"><span>Release</span><span>{sdlcVelocityPhase('Release')}</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" disabled={!currentWorkspaceId} onClick={() => setCycleEvidenceScope(scriptReviewScope)}><Eye size={13} /><span className="btn-label">Review cycle evidence</span></button>
            <AskRIButton className="wide-btn" title="SDLC Velocity" subtitle={liveCard('SDLC Velocity')?.description ?? 'N/A'} metric={liveCard('SDLC Velocity')?.metric.value ?? 'N/A'} context={liveCard('SDLC Velocity')?.description ?? 'No live cycle-time data is available.'} />
          </div>
        </article>

        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Value &amp; ROI</div><div className="card-sub">{liveCard('Value & ROI')?.description ?? 'N/A · measured value and cost data are not connected'}</div></div>
            <span className="mini-icon accent-green"><TrendingUp size={13} /></span>
          </div>
          <div className="metric-row" style={{ marginTop: "12px" }}>
            <div className="metric-main" style={{ fontSize: "1.4rem" }}>{liveCard('Value & ROI')?.metric.value ?? 'N/A'}</div>
            <div className="metric-fade">{liveCard('Value & ROI')?.metric.label ?? 'verified ROI'}</div>
          </div>
          <div className="prog-list" style={{ marginTop: "8px" }}>
            <div className="line-item"><span>Measured time saved</span><span>N/A</span></div>
            <div className="line-item"><span>Provider cost</span><span>N/A</span></div>
            <div className="line-item"><span>RI Chat adoption</span><span>N/A</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" disabled title="ROI export is not connected"><Download size={13} /><span className="btn-label">ROI export unavailable</span></button>
            <AskRIButton className="wide-btn" title="Value & ROI" subtitle={liveCard('Value & ROI')?.description ?? 'N/A'} metric={liveCard('Value & ROI')?.metric.value ?? 'N/A'} context={liveCard('Value & ROI')?.description ?? 'No measured usage or cost inputs are available.'} />
          </div>
        </article>

        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Delivery Status</div><div className="card-sub">{liveCard('Delivery Status')?.description ?? 'N/A · sprint and release records are not connected'}</div></div>
            <div className="card-sub">{liveCard('Delivery Status')?.metric.value ?? 'N/A'} {liveCard('Delivery Status')?.metric.label ?? 'current sprint work items completed'}</div>
          </div>
          {(liveCard('Delivery Status')?.details ?? []).map((row, index) => <div className="line-item" key={`${row.label}-${index}`} style={index === 0 ? {marginTop: '12px'} : undefined}><span>{row.label}</span><span>{row.value}</span></div>)}
          <div className="btn-row">
            <button className="wide-btn" disabled title="Delivery impact analysis is not connected"><Share2 size={13} /><span className="btn-label">Impact analysis unavailable</span></button>
            <AskRIButton className="wide-btn" title="Delivery Status" subtitle={liveCard('Delivery Status')?.description ?? 'N/A'} metric={liveCard('Delivery Status')?.metric.value ?? 'N/A'} context={liveCard('Delivery Status')?.description ?? 'No live delivery-status data is available.'} />
          </div>
        </article>

        <NotificationCard card={liveCard('Notifications')} />

        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Board Report</div><div className="card-sub">{liveCard('Board Report')?.description ?? 'N/A · evidence-backed executive summary is not available'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('Board Report')?.metric.value ?? 'N/A'}</span>
          </div>
          <div className="push-box">{liveCard('Board Report')?.status_line ?? 'Saved reports are available in the selected scope.'}</div>
          {liveCard('Board Report')?.details?.map((row,index)=><div className="line-item" key={`${row.label}-${index}`}><span>{row.label}</span><span>{row.value}</span></div>)}
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" disabled={!currentWorkspaceId} onClick={() => setEvidenceReportsOpen(true)}><Scroll size={13} /><span className="btn-label">View evidence reports</span></button>
            <AskRIButton className="low-btn" title="Board Report" subtitle={liveCard('Board Report')?.description ?? 'N/A'} metric={liveCard('Board Report')?.metric.value ?? 'N/A'} context={liveCard('Board Report')?.description ?? 'No evidence-backed executive summary is available.'} />
          </div>
        </article>
      </section>
      ) : isQA ? (
      <section className="dashboard-grid">
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">AI Suggestions</div><div className="card-sub">{liveCard('AI Suggestions')?.description ?? 'N/A · persisted RI suggestions are not available'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('AI Suggestions')?.metric.value ?? 'N/A'}</span>
          </div>
          {sprintSuggestionContent()}
          <div className="btn-row">
            <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span className="btn-label">Refresh suggestions</span></button>
            <AskRIButton className="low-btn" title="AI Suggestions" subtitle={liveCard('AI Suggestions')?.description ?? 'N/A'} metric={liveCard('AI Suggestions')?.metric.value ?? 'N/A'} context={sprintSuggestionContext()} />
          </div>
        </article>

        <NotificationCard card={liveCard('Notifications')} />

        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Recent Executions</div><div className="card-sub">{liveCard('Recent Executions')?.description ?? 'N/A · test execution records are not connected'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('Recent Executions')?.metric.value ?? 'N/A'}</span>
          </div>
          <div className="tiny">{liveCard('Recent Executions')?.metric.label ?? 'test executions'}</div>
          <CardEvidenceDetails card={liveCard('Recent Executions')} />
          <div className="tiny">{liveCard('Recent Executions')?.status_line ?? 'No current execution evidence returned.'}</div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('qa-recent-history')}><Eye size={13} /><span className="btn-label">View test history</span></button>
            <AskRIButton className="low-btn" title="Recent Executions" subtitle={liveCard('Recent Executions')?.description ?? 'N/A'} metric={liveCard('Recent Executions')?.metric.value ?? 'N/A'} context={[liveCard('Recent Executions')?.description ?? 'No selected test execution records are available.', ...(liveCard('Recent Executions')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>
      </section>
      ) : isReleaseManager ? (
      <section className="dashboard-grid">
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Upcoming Releases</div><div className="card-sub">{liveCard('Upcoming Releases')?.description ?? 'N/A · release records are not connected'}</div></div>
            <span className="mini-icon"><Clock size={13} /></span>
          </div>
          <div className="line-item"><span>{liveCard('Upcoming Releases')?.metric.label ?? 'scheduled releases'}</span><span>{liveCard('Upcoming Releases')?.metric.value ?? 'N/A'}</span></div>
          <CardEvidenceDetails card={liveCard('Upcoming Releases')} />
          <div className="btn-row">
            <button className="wide-btn" onClick={() => setView('release')}><Clock size={13} /><span className="btn-label">View releases</span></button>
            <AskRIButton className="wide-btn" title="Upcoming Releases" subtitle={liveCard('Upcoming Releases')?.description ?? 'N/A'} metric={liveCard('Upcoming Releases')?.metric.value ?? 'N/A'} context={[liveCard('Upcoming Releases')?.description ?? 'No live release schedule is available.', ...(liveCard('Upcoming Releases')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>

        <article className="card span-4">
            <div className="card-head">
            <div><div className="card-title">Release Blockers</div><div className="card-sub">{liveCard('Release Blockers')?.description ?? 'N/A · release blocker records are not connected'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('Release Blockers')?.metric.value ?? 'N/A'}</span>
          </div>
          <CardEvidenceDetails card={liveCard('Release Blockers')} />
          <div className="tiny">{liveCard('Release Blockers')?.status_line ?? 'No current gate evaluation returned.'}</div>
          <div className="push-box" style={{ marginTop: "7px" }}>
            N/A · Feature flag records are not connected<br />
            <span className="tiny" style={{ color: "#8c9ecc" }}>No flag review or cleanup status is available.</span>
          </div>
          <div className="btn-row">
            <button className="low-btn" onClick={() => handleCardAction('rm-gates')}><Layers size={13} /><span className="btn-label">Review gates</span></button>
            <AskRIButton className="low-btn" title="Release Blockers" subtitle={liveCard('Release Blockers')?.description ?? 'N/A'} metric={liveCard('Release Blockers')?.metric.value ?? 'N/A'} context={[liveCard('Release Blockers')?.description ?? 'No evidence-backed release blockers are available.', ...(liveCard('Release Blockers')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>

        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Release Checklist</div><div className="card-sub">{liveCard('Release Checklist')?.description ?? 'N/A · promotion evidence is not connected'}</div></div>
            <div className="card-sub">{liveCard('Release Checklist')?.metric.value ?? 'N/A'} · {liveCard('Release Checklist')?.metric.label ?? 'configured gate evaluation'}</div>
          </div>
          <CardEvidenceDetails card={liveCard('Release Checklist')} />
          <div className="tiny">{liveCard('Release Checklist')?.status_line ?? 'No current release evidence returned.'}</div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('rm-review-gate')}><ArrowRight size={13} /><span className="btn-label">Review Gates</span></button>
            <AskRIButton className="wide-btn" title="Release Checklist" subtitle={liveCard('Release Checklist')?.description ?? 'N/A'} metric={liveCard('Release Checklist')?.metric.value ?? 'N/A'} context={[liveCard('Release Checklist')?.description ?? 'No evidence-backed release checklist is available.', ...(liveCard('Release Checklist')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>

        <NotificationCard card={liveCard('Notifications')} />

        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Deployment Sync</div><div className="card-sub">{liveCard('Deployment Sync')?.description ?? 'N/A · deployment records are not connected'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>Intel</span>
          </div>
          <div className="line-item"><span>{liveCard('Deployment Sync')?.metric.label ?? 'deployment targets'}</span><span>{liveCard('Deployment Sync')?.metric.value ?? 'N/A'}</span></div>
          <CardEvidenceDetails card={liveCard('Deployment Sync')} />
          <div className="btn-row">
            <button className="low-btn" onClick={() => handleCardAction('rm-gates')}><Scroll size={13} /><span className="btn-label">Review gates</span></button>
            <button className="wide-btn" disabled title="Rollback configuration is not connected"><RotateCcw size={13} /><span className="btn-label">Rollback unavailable</span></button>
            <AskRIButton className="low-btn" title="Deployment Sync" subtitle={liveCard('Deployment Sync')?.description ?? 'N/A'} metric={liveCard('Deployment Sync')?.metric.value ?? 'N/A'} context={[liveCard('Deployment Sync')?.description ?? 'No deployment-sync evidence is available.', ...(liveCard('Deployment Sync')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>
      </section>
      ) : isEngManager ? (
      <section className="dashboard-grid">
        <SprintProgressCard card={liveCard('Sprint Progress')} onOpen={() => handleCardAction('em-sprint')} />

        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">AI Suggestions</div><div className="card-sub">{liveCard('AI Suggestions')?.description ?? 'N/A · persisted RI suggestions are not available'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('AI Suggestions')?.metric.value ?? 'N/A'}</span>
          </div>
          {sprintSuggestionContent()}
          <div className="btn-row">
            <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span className="btn-label">Refresh suggestions</span></button>
            <AskRIButton className="low-btn" title="AI Suggestions" subtitle={liveCard('AI Suggestions')?.description ?? 'N/A'} metric={liveCard('AI Suggestions')?.metric.value ?? 'N/A'} context={sprintSuggestionContext()} />
          </div>
        </article>

        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Team Gate</div><div className="card-sub">{liveCard('Team Gate')?.description ?? 'N/A · gate policies and evaluations are not connected'}</div></div>
            <div className="card-sub">{liveCard('Team Gate')?.metric.value ?? 'N/A'}</div>
          </div>
          {liveCard('Team Gate')?.details?.length
            ? liveCard('Team Gate')?.details?.map((detail, index) => <div className="line-item" key={`${detail.label}-${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>)
            : <div className="tiny">{liveCard('Team Gate')?.description ?? 'No current team gate evaluation is available.'}</div>}
          <div className="btn-row">
            <button className="wide-btn" onClick={() => setTeamGateGovernanceOpen(true)}><Users size={13} /><span className="btn-label">Review release gates</span></button>
            <AskRIButton className="wide-btn" title="Team Gate" subtitle={liveCard('Team Gate')?.description ?? 'N/A'} metric={liveCard('Team Gate')?.metric.value ?? 'N/A'} context={[liveCard('Team Gate')?.description ?? 'No live gate evaluation is available.', ...(liveCard('Team Gate')?.details ?? []).map(detail => `${detail.label}: ${detail.value}`)].join('\n')} />
          </div>
        </article>

        <NotificationCard card={liveCard('Notifications')} />

        <MeetingSyncCard title="Team Standup Sync" card={liveCard('Team Standup Sync')} canOpen={!!currentProjectId && !!currentWorkspaceId} onOpen={() => {setMeetingIntelTab('queue');setMeetingIntelOpen(true);}} />
      </section>
      ) : isAdmin ? (
      <section className="dashboard-grid">
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Workspace Overview</div><div className="card-sub">{liveCard('Workspace Overview')?.description ?? 'N/A · workspace project data is unavailable'}</div></div>
            <span className="mini-icon"><Briefcase size={13} /></span>
          </div>
          <div className="prog-list" style={{ marginTop: "12px" }}>
            <div className="line-item"><span>Projects in current workspace</span><span>{liveCard('Workspace Overview')?.metric.value ?? 'N/A'}</span></div>
            <div className="line-item"><span>Workspace members</span><span>{liveCard('Workspace Members')?.metric.value ?? 'N/A'}</span></div>
            <div className="line-item"><span>Pending invitations</span><span>{liveCardDetail('Workspace Members', 'Pending invitations')}</span></div>
            <div className="line-item"><span>Active members</span><span>{liveCardDetail('Workspace Members', 'Active members')}</span></div>
          </div>
          <div className="btn-row">
            <button className="wide-btn" onClick={() => handleCardAction('admin-workspace')}><Briefcase size={13} /><span className="btn-label">Review workspace evidence</span></button>
            <AskRIButton className="wide-btn" title="Workspace Overview" subtitle={liveCard('Workspace Overview')?.description ?? 'N/A'} metric={liveCard('Workspace Overview')?.metric.value ?? 'N/A'} context={liveCard('Workspace Overview')?.description ?? 'No live workspace summary is available.'} />
          </div>
        </article>

        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">AI Provider</div><div className="card-sub">{liveCard('AI Provider')?.description ?? 'N/A · server model configuration is unavailable'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('AI Provider')?.metric.value ?? 'N/A'}</span>
          </div>
          <div className="push-box">
            Configured model: {liveCard('AI Provider')?.metric.value ?? 'N/A'}<br />
            <span className="tiny" style={{ color: "#8c9ecc" }}>Provider credentials are never returned to the browser.</span>
          </div>
          <div className="push-box" style={{ marginTop: "7px" }}>
            Provider and model configuration are managed by the backend deployment.<br />
            <span className="tiny" style={{ color: "#8c9ecc" }}>Fallback configuration: N/A</span>
          </div>
          <div className="btn-row">
            <button className="low-btn" onClick={() => setView('admin')}><Layers size={13} /><span className="btn-label">Open Admin settings</span></button>
            <AskRIButton className="low-btn" title="AI Provider" subtitle={liveCard('AI Provider')?.description ?? 'N/A'} metric={liveCard('AI Provider')?.metric.value ?? 'N/A'} context="The model identifier is exposed without provider credentials or secret values." />
          </div>
        </article>

        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">RBAC &amp; Security</div><div className="card-sub">{liveCard('RBAC & Security')?.description ?? 'N/A · persisted workspace role assignments are not connected'}</div></div>
            <div className="card-sub">{liveCard('RBAC & Security')?.metric.value ?? 'N/A'}</div>
          </div>
          <div className="line-item"><span>Configured workspace roles</span><span>{liveCard('RBAC & Security')?.metric.value ?? 'N/A'}</span></div>
          {assignedRoleRows.map((row, index) => <div className="line-item" key={`${row.label}-${index}`}><span>{row.label}</span><span>{row.value}</span></div>)}
          <p className="tiny">Assigned roles only. Credential expiry, identity-provider health and permission-audit evidence are not collected by this card.</p>
          <div className="btn-row">
            <button className="wide-btn" disabled={!currentWorkspaceId} onClick={() => setMembersDirectoryOpen(true)}><ShieldCheck size={13} /><span className="btn-label">View role assignments</span></button>
            <AskRIButton className="wide-btn" title="RBAC & Security" subtitle={liveCard('RBAC & Security')?.description ?? 'N/A'} metric={liveCard('RBAC & Security')?.metric.value ?? 'N/A'} context={liveCard('RBAC & Security')?.description ?? 'No persisted workspace role or security evidence is available.'} />
          </div>
        </article>

        <NotificationCard card={liveCard('Notifications')} />

        <article className="card span-6">
          <div className="card-head">
            <div><div className="card-title">Integration Health</div><div className="card-sub">{liveCard('Integration Health')?.description ?? 'N/A · integration sync telemetry is unavailable'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('Integration Health')?.metric.value ?? 'N/A'}</span>
          </div>
          <div className="push-box">
            {liveCard('Integration Health')?.description ?? 'N/A · integration connection and sync-health data is not available.'}
            <div className="prog-list" aria-label="Latest sync outcomes">
              {integrationStatusRows.map((row, index) => <div className="line-item" key={`${row.label}-${index}`}><span>{row.label}</span><span>{row.value}</span></div>)}
            </div>
            <p className="tiny">Latest saved outcomes only; completion does not assert freshness, webhook delivery or source-data quality.</p>
          </div>
          <div className="btn-row">
            <button className="low-btn" data-api-live-action="true" disabled={!currentProjectId} onClick={() => setView('projectsettings')}><Scroll size={13} /><span className="btn-label">View sync status</span></button>
            <button className="wide-btn" data-api-live-action="true" disabled={!currentProjectId} onClick={() => setView('projectsettings')}><Wrench size={13} /><span className="btn-label">Manage Integrations</span></button>
            <AskRIButton className="low-btn" title="Integration Health" subtitle={liveCard('Integration Health')?.description ?? 'N/A'} metric={liveCard('Integration Health')?.metric.value ?? 'N/A'} context={liveCard('Integration Health')?.description ?? 'No integration health measurements are available.'} />
          </div>
        </article>
      </section>
      ) : isDeveloper ? (
      <section className="dashboard-grid">
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">CI Gate Status</div><div className="card-sub">{selectedCi ? `${selectedCi.provider === 'github' ? 'GitHub checks' : 'Azure DevOps policies'} for the selected pull request; merge verdict unavailable.` : liveCard('CI Gate Status')?.description ?? 'N/A · CI gate evaluations are not connected'}</div></div>
            <span className="mini-icon accent-amber"><AlertTriangle size={13} /></span>
          </div>
          <div className="prog-list" style={{ marginTop: "12px" }}>
            <div className="line-item"><span>Selected pull request {selectedCi?.provider === 'azure_devops' ? 'last merge source' : 'head'}</span><span>{selectedCi ? `${selectedCi.repository} PR #${selectedCi.number} · ${selectedCi.head_sha.slice(0,12)}` : 'N/A'}</span></div>
            {selectedCi && <>
              {selectedCi.provider === 'github' ? <div className="line-item"><span>Check runs observed</span><span>{selectedCi.check_reason ? 'N/A' : selectedCi.checks.length}</span></div>
                : <div className="line-item"><span>Policy evaluations observed</span><span>{selectedCi.policy_reason ? 'N/A' : selectedCi.policies.length}</span></div>}
              <div className="line-item"><span>{selectedCi.provider === 'github' ? 'Commit statuses observed' : 'PR statuses observed'}</span><span>{selectedCi.status_reason ? 'N/A' : selectedCi.statuses.length}</span></div>
              <div className="line-item"><span>Observed at</span><span>{selectedCi.observed_at}</span></div>
            </>}
            <div className="line-item"><span>Related default-branch required checks</span><span>{branchCheckSummary}</span></div>
          </div>
          <p className="tiny">Check evidence is a point-in-time snapshot. Default-branch results apply only to the reported branch tip; neither establishes a pull-request gate or merge verdict.</p>
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" onClick={() => setPrePrReviewScope(scriptReviewScope)}><GitPullRequest size={13} /><span className="btn-label">Review pull request checks</span></button>
            <button className="wide-btn" data-api-live-action="true" onClick={() => setBranchEvidenceScope(scriptReviewScope)}><GitBranch size={13} /><span className="btn-label">Review default-branch checks</span></button>
            <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span className="btn-label">Refresh evidence</span></button>
            <AskRIButton className="wide-btn" title="CI Gate Status" />
          </div>
        </article>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">AI Suggestions</div><div className="card-sub">{liveCard('AI Suggestions')?.description ?? 'N/A · persisted RI suggestions are not available'}</div></div>
            <span className="soft-pill" style={{ padding: "5px 8px", fontSize: "0.6875rem" }}>{liveCard('AI Suggestions')?.metric.value ?? 'N/A'}</span>
          </div>
          {sprintSuggestionContent()}
          <div className="btn-row">
            <button className="low-btn" data-api-live-action="true" onClick={() => cardSeeds?.refresh()}><RefreshCw size={13} /><span className="btn-label">Refresh suggestions</span></button>
            <AskRIButton className="low-btn" title="AI Suggestions" subtitle={liveCard('AI Suggestions')?.description ?? 'N/A'} metric={liveCard('AI Suggestions')?.metric.value ?? 'N/A'} context={sprintSuggestionContext()} />
          </div>
        </article>
        <article className="card span-4">
          <div className="card-head">
            <div><div className="card-title">Pre-PR Checklist</div><div className="card-sub">{liveCard('Pre-PR Checklist')?.description ?? 'N/A · pull-request gate evaluations are not connected'}</div></div>
            <div className="card-sub">{liveCard('Pre-PR Checklist')?.metric.value ?? 'N/A'}</div>
          </div>
          <div className="line-item"><span>Acceptance-criteria gate</span><span>N/A</span></div>
          <div className="line-item"><span>Security findings</span><span>N/A</span></div>
          <div className="line-item"><span>Drift alerts</span><span>N/A</span></div>
          <div className="line-item"><span>Self-test status</span><span>N/A</span></div>
          <div className="line-item"><span>Related project review queue</span><span>{prePrReviewSummary}</span></div>
          {selectedCi?.provider === 'azure_devops' && <div className="line-item"><span>Selected Azure PR policies</span><span>{selectedCi.policy_reason ? 'N/A' : `${selectedCi.policies.length} reported`}</span></div>}
          {selectedCi?.provider === 'azure_devops' && !selectedCi.policy_reason && selectedCi.policies.slice(0,5).map((policy,index) =>
            <div className="line-item" key={`${policy.name}-${index}`}><span>{policy.name}</span><span>{policy.status} · {policy.blocking === null ? 'blocking unknown' : policy.blocking ? 'blocking' : 'non-blocking'}</span></div>)}
          {selectedCi?.provider === 'azure_devops' && !selectedCi.policy_reason && selectedCi.policies.length > 5 && <p className="tiny">{selectedCi.policies.length - 5} additional policy evaluations are available in the review dialog.</p>}
          <p className="tiny">The project-wide queue lists imported open reviews; it does not evaluate a selected pull request or its merge policy. Provider evaluations, when available, are shown separately.</p>
          <div className="btn-row">
            <button className="wide-btn" data-api-live-action="true" onClick={() => setPrePrReviewScope(scriptReviewScope)}><GitPullRequest size={13} /><span className="btn-label">Review project pull requests</span></button>
            <AskRIButton className="wide-btn" title="Pre-PR Checklist" />
          </div>
        </article>

        <NotificationCard card={liveCard('Notifications')} />
        <MeetingSyncCard title="Design & Dev Sync" card={liveCard('Design & Dev Sync')} canOpen={!!currentProjectId && !!currentWorkspaceId} onOpen={() => {setMeetingIntelTab('queue');setMeetingIntelOpen(true);}} />
      </section>
      ) : null}
      {fleetModalOpen && <AgentFleetModal initialTab={fleetModalTab} scope={{ workspaceId: currentWorkspaceId, projectId: currentProjectId }} onClose={() => setFleetModalOpen(false)} />}
      {govModalOpen && <GovernanceGatesModal initialTab={govModalTab} onClose={() => setGovModalOpen(false)} />}
      {sprintQAGateScope === scriptReviewScope && <SprintQAGateModal projectId={currentProjectId} onClose={() => setSprintQAGateScope(null)} onChanged={() => cardSeeds?.refresh()} />}
      {branchEvidenceScope === scriptReviewScope && <div data-api-live-action="true"><BranchVersionHealthModal branchCard={branchEvidence} onClose={() => setBranchEvidenceScope(null)} /></div>}
      {upcomingScope === scriptReviewScope && <UpcomingEvidenceModal card={scopedSprintCard('Upcoming')} scopeName={currentProject || currentWorkspace || 'Selected scope'}
        loading={!cardSeeds || cardSeeds.status === 'loading'} error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
        onRefresh={() => cardSeeds?.refresh()} onClose={closeUpcoming} />}
      {pipelineStatusScope === scriptReviewScope && <div data-api-live-action="true"><ReleasePipelineModal title="Pipeline status evidence" card={scopedSprintCard('Pipeline Status')}
        scopeName={currentProject || currentWorkspace || 'Authorized workspace'} loading={!cardSeeds || cardSeeds.status === 'loading'}
        error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined} onRefresh={() => cardSeeds?.refresh()} onClose={closePipelineStatus} /></div>}
      {prePrReviewScope === scriptReviewScope && <CodeReviewQueueModal onClose={() => setPrePrReviewScope(null)} onCISelected={acceptSelectedCI} />}
      {cdmModalOpen && <CodeDeliveryModal initialTab={cdmModalTab} title={cdmModalTitle} onClose={() => setCdmModalOpen(false)} />}
      {hdmModalOpen && <HandoffDeliveryModal initialTab={hdmModalTab} title={hdmModalTitle} onClose={() => setHdmModalOpen(false)} />}
      {dsmModalOpen && <DevStatusModal initialTab={dsmModalTab} initialSection={dsmModalSection} title={dsmModalTitle} coverageOnly={dsmCoverageOnly} onClose={() => { setDsmModalOpen(false); setDsmModalSection(''); setDsmCoverageOnly(false); }} />}
      {ghmModalOpen && <GovernanceHandoffModal initialTab={ghmModalTab} onClose={() => setGhmModalOpen(false)} />}
      {baStoryOpen && <BAStoryModal onClose={() => setBaStoryOpen(false)} />}
      {storyItemsOpen && <StoryInboxItemsModal onClose={() => setStoryItemsOpen(false)} onDraft={draft => {setStoryItemsOpen(false); setImportedDraft(draft); setNewRequirementOpen(true);}} />}
      {baCompletenessOpen && <BACompletenessModal initialTab={baCompletenessTab} onClose={() => setBaCompletenessOpen(false)} />}
      {baConflictOpen && <BAConflictModal onClose={() => setBaConflictOpen(false)} />}
      {signoffsOpen && <StakeholderSignoffModal onClose={() => setSignoffsOpen(false)} />}
      {openScriptReviewScope === scriptReviewScope && <GeneratedTestCaseReviewModal initialTab="automation" projectId={currentProjectId} workspaceId={currentWorkspaceId}
        onClose={() => setOpenScriptReviewScope(null)} onChanged={() => cardSeeds?.refresh()} />}
      {generatedReviewScope === scriptReviewScope && <GeneratedTestCaseReviewModal projectId={currentProjectId} workspaceId={currentWorkspaceId}
        onClose={() => setGeneratedReviewScope(null)} onChanged={() => cardSeeds?.refresh()} />}
      {testHistoryScope === scriptReviewScope && <TestRunHistoryModal card={executionCard}
        scopeName={currentProject || currentWorkspace || 'Authorized workspace'} loading={!cardSeeds || cardSeeds.status === 'loading'}
        error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined} onRefresh={() => cardSeeds?.refresh()} onClose={closeTestHistory} />}
      {recentHistoryScope === scriptReviewScope && <TestRunHistoryModal card={recentCard}
        scopeName={currentProject || currentWorkspace || 'Authorized workspace'} loading={!cardSeeds || cardSeeds.status === 'loading'}
        error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined} onRefresh={() => cardSeeds?.refresh()} onClose={closeRecentHistory} />}
      {qaTestOpen && <QATestModal initialTab={qaTestTab} tests={testQueueCases} stats={{
        coverageValue: liveCard('Test Coverage')?.metric.value,
        coverageLabel: liveCard('Test Coverage')?.metric.label,
        assignedCases: liveCard('My Test Queue')?.metric.value,
        pipelineRuns: dashboardPipelineRuns,
      }} onClose={() => setQaTestOpen(false)} />}
      {releasePipelineScope === scriptReviewScope && <ReleasePipelineModal card={pipelineCard}
        scopeName={currentProject || currentWorkspace || 'Authorized workspace'} loading={!cardSeeds || cardSeeds.status === 'loading'}
        error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined} onRefresh={() => cardSeeds?.refresh()} onClose={closeReleasePipeline} />}
      {releaseGovernanceOpen && <ReleaseGovernanceModal projectId={currentProjectId} onClose={() => setReleaseGovernanceOpen(false)} onChanged={() => cardSeeds?.refresh()} />}
      {teamGateGovernanceOpen && <ReleaseGovernanceModal projectId={currentProjectId} initialReleaseReference={liveCard('Team Gate')?.details?.find(detail => detail.label === 'Release reference')?.value} onClose={() => setTeamGateGovernanceOpen(false)} onChanged={() => cardSeeds?.refresh()} />}
      {teamVelocityScope === scriptReviewScope && <TeamVelocityModal
        initialTab={teamVelocityTab}
        scopeName={`${currentWorkspace || 'Workspace'} / ${currentProject || 'No project selected'}`}
        velocity={scopedSprintCard('Team Velocity')} sprint={scopedSprintCard('Sprint Health')}
        progress={scopedSprintCard('Sprint Progress')} capacity={scopedSprintCard('Team Capacity')} allocation={scopedSprintCard('Engineer Allocation')}
        suggestions={scopedSprintCard('AI Suggestions')}
        loading={!cardSeeds || cardSeeds.status === 'loading'}
        error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
        onRefresh={() => cardSeeds?.refresh()}
        onClose={() => setTeamVelocityScope(null)} />}
      {securityOpen && <SecurityModal onClose={() => setSecurityOpen(false)} />}
      {portfolioOpen && <PortfolioModal onClose={() => setPortfolioOpen(false)} />}
      {platformOpen && <PlatformModal onClose={() => setPlatformOpen(false)} />}
      {membersDirectoryOpen && <WorkspaceMembersDialog onClose={() => setMembersDirectoryOpen(false)} />}
      {evidenceReportsOpen && <EvidenceReportsModal onClose={() => setEvidenceReportsOpen(false)} />}
      {aiUsageScope === scriptReviewScope && <AIModelEvidenceModal initialTab="usage"
        route={scopedSprintCard('AI Model Route')} usage={scopedSprintCard('Usage & Billing')}
        scopeName={currentProject || currentWorkspace || 'Authorized workspace'}
        loading={!cardSeeds || cardSeeds.status === 'loading'} error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined}
        onRefresh={() => cardSeeds?.refresh()} onClose={closeAiUsage} />}
      {cycleEvidenceScope === scriptReviewScope && <CycleTimeEvidenceModal card={cycleCard}
        scopeName={currentProject || currentWorkspace || 'Authorized workspace'} loading={!cardSeeds || cardSeeds.status === 'loading'}
        error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined} onRefresh={() => cardSeeds?.refresh()} onClose={closeCycleEvidence} />}
      {policyViolationsModalOpen && <PolicyViolationsModal onClose={() => setPolicyViolationsModalOpen(false)} />}
      {acGeneratorOpen && <ACGeneratorModal initialTab={acGeneratorTab} onClose={() => setAcGeneratorOpen(false)} />}
      {knowledgeBaseOpen && <KnowledgeBaseModal onClose={() => setKnowledgeBaseOpen(false)} />}
      {newRequirementOpen && <NewStoryModal initialDraft={importedDraft} onClose={() => {setNewRequirementOpen(false); setImportedDraft(undefined);}} />}
      {enhancementOpen && <EnhancementQueueModal onClose={() => setEnhancementOpen(false)} />}
      {complianceTagsOpen && <ComplianceTagsModal initialTab={complianceTagsTab} onClose={() => setComplianceTagsOpen(false)} />}
      {bddOpen && <BDDScenariosModal initialTab={bddTab} onClose={() => setBddOpen(false)} />}
      {boardSyncOpen && <BoardSyncModal initialTab={boardSyncTab} onClose={() => setBoardSyncOpen(false)} />}
      {meetingIntelOpen && <MeetingIntelligenceModal initialTab={meetingIntelTab} onClose={() => setMeetingIntelOpen(false)} />}
      {freshnessOpen && <FreshnessCoverageModal initialTab={freshnessTab} onClose={() => setFreshnessOpen(false)} />}
      {channelMonitorOpen && <ChannelMonitoringModal initialTab={channelMonitorTab} onClose={() => setChannelMonitorOpen(false)} />}
      {depGraphOpen && <DependencyGraphModal initialTab={depGraphTab} onClose={() => setDepGraphOpen(false)} />}
      {domainPatternsOpen && <DomainPatternsModal initialTab={domainPatternsTab} onClose={() => setDomainPatternsOpen(false)} />}
      {defectModalScope === scriptReviewScope && <DefectModal
        initialTab={defectTab}
        onClose={() => setDefectModalScope(null)}
        defects={defectCard?.defects}
        projectId={currentProjectId}
        workspaceId={currentWorkspaceId ?? defectCard?.provenance?.workspace_id ?? null}
        metricValue={defectCard?.metric.value ?? 'N/A'}
        description={defectCard?.description}
        scopeName={currentProject || currentWorkspace || 'Selected scope'}
      />}
      {defectTrendScope === scriptReviewScope && <DefectTrendModal card={scopedSprintCard('Defect Trend')}
        scopeName={currentProject || currentWorkspace || 'Selected scope'} loading={!cardSeeds || cardSeeds.status === 'loading'}
        error={cardSeeds?.status === 'error' ? cardSeeds.message : undefined} onRefresh={() => cardSeeds?.refresh()} onClose={closeDefectTrend} />}
      {traceModalOpen && <TraceabilityModal initialTab={traceTab} onClose={() => setTraceModalOpen(false)} />}
      {acCoverageOpen && <ACCoverageModal initialTab={acCoverageTab} onClose={() => setAcCoverageOpen(false)} />}
      {codeReviewOpen && <CodeReviewQueueModal initialTab={codeReviewTab} cardTitle={codeReviewTitle} onClose={() => setCodeReviewOpen(false)} />}
      {stakeholderModalOpen && <StakeholderModal onClose={() => setStakeholderModalOpen(false)} onOpenApprovals={() => {setStakeholderModalOpen(false);setReleaseGovernanceOpen(true);}} />}
    </div>
  );
};


