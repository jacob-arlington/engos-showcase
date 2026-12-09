import { create } from 'zustand';
import type { ViewId, EnvironmentId, ThemeId, RoleId, OnboardingData, ChatContext } from '../types';
import { ROLE_ALLOWED_VIEWS } from '../data/views';

interface AppState {
  // Authentication
  isAuthenticated: boolean;
  userName: string;
  userRole: RoleId;
  authMode: 'development' | 'oidc';
  authSubject: string | null;
  developmentSignInEnabled: boolean;
  setServerIdentity: (user: { subject: string; name: string; role: RoleId }) => void;
  login: (name: string, role: RoleId) => void;
  logout: () => void;

  // View
  activeView: ViewId;
  navigationRevision: number;
  baseView: ViewId;   // last non-projectsettings/projectlibrary view — used to compose /view/project/settings or /library URLs
  setView: (v: ViewId) => void;
  setBaseView: (v: ViewId) => void;

  // Theme
  theme: ThemeId;
  toggleTheme: () => void;

  // Font
  fontSize: number;
  setFontSize: (n: number) => void;

  // Sidebar
  sidebarExpanded: boolean;
  setSidebarExpanded: (v: boolean) => void;

  // Chat panel
  chatHidden: boolean;
  setChatHidden: (v: boolean) => void;

  // Timeline panel
  timelineHidden: boolean;
  setTimelineHidden: (v: boolean) => void;

  // Workspace / project
  currentWorkspace: string;
  currentWorkspaceId: string | null;
  currentProject: string;
  currentProjectId: string | null;
  currentEnvironment: EnvironmentId;
  setWorkspace: (ws: string) => void;
  setProject: (p: string) => void;
  selectApiWorkspace: (workspaceId: string, workspaceName: string) => void;
  selectApiProject: (workspaceId: string, workspaceName: string, projectId: string, projectName: string) => void;
  clearApiScope: () => void;
  setEnvironment: (env: EnvironmentId) => void;

  // Role (user's actual role from auth — used for view routing, sidebar filtering, card filtering)
  currentRole: RoleId;
  setRole: (r: RoleId) => void;

  // Chat AI hat role (changes the AI persona in chat only, NOT the cards or permissions)
  chatRole: RoleId;
  setChatRole: (r: RoleId) => void;

  /** Check if the user's current role has permission to access a given view */
  canAccessView: (view: ViewId) => boolean;

  /** Get the default view for the user's current role */
  defaultViewForRole: (role?: RoleId) => ViewId;

  // Chat override (used by RI prompt buttons)
  chatOverride: ChatContext | null;
  setChatOverride: (ctx: ChatContext | null) => void;

  // Selected persisted Requirements Intelligence session (loaded from the API).
  riSessionId: string | null;
  riSessionScope: string | null;
  setRiSessionId: (id: string | null) => void;

  // Onboarding
  onboardingDone: boolean;
  onboardingOpen: boolean;
  workspaceJoinOpen: boolean;
  setWorkspaceJoinOpen: (open: boolean) => void;
  onboardingData: OnboardingData;
  setOnboardingDone: (v: boolean) => void;
  setOnboardingOpen: (v: boolean) => void;
  setOnboardingData: (data: Partial<OnboardingData>) => void;
  resetOnboardingData: (data: Partial<OnboardingData>) => void;
}

export const riSessionScopeKey = (state: Pick<AppState, 'userName'|'userRole'|'authSubject'|'authMode'|'isAuthenticated'|'currentWorkspaceId'|'currentProjectId'|'currentProject'|'currentEnvironment'>) =>
  JSON.stringify([state.userName,state.userRole,state.authSubject,state.authMode,state.isAuthenticated,state.currentWorkspaceId,state.currentProjectId,state.currentProject,state.currentEnvironment]);

// Cookie helpers
const getCookie = (name: string) => {
  const raw = document.cookie.split(';').map(c => c.trim()).find(c => c.startsWith(name + '='))?.split('=')[1];
  return raw ? decodeURIComponent(raw) : undefined;
};

const setCookie = (name: string, val: string, days = 365) => {
  document.cookie = `${name}=${encodeURIComponent(val)};path=/;max-age=${days * 86400}`;
};

const deleteCookie = (name: string) => {
  document.cookie = `${name}=;path=/;max-age=0`;
};

const AUTH_USER_KEY = 'engos_auth_user';
const AUTH_ROLE_KEY = 'engos_auth_role';
const AUTH_SUBJECT_KEY = 'engos_identity_subject'; // Cache partition only; never authenticates a request.
const OB_DONE_KEY = 'engos_onboarding_v1_done';
const OB_DATA_KEY = 'engos_onboarding_v1';
const API_SCOPE_KEY = 'engos_api_scope_v1';
const SENSITIVE_ONBOARDING_KEY = /(key|secret|token|password|credential|connection|dbconn|private)/i;

interface SavedApiScope {
  workspaceId: string;
  workspaceName: string;
  projectId: string | null;
  projectName: string;
}

const routeKey = (value: string) => value.trim().toLocaleLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

const loadApiScope = (): SavedApiScope | null => {
  try {
    const raw = getCookie(API_SCOPE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SavedApiScope>;
    if (typeof parsed.workspaceId !== 'string' || !parsed.workspaceId || typeof parsed.workspaceName !== 'string') return null;
    if (parsed.projectId !== null && parsed.projectId !== undefined && typeof parsed.projectId !== 'string') return null;
    if (typeof parsed.projectName !== 'string') return null;
    return {
      workspaceId: parsed.workspaceId,
      workspaceName: parsed.workspaceName,
      projectId: typeof parsed.projectId === 'string' && parsed.projectId ? parsed.projectId : null,
      projectName: parsed.projectName,
    };
  } catch {
    deleteCookie(API_SCOPE_KEY);
    return null;
  }
};

const saveApiScope = (scope: SavedApiScope | null) => {
  if (!scope) {
    deleteCookie(API_SCOPE_KEY);
    return;
  }
  setCookie(API_SCOPE_KEY, JSON.stringify(scope));
};

const publicOnboardingData = (data: Record<string, unknown>): OnboardingData =>
  Object.fromEntries(Object.entries(data).filter(([key]) => !SENSITIVE_ONBOARDING_KEY.test(key))) as OnboardingData;

const loadAuthUser = (): { name: string; role: RoleId } | null => {
  try {
    const name = getCookie(AUTH_USER_KEY);
    const role = getCookie(AUTH_ROLE_KEY);
    if (name && role) return { name, role: role as RoleId };
  } catch { /* cookie read failure */ }
  return null;
};

const loadObData = (): OnboardingData => {
  try {
    const s = getCookie(OB_DATA_KEY);
    if (s) {
      const parsed = JSON.parse(s) as Record<string, unknown>;
      const safe = publicOnboardingData(parsed);
      if (JSON.stringify(safe) !== JSON.stringify(parsed)) {
        setCookie(OB_DATA_KEY, JSON.stringify(safe));
      }
      return safe;
    }
  } catch {
    deleteCookie(OB_DATA_KEY);
  }
  return {};
};

export const useAppStore = create<AppState>((set, get) => {
  const auth = loadAuthUser();
  const apiScope = loadApiScope();
  return {
  // Auth
  isAuthenticated: !!auth,
  userName: auth?.name || '',
  userRole: auth?.role || 'Stakeholder',
  authMode: 'development',
  authSubject: getCookie(AUTH_SUBJECT_KEY) || null,
  developmentSignInEnabled: false,
  setServerIdentity: (user) => {
    const previous = get();
    if (previous.authMode === 'oidc' && previous.authSubject === user.subject
      && previous.userRole === user.role && previous.userName === user.name) return;
    const changed = previous.authMode === 'oidc' ? previous.authSubject !== user.subject : getCookie(AUTH_SUBJECT_KEY) !== user.subject;
    if (changed) get().logout();
    setCookie(AUTH_SUBJECT_KEY, user.subject);
    deleteCookie(AUTH_USER_KEY);
    deleteCookie(AUTH_ROLE_KEY);
    set({ isAuthenticated: true, authMode: 'oidc', authSubject: user.subject, userName: user.name,
      userRole: user.role, currentRole: user.role, chatRole: user.role, chatOverride: null, riSessionId: null, riSessionScope: null,
      sidebarExpanded: user.role === 'Admin' || user.role === 'Super Admin' });
  },
  login: (name: string, role: RoleId) => {
    deleteCookie(AUTH_SUBJECT_KEY);
    setCookie(AUTH_USER_KEY, name);
    setCookie(AUTH_ROLE_KEY, role);
    set({ isAuthenticated: true, authMode: 'development', authSubject: null, userName: name, userRole: role, currentRole: role, chatRole: role, chatOverride: null, riSessionId: null, riSessionScope: null, sidebarExpanded: role === 'Admin' || role === 'Super Admin' });
  },
  logout: () => {
    deleteCookie(AUTH_USER_KEY);
    deleteCookie(AUTH_ROLE_KEY);
    deleteCookie(AUTH_SUBJECT_KEY);
    deleteCookie(OB_DONE_KEY);
    deleteCookie(OB_DATA_KEY);
    deleteCookie(API_SCOPE_KEY);
    set({ isAuthenticated: false, authMode: 'development', authSubject: null, userName: '', userRole: 'Stakeholder', currentRole: 'Stakeholder', chatRole: 'Stakeholder', chatOverride: null, riSessionId: null, riSessionScope: null, sidebarExpanded: false, onboardingDone: false, onboardingOpen: false, workspaceJoinOpen: false, onboardingData: {}, currentWorkspace: '', currentWorkspaceId: null, currentProject: '', currentProjectId: null });
  },

  activeView: 'dashboard',
  navigationRevision: 0,
  baseView: 'dashboard',
  setView: (v) => {
    const navigationRevision = get().navigationRevision + 1;
    if (v !== 'projectsettings' && v !== 'projectlibrary') {
      set({ activeView: v, baseView: v, chatOverride: null, navigationRevision });
    } else {
      set({ activeView: v, chatOverride: null, navigationRevision });
    }
  },
  setBaseView: (v) => set({ baseView: v }),

  theme: 'dark',
  toggleTheme: () => {
    const next = get().theme === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    set({ theme: next });
  },

  fontSize: 0,
  setFontSize: (n) => {
    const clamped = Math.max(0, Math.min(4, n));
    document.documentElement.setAttribute('data-fsize', String(clamped));
    set({ fontSize: clamped });
  },

  sidebarExpanded: auth?.role === 'Admin' || auth?.role === 'Super Admin',
  setSidebarExpanded: (v) => set({ sidebarExpanded: v }),

  chatHidden: false,
  setChatHidden: (v) => set({ chatHidden: v }),

  timelineHidden: true,
  setTimelineHidden: (v) => set({ timelineHidden: v }),

  currentWorkspace: apiScope?.workspaceName ?? '',
  currentWorkspaceId: apiScope?.workspaceId ?? null,
  currentProject: apiScope?.projectName ?? '',
  currentProjectId: apiScope?.projectId ?? null,
  currentEnvironment: 'Dev',
  setWorkspace: (ws) => {
    const state = get();
    if (state.currentWorkspaceId && routeKey(state.currentWorkspace) === routeKey(ws)) {
      const scope = { workspaceId: state.currentWorkspaceId, workspaceName: ws, projectId: null, projectName: 'All Projects' };
      saveApiScope(scope);
      set({ currentWorkspace: ws, currentWorkspaceId: scope.workspaceId, currentProject: 'All Projects', currentProjectId: null });
      return;
    }
    saveApiScope(null);
    set({ currentWorkspace: ws, currentWorkspaceId: null, currentProject: '', currentProjectId: null });
  },
  setProject: (p) => {
    const state = get();
    if (state.currentProjectId && routeKey(state.currentProject) === routeKey(p)) return;
    if (p === 'All Projects' && state.currentWorkspaceId) {
      const scope = { workspaceId: state.currentWorkspaceId, workspaceName: state.currentWorkspace, projectId: null, projectName: p };
      saveApiScope(scope);
      set({ currentProject: p, currentProjectId: null });
      return;
    }
    saveApiScope(null);
    set({ currentWorkspace: '', currentWorkspaceId: null, currentProject: p, currentProjectId: null });
  },
  selectApiWorkspace: (workspaceId, workspaceName) => {
    const scope = { workspaceId, workspaceName, projectId: null, projectName: 'All Projects' };
    saveApiScope(scope);
    set({ currentWorkspace: workspaceName, currentWorkspaceId: workspaceId, currentProject: 'All Projects', currentProjectId: null, riSessionId: null, riSessionScope: null, navigationRevision: get().navigationRevision + 1 });
  },
  selectApiProject: (workspaceId, workspaceName, projectId, projectName) => {
    const scope = { workspaceId, workspaceName, projectId, projectName };
    saveApiScope(scope);
    set({ currentWorkspace: workspaceName, currentWorkspaceId: workspaceId, currentProject: projectName, currentProjectId: projectId,
      ...(get().currentProjectId !== projectId || get().currentWorkspaceId !== workspaceId ? { riSessionId: null, riSessionScope: null } : {}), navigationRevision: get().navigationRevision + 1 });
  },
  clearApiScope: () => {
    saveApiScope(null);
    set({ currentWorkspace: '', currentWorkspaceId: null, currentProject: '', currentProjectId: null, riSessionId: null, riSessionScope: null, navigationRevision: get().navigationRevision + 1 });
  },
  setEnvironment: (env) => set({ currentEnvironment: env, navigationRevision: get().navigationRevision + 1 }),

  currentRole: auth?.role || 'Developer',
  setRole: (r) => set({ currentRole: r }),

  chatRole: auth?.role || 'Developer',
  setChatRole: (r) => set({ chatRole: r }),

  chatOverride: null,
  setChatOverride: (ctx) => set({ chatOverride: ctx }),

  riSessionId: null,
  riSessionScope: null,
  setRiSessionId: (id) => set({ riSessionId: id, riSessionScope: id ? riSessionScopeKey(get()) : null }),

  canAccessView: (view: ViewId) => {
    const role = get().currentRole;
    const allowed = ROLE_ALLOWED_VIEWS[role];
    return allowed ? allowed.includes(view) : false;
  },

  /** Get the default view for a role (defaults to 'dashboard') */
  defaultViewForRole: (role?: RoleId) => {
    const r = role || get().currentRole;
    const map: Partial<Record<RoleId, ViewId>> = {
      'BA / PO': 'intelligence',
      'SDET':    'quality',
      'QA Engineer': 'quality',
      'QA Lead': 'quality',
      'Release Manager': 'release',
      'Eng Manager': 'insights',
      'Stakeholder': 'insights',
      'Admin': 'admin',
      'Super Admin': 'admin',
      'DevSecOps': 'quality',
    };
    return map[r] || 'dashboard';
  },

  onboardingDone: !!getCookie(OB_DONE_KEY),
  // The authorized workspace catalog decides whether first-run setup is needed.
  onboardingOpen: false,
  workspaceJoinOpen: false,
  setWorkspaceJoinOpen: (open) => set({ workspaceJoinOpen: open, ...(open ? { onboardingOpen: false } : {}) }),
  onboardingData: loadObData(),

  setOnboardingDone: (v) => {
    if (v) setCookie(OB_DONE_KEY, '1');
    set({ onboardingDone: v, onboardingOpen: !v });
  },
  setOnboardingOpen: (v) => set({ onboardingOpen: v }),
  setOnboardingData: (data) => {
    const next = { ...get().onboardingData, ...data };
    setCookie(OB_DATA_KEY, JSON.stringify(publicOnboardingData(next)));
    set({ onboardingData: next });
  },
  resetOnboardingData: (data) => {
    const next = publicOnboardingData(data as Record<string, unknown>);
    setCookie(OB_DATA_KEY, JSON.stringify(next));
    set({ onboardingData: next });
  },
  };
});
