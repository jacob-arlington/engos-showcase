import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Bot, CalendarDays, Clock, Eye, GitBranch, GitPullRequest, Layers, List, Map, Radio, RefreshCw, Scroll, Send, Shield, ShieldOff, TrendingUp, Unlock, XCircle } from 'lucide-react';
import { useAppStore } from '../store';
import type { ProjectCardSet } from '../types';
import { getDevelopmentCards } from '../data/developmentCards';
import { ProjectCardSections } from '../components/ui/ProjectCardSections';
import { useCardSeeds } from '../components/ui/ApiSeedSurface';
import { trustedPipelineRunUrl } from '../components/ui/trustedPipelineRunUrl';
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
import type { GovernanceHandoffTab } from '../components/ri/GovernanceHandoffModal';
import { NewStoryModal } from '../components/modals/NewStoryModal';
import { BoardSyncModal } from '../components/modals/BoardSyncModal';
import { EnhancementQueueModal } from '../components/modals/EnhancementQueueModal';
import { BDDScenariosModal } from '../components/modals/BDDScenariosModal';
import { ComplianceTagsModal } from '../components/modals/ComplianceTagsModal';
import { BACompletenessModal } from '../components/modals/BACompletenessModal';
import { BAStoryModal } from '../components/modals/BAStoryModal';
import { ACGeneratorModal } from '../components/modals/ACGeneratorModal';
import { FreshnessCoverageModal } from '../components/modals/FreshnessCoverageModal';
import { MeetingIntelligenceModal } from '../components/modals/MeetingIntelligenceModal';
import { ChannelMonitoringModal } from '../components/modals/ChannelMonitoringModal';
import { DomainPatternsModal } from '../components/modals/DomainPatternsModal';
import { DependencyGraphModal } from '../components/modals/DependencyGraphModal';
import { SessionLearningModal } from '../components/modals/SessionLearningModal';
import { ActiveSessionsModal } from '../components/modals/ActiveSessionsModal';
import { SessionHistoryModal } from '../components/modals/SessionHistoryModal';
import { PolicyViolationsModal } from '../components/modals/PolicyViolationsModal';
import { SecurityFindingsModal } from '../components/modals/SecurityFindingsModal';
import { ArtifactTraceabilityModal } from '../components/modals/ArtifactTraceabilityModal';
import { CodeReviewQueueModal } from '../components/modals/CodeReviewQueueModal';
import { BranchVersionHealthModal } from '../components/modals/BranchVersionHealthModal';
import { GateOverrideLogModal } from '../components/modals/GateOverrideLogModal';
import { HandoffSignalsModal } from '../components/modals/HandoffSignalsModal';
import { ConfidenceScoringModal } from '../components/modals/ConfidenceScoringModal';
import { OverrideSignalLogModal } from '../components/modals/OverrideSignalLogModal';

import { Gantt, ViewMode } from 'gantt-task-react';
import type { Task } from 'gantt-task-react';
import 'gantt-task-react/dist/index.css';
import './views.css';
import './components.css';

export const DevelopmentView: React.FC = () => {
  const { currentProject, currentWorkspaceId, currentProjectId } = useAppStore();
  const cardSeeds = useCardSeeds();
  const projectKpiSeed = cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle['Project KPI Health'] : undefined;
  const liveCard = (title: string) => cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle[title] : undefined;
  const liveDetail = (title: string, label: string) =>
    liveCard(title)?.details?.find((detail) => detail.label === label)?.value ?? 'N/A';
  const candidateDevelopmentActions = liveCard('Development Actions');
  const developmentActionsCard = candidateDevelopmentActions &&
    (currentProjectId ? candidateDevelopmentActions.provenance?.project_id === currentProjectId :
      !!currentWorkspaceId && candidateDevelopmentActions.provenance?.project_id == null) &&
    (!currentWorkspaceId || candidateDevelopmentActions.provenance?.workspace_id === currentWorkspaceId)
    ? candidateDevelopmentActions : undefined;
  const developmentActionItems = developmentActionsCard?.items ?? [];
  const governanceGatesCard = liveCard('Governance Gates');
  const governanceGateDetails = (governanceGatesCard?.details ?? []).slice(
    0,
    Math.max(0, governanceGatesCard?.provenance?.record_count ?? 0),
  );
  const liveSeedUnavailableMessage = cardSeeds?.status === 'error'
    ? 'Live metrics API is unavailable.'
    : 'No live API seed is available for this card.';
  const branchHealthCard = liveCard('Branch & Version Health');
  const codeReviewCard = liveCard('Code Review Queue');
  const codeReviewDetails = codeReviewCard?.metric.value.startsWith('N/A') ? [] : (codeReviewCard?.details ?? []);
  const codeReviewSources = codeReviewDetails.find(detail => detail.label === 'Complete selected repositories/projects');
  const codeReviewEvidence = codeReviewDetails.find(detail => detail.label !== 'Complete selected repositories/projects');
  const policyFindingsCard = liveCard('Policy Violations');
  const policyFindingDetail = (label: string) => policyFindingsCard?.metric.value.startsWith('N/A')
    ? 'N/A' : policyFindingsCard?.details?.find(detail => detail.label === label)?.value ?? 'N/A';
  const codeScanningUnavailable = policyFindingsCard?.details?.some(detail => detail.label === 'Code Scanning inventory' && detail.value.startsWith('N/A'));
  const requiredCheckSummary = liveDetail('Branch & Version Health', 'Current required-check outcomes (default branch tips)');
  const branchCount = branchHealthCard?.metric.value.match(/^\d+$/)
    ? Number(branchHealthCard.metric.value)
    : null;
  const protectedBranchCount = liveDetail('Branch & Version Health', 'Provider-reported protected').match(/^\d+$/)
    ? Number(liveDetail('Branch & Version Health', 'Provider-reported protected'))
    : null;
  const protectionCoverage = branchCount && protectedBranchCount !== null
    ? Math.min(100, Math.round((protectedBranchCount / branchCount) * 100))
    : null;
  const activeSessionsCard = liveCard('Active Sessions');
  const activeSessionItems = activeSessionsCard?.ri_sessions ?? [];
  const sessionHistoryCard = liveCard('Session History');
  const sessionHistoryItems = sessionHistoryCard?.ri_sessions ?? [];
  const traceabilityRequirements = liveDetail('Artifact Traceability', 'Requirements');
  const traceabilityCommits = liveDetail('Artifact Traceability', 'Orphaned commits');
  const traceabilityExecutions = liveDetail('Artifact Traceability', 'Executions traced');
  const traceabilityDeployments = liveDetail('Artifact Traceability', 'Deployment links');
  const evidenceDotStyle = (value: string, evidenceColor: string) => {
    const hasEvidence = value.trim() !== '' && !/^N\/A\b/i.test(value.trim()) && !/^0+$/.test(value.trim());
    return {
      background: hasEvidence ? evidenceColor : 'var(--muted-2)',
      boxShadow: hasEvidence ? `0 0 5px ${evidenceColor}` : 'none',
    };
  };
  const traceabilityDotStyle = (value: string) => evidenceDotStyle(value, 'var(--green)');
  const formatSessionUpdatedAt = (value: string) => {
    const timestamp = new Date(value);
    return Number.isNaN(timestamp.getTime())
      ? 'N/A'
      : timestamp.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
  };
  const [cardSet, setCardSet] = useState<ProjectCardSet | null>(null);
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
  const [dsmModalTitle, setDsmModalTitle] = useState('Development Status');
  const [dsmModalSection, setDsmModalSection] = useState('');
  const [ghmModalOpen, setGhmModalOpen] = useState(false);
  const [ghmModalTab, setGhmModalTab] = useState<GovernanceHandoffTab>('branches');
  const [ghmModalTitle, setGhmModalTitle] = useState('Governance & Handoff');
  const [newStoryModalOpen, setNewStoryModalOpen] = useState(false);
  const [boardSyncModalOpen, setBoardSyncModalOpen] = useState(false);
  const [boardSyncInitialTab, setBoardSyncInitialTab] = useState<'pending' | 'connection' | 'history'>('pending');
  const [enhancementQueueModalOpen, setEnhancementQueueModalOpen] = useState(false);
  const [bddScenariosModalOpen, setBddScenariosModalOpen] = useState(false);
  const [bddScenariosInitialTab, setBddScenariosInitialTab] = useState<'scenarios' | 'generate' | 'health'>('scenarios');
  const [complianceTagsModalOpen, setComplianceTagsModalOpen] = useState(false);
  const [complianceTagsInitialTab, setComplianceTagsInitialTab] = useState<'overview' | 'audit' | 'manage'>('overview');
  const [completenessModalOpen, setCompletenessModalOpen] = useState(false);
  const [completenessInitialTab, setCompletenessInitialTab] = useState<'overview' | 'by-project' | 'gaps'>('overview');
  const [storyPipelineModalOpen, setStoryPipelineModalOpen] = useState(false);
  const [acGeneratorModalOpen, setAcGeneratorModalOpen] = useState(false);
  const [acGeneratorInitialTab, setAcGeneratorInitialTab] = useState<'pending' | 'batch' | 'history'>('pending');
  const [freshnessCoverageModalOpen, setFreshnessCoverageModalOpen] = useState(false);
  const [freshnessCoverageInitialTab, setFreshnessCoverageInitialTab] = useState<'coverage' | 'scan' | 'report'>('coverage');
  const [meetingIntelModalOpen, setMeetingIntelModalOpen] = useState(false);
  const [meetingIntelInitialTab, setMeetingIntelInitialTab] = useState<'queue' | 'signals' | 'upload'>('queue');
  const [channelMonitorModalOpen, setChannelMonitorModalOpen] = useState(false);
  const [channelMonitorInitialTab, setChannelMonitorInitialTab] = useState<'feed' | 'triage' | 'configure'>('feed');
  const [domainPatternsModalOpen, setDomainPatternsModalOpen] = useState(false);
  const [domainPatternsInitialTab, setDomainPatternsInitialTab] = useState<'patterns' | 'train' | 'validate'>('patterns');
  const [dependencyGraphModalOpen, setDependencyGraphModalOpen] = useState(false);
  const [dependencyGraphInitialTab, setDependencyGraphInitialTab] = useState<'graph' | 'conflicts' | 'monitor'>('graph');
  const [sessionLearningModalOpen, setSessionLearningModalOpen] = useState(false);
  const [sessionLearningInitialTab, setSessionLearningInitialTab] = useState<'insights' | 'history' | 'retrain'>('insights');
  const [activeSessionsModalOpen, setActiveSessionsModalOpen] = useState(false);
  const [activeSessionsInitialTab, setActiveSessionsInitialTab] = useState<'live' | 'history' | 'fleet'>('live');
  const [sessionHistoryModalOpen, setSessionHistoryModalOpen] = useState(false);
  const [sessionHistoryInitialTab, setSessionHistoryInitialTab] = useState<'log' | 'analytics' | 'audit'>('log');
  const [policyViolationsModalOpen, setPolicyViolationsModalOpen] = useState(false);
  const [securityFindingsModalOpen, setSecurityFindingsModalOpen] = useState(false);
  const [policyViolationsInitialTab, setPolicyViolationsInitialTab] = useState<'violations' | 'auto-fix' | 'cves'>('violations');
  const [artifactTraceModalOpen, setArtifactTraceModalOpen] = useState(false);
  const [artifactTraceInitialTab, setArtifactTraceInitialTab] = useState<'trace' | 'prs' | 'coverage'>('trace');
  const [codeReviewModalOpen, setCodeReviewModalOpen] = useState(false);
  const [codeReviewInitialTab, setCodeReviewInitialTab] = useState<'queue' | 'approved' | 'stale'>('queue');
  const [branchHealthModalOpen, setBranchHealthModalOpen] = useState(false);
  const [branchHealthInitialTab, setBranchHealthInitialTab] = useState<'branches' | 'commits' | 'versions'>('branches');
  const [gateOverrideModalOpen, setGateOverrideModalOpen] = useState(false);
  const [gateOverrideInitialTab, setGateOverrideInitialTab] = useState<'overrides' | 'audit' | 'policy'>('overrides');
  const [handoffSignalsModalOpen, setHandoffSignalsModalOpen] = useState(false);
  const [handoffSignalsInitialTab, setHandoffSignalsInitialTab] = useState<'signals' | 'gates' | 'history'>('signals');
  const [confidenceScoringModalOpen, setConfidenceScoringModalOpen] = useState(false);
  const [confidenceScoringInitialTab, setConfidenceScoringInitialTab] = useState<'scores' | 'trends' | 'configure'>('scores');
  const [overrideSignalLogModalOpen, setOverrideSignalLogModalOpen] = useState(false);
  const [overrideSignalLogInitialTab, setOverrideSignalLogInitialTab] = useState<'log' | 'active' | 'policy'>('log');

  useEffect(() => {
    const project = currentProject || 'All Projects';
    getDevelopmentCards(project).then(setCardSet);
  }, [currentProject]);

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
  const ghmTitleFor = (action: string): string => {
    const map: Record<string, string> = {
      'ghm-branches': 'Branch Health',
      'ghm-clean': 'Branch Health',
      'ghm-gates': 'Gate Override Log',
      'ghm-audit': 'Gate Override Log',
      'ghm-signals': 'Handoff Signals',
      'ghm-handoff': 'Handoff Signals',
    };
    return map[action] ?? 'Governance & Handoff';
  };

  const handleCardAction = (action: string) => {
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
    const fleetTab = fleetTabMap[action];
    const govTab = govTabMap[action];
    const cdmTab = cdmTabMap[action];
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
    };
    const ghmTabMap: Record<string, GovernanceHandoffTab> = {
      'ghm-branches': 'branches',
      'ghm-clean': 'branches',
      'ghm-gates': 'gates',
      'ghm-audit': 'gates',
      'ghm-signals': 'signals',
      'ghm-handoff': 'signals',
    };
    const hdmTab = hdmTabMap[action];
    const dsmTab = dsmTabMap[action];
    const ghmTab = ghmTabMap[action];
    const devActions = ['dev-coverage', 'dev-prs', 'dev-review', 'dev-timeline', 'dev-code-health', 'dev-security'];
    if (fleetTab) {
      setFleetModalTab(fleetTab);
      setFleetModalOpen(true);
    } else if (govTab) {
      setGovModalTab(govTab);
      setGovModalOpen(true);
    } else if (cdmTab) {
      setCdmModalTab(cdmTab);
      setCdmModalTitle(cdmTitleFor(action));
      setCdmModalOpen(true);
    } else if (hdmTab) {
      setHdmModalTab(hdmTab);
      setHdmModalTitle(hdmTitleFor(action));
      setHdmModalOpen(true);
    } else if (dsmTab) {
      setDsmModalTab(dsmTab);
      setDsmModalSection(dsmSectionMap[action] ?? '');
      setDsmModalTitle(dsmTitleFor(action));
      setDsmModalOpen(true);
    } else if (action === 'ghm-gates' || action === 'ghm-audit') {
      setGateOverrideInitialTab(action === 'ghm-audit' ? 'audit' : 'overrides');
      setGateOverrideModalOpen(true);
    } else if (ghmTab) {
      setGhmModalTab(ghmTab);
      setGhmModalTitle(ghmTitleFor(action));
      setGhmModalOpen(true);
    } else if (action === 'new-story') {
      setNewStoryModalOpen(true);
    } else if (action === 'board-sync') {
      setBoardSyncInitialTab('pending');
      setBoardSyncModalOpen(true);
    } else if (action === 'board-sync-connection') {
      setBoardSyncInitialTab('connection');
      setBoardSyncModalOpen(true);
    } else if (action === 'board-sync-history') {
      setBoardSyncInitialTab('history');
      setBoardSyncModalOpen(true);
    } else if (action === 'enhancement-queue') {
      setEnhancementQueueModalOpen(true);
    } else if (action === 'bdd-scenarios') {
      setBddScenariosInitialTab('scenarios');
      setBddScenariosModalOpen(true);
    } else if (action === 'bdd-scenarios-generate') {
      setBddScenariosInitialTab('generate');
      setBddScenariosModalOpen(true);
    } else if (action === 'story-pipeline') {
      setStoryPipelineModalOpen(true);
    } else if (action === 'ac-generator-review') {
      setAcGeneratorInitialTab('pending');
      setAcGeneratorModalOpen(true);
    } else if (action === 'ac-generator-batch') {
      setAcGeneratorInitialTab('batch');
      setAcGeneratorModalOpen(true);
    } else if (action === 'freshness-coverage-scan') {
      setFreshnessCoverageInitialTab('scan');
      setFreshnessCoverageModalOpen(true);
    } else if (action === 'freshness-coverage-report') {
      setFreshnessCoverageInitialTab('report');
      setFreshnessCoverageModalOpen(true);
    } else if (action === 'meeting-intel-analyse') {
      setMeetingIntelInitialTab('queue');
      setMeetingIntelModalOpen(true);
    } else if (action === 'meeting-intel-upload') {
      setMeetingIntelInitialTab('upload');
      setMeetingIntelModalOpen(true);
    } else if (action === 'dependency-graph-explore') {
      setDependencyGraphInitialTab('graph');
      setDependencyGraphModalOpen(true);
    } else if (action === 'dependency-graph-conflicts') {
      setDependencyGraphInitialTab('conflicts');
      setDependencyGraphModalOpen(true);
    } else if (action === 'dependency-graph-monitor') {
      setDependencyGraphInitialTab('monitor');
      setDependencyGraphModalOpen(true);
    } else if (action === 'domain-patterns-browse') {
      setDomainPatternsInitialTab('patterns');
      setDomainPatternsModalOpen(true);
    } else if (action === 'domain-patterns-train') {
      setDomainPatternsInitialTab('train');
      setDomainPatternsModalOpen(true);
    } else if (action === 'domain-patterns-validate') {
      setDomainPatternsInitialTab('validate');
      setDomainPatternsModalOpen(true);
    } else if (action === 'channel-monitor-feed') {
      setChannelMonitorInitialTab('feed');
      setChannelMonitorModalOpen(true);
    } else if (action === 'channel-monitor-triage') {
      setChannelMonitorInitialTab('triage');
      setChannelMonitorModalOpen(true);
    } else if (action === 'channel-monitor-configure') {
      setChannelMonitorInitialTab('configure');
      setChannelMonitorModalOpen(true);
    } else if (action === 'override-signal-log') {
      setOverrideSignalLogInitialTab('log');
      setOverrideSignalLogModalOpen(true);
    } else if (action === 'override-signal-active') {
      setOverrideSignalLogInitialTab('active');
      setOverrideSignalLogModalOpen(true);
    } else if (action === 'override-signal-policy') {
      setOverrideSignalLogInitialTab('policy');
      setOverrideSignalLogModalOpen(true);
    } else if (action === 'confidence-scoring-scores') {
      setConfidenceScoringInitialTab('scores');
      setConfidenceScoringModalOpen(true);
    } else if (action === 'confidence-scoring-trends') {
      setConfidenceScoringInitialTab('trends');
      setConfidenceScoringModalOpen(true);
    } else if (action === 'confidence-scoring-configure') {
      setConfidenceScoringInitialTab('configure');
      setConfidenceScoringModalOpen(true);
    } else if (action === 'handoff-signals-signals') {
      setHandoffSignalsInitialTab('signals');
      setHandoffSignalsModalOpen(true);
    } else if (action === 'handoff-signals-gates') {
      setHandoffSignalsInitialTab('gates');
      setHandoffSignalsModalOpen(true);
    } else if (action === 'handoff-signals-history') {
      setHandoffSignalsInitialTab('history');
      setHandoffSignalsModalOpen(true);
    } else if (action === 'gate-override-log') {
      setGateOverrideInitialTab('overrides');
      setGateOverrideModalOpen(true);
    } else if (action === 'gate-override-audit') {
      setGateOverrideInitialTab('audit');
      setGateOverrideModalOpen(true);
    } else if (action === 'gate-override-policy') {
      setGateOverrideInitialTab('policy');
      setGateOverrideModalOpen(true);
    } else if (action === 'branch-health-branches') {
      setBranchHealthInitialTab('branches');
      setBranchHealthModalOpen(true);
    } else if (action === 'branch-health-commits') {
      setBranchHealthInitialTab('commits');
      setBranchHealthModalOpen(true);
    } else if (action === 'branch-health-versions') {
      setBranchHealthInitialTab('versions');
      setBranchHealthModalOpen(true);
    } else if (action === 'code-review-queue') {
      setCodeReviewInitialTab('queue');
      setCodeReviewModalOpen(true);
    } else if (action === 'code-review-approved') {
      setCodeReviewInitialTab('approved');
      setCodeReviewModalOpen(true);
    } else if (action === 'code-review-stale') {
      setCodeReviewInitialTab('stale');
      setCodeReviewModalOpen(true);
    } else if (action === 'artifact-trace') {
      setArtifactTraceInitialTab('trace');
      setArtifactTraceModalOpen(true);
    } else if (action === 'artifact-prs') {
      setArtifactTraceInitialTab('prs');
      setArtifactTraceModalOpen(true);
    } else if (action === 'artifact-coverage') {
      setArtifactTraceInitialTab('coverage');
      setArtifactTraceModalOpen(true);
    } else if (action === 'policy-violations') {
      setPolicyViolationsInitialTab('violations');
      setPolicyViolationsModalOpen(true);
    } else if (action === 'policy-auto-fix') {
      setPolicyViolationsInitialTab('auto-fix');
      setPolicyViolationsModalOpen(true);
    } else if (action === 'policy-cves') {
      setPolicyViolationsInitialTab('cves');
      setPolicyViolationsModalOpen(true);
    } else if (action === 'agent-fleet-registry') {
      setFleetModalTab('sessions');
      setFleetModalOpen(true);
    } else if (action === 'agent-fleet-policies') {
      setFleetModalTab('policies');
      setFleetModalOpen(true);
    } else if (action === 'session-history-log') {
      setSessionHistoryInitialTab('log');
      setSessionHistoryModalOpen(true);
    } else if (action === 'session-history-analytics') {
      setSessionHistoryInitialTab('analytics');
      setSessionHistoryModalOpen(true);
    } else if (action === 'session-history-audit') {
      setSessionHistoryInitialTab('audit');
      setSessionHistoryModalOpen(true);
    } else if (action === 'active-sessions-live') {
      setActiveSessionsInitialTab('live');
      setActiveSessionsModalOpen(true);
    } else if (action === 'active-sessions-history') {
      setActiveSessionsInitialTab('history');
      setActiveSessionsModalOpen(true);
    } else if (action === 'active-sessions-fleet') {
      setFleetModalTab('sessions');
      setFleetModalOpen(true);
    } else if (action === 'session-learning-history') {
      setSessionLearningInitialTab('history');
      setSessionLearningModalOpen(true);
    } else if (action === 'session-learning-retrain') {
      setSessionLearningInitialTab('retrain');
      setSessionLearningModalOpen(true);
    } else if (action === 'session-learning-insights') {
      setSessionLearningInitialTab('insights');
      setSessionLearningModalOpen(true);
    } else if (action === 'completeness-details') {
      setCompletenessInitialTab('by-project');
      setCompletenessModalOpen(true);
    } else if (action === 'completeness-gaps') {
      setCompletenessInitialTab('gaps');
      setCompletenessModalOpen(true);
    } else if (action === 'compliance-tags-audit') {
      setComplianceTagsInitialTab('audit');
      setComplianceTagsModalOpen(true);
    } else if (action === 'compliance-tags-manage') {
      setComplianceTagsInitialTab('manage');
      setComplianceTagsModalOpen(true);
    } else if (devActions.includes(action)) {
      if (action === 'dev-coverage') { setDsmModalTab('kpi'); setDsmModalTitle('Coverage by Story'); setDsmModalOpen(true); }
      if (action === 'dev-prs' || action === 'dev-review') { setCdmModalTab('prs'); setCdmModalTitle('PR Queue'); setCdmModalOpen(true); }
      if (action === 'dev-timeline') { setHdmModalTab('milestones'); setHdmModalTitle('Milestone Timeline'); setHdmModalOpen(true); }
      // New developer actions
      if (action === 'dev-code-health') { setCdmModalTab('health'); setCdmModalTitle('Code Health'); setCdmModalOpen(true); }
      if (action === 'dev-security') { setSecurityFindingsModalOpen(true); }
    } else {
      // Fallback: any unrecognized project card action opens DevStatusModal
      setDsmModalTab('kpi');
      setDsmModalTitle('Development Brief');
      setDsmModalOpen(true);
    }
  };

  const ganttRef = useRef<HTMLDivElement>(null);
  const [columnWidth, setColumnWidth] = useState(65);
  const columnWidthRef = useRef(65);

  useEffect(() => {
    const fit = () => {
      if (!ganttRef.current) return;
      const taskList = ganttRef.current.querySelector('._3_ygE') as HTMLElement | null;
      const scrollSizer = ganttRef.current.querySelector('._19jgW') as HTMLElement | null;
      if (!taskList || !scrollSizer) return;
      const totalContent = scrollSizer.offsetWidth;
      if (totalContent === 0) return;
      const available = ganttRef.current.clientWidth - taskList.offsetWidth;
      // scale current columnWidth by the ratio so all months fill exactly
      const next = Math.max(40, Math.floor(columnWidthRef.current * (available / totalContent)));
      if (Math.abs(next - columnWidthRef.current) > 1) {
        columnWidthRef.current = next;
        setColumnWidth(next);
      }
    };
    const id = setTimeout(fit, 60);
    const ro = new ResizeObserver(fit);
    if (ganttRef.current) ro.observe(ganttRef.current);
    return () => { clearTimeout(id); ro.disconnect(); };
  }, []);

  // Force Gantt chart arrows and connector lines to white
  useEffect(() => {
    const whiten = () => {
      if (!ganttRef.current) return;
      const svg = ganttRef.current.querySelector('svg');
      if (!svg) return;
      svg.querySelectorAll('line').forEach(el => { el.setAttribute('stroke', 'rgba(255,255,255,0.5)'); });
      svg.querySelectorAll('path').forEach(el => { el.setAttribute('stroke', 'rgba(255,255,255,0.5)'); });
      svg.querySelectorAll('polygon').forEach(el => { el.setAttribute('fill', 'rgba(255,255,255,0.8)'); el.setAttribute('stroke', 'rgba(255,255,255,0.5)'); });
    };
    const id = setTimeout(whiten, 200);
    const mo = new MutationObserver(whiten);
    if (ganttRef.current) mo.observe(ganttRef.current, { childList: true, subtree: true });
    return () => { clearTimeout(id); mo.disconnect(); };
  }, []);

  useEffect(() => {
    const FULL = ['January','February','March','April','May','June','July','August','September','October','November','December'];
    const SHORT = ['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC'];
    let frameId: number;
    const abbrev = () => {
      if (ganttRef.current) {
        // SVG calendar header — exact match (full month name only)
        ganttRef.current.querySelectorAll('text').forEach(el => {
          const txt = el.textContent || '';
          const i = FULL.findIndex(m => txt === m);
          if (i !== -1) el.textContent = SHORT[i];
        });
        // HTML task-list date cells — replace month within the full date string
        ganttRef.current.querySelectorAll('._3lLk3').forEach(el => {
          if (el.children.length === 0) {
            const txt = el.textContent || '';
            const i = FULL.findIndex(m => txt.includes(m));
            if (i !== -1) el.textContent = txt.replace(FULL[i], SHORT[i]);
          }
        });
      }
      frameId = requestAnimationFrame(abbrev);
    };
    frameId = requestAnimationFrame(abbrev);
    return () => cancelAnimationFrame(frameId);
  }, []);

  const ganttSeed = cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle['Gantt Chart'] : undefined;
  const ganttTasks: Task[] = (ganttSeed?.tasks || []).map((task) => ({
    ...task,
    // The chart library requires a number; the bar shows dates only, not progress.
    progress: 0,
    dependencies: task.dependencies ?? [],
    start: new Date(`${task.start}T00:00:00`),
    end: new Date(`${task.end}T00:00:00`),
  }));
  const ganttMonths = Array.from({ length: 12 }, (_, offset) => {
    const month = new Date();
    month.setDate(1);
    month.setMonth(month.getMonth() + offset);
    return {
      key: `${month.getFullYear()}-${month.getMonth()}`,
      label: month.toLocaleDateString('en', { month: 'short' }).toUpperCase(),
      title: month.toLocaleDateString('en', { month: 'long', year: 'numeric' }),
    };
  });
  const ganttEmptyTitle = !cardSeeds || cardSeeds.status === 'loading'
    ? 'Loading project schedule'
    : cardSeeds.status === 'error'
      ? 'Schedule data could not be loaded'
      : 'No scheduled work items';
  const ganttEmptyDescription = !cardSeeds || cardSeeds.status === 'loading'
    ? 'Fetching dated work items from the project API.'
    : cardSeeds.status === 'error'
      ? 'The timeline is temporarily unavailable because the project API did not respond.'
      : !currentProjectId
        ? 'Select an API-backed project and connect a schedule source to populate this chart.'
        : 'Connect and sync a project source with planned start and end dates to populate this chart.';
  const milestoneSeed = cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle['Milestone Roadmap'] : undefined;
  const milestoneItems = milestoneSeed?.milestone_items || [];

  return (
    <div className="view">
    <div className="top-actions" style={{paddingBottom: "2px"}}>
      <span className="tag"><Layers size={13}/> {currentProject || 'Select a project'}</span>
      <span className="tag" style={{color: "var(--blue)", cursor: 'pointer'}} onClick={() => { setDsmModalTab('activity'); setDsmModalTitle('Agent Sessions'); setDsmModalOpen(true); }}><Bot size={13}/> New Agent Session</span>
      <span className="tag" title="Development metrics are project-scoped API values; unmapped source data remains N/A"><Radio size={13}/> Live project data · N/A when unavailable</span>
    </div>
    <div className="section-lbl"><span>Project Timeline</span></div>
    <section className="dashboard-grid">
      <article className="card span-12">
        <div className="card-head">
          <div><div className="card-title">Gantt Chart</div><div className="card-sub">Project schedule and milestones</div></div>
        </div>
        <div ref={ganttRef} className="gantt-wrapper" style={{ width: '100%', overflow: 'hidden' }}>
<style>{`
 /* === GANTT THEME - Dark mode (default) === */
 .gantt-wrapper > div:not(.gantt-empty-chart) {
 background: linear-gradient(180deg, rgba(14,24,49,0.98), rgba(10,18,37,0.98)) !important;
 color: var(--text) !important;
 }
 .gantt-wrapper ._2dZTy { fill: rgba(14,24,49,0.98) !important; }
 .gantt-wrapper ._2dZTy:nth-child(even) { fill: rgba(18,29,56,0.95) !important; }
 .gantt-wrapper ._34SS0:nth-of-type(even) { background-color: rgba(18,29,56,0.95) !important; }
 .gantt-wrapper ._35nLX { fill: rgb(39 58 115 / 48%) !important; stroke: #2e458b !important; stroke-width: 1.5 !important; }
 .gantt-wrapper ._2B2zv ._35nLX { fill: #172141 !important; stroke: #142866 !important; stroke-width: 1 !important; }
 .gantt-wrapper ._3zRJQ { fill: #172141 !important; }
 .gantt-wrapper ._3T42e { background: #172141 !important; color: var(--text) !important; }
 .gantt-wrapper ._1nBOt, .gantt-wrapper ._2B2zv { background: #172141 !important; color: var(--text) !important; }
 .gantt-wrapper ._29NTg { color: var(--muted) !important; }
 .gantt-wrapper ._3rUKi, .gantt-wrapper ._RuwuK, .gantt-wrapper ._1rLuZ { stroke: rgba(255,255,255,0.25) !important; }
 .gantt-wrapper ._3_ygE, .gantt-wrapper ._3ZbQT { border-color: #142866 !important; }
 .gantt-wrapper ._2eZzQ { border-color: #142866 !important; }
 .gantt-wrapper ._WuQ0f { padding: 0 10px !important; }
 .gantt-wrapper ._3lLk3 { padding: 0 10px !important; }
 .gantt-wrapper ._9w8d5 { fill: rgba(255,255,255,0.7) !important; }
 .gantt-wrapper ._2q1Kt, .gantt-wrapper ._3KcaM { fill: rgba(255,255,255,0.7) !important; }
 /* Force all SVG lines, paths, and polygons in the chart area to white */
 .gantt-wrapper svg line { stroke: rgba(255,255,255,0.5) !important; }
 .gantt-wrapper svg path { stroke: rgba(255,255,255,0.5) !important; }
 .gantt-wrapper svg polygon { fill: rgba(255,255,255,0.8) !important; stroke: rgba(255,255,255,0.5) !important; }
 .gantt-wrapper svg g line { stroke: rgba(255,255,255,0.5) !important; }
 .gantt-wrapper svg g path { stroke: rgba(255,255,255,0.7) !important; }
 .gantt-wrapper svg g polygon { fill: rgba(255,255,255,0.8) !important; stroke: rgba(255,255,255,0.5) !important; }
 .gantt-wrapper ._2QjE6 { color: var(--muted-2) !important; }
 .gantt-wrapper ._3w_5u { fill: rgba(111,146,255,0.3) !important; }
 .gantt-wrapper .today rect { fill: rgba(111,146,255,0.15) !important; }

 /* === Scrollbar — match app style (._2k9Ys = horizontal, ._1eT-t = vertical) === */
 .gantt-wrapper ._2k9Ys {
   scrollbar-width: thin !important;
   scrollbar-color: var(--scroll-thumb) var(--scroll-track) !important;
   height: 8px !important;
 }
 .gantt-wrapper ._2k9Ys::-webkit-scrollbar { height: 8px !important; width: 8px !important; }
 .gantt-wrapper ._2k9Ys::-webkit-scrollbar-corner { background: var(--scroll-track) !important; }
 .gantt-wrapper ._2k9Ys::-webkit-scrollbar-track { background: var(--scroll-track) !important; border-radius: 999px !important; }
 .gantt-wrapper ._2k9Ys::-webkit-scrollbar-thumb { background: var(--scroll-thumb) !important; border-radius: 999px !important; border: 0 !important; background-clip: initial !important; }
 .gantt-wrapper ._2k9Ys::-webkit-scrollbar-thumb:hover { filter: brightness(1.2) !important; }
 .gantt-wrapper ._1eT-t {
   scrollbar-width: thin !important;
   scrollbar-color: var(--scroll-thumb) var(--scroll-track) !important;
 }
 .gantt-wrapper ._1eT-t::-webkit-scrollbar { width: 8px !important; }
 .gantt-wrapper ._1eT-t::-webkit-scrollbar-track { background: var(--scroll-track) !important; border-radius: 999px !important; }
 .gantt-wrapper ._1eT-t::-webkit-scrollbar-thumb { background: var(--scroll-thumb) !important; border-radius: 999px !important; border: 0 !important; background-clip: initial !important; }

 /* === Light mode === */
 html[data-theme="light"] .gantt-wrapper > div:not(.gantt-empty-chart) {
 background: linear-gradient(180deg, #edf0fa, #f2f5fc) !important;
 color: var(--text) !important;
 }
 html[data-theme="light"] .gantt-wrapper ._2dZTy { fill: #edf0fa !important; }
 html[data-theme="light"] .gantt-wrapper ._2dZTy:nth-child(even) { fill: #dfe5f4 !important; }
 html[data-theme="light"] .gantt-wrapper ._34SS0:nth-of-type(even) { background-color: #dfe5f4 !important; }
 html[data-theme="light"] .gantt-wrapper ._35nLX { fill: rgb(39 58 115 / 48%) !important; stroke: #2e458b !important; stroke-width: 1.5 !important; }
 html[data-theme="light"] .gantt-wrapper ._3zRJQ { fill: #172141 !important; }
 html[data-theme="light"] .gantt-wrapper ._3T42e { background: linear-gradient(180deg, #edf0fa, #f2f5fc) !important; color: var(--text) !important; }
 html[data-theme="light"] .gantt-wrapper ._1nBOt, html[data-theme="light"] .gantt-wrapper ._2B2zv { background: linear-gradient(180deg, #edf0fa, #f2f5fc) !important; color: var(--text) !important; }
 html[data-theme="light"] .gantt-wrapper ._29NTg { color: var(--muted) !important; }
 html[data-theme="light"] .gantt-wrapper ._3rUKi, html[data-theme="light"] .gantt-wrapper ._RuwuK, html[data-theme="light"] .gantt-wrapper ._1rLuZ {
 stroke: rgba(255,255,255,0.25) !important;
 }
 html[data-theme="light"] .gantt-wrapper ._3_ygE, html[data-theme="light"] .gantt-wrapper ._3ZbQT {
 border-color: rgba(90,110,190,0.12) !important;
 }
 html[data-theme="light"] .gantt-wrapper ._2eZzQ { border-color: rgba(90,110,190,0.12) !important; }
 html[data-theme="light"] .gantt-wrapper ._9w8d5 { fill: rgba(255,255,255,0.7) !important; }
 html[data-theme="light"] .gantt-wrapper ._2q1Kt, html[data-theme="light"] .gantt-wrapper ._3KcaM {
 fill: rgba(255,255,255,0.7) !important;
 }
 html[data-theme="light"] .gantt-wrapper ._2QjE6 { color: var(--muted-2) !important; }
 html[data-theme="light"] .gantt-wrapper ._3w_5u { fill: rgba(60,100,220,0.2) !important; }
 html[data-theme="light"] .gantt-wrapper .today rect { fill: rgba(60,100,220,0.12) !important; }
 /* Force all SVG lines, paths, and polygons in the chart area to white */
 html[data-theme="light"] .gantt-wrapper svg line { stroke: rgba(255,255,255,0.5) !important; }
 html[data-theme="light"] .gantt-wrapper svg path { stroke: rgba(255,255,255,0.5) !important; }
 html[data-theme="light"] .gantt-wrapper svg polygon { fill: rgba(255,255,255,0.8) !important; stroke: rgba(255,255,255,0.5) !important; }
 html[data-theme="light"] .gantt-wrapper svg g line { stroke: rgba(255,255,255,0.5) !important; }
 html[data-theme="light"] .gantt-wrapper svg g path { stroke: rgba(255,255,255,0.7) !important; }
 html[data-theme="light"] .gantt-wrapper svg g polygon { fill: rgba(255,255,255,0.8) !important; stroke: rgba(255,255,255,0.5) !important; }
 `}</style>
          {ganttTasks.length > 0 ? (
            <><div className="tiny" role="note">Bars show planned dates only. Completion percentages and dependencies are unavailable.</div>
              <Gantt tasks={ganttTasks} viewMode={ViewMode.Month} columnWidth={columnWidth} TooltipContent={({ task }) => {
                const evidence = ganttSeed?.tasks?.find(item => item.id === task.id);
                return <div className="gantt-evidence-tooltip" style={{background:'#142242',color:'#eef3ff',padding:'10px',borderRadius:'6px'}}><strong>{task.name}</strong><div>Planned: {evidence?.start} to {evidence?.end}</div><div>Status: {evidence?.status ?? 'unavailable'}</div><div>Completion percentage unavailable</div></div>;
              }} />
            </>
          ) : (
            <div className="gantt-empty-chart" role="status" aria-live="polite">
              <div className="gantt-empty-header" aria-hidden="true">
                <div className="gantt-empty-task-heading">WORK ITEM</div>
                <div className="gantt-empty-months">
                  {ganttMonths.map((month) => (
                    <div className="gantt-empty-month" key={month.key} title={month.title}>{month.label}</div>
                  ))}
                </div>
              </div>
              <div className="gantt-empty-body">
                <div className="gantt-empty-work-column">
                  <span>No work items</span>
                </div>
                <div className="gantt-empty-plot">
                  <div className="gantt-empty-month-grid" aria-hidden="true">
                    {ganttMonths.map((month) => <div key={month.key} />)}
                  </div>
                  <div className="gantt-empty-notice">
                    <CalendarDays size={18} aria-hidden="true" />
                    <strong>{ganttEmptyTitle}</strong>
                    <span>{ganttEmptyDescription}</span>
                  </div>
                </div>
              </div>
              <div className="gantt-empty-footer">
                {!cardSeeds || cardSeeds.status === 'loading'
                  ? 'Loading schedule data from the project API.'
                  : cardSeeds.status === 'error'
                    ? 'Schedule data is temporarily unavailable from the API.'
                    : ganttSeed?.provenance?.reason ?? (!currentProjectId
                      ? 'No API-backed project is selected.'
                      : 'No dated work items were returned by the API.')}
              </div>
            </div>
          )}
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>Action</span></div>
    <section className="dashboard-grid">
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Development Actions</div><div className="card-sub">{developmentActionsCard?.status_line ?? liveSeedUnavailableMessage}</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>{developmentActionsCard?.metric.value ?? 'N/A'}</span>
        </div>
        {developmentActionItems.length > 0 ? developmentActionItems.map((item, index) => {
          const url = trustedPipelineRunUrl({ id: item.run_id ?? '', provider: item.provider_code ?? '', source_resource: item.source_resource ?? null, url: item.url ?? null });
          return <div className="action-item" key={item.source_record_id || `${item.title}-${index}`}>
            <div className="action-dot" style={evidenceDotStyle(item.cta, 'var(--blue)')}></div>
            <div className="action-text"><div className="action-name">{item.title}</div><div className="action-meta">{item.description}</div></div>
            {url ? <a className="action-cta" href={url} target="_blank" rel="noopener noreferrer" aria-label={`Open failed run ${item.run_id} in provider`}>Review provider run</a> : <span className="action-cta" style={{cursor:'default', color:'var(--muted-2)'}}>Provider link unavailable</span>}
          </div>;
        }) : (
          <div className="action-item">
            <div className="action-dot" style={evidenceDotStyle(developmentActionsCard?.metric.value ?? 'N/A', 'var(--muted-2)')}></div>
            <div className="action-text"><div className="action-name">{developmentActionsCard?.metric.label ?? 'Actionable findings'}</div><div className="action-meta">{developmentActionsCard?.description ?? liveSeedUnavailableMessage}</div></div>
            <div className="action-cta">{developmentActionsCard?.metric.value ?? 'N/A'}</div>
          </div>
        )}
      </article>
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Governance Gates</div><div className="card-sub">{governanceGatesCard?.status_line ?? liveSeedUnavailableMessage}</div></div>
          <span className="soft-pill" style={{padding: "5px 8px", fontSize: "0.6875rem"}}>{governanceGatesCard?.metric.value ?? 'N/A'}</span>
        </div>
        {governanceGateDetails.length > 0 ? governanceGateDetails.map((detail) => (
          <div className="gate-row" key={detail.label}><span>{detail.label}</span><span className="gate-pill">{detail.value}</span></div>
        )) : (
          <>
            <div className="gate-row"><span>Configured gate results</span><span className="gate-pill">{governanceGatesCard?.metric.value ?? 'N/A'}</span></div>
            <div className="tiny" style={{marginTop: "8px", lineHeight: "1.5"}}>{governanceGatesCard?.description ?? liveSeedUnavailableMessage}</div>
          </>
        )}
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={() => { setGateOverrideInitialTab('overrides'); setGateOverrideModalOpen(true); }}><Unlock size={13}/><span className="btn-label">Override history</span></button>
          <button data-api-live-action="true" className="wide-btn" onClick={() => { setGateOverrideInitialTab('audit'); setGateOverrideModalOpen(true); }}><Scroll size={13}/><span className="btn-label">View Logs</span></button>
        </div>
      </article>
    </section>
    <ProjectCardSections
      cardSet={cardSet}
      onAction={handleCardAction}
      omitTitles={['Gate Status', 'Policy Violations', 'Confidence Score', 'Audit Trail']}
    />
    <div className="section-lbl"><span>Development status</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Project KPI Health</div><div className="card-sub">{currentProject || 'Select a project'} · calculated from project data</div></div><span className="mini-icon"><TrendingUp size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "10px"}}>
          <div className="metric-main">{projectKpiSeed?.metric.value ?? 'N/A'}</div>
          <div className="metric-fade">{projectKpiSeed?.metric.label ?? 'project health'}</div>
        </div>
        <div className="tiny" style={{marginTop: "10px", lineHeight: "1.6"}}>
          {projectKpiSeed?.description ?? 'Project-scoped repository, CI, and delivery metrics are not connected yet.'}
        </div>
      </article>
      <article className="card span-8">
        <div className="card-head"><div><div className="card-title">Milestone Roadmap</div><div className="card-sub">Dated milestones from selected sources</div></div><span className="mini-icon"><Map size={13}/></span></div>
        <div style={{marginTop: "8px"}}>
          {milestoneItems.length > 0 ? milestoneItems.map((item) => (
              <div className="milestone-item" key={item.id}>
                <div className="milestone-top"><span className="milestone-name">{item.name}</span></div>
                <div className="milestone-meta"><span>Target: {item.planned_date ?? 'N/A'}</span><span>{item.status ?? 'Status unavailable'}</span></div>
              </div>
          )) : (
            <div className="tiny" role="status">
              {cardSeeds?.status === 'error'
                ? 'Milestone data unavailable from API.'
                : cardSeeds?.status === 'ready'
                  ? milestoneSeed?.metric.value === '0' ? 'No dated milestones in the current selected inventory.' : milestoneSeed?.description ?? 'Milestone evidence is unavailable for this project.'
                  : 'Loading milestones from API…'}
            </div>
          )}
          {milestoneItems.length > 0 && <div className="tiny">Showing {milestoneItems.length} of {milestoneSeed?.metric.value ?? 'N/A'} dated milestones. Status is reported by the source; progress is not inferred.</div>}
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Active Sessions</div><div className="card-sub">Persisted RI sessions in the selected scope</div></div><div className="card-sub">{activeSessionsCard?.metric.value ?? 'N/A'}</div></div>
        <div style={{marginTop: "8px"}}>
          {activeSessionItems.length > 0 ? activeSessionItems.slice(0, 2).map((session) => (
            <div className="agent-row" key={session.id}>
              <div>
                <div className="agent-name">{session.title}</div>
                <div className="agent-meta">{session.project_name ? `${session.project_name} · ` : ''}Updated · {formatSessionUpdatedAt(session.updated_at)}</div>
              </div>
              <div className="agent-cost">{session.status}</div>
            </div>
          )) : (
            <div className="tiny" role="status">
              {activeSessionsCard?.metric.value === '0'
                ? 'No active RI sessions in this scope.'
                : activeSessionsCard?.description ?? (cardSeeds?.status === 'loading' ? 'Loading active sessions from API…' : 'N/A · active session details are unavailable.')}
            </div>
          )}
        </div>
        <button className="wide-btn" data-api-live-action="true" style={{marginTop: "auto"}} onClick={() => { setActiveSessionsInitialTab('live'); setActiveSessionsModalOpen(true); }}><List size={13}/><span className="btn-label">View All Sessions</span></button>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Session History</div><div className="card-sub">{sessionHistoryCard?.metric.value ?? 'N/A'} persisted RI sessions in this scope</div></div></div>
        <div style={{marginTop: "8px"}}>
          {sessionHistoryItems.length > 0 ? sessionHistoryItems.slice(0, 2).map((session) => {
            const initials = session.title.trim().split(/\s+/).slice(0, 2).map((part) => part.charAt(0)).join('').toUpperCase() || 'RI';
            return (
              <div className="history-row" key={session.id}>
                <div className="history-avatar">{initials}</div>
                <div className="history-text">
                  <div style={{fontWeight: "600"}}>{session.title}</div>
                  <div style={{color: "var(--muted-2)"}}>{session.project_name ? `${session.project_name} · ` : ''}Updated · {formatSessionUpdatedAt(session.updated_at)}</div>
                  <div className="history-status">Status · {session.status}</div>
                </div>
              </div>
            );
          }) : (
            <div className="tiny" role="status">
              {sessionHistoryCard?.metric.value === '0'
                ? 'No RI sessions have been persisted in this scope.'
                : sessionHistoryCard?.description ?? (cardSeeds?.status === 'loading' ? 'Loading session history from API…' : 'N/A · session history is unavailable.')}
            </div>
          )}
        </div>
        <button className="wide-btn" data-api-live-action="true" style={{marginTop: "auto"}} onClick={() => { setSessionHistoryInitialTab('log'); setSessionHistoryModalOpen(true); }}><Scroll size={13}/><span className="btn-label">View Full Log</span></button>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Agent Fleet</div><div className="card-sub">Prometheus-mapped agent targets and live health</div></div><span className="tiny">{liveCard('Agent Fleet')?.metric.value ?? 'N/A'}</span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Registry</span><span>N/A</span></div>
        <div className="line-item"><span>Authorization</span><span>N/A</span></div>
        <div className="line-item"><span>Policies</span><span>N/A</span></div>
        <div className="tiny" style={{marginTop: "10px", lineHeight: "1.6", color: "#8291be"}}>N/A · agent registry and policy telemetry are not connected.</div>
        <div className="dual-row">
          <button className="low-btn" onClick={() => { setFleetModalTab('sessions'); setFleetModalOpen(true); }}><Bot size={13}/><span className="btn-label">Manage Fleet</span></button>
          <button className="wide-btn" onClick={() => { setFleetModalTab('policies'); setFleetModalOpen(true); }}><Shield size={13}/><span className="btn-label">View Policies</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Policy Violations</div><div className="card-sub">Selected-source security findings</div></div><span className="mini-icon accent-red"><AlertTriangle size={13}/></span></div>
        <div style={{marginTop: "10px"}}>
          <div className="big-num" style={{fontSize: "1.75rem", marginTop: "0"}}>{policyFindingsCard?.metric.value ?? 'N/A'}</div>
          <div className="tiny" style={{marginTop: "2px"}}>{policyFindingsCard?.metric.label ?? 'policy violations'}</div>
        </div>
        <div className="push-box" style={{marginTop: "12px", background: "rgba(229,108,115,0.06)", borderColor: "rgba(229,108,115,0.16)"}}>
          {['Critical findings', 'High findings', 'Medium / low findings'].map(label => <div className="line-item" key={label}><span>{label}</span><span>{policyFindingDetail(label)}</span></div>)}
          {codeScanningUnavailable && <div className="tiny">Code Scanning inventory: N/A. See imported findings for details.</div>}
        </div>
        <button className="wide-btn" data-api-live-action="true" style={{marginTop: "auto"}} onClick={() => { setPolicyViolationsInitialTab('violations'); setPolicyViolationsModalOpen(true); }}><Shield size={13}/><span className="btn-label">Review imported findings</span></button>
      </article>
      <article className="card span-4">
        <div className="card-head">
          <div><div className="card-title">Artifact Traceability</div><div className="card-sub">Requirement-to-acceptance-criteria links</div></div>
          <span style={{fontSize: "0.625rem", padding: "3px 9px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "700"}}>{liveCard('Artifact Traceability')?.metric.value ?? 'N/A'}</span>
        </div>
        <div className="chain-list">
          <div className="chain-item">
            <div className="chain-dot" style={traceabilityDotStyle(traceabilityRequirements)}></div>
            <div className="chain-line"></div>
            <div><div className="chain-label">Requirement</div><div className="chain-sub">{traceabilityRequirements}</div></div>
          </div>
          <div className="chain-item">
            <div className="chain-dot" style={traceabilityDotStyle(traceabilityCommits)}></div>
            <div className="chain-line"></div>
            <div><div className="chain-label">Code / Commit</div><div className="chain-sub">{traceabilityCommits}</div></div>
          </div>
          <div className="chain-item">
            <div className="chain-dot" style={traceabilityDotStyle(traceabilityExecutions)}></div>
            <div className="chain-line"></div>
            <div><div className="chain-label">Tests</div><div className="chain-sub">{traceabilityExecutions}</div></div>
          </div>
          <div className="chain-item">
            <div className="chain-dot" style={traceabilityDotStyle(traceabilityDeployments)}></div>
            <div><div className="chain-label" style={{color: "var(--muted)"}}>Deployment</div><div className="chain-sub">{traceabilityDeployments}</div></div>
          </div>
        </div>
        <button className="wide-btn" style={{marginTop: "auto"}} onClick={() => { setArtifactTraceInitialTab('trace'); setArtifactTraceModalOpen(true); }}><GitPullRequest size={13}/><span className="btn-label">Review saved requirement links</span></button>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Code Review Queue</div><div className="card-sub">{!codeReviewCard || String(codeReviewCard.metric.value).startsWith('N/A') ? codeReviewCard?.description ?? liveSeedUnavailableMessage : 'Pull requests synchronized from the selected repositories and projects'}</div></div></div>
        <div className="metric-row" style={{marginTop: "8px"}}>
          <div className="metric-main" style={{fontSize: "1.3rem"}}>{codeReviewCard?.metric.value ?? 'N/A'}</div>
          <div className="metric-fade">{codeReviewCard?.metric.label ?? 'open pull requests'}</div>
        </div>
        {codeReviewSources && <div className="line-item" style={{marginTop: '6px'}}><span>Complete selected sources</span><span>{codeReviewSources.value}</span></div>}
        {codeReviewEvidence && <div className="line-item" style={{display: 'block', overflowWrap: 'anywhere'}}><div>{codeReviewEvidence.label}</div><div className="metric-fade">{codeReviewEvidence.value}</div></div>}
        <div className="metric-fade">Approval history and stale branches are not measured.</div>
        <div className="dual-row">
          <button className="low-btn" onClick={() => { setCodeReviewInitialTab('queue'); setCodeReviewModalOpen(true); }}><Eye size={13}/><span className="btn-label">Review Queue</span></button>
          <button className="wide-btn" onClick={() => { setCodeReviewInitialTab('approved'); setCodeReviewModalOpen(true); }}><Clock size={13}/><span className="btn-label">Approval History</span></button>
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>Governance &amp; handoff</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Branch &amp; Version Health</div><div className="card-sub">{!branchHealthCard || String(branchHealthCard.metric.value).startsWith('N/A') ? branchHealthCard?.description ?? liveSeedUnavailableMessage : 'Selected GitHub repository inventory'}</div></div><span className="mini-icon accent-green"><GitBranch size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main">{branchHealthCard?.metric.value ?? 'N/A'}</div><div className="metric-fade">{branchHealthCard?.metric.label ?? 'tracked branches'}</div></div>
        <div className="line-item"><span>Repositories covered</span><span>{liveDetail('Branch & Version Health', 'Repositories covered')}</span></div>
        <div className="line-item"><span>Provider-reported protected</span><span>{liveDetail('Branch & Version Health', 'Provider-reported protected')}</span></div>
        <div className="line-item"><span>Provider-reported unprotected</span><span>{liveDetail('Branch & Version Health', 'Provider-reported unprotected')}</span></div>
        <div className="line-item"><span>Required checks on current tip</span><span>{requiredCheckSummary}</span></div>
        <div className="conf-bar-wrap" style={{marginTop: "10px"}}>
          <div className="conf-row"><span>Branch protection coverage</span><div className="conf-bar"><div className="conf-fill" style={{width: `${protectionCoverage ?? 0}%`}}></div></div><span>{protectionCoverage === null ? 'N/A' : `${protectionCoverage}%`}</span></div>
        </div>
        <button className="wide-btn" style={{marginTop: "auto"}} onClick={() => { setBranchHealthInitialTab('branches'); setBranchHealthModalOpen(true); }}><GitBranch size={13}/><span className="btn-label">View Branch Inventory</span></button>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Gate Override Log</div><div className="card-sub">Audit trail</div></div><span className="mini-icon accent-amber"><ShieldOff size={13}/></span></div>
        <p>{liveCard('Gate Override Log')?.metric.value ?? 'N/A'} active scoped waivers. Raw failed or missing-data evidence remains unchanged.</p>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={() => { setGateOverrideInitialTab('overrides'); setGateOverrideModalOpen(true); }}><Layers size={13}/><span className="btn-label">View All</span></button>
          <button data-api-live-action="true" className="wide-btn" onClick={() => { setGateOverrideInitialTab('audit'); setGateOverrideModalOpen(true); }}><Scroll size={13}/><span className="btn-label">Audit Trail</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head">
          <div><div className="card-title">Handoff Signals</div><div className="card-sub">Assigned reviews of mapped provider items</div></div>
          <span className="broadcasting-badge">{liveCard('Handoff Signals')?.metric.value ?? 'N/A'}</span>
        </div>
        {['Pending','Paused','Accepted'].map(label=><div className="signal-row" key={label}><span>{label} requests</span><span>{liveCard('Handoff Signals')?.details?.find(row=>row.label===label)?.value??'N/A'}</span></div>)}
        <div className="dual-row">
          <button className="low-btn" data-api-live-action="true" onClick={() => { setHandoffSignalsInitialTab('signals'); setHandoffSignalsModalOpen(true); }}><Send size={13}/><span className="btn-label">QA handoff reviews</span></button>
          <button className="wide-btn" data-api-live-action="true" onClick={() => { setHandoffSignalsInitialTab('gates'); setHandoffSignalsModalOpen(true); }}><Eye size={13}/><span className="btn-label">Source readiness</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Confidence Scoring</div><div className="card-sub">Saved evidence-coverage rubric, not a probability</div></div><span className="metric-main" style={{fontSize: "1.1rem"}}>{liveCard('Confidence Scoring')?.metric.value ?? 'N/A'}</span></div>
        <div className="conf-bar-wrap" style={{marginTop: "10px"}}>
          {(liveCard('Confidence Scoring')?.details??[]).map((row,index)=><div className="conf-row" key={index}><span>{row.label}</span><span>{row.value}</span></div>)}
        </div>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={() => { setConfidenceScoringInitialTab('scores'); setConfidenceScoringModalOpen(true); }}><Eye size={13}/><span className="btn-label">View Details</span></button>
          <button data-api-live-action="true" className="wide-btn" onClick={() => { setConfidenceScoringInitialTab('scores'); setConfidenceScoringModalOpen(true); }}><RefreshCw size={13}/><span className="btn-label">Evaluate Evidence</span></button>
        </div>
      </article>
      <article className="card span-8">
        <div className="card-head"><div><div className="card-title">Override Signal Log</div><div className="card-sub">Persisted manual interventions</div></div><span className="soft-pill" style={{padding: "5px 8px", fontSize: "0.6875rem"}}>{liveCard('Override Signal Log')?.metric.value ?? 'N/A'}</span></div>
        <p>Saved scoped waiver decisions; independent review is required. Original gate evidence is never relabeled as passed.</p>
        {(liveCard('Override Signal Log')?.details??[]).map((row,index)=><div className="line-item" key={index}><span>{row.label}</span><span>{row.value}</span></div>)}
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={() => { setOverrideSignalLogInitialTab('log'); setOverrideSignalLogModalOpen(true); }}><Clock size={13}/><span className="btn-label">View History</span></button>
          <button data-api-live-action="true" className="wide-btn" style={{background: "linear-gradient(180deg,rgba(229,108,115,0.8),rgba(180,60,68,0.8))"}} onClick={() => { setOverrideSignalLogInitialTab('active'); setOverrideSignalLogModalOpen(true); }}><XCircle size={13}/><span className="btn-label">Revoke</span></button>
        </div>
      </article>
    </section>
    {fleetModalOpen && (
      <AgentFleetModal
        initialTab={fleetModalTab}
        scope={{ workspaceId: currentWorkspaceId, projectId: currentProjectId }}
        onClose={() => setFleetModalOpen(false)}
      />
    )}
    {govModalOpen && (
      <GovernanceGatesModal
        initialTab={govModalTab}
        onClose={() => setGovModalOpen(false)}
      />
    )}
    {cdmModalOpen && (
      <CodeDeliveryModal
        initialTab={cdmModalTab}
        title={cdmModalTitle}
        onClose={() => setCdmModalOpen(false)}
      />
    )}
    {hdmModalOpen && (
      <HandoffDeliveryModal
        initialTab={hdmModalTab}
        title={hdmModalTitle}
        onClose={() => setHdmModalOpen(false)}
      />
    )}
    {dsmModalOpen && (
      <DevStatusModal
        initialTab={dsmModalTab}
        initialSection={dsmModalSection}
        title={dsmModalTitle}
        onClose={() => { setDsmModalOpen(false); setDsmModalSection(''); }}
      />
    )}
    {ghmModalOpen && (
      <GovernanceHandoffModal
        initialTab={ghmModalTab}
        title={ghmModalTitle}
        onClose={() => setGhmModalOpen(false)}
      />
    )}
    {newStoryModalOpen && (
      <NewStoryModal onClose={() => setNewStoryModalOpen(false)} />
    )}
    {boardSyncModalOpen && (
      <BoardSyncModal initialTab={boardSyncInitialTab} onClose={() => setBoardSyncModalOpen(false)} />
    )}
    {enhancementQueueModalOpen && (
      <EnhancementQueueModal onClose={() => setEnhancementQueueModalOpen(false)} />
    )}
    {bddScenariosModalOpen && (
      <BDDScenariosModal initialTab={bddScenariosInitialTab} onClose={() => setBddScenariosModalOpen(false)} />
    )}
    {complianceTagsModalOpen && (
      <ComplianceTagsModal initialTab={complianceTagsInitialTab} onClose={() => setComplianceTagsModalOpen(false)} />
    )}
    {completenessModalOpen && (
      <BACompletenessModal initialTab={completenessInitialTab} onClose={() => setCompletenessModalOpen(false)} />
    )}
    {storyPipelineModalOpen && (
      <BAStoryModal initialTab="inbox" onClose={() => setStoryPipelineModalOpen(false)} />
    )}
    {acGeneratorModalOpen && (
      <ACGeneratorModal initialTab={acGeneratorInitialTab} onClose={() => setAcGeneratorModalOpen(false)} />
    )}
    {freshnessCoverageModalOpen && (
      <FreshnessCoverageModal initialTab={freshnessCoverageInitialTab} onClose={() => setFreshnessCoverageModalOpen(false)} />
    )}
    {meetingIntelModalOpen && (
      <MeetingIntelligenceModal initialTab={meetingIntelInitialTab} onClose={() => setMeetingIntelModalOpen(false)} />
    )}
    {channelMonitorModalOpen && (
      <ChannelMonitoringModal initialTab={channelMonitorInitialTab} onClose={() => setChannelMonitorModalOpen(false)} />
    )}
    {domainPatternsModalOpen && (
      <DomainPatternsModal initialTab={domainPatternsInitialTab} onClose={() => setDomainPatternsModalOpen(false)} />
    )}
    {dependencyGraphModalOpen && (
      <DependencyGraphModal initialTab={dependencyGraphInitialTab} onClose={() => setDependencyGraphModalOpen(false)} />
    )}
    {sessionLearningModalOpen && (
      <SessionLearningModal initialTab={sessionLearningInitialTab} onClose={() => setSessionLearningModalOpen(false)} />
    )}
    {activeSessionsModalOpen && (
      <ActiveSessionsModal initialTab={activeSessionsInitialTab} onClose={() => setActiveSessionsModalOpen(false)} />
    )}
    {sessionHistoryModalOpen && (
      <SessionHistoryModal initialTab={sessionHistoryInitialTab} onClose={() => setSessionHistoryModalOpen(false)} />
    )}
    {policyViolationsModalOpen && (
      <PolicyViolationsModal initialTab={policyViolationsInitialTab} onClose={() => setPolicyViolationsModalOpen(false)} />
    )}
    {securityFindingsModalOpen && (
      <SecurityFindingsModal onClose={() => setSecurityFindingsModalOpen(false)} />
    )}
    {artifactTraceModalOpen && (
      <ArtifactTraceabilityModal initialTab={artifactTraceInitialTab} onClose={() => setArtifactTraceModalOpen(false)} />
    )}
    {codeReviewModalOpen && (
      <CodeReviewQueueModal initialTab={codeReviewInitialTab} onClose={() => setCodeReviewModalOpen(false)} />
    )}
    {branchHealthModalOpen && (
      <BranchVersionHealthModal initialTab={branchHealthInitialTab} branchCard={branchHealthCard} releaseCard={liveCard('Release Status')} onClose={() => setBranchHealthModalOpen(false)} />
    )}
    {gateOverrideModalOpen && (
      <GateOverrideLogModal initialTab={gateOverrideInitialTab} onClose={() => setGateOverrideModalOpen(false)} />
    )}
    {handoffSignalsModalOpen && (
      <HandoffSignalsModal initialTab={handoffSignalsInitialTab} onClose={() => setHandoffSignalsModalOpen(false)} />
    )}
    {confidenceScoringModalOpen && (
      <ConfidenceScoringModal initialTab={confidenceScoringInitialTab} onClose={() => setConfidenceScoringModalOpen(false)} />
    )}
    {overrideSignalLogModalOpen && (
      <OverrideSignalLogModal initialTab={overrideSignalLogInitialTab} onClose={() => setOverrideSignalLogModalOpen(false)} />
    )}

  </div>
);
};
