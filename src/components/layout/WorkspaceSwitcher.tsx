import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { getOnboardingWorkspaces, type OnboardingWorkspaceOption } from '../../api/integrations';
import { useAppStore } from '../../store';
import { useScrollbar } from '../../hooks/useScrollbar';
import './WorkspaceSwitcher.css';
import { NewProjectDialog } from '../admin/NewProjectDialog';

export const WorkspaceSwitcher: React.FC = () => {
  const {
    currentWorkspace,
    currentWorkspaceId,
    currentProject,
    currentProjectId,
    isAuthenticated,
    userName,
    userRole,
    onboardingDone,
    onboardingOpen,
    onboardingData,
    selectApiWorkspace,
    selectApiProject,
    clearApiScope,
    setOnboardingOpen,
    setOnboardingDone,
  } = useAppStore();
  const [open, setOpen] = useState(false);
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [newWorkspaceOpen, setNewWorkspaceOpen] = useState(false);
  const [workspaces, setWorkspaces] = useState<OnboardingWorkspaceOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [loadedCatalogKey, setLoadedCatalogKey] = useState('');
  const ref = useRef<HTMLDivElement>(null);
  const emptyWorkspacePromptKey = useRef('');
  const dropdownRef = useScrollbar<HTMLDivElement>();
  const onboardingProjectId = typeof onboardingData.backendProjectId === 'string' ? onboardingData.backendProjectId : '';
  const catalogKey = `${isAuthenticated}\u001f${userName}\u001f${userRole}\u001f${onboardingProjectId}\u001f${currentWorkspaceId}\u001f${currentProjectId}`;
  const selectedWorkspace = workspaces.find((workspace) => workspace.id === currentWorkspaceId) ?? null;
  const canCreateWorkspace = ['admin', 'administrator'].includes(userRole.trim().toLocaleLowerCase());

  useEffect(() => {
    const handleOutsideClick = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  useEffect(() => {
    if (!isAuthenticated) {
      setWorkspaces([]);
      setLoading(false);
      setLoadError('');
      setLoadedCatalogKey(catalogKey);
      return;
    }

    let active = true;
    setLoading(true);
    setLoadError('');
    getOnboardingWorkspaces().then(({ workspaces: savedWorkspaces }) => {
      if (active) {
        setWorkspaces(savedWorkspaces);
        setLoadedCatalogKey(catalogKey);
      }
    }).catch(() => {
      if (active) {
        setWorkspaces([]);
        setLoadError('Saved workspaces are unavailable from the API.');
        setLoadedCatalogKey(catalogKey);
      }
    }).finally(() => {
      if (active) setLoading(false);
    });

    return () => { active = false; };
  }, [catalogKey]);

  useEffect(() => {
    if (
      !isAuthenticated
      || loadedCatalogKey !== catalogKey
      || loading
      || loadError
    ) return;

    if (workspaces.length > 0) {
      if (!onboardingDone && !onboardingOpen) setOnboardingDone(true);
      return;
    }
    if ((onboardingDone && !canCreateWorkspace) || emptyWorkspacePromptKey.current === catalogKey) return;

    // New accounts need setup only after a confirmed empty catalog. A legacy
    // completion cookie must not strand an Admin without a persisted workspace.
    emptyWorkspacePromptKey.current = catalogKey;
    setOnboardingOpen(true);
  }, [
    isAuthenticated,
    canCreateWorkspace,
    onboardingDone,
    onboardingOpen,
    loadedCatalogKey,
    catalogKey,
    loading,
    loadError,
    workspaces.length,
    setOnboardingOpen,
    setOnboardingDone,
  ]);

  useEffect(() => {
    if (loadedCatalogKey !== catalogKey || loading || loadError) return;

    if (currentProjectId) {
      const workspace = workspaces.find((item) => item.id === currentWorkspaceId);
      const project = workspace?.projects.find((item) => item.id === currentProjectId);
      if (!workspace || !project) {
        clearApiScope();
      } else if (currentProject !== project.name || currentWorkspace !== workspace.name) {
        selectApiProject(workspace.id, workspace.name, project.id, project.name);
      }
      return;
    }

    if (currentWorkspaceId) {
      const workspace = workspaces.find((item) => item.id === currentWorkspaceId);
      if (!workspace || currentProject !== 'All Projects') {
        clearApiScope();
      } else if (currentWorkspace !== workspace.name) {
        selectApiWorkspace(workspace.id, workspace.name);
      }
      return;
    }

    // A cleared or invalid API scope must not leave a legacy project label in
    // the header. Otherwise cards look project-scoped while the API receives
    // no authorized project/workspace IDs and correctly returns N/A.
    if (currentWorkspace || currentProject) {
      clearApiScope();
    }
  }, [
    loading,
    loadError,
    loadedCatalogKey,
    catalogKey,
    workspaces,
    currentWorkspace,
    currentWorkspaceId,
    currentProject,
    currentProjectId,
    selectApiWorkspace,
    selectApiProject,
    clearApiScope,
  ]);

  const openNewWorkspace = (event: React.MouseEvent<HTMLButtonElement>) => {
    event.stopPropagation();
    setOpen(false);
    setNewWorkspaceOpen(true);
  };

  const openNewProject = (event: React.MouseEvent<HTMLButtonElement>) => {
    event.stopPropagation();
    setOpen(false);
    setNewProjectOpen(true);
  };

  const selectWorkspace = (workspace: OnboardingWorkspaceOption) => {
    selectApiWorkspace(workspace.id, workspace.name);
    setOpen(false);
  };

  const selectProject = (workspace: OnboardingWorkspaceOption, project: OnboardingWorkspaceOption['projects'][number]) => {
    selectApiProject(workspace.id, workspace.name, project.id, project.name);
    setOpen(false);
  };

  return (
    <><div className="ws-switcher" ref={ref}>
      <button className="ws-btn" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="ws-workspace">{currentWorkspace || 'Select workspace'}</span>
        <span className="ws-sep">/</span>
        <span className="ws-project">{currentProject || 'Select project'}</span>
        <ChevronDown size={13} style={{ color: 'var(--muted-2)' }} />
      </button>

      {open && (
        <div className="ws-dropdown open scrollable" ref={dropdownRef}>
          <div className="ws-drop-label row-between">
            Workspaces
            <button className="ws-new-btn" aria-label="Create workspace" disabled={!isAuthenticated} onClick={openNewWorkspace}>+ New</button>
          </div>
          <button className="ws-item" onClick={() => { setOpen(false); useAppStore.getState().setWorkspaceJoinOpen(true); }}>Join workspace</button>
          {loading && <div className="ws-item" role="status">Loading authorized workspaces…</div>}
          {!loading && loadError && <div className="ws-item" role="status">{loadError}</div>}
          {!loading && !loadError && workspaces.length === 0 && (
            <div className="ws-item" role="status">No saved workspaces. Choose Create workspace to make your own, or join an existing one.</div>
          )}
          {!loading && !loadError && workspaces.map((workspace) => (
            <div
              key={workspace.id}
              className={`ws-item ${workspace.id === currentWorkspaceId ? 'selected' : ''}`}
              onClick={() => selectWorkspace(workspace)}
              role="button"
              tabIndex={0}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') selectWorkspace(workspace);
              }}
            >
              <div>
                <div className="ws-item-name">{workspace.name}</div>
                <div className="ws-item-meta">{workspace.projects.length} saved {workspace.projects.length === 1 ? 'project' : 'projects'}</div>
              </div>
              <div className="ws-dot" />
            </div>
          ))}

          <div className="ws-drop-divider" />

          <div className="ws-drop-label row-between">
            Projects
            <button className="ws-new-btn" aria-label="Create project" disabled={loading||selectedWorkspace?.can_manage_projects!==true} onClick={openNewProject}>+ New</button>
          </div>
          {!selectedWorkspace && !loading && !loadError && (
            <div className="ws-item" role="status">Select an authorized workspace to list its projects.</div>
          )}
          {selectedWorkspace && (
            <>
              <div
                className={`ws-item ${!currentProjectId && currentProject === 'All Projects' ? 'selected' : ''}`}
                onClick={() => selectWorkspace(selectedWorkspace)}
                role="button"
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') selectWorkspace(selectedWorkspace);
                }}
              >
                <div>
                  <div className="ws-item-name">All Projects</div>
                  <div className="ws-item-meta">Authorized workspace data</div>
                </div>
              </div>
              {selectedWorkspace.projects.map((project) => (
                <div
                  key={project.id}
                  className={`ws-item ${project.id === currentProjectId ? 'selected' : ''}`}
                  onClick={() => selectProject(selectedWorkspace, project)}
                  style={{ marginTop: 3 }}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') selectProject(selectedWorkspace, project);
                  }}
                >
                  <div>
                    <div className="ws-item-name">{project.name}</div>
                    <div className="ws-item-meta">Onboarded API project</div>
                  </div>
                </div>
              ))}
              {selectedWorkspace.projects.length === 0 && (
                <div className="ws-item" role="status">No projects saved in this workspace yet.</div>
              )}
            </>
          )}
        </div>
      )}
    </div>{newProjectOpen&&<NewProjectDialog onClose={()=>setNewProjectOpen(false)}/>}{newWorkspaceOpen&&<NewProjectDialog createWorkspace onClose={()=>setNewWorkspaceOpen(false)}/>}</>
  );
};
