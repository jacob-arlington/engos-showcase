import React, { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { ApiError } from '../../api/client';
import { browserRecoveryRevision, browserRequestRevision, browserRequestsCurrent, subscribeBrowserRecovery } from '../../api/browserRequestGate';
import { useAppStore } from '../../store';
import './IntegrationConnectDialog.css';
import { Check, ChevronLeft, LoaderCircle, RefreshCw, Trash2, X } from 'lucide-react';
import {
  integrationOAuthChannelName,
  parseIntegrationOAuthCallback,
  parseIntegrationOAuthMessage,
  type IntegrationOAuthCallback,
} from '../../api/integrationOAuthPopup';
import {
  GITHUB_PROJECT_ESTIMATE_UNITS,
  GITHUB_PROJECT_STATUS_CATEGORIES,
  githubProjectFieldsFromMetadata,
  githubProjectSprintMappingError,
  githubProjectSprintMappingFromMetadata,
  githubProjectSprintMappingPayload,
  githubProjectStatusCategory,
  withGitHubProjectStatusCategory,
  withGitHubProjectStatusField,
  type GitHubProjectEstimateUnit,
  type GitHubProjectSprintMapping,
  type GitHubProjectStatusCategory,
} from '../../api/githubProjectSprintMapping';
import {
  connectProjectIntegration,
  cancelIntegrationOAuth,
  startIntegrationOAuth,
  startGitHubAppInstall,
  cancelGitHubAppInstall,
  discoverIntegrationResource,
  getProjectIntegrations,
  getProviderAssigneeIdentities,
  getIntegrationCatalog,
  mapProviderAssigneeIdentity,
  selectIntegrationResources,
  syncIntegrationConnection,
  unmapProviderAssigneeIdentity,
  type ProviderAssigneeIdentities,
  type IntegrationConnection,
  type IntegrationProvider,
  type IntegrationResource,
  type ChangeApprovalStateMapping,
  type WorkflowPhaseMapping,
  type StatusActivityMapping,
  type CelonisProcessMapping,
  type PostHogAnalyticsMapping,
  type SurveyMonkeyFeedbackMapping,
  type TeamsCollaborationMapping,
} from '../../api/integrations';

interface IntegrationConnectDialogProps {
  projectId: string;
  providerId: string | null;
  onClose: () => void;
  onConnected: (connection: IntegrationConnection) => void;
  existingConnection?: IntegrationConnection | null;
  manageResources?: boolean;
}

type GitHubAppInstallStatus = 'connected' | 'cancelled' | 'pending' | 'error';

interface GitHubAppInstallCallback {
  status: GitHubAppInstallStatus;
  projectId: string;
  connectionId: string;
  reason: string;
  popupNonce: string;
}

const providerStatusLabel = (status: IntegrationProvider['status']) => ({
  ready_to_connect: 'Ready to connect',
  connected: 'Connected',
  reconnect_required: 'Reconnect required',
  unavailable: 'Unavailable',
}[status]);

const parseGitHubAppInstallCallback = (hash: string): GitHubAppInstallCallback | null => {
  const queryIndex = hash.indexOf('?');
  if (queryIndex < 0) return null;
  const params = new URLSearchParams(hash.slice(queryIndex + 1));
  const status = params.get('github_app_status');
  if (!status || !['connected', 'cancelled', 'pending', 'error'].includes(status)) return null;
  return {
    status: status as GitHubAppInstallStatus,
    projectId: params.get('github_app_project_id') || '',
    connectionId: params.get('github_app_connection_id') || '',
    reason: params.get('github_app_reason') || '',
    popupNonce: params.get('github_app_popup_nonce') || '',
  };
};

const githubInstallFailureMessage = (callback: GitHubAppInstallCallback): string => {
  if (callback.status === 'cancelled') return 'GitHub approval was canceled. You can reopen the GitHub window to try again.';
  if (callback.status === 'pending') return 'GitHub access is waiting for an organization owner to approve it. Once approved, start the connection again.';
  const messages: Record<string, string> = {
    not_configured: 'GitHub App sign-in is not configured on this EngOS server.',
    permissions: 'GitHub denied the requested access. Check the EngOS GitHub App permissions and try again.',
    installation_unavailable: 'EngOS could not verify the GitHub App installation. Try connecting again.',
    unavailable: 'GitHub could not be reached. Try connecting again shortly.',
    invalid_response: 'GitHub returned an unexpected response. Try connecting again.',
    invalid_repository_scope: 'EngOS could not verify the selected repository access. Review the GitHub App installation and try again.',
    expired: 'The GitHub installation request expired. Start the connection again.',
    state_used: 'This GitHub installation request was already used. Start the connection again.',
    invalid_state: 'EngOS could not match this GitHub approval to the open project. Start the connection again from EngOS.',
    workspace_access_changed: 'Your project access changed while GitHub was open. Reopen the project and try again.',
  };
  return messages[callback.reason] || 'GitHub could not be connected. Start the connection again.';
};

const integrationOAuthFailureMessage = (callback: IntegrationOAuthCallback): string => {
  if (callback.status === 'cancelled') return 'Provider approval was canceled. You can reopen sign-in to try again.';
  const messages: Record<string, string> = {
    not_configured: 'This provider sign-in is not configured on the EngOS server yet.',
    provider_unavailable: 'The provider could not be reached. Try again shortly.',
    token_rejected: 'The provider rejected the sign-in. Check its app settings and approved permissions, then try again.',
    invalid_response: 'The provider returned an unexpected sign-in response. Try again.',
    no_accessible_site: 'No Jira Cloud site was approved for EngOS.',
    select_one_jira_site: 'Approve exactly one Jira Cloud site, then start the connection again.',
    verification_failed: 'Sign-in succeeded, but EngOS could not verify read access. Check the approved scopes and try again.',
    workspace_access_changed: 'Your project access changed while the provider was open. Reopen the project and try again.',
    expired: 'The sign-in request expired. Start the connection again.',
    state_used: 'This sign-in request was already used. Start the connection again.',
    invalid_state: 'EngOS could not match this approval to the open project. Start the connection again from EngOS.',
    reauthorization_required: 'The provider authorization expired. Reconnect this integration to continue syncing.',
  };
  return messages[callback.reason] || 'The provider could not be connected. Start sign-in again.';
};

const OAUTH_PROVIDER_ORIGINS: Record<string, string> = {
  jira: 'https://auth.atlassian.com',
  azure_devops: 'https://login.microsoftonline.com',
  gitlab_ci: 'https://gitlab.com',
  slack: 'https://slack.com',
  microsoft_teams: 'https://login.microsoftonline.com',
  gmail: 'https://accounts.google.com',
  google_meet: 'https://accounts.google.com',
  outlook: 'https://login.microsoftonline.com',
  figma: 'https://www.figma.com',
  surveymonkey: 'https://api.surveymonkey.com',
  zoom: 'https://zoom.us',
};

type WorkflowPhase = keyof WorkflowPhaseMapping;
type WorkflowPhaseText = Record<WorkflowPhase, string>;
type StatusActivityText = { active: string; waiting: string };
type CelonisProcessMappingText = {
  caseFieldId: string;
  activityFieldId: string;
  timestampFieldId: string;
  startActivities: string;
  completionActivities: string;
  activeActivities: string;
  waitingActivities: string;
  manualCandidateActivities: string;
};
type PostHogAnalyticsMappingText = PostHogAnalyticsMapping;
type PostHogEventMappingKey = Exclude<keyof PostHogAnalyticsMapping, 'content_id_property' | 'content_privacy_acknowledged'>;
type SurveyMonkeyFeedbackMappingText = SurveyMonkeyFeedbackMapping;
type TeamsCollaborationMappingText = TeamsCollaborationMapping;
type SurveyMonkeyRatingQuestion = {
  page_id: string;
  question_id: string;
  heading: string;
  min_value: number;
  max_value: number;
  choices: Array<{ id: string; label: string; value: number }>;
};

const emptyPostHogAnalyticsMapping = (): PostHogAnalyticsMappingText => ({
  active_event: '', eligible_event: '', adoption_event: '', engagement_event: '', content_interaction_event: '', dashboard_view_event: '',
  content_view_event: '', content_share_event: '', content_id_property: '', content_privacy_acknowledged: false,
});

const postHogAnalyticsMappingFromResource = (resource: IntegrationResource): PostHogAnalyticsMappingText => {
  const raw = resource.metadata?._engos_posthog_analytics_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return emptyPostHogAnalyticsMapping();
  const mapping = raw as Record<string, unknown>;
  return {
    active_event: typeof mapping.active_event === 'string' ? mapping.active_event : '',
    eligible_event: typeof mapping.eligible_event === 'string' ? mapping.eligible_event : '',
    adoption_event: typeof mapping.adoption_event === 'string' ? mapping.adoption_event : '',
    engagement_event: typeof mapping.engagement_event === 'string' ? mapping.engagement_event : '',
    content_interaction_event: typeof mapping.content_interaction_event === 'string' ? mapping.content_interaction_event : '',
    dashboard_view_event: typeof mapping.dashboard_view_event === 'string' ? mapping.dashboard_view_event : '',
    content_view_event: typeof mapping.content_view_event === 'string' ? mapping.content_view_event : '',
    content_share_event: typeof mapping.content_share_event === 'string' ? mapping.content_share_event : '',
    content_id_property: typeof mapping.content_id_property === 'string' ? mapping.content_id_property : '',
    content_privacy_acknowledged: mapping.content_privacy_acknowledged === true,
  };
};

const emptySurveyMonkeyFeedbackMapping = (): SurveyMonkeyFeedbackMappingText => ({
  page_id: '', question_id: '', privacy_acknowledged: false,
});

const surveyMonkeyFeedbackMappingFromResource = (resource: IntegrationResource): SurveyMonkeyFeedbackMappingText => {
  const raw = resource.metadata?._engos_surveymonkey_feedback_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return emptySurveyMonkeyFeedbackMapping();
  const mapping = raw as Record<string, unknown>;
  return {
    page_id: typeof mapping.page_id === 'string' ? mapping.page_id : '',
    question_id: typeof mapping.question_id === 'string' ? mapping.question_id : '',
    privacy_acknowledged: mapping.privacy_acknowledged === true,
  };
};

const teamsCollaborationMappingFromResource = (resource: IntegrationResource): TeamsCollaborationMappingText => {
  const raw = resource.metadata?._engos_teams_collaboration_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { privacy_acknowledged: false };
  return { privacy_acknowledged: (raw as Record<string, unknown>).privacy_acknowledged === true };
};

const surveyMonkeyRatingQuestionsFromResource = (resource: IntegrationResource): SurveyMonkeyRatingQuestion[] => {
  const raw = resource.metadata?.rating_questions;
  if (!Array.isArray(raw)) return [];
  return raw.filter((item): item is SurveyMonkeyRatingQuestion => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return false;
    const question = item as Record<string, unknown>;
    return typeof question.page_id === 'string'
      && typeof question.question_id === 'string'
      && typeof question.heading === 'string'
      && typeof question.min_value === 'number'
      && typeof question.max_value === 'number'
      && Array.isArray(question.choices)
      && question.choices.every(choice => !!choice && typeof choice === 'object'
        && typeof (choice as Record<string, unknown>).id === 'string'
        && typeof (choice as Record<string, unknown>).label === 'string'
        && typeof (choice as Record<string, unknown>).value === 'number');
  });
};

const githubHotfixTaskMappingTextFromResource = (resource: IntegrationResource): string => {
  const raw = resource.metadata?._engos_github_hotfix_deployment_tasks;
  return Array.isArray(raw)
    ? raw.filter((task): task is string => typeof task === 'string').join('\n')
    : '';
};

const githubHotfixTaskNamesFromText = (value: string): string[] => {
  const seen = new Set<string>();
  return value.split(/[\n,]/).map(task => task.trim()).filter(task => {
    if (!task) return false;
    const normalized = task.toLowerCase();
    if (seen.has(normalized)) return false;
    seen.add(normalized);
    return true;
  });
};

const postHogEventNamesFromResource = (resource: IntegrationResource): string[] => {
  const raw = resource.metadata?.event_names;
  if (!Array.isArray(raw)) return [];
  return [...new Set(raw.filter((event): event is string => typeof event === 'string' && event.length > 0))];
};

const postHogEventPropertiesFromResource = (resource: IntegrationResource): string[] => {
  const raw = resource.metadata?.event_property_names;
  if (!Array.isArray(raw)) return [];
  return [...new Set(raw.filter((property): property is string => typeof property === 'string' && property.length > 0))];
};

const emptyCelonisProcessMappingText = (): CelonisProcessMappingText => ({
  caseFieldId: '', activityFieldId: '', timestampFieldId: '', startActivities: '',
  completionActivities: '', activeActivities: '', waitingActivities: '', manualCandidateActivities: '',
});

const celonisProcessMappingFromResource = (resource: IntegrationResource): CelonisProcessMappingText => {
  const raw = resource.metadata?._engos_celonis_process_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return emptyCelonisProcessMappingText();
  const mapping = raw as Record<string, unknown>;
  const text = (value: unknown) => Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string').join(', ')
    : '';
  return {
    caseFieldId: typeof mapping.case_field_id === 'string' ? mapping.case_field_id : '',
    activityFieldId: typeof mapping.activity_field_id === 'string' ? mapping.activity_field_id : '',
    timestampFieldId: typeof mapping.timestamp_field_id === 'string' ? mapping.timestamp_field_id : '',
    startActivities: text(mapping.start_activities),
    completionActivities: text(mapping.completion_activities),
    activeActivities: text(mapping.active_activities),
    waitingActivities: text(mapping.waiting_activities),
    manualCandidateActivities: text(mapping.manual_candidate_activities),
  };
};

const celonisFieldsFromResource = (resource: IntegrationResource): Array<{ id: string; name: string; type: string }> => {
  const raw = resource.metadata?.fields;
  if (!Array.isArray(raw)) return [];
  return raw.flatMap(field => {
    if (!field || typeof field !== 'object' || Array.isArray(field)) return [];
    const item = field as Record<string, unknown>;
    if (typeof item.id !== 'string' || typeof item.type !== 'string') return [];
    return [{ id: item.id, name: typeof item.name === 'string' ? item.name : item.id, type: item.type }];
  });
};

const celonisActivityNames = (value: string): string[] => Array.from(new Map(
  value.split(/[,;\r\n]+/).map(item => item.trim()).filter(Boolean).map(item => [item.toLocaleLowerCase(), item]),
).values());

const celonisProcessPayload = (mapping: CelonisProcessMappingText): CelonisProcessMapping => {
  const result: CelonisProcessMapping = {
    case_field_id: mapping.caseFieldId,
    activity_field_id: mapping.activityFieldId,
    timestamp_field_id: mapping.timestampFieldId,
    start_activities: celonisActivityNames(mapping.startActivities),
    completion_activities: celonisActivityNames(mapping.completionActivities),
    active_activities: celonisActivityNames(mapping.activeActivities),
    waiting_activities: celonisActivityNames(mapping.waitingActivities),
    manual_candidate_activities: celonisActivityNames(mapping.manualCandidateActivities),
  };
  if (!result.case_field_id || !result.activity_field_id || !result.timestamp_field_id
    || new Set([result.case_field_id, result.activity_field_id, result.timestamp_field_id]).size !== 3) {
    throw new Error('Choose different Case ID, Activity, and Event timestamp fields for each selected Celonis record.');
  }
  const starts = new Set(result.start_activities.map(item => item.toLocaleLowerCase()));
  const completions = new Set(result.completion_activities.map(item => item.toLocaleLowerCase()));
  const active = new Set(result.active_activities.map(item => item.toLocaleLowerCase()));
  const waiting = new Set(result.waiting_activities.map(item => item.toLocaleLowerCase()));
  if (!starts.size || !completions.size || !active.size || !waiting.size) {
    throw new Error('Map at least one exact start, completion, active, and waiting activity for every selected Celonis record.');
  }
  if ([...starts].some(item => completions.has(item)) || [...starts].some(item => !active.has(item))) {
    throw new Error('Start activities must differ from completion activities and also be classified as active.');
  }
  if ([...active].some(item => waiting.has(item))) {
    throw new Error('An activity cannot be mapped as both active and waiting.');
  }
  const manualCandidates = new Set(result.manual_candidate_activities.map(item => item.toLocaleLowerCase()));
  if ([...manualCandidates].some(item => !active.has(item))) {
    throw new Error('Manual candidate activities must also be mapped as active activities.');
  }
  return result;
};

const WORKFLOW_PHASE_FIELDS: Array<{ key: WorkflowPhase; label: string; placeholder: string }> = [
  { key: 'requirements', label: 'Requirements', placeholder: 'Backlog, Refinement' },
  { key: 'development', label: 'Development', placeholder: 'In Progress, Coding' },
  { key: 'qa', label: 'QA', placeholder: 'Testing, In QA' },
  { key: 'release', label: 'Release', placeholder: 'Ready to Deploy, Releasing' },
  { key: 'handoff_ready', label: 'Ready for handoff', placeholder: 'Ready for Handoff' },
  { key: 'done', label: 'Complete', placeholder: 'Done, Closed, Resolved' },
  { key: 'not_started', label: 'Not started', placeholder: 'New, To Do' },
  { key: 'blocked', label: 'Blocked', placeholder: 'Blocked' },
];

const emptyWorkflowPhaseText = (): WorkflowPhaseText => ({
  requirements: '', development: '', qa: '', release: '', handoff_ready: '', done: '', not_started: '', blocked: '',
});

const workflowPhaseTextFromResource = (resource: IntegrationResource): WorkflowPhaseText => {
  const raw = resource.metadata?._engos_workflow_phase_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return emptyWorkflowPhaseText();
  const mapping = raw as Partial<WorkflowPhaseMapping>;
  return Object.fromEntries(WORKFLOW_PHASE_FIELDS.map(({ key }) => [
    key,
    Array.isArray(mapping[key]) ? mapping[key].filter((status): status is string => typeof status === 'string').join(', ') : '',
  ])) as WorkflowPhaseText;
};

const statusActivityTextFromResource = (resource: IntegrationResource): StatusActivityText => {
  const raw = resource.metadata?._engos_status_activity_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { active: '', waiting: '' };
  const mapping = raw as Record<string, unknown>;
  const text = (value: unknown) => Array.isArray(value)
    ? value.filter((status): status is string => typeof status === 'string').join(', ')
    : '';
  return { active: text(mapping.active), waiting: text(mapping.waiting) };
};

const statusActivityMappingFromText = (mapping: StatusActivityText): StatusActivityMapping => {
  const statuses = (value: string) => value.split(/[,;\r\n]+/).map(status => status.trim()).filter(Boolean);
  return { active: statuses(mapping.active), waiting: statuses(mapping.waiting) };
};

const velocityEffortFieldFromResource = (resource: IntegrationResource): string => {
  const field = resource.metadata?._engos_velocity_effort_field;
  return typeof field === 'string' ? field : '';
};

const allocationEffortUnitFromResource = (resource: IntegrationResource): string => {
  const unit = resource.metadata?._engos_allocation_effort_unit;
  return unit === 'hours' || unit === 'days' ? unit : '';
};

const defectTypeMappingTextFromResource = (resource: IntegrationResource): string => {
  const aliases = resource.metadata?._engos_defect_type_aliases;
  return Array.isArray(aliases)
    ? aliases.filter((alias): alias is string => typeof alias === 'string').join(', ')
    : '';
};

const defectLabelMappingTextFromResource = (resource: IntegrationResource): string => {
  const aliases = resource.metadata?._engos_defect_label_aliases;
  return Array.isArray(aliases)
    ? aliases.filter((alias): alias is string => typeof alias === 'string').join(', ')
    : '';
};

const defectTypeNamesFromText = (value: string): string[] =>
  value.split(/[,;\r\n]+/).map(issueType => issueType.trim()).filter(Boolean);

const mappedIssueTypesFromResource = (resource: IntegrationResource, key: string): string => {
  const types = resource.metadata?.[key];
  return Array.isArray(types)
    ? types.filter((issueType): issueType is string => typeof issueType === 'string').join(', ')
    : '';
};

type IncidentLifecycleText = { started: string; restored: string };
type ChangeApprovalStateText = { pending: string; approved: string; rejected: string };

const changeApprovalStateTextFromResource = (resource: IntegrationResource): ChangeApprovalStateText => {
  const raw = resource.metadata?._engos_change_approval_status_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { pending: '', approved: '', rejected: '' };
  const mapping = raw as Record<string, unknown>;
  const text = (value: unknown) => Array.isArray(value)
    ? value.filter((state): state is string => typeof state === 'string').join(', ')
    : '';
  return { pending: text(mapping.pending), approved: text(mapping.approved), rejected: text(mapping.rejected) };
};

const incidentLifecycleMappingTextFromResource = (resource: IntegrationResource): IncidentLifecycleText => {
  const raw = resource.metadata?._engos_incident_lifecycle_state_mapping;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { started: '', restored: '' };
  const mapping = raw as Record<string, unknown>;
  const text = (value: unknown) => Array.isArray(value)
    ? value.filter((state): state is string => typeof state === 'string').join(', ')
    : '';
  return { started: text(mapping.started), restored: text(mapping.restored) };
};

const prometheusServiceLabelKeyFromResource = (resource: IntegrationResource): string => {
  const labelKey = resource.metadata?._engos_prometheus_service_label;
  return typeof labelKey === 'string' ? labelKey : '';
};

type PrometheusQueryMappingText = { labelKey: string; identity: string };

const prometheusQueryMappingFromResource = (resource: IntegrationResource): PrometheusQueryMappingText => {
  const rawMapping = resource.metadata?._engos_prometheus_query_mapping;
  if (!rawMapping || typeof rawMapping !== 'object' || Array.isArray(rawMapping)) {
    return { labelKey: '', identity: '' };
  }
  const mapping = rawMapping as Record<string, unknown>;
  return {
    labelKey: typeof mapping.label_key === 'string' ? mapping.label_key : '',
    identity: typeof mapping.identity === 'string' ? mapping.identity : '',
  };
};

const prometheusOutageThresholdFromResource = (resource: IntegrationResource): string => {
  const threshold = resource.metadata?._engos_prometheus_outage_threshold;
  return typeof threshold === 'number' && Number.isFinite(threshold) ? String(threshold) : '';
};

const prometheusP95ObjectiveMsFromResource = (resource: IntegrationResource): string => {
  const objective = resource.metadata?._engos_prometheus_p95_objective_ms;
  return typeof objective === 'number' && Number.isFinite(objective) ? String(objective) : '';
};

const prometheusUtilizationTargetPercentFromResource = (resource: IntegrationResource): string => {
  const target = resource.metadata?._engos_prometheus_utilization_target_percent;
  return typeof target === 'number' && Number.isFinite(target) ? String(target) : '';
};

const prometheusMetricSupportsUtilization = (metricName: string): boolean => {
  const tokens = metricName.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  if (tokens.some(token => token === 'total' || token === 'counter')) return false;
  return tokens.some(token => ['usage', 'utilization', 'utilisation'].includes(token))
    && (tokens.some(token => token === 'ratio' || token === 'fraction')
      !== tokens.some(token => token === 'percent' || token === 'percentage'));
};

const prometheusThroughputUnitFromResource = (resource: IntegrationResource): string => {
  const unit = resource.metadata?._engos_prometheus_throughput_unit;
  return typeof unit === 'string' ? unit : '';
};

const PROMETHEUS_THROUGHPUT_UNITS = [
  ['requests_per_second', 'Requests per second'],
  ['operations_per_second', 'Operations per second'],
  ['events_per_second', 'Events per second'],
  ['transactions_per_second', 'Transactions per second'],
  ['items_per_second', 'Items per second'],
  ['bytes_per_second', 'Bytes per second'],
] as const;

const prometheusMetricSupportsThroughput = (metricName: string): boolean => {
  const normalized = metricName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  const tokens = new Set(normalized.split('_'));
  if (tokens.has('total') || tokens.has('counter')) return false;
  return normalized.includes('per_second') || normalized.includes('per_sec')
    || ['rate', 'rps', 'qps', 'throughput'].some(token => tokens.has(token));
};

const prometheusAvailabilityMetricUnit = (metricName: string): 'ratio' | 'percent' | null => {
  const tokens = metricName.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  if (!tokens.some(token => token === 'uptime' || token === 'availability')) return null;
  if (tokens.some(token => token === 'ratio' || token === 'fraction')) return 'ratio';
  if (tokens.some(token => token === 'percent' || token === 'percentage')) return 'percent';
  return null;
};

const prometheusSupportsP95Objective = (metricName: string): boolean => {
  const tokens = metricName.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  return tokens.some(token => token === 'latency' || token === 'duration')
    && tokens.some(token => ['seconds', 'second', 'sec', 's', 'milliseconds', 'millisecond', 'ms'].includes(token));
};

const prometheusSupportsAgentHealth = (metricName: string): boolean => metricName.trim().toLowerCase() === 'up';

const prometheusSupportsQueryIdentityMapping = (metricName: string): boolean =>
  prometheusSupportsP95Objective(metricName) || prometheusSupportsAgentHealth(metricName);

const incidentServiceFieldFromResource = (resource: IntegrationResource): string => {
  const fieldKey = resource.metadata?._engos_incident_service_field;
  return typeof fieldKey === 'string' ? fieldKey : '';
};

const testCaseTypeMappingTextFromResource = (resource: IntegrationResource): string => {
  const aliases = resource.metadata?._engos_test_case_type_aliases;
  return Array.isArray(aliases)
    ? aliases.filter((alias): alias is string => typeof alias === 'string').join(', ')
    : '';
};

const regressionSuiteIdsTextFromResource = (resource: IntegrationResource): string => {
  const suiteIds = resource.metadata?._engos_regression_suite_ids;
  return Array.isArray(suiteIds)
    ? suiteIds.filter((suiteId): suiteId is string => typeof suiteId === 'string').join(', ')
    : '';
};

const regressionPipelineDefinitionIdsTextFromResource = (resource: IntegrationResource): string => {
  const definitionIds = resource.metadata?._engos_regression_pipeline_definition_ids;
  return Array.isArray(definitionIds)
    ? definitionIds.filter((definitionId): definitionId is string => typeof definitionId === 'string').join(', ')
    : '';
};

const smokePipelineDefinitionIdsTextFromResource = (resource: IntegrationResource): string => {
  const definitionIds = resource.metadata?._engos_smoke_pipeline_definition_ids;
  return Array.isArray(definitionIds)
    ? definitionIds.filter((definitionId): definitionId is string => typeof definitionId === 'string').join(', ')
    : '';
};

const storyTypeMappingTextFromResource = (resource: IntegrationResource): string => {
  const aliases = resource.metadata?._engos_story_type_aliases;
  return Array.isArray(aliases)
    ? aliases.filter((alias): alias is string => typeof alias === 'string').join(', ')
    : '';
};

const workflowPhaseMappingFromText = (mapping: WorkflowPhaseText): WorkflowPhaseMapping => {
  const statuses = (value: string) => value.split(/[,;\r\n]+/).map(status => status.trim()).filter(Boolean);
  return {
    requirements: statuses(mapping.requirements),
    development: statuses(mapping.development),
    qa: statuses(mapping.qa),
    release: statuses(mapping.release),
    handoff_ready: statuses(mapping.handoff_ready),
    done: statuses(mapping.done),
    not_started: statuses(mapping.not_started),
    blocked: statuses(mapping.blocked),
  };
};

export const IntegrationConnectDialog: React.FC<IntegrationConnectDialogProps> = ({
  projectId,
  providerId,
  onClose,
  onConnected,
  existingConnection = null,
  manageResources = false,
}) => {
  const { authSubject, authMode, userName, userRole, currentEnvironment } = useAppStore();
  const approvalScope = JSON.stringify([projectId, authSubject, authMode, userName, userRole, currentEnvironment]);
  const approvalScopeRef = useRef(approvalScope);
  approvalScopeRef.current = approvalScope;
  const recoveryRevision = useSyncExternalStore(subscribeBrowserRecovery, browserRecoveryRevision, browserRecoveryRevision);
  const [pendingApproval, setPendingApproval] = useState<{
    scope: string;
  } & ({ kind: 'github'; callback: GitHubAppInstallCallback } | { kind: 'oauth'; callback: IntegrationOAuthCallback }) | null>(null);
  const [providers, setProviders] = useState<IntegrationProvider[]>([]);
  const [activeProviderId, setActiveProviderId] = useState(providerId || '');
  const [credentials, setCredentials] = useState<Record<string, string>>({});
  const [connection, setConnection] = useState<IntegrationConnection | null>(null);
  const [mappingStage, setMappingStage] = useState(false);
  const [identityData, setIdentityData] = useState<ProviderAssigneeIdentities | null>(null);
  const identityRequestRef = useRef(0);
  const [assigneeSync, setAssigneeSync] = useState<{ connectionId: string; runId: string; state: 'waiting' | 'failed' | 'unconfirmed' } | null>(null);
  const [selectedMappingUsers, setSelectedMappingUsers] = useState<Record<string, string>>({});
  const [loadingIdentities, setLoadingIdentities] = useState(false);
  const [mappingBusyId, setMappingBusyId] = useState('');
  const [identityError, setIdentityError] = useState('');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [slackSyncRunId, setSlackSyncRunId] = useState('');
  const [workflowMappings, setWorkflowMappings] = useState<Record<string, WorkflowPhaseText>>({});
  const [statusActivityMappings, setStatusActivityMappings] = useState<Record<string, StatusActivityText>>({});
  const [velocityEffortFields, setVelocityEffortFields] = useState<Record<string, string>>({});
  const [allocationEffortUnits, setAllocationEffortUnits] = useState<Record<string, string>>({});
  const [defectTypeMappings, setDefectTypeMappings] = useState<Record<string, string>>({});
  const [defectLabelMappings, setDefectLabelMappings] = useState<Record<string, string>>({});
  const [testCaseTypeMappings, setTestCaseTypeMappings] = useState<Record<string, string>>({});
  const [regressionSuiteIdMappings, setRegressionSuiteIdMappings] = useState<Record<string, string>>({});
  const [regressionPipelineDefinitionIdMappings, setRegressionPipelineDefinitionIdMappings] = useState<Record<string, string>>({});
  const [smokePipelineDefinitionIdMappings, setSmokePipelineDefinitionIdMappings] = useState<Record<string, string>>({});
  const [storyTypeMappings, setStoryTypeMappings] = useState<Record<string, string>>({});
  const [riskTypeMappings, setRiskTypeMappings] = useState<Record<string, string>>({});
  const [incidentTypeMappings, setIncidentTypeMappings] = useState<Record<string, string>>({});
  const [postIncidentReviewTypeMappings, setPostIncidentReviewTypeMappings] = useState<Record<string, string>>({});
  const [incidentLifecycleMappings, setIncidentLifecycleMappings] = useState<Record<string, IncidentLifecycleText>>({});
  const [incidentServiceFieldMappings, setIncidentServiceFieldMappings] = useState<Record<string, string>>({});
  const [prometheusServiceLabelMappings, setPrometheusServiceLabelMappings] = useState<Record<string, string>>({});
  const [prometheusQueryMappings, setPrometheusQueryMappings] = useState<Record<string, PrometheusQueryMappingText>>({});
  const [prometheusOutageThresholdMappings, setPrometheusOutageThresholdMappings] = useState<Record<string, string>>({});
  const [prometheusP95ObjectiveMsMappings, setPrometheusP95ObjectiveMsMappings] = useState<Record<string, string>>({});
  const [prometheusUtilizationTargetPercentMappings, setPrometheusUtilizationTargetPercentMappings] = useState<Record<string, string>>({});
  const [prometheusThroughputUnitMappings, setPrometheusThroughputUnitMappings] = useState<Record<string, string>>({});
  const [changeRequestTypeMappings, setChangeRequestTypeMappings] = useState<Record<string, string>>({});
  const [changeApprovalStateMappings, setChangeApprovalStateMappings] = useState<Record<string, ChangeApprovalStateText>>({});
  const [celonisProcessMappings, setCelonisProcessMappings] = useState<Record<string, CelonisProcessMappingText>>({});
  const [posthogAnalyticsMappings, setPosthogAnalyticsMappings] = useState<Record<string, PostHogAnalyticsMappingText>>({});
  const [surveyMonkeyFeedbackMappings, setSurveyMonkeyFeedbackMappings] = useState<Record<string, SurveyMonkeyFeedbackMappingText>>({});
  const [teamsCollaborationMappings, setTeamsCollaborationMappings] = useState<Record<string, TeamsCollaborationMappingText>>({});
  const [githubHotfixTaskMappings, setGithubHotfixTaskMappings] = useState<Record<string, string>>({});
  const [githubProjectSprintMappings, setGithubProjectSprintMappings] = useState<Record<string, GitHubProjectSprintMapping>>({});
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [saving, setSaving] = useState(false);
  const [posthogDiscoveryBusy, setPosthogDiscoveryBusy] = useState(false);
  const [posthogDiscoveryFailedId, setPosthogDiscoveryFailedId] = useState('');
  const [posthogDiscoveryRetry, setPosthogDiscoveryRetry] = useState(0);
  const [error, setError] = useState('');
  const [githubInstallStatus, setGitHubInstallStatus] = useState('');
  const [oauthStatus, setOAuthStatus] = useState('');
  const [oauthAuthorizationUrl, setOAuthAuthorizationUrl] = useState('');
  const githubPopupRef = useRef<Window | null>(null);
  const githubPopupPollRef = useRef<number | null>(null);
  const githubInstallHandledRef = useRef(false);
  const githubInstallNonceRef = useRef<string | null>(null);
  const githubInstallStateRef = useRef<string | null>(null);
  const githubInstallChannelRef = useRef<BroadcastChannel | null>(null);
  const oauthPopupRef = useRef<Window | null>(null);
  const oauthPopupPollRef = useRef<number | null>(null);
  const oauthHandledRef = useRef(false);
  const oauthNonceRef = useRef<string | null>(null);
  const oauthStateRef = useRef<string | null>(null);
  const oauthChannelRef = useRef<BroadcastChannel | null>(null);
  const posthogDiscoveryAttemptedRef = useRef(new Set<string>());
  const currentConnectionRef = useRef(connection);
  currentConnectionRef.current = connection;

  useEffect(() => {
    if (connection?.provider !== 'posthog') return;
    const resource = connection.resources.find(item =>
      selectedIds.has(item.id)
      && item.resource_type === 'posthog_project'
      && item.metadata?.event_inventory_status === 'not_loaded',
    );
    if (!resource) return;
    const attemptKey = `${connection.id}:${resource.id}`;
    if (posthogDiscoveryAttemptedRef.current.has(attemptKey)) return;
    posthogDiscoveryAttemptedRef.current.add(attemptKey);
    setPosthogDiscoveryBusy(true);
    setPosthogDiscoveryFailedId('');
    void discoverIntegrationResource(connection.id, resource.id)
      .then(updated => {
        if (currentConnectionRef.current?.id !== updated.id) return;
        setConnection(updated);
        onConnected(updated);
      })
      .catch(() => {
        posthogDiscoveryAttemptedRef.current.delete(attemptKey);
        if (currentConnectionRef.current?.id !== connection.id) return;
        setPosthogDiscoveryFailedId(resource.id);
        setError('EngOS could not load event names from the selected PostHog project. Check the EngOS app permissions or retry.');
      })
      .finally(() => {
        if (currentConnectionRef.current?.id === connection.id) setPosthogDiscoveryBusy(false);
      });
  }, [connection, selectedIds, posthogDiscoveryRetry, onConnected]);

  useEffect(() => {
    if (!slackSyncRunId || !projectId) return;
    let active = true;
    let checking = false;
    let attempts = 0;
    let interval = 0;

    const checkSync = async () => {
      if (checking || !active) return;
      checking = true;
      attempts += 1;
      try {
        const connections = await getProjectIntegrations(projectId);
        if (!active) return;
        const refreshed = connections.find(item => item.provider === 'slack' && item.latest_sync?.id === slackSyncRunId);
        if (refreshed?.latest_sync) {
          setConnection(refreshed);
          if (refreshed.latest_sync.status === 'completed') {
            onConnected(refreshed);
            setSlackSyncRunId('');
            onClose();
            return;
          }
          if (refreshed.latest_sync.status === 'failed') {
            onConnected(refreshed);
            if (refreshed.latest_sync.error_code === 'slack_app_not_in_channel') {
              const selectedChannels = refreshed.resources
                .filter(resource => resource.selected)
                .map(resource => resource.name.startsWith('#') ? resource.name : `#${resource.name}`);
              const channelNames = selectedChannels.length > 0 ? selectedChannels.join(', ') : 'the selected channel';
              setError(`Slack cannot read ${channelNames} until the EngOS app is added. In Slack, open each channel's details > Agents & apps > Add agents and apps > EngOS, then save the selection here to retry.`);
            } else {
              setError(`Slack history sync failed (${refreshed.latest_sync.error_code || 'unknown_error'}). Check the app's channel access and save the selection to retry.`);
            }
            setOAuthStatus('');
            setSlackSyncRunId('');
            return;
          }
        }
      } catch {
        // Keep checking; the source sync is already queued and runs independently.
      } finally {
        checking = false;
      }

      if (active && attempts >= 30) {
        setOAuthStatus('Slack history sync is still queued or running. EngOS will continue in the background; you can close this dialog.');
        setSlackSyncRunId('');
      }
    };

    interval = window.setInterval(() => { void checkSync(); }, 1000);
    void checkSync();
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [onClose, onConnected, projectId, slackSyncRunId]);

  const stopGitHubPopupPolling = useCallback(() => {
    if (githubPopupPollRef.current !== null) {
      window.clearInterval(githubPopupPollRef.current);
      githubPopupPollRef.current = null;
    }
  }, []);

  const closeGitHubPopup = useCallback(() => {
    githubInstallChannelRef.current?.close();
    githubInstallChannelRef.current = null;
    const popup = githubPopupRef.current;
    githubPopupRef.current = null;
    githubInstallNonceRef.current = null;
    try {
      if (popup && !popup.closed) popup.close();
    } catch {
      // The popup may have navigated across origins while GitHub was open.
    }
  }, []);

  const abandonGitHubInstall = useCallback(async () => {
    githubInstallHandledRef.current = true;
    stopGitHubPopupPolling();
    closeGitHubPopup();
    try {
      const state = githubInstallStateRef.current;
      if (projectId && state) {
        const result = await cancelGitHubAppInstall(projectId, state);
        githubInstallStateRef.current = null;
        if (result.status !== 'cancelled') throw new Error('GitHub approval completed before cancellation. Refresh connections to review it.');
      }
    } finally {
      setSaving(false);
      setGitHubInstallStatus('');
    }
  }, [closeGitHubPopup, projectId, stopGitHubPopupPolling]);

  const stopProviderOAuthPolling = useCallback(() => {
    if (oauthPopupPollRef.current !== null) {
      window.clearInterval(oauthPopupPollRef.current);
      oauthPopupPollRef.current = null;
    }
  }, []);

  const closeProviderOAuthPopup = useCallback(() => {
    oauthChannelRef.current?.close();
    oauthChannelRef.current = null;
    setOAuthAuthorizationUrl('');
    const popup = oauthPopupRef.current;
    oauthPopupRef.current = null;
    oauthNonceRef.current = null;
    oauthStateRef.current = null;
    try {
      if (popup && !popup.closed) popup.close();
    } catch {
      // The provider popup can be cross-origin until the EngOS callback returns.
    }
  }, []);

  const cancelProviderOAuth = useCallback(async (closeDialog: boolean) => {
    if (oauthHandledRef.current) return;
    oauthHandledRef.current = true;
    stopProviderOAuthPolling();
    const state = oauthStateRef.current;
    setOAuthStatus(state ? 'Cancelling sign-in…' : '');
    setError('');
    let cancellationFailed = false;
    if (state && projectId) {
      try {
        await cancelIntegrationOAuth(projectId, state);
      } catch {
        cancellationFailed = true;
      }
    }
    setSaving(false);
    closeProviderOAuthPopup();
    if (cancellationFailed) {
      setError('EngOS could not cancel this sign-in request. The pending request will expire automatically; check the connection status before starting another attempt.');
      setOAuthStatus('');
    } else if (!closeDialog) {
      setOAuthStatus('Sign-in cancelled. Choose an account or workspace, then start a fresh connection.');
    }
    if (closeDialog) onClose();
  }, [closeProviderOAuthPopup, onClose, projectId, stopProviderOAuthPolling]);

  const openProviderOAuthTab = () => {
    const authorizationUrl = oauthAuthorizationUrl;
    if (!authorizationUrl || !oauthStateRef.current) return;
    try {
      const currentPopup = oauthPopupRef.current;
      if (currentPopup && !currentPopup.closed) currentPopup.close();
      const popup = window.open(authorizationUrl, '_blank');
      if (!popup) {
        oauthPopupRef.current = null;
        setError(`Your browser blocked the ${provider?.label || 'provider'} sign-in tab. Allow pop-ups for EngOS, then try again.`);
        return;
      }
      oauthPopupRef.current = popup;
      popup.focus();
      setError('');
      setOAuthStatus(`Sign in to ${provider?.label || 'the provider'} and approve the requested access. EngOS will return here automatically.`);
    } catch {
      setError(`Could not open the ${provider?.label || 'provider'} sign-in tab. Allow pop-ups for EngOS, then try again.`);
    }
  };

  const finishGitHubAppInstall = useCallback(async (callback: GitHubAppInstallCallback) => {
    const matchesPopupAttempt = callback.popupNonce === githubInstallNonceRef.current;
    const uncorrelatedStateError = callback.status === 'error'
      && callback.reason === 'invalid_state'
      && callback.popupNonce === '';
    if (githubInstallHandledRef.current || (!matchesPopupAttempt && !uncorrelatedStateError)) return;
    githubInstallHandledRef.current = true;
    githubInstallStateRef.current = null;
    stopGitHubPopupPolling();

    if (callback.projectId && callback.projectId !== projectId) {
      setGitHubInstallStatus('');
      setError('GitHub returned an approval for a different project. Reopen the connection from this project and try again.');
      setSaving(false);
      closeGitHubPopup();
      return;
    }
    if (callback.status !== 'connected') {
      setGitHubInstallStatus('');
      setError(githubInstallFailureMessage(callback));
      setSaving(false);
      closeGitHubPopup();
      return;
    }
    if (callback.projectId !== projectId || !callback.connectionId) {
      setGitHubInstallStatus('');
      setError('GitHub approval returned without a verifiable project connection. Start the connection again from EngOS.');
      setSaving(false);
      closeGitHubPopup();
      return;
    }

    setGitHubInstallStatus('GitHub approved. Verifying the saved project connection…');
    const currentAttempt = () => approvalScopeRef.current === approvalScope && githubInstallNonceRef.current === callback.popupNonce;
    try {
      let connected: IntegrationConnection | undefined;
      let lastError: unknown;
      for (let attempt = 0; attempt < 5; attempt += 1) {
        try {
          const connections = await getProjectIntegrations(projectId);
          connected = connections.find(item => item.id === callback.connectionId && item.provider === 'github' && item.status === 'connected');
          lastError = undefined;
        } catch (reason) {
          if (reason instanceof ApiError && reason.status === 401 && authMode === 'oidc') throw reason;
          lastError = reason;
        }
        if (!currentAttempt()) return;
        if (connected) break;
        if (attempt < 4) await new Promise(resolve => window.setTimeout(resolve, 800));
      }
      if (!connected) {
        const detail = lastError instanceof Error ? ` ${lastError.message}` : '';
        throw new Error(`GitHub approval completed, but EngOS could not confirm the saved connection. Close this dialog and reopen GitHub setup to retry.${detail}`);
      }

      onConnected(connected);
      setError('');
      setGitHubInstallStatus('GitHub is connected to this project.');
      setSaving(false);
      closeGitHubPopup();
      onClose();
    } catch (reason) {
      if (!currentAttempt()) return;
      if (reason instanceof ApiError && reason.status === 401 && authMode === 'oidc') {
        setPendingApproval({ kind: 'github', callback, scope: approvalScope });
        setGitHubInstallStatus('Approval received. Sign in to finish verifying the saved connection.');
        try { githubPopupRef.current?.close(); } catch { /* Retain only the correlated read confirmation. */ }
        return;
      }
      setGitHubInstallStatus('');
      setError(reason instanceof Error ? reason.message : 'GitHub approval completed, but EngOS could not confirm the project connection.');
      setSaving(false);
      closeGitHubPopup();
    }
  }, [approvalScope, authMode, closeGitHubPopup, onClose, onConnected, projectId, stopGitHubPopupPolling]);

  const handleGitHubCompletionMessage = useCallback((data: unknown) => {
      if (!data || typeof data !== 'object') return;
      const message = data as Record<string, unknown>;
      if (message.type !== 'engos:github-app-install') return;
      const status = message.status;
      if (typeof status !== 'string' || !['connected', 'cancelled', 'pending', 'error'].includes(status)) return;
      if (typeof message.popupNonce !== 'string') return;
      void finishGitHubAppInstall({
        status: status as GitHubAppInstallStatus,
        projectId: typeof message.projectId === 'string' ? message.projectId : '',
        connectionId: typeof message.connectionId === 'string' ? message.connectionId : '',
        reason: typeof message.reason === 'string' ? message.reason : '',
        popupNonce: message.popupNonce,
      });
  }, [finishGitHubAppInstall]);

  useEffect(() => {
    const handleGitHubPopupMessage = (event: MessageEvent<unknown>) => {
      if (event.origin !== window.location.origin || event.source !== githubPopupRef.current) return;
      handleGitHubCompletionMessage(event.data);
    };
    window.addEventListener('message', handleGitHubPopupMessage);
    return () => window.removeEventListener('message', handleGitHubPopupMessage);
  }, [handleGitHubCompletionMessage]);

  useEffect(() => () => {
    githubInstallHandledRef.current = true;
    const state = githubInstallStateRef.current;
    if (projectId && state) void cancelGitHubAppInstall(projectId, state).catch(() => undefined);
    githubInstallStateRef.current = null;
    githubInstallChannelRef.current?.close();
    githubInstallChannelRef.current = null;
    if (githubPopupPollRef.current !== null) window.clearInterval(githubPopupPollRef.current);
    const popup = githubPopupRef.current;
    githubPopupRef.current = null;
    githubInstallNonceRef.current = null;
    try {
      if (popup && !popup.closed) popup.close();
    } catch {
      // Ignore cross-origin access while cleaning up an abandoned popup.
    }
  }, [projectId, approvalScope]);

  useEffect(() => () => {
    if (oauthPopupPollRef.current !== null) window.clearInterval(oauthPopupPollRef.current);
    oauthChannelRef.current?.close();
    oauthChannelRef.current = null;
    const state = oauthStateRef.current;
    if (state) void cancelIntegrationOAuth(projectId, state).catch(() => undefined);
    const popup = oauthPopupRef.current;
    oauthPopupRef.current = null;
    oauthNonceRef.current = null;
    oauthStateRef.current = null;
    try {
      if (popup && !popup.closed) popup.close();
    } catch {
      // Ignore cross-origin access while cleaning up an abandoned OAuth popup.
    }
  }, [projectId, approvalScope]);

  useEffect(() => {
    let active = true;
    getIntegrationCatalog(projectId)
      .then(items => { if (active) setProviders(items); })
      .catch(() => { if (active) setError('Could not load the supported integrations. Check the EngOS API and try again.'); })
      .finally(() => { if (active) setLoadingCatalog(false); });
    return () => { active = false; };
  }, [projectId]);

  useEffect(() => {
    if (!existingConnection) return;
    setConnection(existingConnection);
    setActiveProviderId(existingConnection.provider);
    setSelectedIds(new Set(existingConnection.resources.filter(resource => resource.selected).map(resource => resource.id)));
    setWorkflowMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, workflowPhaseTextFromResource(resource)])));
    setStatusActivityMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, statusActivityTextFromResource(resource)])));
    setVelocityEffortFields(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, velocityEffortFieldFromResource(resource)])));
    setAllocationEffortUnits(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, allocationEffortUnitFromResource(resource)])));
    setDefectTypeMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, defectTypeMappingTextFromResource(resource)])));
    setDefectLabelMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, defectLabelMappingTextFromResource(resource)])));
    setTestCaseTypeMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, testCaseTypeMappingTextFromResource(resource)])));
    setRegressionSuiteIdMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, regressionSuiteIdsTextFromResource(resource)])));
    setRegressionPipelineDefinitionIdMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, regressionPipelineDefinitionIdsTextFromResource(resource)])));
    setSmokePipelineDefinitionIdMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, smokePipelineDefinitionIdsTextFromResource(resource)])));
    setStoryTypeMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, storyTypeMappingTextFromResource(resource)])));
    setRiskTypeMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, mappedIssueTypesFromResource(resource, '_engos_risk_type_aliases')])));
    setIncidentTypeMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, mappedIssueTypesFromResource(resource, '_engos_incident_type_aliases')])));
    setPostIncidentReviewTypeMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, mappedIssueTypesFromResource(resource, '_engos_post_incident_review_type_aliases')])));
    setIncidentLifecycleMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, incidentLifecycleMappingTextFromResource(resource)])));
    setIncidentServiceFieldMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, incidentServiceFieldFromResource(resource)])));
    setPrometheusServiceLabelMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, prometheusServiceLabelKeyFromResource(resource)])));
    setPrometheusQueryMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, prometheusQueryMappingFromResource(resource)])));
    setPrometheusOutageThresholdMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, prometheusOutageThresholdFromResource(resource)])));
    setPrometheusP95ObjectiveMsMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, prometheusP95ObjectiveMsFromResource(resource)])));
    setPrometheusUtilizationTargetPercentMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, prometheusUtilizationTargetPercentFromResource(resource)])));
    setPrometheusThroughputUnitMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, prometheusThroughputUnitFromResource(resource)])));
    setCelonisProcessMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, celonisProcessMappingFromResource(resource)])));
    setPosthogAnalyticsMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, postHogAnalyticsMappingFromResource(resource)])));
    setGithubHotfixTaskMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, githubHotfixTaskMappingTextFromResource(resource)])));
    setChangeRequestTypeMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, mappedIssueTypesFromResource(resource, '_engos_change_request_type_aliases')])));
    setChangeApprovalStateMappings(Object.fromEntries(existingConnection.resources.map(resource => [resource.id, changeApprovalStateTextFromResource(resource)])));
    setMappingStage(!manageResources);
    const sync = existingConnection.latest_sync;
    setAssigneeSync(!manageResources && sync && ['queued', 'running', 'failed'].includes(sync.status)
      ? { connectionId: existingConnection.id, runId: sync.id, state: sync.status === 'failed' ? 'failed' : 'waiting' } : null);
  }, [existingConnection, manageResources]);

  const refreshAssigneeMappings = useCallback(async () => {
    if (!connection) return;
    const request = ++identityRequestRef.current;
    const scope = approvalScope;
    setLoadingIdentities(true);
    setIdentityError('');
    try {
      const data = await getProviderAssigneeIdentities(connection.id);
      if (identityRequestRef.current !== request || approvalScopeRef.current !== scope) return;
      setIdentityData(data);
      setSelectedMappingUsers(Object.fromEntries(
        data.identities.map(identity => [`${identity.source_record_id}:${identity.identity_index}`, identity.mapped_user_id || '']),
      ));
    } catch (reason) {
      if (identityRequestRef.current !== request || approvalScopeRef.current !== scope) return;
      setIdentityError(reason instanceof Error ? reason.message : 'Could not load provider assignee mappings.');
    } finally {
      if (identityRequestRef.current === request && approvalScopeRef.current === scope) setLoadingIdentities(false);
    }
  }, [connection, approvalScope]);

  useEffect(() => {
    if (mappingStage && connection && !assigneeSync) void refreshAssigneeMappings();
    return () => { identityRequestRef.current += 1; };
  }, [mappingStage, connection, assigneeSync, refreshAssigneeMappings]);

  useEffect(() => {
    if (!mappingStage || !assigneeSync || assigneeSync.state !== 'waiting') return;
    let active = true;
    let timer = 0;
    let attempts = 0;
    let readErrors = 0;
    const check = async () => {
      try {
        const connections = await getProjectIntegrations(projectId);
        if (!active || approvalScopeRef.current !== approvalScope) return;
        const current = connections.find(item => item.id === assigneeSync.connectionId);
        const sync = current?.latest_sync;
        if (sync?.id === assigneeSync.runId && sync.status === 'completed') {
          setAssigneeSync(null);
          return;
        }
        if (sync?.id === assigneeSync.runId && sync.status === 'failed') {
          setAssigneeSync({ ...assigneeSync, state: 'failed' });
          return;
        }
        readErrors = 0;
      } catch {
        if (!active || approvalScopeRef.current !== approvalScope) return;
        readErrors += 1;
      }
      attempts += 1;
      if (attempts >= 60 || readErrors >= 3) {
        setAssigneeSync({ ...assigneeSync, state: 'unconfirmed' });
        return;
      }
      timer = window.setTimeout(() => { void check(); }, 1000);
    };
    void check();
    return () => { active = false; window.clearTimeout(timer); };
  }, [mappingStage, assigneeSync, projectId, approvalScope]);

  const provider = useMemo(
    () => providers.find(item => item.id === activeProviderId) || null,
    [activeProviderId, providers],
  );

  const toggleResource = (id: string) => {
    setSelectedIds(current => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else if (connection?.provider === 'celonis' || connection?.provider === 'posthog') return new Set([id]);
      else next.add(id);
      return next;
    });
  };

  const prepareConnection = useCallback((verified: IntegrationConnection) => {
    setCredentials({});
    setSelectedIds(new Set(verified.resources.filter(resource => resource.selected).map(resource => resource.id)));
    setWorkflowMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, workflowPhaseTextFromResource(resource)])));
    setStatusActivityMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, statusActivityTextFromResource(resource)])));
    setVelocityEffortFields(Object.fromEntries(verified.resources.map(resource => [resource.id, velocityEffortFieldFromResource(resource)])));
    setAllocationEffortUnits(Object.fromEntries(verified.resources.map(resource => [resource.id, allocationEffortUnitFromResource(resource)])));
    setDefectTypeMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, defectTypeMappingTextFromResource(resource)])));
    setDefectLabelMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, defectLabelMappingTextFromResource(resource)])));
    setTestCaseTypeMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, testCaseTypeMappingTextFromResource(resource)])));
    setStoryTypeMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, storyTypeMappingTextFromResource(resource)])));
    setRiskTypeMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, mappedIssueTypesFromResource(resource, '_engos_risk_type_aliases')])));
    setIncidentTypeMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, mappedIssueTypesFromResource(resource, '_engos_incident_type_aliases')])));
    setPostIncidentReviewTypeMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, mappedIssueTypesFromResource(resource, '_engos_post_incident_review_type_aliases')])));
    setIncidentLifecycleMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, incidentLifecycleMappingTextFromResource(resource)])));
    setIncidentServiceFieldMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, incidentServiceFieldFromResource(resource)])));
    setPrometheusServiceLabelMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, prometheusServiceLabelKeyFromResource(resource)])));
    setPrometheusQueryMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, prometheusQueryMappingFromResource(resource)])));
    setPrometheusOutageThresholdMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, prometheusOutageThresholdFromResource(resource)])));
    setPrometheusP95ObjectiveMsMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, prometheusP95ObjectiveMsFromResource(resource)])));
    setPrometheusUtilizationTargetPercentMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, prometheusUtilizationTargetPercentFromResource(resource)])));
    setPrometheusThroughputUnitMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, prometheusThroughputUnitFromResource(resource)])));
    setCelonisProcessMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, celonisProcessMappingFromResource(resource)])));
    setPosthogAnalyticsMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, postHogAnalyticsMappingFromResource(resource)])));
    setChangeApprovalStateMappings(Object.fromEntries(verified.resources.map(resource => [resource.id, changeApprovalStateTextFromResource(resource)])));
    setConnection(verified);
  }, []);

  const handleConnect = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!projectId || !provider) return;
    if (!provider.connect_available || !['oauth', 'private_url'].includes(provider.auth_method)) {
      setError('This integration does not accept customer-provided credentials.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const verified = await connectProjectIntegration(projectId, provider.id, credentials);
      prepareConnection(verified);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Connection verification failed.');
    } finally {
      setSaving(false);
    }
  };

  const finishProviderOAuth = useCallback(async (callback: IntegrationOAuthCallback) => {
    const matchesPopupAttempt = callback.popupNonce === oauthNonceRef.current;
    const uncorrelatedStateError = callback.status === 'error'
      && callback.reason === 'invalid_state'
      && callback.popupNonce === '';
    if (oauthHandledRef.current || (!matchesPopupAttempt && !uncorrelatedStateError)) return;
    if (callback.provider !== activeProviderId && !uncorrelatedStateError) return;
    oauthHandledRef.current = true;
    oauthStateRef.current = null;
    stopProviderOAuthPolling();

    if (callback.projectId && callback.projectId !== projectId) {
      setOAuthStatus('');
      setError('The provider returned an approval for a different project. Start sign-in again from this project.');
      setSaving(false);
      closeProviderOAuthPopup();
      return;
    }
    if (callback.status !== 'connected') {
      setOAuthStatus('');
      setError(integrationOAuthFailureMessage(callback));
      setSaving(false);
      closeProviderOAuthPopup();
      return;
    }
    if (callback.projectId !== projectId || !callback.connectionId || callback.provider !== activeProviderId) {
      setOAuthStatus('');
      setError('Provider approval returned without a verifiable project connection. Start sign-in again from EngOS.');
      setSaving(false);
      closeProviderOAuthPopup();
      return;
    }

    setOAuthStatus('Approval received. Confirming the saved connection...');
    const currentAttempt = () => approvalScopeRef.current === approvalScope && oauthNonceRef.current === callback.popupNonce;
    try {
      let connected: IntegrationConnection | undefined;
      let lastError: unknown;
      for (let attempt = 0; attempt < 5; attempt += 1) {
        try {
          const connections = await getProjectIntegrations(projectId);
          connected = connections.find(item => item.id === callback.connectionId
            && item.provider === callback.provider && item.status === 'connected');
          lastError = undefined;
        } catch (reason) {
          if (reason instanceof ApiError && reason.status === 401 && authMode === 'oidc') throw reason;
          lastError = reason;
        }
        if (!currentAttempt()) return;
        if (connected) break;
        if (attempt < 4) await new Promise(resolve => window.setTimeout(resolve, 800));
      }
      if (!connected) {
        const detail = lastError instanceof Error ? ` ${lastError.message}` : '';
        throw new Error(`Sign-in completed, but EngOS could not confirm the saved connection.${detail}`);
      }
      prepareConnection(connected);
      setOAuthStatus(`${provider?.label || 'Provider'} is connected. Select which resources EngOS may sync.`);
      setError('');
      setSaving(false);
      closeProviderOAuthPopup();
    } catch (reason) {
      if (!currentAttempt()) return;
      if (reason instanceof ApiError && reason.status === 401 && authMode === 'oidc') {
        setPendingApproval({ kind: 'oauth', callback, scope: approvalScope });
        setOAuthStatus('Approval received. Sign in to finish verifying the saved connection.');
        try { oauthPopupRef.current?.close(); } catch { /* Retain only the correlated read confirmation. */ }
        return;
      }
      setOAuthStatus('');
      setError(reason instanceof Error ? reason.message : 'Provider approval completed, but EngOS could not confirm the connection.');
      setSaving(false);
      closeProviderOAuthPopup();
    }
  }, [activeProviderId, approvalScope, authMode, closeProviderOAuthPopup, prepareConnection, projectId, provider?.label, stopProviderOAuthPolling]);

  useEffect(() => {
    if (!pendingApproval) return;
    if (pendingApproval.scope !== approvalScope) { setPendingApproval(null); return; }
    if (!browserRequestsCurrent(browserRequestRevision())) return;
    setPendingApproval(null);
    // A verified recovery repeats only the saved-connection GET, never provider start or selection writes.
    if (pendingApproval.kind === 'github' && githubInstallNonceRef.current === pendingApproval.callback.popupNonce) {
      githubInstallHandledRef.current = false;
      void finishGitHubAppInstall(pendingApproval.callback);
    } else if (pendingApproval.kind === 'oauth' && oauthNonceRef.current === pendingApproval.callback.popupNonce) {
      oauthHandledRef.current = false;
      void finishProviderOAuth(pendingApproval.callback);
    }
  }, [approvalScope, finishGitHubAppInstall, finishProviderOAuth, pendingApproval, recoveryRevision]);

  useEffect(() => {
    const handleProviderMessage = (event: MessageEvent<unknown>) => {
      if (event.origin !== window.location.origin || event.source !== oauthPopupRef.current) return;
      const callback = parseIntegrationOAuthMessage(event.data, oauthNonceRef.current);
      if (callback) void finishProviderOAuth(callback);
    };
    window.addEventListener('message', handleProviderMessage);
    return () => window.removeEventListener('message', handleProviderMessage);
  }, [finishProviderOAuth]);

  const handleProviderOAuth = async () => {
    if (!projectId || !provider || provider.auth_type !== 'oauth_authorization_code') return;
    if (!provider.connect_available) {
      setError(provider.availability_reason || 'EngOS-managed sign-in is unavailable for this integration.');
      return;
    }
    const missing = provider.fields.find(field => field.required && !credentials[field.key]?.trim());
    if (missing) {
      setError(`Enter ${missing.label.toLocaleLowerCase()} before continuing.`);
      return;
    }
    const popupNonce = window.crypto.randomUUID();
    const popup = window.open(
      'about:blank',
      '_blank',
    );
    if (!popup) {
      setError(`Your browser blocked the ${provider.label} popup. Allow pop-ups for EngOS, then try again.`);
      return;
    }
    oauthPopupRef.current = popup;
    oauthHandledRef.current = false;
    oauthNonceRef.current = popupNonce;
    oauthStateRef.current = null;
    setOAuthAuthorizationUrl('');
    // Same-origin, per-attempt delivery also works if Slack drops window.opener.
    try {
      oauthChannelRef.current = new BroadcastChannel(integrationOAuthChannelName(popupNonce));
      oauthChannelRef.current.onmessage = event => {
        const callback = parseIntegrationOAuthMessage(event.data, oauthNonceRef.current);
        if (callback) void finishProviderOAuth(callback);
      };
    } catch {
      oauthChannelRef.current = null;
    }
    setSaving(true);
    setError('');
    setOAuthStatus(`Opening ${provider.label} sign-in in a new tab or window...`);
    try {
      const currentHash = window.location.hash.split('?', 1)[0];
      const routeHash = currentHash.startsWith('#/') ? currentHash : '#/dashboard';
      const returnHash = `${routeHash}?integration_oauth_nonce=${encodeURIComponent(popupNonce)}`;
      const result = await startIntegrationOAuth(projectId, provider.id, credentials, returnHash);
      const authorizationUrl = new URL(result.authorization_url);
      if (authorizationUrl.origin !== OAUTH_PROVIDER_ORIGINS[provider.id]) {
        throw new Error('EngOS returned an invalid provider authorization link.');
      }
      const state = authorizationUrl.searchParams.get('state');
      if (!state) throw new Error('EngOS returned a provider sign-in link without a verification state.');
      oauthStateRef.current = state;
      setOAuthAuthorizationUrl(authorizationUrl.toString());
      if (oauthHandledRef.current) {
        oauthStateRef.current = null;
        void cancelIntegrationOAuth(projectId, state).catch(() => undefined);
        return;
      }
      const activePopup = oauthPopupRef.current;
      if (!activePopup || activePopup.closed) throw new Error(`The ${provider.label} sign-in tab closed before sign-in started. Try again.`);
      activePopup.location.href = authorizationUrl.toString();
      activePopup.focus();
      setOAuthStatus(`Sign in to ${provider.label} and approve the requested access. EngOS will return here automatically.`);

      const startedAt = Date.now();
      let popupClosedAt: number | null = null;
      oauthPopupPollRef.current = window.setInterval(() => {
        if (oauthHandledRef.current) return;
        const activePopup = oauthPopupRef.current;
        if (!activePopup) return;
        if (Date.now() - startedAt > 15 * 60 * 1000) {
          oauthHandledRef.current = true;
          stopProviderOAuthPolling();
          const state = oauthStateRef.current;
          if (state) void cancelIntegrationOAuth(projectId, state).catch(() => undefined);
          setOAuthStatus('');
          setError('Provider approval timed out. Start sign-in again.');
          setSaving(false);
          closeProviderOAuthPopup();
          return;
        }
        if (activePopup.closed) {
          // The completion page closes itself; allow its queued result to arrive
          // before interpreting a closed window as user cancellation.
          popupClosedAt ??= Date.now();
          if (Date.now() - popupClosedAt < 1200) return;
          oauthHandledRef.current = true;
          stopProviderOAuthPolling();
          const state = oauthStateRef.current;
          if (state) void cancelIntegrationOAuth(projectId, state).catch(() => undefined);
          setOAuthStatus('');
          setError('The provider window closed before EngOS received confirmation. Start sign-in again to finish connecting.');
          setSaving(false);
          closeProviderOAuthPopup();
          return;
        }
        try {
          const popupUrl = new URL(activePopup.location.href);
          if (popupUrl.origin !== window.location.origin) return;
          const callback = parseIntegrationOAuthCallback(popupUrl.hash);
          if (callback) void finishProviderOAuth(callback);
        } catch {
          // Reading the provider-origin URL is blocked by the browser; poll until EngOS receives the callback.
        }
      }, 600);
    } catch (reason) {
      if (oauthHandledRef.current) return;
      setOAuthStatus('');
      setError(reason instanceof Error ? reason.message : `Could not start ${provider.label} sign-in.`);
      setSaving(false);
      stopProviderOAuthPolling();
      closeProviderOAuthPopup();
    }
  };

  const handleGitHubAppInstall = async () => {
    if (!projectId) return;
    const popup = window.open(
      'about:blank',
      '_blank',
    );
    if (!popup) {
      setError('Your browser blocked the GitHub popup. Allow pop-ups for EngOS, then click Open GitHub approval again.');
      return;
    }
    githubPopupRef.current = popup;
    githubInstallHandledRef.current = false;
    const popupNonce = window.crypto.randomUUID();
    githubInstallNonceRef.current = popupNonce;
    // GitHub may sever window.opener; correlate same-origin completion by attempt.
    try {
      githubInstallChannelRef.current = new BroadcastChannel(`engos:github-app-install:${popupNonce}`);
      githubInstallChannelRef.current.onmessage = event => handleGitHubCompletionMessage(event.data);
    } catch {
      githubInstallChannelRef.current = null;
    }
    setSaving(true);
    setError('');
    setGitHubInstallStatus('Opening GitHub in a new tab or window...');
    try {
      const currentHash = window.location.hash.split('?', 1)[0];
      const routeHash = currentHash.startsWith('#/') ? currentHash : '#/dashboard';
      const returnHash = `${routeHash}?github_app_popup_nonce=${encodeURIComponent(popupNonce)}`;
      const result = await startGitHubAppInstall(projectId, returnHash, credentials.github_account?.trim() || undefined);
      const authorizationUrl = new URL(result.authorization_url);
      if (authorizationUrl.origin !== 'https://github.com' || !authorizationUrl.pathname.startsWith('/apps/')) {
        throw new Error('EngOS returned an invalid GitHub authorization link.');
      }
      const state = authorizationUrl.searchParams.get('state');
      if (!state) throw new Error('GitHub approval returned without a verification state.');
      if (githubInstallHandledRef.current) {
        await cancelGitHubAppInstall(projectId, state);
        return;
      }
      githubInstallStateRef.current = state;
      if (popup.closed) throw new Error('The GitHub popup was closed before sign-in started. Click Open GitHub approval to try again.');
      popup.location.href = authorizationUrl.toString();
      popup.focus();
      setGitHubInstallStatus('Finish approving EngOS in the GitHub window. This dialog checks for completion automatically and will close when the connection is confirmed.');

      const startedAt = Date.now();
      githubPopupPollRef.current = window.setInterval(() => {
        if (githubInstallHandledRef.current) return;
        if (Date.now() - startedAt > 15 * 60 * 1000) {
          void abandonGitHubInstall().then(() => setError('GitHub approval timed out. Start the connection again.'))
            .catch(() => setError('Could not cancel GitHub approval. Try Cancel again.'));
          return;
        }
        if (popup.closed) {
          void abandonGitHubInstall().then(() => setError('GitHub approval cancelled because its window closed. Start sign-in again when ready.'))
            .catch(() => setError('Could not cancel GitHub approval. Try Cancel again.'));
          return;
        }
        try {
          const popupUrl = new URL(popup.location.href);
          if (popupUrl.origin !== window.location.origin) return;
          const callback = parseGitHubAppInstallCallback(popupUrl.hash);
          if (callback) void finishGitHubAppInstall(callback);
        } catch {
          // Reading a GitHub-origin URL is intentionally blocked; keep polling until the callback returns to EngOS.
        }
      }, 600);
    } catch (reason) {
      if (githubInstallHandledRef.current) return;
      setError(reason instanceof Error ? reason.message : 'Could not start GitHub App sign-in.');
      setSaving(false);
      setGitHubInstallStatus('');
      stopGitHubPopupPolling();
      closeGitHubPopup();
      const state = githubInstallStateRef.current;
      if (state) void cancelGitHubAppInstall(projectId, state).then(() => { githubInstallStateRef.current = null; })
        .catch(() => setError('Could not cancel GitHub approval. Try Cancel again.'));
    }
  };

  const finish = async () => {
    if (!connection) return;
    if (connection.provider === 'posthog' && connection.resources.some(resource =>
      selectedIds.has(resource.id)
      && resource.resource_type === 'posthog_project'
      && !['complete', 'incomplete'].includes(String(resource.metadata?.event_inventory_status)),
    )) {
      setError('Wait for PostHog event discovery to finish before saving the project selection.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const supportsWorkflowMapping = ['jira', 'azure_devops'].includes(connection.provider);
      const workflowResources = supportsWorkflowMapping
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && (
          resource.resource_type === 'board_project'
          || resource.resource_type === 'ado_project'
          || (connection.provider === 'azure_devops' && resource.resource_type === 'ado_team')
        ))
        : [];
      const workflowPhaseMappings = workflowResources.length > 0
        ? Object.fromEntries(workflowResources.map(resource => [
          resource.id,
          workflowPhaseMappingFromText(workflowMappings[resource.id] || emptyWorkflowPhaseText()),
        ]))
        : undefined;
      const activityResources = ['jira', 'azure_devops'].includes(connection.provider)
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && (
          resource.resource_type === 'board_project' || resource.resource_type === 'ado_project'
        ))
        : [];
      const statusActivityMappingsForResources = activityResources.length > 0
        ? Object.fromEntries(activityResources.map(resource => [
          resource.id,
          statusActivityMappingFromText(statusActivityMappings[resource.id] ?? statusActivityTextFromResource(resource)),
        ]))
        : undefined;
      const effortResources = connection.provider === 'azure_devops'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'ado_team')
        : [];
      const effortFieldMappings = effortResources.length > 0
        ? Object.fromEntries(effortResources.map(resource => [resource.id, velocityEffortFields[resource.id] || '']))
        : undefined;
      const allocationEffortUnitMappings = effortResources.length > 0
        ? Object.fromEntries(effortResources.map(resource => [resource.id, allocationEffortUnits[resource.id] || '']))
        : undefined;
      const defectResources = ['jira', 'azure_devops'].includes(connection.provider)
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && (
          resource.resource_type === 'board_project' || resource.resource_type === 'ado_project'
        ))
        : [];
      const defectMappings = defectResources.length > 0
        ? Object.fromEntries(defectResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(defectTypeMappings[resource.id] || ''),
        ]))
        : undefined;
      const gitlabDefectResources = connection.provider === 'gitlab_ci'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'gitlab_project')
        : [];
      const defectLabelsForResources = gitlabDefectResources.length > 0
        ? Object.fromEntries(gitlabDefectResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(defectLabelMappings[resource.id] ?? defectLabelMappingTextFromResource(resource)),
        ]))
        : undefined;
      const testCaseResources = connection.provider === 'jira'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'board_project')
        : [];
      const testCaseTypeMappingsForResources = testCaseResources.length > 0
        ? Object.fromEntries(testCaseResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(testCaseTypeMappings[resource.id] ?? testCaseTypeMappingTextFromResource(resource)),
        ]))
        : undefined;
      const incidentResources = ['jira', 'azure_devops'].includes(connection.provider)
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && (
          resource.resource_type === 'board_project' || resource.resource_type === 'ado_project'
        ))
        : [];
      const incidentTypeMappingsForResources = incidentResources.length > 0
        ? Object.fromEntries(incidentResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(incidentTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_incident_type_aliases')),
        ]))
        : undefined;
      const postIncidentReviewTypeMappingsForResources = incidentResources.length > 0
        ? Object.fromEntries(incidentResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(postIncidentReviewTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_post_incident_review_type_aliases')),
        ]))
        : undefined;
      const incidentLifecycleMappingsForResources = incidentResources.length > 0
        ? Object.fromEntries(incidentResources.map(resource => {
          const existing = incidentLifecycleMappingTextFromResource(resource);
          const mapping = incidentLifecycleMappings[resource.id] ?? existing;
          return [resource.id, {
            started: defectTypeNamesFromText(mapping.started),
            restored: defectTypeNamesFromText(mapping.restored),
          }];
        }))
        : undefined;
      const incidentServiceFieldMappingsForResources = incidentResources.length > 0
        ? Object.fromEntries(incidentResources.map(resource => [
          resource.id,
          incidentServiceFieldMappings[resource.id] ?? incidentServiceFieldFromResource(resource),
        ]))
        : undefined;
      const prometheusMetricResources = connection.provider === 'prometheus'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'prometheus_metric')
        : [];
      const prometheusServiceLabelMappingsForResources = prometheusMetricResources.length > 0
        ? Object.fromEntries(prometheusMetricResources.map(resource => [
          resource.id,
          prometheusServiceLabelMappings[resource.id] ?? prometheusServiceLabelKeyFromResource(resource),
        ]))
        : undefined;
      const prometheusOutageThresholdMappingsForResources = prometheusMetricResources.length > 0
        ? Object.fromEntries(prometheusMetricResources
          .filter(resource => prometheusAvailabilityMetricUnit(resource.external_id) !== null)
          .map(resource => {
            const rawThreshold = prometheusOutageThresholdMappings[resource.id]
              ?? prometheusOutageThresholdFromResource(resource);
            const cleanedThreshold = rawThreshold.trim();
            const threshold = cleanedThreshold === '' ? null : Number(cleanedThreshold);
            if (threshold !== null && !Number.isFinite(threshold)) {
              throw new Error(`Enter a finite outage threshold for ${resource.name}.`);
            }
            return [resource.id, threshold];
          }))
        : undefined;
      const prometheusP95ObjectiveMsMappingsForResources = prometheusMetricResources.length > 0
        ? Object.fromEntries(prometheusMetricResources
          .filter(resource => prometheusSupportsP95Objective(resource.external_id))
          .map(resource => {
            const rawObjective = prometheusP95ObjectiveMsMappings[resource.id]
              ?? prometheusP95ObjectiveMsFromResource(resource);
            const cleanedObjective = rawObjective.trim();
            const objective = cleanedObjective === '' ? null : Number(cleanedObjective);
            if (objective !== null && (!Number.isFinite(objective) || objective <= 0 || objective > 3_600_000)) {
              throw new Error(`Enter a p95 objective greater than 0 and no more than 3,600,000 milliseconds for ${resource.name}.`);
            }
            return [resource.id, objective];
          }))
        : undefined;
      const prometheusQueryMappingsForResources = prometheusMetricResources.length > 0
        ? Object.fromEntries(prometheusMetricResources
          .filter(resource => prometheusSupportsQueryIdentityMapping(resource.external_id))
          .map(resource => {
            const mapping = prometheusQueryMappings[resource.id] ?? prometheusQueryMappingFromResource(resource);
            const labelKey = mapping.labelKey.trim();
            const identity = mapping.identity.trim();
            if (Boolean(labelKey) !== Boolean(identity)) {
              throw new Error('Enter both the exact query label key and identity value for ' + resource.name + ', or leave both blank.');
            }
            return [resource.id, { label_key: labelKey, identity }];
          }))
        : undefined;
      const prometheusUtilizationTargetPercentMappingsForResources = prometheusMetricResources.length > 0
        ? Object.fromEntries(prometheusMetricResources
          .filter(resource => prometheusMetricSupportsUtilization(resource.external_id))
          .map(resource => {
            const rawTarget = prometheusUtilizationTargetPercentMappings[resource.id]
              ?? prometheusUtilizationTargetPercentFromResource(resource);
            const cleanedTarget = rawTarget.trim();
            const target = cleanedTarget === '' ? null : Number(cleanedTarget);
            if (target !== null && (!Number.isFinite(target) || target <= 0 || target > 100)) {
              throw new Error(`Enter a utilization target greater than 0 and no more than 100 percent for ${resource.name}.`);
            }
            if (target !== null && !(prometheusServiceLabelMappings[resource.id] ?? prometheusServiceLabelKeyFromResource(resource)).trim()) {
              throw new Error(`Map the exact Prometheus service label key before setting a utilization target for ${resource.name}.`);
            }
            return [resource.id, target];
          }))
        : undefined;
      const prometheusThroughputUnitMappingsForResources = prometheusMetricResources.length > 0
        ? Object.fromEntries(prometheusMetricResources
          .filter(resource => prometheusMetricSupportsThroughput(resource.external_id))
          .map(resource => {
            const rawUnit = prometheusThroughputUnitMappings[resource.id]
              ?? prometheusThroughputUnitFromResource(resource);
            const unit = rawUnit.trim();
            if (unit && !PROMETHEUS_THROUGHPUT_UNITS.some(([supportedUnit]) => supportedUnit === unit)) {
              throw new Error(`Choose a supported per-second unit for ${resource.name}.`);
            }
            return [resource.id, unit || null];
          }))
        : undefined;
      const storyResources = ['jira', 'azure_devops'].includes(connection.provider)
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && (
          resource.resource_type === 'board_project' || resource.resource_type === 'ado_project'
        ))
        : [];
      const storyTypeMappingsForResources = storyResources.length > 0
        ? Object.fromEntries(storyResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(storyTypeMappings[resource.id] ?? storyTypeMappingTextFromResource(resource)),
        ]))
        : undefined;
      const changeRequestResources = ['jira', 'azure_devops'].includes(connection.provider)
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && (
          resource.resource_type === 'board_project' || resource.resource_type === 'ado_project'
        ))
        : [];
      const changeRequestTypeMappingsForResources = changeRequestResources.length > 0
        ? Object.fromEntries(changeRequestResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(changeRequestTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_change_request_type_aliases')),
        ]))
        : undefined;
      const riskResources = ['jira', 'azure_devops'].includes(connection.provider)
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && (
          resource.resource_type === 'board_project' || resource.resource_type === 'ado_project'
        ))
        : [];
      const riskTypeMappingsForResources = riskResources.length > 0
        ? Object.fromEntries(riskResources.map(resource => [
          resource.id,
          defectTypeNamesFromText(riskTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_risk_type_aliases')),
        ]))
        : undefined;
      const changeApprovalStateMappingsForResources: Record<string, ChangeApprovalStateMapping> | undefined = changeRequestResources.length > 0
        ? Object.fromEntries(changeRequestResources.map(resource => {
          const mapping = changeApprovalStateMappings[resource.id] ?? changeApprovalStateTextFromResource(resource);
          return [resource.id, {
            pending: defectTypeNamesFromText(mapping.pending),
            approved: defectTypeNamesFromText(mapping.approved),
            rejected: defectTypeNamesFromText(mapping.rejected),
          }];
        }))
        : undefined;
      const regressionSuiteResources = connection.provider === 'testrail'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'testrail_project')
        : [];
      const regressionSuiteIdMappingsForResources = regressionSuiteResources.length > 0
        ? Object.fromEntries(regressionSuiteResources.map(resource => [
          resource.id,
          (regressionSuiteIdMappings[resource.id] ?? regressionSuiteIdsTextFromResource(resource))
            .split(/[,;\s]+/).map(suiteId => suiteId.trim()).filter(Boolean),
        ]))
        : undefined;
      const regressionPipelineResources = connection.provider === 'azure_pipelines'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'ado_project')
        : [];
      const regressionPipelineDefinitionIdMappingsForResources = regressionPipelineResources.length > 0
        ? Object.fromEntries(regressionPipelineResources.map(resource => [
          resource.id,
          (regressionPipelineDefinitionIdMappings[resource.id] ?? regressionPipelineDefinitionIdsTextFromResource(resource))
            .split(/[,;\s]+/).map(definitionId => definitionId.trim()).filter(Boolean),
        ]))
        : undefined;
      const smokePipelineDefinitionIdMappingsForResources = regressionPipelineResources.length > 0
        ? Object.fromEntries(regressionPipelineResources.map(resource => [
          resource.id,
          (smokePipelineDefinitionIdMappings[resource.id] ?? smokePipelineDefinitionIdsTextFromResource(resource))
            .split(/[,;\s]+/).map(definitionId => definitionId.trim()).filter(Boolean),
        ]))
        : undefined;
      const celonisProcessResources = connection.provider === 'celonis'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'celonis_process_record')
        : [];
      const celonisProcessMappingsForResources = celonisProcessResources.length > 0
        ? Object.fromEntries(celonisProcessResources.map(resource => [
          resource.id,
          celonisProcessPayload(celonisProcessMappings[resource.id] ?? celonisProcessMappingFromResource(resource)),
        ]))
        : undefined;
      const posthogProjectResources = connection.provider === 'posthog'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'posthog_project')
        : [];
      const posthogAnalyticsMappingsForResources = posthogProjectResources.length > 0
        ? Object.fromEntries(posthogProjectResources.map(resource => [
          resource.id,
          posthogAnalyticsMappings[resource.id] ?? postHogAnalyticsMappingFromResource(resource),
        ]))
        : undefined;
      const surveyMonkeySurveyResources = connection.provider === 'surveymonkey'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'surveymonkey_survey')
        : [];
      const surveyMonkeyFeedbackMappingsForResources = surveyMonkeySurveyResources.length > 0
        ? Object.fromEntries(surveyMonkeySurveyResources.map(resource => [
          resource.id,
          surveyMonkeyFeedbackMappings[resource.id] ?? surveyMonkeyFeedbackMappingFromResource(resource),
        ]))
        : undefined;
      const teamsResources = connection.provider === 'microsoft_teams'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'team')
        : [];
      const teamsCollaborationMappingsForResources = teamsResources.length > 0
        ? Object.fromEntries(teamsResources.map(resource => [
          resource.id,
          teamsCollaborationMappings[resource.id] ?? teamsCollaborationMappingFromResource(resource),
        ]))
        : undefined;
      const githubRepositoryResources = connection.provider === 'github'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'repository')
        : [];
      const githubHotfixTaskMappingsForResources = githubRepositoryResources.length > 0
        ? Object.fromEntries(githubRepositoryResources.map(resource => [
          resource.id,
          githubHotfixTaskNamesFromText(githubHotfixTaskMappings[resource.id] ?? githubHotfixTaskMappingTextFromResource(resource)),
        ]))
        : undefined;
      const githubProjectResources = connection.provider === 'github'
        ? connection.resources.filter(resource => selectedIds.has(resource.id) && resource.resource_type === 'github_project')
        : [];
      for (const resource of githubProjectResources) {
        const mapping = githubProjectSprintMappings[resource.id] ?? githubProjectSprintMappingFromMetadata(resource.metadata);
        const mappingError = githubProjectSprintMappingError(mapping, githubProjectFieldsFromMetadata(resource.metadata), resource.name);
        if (mappingError) throw new Error(mappingError);
      }
      const githubProjectSprintMappingsForResources = githubProjectResources.length > 0
        ? Object.fromEntries(githubProjectResources.map(resource => [
          resource.id,
          githubProjectSprintMappingPayload(githubProjectSprintMappings[resource.id] ?? githubProjectSprintMappingFromMetadata(resource.metadata)),
        ]))
        : undefined;
      const saved = await selectIntegrationResources(
        connection.id,
        [...selectedIds],
        workflowPhaseMappings,
        effortFieldMappings,
        defectMappings,
        testCaseTypeMappingsForResources,
        incidentTypeMappingsForResources,
        postIncidentReviewTypeMappingsForResources,
        defectLabelsForResources,
        storyTypeMappingsForResources,
        changeRequestTypeMappingsForResources,
        incidentLifecycleMappingsForResources,
        prometheusServiceLabelMappingsForResources,
        incidentServiceFieldMappingsForResources,
        prometheusOutageThresholdMappingsForResources,
        prometheusP95ObjectiveMsMappingsForResources,
        prometheusThroughputUnitMappingsForResources,
        changeApprovalStateMappingsForResources,
        regressionSuiteIdMappingsForResources,
        regressionPipelineDefinitionIdMappingsForResources,
        smokePipelineDefinitionIdMappingsForResources,
        statusActivityMappingsForResources,
        riskTypeMappingsForResources,
        prometheusQueryMappingsForResources,
        prometheusUtilizationTargetPercentMappingsForResources,
        celonisProcessMappingsForResources,
        posthogAnalyticsMappingsForResources,
        allocationEffortUnitMappings,
        githubHotfixTaskMappingsForResources,
        surveyMonkeyFeedbackMappingsForResources,
        teamsCollaborationMappingsForResources,
        githubProjectSprintMappingsForResources,
      );
      const latestSync = selectedIds.size > 0 ? await syncIntegrationConnection(connection.id) : null;
      if (latestSync) saved.latest_sync = { id: latestSync.id, status: latestSync.status, records_seen: 0, records_saved: 0, error_code: null, started_at: new Date().toISOString(), completed_at: null };
      if (latestSync && connection.provider === 'slack') {
        setConnection(saved);
        setSlackSyncRunId(latestSync.id);
        setOAuthStatus('Slack history is syncing. This dialog will close automatically when the result is confirmed.');
        onConnected(saved);
        return;
      }
      onConnected(saved);
      if (latestSync && ['jira', 'azure_devops', 'gitlab_ci', 'testrail'].includes(connection.provider)) {
        setLoadingIdentities(false);
        setIdentityData(null);
        setIdentityError('');
        setAssigneeSync(latestSync.status === 'completed' ? null : {
          connectionId: connection.id, runId: latestSync.id,
          state: latestSync.status === 'failed' ? 'failed' : 'waiting',
        });
        setConnection(saved);
        setMappingStage(true);
      } else {
        onClose();
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save the selected resources.');
    } finally {
      setSaving(false);
    }
  };

  const saveAssigneeMapping = async (identity: ProviderAssigneeIdentities['identities'][number]) => {
    if (!connection) return;
    const sourceRecordId = identity.source_record_id;
    const identityKey = `${sourceRecordId}:${identity.identity_index}`;
    const userId = selectedMappingUsers[identityKey];
    if (!userId) {
      setIdentityError('Choose an active workspace member before saving this mapping.');
      return;
    }
    setMappingBusyId(identityKey);
    setIdentityError('');
    try {
      await mapProviderAssigneeIdentity(connection.id, sourceRecordId, userId, identity.identity_index);
      await refreshAssigneeMappings();
    } catch (reason) {
      setIdentityError(reason instanceof Error ? reason.message : 'Could not save this provider identity mapping.');
    } finally {
      setMappingBusyId('');
    }
  };

  const removeAssigneeMapping = async (mappingId: string, sourceRecordId: string, identityIndex: number) => {
    if (!connection) return;
    const identityKey = `${sourceRecordId}:${identityIndex}`;
    setMappingBusyId(identityKey);
    setIdentityError('');
    try {
      await unmapProviderAssigneeIdentity(connection.id, mappingId);
      await refreshAssigneeMappings();
    } catch (reason) {
      setIdentityError(reason instanceof Error ? reason.message : 'Could not remove this provider identity mapping.');
    } finally {
      setMappingBusyId('');
    }
  };

  const changeProvider = (id: string) => {
    setActiveProviderId(id);
    setCredentials({});
    setConnection(null);
    setMappingStage(false);
    setAssigneeSync(null);
    setIdentityData(null);
    setIdentityError('');
    setWorkflowMappings({});
    setVelocityEffortFields({});
    setAllocationEffortUnits({});
    setDefectTypeMappings({});
    setTestCaseTypeMappings({});
    setRiskTypeMappings({});
    setRegressionPipelineDefinitionIdMappings({});
    setIncidentTypeMappings({});
    setPostIncidentReviewTypeMappings({});
    setPrometheusQueryMappings({});
    setPrometheusUtilizationTargetPercentMappings({});
    setGithubHotfixTaskMappings({});
    setIncidentLifecycleMappings({});
    setError('');
  };

  return (
    <div className="ob-integration-overlay" role="presentation" onMouseDown={event => {
      if (event.target === event.currentTarget && !saving) onClose();
    }}>
      <section className="ob-integration-dialog" role="dialog" aria-modal="true" aria-labelledby="ob-integration-title">
        <header className="ob-integration-header">
          <div>
            <h2 id="ob-integration-title">{mappingStage && connection ? `Map ${provider?.label || connection.provider} assignees` : connection ? `${provider?.label || 'Integration'} verified` : provider ? `Connect ${provider.label}` : 'Choose an integration'}</h2>
            <p>{mappingStage ? 'Match provider assignees to active EngOS workspace members and review existing mappings. Display names are suggestions only and are never matched automatically.' : provider?.id === 'github' ? 'GitHub handles sign-in and permission approval. Your GitHub password and any personal access token are never sent to EngOS.' : provider?.auth_type === 'oauth_authorization_code' ? 'Sign in with the provider and approve access in a new tab or window. EngOS returns here when the connection is verified.' : 'Credentials are sent to the EngOS API over the same-origin connection and stored encrypted on the server.'}</p>
          </div>
          <button
            type="button"
            className="ob-integration-close"
            onClick={() => oauthPopupRef.current && !oauthHandledRef.current ? void cancelProviderOAuth(true) : onClose()}
            aria-label="Close integration dialog"
            disabled={saving && (!oauthPopupRef.current || oauthHandledRef.current)}
          ><X size={18} /></button>
        </header>

        {!projectId ? (
          <div className="ob-integration-body"><p className="ob-integration-message">Save the project in the first onboarding step before connecting a source.</p></div>
        ) : loadingCatalog ? (
          <div className="ob-integration-body ob-integration-loading"><LoaderCircle size={18} className="ob-spin" /> Loading integration catalog…</div>
        ) : mappingStage && connection ? (
          <div className="ob-integration-body">
            {assigneeSync?.state === 'waiting' && <p className="ob-integration-message" role="status" aria-live="polite">Syncing selected resources. Assignee mappings will be available when the import completes.</p>}
            {assigneeSync?.state === 'failed' && <div className="ob-integration-error" role="alert">The source sync failed. Edit the resource selection and save it again to retry.</div>}
            {assigneeSync?.state === 'unconfirmed' && <div className="ob-integration-error" role="alert">Could not confirm the source sync status. Check again or close this dialog and review the connection status.</div>}
            {!assigneeSync && <>
            {loadingIdentities && <div className="ob-integration-loading"><LoaderCircle size={18} className="ob-spin" /> Checking the latest complete provider inventory…</div>}
            {identityData?.status === 'unavailable' && <p className="ob-integration-message">{identityData.reason || 'A complete current inventory is not available yet. Refresh after the provider sync completes.'}</p>}
            {identityData?.test_case_status === 'unavailable' && identityData.test_case_reason && <p className="ob-integration-message">Test Case assignments are not current yet: {identityData.test_case_reason}</p>}
            {!!identityData?.unmappable_assignment_count && <p className="ob-integration-message">{identityData.unmappable_assignment_count} assigned record(s) have missing or ambiguous identity information. EngOS will keep affected personal-card metrics N/A until resolved; names are not used to guess ownership.</p>}
            {identityData?.identities.map(identity => (
              <div className="ob-integration-resource-item" key={`${identity.source_record_id}:${identity.identity_index}`}>
                <div className="ob-integration-resource">
                  <span>
                    <strong>{identity.display_name}</strong>
                    <small>{identity.record_count} current assignment(s) · {identity.record_types.join(', ')}</small>
                    {identity.mapped_user_name && <small>Currently mapped to {identity.mapped_user_name}</small>}
                    {identity.automatic_email_match && <small>The provider email matches an active member. Remove this mapping and resolve any duplicate member emails before relying on automatic matching.</small>}
                  </span>
                </div>
                <div className="ob-integration-workflow-field ob-integration-velocity-field">
                  <span>EngOS workspace member</span>
                  <select
                    aria-label={`EngOS workspace member for ${identity.display_name}`}
                    value={selectedMappingUsers[`${identity.source_record_id}:${identity.identity_index}`] || ''}
                    onChange={event => setSelectedMappingUsers(current => ({ ...current, [`${identity.source_record_id}:${identity.identity_index}`]: event.target.value }))}
                    disabled={identity.automatic_email_match || mappingBusyId === `${identity.source_record_id}:${identity.identity_index}`}
                  >
                    <option value="">Leave unmapped</option>
                    {identityData.members.map(member => (
                      <option value={member.id} key={member.id}>{member.display_name} · {member.role}</option>
                    ))}
                  </select>
                  <div className="ob-integration-actions">
                    <button type="button" className="ob-integration-primary" onClick={() => void saveAssigneeMapping(identity)} disabled={identity.automatic_email_match || mappingBusyId === `${identity.source_record_id}:${identity.identity_index}` || !selectedMappingUsers[`${identity.source_record_id}:${identity.identity_index}`]}>
                      {mappingBusyId === `${identity.source_record_id}:${identity.identity_index}` ? 'Saving…' : 'Save mapping'}
                    </button>
                    {identity.mapping_id && <button type="button" className="ob-integration-secondary" onClick={() => void removeAssigneeMapping(identity.mapping_id!, identity.source_record_id, identity.identity_index)} disabled={mappingBusyId === `${identity.source_record_id}:${identity.identity_index}`}><Trash2 size={14} /> Remove mapping</button>}
                  </div>
                </div>
              </div>
            ))}
            {identityData?.status === 'ready' && identityData.identities.length === 0 && !identityData.unmappable_assignment_count && (
              <p className="ob-integration-message">No assignees need mapping in this current inventory. Exact provider email matches continue to work automatically.</p>
            )}
            {identityError && <div className="ob-integration-error" role="alert">{identityError}</div>}
            </>}
            <footer className="ob-integration-actions">
              <button type="button" className="ob-integration-secondary" onClick={() => setMappingStage(false)} disabled={loadingIdentities || !!mappingBusyId}>
                Edit resource selection and mappings
              </button>
              {assigneeSync?.state === 'unconfirmed' ? (
                <button type="button" className="ob-integration-secondary" onClick={() => setAssigneeSync({ ...assigneeSync, state: 'waiting' })}><RefreshCw size={14} /> Check sync status</button>
              ) : (
                <button type="button" className="ob-integration-secondary" onClick={() => void refreshAssigneeMappings()} disabled={loadingIdentities || !!mappingBusyId || !!assigneeSync}><RefreshCw size={14} /> Refresh identities</button>
              )}
              <button type="button" className="ob-integration-primary" onClick={onClose} disabled={loadingIdentities || !!mappingBusyId}>Done</button>
            </footer>
          </div>
        ) : !provider ? (
          <div className="ob-integration-body">
            <div className="ob-integration-provider-grid">
              {providers.map(item => (
                <button type="button" key={item.id} className={`ob-integration-provider${item.status === 'unavailable' ? ' is-unavailable' : ''}`} onClick={() => changeProvider(item.id)}>
                  <span>{item.label}</span>
                  <small>{item.category.replaceAll('_', ' ')}</small>
                  <span className={`ob-integration-provider-status is-${item.status.replaceAll('_', '-')}`}>{providerStatusLabel(item.status)}</span>
                </button>
              ))}
            </div>
          </div>
        ) : connection ? (
          <div className="ob-integration-body">
            <div className="ob-integration-success"><Check size={17} /> Verified account: <strong>{connection.account_name || connection.account_id}</strong></div>
            <p className="ob-integration-message">Choose which discovered resources EngOS may read. No resources are selected unless you select them here.</p>
            {connection.provider === 'slack' && (
              <>
                <p className="ob-integration-message">Before syncing history, add the EngOS app to every selected Slack channel: open channel details &gt; Agents &amp; apps &gt; Add agents and apps &gt; EngOS. Then save the selection here.</p>
                {oauthStatus && <p className="ob-integration-message" role="status" aria-live="polite">{oauthStatus}</p>}
              </>
            )}
            {connection.provider === 'jira' && connection.settings.sprint_board_discovery_status === 'partial' && (
              <p className="ob-integration-message">Some Jira Scrum boards could not be discovered. Check that this account can browse Jira Software boards; project-level Jira sync remains available.</p>
            )}
            {connection.provider === 'jira' && connection.settings.sprint_board_discovery_status !== 'partial' && !connection.resources.some(resource => resource.resource_type === 'jira_board') && (
              <p className="ob-integration-message">No Jira Scrum boards were discovered for these projects. Team Velocity needs an accessible Scrum board configured with a Story Points estimate field; Kanban boards are not used.</p>
            )}
            {connection.provider === 'github' && connection.settings.project_discovery_status === 'unavailable' && (
              <p className="ob-integration-message">GitHub Projects could not be read for this installation, so sprint cards cannot use them yet. Organization-owned projects need the EngOS GitHub App's organization Projects: read permission; refresh after GitHub approves it. Repository sync is unaffected.</p>
            )}
            {connection.provider === 'azure_devops' && connection.settings.team_discovery_status === 'partial' && (
              <p className="ob-integration-message">Some Azure DevOps teams could not be discovered. Check team listing permissions; project-level work-item sync remains available.</p>
            )}
            {connection.provider === 'azure_devops' && connection.settings.team_discovery_status !== 'partial' && !connection.resources.some(resource => resource.resource_type === 'ado_team') && (
              <p className="ob-integration-message">No Azure DevOps teams were discovered. Team Velocity requires a selected team with an explicit estimate field and completed-state mapping.</p>
            )}
            {connection.resources.length > 0 ? (
              <div className="ob-integration-resources">
                {connection.resources.map(resource => {
                  const supportsWorkflowMapping = ['jira', 'azure_devops'].includes(connection.provider)
                    && (resource.resource_type === 'board_project'
                      || resource.resource_type === 'ado_project'
                      || (connection.provider === 'azure_devops' && resource.resource_type === 'ado_team'));
                  const supportsVelocityMapping = connection.provider === 'azure_devops' && resource.resource_type === 'ado_team';
                  const supportsDefectTypeMapping = ['jira', 'azure_devops'].includes(connection.provider)
                    && (resource.resource_type === 'board_project' || resource.resource_type === 'ado_project');
                  const supportsGitlabDefectLabelMapping = connection.provider === 'gitlab_ci'
                    && resource.resource_type === 'gitlab_project';
                  const supportsTestCaseTypeMapping = connection.provider === 'jira' && resource.resource_type === 'board_project';
                  const supportsRegressionSuiteMapping = connection.provider === 'testrail' && resource.resource_type === 'testrail_project';
                  const supportsRegressionPipelineMapping = connection.provider === 'azure_pipelines' && resource.resource_type === 'ado_project';
                  const supportsStoryTypeMapping = ['jira', 'azure_devops'].includes(connection.provider)
                    && (resource.resource_type === 'board_project' || resource.resource_type === 'ado_project');
                  const supportsIncidentTypeMapping = (connection.provider === 'jira' && resource.resource_type === 'board_project')
                    || (connection.provider === 'azure_devops' && resource.resource_type === 'ado_project');
                  const supportsChangeRequestTypeMapping = ['jira', 'azure_devops'].includes(connection.provider)
                    && (resource.resource_type === 'board_project' || resource.resource_type === 'ado_project');
                  const supportsRiskTypeMapping = ['jira', 'azure_devops'].includes(connection.provider)
                    && (resource.resource_type === 'board_project' || resource.resource_type === 'ado_project');
                  const supportsActivityMapping = ['jira', 'azure_devops'].includes(connection.provider)
                    && (resource.resource_type === 'board_project' || resource.resource_type === 'ado_project');
                  const supportsPrometheusServiceLabelMapping = connection.provider === 'prometheus'
                    && resource.resource_type === 'prometheus_metric';
                  const supportsPrometheusQueryMapping = supportsPrometheusServiceLabelMapping
                    && prometheusSupportsQueryIdentityMapping(resource.external_id);
                  const supportsPrometheusUtilizationTarget = supportsPrometheusServiceLabelMapping
                    && prometheusMetricSupportsUtilization(resource.external_id);
                  const supportsPrometheusThroughputMapping = supportsPrometheusServiceLabelMapping
                    && prometheusMetricSupportsThroughput(resource.external_id);
                  const supportsCelonisProcessMapping = connection.provider === 'celonis'
                    && resource.resource_type === 'celonis_process_record';
                  const supportsPostHogAnalyticsMapping = connection.provider === 'posthog'
                    && resource.resource_type === 'posthog_project';
                  const supportsSurveyMonkeyFeedbackMapping = connection.provider === 'surveymonkey'
                    && resource.resource_type === 'surveymonkey_survey';
                  const supportsTeamsCollaborationMapping = connection.provider === 'microsoft_teams'
                    && resource.resource_type === 'team';
                  const supportsGithubHotfixTaskMapping = connection.provider === 'github'
                    && resource.resource_type === 'repository';
                  const supportsGithubProjectSprintMapping = connection.provider === 'github'
                    && resource.resource_type === 'github_project';
                  const githubProjectMapping = githubProjectSprintMappings[resource.id] ?? githubProjectSprintMappingFromMetadata(resource.metadata);
                  const githubProjectFields = supportsGithubProjectSprintMapping ? githubProjectFieldsFromMetadata(resource.metadata) : null;
                  const githubProjectStatusOptions = githubProjectFields?.single_select.find(field => field.id === githubProjectMapping.status_field_id)?.options ?? [];
                  const updateGithubProjectMapping = (update: (mapping: GitHubProjectSprintMapping) => GitHubProjectSprintMapping) => setGithubProjectSprintMappings(current => ({
                    ...current,
                    [resource.id]: update(current[resource.id] ?? githubProjectSprintMappingFromMetadata(resource.metadata)),
                  }));
                  const mappingText = workflowMappings[resource.id] || emptyWorkflowPhaseText();
                  const activityMappingText = statusActivityMappings[resource.id] ?? statusActivityTextFromResource(resource);
                  const celonisMappingText = celonisProcessMappings[resource.id] ?? celonisProcessMappingFromResource(resource);
                  const celonisFields = supportsCelonisProcessMapping ? celonisFieldsFromResource(resource) : [];
                  const updateCelonisMapping = (key: keyof CelonisProcessMappingText, value: string) => setCelonisProcessMappings(current => ({
                    ...current,
                    [resource.id]: { ...(current[resource.id] ?? celonisProcessMappingFromResource(resource)), [key]: value },
                  }));
                  const posthogMappingText = posthogAnalyticsMappings[resource.id] ?? postHogAnalyticsMappingFromResource(resource);
                  const posthogEvents = supportsPostHogAnalyticsMapping ? postHogEventNamesFromResource(resource) : [];
                  const posthogProperties = supportsPostHogAnalyticsMapping ? postHogEventPropertiesFromResource(resource) : [];
                  const surveyMonkeyMappingText = surveyMonkeyFeedbackMappings[resource.id] ?? surveyMonkeyFeedbackMappingFromResource(resource);
                  const surveyMonkeyQuestions = supportsSurveyMonkeyFeedbackMapping ? surveyMonkeyRatingQuestionsFromResource(resource) : [];
                  const teamsCollaborationMappingText = teamsCollaborationMappings[resource.id] ?? teamsCollaborationMappingFromResource(resource);
                  const updatePosthogMapping = (key: PostHogEventMappingKey, value: string) => setPosthogAnalyticsMappings(current => ({
                    ...current,
                    [resource.id]: { ...(current[resource.id] ?? postHogAnalyticsMappingFromResource(resource)), [key]: value },
                  }));
                  const updatePosthogContentProperty = (value: string) => setPosthogAnalyticsMappings(current => ({
                    ...current,
                    [resource.id]: { ...(current[resource.id] ?? postHogAnalyticsMappingFromResource(resource)), content_id_property: value },
                  }));
                  const updatePosthogContentPrivacy = (value: boolean) => setPosthogAnalyticsMappings(current => ({
                    ...current,
                    [resource.id]: { ...(current[resource.id] ?? postHogAnalyticsMappingFromResource(resource)), content_privacy_acknowledged: value },
                  }));
                  const updateSurveyMonkeyQuestion = (questionId: string) => {
                    const question = surveyMonkeyQuestions.find(item => item.question_id === questionId);
                    setSurveyMonkeyFeedbackMappings(current => ({
                      ...current,
                      [resource.id]: {
                        ...(current[resource.id] ?? surveyMonkeyFeedbackMappingFromResource(resource)),
                        page_id: question?.page_id ?? '',
                        question_id: question?.question_id ?? '',
                      },
                    }));
                  };
                  const updateSurveyMonkeyPrivacyAcknowledgement = (checked: boolean) => setSurveyMonkeyFeedbackMappings(current => ({
                    ...current,
                    [resource.id]: {
                      ...(current[resource.id] ?? surveyMonkeyFeedbackMappingFromResource(resource)),
                      privacy_acknowledged: checked,
                    },
                  }));
                  const updateTeamsCollaborationPrivacyAcknowledgement = (checked: boolean) => setTeamsCollaborationMappings(current => ({
                    ...current,
                    [resource.id]: { privacy_acknowledged: checked },
                  }));
                  return (
                    <div key={resource.id} className="ob-integration-resource-item">
                      <label className="ob-integration-resource">
                        <input type="checkbox" checked={selectedIds.has(resource.id)} onChange={() => toggleResource(resource.id)} />
                        <span>
                          <strong>{resource.name}</strong>
                          <small>{resource.resource_type.replaceAll('_', ' ')} · {resource.external_id}</small>
                          {resource.resource_type === 'jira_board' && <small>Team Velocity uses closed sprint membership and the board's Story Points field.</small>}
                          {resource.resource_type === 'github_project' && <small>GitHub Project — sprint cards use its Iteration field and an explicit Status mapping.</small>}
                        </span>
                      </label>
                      {supportsGithubProjectSprintMapping && githubProjectFields && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow" open>
                          <summary>GitHub Project sprint mapping <span>(required for sprint, velocity, and blocker cards)</span></summary>
                          <p>Choose the Iteration field that defines sprints and the single-select Status field, then map each Status option explicitly. EngOS never guesses fields or statuses from their names. Unmapped options keep items out of completion totals. Items with the exact label "blocked" also count as blocked. Without an estimate field, Team Velocity counts completed items and is labelled as item counts, not story points. GitHub keeps no field history, so a mapped estimate is its current value, and carry-over stays N/A.</p>
                          <div className="ob-integration-workflow-fields">
                            <label className="ob-integration-workflow-field">
                              <span>Iteration field</span>
                              <select
                                value={githubProjectMapping.iteration_field_id}
                                onChange={event => updateGithubProjectMapping(mapping => ({ ...mapping, iteration_field_id: event.target.value }))}
                              >
                                <option value="">{githubProjectFields.iteration.length ? 'Choose a field' : 'No Iteration field in this project'}</option>
                                {githubProjectFields.iteration.map(field => <option value={field.id} key={field.id}>{field.name}</option>)}
                              </select>
                            </label>
                            <label className="ob-integration-workflow-field">
                              <span>Status field</span>
                              <select
                                value={githubProjectMapping.status_field_id}
                                onChange={event => updateGithubProjectMapping(mapping => withGitHubProjectStatusField(mapping, event.target.value))}
                              >
                                <option value="">Choose a field</option>
                                {githubProjectFields.single_select.map(field => <option value={field.id} key={field.id}>{field.name}</option>)}
                              </select>
                            </label>
                            {githubProjectStatusOptions.map(option => (
                              <label className="ob-integration-workflow-field" key={option.id}>
                                <span>Status: {option.name}</span>
                                <select
                                  value={githubProjectStatusCategory(githubProjectMapping, option.id)}
                                  onChange={event => updateGithubProjectMapping(mapping => withGitHubProjectStatusCategory(mapping, option.id, event.target.value as GitHubProjectStatusCategory))}
                                >
                                  {GITHUB_PROJECT_STATUS_CATEGORIES.map(category => <option value={category.value} key={category.value || 'none'}>{category.label}</option>)}
                                </select>
                              </label>
                            ))}
                            <label className="ob-integration-workflow-field">
                              <span>Estimate field (optional)</span>
                              <select
                                value={githubProjectMapping.estimate_field_id}
                                onChange={event => updateGithubProjectMapping(mapping => ({ ...mapping, estimate_field_id: event.target.value, estimate_unit: event.target.value ? mapping.estimate_unit : '' }))}
                              >
                                <option value="">None — count completed items</option>
                                {githubProjectFields.number.map(field => <option value={field.id} key={field.id}>{field.name}</option>)}
                              </select>
                            </label>
                            {githubProjectMapping.estimate_field_id && (
                              <label className="ob-integration-workflow-field">
                                <span>Estimate unit</span>
                                <select
                                  value={githubProjectMapping.estimate_unit}
                                  onChange={event => updateGithubProjectMapping(mapping => ({ ...mapping, estimate_unit: event.target.value as GitHubProjectEstimateUnit }))}
                                >
                                  <option value="">Choose the unit this field records</option>
                                  {GITHUB_PROJECT_ESTIMATE_UNITS.map(unit => <option value={unit.value} key={unit.value}>{unit.label}</option>)}
                                </select>
                              </label>
                            )}
                          </div>
                        </details>
                      )}
                      {supportsGithubHotfixTaskMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow" open>
                          <summary>Release Cycle Time — Hotfix classification</summary>
                          <p>Enter exact GitHub deployment task names reserved for production hotfixes, one per line or comma separated. Matching is case-insensitive and uses the complete task name only—EngOS does not infer hotfixes from titles, branches, or substrings. The Hotfix detail reports mean commit-to-production time for successful, explicitly production-marked, non-transient deployments. Every selected repository needs a mapping and complete task metadata; leave blank when the provider task does not reliably distinguish hotfixes.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Exact production hotfix deployment tasks</span>
                            <textarea
                              rows={2}
                              maxLength={12800}
                              value={githubHotfixTaskMappings[resource.id] ?? githubHotfixTaskMappingTextFromResource(resource)}
                              onChange={event => setGithubHotfixTaskMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsCelonisProcessMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow" open>
                          <summary>Celonis process-event mapping <span>(required for Process Efficiency; supports Automation Opportunities)</span></summary>
                          <p>Choose one process-event record for this project and map its exact case, activity, and timestamp fields. Enter exact activity names. Process Efficiency is active-time / completed-case cycle-time; each event activity is assumed to remain in effect until the next timestamp, and every interval from mapped start through completion must be classified. Optionally map manual activities to assess for the Automation Opportunities card. That card reports observed activity only; EngOS does not infer automation impact or savings. EngOS keeps aggregate results only, not case identifiers or raw events. Automation Rate remains N/A unless a separate authoritative automation measure is connected.</p>
                          <div className="ob-integration-workflow-fields">
                            {([
                              ['caseFieldId', 'Case ID field', celonisMappingText.caseFieldId],
                              ['activityFieldId', 'Activity field', celonisMappingText.activityFieldId],
                              ['timestampFieldId', 'Event timestamp field', celonisMappingText.timestampFieldId],
                            ] as Array<[keyof CelonisProcessMappingText, string, string]>).map(([key, label, value]) => (
                              <label className="ob-integration-workflow-field" key={key}>
                                <span>{label}</span>
                                <select value={value} onChange={event => updateCelonisMapping(key, event.target.value)}>
                                  <option value="">Choose a field</option>
                                  {celonisFields.map(field => (
                                    <option value={field.id} key={field.id}>{field.name} ({field.type})</option>
                                  ))}
                                </select>
                              </label>
                            ))}
                            {([
                              ['startActivities', 'Start activities', 'Created, Submitted'],
                              ['completionActivities', 'Completion activities', 'Completed, Closed'],
                              ['activeActivities', 'Active activities', 'Created, Processing, Approved'],
                              ['waitingActivities', 'Waiting activities', 'Waiting for Approval, On Hold'],
                              ['manualCandidateActivities', 'Manual candidate activities (optional)', 'Document verification, Approval review'],
                            ] as Array<[keyof CelonisProcessMappingText, string, string]>).map(([key, label, placeholder]) => (
                              <label className="ob-integration-workflow-field" key={key}>
                                <span>{label} (exact names, comma separated)</span>
                                <textarea
                                  rows={2}
                                  value={celonisMappingText[key]}
                                  placeholder={placeholder}
                                  onChange={event => updateCelonisMapping(key, event.target.value)}
                                />
                              </label>
                            ))}
                          </div>
                        </details>
                      )}
                      {supportsPostHogAnalyticsMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow" open>
                          <summary>Map product analytics events <span>(active users, adoption, engagement, content interaction, content trend, dashboard usage)</span></summary>
                          {resource.metadata?.event_inventory_status === 'not_loaded' && <p role="status">{posthogDiscoveryBusy ? 'Loading event and property names from PostHog…' : 'Event names are not loaded yet.'}</p>}
                          {posthogDiscoveryFailedId === resource.id && (
                            <p role="alert">Event discovery failed. <button type="button" onClick={() => { posthogDiscoveryAttemptedRef.current.delete(`${connection.id}:${resource.id}`); setPosthogDiscoveryFailedId(''); setError(''); setPosthogDiscoveryRetry(value => value + 1); }}>Retry discovery</button></p>
                          )}
                          <p>Choose exact discovered PostHog events. Active and eligible people are distinct PostHog persons in the last 30 days; adoption and engagement count distinct people from that eligible-event cohort who also triggered the mapped event. Content Trend compares event counts across adjacent 30-day windows. Content Interaction reports the share of identified content viewers who interacted or shared and views per identified content item; map separate view, interaction, and share events. Its content identifier property must be privacy-safe, and EngOS stores aggregate counts only—not content IDs, event rows, person IDs, or content bodies. For Dashboard Usage, map an event emitted specifically by the dashboard or dashboard set being measured; EngOS counts distinct identified viewers and total view events, but not session duration or unrepresented dashboards. Feature Flags inventory is optional with the feature_flag:read scope; Feature Flag Lifecycle needs a separate change-history source.</p>
                          {resource.metadata?.event_inventory_complete === false && <p>PostHog reported a capped or incomplete event-definition inventory. Only currently discovered event names can be selected; mapped-event aggregates are still queried exactly.</p>}
                          <div className="ob-integration-workflow-fields">
                            {([
                              ['active_event', 'Active-user event'],
                              ['eligible_event', 'Eligible-user event'],
                              ['adoption_event', 'Adoption event'],
                              ['engagement_event', 'Engagement event'],
                              ['content_interaction_event', 'Content interaction event'],
                              ['content_view_event', 'Content view event'],
                              ['content_share_event', 'Content share event'],
                              ['dashboard_view_event', 'Dashboard-view event'],
                            ] as Array<[PostHogEventMappingKey, string]>).map(([key, label]) => (
                              <label className="ob-integration-workflow-field" key={key}>
                                <span>{label}</span>
                                <select value={posthogMappingText[key]} onChange={event => updatePosthogMapping(key, event.target.value)}>
                                  <option value="">Not mapped</option>
                                  {posthogEvents.map(eventName => <option value={eventName} key={eventName}>{eventName}</option>)}
                                </select>
                              </label>
                            ))}
                            <label className="ob-integration-workflow-field">
                              <span>Content identifier property</span>
                              <select
                                value={posthogMappingText.content_id_property}
                                onChange={event => updatePosthogContentProperty(event.target.value)}
                              >
                                <option value="">Not mapped</option>
                                {posthogProperties.map(property => <option value={property} key={property}>{property}</option>)}
                              </select>
                              <small>The EngOS PostHog app requests read access to event-property definitions. Only privacy-safe property names are listed; the property must be present on the mapped view event.</small>
                            </label>
                            <label className="ob-integration-workflow-field">
                              <span>Content data privacy confirmation</span>
                              <input
                                type="checkbox"
                                checked={posthogMappingText.content_privacy_acknowledged}
                                onChange={event => updatePosthogContentPrivacy(event.target.checked)}
                              />
                              <small>I confirm these events come from a properly noticed/consented analytics source and the content identifier does not identify a person. EngOS retains aggregate counts only.</small>
                            </label>
                            {resource.metadata?.event_property_inventory_status === 'permission_unavailable' && <p>PostHog did not allow event-property discovery. Reconnect after the EngOS app is configured to request the required read permission.</p>}
                            {resource.metadata?.event_property_inventory_status === 'incomplete' && <p>The PostHog event-property inventory was capped or incomplete. Rediscover the project before using Content Interaction metrics.</p>}
                          </div>
                        </details>
                      )}
                      {supportsSurveyMonkeyFeedbackMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow" open>
                          <summary>Map project feedback rating <span>(User Feedback card)</span></summary>
                          <p>Choose one exact discovered numeric question. EngOS requests only completed-response aggregate rollups created in the rolling 30-day window and stores the score sum, response counts, scale, and timestamps. Respondent identities, individual answers, and free-text responses are not requested or retained. This survey is assigned to this project; no release-level attribution or survey invitation response rate is inferred.</p>
                          {resource.metadata?.rating_question_inventory_capped === true && <p>EngOS lists at most 100 numeric single-choice questions per survey. Only discovered numeric scales are available for mapping.</p>}
                          {surveyMonkeyQuestions.length === 0 && <p>No supported numeric single-choice questions were discovered. The User Feedback card remains N/A until a numeric scale is available.</p>}
                          <label className="ob-integration-workflow-field">
                            <span>Rating question</span>
                            <select
                              value={surveyMonkeyMappingText.question_id}
                              onChange={event => updateSurveyMonkeyQuestion(event.target.value)}
                            >
                              <option value="">Not mapped</option>
                              {surveyMonkeyQuestions.map(question => (
                                <option key={`${question.page_id}:${question.question_id}`} value={question.question_id}>
                                  {question.heading} · scale {question.min_value}–{question.max_value}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label className="ob-integration-workflow-field">
                            <span>Privacy and retention confirmation</span>
                            <input
                              type="checkbox"
                              checked={surveyMonkeyMappingText.privacy_acknowledged}
                              onChange={event => updateSurveyMonkeyPrivacyAcknowledgement(event.target.checked)}
                            />
                            <small>I confirm this project survey was collected with appropriate notice/consent and is within our retention policy.</small>
                          </label>
                        </details>
                      )}
                      {supportsTeamsCollaborationMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow" open>
                          <summary>Collaboration Rate data <span>(privacy-safe 30-day participation)</span></summary>
                          <p>EngOS calculates the share of eligible members who posted at least one top-level message in this Team’s visible channels during the last 30 days. Select one Team per project to populate the card. This measures participation, not collaboration quality or cross-team interaction. Microsoft Graph may include message content in its response; EngOS does not use it for this calculation or store it. Names, member IDs, channel IDs, and individual messages are not persisted. A complete paginated sync is required; small active/inactive cohorts are suppressed.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Privacy and data-use confirmation</span>
                            <input
                              type="checkbox"
                              checked={teamsCollaborationMappingText.privacy_acknowledged}
                              onChange={event => updateTeamsCollaborationPrivacyAcknowledgement(event.target.checked)}
                            />
                            <small>I confirm this Team’s visible channel activity may be processed for aggregate participation and is within our notice/consent and retention policy.</small>
                          </label>
                        </details>
                      )}
                      {supportsPrometheusServiceLabelMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Prometheus signal mapping <span>(service identity, query identity, utilization target, outage threshold, p95 objective, and throughput)</span></summary>
                          <p>Enter the exact Prometheus label key whose value identifies the monitored service or target. EngOS retains only this configured identity from each series; other label values remain discarded. To populate Query Performance, map both the exact query-label key and identity value on a latency/duration metric. Agent Fleet requires the standard up metric, an exact job/query filter (for example job=engos-agents), and a unique target-identity label; it reports only the targets in that selected Prometheus scope. Only match flags and mapping fingerprints are retained with samples. Service Utilization requires an explicit usage/utilization ratio or percentage metric and a per-resource target; it shows the maximum fresh individual service series without summing or averaging. Availability metrics can use the optional outage threshold and bounded 7-day history. A latency/duration metric can use a p95 objective in milliseconds; the Performance SLA card compares only the latest p95-labelled sample and does not claim historical SLA attainment. Map Throughput only to a selected rate metric that already reports a per-second gauge; cumulative _total/counter metrics are rejected and never converted into rates. Sync after changing mappings.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Prometheus service label key</span>
                            <textarea
                              rows={1}
                              value={prometheusServiceLabelMappings[resource.id] ?? prometheusServiceLabelKeyFromResource(resource)}
                              placeholder="service"
                              onChange={event => setPrometheusServiceLabelMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                          {prometheusAvailabilityMetricUnit(resource.external_id) && (() => {
                            const unit = prometheusAvailabilityMetricUnit(resource.external_id);
                            const maximum = unit === 'ratio' ? 1 : 100;
                            return (
                              <label className="ob-integration-workflow-field">
                                <span>Outage threshold ({unit === 'ratio' ? '0–1 ratio' : '0–100 percent'})</span>
                                <input
                                  type="number"
                                  min="0"
                                  max={maximum}
                                  step={unit === 'ratio' ? '0.001' : '0.1'}
                                  value={prometheusOutageThresholdMappings[resource.id] ?? prometheusOutageThresholdFromResource(resource)}
                                  placeholder={unit === 'ratio' ? '0.99' : '99'}
                                  onChange={event => setPrometheusOutageThresholdMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                                />
                              </label>
                            );
                          })()}
                          {prometheusSupportsP95Objective(resource.external_id) && (
                            <label className="ob-integration-workflow-field">
                              <span>Current p95 objective (milliseconds)</span>
                              <input
                                type="number"
                                min="0.001"
                                max="3600000"
                                step="1"
                                value={prometheusP95ObjectiveMsMappings[resource.id] ?? prometheusP95ObjectiveMsFromResource(resource)}
                                placeholder="500"
                                onChange={event => setPrometheusP95ObjectiveMsMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                              />
                            </label>
                          )}
                          {supportsPrometheusUtilizationTarget && (
                            <label className="ob-integration-workflow-field">
                              <span>Service utilization target (%)</span>
                              <input
                                type="number"
                                min="0.001"
                                max="100"
                                step="0.1"
                                value={prometheusUtilizationTargetPercentMappings[resource.id] ?? prometheusUtilizationTargetPercentFromResource(resource)}
                                placeholder="85"
                                onChange={event => setPrometheusUtilizationTargetPercentMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                              />
                              <small>Optional. Requires the exact service label above. Only current samples no older than 15 minutes are used; utilization ratios are normalized to percent.</small>
                            </label>
                          )}
                          {supportsPrometheusQueryMapping && (
                            <>
                              <label className="ob-integration-workflow-field">
                                <span>{prometheusSupportsAgentHealth(resource.external_id) ? 'Agent Fleet job/query label key' : 'Query Performance label key'}</span>
                                <input
                                  type="text"
                                  maxLength={80}
                                  value={(prometheusQueryMappings[resource.id] ?? prometheusQueryMappingFromResource(resource)).labelKey}
                                  placeholder={prometheusSupportsAgentHealth(resource.external_id) ? 'job' : 'query_name'}
                                  onChange={event => setPrometheusQueryMappings(current => ({
                                    ...current,
                                    [resource.id]: {
                                      ...(current[resource.id] ?? prometheusQueryMappingFromResource(resource)),
                                      labelKey: event.target.value,
                                    },
                                  }))}
                                />
                              </label>
                              <label className="ob-integration-workflow-field">
                                <span>{prometheusSupportsAgentHealth(resource.external_id) ? 'Exact agent job/query value' : 'Exact query identity value'}</span>
                                <input
                                  type="text"
                                  maxLength={255}
                                  value={(prometheusQueryMappings[resource.id] ?? prometheusQueryMappingFromResource(resource)).identity}
                                  placeholder={prometheusSupportsAgentHealth(resource.external_id) ? 'engos-agents' : 'getCustomerById'}
                                  onChange={event => setPrometheusQueryMappings(current => ({
                                    ...current,
                                    [resource.id]: {
                                      ...(current[resource.id] ?? prometheusQueryMappingFromResource(resource)),
                                      identity: event.target.value,
                                    },
                                  }))}
                                />
                                <small>{prometheusSupportsAgentHealth(resource.external_id)
                                  ? 'Required for Agent Fleet. Select the agent scrape job and map the service label above to a unique target ID. Only the exact match flag and a mapping fingerprint are saved; raw Prometheus labels are discarded.'
                                  : 'Optional. Map both fields to enable Query Performance. Only the exact match flag and a mapping fingerprint are saved with samples; raw Prometheus labels are discarded.'}</small>
                              </label>
                            </>
                          )}
                          {supportsPrometheusThroughputMapping && (
                            <label className="ob-integration-workflow-field">
                              <span>Performance SLA throughput source unit</span>
                              <select
                                value={prometheusThroughputUnitMappings[resource.id] ?? prometheusThroughputUnitFromResource(resource)}
                                onChange={event => setPrometheusThroughputUnitMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                              >
                                <option value="">Not mapped</option>
                                {PROMETHEUS_THROUGHPUT_UNITS.map(([unit, label]) => (
                                  <option value={unit} key={unit}>{label}</option>
                                ))}
                              </select>
                            </label>
                          )}
                        </details>
                      )}
                      {supportsVelocityMapping && selectedIds.has(resource.id) && (
                        <label className="ob-integration-workflow-field ob-integration-velocity-field">
                          <span>Team Velocity estimate field</span>
                          <select
                            value={velocityEffortFields[resource.id] || ''}
                            onChange={event => setVelocityEffortFields(current => ({ ...current, [resource.id]: event.target.value }))}
                          >
                            <option value="">Not mapped — Team Velocity is N/A</option>
                            <option value="Microsoft.VSTS.Scheduling.StoryPoints">Story Points (Agile process)</option>
                            <option value="Microsoft.VSTS.Scheduling.Effort">Effort (Scrum process)</option>
                            <option value="Microsoft.VSTS.Scheduling.Size">Size (CMMI process)</option>
                          </select>
                          <small>Choose the field used by this team's process; EngOS will not convert between units.</small>
                        </label>
                      )}
                      {supportsVelocityMapping && selectedIds.has(resource.id) && (
                        <label className="ob-integration-workflow-field ob-integration-velocity-field">
                          <span>Engineer Allocation Remaining Work unit</span>
                          <select
                            value={allocationEffortUnits[resource.id] ?? allocationEffortUnitFromResource(resource)}
                            onChange={event => setAllocationEffortUnits(current => ({ ...current, [resource.id]: event.target.value }))}
                          >
                            <option value="">Not mapped - Engineer Allocation is N/A</option>
                            <option value="hours">Hours</option>
                            <option value="days">Days</option>
                          </select>
                          <small>Choose only if this team's Remaining Work and per-day capacity use the same unit. This is separate from Team Velocity estimates.</small>
                        </label>
                      )}
                      {supportsWorkflowMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>{supportsVelocityMapping ? 'Map team statuses to workflow categories' : 'Map provider statuses to workflow categories'} <span>(optional; enables mapped Sprint Progress details)</span></summary>
                          <p>Enter exact status names separated by commas. A status may belong to only one category. Map Ready for handoff only to exact provider statuses your team uses for that transition; this enables the Handoff Queue but does not prove testing or approval. For Azure DevOps Sprint Progress, map Complete and Not started to calculate those rows; map Requirements, Development, QA, or Release for in-progress work. Blocked can be mapped explicitly, or detected from an exact Blocked tag. Team Velocity separately requires a numeric estimate on every sprint member and a completed-state mapping.</p>
                          <div className="ob-integration-workflow-fields">
                            {WORKFLOW_PHASE_FIELDS.map(({ key, label, placeholder }) => (
                              <label className="ob-integration-workflow-field" key={key}>
                                <span>{label}</span>
                                <textarea
                                  rows={2}
                                  value={mappingText[key]}
                                  placeholder={placeholder}
                                  onChange={event => setWorkflowMappings(current => ({
                                    ...current,
                                    [resource.id]: { ...(current[resource.id] || emptyWorkflowPhaseText()), [key]: event.target.value },
                                  }))}
                                />
                              </label>
                            ))}
                          </div>
                        </details>
                      )}
                      {supportsActivityMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map work activity for Flow Efficiency <span>(explicit active vs waiting time)</span></summary>
                          <p>Classify exact provider statuses according to your team’s process. These are separate from SDLC phase mappings and are never inferred. Flow Efficiency stays N/A if a completed story has incomplete history or any cycle status is unclassified. Saving onboarding starts a fresh provider sync.</p>
                          <div className="ob-integration-workflow-fields">
                            <label className="ob-integration-workflow-field">
                              <span>Active work statuses</span>
                              <textarea
                                rows={2}
                                value={activityMappingText.active}
                                placeholder="In Progress, Code Review"
                                onChange={event => setStatusActivityMappings(current => ({
                                  ...current,
                                  [resource.id]: { ...(current[resource.id] ?? statusActivityTextFromResource(resource)), active: event.target.value },
                                }))}
                              />
                            </label>
                            <label className="ob-integration-workflow-field">
                              <span>Waiting statuses</span>
                              <textarea
                                rows={2}
                                value={activityMappingText.waiting}
                                placeholder="Open, Blocked, Waiting for Review"
                                onChange={event => setStatusActivityMappings(current => ({
                                  ...current,
                                  [resource.id]: { ...(current[resource.id] ?? statusActivityTextFromResource(resource)), waiting: event.target.value },
                                }))}
                              />
                            </label>
                          </div>
                        </details>
                      )}
                      {supportsDefectTypeMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map additional defect types <span>(optional; affects defect cards)</span></summary>
                          <p>Bug and Defect are always recognized. Add exact Jira/Azure DevOps issue type names to include in Open Defects and Defect Trend. A new complete sync is required before these types appear in the cards.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Additional provider issue types</span>
                            <textarea
                              rows={2}
                              value={defectTypeMappings[resource.id] ?? defectTypeMappingTextFromResource(resource)}
                              placeholder="Customer Incident, Production Defect"
                              onChange={event => setDefectTypeMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsGitlabDefectLabelMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map GitLab defect labels <span>(optional; affects defect cards)</span></summary>
                          <p>GitLab issues use a generic issue type. Enter exact project labels (case-insensitive) that identify defects for Open Defects and Defect Trend. Labels are never guessed; a complete sync is required before mapped issues appear in the cards.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Defect labels</span>
                            <textarea
                              rows={2}
                              value={defectLabelMappings[resource.id] ?? defectLabelMappingTextFromResource(resource)}
                              placeholder="bug, regression, security:bug"
                              onChange={event => setDefectLabelMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsIncidentTypeMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map incident types, affected service, and recovery states <span>(optional; enables incident reliability mapping)</span></summary>
                          <p>Enter exact issue types for incidents and their post-incident reviews. The affected-service field is read only for those incident types and must contain the same service identifier configured in Prometheus. Recovery time uses only complete, fresh provider status histories and the exact start/restored states configured below. It is a work-item workflow proxy, not proof of service recovery; a complete sync is required after mapping.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Incident issue types</span>
                            <textarea
                              rows={2}
                              value={incidentTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_incident_type_aliases')}
                              placeholder="Incident, Production Incident"
                              onChange={event => setIncidentTypeMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                          <label className="ob-integration-workflow-field">
                            <span>Affected-service field key (optional)</span>
                            <textarea
                              rows={1}
                              value={incidentServiceFieldMappings[resource.id] ?? incidentServiceFieldFromResource(resource)}
                              placeholder={connection.provider === 'azure_devops' ? 'Custom.ServiceName' : 'customfield_12345'}
                              onChange={event => setIncidentServiceFieldMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                          <label className="ob-integration-workflow-field">
                            <span>Post-incident review issue types</span>
                            <textarea
                              rows={2}
                              value={postIncidentReviewTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_post_incident_review_type_aliases')}
                              placeholder="Postmortem, Incident Review"
                              onChange={event => setPostIncidentReviewTypeMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                          <label className="ob-integration-workflow-field">
                            <span>Incident start statuses</span>
                            <textarea
                              rows={2}
                              value={incidentLifecycleMappings[resource.id]?.started ?? incidentLifecycleMappingTextFromResource(resource).started}
                              placeholder={connection.provider === 'azure_devops' ? 'Active, Investigating' : 'In Progress, Investigating'}
                              onChange={event => setIncidentLifecycleMappings(current => ({
                                ...current,
                                [resource.id]: {
                                  ...(current[resource.id] ?? incidentLifecycleMappingTextFromResource(resource)),
                                  started: event.target.value,
                                },
                              }))}
                            />
                          </label>
                          <label className="ob-integration-workflow-field">
                            <span>Incident restored statuses</span>
                            <textarea
                              rows={2}
                              value={incidentLifecycleMappings[resource.id]?.restored ?? incidentLifecycleMappingTextFromResource(resource).restored}
                              placeholder="Resolved, Closed"
                              onChange={event => setIncidentLifecycleMappings(current => ({
                                ...current,
                                [resource.id]: {
                                  ...(current[resource.id] ?? incidentLifecycleMappingTextFromResource(resource)),
                                  restored: event.target.value,
                                },
                              }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsTestCaseTypeMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map Jira Test Case issue types <span>(optional; enables Jira ownership in My Test Queue)</span></summary>
                          <p>Enter exact Jira issue type names that represent executable Test Cases. EngOS will use only these mapped types; a complete sync is required before Jira assignments appear in My Test Queue.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Jira Test Case issue types</span>
                            <textarea
                              rows={2}
                              value={testCaseTypeMappings[resource.id] ?? testCaseTypeMappingTextFromResource(resource)}
                              placeholder="Test, Test Case"
                              onChange={event => setTestCaseTypeMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsRegressionSuiteMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map Regression Suites <span>(required for suite-specific regression metrics)</span></summary>
                          <p>Enter exact numeric TestRail suite IDs, separated by commas or new lines. Only these suites count. Find each ID in its TestRail suite URL; run totals without a suite ID are not treated as regression evidence. Save and sync after changing this mapping.</p>
                          <label className="ob-integration-workflow-field">
                            <span>TestRail regression-suite IDs</span>
                            <textarea
                              rows={2}
                              value={regressionSuiteIdMappings[resource.id] ?? regressionSuiteIdsTextFromResource(resource)}
                              placeholder="101, 102"
                              onChange={event => setRegressionSuiteIdMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsRegressionPipelineMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map Regression Pipelines <span>(required for pipeline-backed regression metrics)</span></summary>
                          <p>Enter exact Azure Pipelines definition IDs, separated by commas or new lines. Only automated test runs linked to these definitions count; pipeline or test-run names are never used to guess regression coverage. Find the definition ID in its Azure DevOps pipeline URL. Save and sync after changing this mapping.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Azure regression pipeline definition IDs</span>
                            <textarea
                              rows={2}
                              value={regressionPipelineDefinitionIdMappings[resource.id] ?? regressionPipelineDefinitionIdsTextFromResource(resource)}
                              placeholder="42, 77"
                              onChange={event => setRegressionPipelineDefinitionIdMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsRegressionPipelineMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map Smoke Test Pipeline <span>(required for the Smoke Test Pipeline card)</span></summary>
                          <p>Enter the exact Azure Pipelines definition IDs that represent this project’s smoke-test pipeline. The card uses only the latest provider-reported run status from a complete current inventory; live test progress and warning counts stay N/A because this connector does not report them.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Azure smoke-test pipeline definition IDs</span>
                            <textarea
                              rows={2}
                              value={smokePipelineDefinitionIdMappings[resource.id] ?? smokePipelineDefinitionIdsTextFromResource(resource)}
                              placeholder="42"
                              onChange={event => setSmokePipelineDefinitionIdMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsStoryTypeMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map story issue types <span>(enables Story Pipeline and Stories in QA)</span></summary>
                          <p>Enter exact provider issue/work-item types that represent stories. EngOS does not infer stories from names; a type cannot also be a defect, Test Case, incident, or post-incident review. Map exact statuses to workflow phases above and sync again before these cards calculate.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Story issue/work-item types</span>
                            <textarea
                              rows={2}
                              value={storyTypeMappings[resource.id] ?? storyTypeMappingTextFromResource(resource)}
                              placeholder={connection.provider === 'azure_devops' ? 'User Story, Product Backlog Item' : 'Story, User Story'}
                              onChange={event => setStoryTypeMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsChangeRequestTypeMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map change-request work-item types <span>(enables Change Queue)</span></summary>
                          <p>Enter exact provider type names. EngOS counts only mapped change requests from a complete current inventory; map each observed request status to a workflow phase above, including Complete. This is not an approval or deployment queue, and type names are never guessed.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Change-request issue/work-item types</span>
                            <textarea
                              rows={2}
                              value={changeRequestTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_change_request_type_aliases')}
                              placeholder={connection.provider === 'azure_devops' ? 'Change Request, Change' : 'Change Request, RFC'}
                              onChange={event => setChangeRequestTypeMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsRiskTypeMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map delivery-risk work-item types <span>(enables Risk Register and Cross-Project Risk)</span></summary>
                          <p>Enter exact Jira issue types or Azure DevOps work-item types your team uses for delivery risks. EngOS counts only these explicitly mapped records from a complete current inventory and shows their provider state verbatim; it does not infer severity, impact, likelihood, ownership, mitigation effectiveness, or prediction.</p>
                          <label className="ob-integration-workflow-field">
                            <span>Risk issue/work-item types</span>
                            <textarea
                              rows={2}
                              value={riskTypeMappings[resource.id] ?? mappedIssueTypesFromResource(resource, '_engos_risk_type_aliases')}
                              placeholder={connection.provider === 'azure_devops' ? 'Risk, Delivery Risk' : 'Risk, Delivery Risk'}
                              onChange={event => setRiskTypeMappings(current => ({ ...current, [resource.id]: event.target.value }))}
                            />
                          </label>
                        </details>
                      )}
                      {supportsChangeRequestTypeMapping && selectedIds.has(resource.id) && (
                        <details className="ob-integration-workflow">
                          <summary>Map change approval outcome states <span>(enables Change Approval)</span></summary>
                          <p>Map exact provider statuses to pending, approved, or rejected for the change-request types above. EngOS uses current states for the decision rate and complete timestamped status history for decision time and rejections this week; missing or incomplete history stays N/A. These are workflow-state metrics, not reviewer-identity evidence.</p>
                          {(['pending', 'approved', 'rejected'] as const).map(category => (
                            <label className="ob-integration-workflow-field" key={category}>
                              <span>{category === 'pending' ? 'Pending review states' : category === 'approved' ? 'Approved states' : 'Rejected states'}</span>
                              <textarea
                                rows={2}
                                value={changeApprovalStateMappings[resource.id]?.[category] ?? changeApprovalStateTextFromResource(resource)[category]}
                                placeholder={category === 'pending' ? 'Pending, Awaiting CAB' : category === 'approved' ? 'Approved' : 'Rejected, Declined'}
                                onChange={event => setChangeApprovalStateMappings(current => ({
                                  ...current,
                                  [resource.id]: {
                                    ...(current[resource.id] ?? changeApprovalStateTextFromResource(resource)),
                                    [category]: event.target.value,
                                  },
                                }))}
                              />
                            </label>
                          ))}
                        </details>
                      )}
                    </div>
                  );
                })}
              </div>
            ) : <p className="ob-integration-message">The provider verified the account but returned no selectable resources. You can finish the connection and review its sync status later.</p>}
            <footer className="ob-integration-actions">
              <button type="button" className="ob-integration-secondary" onClick={onClose} disabled={saving}>Cancel</button>
              <button
                type="button"
                className="ob-integration-primary"
                onClick={finish}
                disabled={saving || posthogDiscoveryBusy || (connection.provider === 'posthog' && connection.resources.some(resource => selectedIds.has(resource.id) && resource.resource_type === 'posthog_project' && !['complete', 'incomplete'].includes(String(resource.metadata?.event_inventory_status))))}
              >
                {saving ? 'Saving…' : posthogDiscoveryBusy ? 'Loading events…' : `Save selection (${selectedIds.size})`}
              </button>
            </footer>
          </div>
        ) : provider && (!provider.connect_available || provider.auth_method === 'unavailable') ? (
          <div className="ob-integration-body">
            {providerId === null && <button type="button" className="ob-integration-back" onClick={() => changeProvider('')}><ChevronLeft size={15} /> All integrations</button>}
            <div className="ob-integration-unavailable" role="status">
              <strong>Sign-in unavailable</strong>
              <p>{provider.availability_reason || 'EngOS-managed sign-in is not available for this integration yet.'}</p>
              {provider.note && <p>{provider.note}</p>}
              <p>Customers never need to create an app or paste an API key or secret. Connect appears here when EngOS is ready to handle the provider sign-in securely.</p>
            </div>
            <footer className="ob-integration-actions">
              <button type="button" className="ob-integration-secondary" onClick={onClose}>Close</button>
            </footer>
          </div>
        ) : provider?.id === 'github' ? (
          <div className="ob-integration-body">
            {providerId === null && <button type="button" className="ob-integration-back" onClick={() => changeProvider('')}><ChevronLeft size={15} /> All integrations</button>}
            <div className="ob-integration-fields">
              <p className="ob-integration-message">GitHub opens in a new tab or window. Approve the EngOS App's requested read-only access there; this dialog checks for completion automatically. GitHub lets you choose which repositories the App can access, then you can select which ones EngOS should sync.</p>
              <p className="ob-integration-message">No personal access token is requested or stored. EngOS keeps the installation ID encrypted and creates short-lived tokens on the server, scoped to the repositories you select.</p>
              <label className="ob-integration-field">
                <span>GitHub account or organization (optional)</span>
                <input value={credentials.github_account || ''} maxLength={39} autoComplete="off" disabled={saving}
                  onChange={event => setCredentials(current => ({ ...current, github_account: event.target.value }))}
                  placeholder="Account or organization name" aria-describedby="github-existing-install-help" />
              </label>
              <p id="github-existing-install-help" className="ob-integration-message">Already installed the EngOS App? Enter the account or organization name to open GitHub approval again instead of its settings page. Leave blank to choose an account for a new installation. On GitHub, choose Only select repositories and review the selection before approving. This name is not a secret and is not saved.</p>
            </div>
            {githubInstallStatus && <p className="ob-integration-message" role="status" aria-live="polite">{githubInstallStatus}</p>}
            {provider.note && (provider.id === 'github' ? (
              <details className="ob-integration-note-disclosure">
                <summary>Permissions and data-use details</summary>
                <p className="ob-integration-message">{provider.note}</p>
              </details>
            ) : <p className="ob-integration-message">{provider.note}</p>)}
            <p className="ob-integration-readonly">Read-only data access. External writes and changes are not enabled by this connection.</p>
            <footer className="ob-integration-actions">
              <button type="button" className="ob-integration-secondary" onClick={() => void abandonGitHubInstall().then(onClose)
                .catch(reason => setError(reason instanceof Error ? reason.message : 'Could not cancel GitHub approval. Try again.'))}>Cancel</button>
              <button type="button" className="ob-integration-primary" onClick={() => void handleGitHubAppInstall()} disabled={saving}>
                {saving ? <><LoaderCircle size={15} className="ob-spin" /> Waiting for GitHub…</> : 'Open GitHub approval'}
              </button>
            </footer>
          </div>
        ) : provider?.auth_type === 'oauth_authorization_code' ? (
          <div className="ob-integration-body">
            {providerId === null && <button type="button" className="ob-integration-back" onClick={() => changeProvider('')}><ChevronLeft size={15} /> All integrations</button>}
            <div className="ob-integration-fields">
              <p className="ob-integration-message">EngOS opens {provider.label} in a new tab or window. Sign in there and approve the requested access; this dialog checks for completion automatically and returns you to resource selection.</p>
              {provider.fields.map(field => {
                const control = <label className="ob-integration-field" key={field.key}>
                  <span>{field.label}{field.required ? ' *' : ' (optional)'}</span>
                  {field.options?.length ? (
                    <select
                      required={field.required}
                      value={credentials[field.key] || ''}
                      onChange={event => setCredentials(current => ({ ...current, [field.key]: event.target.value }))}
                    >
                      <option value="">Choose a configured region</option>
                      {field.options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                    </select>
                  ) : (
                    <input
                      type={field.key.includes('url') ? 'url' : 'text'}
                      required={field.required}
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={field.placeholder}
                      value={credentials[field.key] || ''}
                      onChange={event => setCredentials(current => ({ ...current, [field.key]: event.target.value }))}
                    />
                  )}
                </label>;
                return provider.id === 'azure_devops' && field.key === 'tenant_id' ? (
                  <details key={field.key}>
                    <summary>Advanced directory override</summary>
                    <p>EngOS detects the directory from your organization URL. Leave this blank for automatic sign-in routing.</p>
                    {control}
                  </details>
                ) : control;
              })}
            </div>
            {oauthStatus && <p className="ob-integration-message" role="status" aria-live="polite">{oauthStatus}</p>}
            {saving && oauthAuthorizationUrl && <button type="button" className="ob-integration-secondary" onClick={openProviderOAuthTab}>If the sign-in tab did not open, open it now</button>}
            {provider.note && <p className="ob-integration-message">{provider.note}</p>}
            {provider.id === 'slack' && <p className="ob-integration-message">Disconnect clears EngOS's saved Slack connection and imported data. Slack may keep its own app approval and browser sign-in session; if you need another account or workspace, switch accounts in Slack before continuing.</p>}
            <p className="ob-integration-readonly">Read-only access. Provider tokens are exchanged and stored encrypted by the EngOS server; they are never sent to this browser.</p>
            <footer className="ob-integration-actions">
              <button
                type="button"
                className="ob-integration-secondary"
                onClick={() => oauthPopupRef.current && !oauthHandledRef.current ? void cancelProviderOAuth(false) : onClose()}
                disabled={saving && (!oauthPopupRef.current || oauthHandledRef.current)}
              >{saving && oauthPopupRef.current && !oauthHandledRef.current ? 'Cancel sign-in' : 'Cancel'}</button>
              <button type="button" className="ob-integration-primary" onClick={() => void handleProviderOAuth()} disabled={saving || !provider.connect_available}>
                {saving ? <><LoaderCircle size={15} className="ob-spin" /> Waiting for approval…</> : `Continue to ${provider.label}`}
              </button>
            </footer>
          </div>
        ) : (
          <form className="ob-integration-body" onSubmit={handleConnect}>
            {providerId === null && <button type="button" className="ob-integration-back" onClick={() => changeProvider('')}><ChevronLeft size={15} /> All integrations</button>}
            <div className="ob-integration-fields">
              {provider.fields.map(field => (
                <label className="ob-integration-field" key={field.key}>
                  <span>{field.label}{field.required ? ' *' : ' (optional)'}</span>
                  {field.key.endsWith('_json') ? (
                    <textarea
                      rows={5}
                      required={field.required}
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={field.placeholder}
                      value={credentials[field.key] || ''}
                      onChange={event => setCredentials(current => ({ ...current, [field.key]: event.target.value }))}
                    />
                  ) : (
                    <input
                      type={field.secret ? 'password' : field.key.includes('email') ? 'email' : field.key.includes('url') ? 'url' : 'text'}
                      required={field.required}
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={field.placeholder}
                      value={credentials[field.key] || ''}
                      onChange={event => setCredentials(current => ({ ...current, [field.key]: event.target.value }))}
                    />
                  )}
                </label>
              ))}
            </div>
            {provider.note && <p className="ob-integration-message">{provider.note}</p>}
            <p className="ob-integration-readonly">Read-only data access. External writes and changes are not enabled by this connection.</p>
            <footer className="ob-integration-actions">
              <button type="button" className="ob-integration-secondary" onClick={onClose} disabled={saving}>Cancel</button>
              <button type="submit" className="ob-integration-primary" disabled={saving}>{saving ? <><LoaderCircle size={15} className="ob-spin" /> Verifying…</> : 'Verify & discover resources'}</button>
            </footer>
          </form>
        )}

        {error && <div className="ob-integration-error" role="alert">{error}</div>}
      </section>
    </div>
  );
};
