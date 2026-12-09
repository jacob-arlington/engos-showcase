import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ProjectIntegrationsSettingsView } from '../../src/views/ProjectIntegrationsSettingsView';
import { IntegrationConnectDialog } from '../../src/components/onboarding/IntegrationConnectDialog';
import { useAppStore } from '../../src/store';
import { completeGitHubAppPopup } from '../../src/api/integrationOAuthPopup';
import '../../src/components/onboarding/Onboarding.css';
import { ApiSeedSurface, useCardSeeds } from '../../src/components/ui/ApiSeedSurface';
import { InsightsView } from '../../src/views/InsightsView';
import { QualityView } from '../../src/views/QualityView';
import { DevelopmentView } from '../../src/views/DevelopmentView';
import { ReleaseView } from '../../src/views/ReleaseView';
import { CodeReviewQueueModal } from '../../src/components/modals/CodeReviewQueueModal';
import { GateOverrideLogModal } from '../../src/components/modals/GateOverrideLogModal';
import { OverrideSignalLogModal } from '../../src/components/modals/OverrideSignalLogModal';
import { AppShell } from '../../src/components/layout/AppShell';
import App from '../../src/App';
import { AdminView } from '../../src/views/AdminView';
import { WorkspaceSwitcher } from '../../src/components/layout/WorkspaceSwitcher';
import { WorkspaceJoinDialog } from '../../src/components/admin/WorkspaceJoinDialog';
import { BrowserSessionBoundary } from '../../src/components/auth/BrowserSessionBoundary';
import CustomSelect from '../../src/components/ui/CustomSelect';
import { Login } from '../../src/components/auth/Login';
import { apiRequest } from '../../src/api/client';
import { Onboarding } from '../../src/components/onboarding/Onboarding';
import { RIWorkflowPanel } from '../../src/components/ri/RIWorkflowPanel';
import { LiveDashboardView } from '../../src/views/LiveDashboardView';
import { DashboardView } from '../../src/views/DashboardView';
import { IntelligenceView } from '../../src/views/IntelligenceView';
import { MeetingIntelligenceModal } from '../../src/components/modals/MeetingIntelligenceModal';
import { FreshnessCoverageModal } from '../../src/components/modals/FreshnessCoverageModal';
import { BACompletenessModal } from '../../src/components/modals/BACompletenessModal';
import { BAConflictModal } from '../../src/components/modals/BAConflictModal';
import { EnhancementQueueModal } from '../../src/components/modals/EnhancementQueueModal';
import { BDDScenariosModal } from '../../src/components/modals/BDDScenariosModal';
import { DomainPatternsModal } from '../../src/components/modals/DomainPatternsModal';
import { BoardSyncModal } from '../../src/components/modals/BoardSyncModal';
import { ReleaseReviewModal } from '../../src/components/release/ReleaseReviewModal';
import { PolicyExceptionsModal } from '../../src/components/release/PolicyExceptionsModal';
import { ProductRoadmapModal } from '../../src/components/modals/ProductRoadmapModal';
import { PolicyViolationsModal } from '../../src/components/modals/PolicyViolationsModal';
import { HandoffSignalsModal } from '../../src/components/modals/HandoffSignalsModal';
import { ConfidenceScoringModal } from '../../src/components/modals/ConfidenceScoringModal';
import { GovernanceHandoffModal } from '../../src/components/ri/GovernanceHandoffModal';
import { ProjectCardSections } from '../../src/components/ui/ProjectCardSections';
import { NewStoryModal } from '../../src/components/modals/NewStoryModal';
import { ROLE_ALLOWED_VIEWS } from '../../src/data/views';
import { getProjectCards } from '../../src/data/projectCards';
import type { RoleId, ViewId } from '../../src/types';

// This entrypoint is built separately; it is never part of the deployed app.
if (new URLSearchParams(location.search).get('view') !== 'auth') useAppStore.setState({ currentProjectId: 'browser-fixture', currentProject: 'Browser fixture', baseView: 'dashboard' });
completeGitHubAppPopup();
function StartupFixture() {
  const state=useAppStore();
  return <>
    <output aria-label="Startup scope">{JSON.stringify({authenticated:state.isAuthenticated,workspace:state.currentWorkspaceId})}</output>
    <output aria-label="Startup draft">{JSON.stringify(state.onboardingData)}</output>
    <button onClick={()=>state.setOnboardingOpen(true)}>Open configuration</button>
    <button onClick={()=>{state.logout();state.setServerIdentity({subject:'startup-user',name:'Startup user',role:'Release Manager'});}}>Sign in again</button>
    <button onClick={()=>state.setServerIdentity({subject:'startup-other',name:'Other startup user',role:'Release Manager'})}>Switch startup account</button>
    <WorkspaceSwitcher/><Onboarding/>
  </>;
}
function ProjectCreationFixture() {
  const state=useAppStore();
  return <>
    <div style={{position:'fixed',top:0,right:0,zIndex:2147483647,pointerEvents:'none'}}>
      <output aria-label="Project creation scope">{JSON.stringify({workspace:state.currentWorkspaceId,project:state.currentProjectId,view:state.activeView})}</output>
      <output aria-label="Saved onboarding draft">{JSON.stringify(state.onboardingData)}</output>
      <button onClick={()=>state.selectApiWorkspace('other-workspace','Other workspace')}>Select workspace</button>
      <button onClick={()=>state.selectApiProject('creation-workspace','Creation workspace','other-project','Other project')}>Select project</button>
      <button onClick={()=>useAppStore.setState({userName:'second-creator'})}>Change account</button>
      <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change persona</button>
      <button onClick={()=>state.setEnvironment('Prod')}>Change environment</button>
      <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Sign out</button>
    </div>
    {new URLSearchParams(location.search).get('view')==='project-onboarding'?<Onboarding/>:<><WorkspaceSwitcher/><ApiSeedSurface><AdminView/></ApiSeedSurface></>}
  </>;
}
function SessionCardProbe() {
  const seeds=useCardSeeds();
  const [draft,setDraft]=useState('');
  return <article className="card" data-card-id="session-card"><h2 className="card-title">AC Coverage</h2>
    <output aria-label="Session card evidence">{seeds?.status==='ready'?seeds.cardsByTitle['AC Coverage']?.metric.value:'N/A'}</output>
    <output aria-label="Session card status">{seeds?.status??'loading'}</output>
    <button onClick={()=>seeds?.refresh()}>Refresh session card</button>
    <label>Nested card draft<input value={draft} onChange={event=>setDraft(event.target.value)}/></label>
  </article>;
}
function SessionProbe() {
  const state = useAppStore();
  const [draft, setDraft] = useState('');
  const [evidence, setEvidence] = useState('');
  const [integrationOpen, setIntegrationOpen] = useState(false);
  const [connectedIntegration, setConnectedIntegration] = useState('');
  const sessionProvider = new URLSearchParams(location.search).get('provider');
  if (!state.isAuthenticated) return <Login />;
  return <>
    <output aria-label="Signed-in identity">{JSON.stringify({subject:state.authSubject,name:state.userName,mode:state.authMode,role:state.userRole,project:state.currentProjectId,conversation:state.riSessionId})}</output>
    <label>Draft note<input value={draft} onChange={event=>setDraft(event.target.value)} /></label>
    <button onClick={()=>{state.selectApiProject('private-workspace','Private workspace','private-project','Private project');state.setRiSessionId('private-conversation');}}>Select private scope</button>
    <button onClick={()=>void apiRequest<{value:string}>('/session-evidence').then(result=>setEvidence(result.value)).catch(reason=>setEvidence(reason.message))}>Read session-scoped evidence</button>
    <button onClick={()=>void apiRequest<{value:string}>('/session-mutation',{method:'POST',body:'{}'}).then(result=>setEvidence(result.value)).catch(reason=>setEvidence(reason.message))}>Submit one session mutation</button>
    <CustomSelect portal ariaLabel="Private portal choice" defaultValue="one"><option value="one">Private test choice</option></CustomSelect>
    <p>{evidence}</p>
    {sessionProvider&&<>
      <button onClick={()=>{state.selectApiProject('workspace-fixture','Fixture workspace','browser-fixture','Browser fixture');setIntegrationOpen(true);}}>Open session integration</button>
      <output aria-label="Session connected integration">{connectedIntegration}</output>
      {integrationOpen&&<IntegrationConnectDialog projectId={state.currentProjectId!} providerId={sessionProvider}
        onClose={()=>setIntegrationOpen(false)} onConnected={connection=>setConnectedIntegration(connection.id)}/>}
    </>}
    {new URLSearchParams(location.search).has('cards')&&<>
      <button onClick={()=>useAppStore.setState({authSubject:'subject-b'})}>Change card subject</button>
      <button onClick={()=>useAppStore.setState({authMode:'development'})}>Change card transport</button>
      <ApiSeedSurface><SessionCardProbe/></ApiSeedSurface>
    </>}
  </>;
}
function InvitationFixture() {
  const state = useAppStore();
  return <>
    <div style={{ position: 'fixed', top: 0, right: 0, zIndex: 2147483647 }}>
      <output aria-label="Invitation scope">{JSON.stringify({ workspace: state.currentWorkspaceId, project: state.currentProjectId })}</output>
      <button onClick={() => state.selectApiWorkspace('other-workspace', 'Other workspace')}>Select workspace</button>
      <button onClick={() => useAppStore.setState({ userName: 'other-invitation-account' })}>Change account</button>
      <button onClick={() => state.setEnvironment('Prod')}>Change environment</button>
      <button onClick={() => useAppStore.setState({ isAuthenticated: false })}>Sign out</button>
    </div>
    <WorkspaceSwitcher />
    <ApiSeedSurface><AdminView /></ApiSeedSurface>
    {state.workspaceJoinOpen && <WorkspaceJoinDialog onClose={() => state.setWorkspaceJoinOpen(false)} />}
  </>;
}
function RouteFixture() {
  const state = useAppStore();
  return <>
    <div style={{ position: 'fixed', top: 0, right: 0, zIndex: 2147483647 }}>
      <output aria-label="Route API scope">{JSON.stringify({ project: state.currentProjectId, workspace: state.currentWorkspaceId, view: state.activeView, env: state.currentEnvironment })}</output>
      <a href="#/development/alpha">Alpha project link</a>
      <a href="#/quality/beta">Beta project link</a>
      <a href="#/development/alpha/settings?env=uat">Alpha settings link</a>
      <a href="#/quality/alpha/library">Alpha library link</a>
      <a href="#/development/unknown">Unknown project link</a>
      <a href="#/development/%E0%A4%A">Malformed project link</a>
      <a href="#/quality/alpha?env=constructor">Unknown environment link</a>
      <button onClick={() => useAppStore.setState({ userName: 'route-account-b' })}>Switch route account</button>
      <button onClick={() => state.selectApiProject('route-workspace','Route workspace','route-beta','Beta')}>Select route Beta</button>
      <button onClick={() => state.selectApiWorkspace('route-workspace','Route workspace')}>Select route workspace</button>
    </div>
    {new URLSearchParams(location.search).has('full-app') ? <App /> : <AppShell />}
  </>;
}
function ReviewFixture() {
  const [open, setOpen] = useState(false);
  const cardTitle = new URLSearchParams(location.search).has('personal') ? 'Review Requests' : 'Code Review Queue';
  return <ApiSeedSurface>
    <div style={{ position: 'fixed', top: 0, right: 0, zIndex: 2147483647 }}>
    <button onClick={() => useAppStore.setState({ currentProjectId: 'project-b', currentProject: 'Project B' })}>Select Project B</button>
    <button onClick={() => useAppStore.setState({ userRole: 'Developer' })}>Change persona</button>
    <button onClick={() => useAppStore.setState({ authSubject: 'other-review-subject', userName: 'other-review-user' })}>Change review account</button>
    <button onClick={() => useAppStore.setState({ currentProjectId: null, currentWorkspaceId: 'workspace-fixture', currentProject: null })}>Select workspace</button>
    </div>
    <article className="card" data-card-id="review-queue"><h2 className="card-title">{cardTitle}</h2>
      <button onClick={() => setOpen(true)}>Review Queue</button></article>
    {open && <CodeReviewQueueModal cardTitle={cardTitle} onClose={() => setOpen(false)} />}
  </ApiSeedSurface>;
}
function WaiverFixture() {
  const [open,setOpen]=useState(false),state=useAppStore(),entry=new URLSearchParams(location.search).get('entry');
  return <>
    <div style={{position:'fixed',top:0,right:0,zIndex:2147483647}}>
      <button onClick={()=>state.selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Change waiver project</button>
      <button onClick={()=>state.selectApiWorkspace('workspace-fixture','Fixture workspace')}>Change waiver workspace</button>
      <button onClick={()=>useAppStore.setState({userName:'other-waiver-user'})}>Change waiver account</button>
      <button onClick={()=>useAppStore.setState({authSubject:'other-waiver-subject'})}>Change waiver subject</button>
      <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change waiver persona</button>
      <button onClick={()=>state.setEnvironment('Prod')}>Change waiver environment</button>
      <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Change waiver authentication</button>
    </div>
    <ApiSeedSurface>{entry==='release'?<ReleaseView/>:entry==='native'?<DevelopmentView/>:entry==='generic'?<ProjectCardSections cardSet={{projectName:'Fixture project',sections:[{id:'waivers',cards:[{id:'waiver-card',title:'Gate Override Log',metric:{value:'N/A',label:'waivers'},actions:[{label:'Override history',icon:'Clock'}]}]}]}}/>:<>
      <button onClick={()=>setOpen(true)}>Open gate waivers</button>
      {open&&(entry==='signal'?<OverrideSignalLogModal onClose={()=>setOpen(false)}/>:<GateOverrideLogModal onClose={()=>setOpen(false)}/>)}</>}
    </ApiSeedSurface>
  </>;
}
function AuditFixture() {
  const [open, setOpen] = useState(false);
  return <>
    <button onClick={() => setOpen(true)}>Open audit evidence</button>
    <button onClick={() => useAppStore.setState({ currentProjectId: 'project-b', currentProject: 'Project B' })}>Select Project B</button>
    <button onClick={() => useAppStore.setState({ userRole: 'Developer' })}>Change persona</button>
    <button onClick={() => useAppStore.setState({ currentProjectId: null, currentWorkspaceId: 'workspace-fixture', currentProject: null })}>Select workspace</button>
    {open && <GateOverrideLogModal initialTab="audit" onClose={() => setOpen(false)} />}
  </>;
}
function DashboardHealthFixture() {
  const state=useAppStore();
  return <>
    <output aria-label="Dashboard scope">{JSON.stringify({view:state.activeView,project:state.currentProjectId})}</output>
    <button onClick={()=>useAppStore.getState().selectApiProject('workspace-b','Workspace B','project-b','Project B')}>Select health Project B</button>
    <button onClick={()=>useAppStore.getState().selectApiWorkspace('workspace-fixture','Fixture workspace')}>Select health workspace</button>
    <ApiSeedSurface><DashboardView/></ApiSeedSurface>
  </>;
}
function SecurityEntryFixture() {
  const [open,setOpen]=useState(false);
  const entry=new URLSearchParams(location.search).get('entry');
  return <ApiSeedSurface>{entry==='generic'?<ProjectCardSections cardSet={{projectName:'Browser fixture',sections:[{id:'security',cards:[{
    id:'policy-fixture',title:'Policy Violations',metric:{value:'N/A',label:'findings'},
    actions:[{label:'Auto-Fix',icon:'Shield'}],
  }]}]}}/>:entry==='dashboard'?<DashboardView/>:<>
    <button onClick={()=>setOpen(true)}>Open legacy policy report</button>
    {open&&<PolicyViolationsModal initialTab={entry==='cves'?'cves':'auto-fix'} onClose={()=>setOpen(false)}/>}
  </>}</ApiSeedSurface>;
}
function ConfidenceFixture() {
  const [open,setOpen]=useState(false);const entry=new URLSearchParams(location.search).get('entry');
  return <><button onClick={()=>useAppStore.setState({currentProjectId:'project-b',currentProject:'Project B'})}>Select confidence project B</button>
    <button onClick={()=>useAppStore.setState({currentProjectId:null,currentProject:null})}>Select confidence workspace</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change confidence persona</button>
    <button onClick={()=>useAppStore.setState({authSubject:'other-confidence-subject'})}>Change confidence subject</button>
    <button onClick={()=>useAppStore.setState({authMode:'oidc'})}>Change confidence authentication</button>
    <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change confidence environment</button>
    <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Confidence sign out</button>
    <ApiSeedSurface>{entry==='generic'?<ProjectCardSections cardSet={{projectName:'Fixture',sections:[{id:'confidence',cards:[{id:'confidence-fixture',title:'Confidence Scoring',metric:{value:'N/A',label:'score'},actions:[{label:'Recalculate',icon:'RefreshCw'}]}]}]}}/>:entry==='native'?<DevelopmentView/>:<><button onClick={()=>setOpen(true)}>Open confidence scoring</button>{open&&<ConfidenceScoringModal onClose={()=>setOpen(false)}/>}</>}</ApiSeedSurface></>;
}
function RiskAssessmentFixture() {
  const native = new URLSearchParams(location.search).get('entry') === 'native';
  const strategic = new URLSearchParams(location.search).get('domain') === 'strategic';
  return <><button onClick={()=>useAppStore.setState({currentProjectId:'project-b',currentProject:'Project B'})}>Select risk project B</button>
    <button onClick={()=>useAppStore.setState({currentProjectId:null,currentProject:null})}>Select risk workspace</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change risk persona</button>
    <button onClick={()=>useAppStore.setState({authSubject:'other-risk-subject'})}>Change risk subject</button>
    <button onClick={()=>useAppStore.setState({authMode:'oidc'})}>Change risk authentication</button>
    <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change risk environment</button>
    <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Risk sign out</button>
    <ApiSeedSurface>{native ? strategic ? <InsightsView/> : <IntelligenceView/> : <ProjectCardSections cardSet={{projectName:'Fixture',sections:[{id:'risk',cards:[{
      id:'risk-fixture',title:strategic?'Strategic Risk Assessment':'Risk Assessment',metric:{value:'N/A',label:'assessment'},actions:[{label:'Risk Register',icon:'FileText'}],
    }]}]}}/>}</ApiSeedSurface></>;
}
function QualityScoreFixture() {
  const native=new URLSearchParams(location.search).get('entry')==='native';
  return <><button onClick={()=>useAppStore.setState({currentProjectId:'project-b',currentProject:'Project B'})}>Select quality project B</button>
    <button onClick={()=>useAppStore.setState({currentProjectId:null,currentProject:null})}>Select quality workspace</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change quality persona</button>
    <button onClick={()=>useAppStore.setState({authSubject:'other-quality-subject'})}>Change quality subject</button>
    <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change quality environment</button>
    <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Quality sign out</button>
    <ApiSeedSurface>{native?<InsightsView/>:<ProjectCardSections cardSet={{projectName:'Fixture',sections:[{id:'quality-score',cards:[{
      id:'quality-score-fixture',title:'Quality Score',metric:{value:'N/A',label:'score'},actions:[{label:'Quality Dashboard',icon:'BarChart2'}],
    }]}]}}/>}</ApiSeedSurface></>;
}
function RiskReductionFixture() {
  const native=new URLSearchParams(location.search).get('entry')==='native';
  return <><button onClick={()=>useAppStore.setState({currentProjectId:'project-b',currentProject:'Project B'})}>Select reduction project B</button>
    <button onClick={()=>useAppStore.getState().selectApiWorkspace('workspace-fixture','Fixture workspace')}>Select reduction workspace</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change reduction persona</button>
    <button onClick={()=>useAppStore.setState({authSubject:'other-reduction-subject'})}>Change reduction subject</button>
    <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change reduction environment</button>
    <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Reduction sign out</button>
    <ApiSeedSurface>{native?<InsightsView/>:<ProjectCardSections cardSet={{projectName:'Fixture',sections:[{id:'reduction',cards:[{
      id:'reduction-fixture',title:'Risk Reduction',metric:{value:'N/A',label:'recorded lower risk reviews'},actions:[{label:'View',icon:'Shield'}],
    }]}]}}/>}</ApiSeedSurface></>;
}
function AIRecommendationsFixture() {
  const native=new URLSearchParams(location.search).get('entry')==='native';
  return <><div style={{position:'fixed',top:0,right:0,zIndex:2147483647}}><button onClick={()=>useAppStore.setState({currentProjectId:'project-b',currentProject:'Project B'})}>Select recommendations project B</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change recommendations persona</button></div>
    <ApiSeedSurface>{native?<InsightsView/>:<ProjectCardSections cardSet={{projectName:'Fixture',sections:[{id:'recommendations',cards:[{
      id:'recommendations-fixture',title:'AI Recommendations',metric:{value:'N/A',label:'current active suggestions'},actions:[{label:'View',icon:'List'}],
    }]}]}}/>}</ApiSeedSurface></>;
}
function HandoffFixture() {
  const [open,setOpen]=useState(false);
  const entry=new URLSearchParams(location.search).get('entry');
  return <><button onClick={()=>useAppStore.setState({currentProjectId:'project-b',currentProject:'Project B'})}>Select handoff project B</button>
    <button onClick={()=>useAppStore.setState({currentProjectId:null,currentWorkspaceId:'workspace-fixture',currentProject:null})}>Select handoff workspace</button>
    <button onClick={()=>useAppStore.setState({userName:'handoff-reviewer'})}>Become handoff reviewer</button>
    <button onClick={()=>useAppStore.setState({authSubject:'other-handoff-subject'})}>Change handoff subject</button>
    <button onClick={()=>useAppStore.setState({authMode:'oidc'})}>Change handoff authentication</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change handoff persona</button>
    <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change handoff environment</button>
    <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Handoff sign out</button>
    <ApiSeedSurface>{entry==='generic'?<ProjectCardSections cardSet={{projectName:'Fixture project',sections:[{id:'handoff',cards:[{
      id:'handoff-fixture',title:'Handoff Signals',metric:{value:'N/A',label:'requests'},actions:[{label:'Force Handoff',icon:'Send'}],
    }]}]}}/>:entry==='native'?<DevelopmentView/>:entry==='release'?<ReleaseView/>:<><button onClick={()=>setOpen(true)}>Open legacy handoff</button>
      {open&&(entry==='direct'?<HandoffSignalsModal onClose={()=>setOpen(false)}/>:<GovernanceHandoffModal initialTab={entry==='branches'?'branches':entry==='audit'?'gates':'signals'} onClose={()=>setOpen(false)}/>)}</>}
    </ApiSeedSurface></>;
}
function RIPromptFixture() {
  const state=useAppStore();
  return <>
    <output aria-label="Loaded prompt context">{JSON.stringify({view:state.activeView,context:state.chatOverride})}</output>
    <button onClick={()=>state.selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Select prompt Project B</button>
    <ApiSeedSurface>{new URLSearchParams(location.search).get('view')==='ri-prompt-dashboard'?<DashboardView/>:<IntelligenceView/>}</ApiSeedSurface>
  </>;
}
function MeetingFixture(){
  const [open,setOpen]=useState(false);
  return <><div style={{position:'fixed',top:0,right:0,zIndex:2147483647}}><button onClick={()=>setOpen(true)}>Open meeting records</button>
    <button onClick={()=>useAppStore.getState().selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Switch meeting project</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Switch meeting persona</button></div>
    {open&&<MeetingIntelligenceModal onClose={()=>setOpen(false)}/>}</>;
}
function TraceabilityFixture(){
  const [open,setOpen]=useState(false);const state=useAppStore();
  if(new URLSearchParams(location.search).has('roadmap'))return <>
    <div style={{position:'fixed',top:0,right:0,zIndex:2147483647}}>
      <button onClick={()=>setOpen(true)}>Open product roadmap</button>
      <button onClick={()=>state.selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Change roadmap project</button>
      <button onClick={()=>state.selectApiWorkspace('workspace-other','Other workspace')}>Change roadmap workspace</button>
      <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change roadmap persona</button>
      <button onClick={()=>useAppStore.setState({userName:'other-test-user'})}>Change roadmap account</button>
      <button onClick={()=>useAppStore.setState({authSubject:'other-subject'})}>Change roadmap subject</button>
      <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change roadmap environment</button>
      <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Change roadmap authentication</button>
    </div>{open&&<ProductRoadmapModal onClose={()=>setOpen(false)}/>}</>;
  if(new URLSearchParams(location.search).has('exceptions'))return <>
    <div style={{position:'fixed',top:0,right:0,zIndex:2147483647}}>
      <button onClick={()=>setOpen(true)}>Open policy exceptions</button>
      <button onClick={()=>state.selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Change exception project</button>
      <button onClick={()=>state.selectApiWorkspace('workspace-other','Other workspace')}>Change exception workspace</button>
      <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change exception persona</button>
      <button onClick={()=>useAppStore.setState({userName:'other-test-user'})}>Change exception account</button>
      <button onClick={()=>useAppStore.setState({authSubject:'other-subject'})}>Change exception subject</button>
      <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change exception environment</button>
      <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Change exception authentication</button>
    </div>{open&&<PolicyExceptionsModal onClose={()=>setOpen(false)}/>}</>;
  if(new URLSearchParams(location.search).has('retrospectives'))return <>
    <div style={{position:'fixed',top:0,right:0,zIndex:2147483647}}>
      <button onClick={()=>setOpen(true)}>Open post-release reviews</button>
      <button onClick={()=>state.selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Change review project</button>
      <button onClick={()=>state.selectApiWorkspace('workspace-other','Other workspace')}>Change review workspace</button>
      <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change review persona</button>
      <button onClick={()=>useAppStore.setState({userName:'other-test-user'})}>Change review account</button>
      <button onClick={()=>useAppStore.setState({authSubject:'other-subject'})}>Change review subject</button>
      <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change review environment</button>
      <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Change review authentication</button>
    </div>
    {open&&<ReleaseReviewModal onClose={()=>setOpen(false)}/>}</>;
  if(new URLSearchParams(location.search).has('shell'))return <AppShell/>;
  return <><div style={{position:'fixed',top:0,right:0,zIndex:2147483647}}>
    <button onClick={()=>setOpen(true)}>Open saved traceability</button>
    <button onClick={()=>state.selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Change trace project</button>
    <button onClick={()=>state.selectApiWorkspace('workspace-other','Other workspace')}>Change trace workspace</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Change trace persona</button>
    <button onClick={()=>useAppStore.setState({userName:'other-test-user'})}>Change trace account</button>
    <button onClick={()=>useAppStore.setState({authSubject:'other-subject'})}>Change trace subject</button>
    <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Change trace environment</button>
    <button onClick={()=>useAppStore.setState({isAuthenticated:false})}>Change trace authentication</button>
    <output aria-label="Traceability selected session">{state.riSessionId||'No selected session'}</output><output aria-label="Traceability active scope">{JSON.stringify({project:state.currentProjectId,workspace:state.currentWorkspaceId,view:state.activeView})}</output></div>
    {open&&(new URLSearchParams(location.search).has('boards')?<BoardSyncModal initialTab="connection" onClose={()=>setOpen(false)}/>:new URLSearchParams(location.search).has('patterns')?<DomainPatternsModal initialTab={new URLSearchParams(location.search).has('train')?'train':'patterns'} onClose={()=>setOpen(false)}/>:new URLSearchParams(location.search).has('bdd')?<BDDScenariosModal onClose={()=>setOpen(false)}/>:new URLSearchParams(location.search).has('refinement')?<EnhancementQueueModal onClose={()=>setOpen(false)}/>:new URLSearchParams(location.search).has('conflicts')?<BAConflictModal onClose={()=>setOpen(false)}/>:new URLSearchParams(location.search).has('readiness')?<BACompletenessModal onClose={()=>setOpen(false)}/>:<FreshnessCoverageModal onClose={()=>setOpen(false)}/>)}</>;
}
function HistoryScopeProbe(){
  const state=useAppStore();
  return <output aria-label="RI history selected scope">{JSON.stringify({session:state.riSessionId,project:state.currentProjectId,workspace:state.currentWorkspaceId,view:state.activeView})}</output>;
}
function CatalogAuditFixture(){
  const state=useAppStore();
  const [ready,setReady]=useState(false);
  React.useEffect(()=>{void getProjectCards(new URLSearchParams(location.search).get('project-name')||'All Projects',state.userRole).then(()=>setReady(true));},[]);
  return <>{new URLSearchParams(location.search).has('refresh-controls')&&<div>
    <button onClick={()=>useAppStore.getState().selectApiProject('catalog-workspace','Catalog workspace','refresh-b','Project B')}>Refresh fixture project B</button>
    <button onClick={()=>useAppStore.getState().selectApiWorkspace('catalog-workspace','Catalog workspace')}>Refresh fixture workspace</button>
    <button onClick={()=>useAppStore.setState({userName:'Other test user'})}>Refresh fixture account</button>
    <button onClick={()=>useAppStore.setState({userRole:'Developer'})}>Refresh fixture persona</button>
    <button onClick={()=>useAppStore.setState({authSubject:'refresh-subject-b'})}>Refresh fixture subject</button>
    <button onClick={()=>useAppStore.setState({currentEnvironment:'Prod'})}>Refresh fixture environment</button>
  </div>}<output aria-label="Rendered catalog scope">{JSON.stringify({role:state.userRole,view:state.activeView,project:state.currentProject,projectId:state.currentProjectId,workspaceId:state.currentWorkspaceId,ready})}</output>{ready&&<AppShell/>}</>;
}
function RIStoryFixture() {
  const [open,setOpen]=useState(true);
  return <><button onClick={()=>useAppStore.getState().selectApiProject('workspace-fixture','RI workspace','project-b','Project B')}>Select RI Project B</button><ApiSeedSurface>{open&&<NewStoryModal onClose={()=>setOpen(false)}/>}<article className="card"><div className="card-title">Requirements Inventory</div></article></ApiSeedSurface></>;
}
function Fixture() {
  if(new URLSearchParams(location.search).get('view')==='report-dashboard')return <><button onClick={()=>useAppStore.getState().selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Change report project</button><ApiSeedSurface><DashboardView/></ApiSeedSurface></>;
  if(new URLSearchParams(location.search).get('view')==='card-details')return <><button onClick={()=>useAppStore.getState().selectApiProject('workspace-fixture','Fixture workspace','project-b','Project B')}>Change card detail project</button><ApiSeedSurface><ProjectCardSections cardSet={{projectName:'Fixture',sections:[{id:'details',cards:[{id:'detail-card',title:'Story Inbox',subtitle:'Across all 6 sample projects',metric:{value:'6',label:'sample'},extraRows:[{label:'Sample Project',value:'4'}],highlightBox:{text:'Sample is healthy',color:'green'}}]}]}}/></ApiSeedSurface></>;
  if(new URLSearchParams(location.search).get('view')==='ri-new-story')return <RIStoryFixture/>;
  if(new URLSearchParams(location.search).get('view')==='session-learning')return <ApiSeedSurface><ProjectCardSections cardSet={{projectName:'Browser fixture',sections:[{id:'learning',cards:[{id:'learning',title:'Session Learning',metric:{value:'N/A',label:'unavailable'},actions:[{label:'View History',icon:'Clock',onClick:'session-learning-history'},{label:'Retrain',icon:'Brain',onClick:'session-learning-retrain'}]}]}]}}/></ApiSeedSurface>;
  if(new URLSearchParams(location.search).get('view')==='catalog-audit')return <CatalogAuditFixture/>;
  if(new URLSearchParams(location.search).get('view')==='waivers')return <WaiverFixture/>;
  if(new URLSearchParams(location.search).get('view')==='traceability-review')return <TraceabilityFixture/>;
  if(new URLSearchParams(location.search).get('view')==='meeting-transcripts')return <MeetingFixture/>;
  if(['ri-prompts','ri-prompt-dashboard'].includes(new URLSearchParams(location.search).get('view')||''))return <RIPromptFixture/>;
  if(new URLSearchParams(location.search).get('view')==='dashboard-health')return <DashboardHealthFixture/>;
  if(new URLSearchParams(location.search).get('view')==='security-entry')return <SecurityEntryFixture/>;
  if(new URLSearchParams(location.search).get('view')==='handoff')return <HandoffFixture/>;
  if(new URLSearchParams(location.search).get('view')==='confidence')return <ConfidenceFixture/>;
  if(new URLSearchParams(location.search).get('view')==='risk-assessment')return <RiskAssessmentFixture/>;
  if(new URLSearchParams(location.search).get('view')==='quality-score')return <QualityScoreFixture/>;
  if(new URLSearchParams(location.search).get('view')==='risk-reduction')return <RiskReductionFixture/>;
  if(new URLSearchParams(location.search).get('view')==='ai-recommendations')return <AIRecommendationsFixture/>;
  if(['ri-workflow','ri-dashboard'].includes(new URLSearchParams(location.search).get('view')||''))return <>
    <button onClick={()=>useAppStore.getState().selectApiProject('workspace-fixture','RI workspace','project-b','Project B')}>Select RI Project B</button>
    <ApiSeedSurface>{new URLSearchParams(location.search).get('view')==='ri-dashboard'?<LiveDashboardView/>:<RIWorkflowPanel/>}<article className="card"><div className="card-title">Requirements Inventory</div></article></ApiSeedSurface>
  </>;
  if(new URLSearchParams(location.search).get('view')==='startup')return <StartupFixture/>;
  if(['project-creation','project-onboarding'].includes(new URLSearchParams(location.search).get('view')||''))return <ProjectCreationFixture/>;
  if (new URLSearchParams(location.search).get('view') === 'auth') return <BrowserSessionBoundary><SessionProbe /></BrowserSessionBoundary>;
  if (new URLSearchParams(location.search).get('view') === 'invitations') return <InvitationFixture />;
  if (new URLSearchParams(location.search).get('view') === 'routes') return <RouteFixture />;
  if (new URLSearchParams(location.search).get('view') === 'audit') return <AuditFixture />;
  if (new URLSearchParams(location.search).get('view') === 'reviews') return <ReviewFixture />;
  if (['insights', 'quality', 'development', 'release'].includes(new URLSearchParams(location.search).get('view') ?? '')) return <>
    <div style={{ position: 'fixed', top: 0, right: 0, zIndex: 2147483647 }}>
    <button onClick={() => useAppStore.setState({ userName: 'second-fixture-account' })}>Change account</button>
    <button onClick={() => useAppStore.setState({ authSubject: 'second-security-subject' })}>Change security subject</button>
    <button onClick={() => useAppStore.setState({ authMode: useAppStore.getState().authMode === 'oidc' ? 'development' : 'oidc' })}>Change security auth mode</button>
    {new URLSearchParams(location.search).has('ri-history')&&<HistoryScopeProbe/>}
    {new URLSearchParams(location.search).has('reports')&&<>
      <button onClick={()=>useAppStore.setState({authSubject:'different-report-subject'})}>Change report subject</button>
      <button onClick={()=>useAppStore.setState({isAuthenticated:!useAppStore.getState().isAuthenticated})}>Change report authentication</button>
    </>}
    <button onClick={() => useAppStore.setState({ currentEnvironment: 'Prod' })}>Change environment</button>
    <button onClick={() => useAppStore.setState({ isAuthenticated: false, userName: '' })}>Sign out</button>
    <button onClick={() => useAppStore.setState({ currentProjectId: 'project-b', currentProject: 'Project B' })}>Select Project B</button>
    <button onClick={() => useAppStore.setState({ userRole: 'Developer' })}>Change persona</button>
    <button onClick={() => useAppStore.setState({ currentProjectId: null, currentWorkspaceId: 'workspace-fixture', currentProject: null })}>Select workspace</button>
    </div>
    <ApiSeedSurface>{new URLSearchParams(location.search).get('view') === 'release' ? <ReleaseView /> : new URLSearchParams(location.search).get('view') === 'quality' ? <QualityView /> : new URLSearchParams(location.search).get('view') === 'development' ? <DevelopmentView /> : <InsightsView />}</ApiSeedSurface>
  </>;
  const provider = new URLSearchParams(location.search).get('provider');
  const [open, setOpen] = useState(true);
  return provider ? <><h1>Shared onboarding dialog fixture</h1>{open && <IntegrationConnectDialog
    projectId="browser-fixture" providerId={provider} onClose={() => setOpen(false)} onConnected={() => undefined}
  />}</> : <ProjectIntegrationsSettingsView />;
}
if(['ri-prompts','ri-prompt-dashboard'].includes(new URLSearchParams(location.search).get('view')||'')) {
  const dashboard=new URLSearchParams(location.search).get('view')==='ri-prompt-dashboard';
  useAppStore.setState({isAuthenticated:true,userName:'prompt-fixture',userRole:dashboard?'Developer':'Admin',currentRole:dashboard?'Developer':'Admin',
    activeView:dashboard?'dashboard':'intelligence',baseView:dashboard?'dashboard':'intelligence',
    currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace',currentProjectId:'browser-fixture',currentProject:'Browser fixture'});
}
if(new URLSearchParams(location.search).get('view')==='dashboard-health') {
  const role = (new URLSearchParams(location.search).get('role') || 'Admin') as RoleId;
  useAppStore.setState({isAuthenticated:true,userName:'health-fixture',userRole:role,currentRole:role,activeView:'dashboard',baseView:'dashboard',
    currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace',currentProjectId:'browser-fixture',currentProject:'Browser fixture'});
}
if(new URLSearchParams(location.search).get('view')==='security-entry')useAppStore.setState({isAuthenticated:true,userName:'security-entry',userRole:'Developer',activeView:'dashboard',baseView:'dashboard',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'security-fixture-workspace',currentWorkspace:'Fixture workspace'});
if(new URLSearchParams(location.search).get('view')==='handoff')useAppStore.setState({isAuthenticated:true,userName:'handoff-requester',userRole:'Admin',activeView:'development',baseView:'development',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace'});
if(new URLSearchParams(location.search).get('view')==='handoff'&&new URLSearchParams(location.search).get('entry')==='release')useAppStore.setState({userRole:'Release Manager',activeView:'release',baseView:'release'});
if(new URLSearchParams(location.search).get('view')==='confidence')useAppStore.setState({isAuthenticated:true,userName:'confidence-fixture',userRole:'Admin',activeView:'development',baseView:'development',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace'});
if(new URLSearchParams(location.search).get('view')==='risk-assessment')useAppStore.setState({isAuthenticated:true,userName:'risk-fixture',userRole:'BA / PO',activeView:'intelligence',baseView:'intelligence',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace'});
if(new URLSearchParams(location.search).get('view')==='quality-score')useAppStore.setState({isAuthenticated:true,userName:'quality-fixture',userRole:'Eng Manager',activeView:'insights',baseView:'insights',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace'});
if(new URLSearchParams(location.search).get('view')==='risk-reduction')useAppStore.setState({isAuthenticated:true,userName:'reduction-fixture',userRole:'Eng Manager',activeView:'insights',baseView:'insights',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace'});
if(new URLSearchParams(location.search).get('view')==='ai-recommendations')useAppStore.setState({isAuthenticated:true,userName:'recommendation-fixture',userRole:'Eng Manager',activeView:'insights',baseView:'insights',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace'});
if(new URLSearchParams(location.search).get('view')==='waivers')useAppStore.setState({isAuthenticated:true,userName:'waiver-fixture',userRole:'Admin',activeView:'development',baseView:'development',currentProjectId:'browser-fixture',currentProject:'Browser fixture',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace'});
if(['ri-workflow','ri-dashboard','ri-new-story'].includes(new URLSearchParams(location.search).get('view')||'')) {
  useAppStore.setState({isAuthenticated:true,userName:'ri-fixture',userRole:'Admin',currentRole:'Admin',currentWorkspaceId:'workspace-fixture',currentWorkspace:'RI workspace',
    currentProjectId:new URLSearchParams(location.search).has('no-scope')?null:'browser-fixture',currentProject:'RI fixture'});
}
if(new URLSearchParams(location.search).get('view')==='startup') {
  useAppStore.setState({isAuthenticated:true,userName:'Startup user',userRole:'Release Manager',
    currentProjectId:null,currentProject:'',currentWorkspaceId:null,currentWorkspace:''});
  useAppStore.getState().setOnboardingData({projectDesc:'Saved startup draft'});
}
if(['project-creation','project-onboarding'].includes(new URLSearchParams(location.search).get('view')||'')) {
  const onboarding=new URLSearchParams(location.search).get('view')==='project-onboarding';
  useAppStore.setState({activeView:'admin',baseView:'admin',userRole:'Admin',userName:'project-creator',isAuthenticated:true,
    currentWorkspaceId:'creation-workspace',currentWorkspace:'Creation workspace',currentProjectId:'existing-project',currentProject:'Existing project',
    onboardingDone:!onboarding,onboardingOpen:onboarding});
  useAppStore.getState().resetOnboardingData({workspaceName:'Creation workspace',backendWorkspaceId:'creation-workspace',
    backendProjectId:'existing-project',projectName:'Existing project',projectDesc:'Preserved onboarding draft',stack:['Original'],vault_github:true});
}
if (new URLSearchParams(location.search).get('view') === 'insights') useAppStore.setState({ activeView: 'insights', userRole: 'Admin' });
if (new URLSearchParams(location.search).get('view') === 'quality') useAppStore.setState({ activeView: 'quality', userRole: (new URLSearchParams(location.search).get('role') || 'Admin') as RoleId, isAuthenticated: true, userName: 'coverage-fixture' });
if (new URLSearchParams(location.search).get('view') === 'development') useAppStore.setState({ activeView: 'development', userRole: 'Admin', isAuthenticated: true, userName: 'security-fixture' });
if (new URLSearchParams(location.search).get('view') === 'release') useAppStore.setState({ activeView: 'release', userRole: 'Admin', isAuthenticated: true, userName: 'deployment-fixture', currentProject: new URLSearchParams(location.search).has('success') ? 'FlowLine' : 'Browser fixture' });
if (new URLSearchParams(location.search).get('collaboration') === 'teams') useAppStore.setState({ currentProject: 'WorkNest' });
if (new URLSearchParams(location.search).get('view') === 'reviews') useAppStore.setState({ activeView: 'development', userRole: 'Admin' });
if (new URLSearchParams(location.search).get('view') === 'invitations') useAppStore.setState({ activeView: 'admin', baseView: 'admin', userRole: 'Admin', isAuthenticated: true, userName: 'invitation-admin', currentWorkspaceId: 'invitation-workspace', currentWorkspace: 'Invitation workspace', currentProjectId: 'invitation-project', currentProject: 'Invitation project', onboardingDone: true, onboardingOpen: false, workspaceJoinOpen: false });
if (new URLSearchParams(location.search).get('view') === 'routes') useAppStore.setState({
  activeView:'quality', baseView:'quality', userRole:new URLSearchParams(location.search).has('full-app') ? 'Developer' : 'Admin', userName:'route-account-a', isAuthenticated:true,
  currentWorkspaceId: new URLSearchParams(location.search).has('no-scope') ? null : 'route-workspace',
  currentWorkspace: new URLSearchParams(location.search).has('no-scope') ? '' : 'Route workspace',
  currentProjectId:null, currentProject:'All Projects', onboardingDone:true,
});
if(new URLSearchParams(location.search).get('view')==='meeting-transcripts')useAppStore.setState({isAuthenticated:true,userName:'meeting-fixture',userRole:'Admin',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace',currentProjectId:'browser-fixture',currentProject:'Browser fixture'});
if(new URLSearchParams(location.search).get('view')==='report-dashboard')useAppStore.setState({isAuthenticated:true,userName:'report-fixture',userRole:'Stakeholder',activeView:'dashboard',baseView:'dashboard',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace',currentProjectId:'browser-fixture',currentProject:'Browser fixture'});
if(new URLSearchParams(location.search).get('view')==='card-details')useAppStore.setState({isAuthenticated:true,userName:'card-fixture',userRole:'Admin',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace',currentProjectId:'browser-fixture',currentProject:'Browser fixture'});
if(new URLSearchParams(location.search).get('view')==='traceability-review')useAppStore.setState({isAuthenticated:true,userName:'trace-fixture',userRole:new URLSearchParams(location.search).has('ba')?'BA / PO':'Admin',activeView:'intelligence',baseView:'intelligence',currentWorkspaceId:'workspace-fixture',currentWorkspace:'Fixture workspace',currentProjectId:new URLSearchParams(location.search).has('workspace')?null:'browser-fixture',currentProject:new URLSearchParams(location.search).has('workspace')?'All Projects':'Browser fixture'});
if(new URLSearchParams(location.search).get('view')==='catalog-audit'){
  const query=new URLSearchParams(location.search),role=query.get('role') as RoleId,view=query.get('section') as ViewId;
  if(!ROLE_ALLOWED_VIEWS[role]?.includes(view))throw new Error('Invalid catalog audit role/view');
  const all=query.get('project-name')==='All Projects';
  useAppStore.setState({userRole:role,currentRole:role,userName:'catalog-audit',isAuthenticated:true,authSubject:null,authMode:'development',
    activeView:view,baseView:view,currentProjectId:null,currentProject:all?'All Projects':'',currentWorkspaceId:all?'catalog-workspace':null,currentWorkspace:all?'Catalog workspace':'',
    onboardingDone:true,onboardingOpen:false,workspaceJoinOpen:false,riSessionId:null});
}
createRoot(document.getElementById('root')!).render(<Fixture />);
