export type ViewId = 'dashboard' | 'intelligence' | 'development' | 'quality' | 'release' | 'insights' | 'admin' | 'projectsettings' | 'projectlibrary';
export type EnvironmentId = 'Dev' | 'UAT' | 'Prod';
export type ThemeId = 'dark' | 'light';
export type RoleId = 'Developer' | 'BA / PO' | 'QA Engineer' | 'QA Lead' | 'Release Manager' | 'Eng Manager' | 'Stakeholder' | 'Admin' | 'Super Admin' | 'SDET' | 'DevSecOps';

export interface ChatContext {
  pills: string[];
  messages: Array<{ role: 'user' | 'bot'; text: string }>;
  placeholder: string;
  quickPrompts?: string[];
}

export interface ViewConfig {
  id: ViewId;
  title: string;
  chatId: string;
  placeholder: string;
  role?: RoleId;
  icon: string;
}

export interface Workspace {
  id: string;
  name: string;
  meta: string;
}

export interface Project {
  name: string;
  meta: string;
  badge?: string;
}

export interface NotificationItem {
  id: string;
  text: string;
  meta: string;
  time: string;
  unread: boolean;
  dotColor?: string;
}

// ── Project-specific BA Card Types ──

export interface ProjectCardAction {
  label: string;
  icon: string; // lucide icon name
  onClick?: string; // key for handler mapping
}

export interface ProjectCard {
  id: string;
  title: string;
  subtitle: string;
  icon: string; // lucide icon name
  iconColor?: string; // CSS color class like 'accent-blue'
  span?: number; // grid span, default 4
  metric?: { value: string; label: string; color?: string };
  description?: string;
  statusLine?: string;
  highlightBox?: { text: string; color: 'amber' | 'green' | 'red' | 'blue' };
  actions?: ProjectCardAction[];
  extraRows?: Array<{ label: string; value: string }>;
}

export interface ProjectCardSection {
  id: string;
  title?: string;
  cards: ProjectCard[];
}

export interface ProjectCardSet {
  projectName: string;
  sections: ProjectCardSection[];
}

export interface OnboardingData {
  workspaceName?: string;
  backendWorkspaceId?: string;
  backendProjectId?: string;
  projectName?: string;
  projectDesc?: string;
  sector?: string;
  sprintCadence?: string;
  dbConn?: string;
  customKey?: string;
  privacyMode?: string;
  aiModel?: string;
  aiModelKeys?: Record<string, Record<string, string>>;
  compliance?: string[];
  complianceControlMappings?: Array<{
    framework: string;
    controlId: string;
    title: string;
    evidenceSource: string;
  }>;
  licensePolicy?: {
    mode?: 'allowlist' | 'denylist';
    allow?: string[];
    deny?: string[];
  } | null;
  dataTypes?: string[];
  jurisdiction?: string;
  auditRequired?: string;
  jiraConnected?: boolean;
  jiraProject?: string;
  jiraBoard?: string;
  jiraSprints?: string[];
  jiraSyncMode?: string;
  adoConnected?: boolean;
  slackConnected?: boolean;
  slackChannels?: string[];
  teamsConnected?: boolean;
  gmailConnected?: boolean;
  zoomConnected?: boolean;
  githubConnected?: boolean;
  githubBranch?: string;
  figmaConnected?: boolean;
  figmaProjects?: string[];
  techStack?: string[];
  members?: Array<{ email: string; role: string }>;
  uatAssign?: string[];
  reportRecipients?: string;
  aiStyle?: string;
  aiStrictness?: string;
  testFrameworks?: string[];
  cloudProvider?: string;
  environments?: string[];
  cicd?: string[];
  containers?: string[];
  awsConnected?: boolean;
  gcpConnected?: boolean;
  azureConnected?: boolean;
  [key: string]: unknown;
}
