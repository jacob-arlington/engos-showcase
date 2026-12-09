import React, { useState, useRef } from 'react';
import CustomSelect from '../components/ui/CustomSelect';
import { ServerModelRoute } from '../components/ui/ServerModelRoute';
import {
  Building2, KeyRound, Layers, ShieldCheck, PlugZap,
  MessageSquare, Code2, Server, Users, Brain,
  ChevronDown, Check, Plus, Trash2, X, Home
} from 'lucide-react';
import { useAppStore } from '../store';
import { WORKSPACES } from '../data/views';
import type { OnboardingData, ViewId } from '../types';
import './ProjectSettingsView.css';

// ── Step 0 — Project Identity ─────────────────────────────────────────────────
const SECTORS  = ['Fintech','Healthcare','Retail','SaaS','Public','Other'];
const CADENCES: Array<[string,string]> = [['1w','1 week'],['2w','2 weeks (recommended)'],['3w','3 weeks'],['4w','4 weeks'],['custom','Custom']];

// ── Step 1 — Credentials Vault ────────────────────────────────────────────────
const VAULT_ITEMS = [
  { key:'jira',   label:'Jira / ADO',    icon:'Ji', bg:'rgba(255,200,80,0.15)',  color:'#f0a800' },
  { key:'github', label:'GitHub',        icon:'GH', bg:'rgba(130,145,190,0.15)', color:'#8291be' },
  { key:'slack',  label:'Slack / Teams', icon:'Sl', bg:'rgba(74,196,130,0.15)',  color:'#4ac482' },
  { key:'email',  label:'Email',         icon:'Em', bg:'rgba(111,146,255,0.15)', color:'#6f92ff' },
  { key:'db',     label:'Database',      icon:'DB', bg:'rgba(146,121,255,0.15)', color:'#9279ff' },
  { key:'figma',  label:'Figma',         icon:'Fi', bg:'rgba(229,108,115,0.15)', color:'#e56c73' },
];

const PRIVACY_OPTS = [
  { v:'learn',    n:'Allow AI learning',   d:'AI improves from this project\'s patterns — faster, more relevant output over time' },
  { v:'isolated', n:'Project isolation',   d:'AI uses this project\'s data only within this workspace — no cross-project learning' },
  { v:'strict',   n:'Strict privacy mode', d:'AI never retains any data from this project — fully stateless, maximum data security' },
];

// ── Step 2 — Evidence Upload ──────────────────────────────────────────────────
const TECH_STACK_ALL = ['Node.js','React','Vue','Angular','Next.js','Python','Django','FastAPI','Java','Spring','.NET','Go','PostgreSQL','MySQL','MongoDB','Redis','Docker','Kubernetes','AWS','Azure','GCP'];

// ── Step 3 — Compliance & Regulatory ─────────────────────────────────────────
const COMPLIANCE_FW = ['GDPR','SOX','PCI-DSS','HIPAA','SOC 2','ISO 27001','FCA','None'];
const DATA_TYPES    = ['Personal data','Financial data','Health records','Payment data','No sensitive data'];
const JURISDICTIONS: Array<[string,string]> = [['global','Global'],['eu','EU only'],['us','US only'],['uk','UK only']];

// ── Step 4 — Connect Jira / ADO ───────────────────────────────────────────────
const JIRA_PROJECTS = ['FlowLine','InsightEdge Engine','SQ Talent Portal','worknest'];
const JIRA_BOARDS   = ['Scrum Board','Kanban Board','Backlog','Release Board'];
const JIRA_SPRINTS  = ['Sprint 24 (current)','Sprint 25 (next)','Sprint 23 (review)','All open sprints','Backlog only'];
const JIRA_SYNC: Array<[string,string]> = [['bidirectional','Bidirectional (recommended)'],['readonly','Read-only'],['pushonly','Push from EngOS only']];
const ADO_PROJECTS  = ['MyOrg / FlowLine','MyOrg / InsightEdge','MyOrg / Platform','MyOrg / Infra'];
const ADO_TYPES     = ['User Story','Task','Bug','Feature','Epic','Test Case'];

// ── Step 5 — Communication Channels ──────────────────────────────────────────
const COMM_CHANNELS = [
  { key:'slack', icon:'Sl', bg:'rgba(74,196,130,0.15)',  color:'#4ac482', name:'Slack',           desc:'Scans channels for feature requests and decisions',
    channels:['#general','#product','#engineering','#requirements','#qa','#releases'] },
  { key:'teams', icon:'Ms', bg:'rgba(111,146,255,0.15)', color:'#6f92ff', name:'Microsoft Teams', desc:'Monitors channels and extracts requirement signals',
    channels:['General','Product','Engineering','Sprint Planning','QA','Releases'] },
  { key:'gmail', icon:'Gm', bg:'rgba(229,108,115,0.15)', color:'#e56c73', name:'Gmail / Outlook', desc:'Read-only scan for requirement-related emails',
    channels:['Inbox','Starred','Requirements','Client Comms','Project Updates'] },
  { key:'zoom',  icon:'Zm', bg:'rgba(81,208,139,0.15)',  color:'#51d08b', name:'Zoom / Meet',     desc:'Extracts requirements from meeting recordings',
    channels:['Sprint Planning','Backlog Refinement','Stakeholder Reviews','Daily Standups'] },
];

// ── Step 6 — Codebase & Integrations ─────────────────────────────────────────
const GH_BRANCHES = ['main','master','develop','staging','release','feature/*'];
const FIGMA_PROJ  = ['Main Product','Design System','Mobile App','Admin Panel','Marketing'];

// ── Step 7 — Deployment & Infrastructure ─────────────────────────────────────
const CLOUD_PROVIDERS = [
  { key:'aws',   icon:'AWS', bg:'rgba(255,153,0,0.15)',  color:'#ff9900', name:'Amazon Web Services',
    projects:['FlowLine-api','InsightEdge-service','SQ-talent-portal','worknest-api','Auth-service','Payment-gateway','Notification-service','Analytics-pipeline'] },
  { key:'gcp',   icon:'GCP', bg:'rgba(66,133,244,0.15)', color:'#4285f4', name:'Google Cloud',
    projects:['ml-inference','data-warehouse','cdn-assets','logging-sink','bigquery-analytics','cloud-functions','pubsub-events','storage-bucket'] },
  { key:'azure', icon:'AZ',  bg:'rgba(0,120,212,0.15)',  color:'#0078d4', name:'Microsoft Azure',
    projects:['auth-service','api-gateway','event-hub','cosmos-db','aks-cluster','devops-pipeline','monitor-workspace','key-vault'] },
];

const ENV_OPTIONS: Array<[string,string,string,string,string]> = [
  ['dev','Dev','rgba(81,208,139,0.12)','#51d08b','rgba(81,208,139,0.25)'],
  ['prod','Prod','rgba(229,108,115,0.12)','#e56c73','rgba(229,108,115,0.25)'],
  ['both','Dev & Prod','rgba(111,146,255,0.12)','#6f92ff','rgba(111,146,255,0.25)'],
];

// ── Step 8 — Team & Stakeholders ─────────────────────────────────────────────
const ROLES_LIST: Array<[string,string]> = [
  ['ba','BA / PO'],['dev','Developer'],['qa','QA Engineer'],['qa-lead','QA Lead'],['sdet','SDET'],
  ['release','Release Manager'],['devsecops','DevSecOps'],['em','Eng Manager'],['stakeholder','Stakeholder'],
];
const UAT_OPT  = ['Product Owner','QA Lead','Business Sponsor','All Stakeholders','Manual only'];
const GATE_OPT = ['Lead Developer','Engineering Manager','Product Owner'];

// ── Step 9 — AI Preferences ───────────────────────────────────────────────────
const AI_STYLES: Array<[string,string,string]> = [
  ['bdd','BDD-first','Given/When/Then behaviour focus'],
  ['user','User story','As a [role] I want [goal]'],
  ['formal','Formal requirement','SHALL/MUST structured statements'],
  ['agile','Agile notes','Concise conversational format'],
];
const AI_STRICT: Array<[string,string]> = [
  ['conservative','Conservative — fewer, certain'],
  ['balanced','Balanced (recommended)'],
  ['aggressive','Aggressive — more, review needed'],
];
const TEST_FW = ['Jest','Pytest','Playwright','Cypress','Mocha','JUnit','Selenium','Vitest','K6','Postman','None'];
const NOTIF_ROUTING = [
  ['P1 critical alerts','PagerDuty / SMS'],
  ['Security gate fails','Slack + Email'],
  ['UAT reminders','Email only'],
  ['Sprint reports','Email + Slack'],
  ['Drift detection','Slack only'],
];

// ── Primitive components ──────────────────────────────────────────────────────
const Field: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div className="ps-field">
    <div className="ps-field-label">{label}</div>
    {children}
  </div>
);

const Sel: React.FC<React.SelectHTMLAttributes<HTMLSelectElement> & { wrap?: boolean }> = (props) =>
  <CustomSelect {...(props as React.ComponentProps<typeof CustomSelect>)} />;

const Chips: React.FC<{ options: string[]; value: string[]; onChange: (v: string[]) => void }> = ({ options, value, onChange }) => (
  <div className="ps-chips">
    {options.map(o => (
      <button key={o} type="button"
        className={`ps-chip${value.includes(o) ? ' on' : ''}`}
        onClick={() => onChange(value.includes(o) ? value.filter(x => x !== o) : [...value, o])}>
        {value.includes(o) && <Check size={10} />}{o}
      </button>
    ))}
  </div>
);

const ChipSingle: React.FC<{ options: string[] | Array<[string,string]>; value: string; onChange: (v: string) => void; isTuple?: boolean }> =
  ({ options, value, onChange, isTuple }) => (
    <div className="ps-chips">
      {(options as Array<string | [string,string]>).map(opt => {
        const [v, l] = isTuple ? (opt as [string,string]) : [opt as string, opt as string];
        return (
          <button key={v} type="button" className={`ps-chip${value === v ? ' on' : ''}`} onClick={() => onChange(v)}>
            {value === v && <Check size={10} />}{l}
          </button>
        );
      })}
    </div>
  );

const Toggle: React.FC<{ checked: boolean; onChange: (v: boolean) => void }> = ({ checked, onChange }) => (
  <label className="ps-toggle">
    <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} />
    <span className="ps-toggle-track" />
  </label>
);

const Section: React.FC<{
  id: string; icon: React.ReactNode; title: string; sub: string;
  open: string | null; onToggle: () => void; children: React.ReactNode;
}> = ({ id, icon, title, sub, open, onToggle, children }) => (
  <div className={`ps-section${open === id ? ' open' : ''}`}>
    <button className="ps-section-head" type="button" onClick={onToggle}>
      <span className="ps-section-icon">{icon}</span>
      <div className="ps-section-text">
        <div className="ps-section-title">{title}</div>
        <div className="ps-section-sub">{sub}</div>
      </div>
      <ChevronDown size={15} className="ps-chevron" />
    </button>
    {open === id && <div className="ps-section-body">{children}</div>}
  </div>
);

// ── AI Models sub-component ───────────────────────────────────────────────────
const AiModels: React.FC = () => (
  <div role="note" style={{ border:'1px solid rgba(111,135,204,0.16)', borderRadius:12, padding:'12px', background:'rgba(10,18,40,0.7)' }}>
    <div style={{ fontSize:'.75rem', fontWeight:700, color:'#c8d4f0' }}><ServerModelRoute /></div>
    <div style={{ fontSize:'.6875rem', color:'var(--muted)', marginTop:5, lineHeight:1.5 }}>
      Server-managed model route. Provider credentials and model selection are configured by the deployment, not stored in project settings.
    </div>
  </div>
);

// ── Cloud API credential fields ───────────────────────────────────────────────
const CloudApiFields: React.FC<{
  providerKey: string; method: string;
  apiKeys: Record<string,string>; onKey: (field: string, val: string) => void;
  connected: boolean; connecting: boolean; onConnect: () => void;
}> = ({ providerKey, method, apiKeys, onKey, connected, connecting, onConnect }) => {
  const fields =
    providerKey === 'aws' ? (method === 'iam'
      ? [{ id:'roleArn', label:'Role ARN', ph:'arn:aws:iam::123456789012:role/MyRole', tp:'text' },
         { id:'extId',   label:'External ID', ph:'Optional external ID for assume role', tp:'text' }]
      : [{ id:'keyId',  label:'Access Key ID', ph:'AKIAIOSFODNN7EXAMPLE', tp:'text' },
         { id:'secret', label:'Secret Access Key', ph:'wJalrXUtnFEMI/K7MDENG...', tp:'password' },
         { id:'region', label:'Region', ph:'us-east-1', tp:'text' }])
    : providerKey === 'gcp' ? (method === 'iam'
      ? [{ id:'wif',   label:'Workload Identity', ph:'projects/123/locations/global/workloadIdentityPools/...', tp:'text' },
         { id:'iamSa', label:'Service Account', ph:'sa@project.iam.gserviceaccount.com', tp:'text' }]
      : [{ id:'projectId', label:'Project ID', ph:'my-project-123', tp:'text' },
         { id:'saEmail',   label:'Service Account', ph:'sa@project.iam.gserviceaccount.com', tp:'text' },
         { id:'apiKey',    label:'API Key / JSON', ph:'Paste service account key...', tp:'password' }])
    : (method === 'iam'
      ? [{ id:'managedId', label:'Managed Identity', ph:'User-assigned or system-assigned managed identity ID', tp:'text' },
         { id:'iamTenant', label:'Tenant ID', ph:'Directory (tenant) ID', tp:'text' }]
      : [{ id:'subId',        label:'Subscription ID', ph:'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx', tp:'text' },
         { id:'clientId',     label:'Client ID', ph:'Application (client) ID', tp:'text' },
         { id:'clientSecret', label:'Client Secret', ph:'Client secret value...', tp:'password' },
         { id:'tenantId',     label:'Tenant ID', ph:'Directory (tenant) ID', tp:'text' }]);

  return (
    <div style={{ display:'grid', gap:8 }}>
      {fields.map(f => (
        <div key={f.id} style={{ display:'grid', gridTemplateColumns:'130px 1fr', gap:8, alignItems:'center' }}>
          <span style={{ fontSize:'0.5625rem', fontWeight:600, color:'#8ea0cd', textTransform:'uppercase', letterSpacing:'0.06em' }}>{f.label}</span>
          <input className="ps-input" type={f.tp} placeholder={f.ph} defaultValue={apiKeys[f.id] || ''}
            onChange={e => onKey(f.id, e.target.value)} style={{ padding:'7px 10px', borderRadius:8, fontSize:'0.6875rem' }} />
        </div>
      ))}
      <div style={{ display:'flex', justifyContent:'flex-end', marginTop:2 }}>
        <button onClick={onConnect} disabled={connecting}
          style={{ padding:'5px 14px', borderRadius:999, border:`1px solid ${connected?'rgba(81,208,139,0.25)':'rgba(111,146,255,0.25)'}`, background:connected?'rgba(81,208,139,0.08)':'rgba(111,146,255,0.1)', color:connected?'var(--green)':'var(--blue)', fontSize:'0.5625rem', fontWeight:700, cursor:'pointer', fontFamily:'inherit' }}>
          {connecting ? 'Verifying...' : connected ? '✓ Connected' : method === 'iam' ? 'Assume Role' : 'Verify & Connect'}
        </button>
      </div>
    </div>
  );
};

// ── Per-project default data ──────────────────────────────────────────────────
type ProjectDefaults = Partial<OnboardingData> & Record<string, unknown>;
const PROJECT_DEFAULTS: Record<string, ProjectDefaults> = {
  FlowLine: {
    projectName: 'FlowLine', workspace: 'sq', workspaceName: 'Acme Corp',
    projectDesc: 'AI-powered approval flow engine for financial transaction routing and compliance automation. Handles multi-jurisdiction payment approvals with real-time risk scoring.',
    sector: 'fintech', sprintCadence: '2w',
    techStack: ['Node.js','React','Next.js','PostgreSQL','Redis','Docker','Kubernetes','AWS'],
    compliance: ['SOX','PCI-DSS'], dataTypes: ['Financial data','Payment data'],
    jurisdiction: 'global', auditRequired: 'yes',
    jiraConnected: true, jiraProject: 'FlowLine', jiraBoard: 'Scrum Board',
    jiraSprints: ['Sprint 24 (current)'], jiraSyncMode: 'bidirectional',
    githubConnected: true, githubBranch: 'main',
    figmaConnected: true, figmaProjects: ['Main Product','Design System'],
    slackConnected: true, slackChannels: ['#engineering','#requirements','#releases'],
    vault_jira: true, vault_github: true, vault_slack: true, vault_figma: true,
    awsConnected: true, cicd: ['GitHub Actions'], containers: ['Docker','Kubernetes'],
    members: [
      { email: 'sarah.lee@acmecorp.com', role: 'ba' },
      { email: 'james.k@acmecorp.com', role: 'dev' },
      { email: 'priya.n@acmecorp.com', role: 'qa' },
      { email: 'tom.r@acmecorp.com', role: 'release' },
    ],
    gateApprover: 'Lead Developer', uatAssign: ['Product Owner','QA Lead'],
    reportRecipients: 'cto@acmecorp.com, pm@acmecorp.com',
    aiStyle: 'bdd', aiStrictness: 'balanced', privacyMode: 'isolated',
    testFrameworks: ['Jest','Playwright','Postman'],
  },
  'InsightEdge Engine': {
    projectName: 'InsightEdge Engine', workspace: 'sq', workspaceName: 'Acme Corp',
    projectDesc: 'Smart enterprise intelligence system for automated requirement extraction, AI-assisted traceability, and continuous compliance monitoring across delivery pipelines.',
    sector: 'saas', sprintCadence: '2w',
    techStack: ['Python','FastAPI','React','PostgreSQL','Docker','Azure'],
    compliance: ['GDPR','ISO 27001'], dataTypes: ['Personal data'],
    jurisdiction: 'eu', auditRequired: 'yes',
    jiraConnected: true, jiraProject: 'InsightEdge Engine', jiraBoard: 'Scrum Board',
    jiraSprints: ['Sprint 23 (review)'], jiraSyncMode: 'bidirectional',
    githubConnected: true, githubBranch: 'develop',
    teamsConnected: true, teamsChannels: ['Engineering','Sprint Planning','QA'],
    vault_jira: true, vault_github: true,
    azureConnected: true, cicd: ['Azure Pipelines'], containers: ['Docker','Kubernetes'],
    members: [
      { email: 'alex.m@acmecorp.com', role: 'ba' },
      { email: 'nina.o@acmecorp.com', role: 'dev' },
      { email: 'chris.p@acmecorp.com', role: 'qa' },
      { email: 'david.w@acmecorp.com', role: 'em' },
    ],
    gateApprover: 'Engineering Manager', uatAssign: ['Product Owner','Business Sponsor'],
    reportRecipients: 'em@acmecorp.com, ba@acmecorp.com',
    aiStyle: 'formal', aiStrictness: 'conservative', privacyMode: 'strict',
    testFrameworks: ['Pytest','Postman','K6'],
  },
  'SQ Talent Portal': {
    projectName: 'SQ Talent Portal', workspace: 'sq', workspaceName: 'Acme Corp',
    projectDesc: 'Talent acquisition and skills assessment portal for enterprise workforce development. Integrates with HR systems for automated job matching and skill gap analysis.',
    sector: 'saas', sprintCadence: '2w',
    techStack: ['React','Node.js','MongoDB','Redis','AWS'],
    compliance: ['GDPR'], dataTypes: ['Personal data'],
    jurisdiction: 'global', auditRequired: 'yes',
    jiraConnected: true, jiraProject: 'SQ Talent Portal', jiraBoard: 'Kanban Board',
    jiraSprints: ['Backlog only'], jiraSyncMode: 'readonly',
    githubConnected: true, githubBranch: 'main',
    vault_jira: true, vault_github: true, vault_email: true,
    awsConnected: true, cicd: ['GitHub Actions'], containers: ['Docker','ECS'],
    members: [
      { email: 'maya.s@acmecorp.com', role: 'ba' },
      { email: 'leo.f@acmecorp.com', role: 'dev' },
      { email: 'anna.k@acmecorp.com', role: 'stakeholder' },
    ],
    gateApprover: 'Product Owner', uatAssign: ['Product Owner','All Stakeholders'],
    reportRecipients: 'hr-director@acmecorp.com, cpo@acmecorp.com',
    aiStyle: 'user', aiStrictness: 'balanced', privacyMode: 'isolated',
    testFrameworks: ['Jest','Cypress'],
  },
  WorkNest: {
    projectName: 'WorkNest', workspace: 'sq', workspaceName: 'Acme Corp',
    projectDesc: 'Community engagement platform for collaborative learning, peer recognition, and social knowledge sharing across enterprise teams.',
    sector: 'saas', sprintCadence: '2w',
    techStack: ['React','Node.js','PostgreSQL','Redis','AWS'],
    compliance: ['GDPR'], dataTypes: ['Personal data'],
    jurisdiction: 'global', auditRequired: 'no',
    jiraConnected: true, jiraProject: 'worknest', jiraBoard: 'Scrum Board',
    jiraSprints: ['Sprint 24 (current)'], jiraSyncMode: 'bidirectional',
    githubConnected: true, githubBranch: 'main',
    slackConnected: true, slackChannels: ['#general','#product','#engineering'],
    vault_jira: true, vault_github: true, vault_slack: true,
    awsConnected: true, cicd: ['GitHub Actions'], containers: ['Docker','ECS'],
    members: [
      { email: 'zara.k@acmecorp.com', role: 'ba' },
      { email: 'mike.t@acmecorp.com', role: 'dev' },
      { email: 'lisa.d@acmecorp.com', role: 'qa' },
    ],
    gateApprover: 'Lead Developer', uatAssign: ['Product Owner','QA Lead'],
    reportRecipients: 'product@acmecorp.com',
    aiStyle: 'agile', aiStrictness: 'aggressive', privacyMode: 'learn',
    testFrameworks: ['Jest','Playwright'],
  },
  'GovGrants Portal': {
    projectName: 'GovGrants Portal', workspace: 'energex', workspaceName: 'Energex Digital',
    projectDesc: 'Digital economy portal for Malaysian Digital Economy Corporation — grant management, company registration, and SME digital transformation programme tracking.',
    sector: 'public', sprintCadence: '3w',
    techStack: ['Java','Spring','PostgreSQL','Azure'],
    compliance: ['GDPR','ISO 27001'], dataTypes: ['Personal data'],
    jurisdiction: 'eu', auditRequired: 'yes',
    jiraConnected: true, jiraProject: 'GovGrants Portal', jiraBoard: 'Scrum Board',
    jiraSprints: ['Sprint 24 (current)'], jiraSyncMode: 'bidirectional',
    githubConnected: true, githubBranch: 'main',
    vault_jira: true, vault_github: true,
    azureConnected: true, cicd: ['Azure Pipelines'], containers: ['Docker','Kubernetes'],
    members: [
      { email: 'ahmad.r@energex.com.my', role: 'ba' },
      { email: 'siti.n@energex.com.my', role: 'dev' },
      { email: 'hafiz.k@energex.com.my', role: 'qa' },
      { email: 'amir.z@energex.com.my', role: 'em' },
    ],
    gateApprover: 'Engineering Manager', uatAssign: ['Product Owner','Business Sponsor'],
    reportRecipients: 'cio@govgrants.my, pm@energex.com.my',
    aiStyle: 'formal', aiStrictness: 'conservative', privacyMode: 'strict',
    testFrameworks: ['JUnit','Postman','Selenium'],
  },
  'ERP Upgrade Q2': {
    projectName: 'ERP Upgrade Q2', workspace: 'energex', workspaceName: 'Energex Digital',
    projectDesc: 'Q2 migration and upgrade of legacy SAP ERP system to cloud-native Azure-hosted architecture. Includes data migration, process re-engineering, and staff training modules.',
    sector: 'other', sprintCadence: '4w',
    techStack: ['.NET','Azure','PostgreSQL','Docker'],
    compliance: ['SOX','ISO 27001'], dataTypes: ['Financial data'],
    jurisdiction: 'global', auditRequired: 'yes',
    jiraConnected: true, jiraProject: 'ERP Upgrade Q2', jiraBoard: 'Scrum Board',
    jiraSprints: ['Sprint 24 (current)'], jiraSyncMode: 'readonly',
    githubConnected: true, githubBranch: 'release',
    vault_jira: true, vault_github: true,
    azureConnected: true, cicd: ['Azure Pipelines'], containers: ['Docker','Kubernetes'],
    members: [
      { email: 'rashid.m@energex.com.my', role: 'ba' },
      { email: 'diana.l@energex.com.my', role: 'dev' },
      { email: 'yusuf.h@energex.com.my', role: 'qa' },
      { email: 'nurul.a@energex.com.my', role: 'release' },
      { email: 'kamal.i@energex.com.my', role: 'em' },
    ],
    gateApprover: 'Engineering Manager', uatAssign: ['Product Owner','QA Lead','Business Sponsor'],
    reportRecipients: 'cfo@energex.com, erp-steering@energex.com',
    aiStyle: 'formal', aiStrictness: 'conservative', privacyMode: 'strict',
    testFrameworks: ['JUnit','Postman','K6'],
  },
};

// ── Main view ─────────────────────────────────────────────────────────────────
export const ProjectSettingsView: React.FC = () => {
  const { currentProject, onboardingData, setOnboardingData, baseView, setView } = useAppStore();
  const [openSection, setOpenSection] = useState<string | null>('identity');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [files, setFiles] = useState<Array<{ name: string; type: string }>>([]);
  const [connecting, setConnecting] = useState<Record<string,boolean>>({});
  const fileInputRef = useRef<HTMLInputElement>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const projectDefaults = PROJECT_DEFAULTS[currentProject || ''] || {};
  const d = { ...projectDefaults, ...onboardingData } as Record<string, unknown>;

  const upd = (patch: Partial<OnboardingData>) => {
    setOnboardingData(patch);
    setSaving(true); setSaved(false);
    clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      setSaving(false); setSaved(true);
      setTimeout(() => setSaved(false), 2200);
    }, 800);
  };

  const toggle = (id: string) => setOpenSection(prev => prev === id ? null : id);
  const arr = (key: string): string[] => (d[key] as string[] | undefined) || [];

  const simulateConnect = (key: string) => {
    if (d[key + 'Connected']) return;
    setConnecting(p => ({ ...p, [key]: true }));
    setTimeout(() => {
      upd({ [key + 'Connected']: true });
      setConnecting(p => ({ ...p, [key]: false }));
    }, 1400);
  };

  const members      = (d.members || []) as Array<{ email: string; role: string }>;
  const addMember    = () => upd({ members: [...members, { email:'', role:'dev' }] });
  const removeMember = (i: number) => upd({ members: members.filter((_,idx) => idx !== i) });
  const editMember   = (i: number, f: 'email'|'role', v: string) =>
    upd({ members: members.map((m,idx) => idx === i ? { ...m, [f]:v } : m) });

  const getApiKeys = (pk: string) => (d[pk + 'ApiKeys'] || {}) as Record<string,string>;
  const setApiKey  = (pk: string, field: string, val: string) =>
    upd({ [pk + 'ApiKeys']: { ...getApiKeys(pk), [field]: val } });
  const setEnv = (pk: string, proj: string, env: string) =>
    upd({ [pk + 'Envs']: { ...(d[pk + 'Envs'] as Record<string, string> || {}), [proj]: env } });

  const detectType = (name: string) => {
    const ext = name.split('.').pop()?.toLowerCase();
    return ({ pdf:'Document', docx:'Document', pptx:'Deck', ppt:'Deck', png:'Design', jpg:'Design', xlsx:'Data' })[ext || ''] || 'Other';
  };

  const goBackToProject = () => {
    const previousView = (baseView === 'projectsettings' || baseView === 'projectlibrary') ? 'dashboard' : baseView;
    setView(previousView as ViewId);
  };

  return (
    <div className="view ps-view">

      <div className="ps-topbar">
        <div className="ps-topbar-left">
          <button
            type="button"
            className="ps-home-btn"
            onClick={goBackToProject}
            title="Back to project"
          >
            <Home size={16} />
          </button>
          <div>
            <div className="ps-page-lbl">Project Settings</div>
          </div>
        </div>
        <div className="ps-save-status">
          {saving && <span className="ps-saving">Saving…</span>}
          {saved  && <span className="ps-saved"><Check size={11} /> Saved</span>}
        </div>
      </div>

      <div className="ps-sections">

        {/* ── 1. Project Identity (Step 0) ── */}
        <Section id="identity" icon={<Building2 size={15} />}
          title="Project Identity"
          sub="Tell us about what you're building so the AI speaks your domain's language from day one."
          open={openSection} onToggle={() => toggle('identity')}>
          <Field label="Workspace">
            <div className="ps-ws-grid">
              {WORKSPACES.map(ws => (
                <div key={ws.id}
                  className={`ps-ws-card${(d.workspace || WORKSPACES[0].id) === ws.id ? ' selected' : ''}`}
                  onClick={() => upd({ workspace: ws.id, workspaceName: ws.name })}>
                  <div className="ps-ws-name">{ws.name}</div>
                  <div className="ps-ws-meta">{ws.meta}</div>
                </div>
              ))}
            </div>
          </Field>
          <Field label="Project name">
            <input className="ps-input" value={d.projectName as string || ''} placeholder="e.g. FlowLine Approval Engine"
              onChange={e => upd({ projectName: e.target.value })} />
          </Field>
          <Field label="What does this project do?">
            <textarea className="ps-textarea" rows={3} value={d.projectDesc as string || ''} placeholder="Briefly describe the project goal and context..."
              onChange={e => upd({ projectDesc: e.target.value })} />
          </Field>
          <div className="ps-row">
            <Field label="Sector">
              <Sel value={d.sector as string || ''} onChange={e => upd({ sector: e.target.value })}>
                <option value="">Select sector</option>
                {SECTORS.map(s => <option key={s} value={s.toLowerCase()}>{s}</option>)}
              </Sel>
            </Field>
            <Field label="Sprint cadence">
              <ChipSingle options={CADENCES} value={d.sprintCadence as string || '2w'} onChange={v => upd({ sprintCadence: v })} isTuple />
            </Field>
          </div>
        </Section>

        {/* ── 2. Credentials Vault (Step 1) ── */}
        <Section id="credentials" icon={<KeyRound size={15} />}
          title="Credentials Vault"
          sub="Your project's connection details are stored securely here. The AI uses these to work autonomously without interrupting you."
          open={openSection} onToggle={() => toggle('credentials')}>
          <Field label="Quick connect">
            <div className="ps-vault-grid">
              {VAULT_ITEMS.map(item => {
                const connected = d['vault_' + item.key] || d[item.key + 'Connected'];
                return (
                  <div key={item.key} className="ps-vault-item">
                    <div className="ps-vault-icon" style={{ background: item.bg }}>
                      <span style={{ fontSize:'0.5625rem', fontWeight:700, color:item.color }}>{item.icon}</span>
                    </div>
                    <span className="ps-vault-name">{item.label}</span>
                    {connected
                      ? <span className="ps-vault-badge connected">✓ Connected</span>
                      : <button className="ps-vault-badge" type="button"
                          onClick={() => upd({ ['vault_' + item.key]: true, [item.key + 'Connected']: true })}>
                          Connect →
                        </button>}
                  </div>
                );
              })}
            </div>
          </Field>
          <div className="ps-row">
            <Field label="Database connection string">
              <input className="ps-input" type="password" value={d.dbConn as string || ''} placeholder="postgresql://user:pass@host:5432/db"
                onChange={e => upd({ dbConn: e.target.value })} />
            </Field>
          </div>
          <Field label="AI model route">
            <AiModels />
          </Field>
          <Field label="Data privacy & AI learning">
            <div style={{ display:'grid', gap:7, marginTop:2 }}>
              {PRIVACY_OPTS.map(opt => (
                <div key={opt.v}
                  className={`ps-privacy-opt${(d.privacyMode || 'learn') === opt.v ? ' selected' : ''}`}
                  onClick={() => upd({ privacyMode: opt.v })}>
                  <div style={{ flex:1 }}>
                    <div style={{ fontSize:'.75rem', fontWeight:600, color:'#d9e3ff' }}>{opt.n}</div>
                    <div style={{ fontSize:'.6875rem', color:'var(--muted)', marginTop:2 }}>{opt.d}</div>
                  </div>
                  <div className="ps-radio" data-sel={(d.privacyMode || 'learn') === opt.v ? 'true' : 'false'} />
                </div>
              ))}
            </div>
          </Field>
        </Section>

        {/* ── 3. Evidence Upload (Step 2) ── */}
        <Section id="evidence" icon={<Layers size={15} />}
          title="Evidence Upload"
          sub="Upload documents you already have. The AI extracts requirements, detects compliance signals, and seeds the Evidence Library automatically."
          open={openSection} onToggle={() => toggle('evidence')}>
          <Field label="Tech stack">
            <div style={{ fontSize:'.5625rem', color: d.githubConnected ? 'var(--green)' : 'var(--muted-2)', marginBottom:6 }}>
              {d.githubConnected ? '✓ Auto-detected from GitHub' : 'Connect GitHub in Codebase & Integrations to auto-detect'}
            </div>
            <Chips options={TECH_STACK_ALL} value={arr('techStack')} onChange={v => upd({ techStack: v })} />
          </Field>
          <Field label="Upload project evidence">
            <div className="ps-dropzone" onClick={() => fileInputRef.current?.click()}>
              <div className="ps-dropzone-icon">📎</div>
              <div className="ps-dropzone-text">Drop files here or click to browse</div>
              <div className="ps-dropzone-sub">FRS, BRS, PRD, Figma exports, decks, meeting notes · PDF, DOCX, PPTX, PNG</div>
              <input ref={fileInputRef} type="file" multiple accept=".pdf,.docx,.pptx,.xlsx,.png,.jpg"
                style={{ display:'none' }} onChange={e => {
                  const fl = e.target.files; if (!fl) return;
                  setFiles(prev => [...prev, ...Array.from(fl).map(f => ({ name:f.name, type:detectType(f.name) }))]);
                }} />
            </div>
            {files.length > 0 && (
              <div className="ps-file-list">
                {files.map((f,i) => (
                  <div key={i} className="ps-file-item">
                    <span className="ps-file-name">{f.name}</span>
                    <span className="ps-file-type">{f.type}</span>
                    <span className="ps-file-status">✓ Queued</span>
                    <button className="ps-file-rm" type="button" onClick={() => setFiles(p => p.filter((_,idx) => idx !== i))}><X size={10} /></button>
                  </div>
                ))}
              </div>
            )}
          </Field>
        </Section>

        {/* ── 4. Compliance & Regulatory (Step 3) ── */}
        <Section id="compliance" icon={<ShieldCheck size={15} />}
          title="Compliance & Regulatory"
          sub="Every requirement generated will be tagged automatically from day one — no retrofitting later."
          open={openSection} onToggle={() => toggle('compliance')}>
          <Field label="Applicable frameworks">
            <Chips options={COMPLIANCE_FW} value={arr('compliance')} onChange={v => upd({ compliance: v })} />
          </Field>
          <Field label="Data types involved">
            <Chips options={DATA_TYPES} value={arr('dataTypes')} onChange={v => upd({ dataTypes: v })} />
          </Field>
          <div className="ps-row">
            <Field label="Jurisdiction">
              <Sel value={d.jurisdiction as string || 'global'} onChange={e => upd({ jurisdiction: e.target.value })}>
                {JURISDICTIONS.map(([v,l]) => <option key={v} value={v}>{l}</option>)}
              </Sel>
            </Field>
            <Field label="Audit trail required?">
              <Sel value={d.auditRequired as string || 'yes'} onChange={e => upd({ auditRequired: e.target.value })}>
                <option value="yes">Yes</option>
                <option value="no">No</option>
                <option value="unsure">Unsure</option>
              </Sel>
            </Field>
          </div>
        </Section>

        {/* ── 5. Connect Jira / ADO (Step 4) ── */}
        <Section id="backlog" icon={<PlugZap size={15} />}
          title="Connect Jira / ADO"
          sub="Import and enhance existing stories, or we'll create your project structure from scratch. Select your project, board and sprint after connecting."
          open={openSection} onToggle={() => toggle('backlog')}>

          {/* Jira */}
          <div className="ps-integration">
            <div className="ps-int-head">
              <div className="ps-int-badge">
                <div style={{ width:22, height:22, borderRadius:6, background:'rgba(255,200,80,0.15)', display:'grid', placeItems:'center', flex:'0 0 22px' }}>
                  <span style={{ fontSize:'0.4375rem', fontWeight:800, color:'#f0a800' }}>Ji</span>
                </div>
                <div>
                  <div className="ps-int-name">Jira Cloud</div>
                  <div style={{ fontSize:'.5625rem', color:'var(--muted-2)', marginTop:1 }}>Import stories, sync bidirectionally, score completeness</div>
                </div>
              </div>
              <Toggle checked={!!d.jiraConnected} onChange={v => upd({ jiraConnected: v })} />
            </div>
            {(d.jiraConnected as boolean) && (
              <div className="ps-int-body">
                <div style={{ padding:'7px 10px', background:'rgba(10,18,40,0.6)', borderRadius:8, border:'1px solid rgba(111,135,204,0.08)', fontSize:'.5625rem', color:'var(--muted-2)' }}>
                  Found 3 projects · 142 open stories · 2 active sprints · 17 stories below 50% completeness flagged
                </div>
                <Field label="Select project">
                  <ChipSingle options={JIRA_PROJECTS} value={d.jiraProject as string || 'FlowLine'} onChange={v => upd({ jiraProject: v })} />
                </Field>
                <Field label="Select board">
                  <ChipSingle options={JIRA_BOARDS} value={d.jiraBoard as string || 'Scrum Board'} onChange={v => upd({ jiraBoard: v })} />
                </Field>
                <Field label="Active sprint(s) to import">
                  <Chips options={JIRA_SPRINTS} value={arr('jiraSprints')} onChange={v => upd({ jiraSprints: v })} />
                </Field>
                <Field label="Sync mode">
                  <ChipSingle options={JIRA_SYNC} value={d.jiraSyncMode as string || 'bidirectional'} onChange={v => upd({ jiraSyncMode: v })} isTuple />
                </Field>
              </div>
            )}
          </div>

          {/* Azure DevOps */}
          <div className="ps-integration">
            <div className="ps-int-head">
              <div className="ps-int-badge">
                <div style={{ width:22, height:22, borderRadius:6, background:'rgba(0,120,212,0.15)', display:'grid', placeItems:'center', flex:'0 0 22px' }}>
                  <span style={{ fontSize:'0.4375rem', fontWeight:800, color:'#0078d4' }}>ADO</span>
                </div>
                <div>
                  <div className="ps-int-name">Azure DevOps</div>
                  <div style={{ fontSize:'.5625rem', color:'var(--muted-2)', marginTop:1 }}>Connect boards, pipelines, and work items</div>
                </div>
              </div>
              <Toggle checked={!!d.adoConnected} onChange={v => upd({ adoConnected: v })} />
            </div>
            {(d.adoConnected as boolean) && (
              <div className="ps-int-body">
                <Field label="Select organisation / project">
                  <ChipSingle options={ADO_PROJECTS} value={d.adoProject as string || 'MyOrg / FlowLine'} onChange={v => upd({ adoProject: v })} />
                </Field>
                <Field label="Work item types to import">
                  <Chips options={ADO_TYPES} value={arr('adoTypes')} onChange={v => upd({ adoTypes: v })} />
                </Field>
              </div>
            )}
          </div>

          <Field label="Jira workspace URL (if not using OAuth above)">
            <input className="ps-input" value={d.jiraUrl as string || ''} placeholder="https://yourorg.atlassian.net"
              onChange={e => upd({ jiraUrl: e.target.value })} />
          </Field>
        </Section>

        {/* ── 6. Communication Channels (Step 5) ── */}
        <Section id="comms" icon={<MessageSquare size={15} />}
          title="Communication Channels"
          sub="RI Chat monitors these passively — scanning for requirement signals and decisions. Select channels to monitor after connecting."
          open={openSection} onToggle={() => toggle('comms')}>
          {COMM_CHANNELS.map(c => {
            const connected = !!d[`${c.key}Connected`];
            return (
              <div key={c.key} className="ps-integration">
                <div className="ps-int-head">
                  <div className="ps-int-badge">
                    <div style={{ width:22, height:22, borderRadius:6, background:c.bg, display:'grid', placeItems:'center', flex:'0 0 22px' }}>
                      <span style={{ fontSize:'0.4375rem', fontWeight:800, color:c.color }}>{c.icon}</span>
                    </div>
                    <div>
                      <div className="ps-int-name">{c.name}</div>
                      <div style={{ fontSize:'.5625rem', color:'var(--muted-2)', marginTop:1 }}>{c.desc}</div>
                    </div>
                  </div>
                  <Toggle checked={connected} onChange={v => upd({ [`${c.key}Connected`]: v })} />
                </div>
                {connected && (
                  <div className="ps-int-body">
                    <Field label="Select channels to monitor">
                      <Chips options={c.channels} value={arr(`${c.key}Channels`)} onChange={v => upd({ [`${c.key}Channels`]: v })} />
                    </Field>
                  </div>
                )}
              </div>
            );
          })}
        </Section>

        {/* ── 7. Codebase & Integrations (Step 6) ── */}
        <Section id="codebase" icon={<Code2 size={15} />}
          title="Codebase & Integrations"
          sub="Link your repository for full traceability. Select the branch the AI should track."
          open={openSection} onToggle={() => toggle('codebase')}>

          {/* GitHub */}
          <div className="ps-integration">
            <div className="ps-int-head">
              <div className="ps-int-badge">
                <div style={{ width:22, height:22, borderRadius:6, background:'rgba(130,145,190,0.15)', display:'grid', placeItems:'center', flex:'0 0 22px' }}>
                  <span style={{ fontSize:'0.4375rem', fontWeight:800, color:'#8291be' }}>GH</span>
                </div>
                <div>
                  <div className="ps-int-name">GitHub</div>
                  <div style={{ fontSize:'.5625rem', color:'var(--muted-2)', marginTop:1 }}>Indexes codebase, detects tech stack, builds traceability graph</div>
                </div>
              </div>
              <Toggle checked={!!d.githubConnected} onChange={v => upd({ githubConnected: v })} />
            </div>
            {(d.githubConnected as boolean) && (
              <div className="ps-int-body">
                <Field label="Select primary branch to track">
                  <ChipSingle options={GH_BRANCHES} value={d.githubBranch as string || 'main'} onChange={v => upd({ githubBranch: v })} />
                </Field>
              </div>
            )}
          </div>

          {/* Figma */}
          <div className="ps-integration">
            <div className="ps-int-head">
              <div className="ps-int-badge">
                <div style={{ width:22, height:22, borderRadius:6, background:'rgba(229,108,115,0.15)', display:'grid', placeItems:'center', flex:'0 0 22px' }}>
                  <span style={{ fontSize:'0.4375rem', fontWeight:800, color:'#e56c73' }}>Fi</span>
                </div>
                <div>
                  <div className="ps-int-name">Figma</div>
                  <div style={{ fontSize:'.5625rem', color:'var(--muted-2)', marginTop:1 }}>Reads design files as evidence for AC generation</div>
                </div>
              </div>
              <Toggle checked={!!d.figmaConnected} onChange={v => upd({ figmaConnected: v })} />
            </div>
            {(d.figmaConnected as boolean) && (
              <div className="ps-int-body">
                <Field label="Select Figma projects to import">
                  <Chips options={FIGMA_PROJ} value={arr('figmaProjects')} onChange={v => upd({ figmaProjects: v })} />
                </Field>
              </div>
            )}
          </div>
        </Section>

        {/* ── 8. Deployment & Infrastructure (Step 7) ── */}
        <Section id="infra" icon={<Server size={15} />}
          title="Deployment & Infrastructure"
          sub="Connect your cloud providers. After connecting, select which projects map to each environment (dev, prod, or both)."
          open={openSection} onToggle={() => toggle('infra')}>
          {CLOUD_PROVIDERS.map(provider => {
            const connected   = !!d[`${provider.key}Connected`];
            const authMethod  = (d[`${provider.key}AuthMethod`] as string) || 'oauth';
            const envs        = (d[`${provider.key}Envs`] || {}) as Record<string,string>;
            const apiKeys     = getApiKeys(provider.key);
            const isConnecting = !!connecting[provider.key];
            return (
              <div key={provider.key} className="ps-integration">
                {/* Auth method tabs */}
                <div style={{ display:'flex', borderBottom:'1px solid rgba(111,135,204,0.07)' }}>
                  {(['oauth','api','iam'] as const).map(m => (
                    <button key={m} type="button"
                      style={{ flex:1, padding:'8px 0', background:authMethod===m?'rgba(111,146,255,0.1)':'transparent', border:'none', borderBottom:`2px solid ${authMethod===m?'var(--blue)':'transparent'}`, color:authMethod===m?'var(--blue)':'var(--muted-2)', fontSize:'0.5625rem', fontWeight:700, cursor:'pointer', fontFamily:'inherit', textTransform:'uppercase', letterSpacing:'0.08em', transition:'all .15s' }}
                      onClick={() => upd({ [`${provider.key}AuthMethod`]: m, [`${provider.key}Connected`]: false })}>
                      {m === 'oauth' ? 'OAuth / SSO' : m === 'api' ? 'API Key' : 'IAM Role'}
                    </button>
                  ))}
                </div>
                {/* Provider header row */}
                <div className="ps-int-head">
                  <div className="ps-int-badge">
                    <div style={{ width:22, height:22, borderRadius:6, background:provider.bg, display:'grid', placeItems:'center', flex:'0 0 22px' }}>
                      <span style={{ fontSize:'0.4375rem', fontWeight:800, color:provider.color }}>{provider.icon}</span>
                    </div>
                    <div>
                      <div className="ps-int-name">{provider.name}</div>
                      <div style={{ fontSize:'.5625rem', color:'var(--muted-2)', marginTop:1 }}>
                        {authMethod === 'oauth' ? 'Authorise via OAuth — no keys stored manually'
                          : authMethod === 'api' ? 'Enter your credentials — stored in the project vault'
                          : 'Assume an existing IAM role — no long-lived credentials'}
                      </div>
                    </div>
                  </div>
                  {authMethod === 'oauth'
                    ? <button type="button" onClick={() => simulateConnect(provider.key)}
                        style={{ padding:'5px 12px', borderRadius:999, border:`1px solid ${connected?'rgba(81,208,139,0.25)':'rgba(111,146,255,0.25)'}`, background:connected?'rgba(81,208,139,0.08)':'rgba(111,146,255,0.1)', color:connected?'var(--green)':'var(--blue)', fontSize:'0.5625rem', fontWeight:700, cursor:'pointer', fontFamily:'inherit', whiteSpace:'nowrap' }}>
                        {isConnecting ? 'Connecting...' : connected ? '✓ Connected' : 'Authorise →'}
                      </button>
                    : <span style={{ fontSize:'0.5625rem', color:connected?'var(--green)':'var(--muted-2)' }}>{connected ? '✓ Connected' : ''}</span>}
                </div>
                {/* API / IAM credential fields */}
                {authMethod !== 'oauth' && !connected && (
                  <div className="ps-int-body">
                    <CloudApiFields
                      providerKey={provider.key} method={authMethod}
                      apiKeys={apiKeys} onKey={(field, val) => setApiKey(provider.key, field, val)}
                      connected={connected} connecting={isConnecting}
                      onConnect={() => simulateConnect(provider.key)}
                    />
                  </div>
                )}
                {/* Environment assignments */}
                {connected && (
                  <div className="ps-int-body">
                    <Field label="Projects — assign environment role">
                      <div style={{ display:'grid', gap:6 }}>
                        {provider.projects.map(proj => (
                          <div key={proj} style={{ display:'flex', alignItems:'center', gap:10, padding:'7px 10px', background:'rgba(6,12,28,0.6)', border:'1px solid rgba(111,135,204,0.08)', borderRadius:8 }}>
                            <span style={{ fontSize:'0.6875rem', fontWeight:500, color:'#c8d4f0', flex:1 }}>{proj}</span>
                            <div style={{ display:'flex', gap:5 }}>
                              {ENV_OPTIONS.map(([v,l,bg,tc,brd]) => (
                                <button key={v} type="button" onClick={() => setEnv(provider.key, proj, v)}
                                  style={{ fontSize:'0.5rem', padding:'3px 8px', borderRadius:999, cursor:'pointer', fontFamily:'inherit', fontWeight:700,
                                    background:envs[proj]===v?bg:'rgba(10,18,40,0.8)', color:envs[proj]===v?tc:'#5a6a8a',
                                    border:`1px solid ${envs[proj]===v?brd:'rgba(111,135,204,0.1)'}`, transition:'all .15s' }}>{l}</button>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    </Field>
                  </div>
                )}
              </div>
            );
          })}
          <Field label="CI/CD pipeline">
            <Chips options={['GitHub Actions','Azure Pipelines','Jenkins','CircleCI','GitLab CI','ArgoCD','Harness']} value={arr('cicd')} onChange={v => upd({ cicd: v })} />
          </Field>
          <Field label="Container / orchestration">
            <Chips options={['Docker','Kubernetes','ECS','Cloud Run','Serverless','None']} value={arr('containers')} onChange={v => upd({ containers: v })} />
          </Field>
        </Section>

        {/* ── 9. Team & Stakeholders (Step 8) ── */}
        <Section id="team" icon={<Users size={15} />}
          title="Team & Stakeholders"
          sub="Assign personas so the system knows who approves what. Gate approvals, UAT sign-offs, and notifications all route from here."
          open={openSection} onToggle={() => toggle('team')}>
          <div>
            <div className="ps-members-lbl">Team members</div>
            {members.map((m,i) => (
              <div key={i} className="ps-member-row" style={{ marginBottom:6 }}>
                <input className="ps-input" style={{ flex:1 }} value={m.email} placeholder="Email address"
                  onChange={e => editMember(i, 'email', e.target.value)} />
                <Sel value={m.role} onChange={e => editMember(i, 'role', e.target.value)} style={{ width:148 }}>
                  {ROLES_LIST.map(([v,l]) => <option key={v} value={v}>{l}</option>)}
                </Sel>
                <button className="ps-rm-btn" type="button" onClick={() => removeMember(i)}><Trash2 size={12} /></button>
              </div>
            ))}
            <button className="ps-add-btn" type="button" onClick={addMember}><Plus size={12} /> Add team member</button>
          </div>
          <Field label="Who approves gate overrides?">
            <Sel value={d.gateApprover as string || 'Lead Developer'} onChange={e => upd({ gateApprover: e.target.value })}>
              {GATE_OPT.map(g => <option key={g}>{g}</option>)}
            </Sel>
          </Field>
          <Field label="UAT auto-assignment">
            <Chips options={UAT_OPT} value={arr('uatAssign')} onChange={v => upd({ uatAssign: v })} />
          </Field>
          <Field label="Board pack & report recipients (receives auto-generated reports)">
            <textarea className="ps-textarea" rows={2} value={d.reportRecipients as string || ''} placeholder="email@company.com, cto@company.com, pm@company.com"
              onChange={e => upd({ reportRecipients: e.target.value })} />
          </Field>
        </Section>

        {/* ── 10. AI Preferences (Step 9) ── */}
        <Section id="ai" icon={<Brain size={15} />}
          title="AI Preferences"
          sub="How should the AI write requirements? These defaults apply to everything generated in this project."
          open={openSection} onToggle={() => toggle('ai')}>
          <Field label="Story writing style">
            <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:8 }}>
              {AI_STYLES.map(([v,n,desc]) => (
                <div key={v}
                  className={`ps-option-card${(d.aiStyle || 'bdd') === v ? ' selected' : ''}`}
                  onClick={() => upd({ aiStyle: v })}>
                  <div style={{ fontWeight:600, marginBottom:3 }}>{n}</div>
                  <div style={{ fontSize:'.5625rem', opacity:0.7 }}>{desc}</div>
                </div>
              ))}
            </div>
          </Field>
          <Field label="AC generation strictness">
            <ChipSingle options={AI_STRICT} value={d.aiStrictness as string || 'balanced'} onChange={v => upd({ aiStrictness: v })} isTuple />
          </Field>
          <Field label="Test frameworks (Test Forge will generate in these formats)">
            <Chips options={TEST_FW} value={arr('testFrameworks')} onChange={v => upd({ testFrameworks: v })} />
          </Field>
          <Field label="Notification routing">
            <div style={{ display:'grid', gap:6 }}>
              {NOTIF_ROUTING.map(([event,def]) => (
                <div key={event} style={{ display:'flex', alignItems:'center', justifyContent:'space-between', padding:'6px 10px', background:'rgba(10,18,40,0.8)', border:'1px solid rgba(111,135,204,0.08)', borderRadius:8 }}>
                  <span style={{ fontSize:'.6875rem', color:'#c8d4f0' }}>{event}</span>
                  <span style={{ fontSize:'.5625rem', color:'var(--muted-2)', background:'rgba(30,44,82,0.8)', padding:'2px 8px', borderRadius:999, border:'1px solid rgba(111,135,204,0.1)' }}>{def}</span>
                </div>
              ))}
              <div style={{ fontSize:'.5625rem', color:'var(--muted-2)' }}>Routing rules can be customised in Admin → Notifications</div>
            </div>
          </Field>
          <Field label="AI model route">
            <AiModels />
          </Field>
        </Section>

      </div>
    </div>
  );
};
