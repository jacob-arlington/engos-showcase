import type { ViewConfig, RoleId, ViewId } from '../types';

export const VIEWS: ViewConfig[] = [
  { id: 'dashboard',    title: 'My Dashboard',             chatId: 'chat-dashboard',    placeholder: 'Ask about AC coverage, Dev Brief, PR impact...',                role: 'Developer',       icon: 'layout-dashboard' },
  { id: 'intelligence', title: 'Intelligence & Evidence',  chatId: 'chat-intelligence', placeholder: 'Type a change request or ask about requirements...',            role: 'BA / PO',         icon: 'brain-circuit' },
  { id: 'development',  title: 'Development',              chatId: 'chat-development',  placeholder: 'Ask about gate status, agent sessions, or PR readiness...',     role: 'Developer',       icon: 'code-2' },
  { id: 'quality',      title: 'Quality & Security',       chatId: 'chat-quality',      placeholder: 'Ask about release readiness, test coverage, or compliance...',  role: 'QA Engineer',     icon: 'shield-check' },
  { id: 'release',      title: 'Release & Deployment',     chatId: 'chat-release',      placeholder: 'Ask about promotions, gate status, or rollback plans...',       role: 'Release Manager', icon: 'rocket' },
  { id: 'insights',     title: 'Insights & Command',       chatId: 'chat-insights',     placeholder: 'Ask about SDLC velocity, ROI, cost optimisation, or risks...',  role: 'Eng Manager',     icon: 'bar-chart-2' },
  { id: 'admin',        title: 'Admin',                    chatId: 'chat-admin',        placeholder: 'Ask about workspace, security, billing, or integrations...',    role: 'Admin',           icon: 'settings-2' },
];

export const WORKSPACES = [
  { id: 'sq',       name: 'Acme Corp',   meta: 'N/A active projects' },
  { id: 'energex', name: 'Energex Digital', meta: 'N/A active projects' },
];

export const PROJECTS: Record<string, Array<{ name: string; meta: string; badge?: string }>> = {
  sq: [
    { name: 'All Projects',       meta: 'Portfolio overview',     badge: 'Default' },
    { name: 'FlowLine',           meta: 'N/A · sprint metrics unavailable' },
    { name: 'InsightEdge Engine',    meta: 'N/A · sprint metrics unavailable' },
    { name: 'SQ Talent Portal',   meta: 'N/A · project status unavailable' },
    { name: 'WorkNest',            meta: 'N/A · sprint metrics unavailable' },
  ],
  energex: [
    { name: 'All Projects',    meta: 'Portfolio overview',    badge: 'Default' },
    { name: 'GovGrants Portal',     meta: 'N/A · sprint metrics unavailable' },
    { name: 'ERP Upgrade Q2',  meta: 'N/A · sprint metrics unavailable' },
  ],
};

export const ROLES = ['Developer', 'BA / PO', 'QA Engineer', 'QA Lead', 'SDET', 'Release Manager', 'DevSecOps', 'Eng Manager', 'Stakeholder', 'Admin', 'Super Admin'] as const;

/** Default advisory role for a side-menu view; the picker may override it until navigation. */
export const chatRoleForView = (view: ViewId, userRole: RoleId): RoleId => {
  if (view === 'dashboard') return userRole;
  if (view === 'admin' && userRole === 'Super Admin') return userRole;
  if (view === 'quality' && (userRole === 'QA Lead' || userRole === 'SDET' || userRole === 'DevSecOps')) return userRole;
  if (view === 'insights' && userRole === 'Stakeholder') return userRole;
  return VIEWS.find(item => item.id === view)?.role ?? userRole;
};

export const ROLE_COLORS: Record<string, string> = {
  'Developer':       '#51d08b',
  'BA / PO':         '#6f92ff',
  'QA Engineer':     '#9279ff',
  'QA Lead':         '#b196ff',
  'SDET':            '#38bdf8',
  'Release Manager': '#d3a34f',
  'DevSecOps':       '#f97316',
  'Eng Manager':     '#e56c73',
  'Stakeholder':     '#8291be',
  'Admin':           '#f472b6',
  'Super Admin':     '#fb7185',
};

export const ROLE_ALLOWED_VIEWS: Record<RoleId, ViewId[]> = {
  'BA / PO':          ['dashboard', 'intelligence', 'projectsettings', 'projectlibrary'],
  'Developer':        ['dashboard', 'development', 'projectsettings', 'projectlibrary'],
  'QA Engineer':      ['dashboard', 'quality', 'projectsettings', 'projectlibrary'],
  'QA Lead':          ['dashboard', 'quality', 'projectsettings', 'projectlibrary'],
  'SDET':             ['dashboard', 'quality', 'projectsettings', 'projectlibrary'],
  'Release Manager':  ['dashboard', 'release', 'projectsettings', 'projectlibrary'],
  'DevSecOps':        ['dashboard', 'quality', 'release', 'projectsettings', 'projectlibrary'],
  'Eng Manager':      ['dashboard', 'insights', 'projectsettings', 'projectlibrary'],
  'Stakeholder':      ['dashboard', 'insights', 'projectsettings', 'projectlibrary'],
  'Admin':            ['dashboard', 'intelligence', 'development', 'quality', 'release', 'insights', 'admin', 'projectsettings', 'projectlibrary'],
  'Super Admin':      ['dashboard', 'intelligence', 'development', 'quality', 'release', 'insights', 'admin', 'projectsettings', 'projectlibrary'],
};

/** Maps each role to their primary SDLC stage */
export const ROLE_SDL_STAGE: Record<RoleId, string> = {
  'Developer':       'Development',
  'BA / PO':         'Requirements',
  'QA Engineer':     'Quality',
  'QA Lead':         'Quality',
  'SDET':            'Quality',
  'Release Manager': 'Release & Deployment',
  'DevSecOps':       'Security & Compliance',
  'Eng Manager':     'Oversight',
  'Stakeholder':     'Oversight',
  'Admin':           'Administration',
  'Super Admin':     'Platform Administration',
};
