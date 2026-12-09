import React, { useState, useEffect, useRef } from 'react';
import { Activity, BarChart2, BarChart3, Bot, Brain, BrainCircuit, CheckCircle, Clock, Code, Database, Download, Eye, FileCode, FileText, Filter, FolderOpen, GitBranch, GitMerge, LayoutList, Lightbulb, Link2, List, ListChecks, ListFilter, ListTodo, Map, MessageCircle, Mic, Network, Play, Plug, Plus, PlusCircle, Radio, RefreshCw, Scroll, ScrollText, Search, Send, Settings, Settings2, Share2, Shield, ShieldCheck, SkipForward, Sparkles, Table, Tag, Target, Upload, Video, Wand2 } from 'lucide-react';
import { useAppStore } from '../store';
import type { ProjectCardSet } from '../types';
import { getProjectCards } from '../data/projectCards';
import { normalizeActionKey } from '../utils/normalizeActionKey';
import { BAStoryModal } from '../components/modals/BAStoryModal';
import { BACompletenessModal } from '../components/modals/BACompletenessModal';
import { BAConflictModal } from '../components/modals/BAConflictModal';
import { ACGeneratorModal } from '../components/modals/ACGeneratorModal';
import { EnhancementQueueModal } from '../components/modals/EnhancementQueueModal';
import { ComplianceTagsModal } from '../components/modals/ComplianceTagsModal';
import { BDDScenariosModal } from '../components/modals/BDDScenariosModal';
import { BoardSyncModal } from '../components/modals/BoardSyncModal';
import { MeetingIntelligenceModal } from '../components/modals/MeetingIntelligenceModal';
import { FreshnessCoverageModal } from '../components/modals/FreshnessCoverageModal';
import { ChannelMonitoringModal } from '../components/modals/ChannelMonitoringModal';
import { DependencyGraphModal } from '../components/modals/DependencyGraphModal';
import { DomainPatternsModal } from '../components/modals/DomainPatternsModal';
import { NewStoryModal } from '../components/modals/NewStoryModal';
import type { ImportedRIDraft } from '../components/modals/NewStoryModal';
import { StoryInboxItemsModal } from '../components/modals/StoryInboxItemsModal';
import { RIWorkflowPanel } from '../components/ri/RIWorkflowPanel';
import { useCardSeeds } from '../components/ui/ApiSeedSurface';
import { ProjectCardSections } from '../components/ui/ProjectCardSections';
import { StakeholderSignoffModal } from '../components/modals/StakeholderSignoffModal';
import { ProjectEvidenceInventoryModal } from '../components/modals/ProjectEvidenceInventoryModal';
import { cardChatContext } from '../components/ui/cardChatContext';
import './views.css';
import './components.css';

const IconMap: Record<string, React.ComponentType<{ size?: number }>> = {
  Activity, BarChart2, BarChart3, Bot, Brain, BrainCircuit, CheckCircle, Clock,
  Code, Database, Download, Eye, FileCode, FileText, Filter, FolderOpen,
  GitBranch, GitMerge, LayoutList, Lightbulb, Link2, List, ListChecks, ListFilter,
  ListTodo, Map, MessageCircle, Mic, Network, Play, Plug, Plus, PlusCircle,
  Radio, RefreshCw, Scroll, ScrollText, Search, Send, Settings, Settings2,
  Share2, Shield, ShieldCheck, SkipForward, Sparkles, Table, Tag, Target,
  Upload, Video, Wand2,
};

const ELICIT_PHASES = [
  { label: 'DISCOVER', instruction: 'Describe the intended change, affected users and desired outcome. Ask for missing information rather than inventing it.' },
  { label: 'CLARIFY', instruction: 'Clarify which data is read or written, who acts, and which approval rules apply. Do not assume answers or regulatory thresholds.' },
  { label: 'CHALLENGE', instruction: 'Review ambiguity, edge cases and conflicts using only the supplied requirement evidence. Distinguish questions from verified findings.' },
  { label: 'DRAFT', instruction: 'Help prepare a requirement draft from confirmed input. Use the persisted RI workspace to save or analyze it; selecting this guidance has not generated or approved artifacts.' },
];

const RI_CONTEXTS: Record<string, { title: string; instruction: string }> = {
  elicit: { title: 'Requirements Inventory', instruction: ELICIT_PHASES[0].instruction },
  completeness: { title: 'Completeness Score', instruction: 'Review the measured readiness evidence and ask for missing requirement details; do not invent scores or requirements.' },
  conflicts: { title: 'Conflict Radar', instruction: 'Review persisted conflict evidence. Do not fabricate business rules, user confirmations, resolutions or regulatory thresholds.' },
  enhance: { title: 'Enhancement Queue', instruction: 'Review explicit refinement gaps and propose questions. A proposed improvement is not a saved or approved requirement.' },
  compliance: { title: 'Compliance Tags', instruction: 'Review configured framework metadata. Framework configuration is not proof of per-requirement tags or compliance.' },
  transcript: { title: 'Meeting Intelligence', instruction: 'Review available meeting metadata only. No transcript was loaded or processed by selecting this prompt; extracted signals require persisted evidence.' },
};

const RI_BUTTONS: Array<{ key: string; icon: React.ReactNode; label: string }> = [
  { key: 'elicit',       icon: <MessageCircle size={13}/>, label: 'New requirement session' },
  { key: 'completeness', icon: <ListChecks size={13}/>,    label: 'Review story completeness' },
  { key: 'conflicts',    icon: <GitMerge size={13}/>,      label: 'Check for conflicts' },
  { key: 'enhance',      icon: <Sparkles size={13}/>,      label: 'Enhance vague stories' },
  { key: 'compliance',   icon: <Shield size={13}/>,        label: 'Map compliance tags' },
  { key: 'transcript',   icon: <Video size={13}/>,         label: 'Analyse transcript' },
];

const RISK_CARD: ProjectCardSet = {projectName:'Selected project',sections:[{id:'risk',cards:[{
  id:'owned-risk-assessment',title:'Risk Assessment',subtitle:'Owned risks and dated reviews',icon:'Shield',metric:{value:'N/A',label:'recorded risk assessment'},
  actions:[{label:'Risk register',icon:'FileText'}],
}]}]};

export const IntelligenceView: React.FC = () => {
  const { setChatOverride, chatHidden, setChatHidden, currentProject, currentProjectId, currentWorkspace, currentWorkspaceId, currentEnvironment, userName, userRole } = useAppStore();
  const cardSeeds = useCardSeeds();
  const [activePrompt, setActivePrompt] = useState<string | null>(null);
  const [elicitPhase, setElicitPhase] = useState<number | null>(null);
  const promptScope = JSON.stringify([currentProjectId, currentWorkspaceId, currentEnvironment, userName, userRole]);
  const previousPromptScope = useRef(promptScope);
  useEffect(() => {
    if (previousPromptScope.current === promptScope) return;
    previousPromptScope.current = promptScope;
    setActivePrompt(null);
    setElicitPhase(null);
    setChatOverride(null);
  }, [promptScope, setChatOverride]);
  const [cardSet, setCardSet] = useState<ProjectCardSet | null>(null);

  // Modal state
  const [baStoryOpen, setBaStoryOpen] = useState(false);
  const [storyItemsOpen, setStoryItemsOpen] = useState(false);
  const [newRequirementOpen, setNewRequirementOpen] = useState(false);
  const [importedDraft, setImportedDraft] = useState<ImportedRIDraft | undefined>();
  const [evidenceInventoryOpen,setEvidenceInventoryOpen]=useState(false);
  const [baStoryTab, setBaStoryTab] = useState<'inbox' | 'assigned' | 'ready'>('inbox');
  const [baCompletenessOpen, setBaCompletenessOpen] = useState(false);
  const [baCompletenessTab, setBaCompletenessTab] = useState<'overview' | 'by-project' | 'gaps'>('overview');
  const [baConflictOpen, setBaConflictOpen] = useState(false);
  const [signoffsOpen, setSignoffsOpen] = useState(false);
  const [acGenOpen, setAcGenOpen] = useState(false);
  const [acGenTab, setAcGenTab] = useState<'pending' | 'batch' | 'history'>('pending');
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

  useEffect(() => {
    const project = currentProject || 'All Projects';
    getProjectCards(project, userRole).then(setCardSet);
  }, [currentProject, userRole]);

  const loadPromptContext = (key: string, phase?: number) => {
    const prompt = RI_CONTEXTS[key];
    if (!prompt) return;
    const card = cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle[prompt.title] : undefined;
    const context = cardChatContext(prompt.title, card, cardSeeds?.status === 'error' ? cardSeeds.message : cardSeeds?.status ?? 'loading',
      `${currentWorkspace} / ${currentProject} / ${currentEnvironment} / intelligence`);
    context.messages.unshift({ role: 'user', text: `Guidance only: ${phase === undefined ? prompt.instruction : ELICIT_PHASES[phase].instruction}` });
    setChatOverride(context);
    if (chatHidden) setChatHidden(false);
  };

  const handlePhaseJump = (phase: number) => {
    if (!ELICIT_PHASES[phase]) return;
    setElicitPhase(phase);
    setActivePrompt('elicit');
    loadPromptContext('elicit', phase);
  };

  const handleNextPhase = () => {
    if (elicitPhase === null || elicitPhase >= ELICIT_PHASES.length - 1) return;
    handlePhaseJump(elicitPhase + 1);
  };

  const handlePrompt = (key: string) => {
    if (!RI_CONTEXTS[key]) return;
    setActivePrompt(key);
    loadPromptContext(key);
    setElicitPhase(key === 'elicit' ? 0 : null);
  };

  const handleCardAction = (actionKey: string) => {
    const key = normalizeActionKey(actionKey);
    if (key === 'create-ri-requirement') { setNewRequirementOpen(true); return; }
    // Story Inbox
    if (key === 'ba-story-inbox--imported-items') { setStoryItemsOpen(true); return; }
    if (key === 'ba-story-inbox--triage' || key === 'ba-story-inbox--assign') {
      setBaStoryTab('inbox'); setBaStoryOpen(true); return;
    }
    // Completeness Score
    if (key === 'ba-completeness-score--detail-report') {
      setBaCompletenessTab('by-project'); setBaCompletenessOpen(true); return;
    }
    if (key === 'ba-completeness-score--fix-lowest') {
      setBaCompletenessTab('gaps'); setBaCompletenessOpen(true); return;
    }
    // Conflict Radar
    if (key === 'ba-conflict-radar--resolve-all') {
      setBaConflictOpen(true); return;
    }
    if (key === 'ba-conflict-radar--dependency-graph' || key === 'dependency-graph-explore') {
      setDepGraphTab('graph'); setDepGraphOpen(true); return;
    }
    if (key === 'stakeholder-signoffs') {
      setSignoffsOpen(true); return;
    }
    if (key === 'dependency-graph-conflicts') {
      setDepGraphTab('conflicts'); setDepGraphOpen(true); return;
    }
    if (key === 'dependency-graph-monitor') {
      setDepGraphTab('monitor'); setDepGraphOpen(true); return;
    }
    // AC Review Queue
    if (key === 'ba-ac-review--review-all') {
      setAcGenTab('pending'); setAcGenOpen(true); return;
    }
    if (key === 'ba-ac-review--batch-approve') {
      setAcGenTab('batch'); setAcGenOpen(true); return;
    }
    // Enhancement Queue
    if (key === 'ba-enhancement-queue--process-queue' || key === 'ba-enhancement-queue--auto-generate') {
      setEnhancementOpen(true); return;
    }
    // Compliance Tags
    if (key === 'ba-compliance-tags--tag-all') {
      setComplianceTagsTab('manage'); setComplianceTagsOpen(true); return;
    }
    if (key === 'ba-compliance-tags--audit-report') {
      setComplianceTagsTab('audit'); setComplianceTagsOpen(true); return;
    }
    // BDD Scenarios
    if (key === 'ba-bdd-scenarios--browse') {
      setBddTab('scenarios'); setBddOpen(true); return;
    }
    if (key === 'ba-bdd-scenarios--generate') {
      setBddTab('generate'); setBddOpen(true); return;
    }
    // Push to Board / Board Sync
    if (key === 'ba-push-to-board--sync-all') {
      setBoardSyncTab('pending'); setBoardSyncOpen(true); return;
    }
    if (key === 'ba-push-to-board--configure' || key === 'ba-board-sync--test-connection') {
      setBoardSyncTab('connection'); setBoardSyncOpen(true); return;
    }
    if (key === 'ba-board-sync--sync-logs') {
      setBoardSyncTab('history'); setBoardSyncOpen(true); return;
    }
    // Meeting Intelligence
    if (key === 'meeting-intel-analyse') {
      setMeetingIntelTab('queue'); setMeetingIntelOpen(true); return;
    }
    if (key === 'meeting-intel-upload') {
      setMeetingIntelTab('upload'); setMeetingIntelOpen(true); return;
    }
    // Freshness & Coverage
    if (key === 'saved-criteria-review') {
      setFreshnessTab('coverage'); setFreshnessOpen(true); return;
    }
    if (key === 'freshness-coverage-scan') {
      setFreshnessTab('scan'); setFreshnessOpen(true); return;
    }
    if (key === 'freshness-coverage-report') {
      setFreshnessTab('report'); setFreshnessOpen(true); return;
    }
    // Channel Monitoring
    if (key === 'channel-monitor-feed') {
      setChannelMonitorTab('feed'); setChannelMonitorOpen(true); return;
    }
    if (key === 'channel-monitor-triage') {
      setChannelMonitorTab('triage'); setChannelMonitorOpen(true); return;
    }
    if (key === 'channel-monitor-configure') {
      setChannelMonitorTab('configure'); setChannelMonitorOpen(true); return;
    }
    // Domain Patterns
    if (key === 'domain-patterns-browse') {
      setDomainPatternsTab('patterns'); setDomainPatternsOpen(true); return;
    }
    if (key === 'domain-patterns-train') {
      setDomainPatternsTab('train'); setDomainPatternsOpen(true); return;
    }
    if (key === 'domain-patterns-validate') {
      setDomainPatternsTab('validate'); setDomainPatternsOpen(true); return;
    }
    // Fall through to RI chat prompt for known prompt keys
    if (RI_CONTEXTS[key]) {
      handlePrompt(key);
    }
  };

  const displayCardSet: ProjectCardSet | null = cardSet && {
    ...cardSet,
    sections: cardSet.sections.map((section) => ({
      ...section,
      cards: section.cards.map((card) => {
        const seed = cardSeeds?.status === 'ready' ? cardSeeds.cards[card.id] ?? cardSeeds.cardsByTitle[card.title] : undefined;
        const unavailable = cardSeeds?.status === 'error'
          ? 'Live API data unavailable'
          : cardSeeds?.status === 'ready'
            ? 'N/A · no matching API detail for this scope'
            : 'Loading live API data…';
        const criteriaReview = card.title === 'AC Review Queue';
        const storyReview = card.title === 'Story Inbox';
        const readinessReview = card.title === 'Completeness Score';
        const bddReview = card.title === 'BDD Scenarios';
        const conflictReview = card.title === 'Conflict Radar';
        const refinementReview = card.title === 'Enhancement Queue';
        const patternReview = card.title === 'Domain Patterns';
        const channelReview = card.title === 'Channel Monitoring';
        const complianceReview = card.title === 'Compliance Tags';
        const dependencyReview = card.title === 'Dependency Graph';
        const signoffReview = card.title === 'Stakeholder Alignment';
        const boardReview = ['Push to Board','Board Sync Health'].includes(card.title);
        return {
          ...card,
          subtitle: seed?.description ?? unavailable,
          actions: bddReview ? [{label:'Review saved scenarios',icon:'Eye',onClick:'ba-bdd-scenarios--browse'},{label:'Review generation source',icon:'FileText',onClick:'ba-bdd-scenarios--generate'}] : storyReview ? [{label:'View imported work items',icon:'Inbox',onClick:'ba-story-inbox--imported-items'},{label:'Review saved requirements',icon:'FileText',onClick:'ba-story-inbox--triage'},{label:'Create RI requirement',icon:'FileText',onClick:'create-ri-requirement'}] : readinessReview ? [{label:'Review readiness',icon:'BarChart3',onClick:'ba-completeness-score--detail-report'},{label:'Review refinement gaps',icon:'Eye',onClick:'ba-completeness-score--fix-lowest'}] : complianceReview ? [{label:'View configured frameworks',icon:'ShieldCheck',onClick:'ba-compliance-tags--audit-report'}] : dependencyReview ? [{label:'Review saved conflicts',icon:'Eye',onClick:'dependency-graph-conflicts'}] : signoffReview ? [...(card.actions ?? []),{label:'Requirement sign-offs',icon:'Eye',onClick:'stakeholder-signoffs'}] : channelReview ? [{label:'View Slack activity',icon:'MessageSquare',onClick:'channel-monitor-feed'}] : boardReview ? card.actions?.map(action=>{const key=action.onClick||`${card.id}--${action.label.toLowerCase().replace(/\s+/g,'-')}`;return {...action,onClick:key,label:/history|sync-logs/.test(key)?'Import history':/connection|configure/.test(key)?'Connections':'Publishing availability'};}) : patternReview ? card.actions?.map(action=>({...action,label:action.onClick==='domain-patterns-train'?'Review extraction sources':action.onClick==='domain-patterns-validate'?'Review saved status':action.label})) : refinementReview ? [{label:'Review saved refinement',icon:'Eye',onClick:'ba-enhancement-queue--process-queue'}] : conflictReview ? [{label:'Review saved conflicts',icon:'Eye',onClick:'ba-conflict-radar--resolve-all'}] : criteriaReview ? [{label:'Review saved criteria',icon:'Eye',onClick:'saved-criteria-review'}] : card.actions,
          metric: card.metric ? {
            ...card.metric,
            value: seed?.metric.value ?? 'N/A',
            label: seed?.metric.label ?? card.metric.label,
            color: undefined,
          } : undefined,
          description: card.description ? (seed?.description ?? unavailable) : undefined,
          statusLine: card.statusLine ? (seed?.status_line ?? unavailable) : undefined,
          extraRows: seed?.details ?? [],
          highlightBox: undefined,
        };
      }),
    })),
  };
  const suggestedSeed = cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle['Suggested Next Actions'] : undefined;
  const suggestionPlaceholder = cardSeeds?.status === 'error'
    ? 'Live API data unavailable'
    : cardSeeds?.status === 'ready'
      ? 'N/A · no action detail for this scope'
      : 'Loading live API data…';
  const suggestedItems = suggestedSeed?.items ?? (
    Number(suggestedSeed?.metric.value) > 0
      ? (suggestedSeed?.details ?? []).map((detail) => ({
          title: detail.label,
          description: detail.value,
          cta: 'Review in RI',
        }))
      : []
  );

  return (
  <div className="view">
    <div className="top-actions" style={{paddingBottom: "2px"}}>
      <span className="tag"><Plus size={13}/> New Requirement</span>
      <span className="tag"><RefreshCw size={13}/> Board source status · Data Readiness</span>
      <span className="tag" style={{color: "var(--muted-2)"}}><Radio size={13}/> Live API metrics</span>
    </div>
    <RIWorkflowPanel />
    <button className="low-btn" data-api-live-action="true" disabled={!currentWorkspaceId} onClick={() => {setFreshnessTab('coverage');setFreshnessOpen(true);}}>Review traceability</button>
    <button className="low-btn" data-api-live-action="true" disabled={!currentProjectId || !currentWorkspaceId} onClick={() => {setMeetingIntelTab('queue');setMeetingIntelOpen(true);}}>Meeting transcripts</button>
    <button className="low-btn" data-api-live-action="true" disabled={!currentWorkspaceId} onClick={() => {setDomainPatternsTab('patterns');setDomainPatternsOpen(true);}}>Review rule proposals</button>
    <button className="low-btn" data-api-live-action="true" disabled={!currentWorkspaceId} onClick={() => {setBoardSyncTab('connection');setBoardSyncOpen(true);}}>Review board imports</button>
    <ProjectCardSections cardSet={RISK_CARD}/>
    <div className="section-lbl"><span>Action</span></div>
    <section className="dashboard-grid">
      <div className="ri-hero span-6">
        <div>
          <div className="ri-hero-title">Ask RI</div>
          <div className="ri-hero-sub">Select a prompt to load it in the assistant panel. RI will guide you through elicitation, conflict detection, or story enhancement based on what you pick.</div>
        </div>
        <div className="ri-mode-grid">
          {RI_BUTTONS.map(({ key, icon, label }) => (
            <button
              key={key}
              className={`ri-mode-btn${activePrompt === key ? ' active' : ''}`}
              onClick={() => handlePrompt(key)}
            >
              <span className="ri-mode-icon">{icon}</span>
              {label}
            </button>
          ))}
        </div>
        {elicitPhase !== null ? (
          <div style={{marginTop:"10px"}}>
            <div style={{display:"flex",alignItems:"center",padding:"10px 12px",background:"rgba(18,28,54,.5)",border:"1px solid rgba(111,135,204,.1)",borderRadius:"10px"}}>
              {ELICIT_PHASES.map((phase, i) => (
                <React.Fragment key={phase.label}>
                  <button
                    onClick={() => handlePhaseJump(i)}
                    style={{
                      display:"flex",alignItems:"center",gap:"6px",flexShrink:0,
                      background: i === elicitPhase ? "rgba(111,146,255,.12)" : "transparent",
                      border: i === elicitPhase ? "1px solid rgba(111,146,255,.25)" : "1px solid transparent",
                      borderRadius:"8px",padding:"5px 10px",cursor:"pointer",
                      color: i < elicitPhase ? "var(--green)" : i === elicitPhase ? "var(--blue)" : "#8291be",
                      fontSize:"0.6875rem",fontWeight: i === elicitPhase ? 700 : 500,
                      transition:"all .15s",whiteSpace:"nowrap",
                    }}
                  >
                    <span style={{
                      width:"16px",height:"16px",borderRadius:"50%",flexShrink:0,
                      background: i < elicitPhase ? "var(--green)" : i === elicitPhase ? "var(--blue)" : "rgba(130,145,190,.2)",
                      border: i > elicitPhase ? "1px solid rgba(130,145,190,.4)" : "none",
                      display:"flex",alignItems:"center",justifyContent:"center",
                      fontSize:"0.55rem",fontWeight:700,color: i <= elicitPhase ? "#0a1428" : "#8291be",
                    }}>
                      {String(i + 1)}
                    </span>
                    {phase.label}
                  </button>
                  {i < ELICIT_PHASES.length - 1 && (
                    <div style={{flex:"1",height:"1px",background: i < elicitPhase ? "rgba(81,208,139,.4)" : "rgba(111,135,204,.15)",minWidth:"8px"}}/>
                  )}
                </React.Fragment>
              ))}
            </div>
            {elicitPhase < ELICIT_PHASES.length - 1 ? (
              <button className="wide-btn" style={{marginTop:"8px",width:"100%"}} onClick={handleNextPhase}>
                <SkipForward size={13}/><span className="btn-label">Advance to {ELICIT_PHASES[elicitPhase + 1].label}</span>
              </button>
            ) : (
              <div className="status-line" style={{marginTop:"8px",textAlign:"center"}}>Draft guidance selected; no artifact has been generated or saved.</div>
            )}
            <p className="tiny">Guidance stages only. Advancing does not save, analyze, approve or publish a requirement.</p>
          </div>
        ) : (
          <div className="tiny" style={{color: "var(--muted-2)", marginTop: "2px"}}>Click any prompt — the assistant panel will load with that context ready.</div>
        )}
      </div>
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Suggested Next Actions</div><div className="card-sub">{suggestedSeed ? `${suggestedSeed.metric.value} ${suggestedSeed.metric.label}` : 'Loading live API metrics'}</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(111,146,255,.1)", color: "var(--blue)", border: "1px solid rgba(111,146,255,.2)", fontWeight: "600"}}>{suggestedSeed ? 'API-backed' : cardSeeds?.status === 'error' ? 'Unavailable' : cardSeeds?.status === 'ready' ? 'N/A' : 'Loading'}</span>
        </div>
        {suggestedItems.length === 0 ? (
          <div className="action-item">
            <div className="action-text">
              <div className="action-name">N/A · no action recommendations</div>
              <div className="action-meta">{suggestionPlaceholder}</div>
            </div>
          </div>
        ) : suggestedItems.map((item) => (
          <div className="action-item" key={item.title}>
            <div className="action-dot" style={{background: 'var(--muted-2)'}}></div>
            <div className="action-text"><div className="action-name">{item.title}</div><div className="action-meta">{item.description}</div></div>
            <div className="action-cta">{item.cta} →</div>
          </div>
        ))}
      </article>
    </section>
    {displayCardSet && displayCardSet.sections.map((section) => (
      <React.Fragment key={section.id}>
        {section.title && <div className="section-lbl"><span>{section.title}</span></div>}
        <section className="dashboard-grid">
          {section.cards.map((card) => (
            <article key={card.id} data-card-id={card.id} className={`card span-${card.span || 4}`}>
              <div className="card-head">
                <div>
                  <div className="card-title">{card.title}</div>
                  <div className="card-sub">{card.subtitle}</div>
                </div>
                <span className={`mini-icon ${card.iconColor || ''}`}>
                  {React.createElement(IconMap[card.icon] || Sparkles, { size: 13 })}
                </span>
              </div>
              {card.metric && (
                <div className="metric-row" style={{marginTop: "8px"}}>
                  <div className="metric-main" style={{fontSize: "1.3rem", ...(card.metric.color ? {color: card.metric.color} : {})}}>
                    {card.metric.value}
                  </div>
                  <div className="metric-fade">{card.metric.label}</div>
                </div>
              )}
              {card.description && (
                <div className="tiny" style={{marginTop: "3px", lineHeight: "1.6"}}>{card.description}</div>
              )}
              {card.statusLine && (
                <div className="status-line" style={{marginTop: "8px"}}>{card.statusLine}</div>
              )}
              {card.highlightBox && (
                <div className="push-box" style={{
                  marginTop: "10px",
                  background: `rgba(${card.highlightBox.color === 'amber' ? '211,163,79' : card.highlightBox.color === 'red' ? '229,108,115' : card.highlightBox.color === 'green' ? '108,180,140' : '108,140,200'},0.06)`,
                  borderColor: `rgba(${card.highlightBox.color === 'amber' ? '211,163,79' : card.highlightBox.color === 'red' ? '229,108,115' : card.highlightBox.color === 'green' ? '108,180,140' : '108,140,200'},0.14)`
                }}>
                  <span className={`accent-${card.highlightBox.color}`}>{card.highlightBox.text}</span>
                </div>
              )}
              {card.extraRows && card.extraRows.map((row, i) => (
                <div className="line-item" key={i} style={i === 0 ? {marginTop: "8px"} : {}}>
                  <span>{row.label}</span><span>{row.value}</span>
                </div>
              ))}
              {['Evidence Coverage','Unlinked Evidence','Review & Audit Coverage'].includes(card.title) && <button className="low-btn" data-api-live-action="true" onClick={()=>setEvidenceInventoryOpen(true)}><Eye size={13}/><span className="btn-label">Review project evidence</span></button>}
              {card.actions && card.actions.length > 0 && (
                <div className={card.actions.length === 1 ? '' : 'dual-row'} style={card.actions.length === 1 ? {marginTop: "auto"} : {}}>
                  {card.actions.map((action, i) => (
                    <button
                      key={i}
                      className={card.actions!.length === 1 ? 'wide-btn' : (i === 0 ? 'low-btn' : 'wide-btn')}
                      data-api-live-action={action.onClick === 'create-ri-requirement' || action.onClick === 'stakeholder-signoffs' ? 'true' : undefined}
                      style={card.actions!.length === 1 ? {marginTop: "auto"} : {}}
                      onClick={() => {
                        const key = action.onClick || `${card.id}--${action.label.toLowerCase().replace(/\s+/g, '-')}`;
                        handleCardAction(key);
                      }}
                    >
                      {React.createElement(IconMap[action.icon] || Sparkles, { size: 13 })}
                      <span className="btn-label">{action.label}</span>
                    </button>
                  ))}
                </div>
              )}
            </article>
          ))}
        </section>
      </React.Fragment>
    ))}

    {baStoryOpen && (
      <BAStoryModal initialTab={baStoryTab} onClose={() => setBaStoryOpen(false)} />
    )}
    {storyItemsOpen && <StoryInboxItemsModal onClose={() => setStoryItemsOpen(false)} onDraft={draft => {setStoryItemsOpen(false); setImportedDraft(draft); setNewRequirementOpen(true);}} />}
    {newRequirementOpen && <NewStoryModal initialDraft={importedDraft} onClose={() => {setNewRequirementOpen(false); setImportedDraft(undefined);}} />}
    {evidenceInventoryOpen && <ProjectEvidenceInventoryModal onClose={()=>setEvidenceInventoryOpen(false)} />}
    {baCompletenessOpen && (
      <BACompletenessModal initialTab={baCompletenessTab} onClose={() => setBaCompletenessOpen(false)} />
    )}
    {signoffsOpen && <StakeholderSignoffModal onClose={() => setSignoffsOpen(false)} />}
    {baConflictOpen && (
      <BAConflictModal onClose={() => setBaConflictOpen(false)} />
    )}
    {acGenOpen && (
      <ACGeneratorModal initialTab={acGenTab} onClose={() => setAcGenOpen(false)} />
    )}
    {enhancementOpen && (
      <EnhancementQueueModal onClose={() => setEnhancementOpen(false)} />
    )}
    {complianceTagsOpen && (
      <ComplianceTagsModal initialTab={complianceTagsTab} onClose={() => setComplianceTagsOpen(false)} />
    )}
    {bddOpen && (
      <BDDScenariosModal initialTab={bddTab} onClose={() => setBddOpen(false)} />
    )}
    {boardSyncOpen && (
      <BoardSyncModal initialTab={boardSyncTab} onClose={() => setBoardSyncOpen(false)} />
    )}
    {meetingIntelOpen && (
      <MeetingIntelligenceModal initialTab={meetingIntelTab} onClose={() => setMeetingIntelOpen(false)} />
    )}
    {freshnessOpen && (
      <FreshnessCoverageModal initialTab={freshnessTab} onClose={() => setFreshnessOpen(false)} />
    )}
    {channelMonitorOpen && (
      <ChannelMonitoringModal initialTab={channelMonitorTab} onClose={() => setChannelMonitorOpen(false)} />
    )}
    {depGraphOpen && (
      <DependencyGraphModal initialTab={depGraphTab} onClose={() => setDepGraphOpen(false)} />
    )}
    {domainPatternsOpen && (
      <DomainPatternsModal initialTab={domainPatternsTab} onClose={() => setDomainPatternsOpen(false)} />
    )}
  </div>
  );
};
