import React, { useState, useCallback, useRef, useMemo } from 'react';
import { ArrowRight, ArrowLeft, Unplug } from 'lucide-react';
import { useAppStore } from '../../store';
import { getProjectCardReadiness, type ProjectCardReadinessReport } from '../../api/cards';
import { getIntegrationSyncState } from '../../api/integrationSyncState';
import { completeGitHubAppPopup } from '../../api/integrationOAuthPopup';
import { PRODUCT_CARD_TITLES } from '../../data/cardTitleCatalog';
import {
  getOnboardingWorkspaces,
  getProjectRequirementOptions,
  getProjectKpis,
  getProjectEvidence,
  getProjectIntegrations,
  getIntegrationCatalog,
  disconnectProjectIntegration,
  createProjectEvidenceLink,
  createProjectProviderEvidenceLink,
  deleteProjectEvidenceLink,
  deleteProjectProviderEvidenceLink,
  reviewProjectEvidenceLink,
  reviewProjectProviderEvidenceLink,
  saveOnboardingProject,
  saveProjectKpis,
  uploadProjectEvidence,
  type EvidenceFormat,
  type EvidenceReviewDecision,
  type EvidenceRelationType,
  type IntegrationConnection,
  type IntegrationProvider,
  type OnboardingWorkspaceOption,
  type ProjectEvidenceArtifact,
  type ProjectEvidenceLink,
  type ProjectProviderEvidenceInventory,
  type ProjectProviderEvidenceRecord,
  type ProjectRequirementOption,
  type ProjectKPIDefinition,
  type ProjectKPISourceOption,
} from '../../api/integrations';
import {
  getProjectReleaseGatePolicies,
  saveProjectReleaseGatePolicies,
  type ReleaseGatePolicy,
} from '../../api/releaseGovernance';
import { IntegrationConnectDialog } from './IntegrationConnectDialog';
import CustomSelect from '../ui/CustomSelect';
import { ServerModelRoute } from '../ui/ServerModelRoute';
import './Onboarding.css';

const STEPS = [
  'Project Identity',
  'Connections',
  'Evidence Upload',
  'Compliance & Regulatory',
  'Connect Jira / ADO',
  'Communication Channels',
  'Codebase & Integrations',
  'Deployment & Infrastructure',
  'Team & Stakeholders',
  'AI Preferences',
  'Project KPI Targets',
  "You're ready",
];

const SKIPPABLE = new Set([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
const PROVIDER_BY_ONBOARDING_KEY: Record<string, string> = {
  jira: 'jira', ado: 'azure_devops', github: 'github', figma: 'figma',
  slack: 'slack', teams: 'microsoft_teams', gmail: 'gmail', outlook: 'outlook',
  zoom: 'zoom', meet: 'google_meet', aws: 'aws', gcp: 'gcp', azure: 'azure',
};
const ONBOARDING_KEY_BY_PROVIDER: Record<string, string> = {
  jira: 'jira', azure_devops: 'ado', github: 'github', figma: 'figma',
  slack: 'slack', microsoft_teams: 'teams', gmail: 'gmail', outlook: 'outlook',
  zoom: 'zoom', google_meet: 'meet', aws: 'aws', gcp: 'gcp', azure: 'azure',
};

type ObData = Record<string, unknown>;
type EvidenceFileItem = {
  id: string;
  name: string;
  format: EvidenceFormat;
  status: 'uploading' | 'saved' | 'error';
  summary?: Record<string, unknown>;
  links?: ProjectEvidenceLink[];
  duplicate?: boolean;
  error?: string;
};

const EVIDENCE_FORMAT_LABELS: Record<EvidenceFormat, string> = {
  junit: 'JUnit test results',
  cucumber_messages: 'Cucumber Messages execution (NDJSON)',
  cobertura: 'Cobertura coverage',
  lcov: 'LCOV coverage',
  sarif: 'SARIF security scan',
  cyclonedx: 'CycloneDX SBOM',
  spdx: 'SPDX SBOM',
};

const TEST_FRAMEWORK_LANGUAGE_OPTIONS: Record<string, string[]> = {
  Jest: ['JavaScript', 'TypeScript'],
  Pytest: ['Python'],
  Playwright: ['JavaScript', 'TypeScript', 'Python', 'Java', 'C#'],
  Cypress: ['JavaScript', 'TypeScript'],
  Mocha: ['JavaScript', 'TypeScript'],
  JUnit: ['Java'],
  Selenium: ['JavaScript', 'TypeScript', 'Python', 'Java', 'C#'],
  Vitest: ['JavaScript', 'TypeScript'],
  K6: ['JavaScript'],
  Postman: ['JavaScript'],
  None: [],
};

const summarizeEvidence = (artifact: ProjectEvidenceArtifact | EvidenceFileItem): string => {
  const summary = artifact.summary;
  if (!summary) return '';
  if (artifact.format === 'junit') return `${summary.tests ?? 0} tests · ${summary.failures ?? 0} failures · ${summary.errors ?? 0} errors`;
  if (artifact.format === 'cucumber_messages') return `${summary.passed_scenarios ?? 0}/${summary.scenario_count ?? 0} scenarios passed · ${summary.failed_scenarios ?? 0} failed · run ${summary.run_success === true ? 'passed' : 'failed'}`;
  if (artifact.format === 'cobertura' || artifact.format === 'lcov') return `${summary.line_coverage_percent ?? 'N/A'}% line coverage · ${summary.covered_lines ?? 0}/${summary.total_lines ?? 0} lines`;
  if (artifact.format === 'sarif') return `${summary.findings_total ?? 0} findings · ${summary.suppressed_findings ?? 0} suppressed`;
  return `${summary.component_count ?? 0} components · ${summary.license_count ?? 0} licenses`;
};

const formatSyncTimestamp = (value: string | null): string | null => {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date);
};

const integrationSyncReadiness = (connection: IntegrationConnection) => {
  const state = getIntegrationSyncState(connection);
  const color = ({
    error: 'var(--red)',
    syncing: 'var(--amber)',
    stale: 'var(--amber)',
    ready: 'var(--green)',
    idle: 'var(--muted)',
  } as const)[state.tone];
  return { color, detail: `${state.label} · ${state.detail}` };
};

type IntegrationEntryState = {
  status: 'loading' | 'connected' | 'reconnect_required' | 'ready_to_connect' | 'unavailable';
  connection: IntegrationConnection | null;
  providerId: string;
  canConnect: boolean;
  reason: string;
};

const resolveIntegrationEntryState = (
  providerIds: string[],
  providers: IntegrationProvider[],
  connections: IntegrationConnection[],
  catalogLoading: boolean,
  catalogError: string,
): IntegrationEntryState => {
  const matches = connections.filter(connection => providerIds.includes(connection.provider) && connection.status !== 'disconnected');
  const connected = matches.find(connection => connection.status === 'connected');
  const needsReconnect = matches.find(connection => connection.status === 'error');
  const provider = providers.find(item => providerIds.includes(item.id) && item.connect_available);
  const matchingProvider = providers.find(item => providerIds.includes(item.id));

  if (connected) {
    return { status: 'connected', connection: connected, providerId: connected.provider, canConnect: true, reason: '' };
  }
  if (needsReconnect) {
    const reconnectProvider = providers.find(item => item.id === needsReconnect.provider);
    return {
      status: 'reconnect_required',
      connection: needsReconnect,
      providerId: needsReconnect.provider,
      canConnect: Boolean(reconnectProvider?.connect_available),
      reason: reconnectProvider?.availability_reason || needsReconnect.last_error_code || 'The saved connection needs provider sign-in again.',
    };
  }
  if (catalogLoading) {
    return { status: 'loading', connection: null, providerId: providerIds[0] || '', canConnect: false, reason: '' };
  }
  if (provider) {
    return { status: 'ready_to_connect', connection: null, providerId: provider.id, canConnect: true, reason: '' };
  }
  return {
    status: 'unavailable',
    connection: null,
    providerId: matchingProvider?.id || providerIds[0] || '',
    canConnect: false,
    reason: catalogError || matchingProvider?.availability_reason || 'EngOS-managed sign-in is not available for this provider yet. Customers do not need to create an app or provide credentials.',
  };
};

const integrationEntryStatusLabel = (status: IntegrationEntryState['status']) => ({
  loading: 'Checking availability…',
  connected: 'Connected',
  reconnect_required: 'Reconnect required',
  ready_to_connect: 'Ready to connect',
  unavailable: 'Unavailable',
} satisfies Record<IntegrationEntryState['status'], string>)[status];

export const Onboarding: React.FC = () => {
  const { onboardingOpen, onboardingDone, setOnboardingDone, setOnboardingOpen, onboardingData, setOnboardingData, selectApiProject, userRole } = useAppStore();
  const [step, setStep] = useState(0);
  const [files, setFiles] = useState<EvidenceFileItem[]>([]);
  const [providerEvidence, setProviderEvidence] = useState<ProjectProviderEvidenceRecord[]>([]);
  const [providerEvidenceInventories, setProviderEvidenceInventories] = useState<ProjectProviderEvidenceInventory[]>([]);
  const [connecting, setConnecting] = useState<Record<string, boolean>>({});
  const [integrations, setIntegrations] = useState<IntegrationConnection[]>([]);
  const [integrationProviders, setIntegrationProviders] = useState<IntegrationProvider[]>([]);
  const [integrationCatalogLoading, setIntegrationCatalogLoading] = useState(true);
  const [integrationCatalogError, setIntegrationCatalogError] = useState('');
  const [disconnectingConnectionId, setDisconnectingConnectionId] = useState<string | null>(null);
  const [disconnectPromptConnectionId, setDisconnectPromptConnectionId] = useState<string | null>(null);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [identityMappingConnection, setIdentityMappingConnection] = useState<IntegrationConnection | null>(null);
  const [githubAppReturn, setGitHubAppReturn] = useState<{
    status: string;
    projectId: string;
    connectionId: string;
    reason: string;
  } | null>(null);
  const [integrationDialogOpen, setIntegrationDialogOpen] = useState(false);
  const [projectSaving, setProjectSaving] = useState(false);
  const [projectError, setProjectError] = useState('');
  const [kpiDefinitions, setKpiDefinitions] = useState<ProjectKPIDefinition[]>([]);
  const [kpiSources, setKpiSources] = useState<ProjectKPISourceOption[]>([]);
  const [kpiLoading, setKpiLoading] = useState(false);
  const [kpiLoadedProject, setKpiLoadedProject] = useState('');
  const [releaseGatePolicies, setReleaseGatePolicies] = useState<ReleaseGatePolicy[]>([]);
  const [gatePoliciesLoading, setGatePoliciesLoading] = useState(false);
  const [gatePoliciesLoadedProject, setGatePoliciesLoadedProject] = useState('');
  const [gatePoliciesCanManage, setGatePoliciesCanManage] = useState(false);
  const [savedWorkspaces, setSavedWorkspaces] = useState<OnboardingWorkspaceOption[]>([]);
  const [workspacesLoading, setWorkspacesLoading] = useState(false);
  const [workspacesLoadError, setWorkspacesLoadError] = useState('');

  const data = onboardingData as ObData;
  const projectId = typeof data.backendProjectId === 'string' ? data.backendProjectId : '';
  const hasActiveIntegrationSync = integrations.some(connection =>
    ['queued', 'running'].includes(connection.latest_sync?.status.toLocaleLowerCase() || ''),
  );

  React.useEffect(() => {
    let active = true;
    setIntegrationCatalogLoading(true);
    setIntegrationCatalogError('');
    getIntegrationCatalog(projectId || undefined).then(items => {
      if (active) setIntegrationProviders(items);
    }).catch(() => {
      if (active) {
        setIntegrationProviders([]);
        setIntegrationCatalogError('EngOS could not confirm live provider availability. Check the API connection and try again.');
      }
    }).finally(() => {
      if (active) setIntegrationCatalogLoading(false);
    });
    return () => { active = false; };
  }, [projectId]);

  React.useEffect(() => {
    if (!onboardingOpen) return;
    setStep(0);
    setProjectError('');
  }, [onboardingOpen]);

  React.useEffect(() => {
    const hash = window.location.hash;
    const queryIndex = hash.indexOf('?');
    if (queryIndex < 0) return;
    const callbackParams = new URLSearchParams(hash.slice(queryIndex + 1));
    const callbackStatus = callbackParams.get('github_app_status');
    if (!callbackStatus || !['connected', 'cancelled', 'pending', 'error'].includes(callbackStatus)) return;

    const returnProjectId = callbackParams.get('github_app_project_id') || '';
    const connectionId = callbackParams.get('github_app_connection_id') || '';
    const reason = callbackParams.get('github_app_reason') || '';
    const popupNonce = callbackParams.get('github_app_popup_nonce') || '';
    completeGitHubAppPopup();
    const cleanHash = hash.slice(0, queryIndex);
    if (!popupNonce) {
      window.history.replaceState(
        window.history.state,
        '',
        window.location.pathname + window.location.search + cleanHash,
      );
    }
    setGitHubAppReturn({ status: callbackStatus, projectId: returnProjectId, connectionId, reason });
    if (returnProjectId) setOnboardingData({ backendProjectId: returnProjectId });
    setOnboardingOpen(true);
  }, [setOnboardingData, setOnboardingOpen]);

  React.useEffect(() => {
    if (!onboardingOpen || !githubAppReturn) return;
    setStep(6);
    const callbackMessage = githubAppReturn.status === 'connected'
      ? ''
      : githubAppReturn.status === 'cancelled'
        ? 'GitHub App installation was canceled. You can try again from this step.'
        : githubAppReturn.status === 'pending'
          ? 'The GitHub App request is waiting for an organization owner to approve it. Reconnect after access is approved.'
          : ({
              not_configured: 'GitHub App sign-in is not configured on this EngOS server.',
              permissions: 'GitHub denied the request. Check the App permissions configured by the EngOS administrator.',
              installation_unavailable: 'The GitHub App installation could not be verified. Try connecting again.',
              unavailable: 'GitHub could not be reached. Try connecting again shortly.',
              expired: 'The GitHub installation request expired. Start the connection again.',
              state_used: 'This GitHub installation callback was already used. Start the connection again.',
              invalid_state: 'The GitHub installation could not be matched to this EngOS session. Start again.',
              workspace_access_changed: 'Your project access changed while GitHub was open. Reopen the project and try again.',
            } as Record<string, string>)[githubAppReturn.reason]
            || 'GitHub could not be connected. Start the connection again.';
    setProjectError(callbackMessage);
  }, [githubAppReturn, onboardingOpen]);

  React.useEffect(() => {
    if (!onboardingOpen || githubAppReturn?.status !== 'connected' || !githubAppReturn.connectionId) return;
    const connection = integrations.find(item => item.id === githubAppReturn.connectionId);
    if (!connection) return;
    setIdentityMappingConnection(connection);
    setSelectedProviderId('github');
    setIntegrationDialogOpen(true);
    setGitHubAppReturn(null);
  }, [githubAppReturn, integrations, onboardingOpen]);

  React.useEffect(() => {
    if (!onboardingOpen) return;
    let active = true;
    setWorkspacesLoading(true);
    setWorkspacesLoadError('');
    getOnboardingWorkspaces().then(result => {
      if (active) setSavedWorkspaces(result.workspaces);
    }).catch(() => {
      if (active) setWorkspacesLoadError('Could not load authorized workspaces. You can still create a new workspace.');
    }).finally(() => {
      if (active) setWorkspacesLoading(false);
    });
    return () => { active = false; };
  }, [onboardingOpen, projectId]);

  const update = useCallback((key: string, val: unknown) => {
    setOnboardingData({ [key]: val });
  }, [setOnboardingData]);

  const toggleArrayField = useCallback((key: string, val: string) => {
    const arr = (data[key] as string[]) || [];
    const next = arr.includes(val) ? arr.filter(v => v !== val) : [...arr, val];
    update(key, next);
  }, [data, update]);

  const selectField = useCallback((key: string, val: string) => {
    update(key, val);
  }, [update]);

  React.useEffect(() => {
    if (!projectId) {
      setIntegrations([]);
      return;
    }
    setIntegrations([]);
    let active = true;
    getProjectIntegrations(projectId).then(items => {
      if (!active) return;
      setIntegrations(items);
      const connectedProviders = new Set(items.filter(item => item.status === 'connected').map(item => item.provider));
      const flags: Record<string, boolean> = {};
      for (const [provider, key] of Object.entries(ONBOARDING_KEY_BY_PROVIDER)) {
        flags[`${key}Connected`] = connectedProviders.has(provider);
      }
      setOnboardingData(flags);
    }).catch(() => {
      if (active) setProjectError('Could not load this project’s saved integrations. The API must be reachable to continue.');
    });
    return () => { active = false; };
  }, [projectId, setOnboardingData]);

  React.useEffect(() => {
    if (!onboardingOpen || !projectId || !hasActiveIntegrationSync) return;
    let active = true;
    const refreshIntegrationStatuses = () => {
      void Promise.all([getProjectIntegrations(projectId), getIntegrationCatalog(projectId)])
        .then(([items, providers]) => {
          if (!active) return;
          setIntegrations(items);
          setIntegrationProviders(providers);
        })
        .catch(() => { /* Keep the last known status and retry on the next interval. */ });
    };
    const interval = window.setInterval(refreshIntegrationStatuses, 4000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [hasActiveIntegrationSync, onboardingOpen, projectId]);

  React.useEffect(() => {
    if (!projectId) {
      setFiles([]);
      setProviderEvidence([]);
      setProviderEvidenceInventories([]);
      return;
    }
    let active = true;
    getProjectEvidence(projectId).then(snapshot => {
      if (!active) return;
      const saved = snapshot.artifacts.map(artifact => ({
        id: artifact.id,
        name: artifact.filename,
        format: artifact.format,
        status: 'saved' as const,
        summary: artifact.summary,
        links: artifact.links ?? [],
      }));
      setFiles(previous => [...saved, ...previous.filter(item => item.status !== 'saved')]);
      setProviderEvidence(snapshot.provider_evidence);
      setProviderEvidenceInventories(snapshot.provider_inventories);
    }).catch(() => {
      if (active) setProjectError('Could not load this project’s saved evidence reports.');
    });
    return () => { active = false; };
  }, [projectId]);

  React.useEffect(() => {
    if (!projectId) {
      setReleaseGatePolicies([]);
      setGatePoliciesLoading(false);
      setGatePoliciesLoadedProject('');
      setGatePoliciesCanManage(false);
      return;
    }
    let active = true;
    setGatePoliciesLoading(true);
    setGatePoliciesLoadedProject('');
    getProjectReleaseGatePolicies(projectId).then(result => {
      if (!active) return;
      setReleaseGatePolicies(result.policies);
      setGatePoliciesCanManage(result.can_manage);
      setGatePoliciesLoadedProject(projectId);
    }).catch(reason => {
      if (active) setProjectError(reason instanceof Error ? reason.message : 'Could not load release-gate policies.');
    }).finally(() => {
      if (active) setGatePoliciesLoading(false);
    });
    return () => { active = false; };
  }, [projectId]);

  React.useEffect(() => {
    if (!projectId) {
      setKpiDefinitions([]);
      setKpiSources([]);
      setKpiLoading(false);
      setKpiLoadedProject('');
      return;
    }
    let active = true;
    setKpiLoading(true);
    setKpiLoadedProject('');
    getProjectKpis(projectId).then(result => {
      if (!active) return;
      setKpiDefinitions(result.definitions);
      setKpiSources(result.sources);
      setKpiLoadedProject(projectId);
    }).catch(reason => {
      if (active) setProjectError(reason instanceof Error ? reason.message : 'Could not load project KPI targets.');
    }).finally(() => {
      if (active) setKpiLoading(false);
    });
    return () => { active = false; };
  }, [projectId]);

  const simulateConnect = useCallback((key: string) => {
    setConnecting(previous => ({ ...previous, [key]: true }));
    setIdentityMappingConnection(null);
    setSelectedProviderId(key === 'catalog' ? null : PROVIDER_BY_ONBOARDING_KEY[key] || key);
    setIntegrationDialogOpen(true);
  }, []);

  const vaultConnect = useCallback((key: string) => {
    const providerId = key === 'catalog' ? null : PROVIDER_BY_ONBOARDING_KEY[key] || key;
    if (key !== 'catalog' && !providerId) return;
    setConnecting(previous => ({ ...previous, [key]: true }));
    setIdentityMappingConnection(null);
    setSelectedProviderId(providerId);
    setIntegrationDialogOpen(true);
  }, []);

  const manageIdentityMappings = useCallback((connection: IntegrationConnection) => {
    setIdentityMappingConnection(connection);
    setSelectedProviderId(connection.provider);
    setIntegrationDialogOpen(true);
  }, []);

  const members = useMemo(() => (data.members as Array<{ email: string; role: string }>) || [{ email: '', role: 'ba' }], [data.members]);
  const updateMember = useCallback((i: number, field: string, val: string) => {
    const m = [...members];
    if (!m[i]) m[i] = { email: '', role: 'ba' };
    m[i] = { ...m[i], [field]: val };
    update('members', m);
  }, [members, update]);

  const addMember = useCallback(() => {
    update('members', [...members, { email: '', role: 'dev' }]);
  }, [members, update]);

  const removeFile = useCallback((id: string) => {
    setFiles(prev => prev.filter(file => file.id !== id));
  }, []);

  const isLast = step === STEPS.length - 1;

  const persistProject = async () => {
    const backendWorkspaceId = typeof data.backendWorkspaceId === 'string' ? data.backendWorkspaceId.trim() : '';
    const savedWorkspace = savedWorkspaces.find(workspace => workspace.id === backendWorkspaceId);
    const configuredWorkspaceName = typeof data.workspaceName === 'string' ? data.workspaceName.trim() : '';
    const workspaceName = configuredWorkspaceName || savedWorkspace?.name || '';
    const projectName = (data.projectName as string || '').trim();
    if (backendWorkspaceId && (!savedWorkspace || savedWorkspace.can_manage_projects !== true)) {
      setProjectError('Select an authorized workspace you administer. Wait for workspace permissions to load before continuing.');
      return false;
    }
    if (!workspaceName) {
      setProjectError('Select an authorized workspace or enter a name for a new workspace.');
      return false;
    }
    if (!projectName) {
      setProjectError('Enter a project name before continuing.');
      return false;
    }
    const controlMappings = Array.isArray(data.complianceControlMappings)
      ? data.complianceControlMappings as ComplianceControlMappingRow[]
      : [];
    if (controlMappings.some(mapping => !mapping.framework?.trim() || !mapping.controlId?.trim() || !mapping.title?.trim() || !mapping.evidenceSource?.trim())) {
      setProjectError('Complete or remove each control-to-evidence mapping before saving the project.');
      return false;
    }
    setProjectSaving(true);
    setProjectError('');
    try {
      const saved = await saveOnboardingProject({
        ...(backendWorkspaceId ? { workspace_id: backendWorkspaceId } : {}),
        ...(projectId ? { project_id: projectId } : {}),
        workspace_name: workspaceName,
        project_name: projectName,
        description: typeof data.projectDesc === 'string' ? data.projectDesc : '',
        configuration: data,
      });
      update('backendWorkspaceId', saved.workspace.id);
      update('backendProjectId', saved.project.id);
      update('workspaceName', saved.workspace.name);
      update('projectName', saved.project.name);
      selectApiProject(saved.workspace.id, saved.workspace.name, saved.project.id, saved.project.name);
      return true;
    } catch (reason) {
      setProjectError(reason instanceof Error ? reason.message : 'Could not save the project to the EngOS API.');
      return false;
    } finally {
      setProjectSaving(false);
    }
  };

  const persistKpis = async () => {
    if (!projectId || kpiLoadedProject !== projectId) {
      setProjectError('Wait for this project’s KPI settings to finish loading before continuing.');
      return false;
    }
    setProjectSaving(true);
    setProjectError('');
    try {
      const saved = await saveProjectKpis(projectId, kpiDefinitions);
      setKpiDefinitions(saved.definitions);
      return true;
    } catch (reason) {
      setProjectError(reason instanceof Error ? reason.message : 'Could not save project KPI targets.');
      return false;
    } finally {
      setProjectSaving(false);
    }
  };

  const persistReleaseGatePolicies = async () => {
    if (!projectId || gatePoliciesLoadedProject !== projectId) {
      setProjectError('Wait for this project’s release-gate settings to finish loading before continuing.');
      return false;
    }
    if (!gatePoliciesCanManage) return true;
    setProjectSaving(true);
    setProjectError('');
    try {
      const saved = await saveProjectReleaseGatePolicies(projectId, releaseGatePolicies);
      setReleaseGatePolicies(saved.policies);
      return true;
    } catch (reason) {
      setProjectError(reason instanceof Error ? reason.message : 'Could not save release-gate policies.');
      return false;
    } finally {
      setProjectSaving(false);
    }
  };

  const handleNext = async () => {
    if (projectSaving) return;
    if (step === 0 && !(await persistProject())) return;
    if (step === 8 && !(await persistReleaseGatePolicies())) return;
    if (step === 10 && !(await persistKpis())) return;
    if (isLast) {
      if (!(await persistProject())) return;
      setOnboardingDone(true);
    } else setStep(current => current + 1);
  };

  const handleSkip = async () => {
    if (projectSaving) return;
    if (step === 10 && !(await persistKpis())) return;
    setStep(current => current + 1);
  };

  const handleConnected = (connection: IntegrationConnection) => {
    setIntegrations(current => [...current.filter(item => item.id !== connection.id), connection]);
    const key = ONBOARDING_KEY_BY_PROVIDER[connection.provider];
    if (key) update(`${key}Connected`, connection.status === 'connected');
    if (connection.provider === 'jira' || connection.provider === 'azure_devops') update('vault_jira', true);
    if (connection.provider === 'github') update('vault_github', true);
    if (connection.provider === 'slack' || connection.provider === 'microsoft_teams') update('vault_slack', true);
    if (connection.provider === 'gmail' || connection.provider === 'outlook') update('vault_email', true);
    if (connection.provider === 'figma') update('vault_figma', true);
  };

  const disconnectVaultIntegration = useCallback(async (connection: IntegrationConnection) => {
    const providerName = connection.provider === 'slack' ? 'Slack' : 'Microsoft Teams';
    setDisconnectingConnectionId(connection.id);
    setProjectError('');
    try {
      const result = await disconnectProjectIntegration(connection.id);
      setIntegrations(current => connection.provider === 'slack'
        ? current.filter(item => item.id !== connection.id)
        : current.map(item => item.id === connection.id
          ? { ...item, status: 'disconnected', last_error_code: null }
          : item));

      if (connection.provider === 'slack' && result.provider_revocation === 'not_confirmed') {
        setProjectError("EngOS cleared this project's Slack connection, but Slack did not confirm token revocation. The connection is disconnected locally; revoke the EngOS app from Slack if you need to force-revoke access.");
      } else if (connection.provider === 'slack' && result.provider_revocation === 'retained') {
        setProjectError("This project's Slack settings were cleared. The workspace authorization remains active because another EngOS project is still using that Slack installation.");
      }

      const stillConnected = integrations.filter(item => item.id !== connection.id && item.status === 'connected');
      const slackConnected = stillConnected.some(item => item.provider === 'slack');
      const teamsConnected = stillConnected.some(item => item.provider === 'microsoft_teams');
      update('slackConnected', slackConnected);
      update('teamsConnected', teamsConnected);
      update('vault_slack', slackConnected || teamsConnected);
      setDisconnectPromptConnectionId(null);
    } catch (error) {
      setProjectError(error instanceof Error ? error.message : `Could not disconnect ${providerName}. Please try again.`);
    } finally {
      setDisconnectingConnectionId(null);
    }
  }, [integrations, update]);

  const stepProps = { data, update, toggleArrayField, selectField, simulateConnect, vaultConnect, manageIdentityMappings, userRole,
    members, updateMember, addMember, projectId, files, setFiles, removeFile, providerEvidence, setProviderEvidence,
    providerEvidenceInventories, setProviderEvidenceInventories, connecting, integrations, integrationProviders,
    integrationCatalogLoading, integrationCatalogError,
    disconnectingConnectionId, disconnectVaultIntegration, disconnectPromptConnectionId, setDisconnectPromptConnectionId,
    kpiDefinitions, setKpiDefinitions, kpiSources, kpiLoading,
    releaseGatePolicies, setReleaseGatePolicies, gatePoliciesLoading, gatePoliciesCanManage,
    workspaces: savedWorkspaces, workspacesLoading, workspacesLoadError };

  if (!onboardingOpen) return null;

  return (
    <div className="ob-overlay">
      <div className="ob-shell">
        <div className="ob-header">
          <div className="ob-step-row">
            <span className="ob-step-name">{STEPS[step]}</span>
            <span className="ob-step-count">Step {step + 1} of {STEPS.length}</span>
          </div>
          <div className="ob-progress-track">
            <div className="ob-progress-fill" style={{ width: `${((step + 1) / STEPS.length) * 100}%` }} />
          </div>
        </div>

        <div className="ob-body">
          {step === 0 && <button type="button" className="ob-btn-ghost" onClick={() => useAppStore.getState().setWorkspaceJoinOpen(true)}>Have an invitation? Join workspace</button>}
<StepContent step={step} {...stepProps} />
</div>

        <div className="ob-footer">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <button className="ob-btn-ghost" onClick={() => { setOnboardingOpen(false); if (!onboardingDone) setOnboardingDone(true); }}>
              Cancel
            </button>
            {step > 0 && (
              <button className="ob-btn-ghost" onClick={() => setStep(s => s -1)}><ArrowLeft size={14} /> Back</button>
            )}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginLeft: 'auto' }}>
            {SKIPPABLE.has(step) && (
              <button className="ob-btn-skip" onClick={() => { void handleSkip(); }} disabled={projectSaving}>Skip this step</button>
            )}
            <button className="ob-btn-primary" onClick={handleNext} disabled={projectSaving}>
              {projectSaving ? 'Saving…' : isLast ? 'Launch EngOS' : 'Continue'} <ArrowRight size={14} />
            </button>
          </div>
        </div>
        {projectError && <div className="ob-integration-error" role="alert">{projectError}</div>}
      </div>
      {integrationDialogOpen && (
        <IntegrationConnectDialog
          projectId={projectId}
          providerId={identityMappingConnection?.provider ?? selectedProviderId}
          existingConnection={identityMappingConnection}
          onClose={() => { setIntegrationDialogOpen(false); setSelectedProviderId(null); setIdentityMappingConnection(null); setConnecting({}); }}
          onConnected={handleConnected}
        />
      )}
    </div>
  );
};

/* ── Step Router ── */
type StepProps = {
  step: number;
  projectId: string;
  userRole: string;
  data: ObData;
  update: (k: string, v: unknown) => void;
  toggleArrayField: (k: string, v: string) => void;
  selectField: (k: string, v: string) => void;
  simulateConnect: (k: string) => void;
  vaultConnect: (k: string) => void;
  manageIdentityMappings: (connection: IntegrationConnection) => void;
  members: Array<{ email: string; role: string }>;
  updateMember: (i: number, f: string, v: string) => void;
  addMember: () => void;
  files: EvidenceFileItem[];
  setFiles: React.Dispatch<React.SetStateAction<EvidenceFileItem[]>>;
  providerEvidence: ProjectProviderEvidenceRecord[];
  setProviderEvidence: React.Dispatch<React.SetStateAction<ProjectProviderEvidenceRecord[]>>;
  providerEvidenceInventories: ProjectProviderEvidenceInventory[];
  setProviderEvidenceInventories: React.Dispatch<React.SetStateAction<ProjectProviderEvidenceInventory[]>>;
  removeFile: (id: string) => void;
  connecting: Record<string, boolean>;
  integrations: IntegrationConnection[];
  integrationProviders: IntegrationProvider[];
  integrationCatalogLoading: boolean;
  integrationCatalogError: string;
  disconnectingConnectionId: string | null;
  disconnectVaultIntegration: (connection: IntegrationConnection) => void;
  disconnectPromptConnectionId: string | null;
  setDisconnectPromptConnectionId: (connectionId: string | null) => void;
  kpiDefinitions: ProjectKPIDefinition[];
  setKpiDefinitions: React.Dispatch<React.SetStateAction<ProjectKPIDefinition[]>>;
  kpiSources: ProjectKPISourceOption[];
  kpiLoading: boolean;
  releaseGatePolicies: ReleaseGatePolicy[];
  setReleaseGatePolicies: React.Dispatch<React.SetStateAction<ReleaseGatePolicy[]>>;
  gatePoliciesLoading: boolean;
  gatePoliciesCanManage: boolean;
  workspaces: OnboardingWorkspaceOption[];
  workspacesLoading: boolean;
  workspacesLoadError: string;
};

const ConnectedResourceSummary: React.FC<{
  integrations: IntegrationConnection[];
  providers: string[];
  onManageIdentityMappings?: (connection: IntegrationConnection) => void;
}> = ({ integrations, providers, onManageIdentityMappings }) => {
  const connections = integrations.filter(item => providers.includes(item.provider) && item.status !== 'disconnected');
  if (!connections.length) return null;
  return (
    <div className="ob-feed ob-integration-readiness-list" style={{ margin: '8px 0 0' }}>
      {connections.map(connection => {
        const selected = connection.resources.filter(resource => resource.selected);
        const selectedNames = selected.map(resource => resource.name.trim() || resource.resource_type.replaceAll('_', ' '));
        const visibleNames = selectedNames.slice(0, 3).join(', ');
        const additionalNames = selectedNames.length > 3 ? ` +${selectedNames.length - 3} more` : '';
        const readiness = integrationSyncReadiness(connection);
        const syncStatus = connection.latest_sync?.status.toLocaleLowerCase() || '';
        const isSyncActive = ['queued', 'running'].includes(syncStatus);
        const syncTimestamp = isSyncActive
          ? connection.latest_sync?.started_at
          : connection.latest_sync?.completed_at || connection.last_sync_at;
        const normalizedSyncTimestamp = syncTimestamp || null;
        const syncTime = formatSyncTimestamp(normalizedSyncTimestamp);
        return (
          <div key={connection.id} className="ob-feed-item ob-integration-readiness-item">
            <div className="ob-feed-dot" style={{ background: readiness.color }} />
            <span className="ob-integration-readiness-copy">
              <strong>{connection.account_name}</strong>
              <span>{selected.length} selected source{selected.length === 1 ? '' : 's'} · {readiness.detail}</span>
              {selectedNames.length > 0 && <span title={selectedNames.join(', ')}>Resources: {visibleNames}{additionalNames}</span>}
              {syncTime && <time dateTime={normalizedSyncTimestamp || undefined}>{isSyncActive ? 'Started' : syncStatus === 'failed' ? 'Failed' : 'Updated'} {syncTime}</time>}
            </span>
            {onManageIdentityMappings && ['jira', 'azure_devops', 'gitlab_ci', 'testrail'].includes(connection.provider) && (
              <button type="button" className="ob-integration-secondary" onClick={() => onManageIdentityMappings(connection)}>Map assignees</button>
            )}
          </div>
        );
      })}
      <p className="ob-integration-readiness-note">A completed sync does not guarantee every card is calculable. Each card checks its own inventory completeness, required fields, and mappings; unsupported or missing data stays N/A.</p>
    </div>
  );
};

const IntegrationConnectionCard: React.FC<{
  providerId: string;
  integrationProviders: IntegrationProvider[];
  integrations: IntegrationConnection[];
  catalogLoading: boolean;
  catalogError: string;
  connecting: boolean;
  name: string;
  description: string;
  icon: string;
  iconBackground: string;
  iconColor: string;
  onConnect: (providerId: string) => void;
  onManage: (connection: IntegrationConnection) => void;
}> = ({ providerId, integrationProviders, integrations, catalogLoading, catalogError, connecting, name, description, icon, iconBackground, iconColor, onConnect, onManage }) => {
  const state = resolveIntegrationEntryState([providerId], integrationProviders, integrations, catalogLoading, catalogError);
  const connected = state.status === 'connected' ? state.connection : null;
  const actionLabel = connecting
    ? 'Connecting…'
    : state.status === 'connected'
      ? '✓ Connected · Manage'
      : state.status === 'reconnect_required'
        ? state.canConnect ? 'Reconnect →' : 'Unavailable'
        : state.status === 'ready_to_connect'
          ? 'Connect →'
          : integrationEntryStatusLabel(state.status);
  const actionTone = state.status === 'connected' ? 'accent-green' : state.canConnect ? 'accent-blue' : '';

  return (
    <div style={{ marginBottom: 8 }}>
      <button
        type="button"
        className={`ob-connect-btn ${state.status === 'connected' ? 'connected' : ''}`}
        disabled={connecting || (state.status !== 'connected' && !state.canConnect)}
        onClick={() => connected ? onManage(connected) : onConnect(state.providerId)}
      >
        <div className="ob-connect-icon" style={{ background: iconBackground }}>
          <span style={{ color: iconColor, fontWeight: 700, fontSize: '0.625rem' }}>{icon}</span>
        </div>
        <div className="ob-connect-info">
          <div className="ob-connect-name">{name}</div>
          <div className="ob-connect-desc">{description}</div>
        </div>
        <span className={`ob-connect-action ${actionTone}`}>{actionLabel}</span>
      </button>
      {state.status === 'unavailable' && <p className="ob-integration-readiness-note">{state.reason}</p>}
      {state.status === 'reconnect_required' && !state.canConnect && <p className="ob-integration-readiness-note">{state.reason}</p>}
      <ConnectedResourceSummary integrations={integrations} providers={[providerId]} />
    </div>
  );
};

const StepContent: React.FC<StepProps> = (props) => {
  switch (props.step) {
    case 0: return <Step0 {...props} />;
    case 1: return <Step1 {...props} />;
    case 2: return <Step2 {...props} />;
    case 3: return <Step3 {...props} />;
    case 4: return <Step4 {...props} />;
    case 5: return <Step5 {...props} />;
    case 6: return <Step6 {...props} />;
    case 7: return <Step7 {...props} />;
    case 8: return <Step8 {...props} />;
    case 9: return <Step9 {...props} />;
    case 10: return <ProjectKpiStep {...props} />;
    case 11: return <Step10 {...props} />;
    default: return null;
  }
};

const ProjectKpiStep: React.FC<StepProps> = ({ projectId, kpiDefinitions, setKpiDefinitions, kpiSources, kpiLoading }) => {
  const addKpi = () => {
    if (kpiDefinitions.length >= 12 || !kpiSources.length) return;
    const source = kpiSources[0];
    setKpiDefinitions(current => {
      let suffix = current.length + 1;
      while (current.some(definition => definition.name.trim().toLocaleLowerCase() === `kpi ${suffix}`)) suffix += 1;
      return [...current, {
        name: `KPI ${suffix}`,
        source: source.id,
        operator: source.unit === 'percent' ? 'at_least' : 'at_most',
        target: source.unit === 'percent' ? 80 : 0,
      }];
    });
  };

  const updateKpi = (index: number, patch: Partial<ProjectKPIDefinition>) => {
    setKpiDefinitions(current => current.map((definition, itemIndex) => itemIndex === index ? { ...definition, ...patch } : definition));
  };

  return (
    <div>
      <h2 className="ob-title">Set project KPI targets</h2>
      <p className="ob-sub">Choose measurable targets for supported EngOS metrics. The KPI card compares these targets with current API evidence; missing source data stays N/A.</p>
      {!projectId ? (
        <div className="ob-placeholder-note">Save the project in Project Identity before configuring KPI targets.</div>
      ) : kpiLoading ? (
        <div className="ob-placeholder-note">Loading this project’s saved KPI targets…</div>
      ) : (
        <>
          {kpiDefinitions.map((definition, index) => {
            const source = kpiSources.find(option => option.id === definition.source);
            return (
              <div key={`${definition.name}-${index}`} className="ob-kpi-row">
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`kpi-name-${index}`}>KPI name</label>
                  <input id={`kpi-name-${index}`} className="ob-input" maxLength={80} value={definition.name}
                    onChange={event => updateKpi(index, { name: event.target.value })} />
                </div>
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`kpi-source-${index}`}>Measured source</label>
                  <div className="ob-select-wrap">
                    <select id={`kpi-source-${index}`} className="ob-select" value={definition.source} onChange={event => {
                      const nextSource = kpiSources.find(option => option.id === event.target.value);
                      if (!nextSource) return;
                      updateKpi(index, {
                        source: nextSource.id,
                        operator: nextSource.unit === 'percent' ? 'at_least' : 'at_most',
                        target: nextSource.unit === 'percent' ? 80 : 0,
                      });
                    }}>
                      {kpiSources.map(option => <option key={option.id} value={option.id}>{option.label} · {option.unit === 'percent' ? '%' : 'count'}</option>)}
                    </select>
                  </div>
                </div>
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`kpi-rule-${index}`}>Target rule</label>
                  <div className="ob-select-wrap">
                    <select id={`kpi-rule-${index}`} className="ob-select" value={definition.operator}
                      onChange={event => updateKpi(index, { operator: event.target.value as ProjectKPIDefinition['operator'] })}>
                      <option value="at_least">At least</option>
                      <option value="at_most">At most</option>
                    </select>
                  </div>
                </div>
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`kpi-target-${index}`}>Target {source?.unit === 'percent' ? '(%)' : '(count)'}</label>
                  <input id={`kpi-target-${index}`} className="ob-input" type="number" min={0}
                    max={source?.unit === 'percent' ? 100 : 1_000_000} step={source?.unit === 'percent' ? 0.1 : 1}
                    value={definition.target} onChange={event => {
                      const target = Number(event.target.value);
                      if (Number.isFinite(target)) updateKpi(index, { target });
                    }} />
                </div>
                <button type="button" className="ob-kpi-remove" aria-label={`Remove ${definition.name || 'KPI'}`}
                  onClick={() => setKpiDefinitions(current => current.filter((_, itemIndex) => itemIndex !== index))}>Remove</button>
              </div>
            );
          })}
          {kpiDefinitions.length === 0 && <div className="ob-placeholder-note">No KPI targets configured. Add one to calculate KPI health from connected sources or processed RI/evidence data.</div>}
          <button type="button" className="ob-add-btn" onClick={addKpi} disabled={kpiDefinitions.length >= 12 || kpiSources.length === 0}>
            + Add KPI target {kpiDefinitions.length >= 12 ? '(limit 12)' : ''}
          </button>
          <div className="ob-placeholder-note">Supported sources: requirements readiness, test pass rate, line coverage, acceptance-criteria coverage, current open defects, and open RI conflicts. Only measured values count toward target health.</div>
        </>
      )}
    </div>
  );
};

/* ── Step 0: Project Identity ── */
const Step0: React.FC<StepProps> = ({ data, update, workspaces, workspacesLoading, workspacesLoadError }) => {
  const selectedWorkspaceId = typeof data.backendWorkspaceId === 'string' ? data.backendWorkspaceId : '';
  const isNew = !selectedWorkspaceId;
  const selectWorkspace = (workspace: OnboardingWorkspaceOption) => {
    if (selectedWorkspaceId !== workspace.id) {
      update('backendProjectId', '');
      update('projectName', '');
      update('projectDesc', '');
    }
    update('workspace', '__existing__');
    update('backendWorkspaceId', workspace.id);
    update('workspaceName', workspace.name);
  };
  const createWorkspace = () => {
    update('workspace', '__new__');
    update('backendWorkspaceId', '');
    update('backendProjectId', '');
    update('workspaceName', '');
    update('projectName', '');
    update('projectDesc', '');
  };

  return (
    <div>
      <h2 className="ob-title">Let's set up your project</h2>
      <p className="ob-sub">Tell us about what you're building so the AI speaks your domain's language from day one.</p>
      {typeof data.backendProjectId==='string'&&data.backendProjectId&&<p className="ob-placeholder-note">This resumes the saved project. Changing its name renames that exact project without changing its route. To create a separate project without replacing this draft, use the workspace menu's Projects &gt; New action.</p>}

      <div className="ob-field">
        <label className="ob-label">Workspace</label>
        <div className="ob-ws-grid">
          {workspaces.map(workspace => (
            <button type="button"
              key={workspace.id}
              className={`ob-ws-card ${selectedWorkspaceId === workspace.id ? 'selected' : ''}`}
              disabled={workspace.can_manage_projects !== true}
              style={{textAlign:'left'}}
              onClick={() => selectWorkspace(workspace)}
            >
              <div className="ob-ws-card-name">{workspace.name}</div>
              <div className="ob-ws-card-meta">{workspace.projects.length} saved {workspace.projects.length === 1 ? 'project' : 'projects'}</div>
              {workspace.can_manage_projects !== true && <div className="ob-ws-card-meta">Workspace Admin access required to create or configure projects</div>}
            </button>
          ))}
          <button type="button"
            className={`ob-ws-card ob-ws-card-new ${isNew ? 'selected' : ''}`}
            style={{textAlign:'left'}}
            onClick={createWorkspace}
          >
            <div className="ob-ws-card-name">+ New workspace</div>
            <div className="ob-ws-card-meta">Create from scratch</div>
          </button>
        </div>
        {workspacesLoading && <div className="ob-placeholder-note">Loading your authorized workspaces…</div>}
        {workspacesLoadError && <div className="ob-integration-error" role="alert">{workspacesLoadError}</div>}
        {!workspacesLoading && !workspacesLoadError && workspaces.length === 0 && (
          <div className="ob-placeholder-note">No authorized workspaces yet. Create one to get started.</div>
        )}
        {isNew && (
          <input
            className="ob-input"
            style={{ marginTop: 10 }}
            placeholder="Workspace name e.g. Acme Corp"
            value={(data.workspaceName as string) || ''}
            onChange={e => update('workspaceName', e.target.value)}
          />
        )}
      </div>

      <div className="ob-field">
        <label className="ob-label">Project name</label>
        <input className="ob-input" placeholder="e.g. FlowLine Approval Engine" value={(data.projectName as string) || ''}
          onChange={e => update('projectName', e.target.value)} />
      </div>
      <div className="ob-field">
        <label className="ob-label">What does this project do?</label>
        <textarea className="ob-textarea" placeholder="Briefly describe the project goal and context..." value={(data.projectDesc as string) || ''}
          onChange={e => update('projectDesc', e.target.value)} />
      </div>
      <div className="ob-row">
        <div className="ob-field">
          <label className="ob-label">Sector</label>
          <CustomSelect portal defaultValue={(data.sector as string) || ''} onChange={e => update('sector', e.target.value)}>
            <option value="">Select sector</option>
            {['fintech', 'healthcare', 'retail', 'saas', 'public', 'other'].map(s => <option key={s} value={s}>{s.charAt(0).toUpperCase() + s.slice(1)}</option>)}
          </CustomSelect>
        </div>
        <div className="ob-field">
          <label className="ob-label">Sprint cadence</label>
          <CustomSelect portal defaultValue={(data.sprintCadence as string) || '2w'} onChange={e => update('sprintCadence', e.target.value)}>
            <option value="1w">1 week</option>
            <option value="2w">2 weeks (recommended)</option>
            <option value="3w">3 weeks</option>
            <option value="4w">4 weeks</option>
            <option value="custom">Custom</option>
          </CustomSelect>
        </div>
      </div>
      <div className="ob-field">
        <label className="ob-label">AI ingestion strategy</label>
        <CustomSelect portal defaultValue={(data.ingestion_mode as string) || ''} onChange={event => update('ingestion_mode', event.target.value)}>
          <option value="">Select a project mode</option>
          <option value="enhance">Enhance — improve existing Jira / TestRail items</option>
          <option value="forge">Forge — generate from raw evidence</option>
          <option value="hybrid">Hybrid — combine imported items and new evidence</option>
        </CustomSelect>
        <div className="ob-hint">This saves the project’s intended strategy. It does not claim that source ingestion or AI processing has run.</div>
      </div>
    </div>
  );
};

/* ── Step 1: Credentials Vault ── */
const VAULT_ITEMS = [
  { key: 'jira', providers: ['jira', 'azure_devops'], label: 'Jira / ADO', icon: 'Ji', bg: 'rgba(255,200,80,0.15)', color: '#f0a800' },
  { key: 'github', providers: ['github'], label: 'GitHub', icon: 'GH', bg: 'rgba(130,145,190,0.15)', color: '#8291be' },
  { key: 'slack', providers: ['slack', 'microsoft_teams'], label: 'Slack / Teams', icon: 'Sl', bg: 'rgba(74,196,130,0.15)', color: '#4ac482' },
  { key: 'email', providers: ['gmail', 'outlook'], label: 'Email', icon: 'Em', bg: 'rgba(111,146,255,0.15)', color: '#6f92ff' },
  { key: 'db', providers: [], label: 'Database', icon: 'DB', bg: 'rgba(146,121,255,0.15)', color: '#9279ff' },
  { key: 'figma', providers: ['figma'], label: 'Figma', icon: 'Fi', bg: 'rgba(229,108,115,0.15)', color: '#e56c73' },
];

const Step1: React.FC<StepProps> = ({ data, update, vaultConnect, simulateConnect, integrations, integrationProviders, integrationCatalogLoading, integrationCatalogError, disconnectingConnectionId, disconnectVaultIntegration, disconnectPromptConnectionId, setDisconnectPromptConnectionId }) => (
  <div>
    <h2 className="ob-title">Connect your systems</h2>
    <p className="ob-sub">EngOS manages provider app setup and secure token storage. Sign in, approve read-only access, then select the resources to connect. No API keys or app secrets are entered here.</p>
    <div className="ob-vault">
      {VAULT_ITEMS.map(item => {
        const entry = item.key === 'db' ? null : resolveIntegrationEntryState(item.providers, integrationProviders, integrations, integrationCatalogLoading, integrationCatalogError);
        const slackConnections = item.key === 'slack'
          ? integrations.filter(connection => connection.status === 'connected' && ['slack', 'microsoft_teams'].includes(connection.provider))
          : [];
        const connected = entry?.status === 'connected';
        return (
          <div key={item.key} className="ob-vault-item">
            <div className="ob-vault-icon" style={{ background: item.bg }}>
              <span style={{ fontSize: '0.5625rem', fontWeight: 700, color: item.color }}>{item.icon}</span>
            </div>
            <span className="ob-vault-name">
              {item.label}
              {entry?.status === 'unavailable' && <small>{entry.reason}</small>}
              {entry?.status === 'reconnect_required' && !entry.canConnect && <small>{entry.reason}</small>}
            </span>
            {item.key === 'db' ? (
              <span style={{ fontSize: '0.5625rem', fontWeight: 700, color: 'var(--muted-2)' }}>Managed by EngOS</span>
            ) : connected ? (
              <div className="ob-vault-connected-actions">
                <span style={{ fontSize: '0.5625rem', fontWeight: 700, padding: '3px 10px', borderRadius: 999, background: 'rgba(81,208,139,0.1)', color: 'var(--green)', border: '1px solid rgba(81,208,139,0.2)' }}>✓ Connected</span>
                {slackConnections.map(connection => {
                  const providerName = connection.provider === 'slack' ? 'Slack' : 'Microsoft Teams';
                  const accountName = connection.account_name ? ` (${connection.account_name})` : '';
                  if (disconnectPromptConnectionId === connection.id) {
                    return (
                      <div key={connection.id} className="ob-vault-disconnect-prompt">
                        <span className="ob-vault-disconnect-prompt-label">
                          {connection.provider === 'slack'
                            ? "Disconnect Slack? This clears this project's workspace, channel choices, identity mappings, sync cursors, saved credentials, and pending sign-in. If no other EngOS project uses this workspace, Slack revokes the bot token, deactivates the bot, and removes its channel memberships. The app stays installed; historical evidence is retained. Slack keeps your current sign-in session."
                            : `Disconnect ${providerName}?`}
                        </span>
                        <div className="ob-vault-disconnect-prompt-actions">
                          <button
                            type="button"
                            className="ob-vault-disconnect-confirm"
                            disabled={disconnectingConnectionId !== null}
                            onClick={() => { void disconnectVaultIntegration(connection); }}
                          >
                            {disconnectingConnectionId === connection.id ? 'Disconnecting…' : 'Disconnect'}
                          </button>
                          <button
                            type="button"
                            className="ob-vault-disconnect-cancel"
                            disabled={disconnectingConnectionId !== null}
                            onClick={() => setDisconnectPromptConnectionId(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    );
                  }
                  return (
                    <button
                      key={connection.id}
                      type="button"
                      className="ob-vault-disconnect"
                      aria-label={`Disconnect ${providerName}${accountName}`}
                      title={`Disconnect ${providerName}${accountName}`}
                      disabled={disconnectingConnectionId !== null || disconnectPromptConnectionId !== null}
                      onClick={() => setDisconnectPromptConnectionId(connection.id)}
                    >
                      <Unplug size={14} aria-hidden="true" />
                    </button>
                  );
                })}
              </div>
            ) : (
              <button type="button" disabled={!entry?.canConnect} title={entry?.reason || integrationEntryStatusLabel(entry?.status || 'loading')} onClick={() => vaultConnect(item.providers.length === 1 ? item.providers[0] : 'catalog')}
                style={{ fontSize: '0.5625rem', padding: '3px 10px', borderRadius: 999, background: 'rgba(111,146,255,0.1)', color: entry?.canConnect ? 'var(--blue)' : 'var(--muted)', border: '1px solid rgba(111,146,255,0.2)', cursor: entry?.canConnect ? 'pointer' : 'not-allowed', fontFamily: 'inherit', fontWeight: 600, whiteSpace: 'nowrap' }}>
                {entry?.status === 'ready_to_connect' || entry?.status === 'reconnect_required' ? entry.status === 'reconnect_required' ? 'Reconnect →' : 'Connect →' : integrationEntryStatusLabel(entry?.status || 'loading')}
              </button>
            )}
          </div>
        );
      })}
    </div>
    <button type="button" className="ob-integration-secondary" style={{ marginTop: 10 }} onClick={() => simulateConnect('catalog')}>Browse all supported integrations</button>
    <div className="ob-integration-readonly" style={{ marginTop: 14 }}>EngOS application storage is provisioned by the server. Do not paste database credentials into onboarding.</div>
    <div className="ob-field" style={{ marginTop: 6 }}>
      <label className="ob-label">AI model route</label>
      <AiModelSection />
    </div>
    <div className="ob-field" style={{ marginTop: 8 }}>
      <label className="ob-label">Data privacy &amp; AI learning</label>
      <div style={{ display: 'grid', gap: 7, marginTop: 6 }}>
        {[
          ['learn', 'Allow AI learning', 'AI improves from this project\u2019s patterns — faster, more relevant output over time'],
          ['isolated', 'Project isolation', 'AI uses this project\u2019s data only within this workspace — no cross-project learning'],
          ['strict', 'Strict privacy mode', 'AI never retains any data from this project — fully stateless, maximum data security'],
        ].map(([v, n, d]) => (
          <div key={v} className={`ob-option ${(data.privacyMode as string || 'learn') === v ? 'selected' : ''}`}
            onClick={() => update('privacyMode', v)} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '9px 12px' }}>
            <div style={{ flex: 1 }}><div className="ob-option-name">{n}</div><div className="ob-option-desc">{d}</div></div>
          </div>
        ))}
      </div>
    </div>
  </div>
);

/* ── AI Model Section ── */
const AiModelSection: React.FC = () => (
  <div role="note" style={{ border: '1px solid rgba(111,135,204,0.16)', borderRadius: 12, padding: 12, background: 'rgba(10,18,40,0.7)' }}>
    <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#c8d4f0' }}><ServerModelRoute /></div>
    <div style={{ fontSize: '0.6875rem', color: 'var(--muted)', marginTop: 5, lineHeight: 1.5 }}>
      The model route and API credentials are managed by the server. This setup never collects a provider key in the browser.
    </div>
  </div>
);

/* ── Step 2: Evidence Upload ── */
const TECH_STACK_ALL = ['Node.js', 'React', 'Vue', 'Angular', 'Next.js', 'Python', 'Django', 'FastAPI', 'Java', 'Spring', '.NET', 'Go', 'PostgreSQL', 'MySQL', 'MongoDB', 'Redis', 'Docker', 'Kubernetes', 'AWS', 'Azure', 'GCP'];

const EVIDENCE_ACCEPT: Record<EvidenceFormat, string> = {
  junit: '.xml',
  cucumber_messages: '.ndjson,.jsonl',
  cobertura: '.xml',
  lcov: '.info,.lcov,.txt',
  sarif: '.sarif,.json',
  cyclonedx: '.json',
  spdx: '.json',
};
const MAX_EVIDENCE_FILE_BYTES = 10 * 1024 * 1024;

const Step2: React.FC<StepProps> = ({
  projectId, userRole, data, toggleArrayField, files, setFiles, removeFile,
  providerEvidence, setProviderEvidence, providerEvidenceInventories, setProviderEvidenceInventories,
  integrations, integrationProviders, integrationCatalogLoading, integrationCatalogError,
}) => {
  const selectedStack = (data.techStack as string[]) || [];
  const githubState = resolveIntegrationEntryState(['github'], integrationProviders, integrations, integrationCatalogLoading, integrationCatalogError);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [format, setFormat] = useState<EvidenceFormat>('junit');
  const [uploadError, setUploadError] = useState('');
  const [dragging, setDragging] = useState(false);
  const [requirements, setRequirements] = useState<ProjectRequirementOption[]>([]);
  const [requirementsSearch, setRequirementsSearch] = useState('');
  const [requirementsLoading, setRequirementsLoading] = useState(false);
  const [requirementsTruncated, setRequirementsTruncated] = useState(false);
  const [criteriaTruncated, setCriteriaTruncated] = useState(false);
  const [requirementsError, setRequirementsError] = useState('');
  const [selectedRequirementIds, setSelectedRequirementIds] = useState<Record<string, string>>({});
  const [selectedCriterionIds, setSelectedCriterionIds] = useState<Record<string, string>>({});
  const [relationTypes, setRelationTypes] = useState<Record<string, EvidenceRelationType>>({});
  const [reviewDecisions, setReviewDecisions] = useState<Record<string, EvidenceReviewDecision | ''>>({});
  const [linkBusyId, setLinkBusyId] = useState('');
  const [linkErrors, setLinkErrors] = useState<Record<string, string>>({});
  const [providerEvidenceRefreshing, setProviderEvidenceRefreshing] = useState(false);
  const [providerEvidenceRefreshError, setProviderEvidenceRefreshError] = useState('');
  const normalizedRole = userRole.trim().toLocaleLowerCase();
  const canReviewEvidence = ['qa engineer', 'qa lead', 'admin', 'administrator'].includes(normalizedRole);
  const canApproveEvidence = ['qa lead', 'admin', 'administrator'].includes(normalizedRole);

  React.useEffect(() => {
    if (!projectId) {
      setRequirements([]);
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      setRequirementsLoading(true);
      setRequirementsError('');
      void getProjectRequirementOptions(projectId, requirementsSearch)
        .then(result => {
          if (!active) return;
          setRequirements(result.requirements);
          setRequirementsTruncated(result.truncated);
          setCriteriaTruncated(result.acceptance_criteria_truncated);
        })
        .catch(reason => {
          if (active) setRequirementsError(reason instanceof Error ? reason.message : 'Could not load project requirements.');
        })
        .finally(() => { if (active) setRequirementsLoading(false); });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [projectId, requirementsSearch]);

  const handleCreateEvidenceLink = async (file: EvidenceFileItem) => {
    const requirementId = selectedRequirementIds[file.id];
    if (!projectId || !requirementId) return;
    setLinkBusyId(file.id);
    setLinkErrors(previous => ({ ...previous, [file.id]: '' }));
    try {
      const criterionId = selectedCriterionIds[file.id];
      const link = await createProjectEvidenceLink(projectId, file.id, {
        requirement_id: requirementId,
        ...(criterionId ? { acceptance_criterion_id: criterionId } : {}),
        relation_type: relationTypes[file.id] ?? 'supports',
      });
      setFiles(previous => previous.map(item => item.id === file.id
        ? { ...item, links: link.duplicate
          ? (item.links ?? []).map(existing => existing.id === link.id ? link : existing)
          : [...(item.links ?? []), link] }
        : item));
    } catch (reason) {
      setLinkErrors(previous => ({ ...previous, [file.id]: reason instanceof Error ? reason.message : 'Could not link this evidence.' }));
    } finally {
      setLinkBusyId('');
    }
  };

  const handleDeleteEvidenceLink = async (file: EvidenceFileItem, linkId: string) => {
    if (!projectId) return;
    setLinkBusyId(file.id);
    setLinkErrors(previous => ({ ...previous, [file.id]: '' }));
    try {
      await deleteProjectEvidenceLink(projectId, file.id, linkId);
      setFiles(previous => previous.map(item => item.id === file.id
        ? { ...item, links: (item.links ?? []).filter(link => link.id !== linkId) }
        : item));
    } catch (reason) {
      setLinkErrors(previous => ({ ...previous, [file.id]: reason instanceof Error ? reason.message : 'Could not remove this evidence link.' }));
    } finally {
      setLinkBusyId('');
    }
  };

  const handleReviewEvidenceLink = async (file: EvidenceFileItem, linkId: string) => {
    const decision = reviewDecisions[linkId];
    if (!projectId || !decision) return;
    setLinkBusyId(file.id);
    setLinkErrors(previous => ({ ...previous, [file.id]: '' }));
    try {
      const reviewed = await reviewProjectEvidenceLink(projectId, file.id, linkId, decision);
      setFiles(previous => previous.map(item => item.id === file.id
        ? { ...item, links: (item.links ?? []).map(link => link.id === linkId ? reviewed : link) }
        : item));
    } catch (reason) {
      setLinkErrors(previous => ({ ...previous, [file.id]: reason instanceof Error ? reason.message : 'Could not save this evidence review.' }));
    } finally {
      setLinkBusyId('');
    }
  };

  const refreshProviderEvidence = async () => {
    if (!projectId) return;
    setProviderEvidenceRefreshing(true);
    setProviderEvidenceRefreshError('');
    try {
      const snapshot = await getProjectEvidence(projectId);
      setProviderEvidence(snapshot.provider_evidence);
      setProviderEvidenceInventories(snapshot.provider_inventories);
      const saved = snapshot.artifacts.map(artifact => ({
        id: artifact.id,
        name: artifact.filename,
        format: artifact.format,
        status: 'saved' as const,
        summary: artifact.summary,
        links: artifact.links ?? [],
      }));
      setFiles(previous => [...saved, ...previous.filter(item => item.status !== 'saved')]);
    } catch (reason) {
      setProviderEvidenceRefreshError(reason instanceof Error ? reason.message : 'Could not refresh connected evidence.');
    } finally {
      setProviderEvidenceRefreshing(false);
    }
  };

  const handleCreateProviderEvidenceLink = async (record: ProjectProviderEvidenceRecord) => {
    const key = `provider:${record.id}`;
    const requirementId = selectedRequirementIds[key];
    if (!projectId || !requirementId || record.status !== 'current') return;
    setLinkBusyId(key);
    setLinkErrors(previous => ({ ...previous, [key]: '' }));
    try {
      const criterionId = selectedCriterionIds[key];
      const link = await createProjectProviderEvidenceLink(projectId, record.id, {
        requirement_id: requirementId,
        ...(criterionId ? { acceptance_criterion_id: criterionId } : {}),
        relation_type: relationTypes[key] ?? (record.evidence_kind === 'test_run' ? 'tests' : 'supports'),
      });
      setProviderEvidence(previous => previous.map(item => item.id === record.id
        ? { ...item, links: link.duplicate
          ? item.links.map(existing => existing.id === link.id ? link : existing)
          : [...item.links, link] }
        : item));
    } catch (reason) {
      setLinkErrors(previous => ({ ...previous, [key]: reason instanceof Error ? reason.message : 'Could not link this provider evidence.' }));
    } finally {
      setLinkBusyId('');
    }
  };

  const handleDeleteProviderEvidenceLink = async (record: ProjectProviderEvidenceRecord, linkId: string) => {
    if (!projectId) return;
    const key = `provider:${record.id}`;
    setLinkBusyId(key);
    setLinkErrors(previous => ({ ...previous, [key]: '' }));
    try {
      await deleteProjectProviderEvidenceLink(projectId, record.id, linkId);
      setProviderEvidence(previous => previous.map(item => item.id === record.id
        ? { ...item, links: item.links.filter(link => link.id !== linkId) }
        : item));
    } catch (reason) {
      setLinkErrors(previous => ({ ...previous, [key]: reason instanceof Error ? reason.message : 'Could not remove this provider evidence link.' }));
    } finally {
      setLinkBusyId('');
    }
  };

  const handleReviewProviderEvidenceLink = async (record: ProjectProviderEvidenceRecord, linkId: string) => {
    const decision = reviewDecisions[linkId];
    if (!projectId || !decision || record.status !== 'current') return;
    const key = `provider:${record.id}`;
    setLinkBusyId(key);
    setLinkErrors(previous => ({ ...previous, [key]: '' }));
    try {
      const reviewed = await reviewProjectProviderEvidenceLink(projectId, record.id, linkId, decision);
      setProviderEvidence(previous => previous.map(item => item.id === record.id
        ? { ...item, links: item.links.map(link => link.id === linkId ? reviewed : link) }
        : item));
    } catch (reason) {
      setLinkErrors(previous => ({ ...previous, [key]: reason instanceof Error ? reason.message : 'Could not save this provider-evidence review.' }));
    } finally {
      setLinkBusyId('');
    }
  };

  const handleFiles = async (fl: FileList | File[] | null) => {
    if (!fl) return;
    const selected = Array.from(fl);
    if (!selected.length) return;
    setUploadError('');
    if (!projectId) {
      setUploadError('Save the project in the first onboarding step before uploading evidence.');
      return;
    }

    const uploads = selected.map(file => ({
      file,
      id: globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`,
    }));
    setFiles(previous => [...previous, ...uploads.map(({ file, id }) => ({
      id,
      name: file.name,
      format,
      status: 'uploading' as const,
    }))]);

    await Promise.all(uploads.map(async ({ file, id }) => {
      if (file.size > MAX_EVIDENCE_FILE_BYTES) {
        setFiles(previous => previous.map(item => item.id === id
          ? { ...item, status: 'error', error: 'File exceeds the 10 MiB upload limit.' }
          : item));
        return;
      }
      try {
        const artifact = await uploadProjectEvidence(projectId, format, file);
        setFiles(previous => previous.map(item => item.id === id ? {
          ...item,
          name: artifact.filename,
          status: 'saved',
          summary: artifact.summary,
          links: artifact.links ?? [],
          duplicate: artifact.duplicate,
        } : item));
      } catch (reason) {
        setFiles(previous => previous.map(item => item.id === id ? {
          ...item,
          status: 'error',
          error: reason instanceof Error ? reason.message : 'The report could not be processed.',
        } : item));
      }
    }));
  };

  return (
    <div>
      <h2 className="ob-title">Upload project evidence</h2>
      <p className="ob-sub">Upload supported machine-readable reports. EngOS validates each file, stores its normalized summary, and uses only the measurements that report can substantiate. PDF, DOCX, and general documents are not processed in this step.</p>
      <p className="ob-compliance-note">For Dependency Audit, upload a CycloneDX/SPDX SBOM or connect and sync GitHub for a package/version/license inventory. Set the project’s allowlist or denylist in the next onboarding step; missing or unclear license evidence remains review-needed.</p>
      <div style={{ marginBottom: 16 }}>
        <div style={{ fontSize: '0.5625rem', fontWeight: 700, color: '#8ea0cd', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 8, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span>Tech Stack</span>
          {githubState.status === 'connected'
            ? <span style={{ color: 'var(--green)', fontSize: '0.5625rem', fontWeight: 600, textTransform: 'none', letterSpacing: 0 }}>✓ GitHub connected; stack awaits imported repository evidence</span>
            : <span style={{ color: 'var(--muted-2)', fontSize: '0.5625rem', fontWeight: 400, textTransform: 'none', letterSpacing: 0 }}>{githubState.status === 'unavailable' ? 'GitHub sign-in is not enabled on this EngOS server' : githubState.status === 'reconnect_required' ? 'GitHub needs to be reconnected before repository data can be used' : 'Connect GitHub in the next steps to inspect repository data'}</span>}
        </div>
        <div className="ob-chips">
          {TECH_STACK_ALL.map(s => (
            <button key={s} className={`ob-chip${selectedStack.includes(s) ? ' selected' : ''}`} onClick={() => toggleArrayField('techStack', s)}>{s}</button>
          ))}
        </div>
      </div>
      <div className="ob-field">
        <label className="ob-label" htmlFor="ob-evidence-format">Report format</label>
        <div className="ob-select-wrap">
          <select id="ob-evidence-format" className="ob-select" value={format} onChange={event => setFormat(event.target.value as EvidenceFormat)}>
            {(Object.keys(EVIDENCE_FORMAT_LABELS) as EvidenceFormat[]).map(value => (
              <option key={value} value={value}>{EVIDENCE_FORMAT_LABELS[value]}</option>
            ))}
          </select>
        </div>
      </div>
      {format === 'cucumber_messages' && (
        <div className="ob-placeholder-note">Upload a completed Cucumber `message` formatter NDJSON run. EngOS stores only outcome counts and the run timestamp—not scenario text, step output, or attachments.</div>
      )}
      <div
        className={`ob-dropzone${dragging ? ' drag' : ''}`}
        role="button"
        tabIndex={0}
        onClick={() => fileInputRef.current?.click()}
        onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); fileInputRef.current?.click(); } }}
        onDragOver={event => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={event => { event.preventDefault(); setDragging(false); void handleFiles(event.dataTransfer.files); }}
      >
        <div className="ob-dropzone-icon">📎</div>
        <div className="ob-dropzone-text">Drop reports here or click to browse</div>
        <div className="ob-dropzone-sub">{EVIDENCE_FORMAT_LABELS[format]} · up to 10 MiB per file</div>
        <input ref={fileInputRef} type="file" multiple accept={EVIDENCE_ACCEPT[format]} style={{ display: 'none' }} onChange={event => { void handleFiles(event.target.files); event.target.value = ''; }} />
      </div>
      {!projectId && <div className="ob-placeholder-note">The project is saved when you continue from Project Identity; return here after that step to upload reports.</div>}
      {uploadError && <div className="ob-integration-error" role="alert" style={{ margin: '10px 0 0' }}>{uploadError}</div>}
      {files.length > 0 && (
        <div className="ob-file-list">
          {files.some(file => file.status === 'saved') && (
            <div style={{ margin: '2px 0 10px', padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 10 }}>
              <label className="ob-label" htmlFor="ob-evidence-requirement-search">Link reports to requirements (optional)</label>
              <input
                id="ob-evidence-requirement-search"
                className="ob-input"
                value={requirementsSearch}
                onChange={event => setRequirementsSearch(event.target.value)}
                placeholder="Search requirements by title or key"
                maxLength={160}
              />
              {requirementsLoading && <div className="ob-placeholder-note">Loading requirements…</div>}
              {requirementsError && <div className="ob-integration-error" role="alert">{requirementsError}</div>}
              {!requirementsLoading && !requirementsError && requirements.length === 0 && (
                <div className="ob-placeholder-note">{requirementsSearch ? 'No matching requirements.' : 'Create or import requirements in RI before linking evidence.'}</div>
              )}
              {requirementsTruncated && <div className="ob-placeholder-note">Showing the latest 200 matching requirements; refine search to find older items.</div>}
              {criteriaTruncated && <div className="ob-placeholder-note">Some acceptance criteria are not shown; search for a narrower requirement set.</div>}
            </div>
          )}
          {files.map(f => (
            <div key={f.id} className="ob-file-item" style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto auto auto' }}>
              <span className="ob-file-name">{f.name}</span>
              <span className="ob-file-type">{EVIDENCE_FORMAT_LABELS[f.format]}</span>
              <span className="ob-file-status" style={{ color: f.status === 'error' ? 'var(--red)' : f.status === 'uploading' ? 'var(--muted)' : 'var(--green)' }}>
                {f.status === 'uploading' ? 'Uploading…' : f.status === 'error' ? 'Failed' : f.duplicate ? 'Already saved' : 'Saved'}
              </span>
              {f.status === 'error' && <button className="ob-file-remove" aria-label={`Dismiss ${f.name}`} onClick={() => removeFile(f.id)}>×</button>}
              {f.status === 'saved' && <div style={{ gridColumn: '1 / -1', color: 'var(--muted-2)', fontSize: '0.625rem' }}>{summarizeEvidence(f)}</div>}
              {f.status === 'saved' && requirements.length > 0 && (
                <div style={{ gridColumn: '1 / -1', display: 'grid', gridTemplateColumns: 'minmax(160px, 1fr) minmax(140px, 1fr) minmax(110px, auto) auto', gap: 8, alignItems: 'center', marginTop: 8 }}>
                  <select
                    className="ob-select"
                    aria-label={`Requirement for ${f.name}`}
                    value={selectedRequirementIds[f.id] ?? ''}
                    onChange={event => {
                      const value = event.target.value;
                      setSelectedRequirementIds(previous => ({ ...previous, [f.id]: value }));
                      setSelectedCriterionIds(previous => ({ ...previous, [f.id]: '' }));
                    }}
                  >
                    <option value="">Select requirement…</option>
                    {requirements.map(requirement => (
                      <option key={requirement.id} value={requirement.id}>
                        {requirement.external_key ? `${requirement.external_key} · ` : ''}{requirement.title}
                      </option>
                    ))}
                  </select>
                  <select
                    className="ob-select"
                    aria-label={`Acceptance criterion for ${f.name}`}
                    value={selectedCriterionIds[f.id] ?? ''}
                    disabled={!selectedRequirementIds[f.id]}
                    onChange={event => setSelectedCriterionIds(previous => ({ ...previous, [f.id]: event.target.value }))}
                  >
                    <option value="">Requirement-level link</option>
                    {(requirements.find(item => item.id === selectedRequirementIds[f.id])?.acceptance_criteria ?? []).map(criterion => (
                      <option key={criterion.id} value={criterion.id}>{criterion.text}</option>
                    ))}
                  </select>
                  <select
                    className="ob-select"
                    aria-label={`Evidence relationship for ${f.name}`}
                    value={relationTypes[f.id] ?? 'supports'}
                    onChange={event => setRelationTypes(previous => ({ ...previous, [f.id]: event.target.value as EvidenceRelationType }))}
                  >
                    <option value="supports">Supports</option>
                    <option value="tests">Tests</option>
                    <option value="implements">Implements</option>
                    <option value="references">References</option>
                  </select>
                  <button type="button" className="ob-integration-secondary" disabled={!selectedRequirementIds[f.id] || linkBusyId === f.id} onClick={() => void handleCreateEvidenceLink(f)}>
                    {linkBusyId === f.id ? 'Saving…' : 'Link'}
                  </button>
                </div>
              )}
              {(f.links ?? []).map(link => (
                <div key={link.id} style={{ gridColumn: '1 / -1', marginTop: 5, color: 'var(--muted-2)', fontSize: '0.625rem' }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <span>{link.relation_type} · {link.requirement_title}{link.acceptance_criterion_text ? ` · ${link.acceptance_criterion_text}` : ''}</span>
                    <button type="button" className="ob-file-remove" aria-label={`Unlink ${f.name} from ${link.requirement_title}`} disabled={linkBusyId === f.id} onClick={() => void handleDeleteEvidenceLink(f, link.id)}>Unlink</button>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginTop: 5 }}>
                    <span>
                      Review: {link.review
                        ? `${link.review.decision.replace('_', ' ')}${link.review.is_current ? '' : ' · stale'}`
                        : 'awaiting review'}
                      {link.review?.reviewed_at ? ` · ${new Date(link.review.reviewed_at).toLocaleDateString()}` : ''}
                    </span>
                    {canReviewEvidence && (
                      <>
                        <select
                          className="ob-select"
                          aria-label={`Review decision for ${f.name} linked to ${link.requirement_title}`}
                          value={reviewDecisions[link.id] ?? ''}
                          onChange={event => setReviewDecisions(previous => ({ ...previous, [link.id]: event.target.value as EvidenceReviewDecision | '' }))}
                          style={{ width: 150, padding: '4px 8px' }}
                        >
                          <option value="">Record review…</option>
                          {canApproveEvidence && <option value="approved">Approved</option>}
                          <option value="needs_changes">Needs changes</option>
                          {canApproveEvidence && <option value="rejected">Rejected</option>}
                        </select>
                        <button type="button" className="ob-integration-secondary" disabled={!reviewDecisions[link.id] || linkBusyId === f.id} onClick={() => void handleReviewEvidenceLink(f, link.id)}>
                          {linkBusyId === f.id ? 'Saving…' : 'Save review'}
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
              {linkErrors[f.id] && <div role="alert" style={{ gridColumn: '1 / -1', color: 'var(--red)', fontSize: '0.625rem' }}>{linkErrors[f.id]}</div>}
              {f.error && <div role="alert" style={{ gridColumn: '1 / -1', color: 'var(--red)', fontSize: '0.625rem' }}>{f.error}</div>}
            </div>
          ))}
        </div>
      )}
      <div className="ob-file-list" style={{ marginTop: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginBottom: 8 }}>
          <div>
            <div className="ob-label" style={{ marginBottom: 3 }}>Connected provider evidence</div>
            <div className="ob-placeholder-note">Azure Pipelines and TestRail provide per-test outcomes for up to the 25 latest completed runs per selected project; only complete current inventories can be linked to an approved automation script. Run summaries alone do not count as case-level execution evidence. Azure requires Test Management: Read. Current Azure Pipelines/TestRail run summaries, Azure Pipelines/GitHub Actions build artifacts, GitHub Code Scanning/Dependabot findings, and GitHub/GitLab deployment attempts can also be linked to requirements. GitHub security evidence requires Code scanning alerts: read with Code Scanning enabled or Dependabot alerts: read. Build artifact metadata uses the 25 latest completed builds/runs and requires Azure Build: read or GitHub Actions: read; EngOS does not download artifact files or retain download URLs. Only complete inventories from the latest successful selected-source sync are eligible.</div>
          </div>
          <button type="button" className="ob-integration-secondary" disabled={!projectId || providerEvidenceRefreshing} onClick={() => void refreshProviderEvidence()}>
            {providerEvidenceRefreshing ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
        {providerEvidenceRefreshError && <div className="ob-integration-error" role="alert">{providerEvidenceRefreshError}</div>}
        {providerEvidenceInventories.map(inventory => (
          <div key={`${inventory.provider}-${inventory.evidence_kind}-${inventory.resource_id ?? inventory.resource_name}`} className="ob-placeholder-note" style={{ marginBottom: 6 }}>
            {inventory.provider.replaceAll('_', ' ')} · {inventory.evidence_kind.replaceAll('_', ' ')} · {inventory.resource_name} · {inventory.status === 'current' ? `${inventory.record_count} current record${inventory.record_count === 1 ? '' : 's'}` : inventory.reason || 'Inventory unavailable'}
            {inventory.synced_at ? ` · synced ${new Date(inventory.synced_at).toLocaleString()}` : ''}
          </div>
        ))}
        {!providerEvidence.length && !providerEvidenceInventories.length && (
          <div className="ob-placeholder-note">No supported provider evidence inventory is available yet. Connect and select Azure Pipelines, GitHub Actions, TestRail, a GitHub repository, or a GitLab project; complete a sync with the required permissions, then refresh.</div>
        )}
        {providerEvidence.map(record => {
          const key = `provider:${record.id}`;
          const providerName = record.provider === 'azure_pipelines' ? 'Azure Pipelines' : record.provider === 'github_actions' ? 'GitHub Actions' : record.provider === 'testrail' ? 'TestRail' : record.provider === 'gitlab' ? 'GitLab' : 'GitHub';
          const evidenceKindName = record.evidence_kind.replaceAll('_', ' ');
          const defaultRelation = record.evidence_kind === 'test_run' ? 'tests' : 'supports';
          return (
            <div key={record.id} className="ob-file-item" style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto auto' }}>
              <span className="ob-file-name">{record.title}</span>
              <span className="ob-file-type">{providerName} · {evidenceKindName} · {record.resource_name}</span>
              <span className="ob-file-status" style={{ color: record.status === 'current' ? 'var(--green)' : 'var(--amber)' }}>
                {record.status === 'current' ? 'Current' : 'Stale'}
              </span>
              {record.source_updated_at && <div style={{ gridColumn: '1 / -1', color: 'var(--muted-2)', fontSize: '0.625rem' }}>Provider updated {new Date(record.source_updated_at).toLocaleString()}</div>}
              {record.reason && <div style={{ gridColumn: '1 / -1', color: 'var(--muted-2)', fontSize: '0.625rem' }}>{record.reason}</div>}
              {record.status === 'current' && requirements.length > 0 && (
                <div style={{ gridColumn: '1 / -1', display: 'grid', gridTemplateColumns: 'minmax(160px, 1fr) minmax(140px, 1fr) minmax(110px, auto) auto', gap: 8, alignItems: 'center', marginTop: 8 }}>
                  <select
                    className="ob-select"
                    aria-label={`Requirement for ${record.title}`}
                    value={selectedRequirementIds[key] ?? ''}
                    onChange={event => {
                      const value = event.target.value;
                      setSelectedRequirementIds(previous => ({ ...previous, [key]: value }));
                      setSelectedCriterionIds(previous => ({ ...previous, [key]: '' }));
                    }}
                  >
                    <option value="">Select requirement…</option>
                    {requirements.map(requirement => (
                      <option key={requirement.id} value={requirement.id}>
                        {requirement.external_key ? `${requirement.external_key} · ` : ''}{requirement.title}
                      </option>
                    ))}
                  </select>
                  <select
                    className="ob-select"
                    aria-label={`Acceptance criterion for ${record.title}`}
                    value={selectedCriterionIds[key] ?? ''}
                    disabled={!selectedRequirementIds[key]}
                    onChange={event => setSelectedCriterionIds(previous => ({ ...previous, [key]: event.target.value }))}
                  >
                    <option value="">Requirement-level link</option>
                    {(requirements.find(item => item.id === selectedRequirementIds[key])?.acceptance_criteria ?? []).map(criterion => (
                      <option key={criterion.id} value={criterion.id}>{criterion.text}</option>
                    ))}
                  </select>
                  <select
                    className="ob-select"
                    aria-label={`Evidence relationship for ${record.title}`}
                    value={relationTypes[key] ?? defaultRelation}
                    onChange={event => setRelationTypes(previous => ({ ...previous, [key]: event.target.value as EvidenceRelationType }))}
                  >
                    <option value="tests">Tests</option>
                    <option value="supports">Supports</option>
                    <option value="implements">Implements</option>
                    <option value="references">References</option>
                  </select>
                  <button type="button" className="ob-integration-secondary" disabled={!selectedRequirementIds[key] || linkBusyId === key} onClick={() => void handleCreateProviderEvidenceLink(record)}>
                    {linkBusyId === key ? 'Saving…' : 'Link'}
                  </button>
                </div>
              )}
              {record.links.map(link => (
                <div key={link.id} style={{ gridColumn: '1 / -1', marginTop: 5, color: 'var(--muted-2)', fontSize: '0.625rem' }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <span>{link.relation_type} · {link.requirement_title}{link.acceptance_criterion_text ? ` · ${link.acceptance_criterion_text}` : ''}</span>
                    <button type="button" className="ob-file-remove" aria-label={`Unlink ${record.title} from ${link.requirement_title}`} disabled={linkBusyId === key} onClick={() => void handleDeleteProviderEvidenceLink(record, link.id)}>Unlink</button>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginTop: 5 }}>
                    <span>
                      Review: {link.review
                        ? `${link.review.decision.replace('_', ' ')}${link.review.is_current ? '' : ' · stale'}`
                        : 'awaiting review'}
                      {link.review?.reviewed_at ? ` · ${new Date(link.review.reviewed_at).toLocaleDateString()}` : ''}
                      {link.source_current === false ? ' · source no longer current' : ''}
                    </span>
                    {canReviewEvidence && record.status === 'current' && (
                      <>
                        <select
                          className="ob-select"
                          aria-label={`Review decision for ${record.title} linked to ${link.requirement_title}`}
                          value={reviewDecisions[link.id] ?? ''}
                          onChange={event => setReviewDecisions(previous => ({ ...previous, [link.id]: event.target.value as EvidenceReviewDecision | '' }))}
                          style={{ width: 150, padding: '4px 8px' }}
                        >
                          <option value="">Record review…</option>
                          {canApproveEvidence && <option value="approved">Approved</option>}
                          <option value="needs_changes">Needs changes</option>
                          {canApproveEvidence && <option value="rejected">Rejected</option>}
                        </select>
                        <button type="button" className="ob-integration-secondary" disabled={!reviewDecisions[link.id] || linkBusyId === key} onClick={() => void handleReviewProviderEvidenceLink(record, link.id)}>
                          {linkBusyId === key ? 'Saving…' : 'Save review'}
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
              {linkErrors[key] && <div role="alert" style={{ gridColumn: '1 / -1', color: 'var(--red)', fontSize: '0.625rem' }}>{linkErrors[key]}</div>}
            </div>
          );
        })}
      </div>
    </div>
  );
};

/* ── Step 3: Compliance & Regulatory ── */
const COMPLIANCE_FRAMEWORKS = ['GDPR', 'SOX', 'PCI-DSS', 'HIPAA', 'SOC 2', 'ISO 27001', 'FCA', 'None'];
const DATA_TYPES = ['Personal data', 'Financial data', 'Health records', 'Payment data', 'No sensitive data'];
const COMPLIANCE_EVIDENCE_SOURCES = [
  { value: 'github_code_scanning', label: 'GitHub Code Scanning' },
  { value: 'github_dependabot', label: 'GitHub Dependabot' },
  { value: 'github_branch_protection', label: 'GitHub branch inventory' },
  { value: 'github_release_attestation', label: 'GitHub release attestations' },
  { value: 'sarif_report', label: 'Validated SARIF report' },
  { value: 'sbom', label: 'Validated CycloneDX/SPDX or GitHub dependency graph' },
];
type ComplianceControlMappingRow = {
  framework: string;
  controlId: string;
  title: string;
  evidenceSource: string;
};

type DependencyLicensePolicy = {
  mode?: 'allowlist' | 'denylist';
  allow?: string[];
  deny?: string[];
};

const Step3: React.FC<StepProps> = ({ data, update, toggleArrayField }) => {
  const selectedFrameworks = ((data.compliance as string[]) || []).filter(framework => framework !== 'None');
  const mappings = Array.isArray(data.complianceControlMappings)
    ? data.complianceControlMappings as ComplianceControlMappingRow[]
    : [];
  const licensePolicy = data.licensePolicy && typeof data.licensePolicy === 'object'
    ? data.licensePolicy as DependencyLicensePolicy
    : {};
  const policyMode = licensePolicy.mode === 'allowlist' || licensePolicy.mode === 'denylist'
    ? licensePolicy.mode
    : '';
  const policyValues = policyMode === 'allowlist'
    ? licensePolicy.allow ?? []
    : policyMode === 'denylist'
      ? licensePolicy.deny ?? []
      : [];
  const updateLicensePolicy = (mode: 'allowlist' | 'denylist', text: string) => {
    const values = text.split(/[\n,]/).map(value => value.trim()).filter(Boolean);
    update('licensePolicy', mode === 'allowlist'
      ? { mode, allow: values, deny: [] }
      : { mode, allow: [], deny: values });
  };
  const toggleFramework = (framework: string) => {
    const current = (data.compliance as string[]) || [];
    const next = current.includes(framework)
      ? current.filter(item => item !== framework)
      : [...current, framework];
    update('compliance', next);
    if (!next.includes(framework)) {
      update('complianceControlMappings', mappings.filter(mapping => mapping.framework !== framework));
    }
  };
  const updateMapping = (index: number, fields: Partial<ComplianceControlMappingRow>) => {
    update('complianceControlMappings', mappings.map((mapping, itemIndex) => (
      itemIndex === index ? { ...mapping, ...fields } : mapping
    )));
  };
  const addMapping = () => {
    const framework = selectedFrameworks[0];
    if (!framework) return;
    update('complianceControlMappings', [
      ...mappings,
      { framework, controlId: '', title: '', evidenceSource: COMPLIANCE_EVIDENCE_SOURCES[0].value },
    ]);
  };

  return (
  <div>
    <h2 className="ob-title">Compliance &amp; regulatory context</h2>
    <p className="ob-sub">Every requirement generated will be tagged automatically from day one — no retrofitting later.</p>
    <div className="ob-field">
      <label className="ob-label">Applicable frameworks</label>
      <div className="ob-chips">
        {COMPLIANCE_FRAMEWORKS.map(f => (
          <button key={f} className={`ob-chip${((data.compliance as string[]) || []).includes(f) ? ' selected' : ''}`} onClick={() => toggleFramework(f)}>{f}</button>
        ))}
      </div>
    </div>
    <div className="ob-field">
      <label className="ob-label">Data types involved</label>
      <div className="ob-chips">
        {DATA_TYPES.map(f => (
          <button key={f} className={`ob-chip${((data.dataTypes as string[]) || []).includes(f) ? ' selected' : ''}`} onClick={() => toggleArrayField('dataTypes', f)}>{f}</button>
        ))}
      </div>
    </div>
    <div className="ob-field">
      <label className="ob-label" htmlFor="ob-license-policy-mode">Dependency license policy (optional)</label>
      <p className="ob-compliance-note">Choose one policy and enter exact SPDX IDs or expressions, one per line. EngOS compares declared evidence only; it does not interpret compound expressions or provide a legal compliance verdict.</p>
      <div className="ob-select-wrap">
        <select
          id="ob-license-policy-mode"
          className="ob-select"
          value={policyMode}
          onChange={event => {
            const mode = event.target.value as 'allowlist' | 'denylist' | '';
            if (!mode) update('licensePolicy', null);
            else update('licensePolicy', { mode, allow: [], deny: [] });
          }}
        >
          <option value="">No license policy</option>
          <option value="allowlist">Allow only listed licenses</option>
          <option value="denylist">Flag listed restricted licenses</option>
        </select>
      </div>
      {policyMode && (
        <div style={{ marginTop: 10 }}>
          <label className="ob-label" htmlFor="ob-license-policy-values">
            {policyMode === 'allowlist' ? 'Allowed license IDs or expressions' : 'Restricted license IDs or expressions'}
          </label>
          <textarea
            id="ob-license-policy-values"
            className="ob-input"
            rows={4}
            maxLength={10000}
            value={policyValues.join('\n')}
            placeholder={policyMode === 'allowlist' ? 'MIT\nApache-2.0' : 'GPL-3.0-only\nAGPL-3.0-only'}
            onChange={event => updateLicensePolicy(policyMode, event.target.value)}
          />
          <div className="ob-hint">A saved policy needs at least one exact entry. The audit reports restricted and review-needed packages separately.</div>
        </div>
      )}
    </div>
    <div className="ob-field">
      <label className="ob-label">Control-to-evidence mappings (optional)</label>
      <p className="ob-compliance-note">Map your own control references to evidence sources selected in this project. EngOS reports evidence presence only; it does not assess control effectiveness or certify compliance.</p>
      {selectedFrameworks.length === 0 ? (
        <div className="ob-compliance-empty">Select an applicable framework to add control mappings.</div>
      ) : (
        <>
          {mappings.map((mapping, index) => (
            <div className="ob-control-map" key={`${mapping.framework}-${mapping.controlId}-${index}`}>
              <div className="ob-field">
                <label className="ob-label" htmlFor={`compliance-framework-${index}`}>Framework</label>
                <div className="ob-select-wrap">
                  <select id={`compliance-framework-${index}`} className="ob-select"
                    value={mapping.framework || selectedFrameworks[0]}
                    onChange={event => updateMapping(index, { framework: event.target.value })}>
                    {selectedFrameworks.map(framework => <option key={framework} value={framework}>{framework}</option>)}
                  </select>
                </div>
              </div>
              <div className="ob-field">
                <label className="ob-label" htmlFor={`compliance-control-id-${index}`}>Control reference</label>
                <input id={`compliance-control-id-${index}`} className="ob-input" maxLength={80}
                  placeholder="e.g. CC7.1" value={mapping.controlId || ''}
                  onChange={event => updateMapping(index, { controlId: event.target.value })} />
              </div>
              <div className="ob-field ob-control-map-title">
                <label className="ob-label" htmlFor={`compliance-control-title-${index}`}>Control name</label>
                <input id={`compliance-control-title-${index}`} className="ob-input" maxLength={160}
                  placeholder="Name from your assessment" value={mapping.title || ''}
                  onChange={event => updateMapping(index, { title: event.target.value })} />
              </div>
              <div className="ob-field ob-control-map-source">
                <label className="ob-label" htmlFor={`compliance-evidence-source-${index}`}>Evidence source</label>
                <div className="ob-select-wrap">
                  <select id={`compliance-evidence-source-${index}`} className="ob-select"
                    value={mapping.evidenceSource || COMPLIANCE_EVIDENCE_SOURCES[0].value}
                    onChange={event => updateMapping(index, { evidenceSource: event.target.value })}>
                    {COMPLIANCE_EVIDENCE_SOURCES.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                  </select>
                </div>
              </div>
              <button type="button" className="ob-control-map-remove"
                aria-label={`Remove control mapping ${index + 1}`}
                onClick={() => update('complianceControlMappings', mappings.filter((_, itemIndex) => itemIndex !== index))}>Remove</button>
            </div>
          ))}
          <button type="button" className="ob-add-btn" onClick={addMapping}>+ Add control mapping</button>
        </>
      )}
    </div>
    <div className="ob-row">
      <div className="ob-field">
        <label className="ob-label">Jurisdiction</label>
        <CustomSelect portal defaultValue={(data.jurisdiction as string) || 'global'} onChange={e => update('jurisdiction', e.target.value)}>
          <option value="global">Global</option><option value="eu">EU only</option><option value="us">US only</option><option value="uk">UK only</option>
        </CustomSelect>
      </div>
      <div className="ob-field">
        <label className="ob-label">Audit trail required?</label>
        <CustomSelect portal defaultValue={(data.auditRequired as string) || 'yes'} onChange={e => update('auditRequired', e.target.value)}>
          <option value="yes">Yes</option><option value="no">No</option><option value="unsure">Unsure</option>
        </CustomSelect>
      </div>
    </div>
  </div>
  );
};

/* ── Step 4: Connect Jira / ADO ── */
const Step4: React.FC<StepProps> = ({ simulateConnect, connecting, integrations, integrationProviders, integrationCatalogLoading, integrationCatalogError, manageIdentityMappings }) => (
  <div>
    <h2 className="ob-title">Connect your backlog</h2>
    <p className="ob-sub">Sign in with a provider that EngOS has enabled, approve read-only access, and select the projects and boards to sync.</p>
    <IntegrationConnectionCard providerId="jira" integrationProviders={integrationProviders} integrations={integrations} catalogLoading={integrationCatalogLoading} catalogError={integrationCatalogError} connecting={Boolean(connecting.jira)} name="Jira Cloud" description="Discover Jira projects and select sources EngOS may read" icon="Ji" iconBackground="rgba(255,200,80,0.15)" iconColor="#f0a800" onConnect={simulateConnect} onManage={manageIdentityMappings} />
    <IntegrationConnectionCard providerId="azure_devops" integrationProviders={integrationProviders} integrations={integrations} catalogLoading={integrationCatalogLoading} catalogError={integrationCatalogError} connecting={Boolean(connecting.azure_devops || connecting.ado)} name="Azure DevOps" description="Discover organization projects and select sources for read-only sync" icon="ADO" iconBackground="rgba(0,120,212,0.15)" iconColor="#0078d4" onConnect={simulateConnect} onManage={manageIdentityMappings} />
  </div>
);

/* ── Chip helpers ── */
/* ── Step 5: Communication Channels ── */
const COMM_CHANNELS = [
  { key: 'slack', icon: 'Sl', bg: 'rgba(74,196,130,0.15)', color: '#4ac482', name: 'Slack', desc: 'Scans channels for feature requests and decisions',
    channels: [] },
  { key: 'teams', icon: 'Ms', bg: 'rgba(111,146,255,0.15)', color: '#6f92ff', name: 'Microsoft Teams', desc: 'Monitors channels and extracts requirement signals',
    channels: [] },
  { key: 'gmail', icon: 'Gm', bg: 'rgba(229,108,115,0.15)', color: '#e56c73', name: 'Gmail', desc: 'Read-only scan for requirement-related emails', channels: [] },
  { key: 'outlook', icon: 'Ol', bg: 'rgba(111,146,255,0.15)', color: '#6f92ff', name: 'Outlook', desc: 'Read-only scan for requirement-related emails', channels: [] },
  { key: 'zoom', icon: 'Zm', bg: 'rgba(81,208,139,0.15)', color: '#51d08b', name: 'Zoom', desc: 'Discover recordings and related project activity', channels: [] },
  { key: 'meet', icon: 'Gm', bg: 'rgba(66,133,244,0.15)', color: '#4285f4', name: 'Google Meet', desc: 'Discover meeting assets accessible to the connected account', channels: [] },
];

const Step5: React.FC<StepProps> = ({ simulateConnect, connecting, integrations, integrationProviders, integrationCatalogLoading, integrationCatalogError, manageIdentityMappings }) => (
  <div>
    <h2 className="ob-title">Connect communication channels</h2>
    <p className="ob-sub">RI Chat monitors these passively — scanning for requirement signals and decisions. Select channels to monitor after connecting.</p>
    {COMM_CHANNELS.map(channel => <IntegrationConnectionCard key={channel.key} providerId={PROVIDER_BY_ONBOARDING_KEY[channel.key]} integrationProviders={integrationProviders} integrations={integrations} catalogLoading={integrationCatalogLoading} catalogError={integrationCatalogError} connecting={Boolean(connecting[channel.key])} name={channel.name} description={channel.desc} icon={channel.icon} iconBackground={channel.bg} iconColor={channel.color} onConnect={simulateConnect} onManage={manageIdentityMappings} />)}
  </div>
);

/* ── Step 6: Codebase & Integrations ── */
const Step6: React.FC<StepProps> = ({ simulateConnect, connecting, integrations, integrationProviders, integrationCatalogLoading, integrationCatalogError, manageIdentityMappings }) => (
  <div>
    <h2 className="ob-title">Codebase &amp; integrations</h2>
    <p className="ob-sub">Link code and design sources. EngOS will discover real repositories and files after credential verification; source access remains read-only.</p>
    <IntegrationConnectionCard providerId="github" integrationProviders={integrationProviders} integrations={integrations} catalogLoading={integrationCatalogLoading} catalogError={integrationCatalogError} connecting={Boolean(connecting.github)} name="GitHub" description="Indexes codebase, detects tech stack, builds traceability graph" icon="GH" iconBackground="rgba(130,145,190,0.15)" iconColor="#8291be" onConnect={simulateConnect} onManage={manageIdentityMappings} />
    <ConnectedResourceSummary integrations={integrations} providers={['github_actions']} />
    <p className="ob-integration-readiness-note" style={{ marginTop: 8 }}>
      To populate Secrets Scan, the GitHub connection needs the repository Secret scanning alerts: read permission and required repository-admin access for each selected repository. Missing access stays N/A; secret values are never stored.
    </p>
    <IntegrationConnectionCard providerId="figma" integrationProviders={integrationProviders} integrations={integrations} catalogLoading={integrationCatalogLoading} catalogError={integrationCatalogError} connecting={Boolean(connecting.figma)} name="Figma" description="Reads design files as evidence for AC generation" icon="Fi" iconBackground="rgba(229,108,115,0.15)" iconColor="#e56c73" onConnect={simulateConnect} onManage={manageIdentityMappings} />
  </div>
);

/* ── Step 7: Deployment & Infrastructure ── */
const CLOUD_PROVIDERS = [
  { key: 'aws', icon: 'AWS', bg: 'rgba(255,153,0,0.15)', color: '#ff9900', name: 'Amazon Web Services' },
  { key: 'gcp', icon: 'GCP', bg: 'rgba(66,133,244,0.15)', color: '#4285f4', name: 'Google Cloud' },
  { key: 'azure', icon: 'AZ', bg: 'rgba(0,120,212,0.15)', color: '#0078d4', name: 'Microsoft Azure' },
];

const Step7: React.FC<StepProps> = ({ simulateConnect, connecting, integrations, integrationProviders, integrationCatalogLoading, integrationCatalogError, manageIdentityMappings }) => (
  <div>
    <h2 className="ob-title">Deployment &amp; infrastructure</h2>
    <p className="ob-sub">Connect cloud, CI/CD, and operations providers. Only accounts and resources discovered from verified credentials are shown.</p>
    {CLOUD_PROVIDERS.map(provider => {
      return (
        <IntegrationConnectionCard key={provider.key} providerId={provider.key} integrationProviders={integrationProviders} integrations={integrations} catalogLoading={integrationCatalogLoading} catalogError={integrationCatalogError} connecting={Boolean(connecting[provider.key])} name={provider.name} description="Sign in, approve read-only access, and choose discovered resources" icon={provider.icon} iconBackground={provider.bg} iconColor={provider.color} onConnect={simulateConnect} onManage={manageIdentityMappings} />
      );
    })}
    <button type="button" className="ob-integration-secondary" onClick={() => simulateConnect('catalog')}>Connect CI/CD, monitoring, or another source</button>
    <ConnectedResourceSummary integrations={integrations} providers={['gitlab_ci', 'testrail']} onManageIdentityMappings={manageIdentityMappings} />
    <div className="ob-integration-readonly" style={{ marginTop: 8 }}>CI/CD, monitoring, evidence formats, and additional project systems are available in the integration catalog.</div>
  </div>
  );

/* ── Step 8: Team & Stakeholders ── */
const ROLES_LIST: Array<[string, string]> = [
  ['ba', 'BA / PO'], ['dev', 'Developer'], ['qa', 'QA Engineer'], ['qa-lead', 'QA Lead'], ['sdet', 'SDET'],
  ['release', 'Release Manager'], ['devsecops', 'DevSecOps'], ['em', 'Eng Manager'], ['stakeholder', 'Stakeholder'],
];
const GATE_APPROVER_ROLES = ['Developer', 'Eng Manager', 'BA / PO', 'QA Lead', 'Release Manager', 'DevSecOps'];
const gateApproverRole = (value: unknown): string => {
  const role = typeof value === 'string' ? value.trim() : '';
  const normalized = ({
    'lead developer': 'Developer',
    'engineering manager': 'Eng Manager',
    'product owner': 'BA / PO',
  } as Record<string, string>)[role.toLocaleLowerCase()] || role;
  return GATE_APPROVER_ROLES.includes(normalized) ? normalized : 'Developer';
};

const Step8: React.FC<StepProps> = ({
  data,
  update,
  toggleArrayField,
  members,
  updateMember,
  addMember,
  projectId,
  kpiSources,
  kpiLoading,
  releaseGatePolicies,
  setReleaseGatePolicies,
  gatePoliciesLoading,
  gatePoliciesCanManage,
}) => (
  <div>
    <h2 className="ob-title">Your team &amp; stakeholders</h2>
    <p className="ob-sub">Set team role and routing defaults. Release approvals are assigned to named, active workspace members in the Release view; these persona entries are not invitations or approval decisions.</p>
    <div>
      {members.map((m, i) => (
        <div key={i} className="ob-member-row">
          <input className="ob-input" placeholder="Email address" value={m.email} onChange={e => updateMember(i, 'email', e.target.value)} />
          <CustomSelect portal style={{ width: 160 }} value={m.role} onChange={e => updateMember(i, 'role', e.target.value)}>
            {ROLES_LIST.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </CustomSelect>
        </div>
      ))}
    </div>
    <button className="ob-add-btn" onClick={addMember}>+ Add team member</button>
    <div className="ob-field" style={{ marginTop: 14 }}>
      <label className="ob-label">Preferred role for gate overrides</label>
      <CustomSelect portal value={gateApproverRole(data.gateApprover)} onChange={e => update('gateApprover', e.target.value)}>
        <option>Developer</option><option>Eng Manager</option><option>BA / PO</option><option>QA Lead</option><option>Release Manager</option><option>DevSecOps</option>
      </CustomSelect>
      <div className="ob-integration-readonly">This role is a default only. Each request still requires a specific active workspace member, and the assigned person records the decision.</div>
    </div>
    <div className="ob-field" style={{ marginTop: 14 }}>
      <label className="ob-label">Evidence-based release gates</label>
      <div className="ob-integration-readonly" style={{ marginBottom: 10 }}>
        Configure numeric thresholds against measured project sources. CI pass rate requires every run in the latest complete selected Azure Pipelines/GitHub Actions windows to have a recognized terminal outcome; active or unknown outcomes need data. Numeric deployment-success gates use terminal outcomes in complete selected GitHub/GitLab windows and remain resource-window aggregates. The Release workflow separately matches observed deployments to an exact entered provider ref or commit SHA and target environment; no match or incomplete status data stays N/A. This describes observed attempts, not complete service coverage. Security gates measure open findings only, not a comprehensive security verdict. None of these gates replaces provider-required checks, named approvals, rollback execution, or release authorization.
      </div>
      {gatePoliciesLoading ? (
        <div className="ob-placeholder-note">Loading saved release-gate policies…</div>
      ) : (
        <>
          {releaseGatePolicies.map((policy, index) => {
            const source = kpiSources.find(option => option.id === policy.source);
            const availableSources = kpiSources.filter(option => policy.family === 'security'
              ? option.id === 'security_findings'
              : option.id !== 'security_findings');
            return (
              <div key={`${policy.name}-${index}`} className="ob-kpi-row ob-gate-row">
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`release-gate-name-${index}`}>Gate name</label>
                  <input
                    id={`release-gate-name-${index}`}
                    className="ob-input"
                    maxLength={80}
                    value={policy.name}
                    disabled={!gatePoliciesCanManage}
                    onChange={event => setReleaseGatePolicies(current => current.map((item, itemIndex) => itemIndex === index ? { ...item, name: event.target.value } : item))}
                  />
                </div>
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`release-gate-family-${index}`}>Gate family</label>
                  <div className="ob-select-wrap">
                    <select
                      id={`release-gate-family-${index}`}
                      className="ob-select"
                      value={policy.family}
                      disabled={!gatePoliciesCanManage}
                      onChange={event => {
                        const family = event.target.value as ReleaseGatePolicy['family'];
                        setReleaseGatePolicies(current => current.map((item, itemIndex) => {
                          if (itemIndex !== index) return item;
                          const nextSource = family === 'security'
                            ? kpiSources.find(option => option.id === 'security_findings')
                            : (item.source === 'security_findings'
                              ? kpiSources.find(option => option.id === 'requirements_readiness')
                              : kpiSources.find(option => option.id === item.source));
                          return nextSource ? {
                            ...item,
                            family,
                            source: nextSource.id,
                            operator: nextSource.unit === 'percent' ? 'at_least' : 'at_most',
                            threshold: nextSource.unit === 'percent' ? 80 : 0,
                          } : { ...item, family };
                        }));
                      }}
                    >
                      <option value="quality">Quality</option>
                      <option value="team">Team</option>
                      <option value="promotion">Promotion</option>
                      <option value="security">Security</option>
                    </select>
                  </div>
                </div>
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`release-gate-source-${index}`}>Measured source</label>
                  <div className="ob-select-wrap">
                    <select
                      id={`release-gate-source-${index}`}
                      className="ob-select"
                      value={policy.source}
                      disabled={!gatePoliciesCanManage || availableSources.length === 0}
                      onChange={event => {
                        const nextSource = kpiSources.find(option => option.id === event.target.value);
                        if (!nextSource) return;
                        setReleaseGatePolicies(current => current.map((item, itemIndex) => itemIndex === index ? {
                          ...item,
                          source: nextSource.id,
                          operator: nextSource.unit === 'percent' ? 'at_least' : 'at_most',
                          threshold: nextSource.unit === 'percent' ? 80 : 0,
                        } : item));
                      }}
                    >
                      {availableSources.map(option => <option key={option.id} value={option.id}>{option.label} · {option.unit === 'percent' ? '%' : 'count'}</option>)}
                    </select>
                  </div>
                </div>
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`release-gate-operator-${index}`}>Rule</label>
                  <div className="ob-select-wrap">
                    <select
                      id={`release-gate-operator-${index}`}
                      className="ob-select"
                      value={policy.operator}
                      disabled={!gatePoliciesCanManage}
                      onChange={event => setReleaseGatePolicies(current => current.map((item, itemIndex) => itemIndex === index ? { ...item, operator: event.target.value as ReleaseGatePolicy['operator'] } : item))}
                    >
                      <option value="at_least">At least</option>
                      <option value="at_most">At most</option>
                    </select>
                  </div>
                </div>
                <div className="ob-field">
                  <label className="ob-label" htmlFor={`release-gate-threshold-${index}`}>Threshold {source?.unit === 'percent' ? '(%)' : '(count)'}</label>
                  <input
                    id={`release-gate-threshold-${index}`}
                    className="ob-input"
                    type="number"
                    min={0}
                    max={source?.unit === 'percent' ? 100 : 1_000_000}
                    step={source?.unit === 'percent' ? 0.1 : 1}
                    value={policy.threshold}
                    disabled={!gatePoliciesCanManage}
                    onChange={event => setReleaseGatePolicies(current => current.map((item, itemIndex) => itemIndex === index ? { ...item, threshold: Number(event.target.value) } : item))}
                  />
                </div>
                <button
                  type="button"
                  className="ob-kpi-remove"
                  disabled={!gatePoliciesCanManage}
                  onClick={() => setReleaseGatePolicies(current => current.filter((_, itemIndex) => itemIndex !== index))}
                >Remove</button>
              </div>
            );
          })}
          {releaseGatePolicies.length === 0 && <div className="ob-placeholder-note">No release gates configured. Add one to evaluate a release from measured project data.</div>}
          {!gatePoliciesCanManage && <div className="ob-integration-readonly">Only a Release Manager, Eng Manager, or Admin can change these policies. Existing policies are shown read-only.</div>}
          {kpiLoading && <div className="ob-placeholder-note">Loading the supported metric sources…</div>}
          {!kpiLoading && kpiSources.length === 0 && <div className="ob-integration-readonly">No supported measured sources are available for gate configuration.</div>}
          <button
            type="button"
            className="ob-add-btn"
            disabled={!gatePoliciesCanManage || kpiSources.length === 0 || releaseGatePolicies.length >= 12}
            onClick={() => {
              const source = kpiSources[0];
              if (!source) return;
              setReleaseGatePolicies(current => [...current, {
                name: `Gate ${current.length + 1}`,
                family: 'quality',
                source: source.id,
                operator: source.unit === 'percent' ? 'at_least' : 'at_most',
                threshold: source.unit === 'percent' ? 80 : 0,
              }]);
            }}
          >+ Add release gate {releaseGatePolicies.length >= 12 ? '(limit 12)' : ''}</button>
          {!projectId && <div className="ob-integration-readonly">Save the project first to configure release gates.</div>}
        </>
      )}
    </div>
    <div className="ob-field" style={{ marginTop: 8 }}>
      <label className="ob-label">UAT auto-assignment</label>
      <div className="ob-chips">
        {['Product Owner', 'QA Lead', 'Business Sponsor', 'All Stakeholders', 'Manual only'].map(r => (
          <button key={r} className={`ob-chip${((data.uatAssign as string[]) || ['Product Owner']).includes(r) ? ' selected' : ''}`} onClick={() => toggleArrayField('uatAssign', r)}>{r}</button>
        ))}
      </div>
    </div>
    <div className="ob-field" style={{ marginTop: 8 }}>
      <label className="ob-label">Board pack &amp; report recipients <span style={{ color: 'var(--muted-2)', fontWeight: 400, textTransform: 'none', letterSpacing: 0 }}>(receives auto-generated reports)</span></label>
      <textarea className="ob-textarea" placeholder="email@company.com, cto@company.com, pm@company.com" style={{ minHeight: 56 }}
        defaultValue={(data.reportRecipients as string) || ''} onChange={e => update('reportRecipients', e.target.value)} />
    </div>
  </div>
);

/* ── Step 9: AI Preferences ── */
const Step9: React.FC<StepProps> = ({ data, selectField, update }) => {
  const selectedFrameworks = Array.isArray(data.testFrameworks)
    ? data.testFrameworks.filter((framework): framework is string => typeof framework === 'string')
    : [];
  const languageData = data.testFrameworkLanguages;
  const selectedLanguages = languageData && typeof languageData === 'object' && !Array.isArray(languageData)
    ? languageData as Record<string, string>
    : {};
  const toggleTestFramework = (framework: string) => {
    const isSelected = selectedFrameworks.includes(framework);
    const nextFrameworks = isSelected
      ? selectedFrameworks.filter(value => value !== framework)
      : framework === 'None'
        ? ['None']
        : [...selectedFrameworks.filter(value => value !== 'None'), framework];
    const nextLanguages: Record<string, string> = { ...selectedLanguages };
    for (const existingFramework of Object.keys(nextLanguages)) {
      if (!nextFrameworks.includes(existingFramework)) delete nextLanguages[existingFramework];
    }
    for (const selectedFramework of nextFrameworks) {
      const choices = TEST_FRAMEWORK_LANGUAGE_OPTIONS[selectedFramework] ?? [];
      if (choices.length === 1) nextLanguages[selectedFramework] = choices[0];
    }
    update('testFrameworks', nextFrameworks);
    update('testFrameworkLanguages', nextLanguages);
  };

  return (
  <div>
    <h2 className="ob-title">AI engine preferences</h2>
    <p className="ob-sub">How should the AI write requirements? These defaults apply to everything generated in this project.</p>
    <div className="ob-field">
      <label className="ob-label">Story writing style</label>
      <div className="ob-option-grid">
        {[
          ['bdd', 'BDD-first', 'Given/When/Then behaviour focus'],
          ['user', 'User story', 'As a [role] I want [goal]'],
          ['formal', 'Formal requirement', 'SHALL/MUST structured statements'],
          ['agile', 'Agile notes', 'Concise conversational format'],
        ].map(([v, n, d]) => (
          <div key={v} className={`ob-option ${(data.aiStyle as string || 'bdd') === v ? 'selected' : ''}`} onClick={() => selectField('aiStyle', v)}>
            <div className="ob-option-name">{n}</div><div className="ob-option-desc">{d}</div>
          </div>
        ))}
      </div>
    </div>
    <div className="ob-field" style={{ marginTop: 8 }}>
      <label className="ob-label">AC generation strictness</label>
      <div className="ob-chips">
        {[['conservative', 'Conservative — fewer, certain'], ['balanced', 'Balanced (recommended)'], ['aggressive', 'Aggressive — more, review needed']].map(([v, l]) => (
          <button key={v} className={`ob-chip ${(data.aiStrictness as string || 'balanced') === v ? 'selected' : ''}`} onClick={() => selectField('aiStrictness', v)}>{l}</button>
        ))}
      </div>
    </div>
    <div className="ob-field" style={{ marginTop: 8 }}>
      <label className="ob-label">Test frameworks (Test Forge will generate in these formats)</label>
      <div className="ob-chips">
        {Object.keys(TEST_FRAMEWORK_LANGUAGE_OPTIONS).map(f => (
          <button type="button" key={f} className={`ob-chip${selectedFrameworks.includes(f) ? ' selected' : ''}`} onClick={() => toggleTestFramework(f)}>{f}</button>
        ))}
      </div>
      {selectedFrameworks.filter(framework => framework !== 'None').map(framework => {
        const choices = TEST_FRAMEWORK_LANGUAGE_OPTIONS[framework] ?? [];
        const selectedLanguage = selectedLanguages[framework] || (choices.length === 1 ? choices[0] : '');
        return (
          <div key={framework} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginTop: 8, padding: '8px 10px', border: '1px solid rgba(111,135,204,0.1)', borderRadius: 8 }}>
            <span style={{ fontSize: '0.6875rem', color: '#c8d4f0' }}>{framework} language</span>
            {choices.length === 1
              ? <span style={{ fontSize: '0.6875rem', color: 'var(--muted-2)' }}>{choices[0]} · only supported language</span>
              : <CustomSelect
                  portal
                  value={selectedLanguage}
                  style={{ width: 220, maxWidth: '60%' }}
                  ariaLabel={`${framework} test language`}
                  onChange={event => update('testFrameworkLanguages', { ...selectedLanguages, [framework]: event.target.value })}
                >
                  <option value="">Choose language</option>
                  {choices.map(language => <option key={language} value={language}>{language}</option>)}
                </CustomSelect>}
          </div>
        );
      })}
      {selectedFrameworks.some(framework => (TEST_FRAMEWORK_LANGUAGE_OPTIONS[framework]?.length ?? 0) > 1 && !selectedLanguages[framework]) && (
        <div className="ob-integration-readonly" style={{ marginTop: 8 }}>Choose a language for each multi-language framework before Test Forge generates automation code. EngOS will not infer a language.</div>
      )}
    </div>
    <div className="ob-field" style={{ marginTop: 8 }}>
      <label className="ob-label">Notification routing</label>
      <div style={{ display: 'grid', gap: 6, marginTop: 4 }}>
        {[
          ['P1 critical alerts', 'PagerDuty / SMS'],
          ['Security gate fails', 'Slack + Email'],
          ['UAT reminders', 'Email only'],
          ['Sprint reports', 'Email + Slack'],
          ['Drift detection', 'Slack only'],
        ].map(([event, def]) => (
          <div key={event} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '6px 10px', background: 'rgba(10,18,40,0.8)', border: '1px solid rgba(111,135,204,0.08)', borderRadius: 8 }}>
            <span style={{ fontSize: '0.6875rem', color: '#c8d4f0' }}>{event}</span>
            <span style={{ fontSize: '0.5625rem', color: 'var(--muted-2)', background: 'rgba(30,44,82,0.8)', padding: '2px 8px', borderRadius: 999, border: '1px solid rgba(111,135,204,0.1)' }}>{def}</span>
          </div>
        ))}
        <div style={{ fontSize: '0.5625rem', color: 'var(--muted-2)', marginTop: 2 }}>Routing rules can be customised in Admin → Notifications</div>
      </div>
    </div>
    <div className="ob-row" style={{ marginTop: 8 }}>
      <div className="ob-field">
        <label className="ob-label">Usage and cost telemetry</label>
        <div style={{ fontSize: '0.75rem', color: '#c8d4f0', paddingTop: 10 }}>Not connected · this preview does not enforce a budget cap</div>
      </div>
      <div className="ob-field">
        <label className="ob-label">AI provider and model</label>
        <div style={{ fontSize: '0.75rem', color: '#c8d4f0', paddingTop: 10 }}><ServerModelRoute /> · managed by the server</div>
      </div>
    </div>
  </div>
  );
};

const formatReadinessCardTitle = (title: string): string => {
  const abbreviations: Record<string, string> = {
    ac: 'AC', ado: 'ADO', ai: 'AI', api: 'API', argocd: 'ArgoCD', aws: 'AWS', ci: 'CI',
    devops: 'DevOps', gcp: 'GCP', github: 'GitHub', gitlab: 'GitLab', iac: 'IaC', kpi: 'KPI',
    llm: 'LLM', pr: 'PR', prs: 'PRs', rbac: 'RBAC', roi: 'ROI', sdlc: 'SDLC', slo: 'SLO',
    sso: 'SSO', testrail: 'TestRail', uat: 'UAT',
  };
  return title.replace(/[A-Za-z]+/g, word => abbreviations[word.toLocaleLowerCase()] || `${word[0].toLocaleUpperCase()}${word.slice(1)}`);
};

const CardReadinessPanel: React.FC<{
  projectId: string;
  userRole: string;
  integrations: IntegrationConnection[];
}> = ({ projectId, userRole, integrations }) => {
  const [report, setReport] = useState<ProjectCardReadinessReport | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [refreshRevision, setRefreshRevision] = useState(0);
  const isAdmin = ['admin', 'administrator'].includes(userRole.trim().toLocaleLowerCase());
  const syncRevision = integrations.map(connection => {
    const selectedIds = connection.resources.filter(resource => resource.selected).map(resource => resource.id).sort().join(',');
    const sync = connection.latest_sync;
    const status = sync?.status.toLocaleLowerCase() || '';
    const completedVersion = sync && !['queued', 'running'].includes(status)
      ? `${sync.id}:${status}:${sync.completed_at || ''}`
      : 'pending';
    return `${connection.id}:${selectedIds}:${completedVersion}`;
  }).sort().join('|');

  React.useEffect(() => {
    if (!projectId) {
      setReport(null);
      setError('Save a project before evaluating its card data.');
      setLoading(false);
      return;
    }
    if (!isAdmin) {
      setReport(null);
      setError('The full registered-card report is available to workspace Admins.');
      setLoading(false);
      return;
    }

    let active = true;
    setLoading(true);
    setError('');
    void getProjectCardReadiness(projectId, PRODUCT_CARD_TITLES)
      .then(result => { if (active) setReport(result); })
      .catch(reason => {
        if (active) setError(reason instanceof Error ? reason.message : 'Could not load project card readiness.');
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [isAdmin, projectId, refreshRevision, syncRevision]);

  const orderedCards = report ? [...report.cards].sort((left, right) => {
    const rank = { unmapped: 0, needs_data: 1, measured: 2 } as const;
    if (left.status !== right.status) return rank[left.status] - rank[right.status];
    return left.title.localeCompare(right.title);
  }) : [];

  return (
    <section className="ob-card-readiness" aria-labelledby="ob-card-readiness-title">
      <div className="ob-card-readiness-header">
        <div>
          <h3 id="ob-card-readiness-title">Card data readiness</h3>
          <p>Live project calculations from the same API used by module cards. A measured value is not an approval or health rating.</p>
        </div>
        {isAdmin && projectId && (
          <button type="button" className="ob-integration-secondary" onClick={() => setRefreshRevision(value => value + 1)} disabled={loading}>
            {loading ? 'Checking…' : 'Refresh'}
          </button>
        )}
      </div>
      {loading && <p className="ob-card-readiness-message" role="status">Checking every product card against this project…</p>}
      {error && <p className="ob-card-readiness-message" role="status">{error}</p>}
      {report && (
        <>
          <div className="ob-card-readiness-counts">
            <div><strong>{report.measured}</strong><span>measured</span></div>
            <div><strong>{report.needs_data}</strong><span>mapped · need data</span></div>
            <div><strong>{report.unmapped}</strong><span>need a source contract</span></div>
            <div><strong>{report.total}</strong><span>product cards</span></div>
          </div>
          <details className="ob-card-readiness-details">
            <summary>Review all {report.total} product cards ({report.unmapped} unmapped, {report.needs_data} need data)</summary>
            <div className="ob-card-readiness-list">
              {orderedCards.map(card => (
                <article className={`ob-card-readiness-row ${card.status}`} key={card.title}>
                  <div className="ob-card-readiness-row-title">
                    <strong>{formatReadinessCardTitle(card.title)}</strong>
                    <span>{card.status === 'measured' ? 'Measured' : card.status === 'needs_data' ? 'Needs data' : 'Unmapped'}</span>
                  </div>
                  <p><b>Data source:</b> {card.source || 'not mapped'}</p>
                  {card.formula && <p><b>Required input:</b> {card.formula}</p>}
                  {card.data_requirement && <p><b>Additional data needed:</b> {card.data_requirement}</p>}
                  {card.reason && <p><b>Current gap:</b> {card.reason}</p>}
                </article>
              ))}
            </div>
          </details>
          <p className="ob-card-readiness-footnote">Every role/project card title is included. Unmapped cards need a source/formula contract; mapped cards remain N/A until their required source inventory, fields, and mappings are complete.</p>
        </>
      )}
    </section>
  );
};

/* ── Step 10: You're Ready ── */
const Step10: React.FC<StepProps> = ({ data, files, integrations, projectId, userRole }) => {
  const connected = integrations.filter(connection => connection.status === 'connected');
  const selectedResources = connected.flatMap(connection => connection.resources.filter(resource => resource.selected));
  return (
  <div>
    <h2 className="ob-title">Your project is ready 🎉</h2>
    <p className="ob-sub">Here's what we set up while you were onboarding. RI Chat is loaded with your project context — your first requirements are waiting.</p>
    <div className="ob-summary-grid">
      {[
        { num: 'N/A', label: 'Requirements extracted · ingestion not run', color: 'var(--blue)' },
        { num: 'N/A', label: 'Stories imported · ingestion not run', color: 'var(--green)' },
        { num: 'N/A', label: 'Channel signals · ingestion not run', color: 'var(--purple)' },
        { num: (data.compliance as string[] || []).length, label: 'Compliance frameworks', color: 'var(--amber)' },
        { num: connected.length, label: 'Verified integrations', color: 'var(--blue)' },
        { num: selectedResources.length, label: 'Selected source resources', color: 'var(--green)' },
      ].map(c => (
        <div key={c.label} className="ob-summary-card">
          <div className="ob-summary-num" style={{ color: c.color }}>{c.num}</div>
          <div className="ob-summary-lbl">{c.label}</div>
        </div>
      ))}
    </div>
    <CardReadinessPanel projectId={projectId} userRole={userRole} integrations={integrations} />
    <div className="ob-feed" style={{ marginTop: 14 }}>
      <div className="ob-feed-item"><div className="ob-feed-dot" style={{ background: 'var(--muted)' }} />{files.length} file(s) selected · not uploaded or processed yet</div>
      <div className="ob-feed-item"><div className="ob-feed-dot" style={{ background: 'var(--blue)' }} />No sample requirements, stories, or signals are counted as live data</div>
      <div className="ob-feed-item"><div className="ob-feed-dot" style={{ background: 'var(--green)' }} />{connected.length} provider connection(s) verified by their APIs</div>
      <div className="ob-feed-item"><div className="ob-feed-dot" style={{ background: 'var(--green)' }} />Compliance: {(data.compliance as string[] || ['None configured']).join(', ')}</div>
      <div className="ob-feed-item"><div className="ob-feed-dot" style={{ background: 'var(--blue)' }} />AI route: <ServerModelRoute /></div>
    </div>
  </div>
  );
};
