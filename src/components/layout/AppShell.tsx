import React, { useEffect, useRef, useState } from 'react';
import { useScrollbar } from '../../hooks/useScrollbar';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { RIChatPanel } from './RIChatPanel';
import { UnavailableTimelinePanel } from './UnavailableTimelinePanel';
import { PreviewOnlySurface } from '../ui/PreviewOnlySurface';
import { ApiSeedSurface } from '../ui/ApiSeedSurface';
import { useAppStore } from '../../store';
import { LiveDashboardView } from '../../views/LiveDashboardView';
import { DashboardView } from '../../views/DashboardView';
import { IntelligenceView } from '../../views/IntelligenceView';
import { DevelopmentView } from '../../views/DevelopmentView';
import { QualityView } from '../../views/QualityView';
import { ReleaseView } from '../../views/ReleaseView';
import { InsightsView } from '../../views/InsightsView';
import { AdminView } from '../../views/AdminView';
import { ProjectIntegrationsSettingsView } from '../../views/ProjectIntegrationsSettingsView';
import { ProjectLibraryView } from '../../views/ProjectLibraryView';
import './AppShell.css';
import './DemoContentSuppressed.css';
import '../ui/ApiSeedSurface.css';
import { ROLE_ALLOWED_VIEWS } from '../../data/views';
import { getOnboardingWorkspaces } from '../../api/integrations';
import type { RoleId, ViewId } from '../../types';

/** Check if a role has permission to access a specific view */
const hasPermission = (role: RoleId, view: ViewId): boolean => {
  const allowed = ROLE_ALLOWED_VIEWS[role];
  if (!allowed) return false;
  return allowed.includes(view);
};

/** Get the first allowed view for a role, falling back to 'dashboard' */
const getFirstAllowedView = (role: RoleId): ViewId => {
  const allowed = ROLE_ALLOWED_VIEWS[role];
  return allowed?.[0] || 'dashboard';
};

const fixtureCards = (view: React.ReactNode) => (
  <ApiSeedSurface>{view}</ApiSeedSurface>
);

const DashboardSurface: React.FC = () => {
  const [refreshSignal, setRefreshSignal] = useState(0);
  return <><LiveDashboardView onRefresh={() => setRefreshSignal(value => value + 1)} /><ApiSeedSurface refreshSignal={refreshSignal}><DashboardView /></ApiSeedSurface></>;
};

const VIEW_MAP: Record<string, React.ReactNode> = {
  dashboard: <DashboardSurface />,
  intelligence: fixtureCards(<IntelligenceView />),
  development: fixtureCards(<DevelopmentView />),
  quality: fixtureCards(<QualityView />),
  release: fixtureCards(<ReleaseView />),
  insights: fixtureCards(<InsightsView />),
  admin: fixtureCards(<AdminView />),
  projectsettings: <ProjectIntegrationsSettingsView />,
  projectlibrary: <PreviewOnlySurface className="demo-content-cleared"><ProjectLibraryView /></PreviewOnlySurface>,
};

export const AppShell: React.FC = () => {
  const { activeView, baseView, setView, setBaseView, sidebarExpanded, timelineHidden, currentProject, currentProjectId, currentWorkspaceId, currentEnvironment, setEnvironment, userRole, userName, isAuthenticated, navigationRevision } = useAppStore();
  const mainRef = useScrollbar<HTMLElement>();
  const [routeHydrated, setRouteHydrated] = useState(false);
  const [routeError, setRouteError] = useState('');
  const [routeRevision, setRouteRevision] = useState(0);
  const routePending = useRef(false);
  const previousIdentity = useRef(JSON.stringify([isAuthenticated, userName, userRole]));
  const failedNavigation = useRef(0);
  useEffect(() => {
    if (routeError && navigationRevision !== failedNavigation.current) setRouteError('');
  }, [routeError, navigationRevision]);

  useEffect(() => {
    let controller: AbortController | undefined;
    let generation = 0;
    const identity = JSON.stringify([isAuthenticated, userName, userRole]);
    if (previousIdentity.current !== identity) useAppStore.getState().clearApiScope();
    previousIdentity.current = identity;
    const handleHashChange = async () => {
      controller?.abort();
      const request = ++generation;
      const attempt = new AbortController();
      controller = attempt;
      const requestedHash = window.location.hash;
      const preferredWorkspace = useAppStore.getState().currentWorkspaceId;
      routePending.current = true;
      setRouteHydrated(false);
      setRouteError('');
      let lookupRevision: number | undefined;
      try {
        const [path, query = ''] = requestedHash.replace(/^#\/?/, '').split('?');
        const parts = path.split('/');
        const viewSlug = parts[0];
        if (!viewSlug) return;
        if (!VIEW_MAP[viewSlug]) throw new Error('This project link has an unknown view. Select a view and project from the navigation.');
        const suffix = parts[parts.length - 1];
        const nested = parts.length >= 2 && (suffix === 'settings' || suffix === 'library');
        let projectSlug: string;
        try { projectSlug = decodeURIComponent((nested ? parts.slice(1, -1) : parts.slice(1)).join('/')); }
        catch { throw new Error('This project link contains invalid encoding. Select the project from the workspace selector.'); }
        const requestedEnv = new URLSearchParams(query).get('env');
        const envMap = { dev: 'Dev', uat: 'UAT', prod: 'Prod' } as const;
        if (requestedEnv && !Object.hasOwn(envMap, requestedEnv.toLowerCase())) throw new Error('This project link has an unknown environment.');
        if (projectSlug) {
          // A name-only store change clears API IDs; resolve authorized IDs before rendering cards.
          useAppStore.getState().clearApiScope();
          lookupRevision = useAppStore.getState().navigationRevision;
          const { workspaces } = await getOnboardingWorkspaces(attempt.signal);
          if (attempt.signal.aborted || generation !== request || window.location.hash !== requestedHash) return;
          const selected = useAppStore.getState();
          if (selected.navigationRevision !== lookupRevision || selected.currentProjectId || selected.currentWorkspaceId) return;
          const matches = workspaces.flatMap(workspace => workspace.projects.filter(project =>
            [project.id, project.slug, project.name.toLowerCase().replace(/\s+/g, '-')].some(value => value.toLowerCase() === projectSlug.toLowerCase()),
          ).map(project => ({ workspace, project })));
          const preferred = matches.filter(match => match.workspace.id === preferredWorkspace);
          const candidates = preferred.length ? preferred : matches;
          if (!candidates.length) throw new Error('The project was not found in your authorized workspaces. Select it from the workspace selector.');
          if (candidates.length !== 1) throw new Error('This project link matches more than one authorized project. Select its workspace and project explicitly.');
          const { workspace, project } = candidates[0];
          selected.selectApiProject(workspace.id, workspace.name, project.id, project.name);
        } else {
          const params=new URLSearchParams(query),report=params.get('report'),workspaceId=params.get('workspace');
          if(report&&/^[0-9a-f-]{36}$/i.test(report)&&workspaceId){
            useAppStore.getState().clearApiScope();lookupRevision=useAppStore.getState().navigationRevision;
            const {workspaces}=await getOnboardingWorkspaces(attempt.signal);
            if(attempt.signal.aborted||generation!==request||window.location.hash!==requestedHash)return;
            const selected=useAppStore.getState();
            if(selected.navigationRevision!==lookupRevision)return;
            const workspace=workspaces.find(item=>item.id===workspaceId);
            if(!workspace)throw new Error('This report workspace is not available to your account.');
            selected.selectApiWorkspace(workspace.id,workspace.name);
          }
        }
        if (requestedEnv) setEnvironment(envMap[requestedEnv.toLowerCase() as keyof typeof envMap]);
        const requestedView = (nested ? suffix === 'settings' ? 'projectsettings' : 'projectlibrary' : viewSlug) as ViewId;
        if (nested) setBaseView(viewSlug as ViewId);
        setView(hasPermission(userRole, requestedView) ? requestedView : getFirstAllowedView(userRole));
      } catch (error) {
        if (!attempt.signal.aborted && generation === request) {
          if (lookupRevision !== undefined && useAppStore.getState().navigationRevision !== lookupRevision) return;
          useAppStore.getState().clearApiScope();
          failedNavigation.current = useAppStore.getState().navigationRevision;
          setRouteError(error instanceof Error ? error.message : 'Could not resolve this project link.');
        }
      } finally {
        if (!attempt.signal.aborted && generation === request) {
          routePending.current = false;
          setRouteHydrated(true);
        }
      }
    };

    window.addEventListener('hashchange', handleHashChange);
    void handleHashChange();
    return () => { controller?.abort(); generation++; window.removeEventListener('hashchange', handleHashChange); };
  }, [isAuthenticated, userName, userRole, setView, setBaseView, setEnvironment, routeRevision]);

  // Redirect guard: if current view is not allowed for the user's role, navigate to first allowed view
  useEffect(() => {
    if (routePending.current) return;
    if (!hasPermission(userRole, activeView)) {
      const fallback = getFirstAllowedView(userRole);
      if (fallback !== activeView) {
        setView(fallback);
      }
    }
  }, [userRole, activeView, setView, routeHydrated]);

  useEffect(() => {
    if (!routeHydrated || routePending.current || routeError) return;
    const projectSlug = currentProjectId && currentProject && currentProject !== 'All Projects' ? currentProject.toLowerCase().replace(/\s+/g, '-') : null;
    const base = (baseView === 'projectsettings' || baseView === 'projectlibrary') ? 'dashboard' : baseView;
    const newHashPath =
      activeView === 'projectsettings'
        ? projectSlug ? `/${base}/${encodeURIComponent(projectSlug)}/settings` : `/${base}/settings`
        : activeView === 'projectlibrary'
          ? projectSlug ? `/${base}/${encodeURIComponent(projectSlug)}/library` : `/${base}/library`
          : projectSlug ? `/${activeView}/${encodeURIComponent(projectSlug)}` : `/${activeView}`;
    const envQuery = currentEnvironment && currentEnvironment !== 'Dev' ? `?env=${currentEnvironment.toLowerCase()}` : '';
    const params=new URLSearchParams(envQuery.slice(1));
    const [existingPath,existingQuery='']=window.location.hash.replace(/^#/,'').split('?');
    const shared=new URLSearchParams(existingQuery),report=shared.get('report');
    const reportScopeMatches=currentProjectId
      ? existingPath===newHashPath||existingPath===`/insights/${encodeURIComponent(currentProjectId)}`
      : existingPath===newHashPath&&shared.get('workspace')===currentWorkspaceId;
    if(activeView==='insights'&&reportScopeMatches&&report&&/^[0-9a-f-]{36}$/i.test(report)){
      params.set('report',report);if(shared.get('workspace'))params.set('workspace',shared.get('workspace')!);
    }
    const riSession=shared.get('ri_session');
    if(activeView==='intelligence'&&currentProjectId&&riSession&&/^[a-z0-9_-]{1,36}$/i.test(riSession)
      &&(existingPath===newHashPath||existingPath===`/intelligence/${encodeURIComponent(currentProjectId)}`))params.set('ri_session',riSession);
    const newHash = `${newHashPath}${params.size?'?'+params.toString():''}`;
    if (window.location.hash !== `#${newHash}`) history.replaceState(null, '', `#${newHash}`);
  }, [routeHydrated, routeError, activeView, baseView, currentProject, currentProjectId, currentWorkspaceId, currentEnvironment, navigationRevision]);

  const shellClass = [
    'app-shell',
    sidebarExpanded ? 'sidebar-expanded' : '',
    timelineHidden  ? 'timeline-hidden'  : '',
  ].filter(Boolean).join(' ');

  return (
    <div className={shellClass}>
      <Sidebar />
      <RIChatPanel />
      <main className="main-panel chrome scrollable" ref={mainRef}>
        <Topbar />
        <div className="view-content">
          {!routeHydrated ? <p role="status">Resolving authorized project link...</p>
            : routeError ? <div role="alert"><p>{routeError}</p><button type="button" className="low-btn" onClick={() => setRouteRevision(value => value + 1)}>Retry project link</button></div>
              : VIEW_MAP[activeView]}
        </div>
      </main>
      <UnavailableTimelinePanel />
    </div>
  );
};
