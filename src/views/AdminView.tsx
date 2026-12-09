import React from 'react';
import { Activity, ArrowUpRight, BarChart2, Bell, Brain, CheckCircle, Download, Eye, Folder, FolderPlus, GitBranch, Key, Lock, Plug, Plus, Rocket, RotateCw, Scroll, Search, Settings2, Shield, SlidersHorizontal, Table, UserPlus, Users, Zap } from 'lucide-react';
import { PreviewOnlySurface } from '../components/ui/PreviewOnlySurface';
import { PlatformCredentialCenter } from '../components/admin/PlatformCredentialCenter';
import { WorkspaceInvitationsDialog } from '../components/admin/WorkspaceInvitationsDialog';
import { NewProjectDialog } from '../components/admin/NewProjectDialog';
import { ProjectModesDialog } from '../components/admin/ProjectModesDialog';
import { WorkspaceMembersDialog } from '../components/admin/WorkspaceMembersDialog';
import { PermissionMatrixDialog } from '../components/admin/PermissionMatrixDialog';
import { IntegrationSyncHistoryDialog } from '../components/admin/IntegrationSyncHistoryDialog';
import { GateAuditEvidenceModal } from '../components/modals/GateOverrideLogModal';
import { useCardSeeds } from '../components/ui/ApiSeedSurface';
import { useAppStore } from '../store';
import './views.css';
import './components.css';

const formatAuditTimestamp = (value: string | undefined): string => {
  if (!value) return 'N/A';
  const timestamp = new Date(value);
  return Number.isNaN(timestamp.getTime())
    ? 'N/A'
    : timestamp.toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' });
};

export const AdminView: React.FC = () => {
  const cardSeeds = useCardSeeds();
  const {currentProjectId,currentWorkspaceId}=useAppStore();
  const [permissionMatrixOpen, setPermissionMatrixOpen] = React.useState(false);
  const [invitationsOpen, setInvitationsOpen] = React.useState(false);
  const [newProjectOpen, setNewProjectOpen] = React.useState(false);
  const [projectModesOpen, setProjectModesOpen] = React.useState<'list'|'configure'|null>(null);
  const [membersOpen,setMembersOpen]=React.useState(false);
  const [syncHistoryOpen,setSyncHistoryOpen]=React.useState(false);
  const [auditEvidenceOpen,setAuditEvidenceOpen]=React.useState(false);
  const liveCard = (title: string) => cardSeeds?.status === 'ready' ? cardSeeds.cardsByTitle[title] : undefined;
  const memberCard = liveCard('Members & Activity');
  const projectCard = liveCard('Projects');
  const workspaceHealthCard = liveCard('Workspace Health');
  const credentialCard = liveCard('API Credentials');
  const secretsCard = liveCard('Secrets Management');
  const webhookCard = liveCard('Webhook Health');
  const notificationCard = liveCard('Notifications');
  const permissionCard = liveCard('Permission Matrix');
  const permissionRules = permissionCard?.details?.filter((item) => item.label.startsWith('Permission: ')) ?? [];
  const permissionCount = permissionCard && /^\d+$/.test(permissionCard.metric.value) ? Number(permissionCard.metric.value) : null;
  const permissionRulesValid = !!permissionCard && permissionCount !== null && Number.isSafeInteger(permissionCount) && permissionCount > 0 &&
    permissionCount === permissionRules.length && new Set(permissionRules.map(rule=>rule.label)).size === permissionRules.length &&
    permissionRules.every(rule=>typeof rule.value === 'string' && !!rule.value.trim()) &&
    (currentProjectId ? permissionCard.provenance?.project_id === currentProjectId : !!currentWorkspaceId && permissionCard.provenance?.project_id == null) &&
    (!currentWorkspaceId || permissionCard.provenance?.workspace_id === currentWorkspaceId);
  React.useEffect(()=>{ if (!permissionRulesValid) setPermissionMatrixOpen(false); },[permissionRulesValid]);
  const traceabilityServiceCard = liveCard('Traceability Service Status');
  const releaseServiceCard = liveCard('Release Service Health');
  const llmEngineCard = liveCard('LLM & AI Engine');
  const llmRoutingCard = liveCard('LLM Model Routing');
  const aiRoutePolicyCard = liveCard('AI Route Policy');
  const operatingModesCard = liveCard('Operating Modes');
  const configuredMode = operatingModesCard?.metric.value?.trim().replace(/\s+mode$/i, '').toLowerCase() ?? '';
  const operatingModeStatus = (mode: string) =>
    !configuredMode || configuredMode === 'n/a'
      ? 'N/A'
      : configuredMode === mode.toLowerCase() ? 'Configured' : 'Not selected';
  const memberDetail = (label: string) => memberCard?.details?.find((item) => item.label === label)?.value ?? 'N/A';
  const projectDetail = (label: string) => projectCard?.details?.find((item) => item.label === label)?.value ?? 'N/A';
  const workspaceHealthDetail = (label: string) => workspaceHealthCard?.details?.find((item) => item.label === label)?.value ?? 'N/A';
  const credentialDetail = (label: string) => credentialCard?.details?.find((item) => item.label === label)?.value ?? 'N/A';
  const secretDetail = (label: string) => secretsCard?.details?.find((item) => item.label === label)?.value ?? 'N/A';
  const cardDetail = (title: string, label: string) => liveCard(title)?.details?.find((item) => item.label === label)?.value ?? 'N/A';
  const llmRouteDetail = cardDetail;
  const llmRouteStatus = llmRouteDetail('LLM Model Routing', 'Route status');
  const memberRoleDetails = memberCard?.details?.filter((item) => item.label.startsWith('Role: ')) ?? [];
  const roleDetails = liveCard('RBAC Role Management')?.details ?? [];
  const auditDetails = liveCard('Audit Trail')?.details ?? [];
  const auditEventDetails = auditDetails.filter((item) => !item.label.startsWith('Category: '));
  const auditCategory = (category: string) => auditDetails.find((item) => item.label === `Category: ${category}`)?.value ?? 'N/A';
  const adminActionDetails = liveCard('Admin Actions')?.details ?? [];
  const usageCard = liveCard('Usage & Billing');
  const usageDetail = (label: string) => usageCard?.details?.find((item) => item.label === label)?.value ?? 'N/A';
  const latestAdminAction = adminActionDetails[0];
  const roleDistribution = memberRoleDetails.map((item) => `${item.label.slice(6)} ${item.value}`).join(' · ') || 'N/A · no role assignments';
  const openSharedAiRoute = () => {
    const target = document.getElementById('platform-ai-route') ?? document.getElementById('platform-credentials-title');
    target?.scrollIntoView({ block: 'center' });
    target?.focus({ preventScroll: true });
  };
  return (
    <>
    <PlatformCredentialCenter onChanged={() => cardSeeds?.refresh()} />
    {invitationsOpen && <WorkspaceInvitationsDialog onClose={() => setInvitationsOpen(false)} onChanged={() => cardSeeds?.refresh()} />}
    {newProjectOpen && <NewProjectDialog onClose={() => setNewProjectOpen(false)} />}
    {projectModesOpen && <ProjectModesDialog configure={projectModesOpen==='configure'} onClose={()=>setProjectModesOpen(null)} onChanged={()=>cardSeeds?.refresh()} />}
    {membersOpen && <WorkspaceMembersDialog onClose={()=>setMembersOpen(false)} />}
    {syncHistoryOpen && <IntegrationSyncHistoryDialog onClose={()=>setSyncHistoryOpen(false)} />}
    {auditEvidenceOpen && <GateAuditEvidenceModal auditOnly onClose={()=>setAuditEvidenceOpen(false)} />}
    <PreviewOnlySurface className="view">
<div className="top-actions" style={{paddingBottom: "2px"}}>
      <button data-api-live-action="true" className="tag" onClick={() => setInvitationsOpen(true)}><UserPlus size={13}/> Invite Member</button>
      <button data-api-live-action="true" className="tag" onClick={() => setNewProjectOpen(true)}><FolderPlus size={13}/> New Project</button>
      <span className="tag"><RotateCw size={13}/> Rotate Secrets · API not connected</span>
      <span className="tag" title="Workspace and project values are read from authenticated APIs">Live API data · N/A when unavailable</span>
    </div>
    <div className="section-lbl"><span>Action</span></div>
    <section className="dashboard-grid">
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Admin Actions</div><div className="card-sub">Persisted workspace actions and security events</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>{liveCard('Admin Actions')?.metric.value ?? 'N/A'}</span>
        </div>
        <div className="action-item">
          <div className="action-dot" style={{background: "var(--red)", boxShadow: "0 0 6px var(--red)"}}></div>
          <div className="action-text"><div className="action-name">{latestAdminAction?.value ?? 'Latest project action'}</div><div className="action-meta">{latestAdminAction ? formatAuditTimestamp(latestAdminAction.label) : 'N/A · no persisted project audit actions.'}</div></div>
          <div className="action-cta">{latestAdminAction ? 'Logged' : 'N/A'}</div>
        </div>
        <div className="action-item">
          <div className="action-dot" style={{background: "var(--amber)", boxShadow: "0 0 6px var(--amber)"}}></div>
          <div className="action-text"><div className="action-name">AI route configuration</div><div className="action-meta">{llmEngineCard?.metric.value ?? 'N/A'} · {llmEngineCard?.status_line ?? 'N/A'}</div></div>
          <div className="action-cta">Server managed</div>
        </div>
        <div className="action-item">
          <div className="action-dot" style={{background: "var(--amber)", boxShadow: "0 0 6px var(--amber)"}}></div>
          <div className="action-text"><div className="action-name">Pending invitations</div><div className="action-meta">Workspace invitation inventory · expires after seven days</div></div>
          <div className="action-cta">{memberDetail('Pending invitations')}</div>
        </div>
      </article>
      <article className="card span-6">
        <div className="card-head"><div><div className="card-title">Workspace Health</div><div className="card-sub">API and database connectivity</div></div><span className="mini-icon"><Activity size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main">{workspaceHealthCard?.metric.value ?? 'N/A'}</div><div className="metric-fade">{workspaceHealthCard?.metric.label ?? 'service status'}</div></div>
        <div className="health-bar-row"><span style={{width: "110px"}}>Compute budget</span><div className="health-bar-wrap"><div className="health-bar-fill" style={{width: "0%"}}></div></div><span>{workspaceHealthDetail('Compute budget')}</span></div>
        <div className="health-bar-row"><span style={{width: "110px"}}>API rate limit</span><div className="health-bar-wrap"><div className="health-bar-fill" style={{width: "0%"}}></div></div><span>{workspaceHealthDetail('API rate limit')}</span></div>
        <div className="health-bar-row"><span style={{width: "110px"}}>Storage</span><div className="health-bar-wrap"><div className="health-bar-fill" style={{width: "0%"}}></div></div><span>{workspaceHealthDetail('Storage')}</span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Multi-tenant</span><span>{workspaceHealthDetail('Multi-tenant')}</span></div>
        <div className="line-item"><span>Active workspaces</span><span>{workspaceHealthDetail('Active workspaces')}</span></div>
        <div className="line-item"><span>Roles configured</span><span>{workspaceHealthDetail('Roles configured')}</span></div>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={()=>setMembersOpen(true)}><Users size={13}/><span className="btn-label">View Directory</span></button>
          <button className="wide-btn"><Settings2 size={13}/><span className="btn-label">Manage Workspaces</span></button>
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>Workspace &amp; projects</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
          <div className="card-head"><div><div className="card-title">Members &amp; Activity</div><div className="card-sub">Authenticated workspace membership</div></div><span className="mini-icon accent-blue"><Users size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.4rem"}}>{liveCard('Members & Activity')?.metric.value ?? 'N/A'}</div><div className="metric-fade">{liveCard('Members & Activity')?.metric.label ?? 'workspace members'}</div></div>
        <div className="line-item" style={{marginTop: "6px"}}><span>Pending invitations</span><span>{memberDetail('Pending invitations')}</span></div>
        <div style={{marginTop: "10px"}}>
          <div className="member-row">
            <div className="member-avatar">{memberDetail('Active members')}</div>
            <span className="member-name">Active accounts</span>
            <span className="role-badge">active</span>
          </div>
          <div className="member-row">
            <div className="member-avatar">{memberDetail('Inactive members')}</div>
            <span className="member-name">Inactive accounts</span>
            <span className="role-badge">inactive</span>
          </div>
        </div>
        <div className="tiny" style={{marginTop: "8px", color: "#8291be"}}>Roles: {roleDistribution}</div>
        <div className="tiny" style={{marginTop: "4px", color: "#8291be"}}>Project audit events: {memberDetail('Project audit events')}</div>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={()=>setMembersOpen(true)}><Scroll size={13}/><span className="btn-label">View All</span></button>
          <button data-api-live-action="true" className="wide-btn" onClick={() => setInvitationsOpen(true)}><UserPlus size={13}/><span className="btn-label">Invite Member</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Projects</div><div className="card-sub">{projectCard?.metric.value ?? 'N/A'} projects in the current workspace</div></div><span className="mini-icon accent-purple"><Folder size={13}/></span></div>
        <div style={{marginTop: "8px"}}>
          <div className="project-row"><span className="project-name">Project health</span><span className="health-pct">{projectDetail('Project health')}</span></div>
          <div className="project-row"><span className="project-name">Project integrations</span><span className="health-pct">{projectDetail('Project integrations')}</span></div>
          <div className="project-row"><span className="project-name">Source sync status</span><span className="health-pct">{projectDetail('Source sync status')}</span></div>
          <div className="project-row"><span className="project-name">Latest project update</span><span className="health-pct">{projectDetail('Latest project update')}</span></div>
        </div>
        <div className="tiny" style={{marginTop: "8px", color: "#8291be"}}>Project health stays N/A until a health policy is defined.</div>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={()=>setProjectModesOpen('list')}><Eye size={13}/><span className="btn-label">View List</span></button>
          <button data-api-live-action="true" className="wide-btn" onClick={()=>setProjectModesOpen('configure')}><Settings2 size={13}/><span className="btn-label">Configure Modes</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Operating Modes</div><div className="card-sub">AI ingestion strategy per project</div></div></div>
        <div style={{marginTop: "8px"}}>
          <div className="mode-card">
            <div style={{display: "flex", justifyContent: "space-between"}}><span className="mode-name">Enhance Mode</span><span className="mode-count">{operatingModeStatus('Enhance')}</span></div>
            <div className="mode-desc">Importing &amp; improving existing Jira / TestRail items</div>
          </div>
          <div className="mode-card">
            <div style={{display: "flex", justifyContent: "space-between"}}><span className="mode-name">Forge Mode</span><span className="mode-count">{operatingModeStatus('Forge')}</span></div>
            <div className="mode-desc">Generating zero-to-one from raw evidence</div>
          </div>
          <div className="mode-card">
            <div style={{display: "flex", justifyContent: "space-between"}}><span className="mode-name">Hybrid Mode</span><span className="mode-count">{operatingModeStatus('Hybrid')}</span></div>
            <div className="mode-desc">Combining imported items + new docs</div>
          </div>
        </div>
        <button data-api-live-action="true" className="wide-btn" style={{marginTop: "auto"}} onClick={()=>setProjectModesOpen('configure')}><SlidersHorizontal size={13}/><span className="btn-label">Configure Modes</span></button>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">API Credentials</div><div className="card-sub">{credentialCard?.description ?? 'N/A'}</div></div><span className="mini-icon accent-amber"><Key size={13}/></span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Credential source</span><span>{credentialDetail('Credential source')}</span></div>
        <div style={{marginTop: "8px"}}>
          <div className="api-key-row"><span className="key-env key-prod">API</span><span style={{flex: "1"}}>Connected integrations</span><span className="accent-amber">{credentialDetail('Connected integrations')}</span></div>
          <div className="api-key-row"><span className="key-env key-stag">ENV</span><span style={{flex: "1"}}>Secret values</span><span className="accent-green">{credentialDetail('Secret values')}</span></div>
          <div className="api-key-row"><span className="key-env key-dev">LOG</span><span style={{flex: "1"}}>Rotation status</span><span className="accent-amber">{credentialDetail('Rotation status')}</span></div>
        </div>
        <div className="dual-row">
          <button className="low-btn"><Eye size={13}/><span className="btn-label">Manage Keys</span></button>
          <button className="wide-btn"><Plus size={13}/><span className="btn-label">Generate Key</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Integrations</div><div className="card-sub">{liveCard('Integrations')?.metric.value ?? 'N/A'} connected sources</div></div><span className="mini-icon accent-amber"><Plug size={13}/></span></div>
        <div style={{marginTop: "8px"}}>
          {Array.from({ length: 4 }, (_, index) => {
            const detail = liveCard('Integrations')?.details?.[index];
            return <div className="integration-row" key={`source-${index}`}><div className="int-icon"><Plug size={12}/></div><span style={{flex: "1"}}>{detail?.label ?? 'N/A'}</span><span>{detail?.value ?? 'N/A'}</span></div>;
          })}
        </div>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={()=>setSyncHistoryOpen(true)}><Scroll size={13}/><span className="btn-label">View sync history</span></button>
          <button className="wide-btn"><Plus size={13}/><span className="btn-label">Add Webhook</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Webhook Health</div><div className="card-sub" title={webhookCard?.description}>{webhookCard?.metric.value ?? 'N/A'} · {webhookCard?.metric.label ?? 'delivery status'}</div></div><span className="mini-icon"><CheckCircle size={13}/></span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Jira</span><span>{cardDetail('Webhook Health', 'Jira')}</span></div>
        <div className="line-item"><span>GitHub</span><span>{cardDetail('Webhook Health', 'GitHub')}</span></div>
        <div className="line-item"><span>Slack</span><span>{cardDetail('Webhook Health', 'Slack')}</span></div>
        <div className="line-item"><span>Teams</span><span>{cardDetail('Webhook Health', 'Teams')}</span></div>
        <div className="line-item"><span>Gateway</span><span>{cardDetail('Webhook Health', 'Gateway')}</span></div>
        <div className="dual-row">
          <button className="low-btn"><Scroll size={13}/><span className="btn-label">View Logs</span></button>
          <button className="wide-btn"><Settings2 size={13}/><span className="btn-label">Configure</span></button>
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>Security &amp; AI engine</span></div>
    <section className="dashboard-grid">
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">RBAC Role Management</div><div className="card-sub">Persisted workspace role assignments; permission policy audit unavailable</div></div><span className="mini-icon accent-purple"><Shield size={13}/></span></div>
        <div style={{marginTop: "8px"}}>
          {Array.from({ length: 5 }, (_, index) => {
            const detail = roleDetails[index];
            return <div className="rbac-row" key={`workspace-role-${index}`}><span className="rbac-name">{detail?.label ?? 'N/A'}</span><span>{detail?.value ?? 'N/A'}</span><span className="access-badge">{detail ? 'Assigned' : 'N/A'}</span></div>;
          })}
        </div>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={()=>setPermissionMatrixOpen(true)} disabled={!permissionRulesValid}><Table size={13}/><span className="btn-label">Open Matrix</span></button>
          <button className="wide-btn"><Plus size={13}/><span className="btn-label">Add Custom Role</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Secrets Management</div><div className="card-sub">{secretsCard?.description ?? 'N/A · secret inventory unavailable'}</div></div><span className="mini-icon"><Lock size={13}/></span></div>
        <div className="metric-row" style={{marginTop: "8px"}}><div className="metric-main" style={{fontSize: "1.4rem"}}>{secretsCard?.metric.value ?? 'N/A'}</div><div className="metric-fade">{secretsCard?.metric.label ?? 'stored integration credentials'}</div></div>
        <div className="line-item" style={{marginTop: "6px"}}><span>Secret manager</span><span>{secretDetail('Secret manager')}</span></div>
        <div className="line-item"><span>SSO / SAML</span><span>{secretDetail('SSO / SAML')}</span></div>
        <div className="line-item"><span>MFA enforcement</span><span>{secretDetail('MFA enforcement')}</span></div>
        <div className="line-item"><span>Encryption at rest</span><span>{secretDetail('Encryption at rest')}</span></div>
        <div className="line-item"><span>Encryption in transit</span><span>{secretDetail('Encryption in transit')}</span></div>
        <div className="line-item"><span>Auto-rotation</span><span>{secretDetail('Auto-rotation')}</span></div>
        <div className="line-item"><span>Leaked-secret scan</span><span>{secretDetail('Leaked-secret scan')}</span></div>
        <div className="dual-row">
          <button className="low-btn"><Scroll size={13}/><span className="btn-label">Audit Vault</span></button>
          <button className="wide-btn"><RotateCw size={13}/><span className="btn-label">Rotate All Secrets</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">LLM &amp; AI Engine</div><div className="card-sub">{llmEngineCard?.description ?? 'N/A'}</div></div><span className="mini-icon accent-blue"><Brain size={13}/></span></div>
        <div style={{marginTop: "8px"}}>
          <div className="provider-row"><span className="provider-name">Provider</span><span className="provider-badge">{llmRouteDetail('LLM & AI Engine', 'Provider')}</span></div>
          <div className="provider-row"><span className="provider-name">{llmEngineCard?.metric.value ?? 'N/A'}</span><span className={`provider-badge ${llmRouteStatus === 'Configured' ? 'p-secure' : ''}`}>{llmRouteStatus}</span></div>
        </div>
        <div className="line-item" style={{marginTop: "6px"}}><span>Fallback provider</span><span>{llmRouteDetail('LLM & AI Engine', 'Fallback')}</span></div>
        <div className="line-item"><span>API credentials</span><span>{llmRouteDetail('LLM & AI Engine', 'Credential status')}</span></div>
        <div className="dual-row">
          <button className="low-btn"><Scroll size={13}/><span className="btn-label">Prompt Library</span></button>
          <button data-api-live-action="true" className="wide-btn" onClick={openSharedAiRoute}><SlidersHorizontal size={13}/><span className="btn-label">Configure shared route</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Notifications</div><div className="card-sub" title={notificationCard?.description}>{notificationCard?.metric.value ?? 'N/A'} · {notificationCard?.metric.label ?? 'channels'}</div></div><span className="mini-icon"><Bell size={13}/></span></div>
        <div style={{marginTop: "8px"}}>
          <div className="notif-channel-row"><span>Email</span><span>{cardDetail('Notifications', 'Email')}</span></div>
          <div className="notif-channel-row"><span>Slack</span><span>{cardDetail('Notifications', 'Slack')}</span></div>
          <div className="notif-channel-row"><span>Teams</span><span>{cardDetail('Notifications', 'Teams')}</span></div>
          <div className="notif-channel-row"><span>Incident paging</span><span>{cardDetail('Notifications', 'Incident paging')}</span></div>
        </div>
        <div className="push-box" style={{marginTop: "10px", background: "rgba(211,163,79,0.06)", borderColor: "rgba(211,163,79,0.14)"}}>
          <div className="tiny" style={{marginBottom: "4px", color: "#8291be"}}>Recent alerts · {cardDetail('Notifications', 'Recent alerts')}</div>
          <div style={{fontSize: "0.6875rem", color: "#c7d2f2", marginBottom: "4px"}}>AI usage alert · {cardDetail('Notifications', 'AI usage alert')}</div>
          <div style={{fontSize: "0.6875rem", color: "#c7d2f2", marginBottom: "4px"}}>Credential alert · {cardDetail('Notifications', 'Credential alert')}</div>
          <div style={{fontSize: "0.6875rem", color: "#c7d2f2"}}>Project drift alert · {cardDetail('Notifications', 'Project drift alert')}</div>
        </div>
        <div className="dual-row">
          <button className="low-btn"><Settings2 size={13}/><span className="btn-label">Configure</span></button>
          <button className="wide-btn"><Plus size={13}/><span className="btn-label">Add Rule</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">Permission Matrix</div><div className="card-sub" title={permissionCard?.description}>{permissionCard?.metric.value ?? 'N/A'} · {permissionCard?.metric.label ?? 'audit status'}</div></div><span style={{fontSize: "0.625rem", padding: "3px 8px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "600"}}>{permissionCard?.metric.value ?? 'N/A'}</span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Matrix status</span><span>{cardDetail('Permission Matrix', 'Matrix status')}</span></div>
        <div className="line-item"><span>Session timeout</span><span>{cardDetail('Permission Matrix', 'Session timeout')}</span></div>
        <div className="line-item"><span>IP allowlist</span><span>{cardDetail('Permission Matrix', 'IP allowlist')}</span></div>
        <div className="line-item"><span>MFA</span><span>{cardDetail('Permission Matrix', 'MFA')}</span></div>
        <div className="line-item"><span>SSO provider</span><span>{cardDetail('Permission Matrix', 'SSO provider')}</span></div>
        <div className="dual-row">
          <button data-api-live-action="true" className="low-btn" onClick={() => setPermissionMatrixOpen(true)} disabled={!permissionRulesValid}><Eye size={13}/><span className="btn-label">Open Matrix</span></button>
          <button className="wide-btn" disabled title="A persisted permission-audit workflow is not configured."><Search size={13}/><span className="btn-label">Audit unavailable</span></button>
        </div>
      </article>
      <article className="card span-4">
        <div className="card-head"><div><div className="card-title">AI Route Policy</div><div className="card-sub">{aiRoutePolicyCard?.description ?? 'N/A'}</div></div><span className="mini-icon accent-blue"><Zap size={13}/></span></div>
        <div className="line-item" style={{marginTop: "8px"}}><span>Provider</span><span>{llmRouteDetail('AI Route Policy', 'Provider')}</span></div>
        <div className="line-item"><span>Model</span><span>{aiRoutePolicyCard?.metric.value ?? 'N/A'}</span></div>
        <div className="line-item"><span>Fallback</span><span>{llmRouteDetail('AI Route Policy', 'Fallback')}</span></div>
        <div className="line-item"><span>Credential status</span><span>{llmRouteDetail('AI Route Policy', 'Credential status')}</span></div>
        <div className="dual-row">
          <button className="low-btn"><BarChart2 size={13}/><span className="btn-label">Analytics</span></button>
          <button className="wide-btn"><SlidersHorizontal size={13}/><span className="btn-label">Adjust Cap</span></button>
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>LLM model routing</span></div>
    <section className="dashboard-grid">
      <article className="card span-12">
        <div className="card-head">
          <div><div className="card-title">LLM Model Routing</div><div className="card-sub">{llmRouteDetail('LLM Model Routing', 'Provider')} · {llmRoutingCard?.description ?? 'N/A'}</div></div>
          <div style={{display:"flex",gap:"8px",alignItems:"center"}}>
            <span className="mini-icon accent-purple"><Brain size={13}/></span>
            <button data-api-live-action="true" className="ghost" style={{fontSize:"0.625rem"}} onClick={openSharedAiRoute}><SlidersHorizontal size={13}/><span className="btn-label">Configure shared route</span></button>
          </div>
        </div>
        <table className="traceability-table" style={{marginTop:"12px"}}>
          <thead>
            <tr><th>Task Type</th><th>Configured Model</th><th>Fallback</th><th>Cost Telemetry</th><th>Status</th></tr>
          </thead>
          <tbody>
            <tr>
              <td><div style={{fontSize:"0.6875rem",fontWeight:"600",color:"#c8d4f0"}}>AC Generation</div><div className="tiny" style={{color:"#8291be"}}>Requirements → Acceptance Criteria</div></td>
              <td><span style={{fontSize:"0.6875rem",color:"#9279ff",fontWeight:"600"}}>{liveCard('LLM Model Routing')?.metric.value ?? 'N/A'}</span></td>
              <td><span style={{fontSize:"0.6875rem",color:"#8291be"}}>{llmRouteDetail('LLM Model Routing', 'Fallback')}</span></td>
              <td><span style={{fontSize:"0.6875rem",fontWeight:"600"}}>{llmRouteDetail('LLM Model Routing', 'Cost telemetry')}</span></td>
              <td><span className="gate-pill" style={{fontSize:"0.55rem",padding:"1px 8px",color:llmRouteStatus === 'Configured' ? '#51d08b' : '#d3a34f'}}>{llmRouteStatus}</span></td>
            </tr>
            <tr>
              <td><div style={{fontSize:"0.6875rem",fontWeight:"600",color:"#c8d4f0"}}>Test Case Generation</div><div className="tiny" style={{color:"#8291be"}}>Story → TC + BDD scenarios</div></td>
              <td><span style={{fontSize:"0.6875rem",color:"#9279ff",fontWeight:"600"}}>{liveCard('LLM Model Routing')?.metric.value ?? 'N/A'}</span></td>
              <td><span style={{fontSize:"0.6875rem",color:"#8291be"}}>{llmRouteDetail('LLM Model Routing', 'Fallback')}</span></td>
              <td><span style={{fontSize:"0.6875rem",fontWeight:"600"}}>{llmRouteDetail('LLM Model Routing', 'Cost telemetry')}</span></td>
              <td><span className="gate-pill" style={{fontSize:"0.55rem",padding:"1px 8px",color:llmRouteStatus === 'Configured' ? '#51d08b' : '#d3a34f'}}>{llmRouteStatus}</span></td>
            </tr>
            <tr>
              <td><div style={{fontSize:"0.6875rem",fontWeight:"600",color:"#c8d4f0"}}>RI Chat</div><div className="tiny" style={{color:"#8291be"}}>Conversational reasoning &amp; analysis</div></td>
              <td><span style={{fontSize:"0.6875rem",color:"#e56c73",fontWeight:"600"}}>{liveCard('LLM Model Routing')?.metric.value ?? 'N/A'}</span></td>
              <td><span style={{fontSize:"0.6875rem",color:"#8291be"}}>{llmRouteDetail('LLM Model Routing', 'Fallback')}</span></td>
              <td><span style={{fontSize:"0.6875rem",fontWeight:"600"}}>{llmRouteDetail('LLM Model Routing', 'Cost telemetry')}</span></td>
              <td><span className="gate-pill" style={{fontSize:"0.55rem",padding:"1px 8px",color:llmRouteStatus === 'Configured' ? '#51d08b' : '#d3a34f'}}>{llmRouteStatus}</span></td>
            </tr>
            <tr>
              <td><div style={{fontSize:"0.6875rem",fontWeight:"600",color:"#c8d4f0"}}>Judge Scoring</div><div className="tiny" style={{color:"#8291be"}}>LLM-as-Judge quality evaluation</div></td>
              <td><span style={{fontSize:"0.6875rem",color:"#51d08b",fontWeight:"600"}}>{liveCard('LLM Model Routing')?.metric.value ?? 'N/A'}</span></td>
              <td><span style={{fontSize:"0.6875rem",color:"#8291be"}}>{llmRouteDetail('LLM Model Routing', 'Fallback')}</span></td>
              <td><span style={{fontSize:"0.6875rem",fontWeight:"600"}}>{llmRouteDetail('LLM Model Routing', 'Cost telemetry')}</span></td>
              <td><span className="gate-pill" style={{fontSize:"0.55rem",padding:"1px 8px",color:llmRouteStatus === 'Configured' ? '#51d08b' : '#d3a34f'}}>{llmRouteStatus}</span></td>
            </tr>
          </tbody>
        </table>
        <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",marginTop:"12px",padding:"10px 12px",background:"rgba(18,28,54,.5)",border:"1px solid rgba(111,135,204,.1)",borderRadius:"8px"}}>
          <div style={{display:"flex",alignItems:"center",gap:"8px"}}>
            <Shield size={13} style={{color:"var(--amber)"}}/>
            <span style={{fontSize:"0.6875rem",color:"#c8d4f0",fontWeight:"600"}}>Cost telemetry</span>
            <span style={{fontSize:"0.6875rem",color:"#8291be"}}>Provider-reported cost</span>
            <span style={{fontSize:"0.6875rem",fontWeight:"600"}}>{llmRouteDetail('LLM Model Routing', 'Cost telemetry')}</span>
          </div>
          <span className="tiny">All listed tasks use the shared server route.</span>
        </div>
      </article>
    </section>
    <div className="section-lbl"><span>Audit, billing &amp; traceability</span></div>
    <section className="dashboard-grid">
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Audit Trail</div><div className="card-sub">{liveCard('Audit Trail')?.metric.value ?? 'N/A'} persisted {currentProjectId ? 'project' : 'workspace'} audit events</div></div>
          <div style={{display: "flex", gap: "6px"}}>
            <button className="ghost" style={{fontSize: "0.625rem"}} disabled title="Datadog audit integration is not connected"><ArrowUpRight size={13}/><span className="btn-label">Datadog unavailable</span></button>
            <button className="ghost" style={{fontSize: "0.625rem"}} disabled title="Complete audit export is not connected"><Download size={13}/><span className="btn-label">Export unavailable</span></button>
          </div>
        </div>
          <div style={{marginTop: "8px"}}>
          {Array.from({ length: 5 }, (_, index) => {
            const detail = auditEventDetails[index];
            const [entityType = 'N/A', action = 'N/A'] = (detail?.value ?? '').split(': ', 2);
            return <div className="audit-entry" key={`audit-event-${index}`}><div className="audit-time">{formatAuditTimestamp(detail?.label)}</div><div><span className="audit-tag">{detail ? entityType : 'N/A'}</span><span style={{color: "#c7d2f2"}}>{detail ? action : 'Audit event · N/A'}</span></div></div>;
          })}
        </div>
        <div style={{display: "grid", gridTemplateColumns: "repeat(4,1fr)", gap: "8px", marginTop: "12px"}}>
          <div className="kpi-item"><div className="kpi-val">{auditCategory('IAM events')}</div><div className="kpi-label">IAM events</div></div>
          <div className="kpi-item"><div className="kpi-val">{auditCategory('Security')}</div><div className="kpi-label">Security</div></div>
          <div className="kpi-item"><div className="kpi-val">{auditCategory('LLM / AI')}</div><div className="kpi-label">LLM / AI</div></div>
          <div className="kpi-item"><div className="kpi-val">{auditCategory('System')}</div><div className="kpi-label">System</div></div>
        </div>
        <div className="line-item" style={{marginTop: "8px"}}><span>SOC 2 Type II</span><span>N/A</span></div>
        <div className="line-item"><span>GDPR</span><span>N/A</span></div>
        <div className="line-item"><span>ISO 27001</span><span>N/A</span></div>
        <button data-api-live-action="true" className="wide-btn" style={{marginTop: "auto"}} onClick={()=>setAuditEvidenceOpen(true)}><Search size={13}/><span className="btn-label">Review recent audit evidence</span></button>
      </article>
      <article className="card span-6">
        <div className="card-head">
          <div><div className="card-title">Usage &amp; Billing</div><div className="card-sub">Measured RI model usage · {usageCard?.metric.label ?? 'provider usage unavailable'}</div></div>
          <span style={{fontSize: "0.625rem", padding: "4px 10px", borderRadius: "99px", background: "rgba(130,145,190,.1)", color: "var(--muted-2)", border: "1px solid rgba(130,145,190,.2)", fontWeight: "700"}}>{usageCard?.metric.value ?? 'N/A'}</span>
        </div>
        <div style={{display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "10px", marginTop: "10px"}}>
          <div className="kpi-item"><div className="kpi-val">{usageDetail('Recorded provider usage events')}</div><div className="kpi-label">Usage records</div></div>
          <div className="kpi-item"><div className="kpi-val">{usageDetail('Input tokens')}</div><div className="kpi-label">Input tokens</div></div>
          <div className="kpi-item"><div className="kpi-val">{usageDetail('Output tokens')}</div><div className="kpi-label">Output tokens</div></div>
        </div>
        <div className="tiny" style={{marginTop: "10px", marginBottom: "6px", color: "#8291be"}}>Provider usage records by workflow · may include failed attempts</div>
        <div className="billing-module-row" style={{display: "flex", justifyContent: "space-between"}}><span>RI Chat</span><span>{usageDetail('RI Chat usage records')}</span></div>
        <div className="billing-module-row" style={{display: "flex", justifyContent: "space-between"}}><span>Requirement analysis</span><span>{usageDetail('RI analysis usage records')}</span></div>
        <div style={{marginTop: "10px"}}>
          <div className="invoice-row"><div><div style={{fontSize: "0.75rem", fontWeight: "600", color: "#c8d4f0"}}>Invoices</div><div className="invoice-date">N/A · billing provider is not connected</div></div><div style={{textAlign: "right"}}><div className="invoice-amount">N/A</div><span className="gate-pill">N/A</span></div></div>
        </div>
        <div className="dual-row">
          <button className="low-btn" disabled><Scroll size={13}/><span className="btn-label">Invoice History unavailable</span></button>
          <button className="wide-btn" disabled><Settings2 size={13}/><span className="btn-label">Billing plan unavailable</span></button>
        </div>
      </article>
      <article className="card span-12">
        <div className="card-head"><div><div className="card-title">Traceability Service Status</div><div className="card-sub" title={traceabilityServiceCard?.description}>{traceabilityServiceCard?.metric.value ?? 'N/A'} · {traceabilityServiceCard?.metric.label ?? 'service status'}</div></div><button className="ghost" style={{fontSize: "0.625rem"}} disabled><Download size={13}/><span className="btn-label">Status unavailable</span></button></div>
        <table className="traceability-table">
          <thead><tr><th>Service</th><th>Owner</th><th>API status</th><th>Last sync</th></tr></thead>
          <tbody>
            <tr><td><div className="req-name">Requirements evidence</div></td><td>Intelligence</td><td>{cardDetail('Traceability Service Status', 'Requirements evidence API status')}</td><td>{cardDetail('Traceability Service Status', 'Requirements evidence Last sync')}</td></tr>
            <tr><td><div className="req-name">Test traceability</div></td><td>Quality</td><td>{cardDetail('Traceability Service Status', 'Test traceability API status')}</td><td>{cardDetail('Traceability Service Status', 'Test traceability Last sync')}</td></tr>
            <tr><td><div className="req-name">Release artifacts</div></td><td>Release</td><td>{cardDetail('Traceability Service Status', 'Release artifacts API status')}</td><td>{cardDetail('Traceability Service Status', 'Release artifacts Last sync')}</td></tr>
          </tbody>
        </table>
        <button className="low-btn" style={{marginTop: "10px"}} disabled><Table size={13}/><span className="btn-label">Service telemetry not connected</span></button>
      </article>
      <article className="card span-12">
        <div className="card-head"><div><div className="card-title">Release Service Health</div><div className="card-sub" title={releaseServiceCard?.description}>{releaseServiceCard?.metric.value ?? 'N/A'} · {releaseServiceCard?.metric.label ?? 'service status'}</div></div><button className="primary" style={{fontSize: "0.625rem"}} disabled><Rocket size={13}/><span className="btn-label">Not connected</span></button></div>
        <div style={{display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: "12px", marginTop: "12px"}}>
          <div>
            <div className="tiny" style={{color: "#8291be", marginBottom: "8px"}}>Build and promotion services</div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'Build status')}</span><span>Build status</span></div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'SBOM service')}</span><span>SBOM service</span></div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'Artifact signing service')}</span><span>Artifact signing service</span></div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'Promotion API')}</span><span>Promotion API</span></div>
          </div>
          <div>
            <div className="tiny" style={{color: "#8291be", marginBottom: "8px"}}>Deployment integrations</div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'Traffic strategy')}</span><span>Traffic strategy</span></div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'Rollback service')}</span><span>Rollback service</span></div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'SLO monitoring')}</span><span>SLO monitoring</span></div>
            <div className="release-stage"><span className="gate-pill" style={{fontSize: "0.625rem"}}>{cardDetail('Release Service Health', 'Feature flag service')}</span><span>Feature flag service</span></div>
          </div>
          <div>
            <div className="tiny" style={{color: "#8291be", marginBottom: "8px"}}>Post-deploy telemetry</div>
            <div className="release-stage"><span className="gate-pill">{cardDetail('Release Service Health', 'SLO')}</span><span>SLO</span></div>
            <div className="release-stage"><span className="gate-pill">{cardDetail('Release Service Health', 'Error rate')}</span><span>Error rate</span></div>
            <div className="release-stage"><span className="gate-pill">{cardDetail('Release Service Health', 'Latency (p99)')}</span><span>Latency (p99)</span></div>
            <div className="release-stage"><span className="gate-pill">{cardDetail('Release Service Health', 'Synthetic checks')}</span><span>Synthetic checks</span></div>
          </div>
        </div>
        <div className="dual-row" style={{marginTop: "12px"}}>
          <button className="low-btn" disabled><GitBranch size={13}/><span className="btn-label">View Pipeline</span></button>
          <button className="low-btn" disabled><Settings2 size={13}/><span className="btn-label">Configure Strategy</span></button>
          <button className="wide-btn" disabled><Eye size={13}/><span className="btn-label">Observability unavailable</span></button>
        </div>
      </article>
    </section>
    {permissionMatrixOpen && permissionRulesValid && <PermissionMatrixDialog rules={permissionRules} onClose={()=>setPermissionMatrixOpen(false)} />}
  </PreviewOnlySurface>
    </>
);
};
