import { apiRequest } from './client';

export interface IntegrationField {
  key: string;
  label: string;
  secret: boolean;
  required: boolean;
  placeholder: string;
  options?: Array<{ value: string; label: string }>;
}

export interface IntegrationProvider {
  id: string;
  label: string;
  category: string;
  auth_type: string;
  auth_method: 'oauth' | 'github_app' | 'private_url' | 'unavailable';
  oauth_configured?: boolean;
  connect_available: boolean;
  availability_status: 'available' | 'unavailable';
  availability_reason: string | null;
  status: 'ready_to_connect' | 'connected' | 'reconnect_required' | 'unavailable';
  connection_count?: number;
  oauth_redirect_uri?: string | null;
  access_mode: string;
  note: string;
  fields: IntegrationField[];
}

import type { GitHubProjectSprintMapping } from './githubProjectSprintMapping';

export interface IntegrationResource {
  id: string;
  resource_type: string;
  external_id: string;
  name: string;
  url: string | null;
  selected: boolean;
  metadata: Record<string, unknown>;
}

export interface WorkflowPhaseMapping {
  requirements: string[];
  development: string[];
  qa: string[];
  release: string[];
  handoff_ready: string[];
  done: string[];
  not_started: string[];
  blocked: string[];
}

export interface StatusActivityMapping {
  active: string[];
  waiting: string[];
}

export type DefectTypeMapping = string[];

export interface IncidentLifecycleMapping {
  started: string[];
  restored: string[];
}

export interface ChangeApprovalStateMapping {
  pending: string[];
  approved: string[];
  rejected: string[];
}

export interface CelonisProcessMapping {
  case_field_id: string;
  activity_field_id: string;
  timestamp_field_id: string;
  start_activities: string[];
  completion_activities: string[];
  active_activities: string[];
  waiting_activities: string[];
  manual_candidate_activities: string[];
}

export interface PostHogAnalyticsMapping {
  active_event: string;
  eligible_event: string;
  adoption_event: string;
  engagement_event: string;
  content_interaction_event: string;
  dashboard_view_event: string;
  content_view_event: string;
  content_share_event: string;
  content_id_property: string;
  content_privacy_acknowledged: boolean;
}
export interface SurveyMonkeyFeedbackMapping {
  page_id: string;
  question_id: string;
  privacy_acknowledged: boolean;
}

export interface TeamsCollaborationMapping {
  privacy_acknowledged: boolean;
}

export interface IntegrationConnection {
  id: string;
  provider: string;
  account_id: string;
  account_name: string;
  auth_type: string;
  access_mode: 'read_only';
  settings: Record<string, unknown>;
  status: 'connected' | 'error' | 'disconnected';
  last_verified_at: string | null;
  last_sync_at: string | null;
  last_error_code: string | null;
  latest_sync: {
    id: string;
    status: string;
    records_seen: number;
    records_saved: number;
    error_code: string | null;
    started_at: string | null;
    completed_at: string | null;
  } | null;
  resources: IntegrationResource[];
}

export interface IntegrationDisconnectResult {
  status: 'disconnected';
  provider_revocation: 'revoked' | 'already_inactive' | 'retained' | 'not_confirmed' | 'not_available';
}

export interface ProviderAssigneeIdentity {
  source_record_id: string;
  identity_index: number;
  display_name: string;
  record_count: number;
  record_types: string[];
  mapping_id: string | null;
  mapped_user_id: string | null;
  mapped_user_name: string | null;
  automatic_email_match: boolean;
}

export interface ProviderAssigneeMember {
  id: string;
  display_name: string;
  role: string;
}

export interface ProviderAssigneeIdentities {
  status: 'ready' | 'unavailable';
  reason: string | null;
  test_case_status: 'ready' | 'unavailable';
  test_case_reason: string | null;
  identities: ProviderAssigneeIdentity[];
  unmappable_assignment_count: number;
  members: ProviderAssigneeMember[];
}

export interface OnboardingProject {
  created: boolean;
  workspace: { id: string; name: string };
  project: {
    id: string;
    name: string;
    slug: string;
    description: string | null;
    configuration: Record<string, unknown>;
  };
}

export interface OnboardingWorkspaceOption {
  id: string;
  name: string;
  can_manage_projects?: boolean;
  projects: Array<{ id: string; name: string; slug: string }>;
}

export type EvidenceFormat = 'junit' | 'cucumber_messages' | 'cobertura' | 'lcov' | 'sarif' | 'cyclonedx' | 'spdx';

export type EvidenceRelationType = 'supports' | 'tests' | 'implements' | 'references';
export type EvidenceReviewDecision = 'approved' | 'rejected' | 'needs_changes';

export interface ProjectEvidenceLink {
  id: string;
  requirement_id: string;
  requirement_title: string;
  acceptance_criterion_id: string | null;
  acceptance_criterion_text: string | null;
  relation_type: EvidenceRelationType;
  created_at: string | null;
  review: {
    decision: EvidenceReviewDecision;
    is_current: boolean;
    stale: boolean;
    reviewed_at: string | null;
  } | null;
  source_current?: boolean;
  duplicate?: boolean;
}

export interface ProjectEvidenceArtifact {
  id: string;
  format: EvidenceFormat;
  kind: string;
  filename: string;
  sha256: string;
  byte_size: number;
  summary: Record<string, unknown>;
  created_at: string;
  duplicate: boolean;
  links?: ProjectEvidenceLink[];
}

export interface ProjectProviderEvidenceRecord {
  id: string;
  provider: 'azure_pipelines' | 'testrail' | 'github' | 'gitlab' | 'github_actions';
  evidence_kind: 'test_run' | 'code_scanning_finding' | 'dependabot_finding' | 'deployment_attempt' | 'pipeline_run' | 'build_artifact' | 'provider_finding';
  resource_name: string;
  title: string;
  source_updated_at: string | null;
  status: 'current' | 'stale';
  reason: string | null;
  links: ProjectEvidenceLink[];
}

export interface ProjectProviderEvidenceInventory {
  provider: string;
  evidence_kind: string;
  resource_id: string | null;
  resource_name: string;
  status: 'current' | 'unavailable';
  record_count: number;
  synced_at: string | null;
  reason: string | null;
}

export interface ProjectEvidenceSnapshot {
  project_id: string;
  workspace_id: string;
  artifacts_truncated: boolean;
  artifact_next_cursor: string | null;
  retry_after_seconds: number | null;
  artifacts: ProjectEvidenceArtifact[];
  provider_evidence: ProjectProviderEvidenceRecord[];
  provider_inventories: ProjectProviderEvidenceInventory[];
}

export interface ProjectRequirementOption {
  id: string;
  title: string;
  external_key: string | null;
  status: string;
  acceptance_criteria: Array<{ id: string; text: string; status: string }>;
}

export interface ProjectRequirementOptions {
  requirements: ProjectRequirementOption[];
  truncated: boolean;
  acceptance_criteria_truncated: boolean;
}

export type ProjectKPISource =
  | 'requirements_readiness'
  | 'quality_trend'
  | 'test_coverage'
  | 'ac_coverage'
  | 'open_defects'
  | 'open_conflicts'
  | 'security_findings';

export type ProjectKPIOperator = 'at_least' | 'at_most';

export interface ProjectKPIDefinition {
  name: string;
  source: ProjectKPISource;
  operator: ProjectKPIOperator;
  target: number;
}

export interface ProjectKPISourceOption {
  id: ProjectKPISource;
  card_title: string;
  label: string;
  unit: 'percent' | 'count';
}

export async function getProjectKpis(projectId: string): Promise<{
  definitions: ProjectKPIDefinition[];
  sources: ProjectKPISourceOption[];
}> {
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/kpis`);
}

export async function saveProjectKpis(
  projectId: string,
  definitions: ProjectKPIDefinition[],
): Promise<{ definitions: ProjectKPIDefinition[] }> {
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/kpis`, {
    method: 'PUT',
    body: JSON.stringify({ definitions }),
  });
}

export async function saveOnboardingProject(input: {
  workspace_id?: string;
  project_id?: string;
  workspace_name: string;
  project_name: string;
  description: string;
  configuration: Record<string, unknown>;
}): Promise<OnboardingProject> {
  return apiRequest('/onboarding/project', { method: 'POST', body: JSON.stringify(input) });
}

export async function getOnboardingWorkspaces(signal?: AbortSignal): Promise<{ workspaces: OnboardingWorkspaceOption[] }> {
  const result=await apiRequest<{workspaces:OnboardingWorkspaceOption[]}>('/onboarding/workspaces', { signal });
  if(!Array.isArray(result.workspaces)||!result.workspaces.every(workspace=>workspace&&typeof workspace.id==='string'&&workspace.id
    &&typeof workspace.name==='string'&&Array.isArray(workspace.projects)
    &&(workspace.can_manage_projects===undefined||typeof workspace.can_manage_projects==='boolean')
    &&workspace.projects.every(project=>project&&typeof project.id==='string'&&project.id&&typeof project.name==='string'&&typeof project.slug==='string'))){
    throw new Error('The API returned an invalid workspace catalog. Refresh before selecting or creating a project.');
  }
  return result;
}

export async function getProjectEvidence(projectId: string): Promise<ProjectEvidenceSnapshot> {
  return apiRequest<ProjectEvidenceSnapshot>(
    `/projects/${encodeURIComponent(projectId)}/evidence`,
  );
}

export async function uploadProjectEvidence(
  projectId: string,
  format: EvidenceFormat,
  file: File,
): Promise<ProjectEvidenceArtifact> {
  const body = new FormData();
  body.append('artifact_format', format);
  body.append('file', file, file.name);
  return apiRequest<ProjectEvidenceArtifact>(
    `/projects/${encodeURIComponent(projectId)}/evidence`,
    { method: 'POST', body },
  );
}

export async function getProjectRequirementOptions(
  projectId: string,
  search = '',
): Promise<ProjectRequirementOptions> {
  const query = new URLSearchParams();
  if (search.trim()) query.set('search', search.trim());
  const encodedQuery = query.toString();
  const suffix = encodedQuery ? `?${encodedQuery}` : '';
  return apiRequest<ProjectRequirementOptions>(
    `/projects/${encodeURIComponent(projectId)}/requirements${suffix}`,
  );
}

export async function createProjectEvidenceLink(
  projectId: string,
  artifactId: string,
  input: { requirement_id: string; acceptance_criterion_id?: string; relation_type: EvidenceRelationType },
): Promise<ProjectEvidenceLink> {
  return apiRequest<ProjectEvidenceLink>(
    `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(artifactId)}/links`,
    { method: 'POST', body: JSON.stringify(input) },
  );
}

export async function deleteProjectEvidenceLink(
  projectId: string,
  artifactId: string,
  linkId: string,
): Promise<{ deleted: boolean }> {
  return apiRequest<{ deleted: boolean }>(
    `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(artifactId)}/links/${encodeURIComponent(linkId)}`,
    { method: 'DELETE' },
  );
}

export async function reviewProjectEvidenceLink(
  projectId: string,
  artifactId: string,
  linkId: string,
  decision: EvidenceReviewDecision,
): Promise<ProjectEvidenceLink> {
  return apiRequest<ProjectEvidenceLink>(
    `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(artifactId)}/links/${encodeURIComponent(linkId)}/reviews`,
    { method: 'POST', body: JSON.stringify({ decision }) },
  );
}

export async function createProjectProviderEvidenceLink(
  projectId: string,
  sourceRecordId: string,
  input: { requirement_id: string; acceptance_criterion_id?: string; relation_type: EvidenceRelationType },
): Promise<ProjectEvidenceLink> {
  return apiRequest<ProjectEvidenceLink>(
    `/projects/${encodeURIComponent(projectId)}/provider-evidence/${encodeURIComponent(sourceRecordId)}/links`,
    { method: 'POST', body: JSON.stringify(input) },
  );
}

export async function deleteProjectProviderEvidenceLink(
  projectId: string,
  sourceRecordId: string,
  linkId: string,
): Promise<{ deleted: boolean }> {
  return apiRequest<{ deleted: boolean }>(
    `/projects/${encodeURIComponent(projectId)}/provider-evidence/${encodeURIComponent(sourceRecordId)}/links/${encodeURIComponent(linkId)}`,
    { method: 'DELETE' },
  );
}

export async function reviewProjectProviderEvidenceLink(
  projectId: string,
  sourceRecordId: string,
  linkId: string,
  decision: EvidenceReviewDecision,
): Promise<ProjectEvidenceLink> {
  return apiRequest<ProjectEvidenceLink>(
    `/projects/${encodeURIComponent(projectId)}/provider-evidence/${encodeURIComponent(sourceRecordId)}/links/${encodeURIComponent(linkId)}/reviews`,
    { method: 'POST', body: JSON.stringify({ decision }) },
  );
}

export async function getIntegrationCatalog(projectId?: string): Promise<IntegrationProvider[]> {
  const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
  const result = await apiRequest<{ providers: IntegrationProvider[] }>(`/integration-catalog${query}`, { cache: 'no-store' });
  return result.providers;
}

export async function getProjectIntegrations(projectId: string): Promise<IntegrationConnection[]> {
  const result = await apiRequest<{ connections: IntegrationConnection[] }>(
    `/projects/${encodeURIComponent(projectId)}/integrations`,
    { cache: 'no-store' },
  );
  return result.connections;
}

export async function connectProjectIntegration(
  projectId: string,
  provider: string,
  credentials: Record<string, string>,
): Promise<IntegrationConnection> {
  const result = await apiRequest<{ connection: IntegrationConnection }>(
    `/projects/${encodeURIComponent(projectId)}/integrations`,
    { method: 'POST', body: JSON.stringify({ provider, credentials }) },
  );
  return result.connection;
}

export async function startGitHubAppInstall(
  projectId: string,
  returnHash: string,
  accountLogin?: string,
): Promise<{ authorization_url: string }> {
  return apiRequest<{ authorization_url: string }>(
    "/projects/" + encodeURIComponent(projectId) + "/integrations/github-app/install",
    { method: "POST", body: JSON.stringify({ return_hash: returnHash, account_login: accountLogin }) },
  );
}

export async function cancelGitHubAppInstall(projectId: string, state: string): Promise<{ status: string }> {
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/integrations/github-app/cancel`, {
    method: 'POST', body: JSON.stringify({ state }),
  });
}

export async function startIntegrationOAuth(
  projectId: string,
  provider: string,
  context: Record<string, string>,
  returnHash: string,
): Promise<{ authorization_url: string }> {
  return apiRequest<{ authorization_url: string }>(
    `/projects/${encodeURIComponent(projectId)}/integrations/${encodeURIComponent(provider)}/oauth/start`,
    { method: 'POST', body: JSON.stringify({ context, return_hash: returnHash }) },
  );
}

export async function cancelIntegrationOAuth(projectId: string, state: string): Promise<void> {
  await apiRequest(
    `/projects/${encodeURIComponent(projectId)}/integrations/oauth/cancel`,
    { method: 'POST', body: JSON.stringify({ state }) },
  );
}

export async function discoverIntegrationResource(
  connectionId: string,
  resourceId: string,
): Promise<IntegrationConnection> {
  const result = await apiRequest<{ connection: IntegrationConnection }>(
    `/integrations/${encodeURIComponent(connectionId)}/resources/${encodeURIComponent(resourceId)}/discover`,
    { method: 'POST' },
  );
  return result.connection;
}

export async function selectIntegrationResources(
  connectionId: string,
  resourceIds: string[],
  workflowPhaseMappings?: Record<string, WorkflowPhaseMapping>,
  effortFieldMappings?: Record<string, string>,
  defectTypeMappings?: Record<string, DefectTypeMapping>,
  testCaseTypeMappings?: Record<string, DefectTypeMapping>,
  incidentTypeMappings?: Record<string, DefectTypeMapping>,
  postIncidentReviewTypeMappings?: Record<string, DefectTypeMapping>,
  defectLabelMappings?: Record<string, DefectTypeMapping>,
  storyTypeMappings?: Record<string, DefectTypeMapping>,
  changeRequestTypeMappings?: Record<string, DefectTypeMapping>,
  incidentLifecycleMappings?: Record<string, IncidentLifecycleMapping>,
  prometheusServiceLabelMappings?: Record<string, string>,
  incidentServiceFieldMappings?: Record<string, string>,
  prometheusOutageThresholdMappings?: Record<string, number | null>,
  prometheusP95ObjectiveMsMappings?: Record<string, number | null>,
  prometheusThroughputUnitMappings?: Record<string, string | null>,
  changeApprovalStateMappings?: Record<string, ChangeApprovalStateMapping>,
  regressionSuiteIdMappings?: Record<string, string[]>,
  regressionPipelineDefinitionIdMappings?: Record<string, string[]>,
  smokePipelineDefinitionIdMappings?: Record<string, string[]>,
  statusActivityMappings?: Record<string, StatusActivityMapping>,
  riskTypeMappings?: Record<string, DefectTypeMapping>,
  prometheusQueryMappings?: Record<string, { label_key: string; identity: string }>,
  prometheusUtilizationTargetPercentMappings?: Record<string, number | null>,
  celonisProcessMappings?: Record<string, CelonisProcessMapping>,
  posthogAnalyticsMappings?: Record<string, PostHogAnalyticsMapping>,
  allocationEffortUnitMappings?: Record<string, string>,
  githubHotfixTaskMappings?: Record<string, string[]>,
  surveyMonkeyFeedbackMappings?: Record<string, SurveyMonkeyFeedbackMapping>,
  teamsCollaborationMappings?: Record<string, TeamsCollaborationMapping>,
  githubProjectSprintMappings?: Record<string, GitHubProjectSprintMapping>,
): Promise<IntegrationConnection> {
  const result = await apiRequest<{ connection: IntegrationConnection }>(
    `/integrations/${encodeURIComponent(connectionId)}/resources`,
    { method: 'PATCH', body: JSON.stringify({
      resource_ids: resourceIds,
      workflow_phase_mappings: workflowPhaseMappings,
      effort_field_mappings: effortFieldMappings,
      defect_type_mappings: defectTypeMappings,
      test_case_type_mappings: testCaseTypeMappings,
      incident_type_mappings: incidentTypeMappings,
      post_incident_review_type_mappings: postIncidentReviewTypeMappings,
      defect_label_mappings: defectLabelMappings,
      story_type_mappings: storyTypeMappings,
      change_request_type_mappings: changeRequestTypeMappings,
      incident_lifecycle_mappings: incidentLifecycleMappings,
      prometheus_service_label_mappings: prometheusServiceLabelMappings,
      incident_service_field_mappings: incidentServiceFieldMappings,
      prometheus_outage_threshold_mappings: prometheusOutageThresholdMappings,
      prometheus_p95_objective_ms_mappings: prometheusP95ObjectiveMsMappings,
      prometheus_throughput_unit_mappings: prometheusThroughputUnitMappings,
      change_approval_state_mappings: changeApprovalStateMappings,
      regression_suite_id_mappings: regressionSuiteIdMappings,
      regression_pipeline_definition_id_mappings: regressionPipelineDefinitionIdMappings,
      smoke_pipeline_definition_id_mappings: smokePipelineDefinitionIdMappings,
      status_activity_mappings: statusActivityMappings,
      risk_type_mappings: riskTypeMappings,
      prometheus_query_mappings: prometheusQueryMappings,
      prometheus_utilization_target_percent_mappings: prometheusUtilizationTargetPercentMappings,
      celonis_process_mappings: celonisProcessMappings,
      posthog_analytics_mappings: posthogAnalyticsMappings,
      allocation_effort_unit_mappings: allocationEffortUnitMappings,
      github_hotfix_task_mappings: githubHotfixTaskMappings,
      surveymonkey_feedback_mappings: surveyMonkeyFeedbackMappings,
      teams_collaboration_mappings: teamsCollaborationMappings,
      github_project_sprint_mappings: githubProjectSprintMappings,
    }) },
  );
  return result.connection;
}

export async function syncIntegrationConnection(connectionId: string): Promise<{ id: string; status: string }> {
  const result = await apiRequest<{ run: { id: string; status: string } }>(
    `/integrations/${encodeURIComponent(connectionId)}/sync`,
    { method: 'POST' },
  );
  return result.run;
}

export async function verifyProjectIntegration(connectionId: string): Promise<IntegrationConnection> {
  const result = await apiRequest<{ connection: IntegrationConnection }>(
    `/integrations/${encodeURIComponent(connectionId)}/verify`,
    { method: 'POST' },
  );
  return result.connection;
}

export async function disconnectProjectIntegration(connectionId: string): Promise<IntegrationDisconnectResult> {
  return apiRequest<IntegrationDisconnectResult>(
    `/integrations/${encodeURIComponent(connectionId)}`,
    { method: 'DELETE' },
  );
}

export async function getProviderAssigneeIdentities(connectionId: string): Promise<ProviderAssigneeIdentities> {
  return apiRequest<ProviderAssigneeIdentities>(
    `/integrations/${encodeURIComponent(connectionId)}/assignee-identities`,
  );
}

export async function mapProviderAssigneeIdentity(
  connectionId: string,
  sourceRecordId: string,
  userId: string,
  identityIndex = 0,
): Promise<void> {
  await apiRequest(`/integrations/${encodeURIComponent(connectionId)}/assignee-identities`, {
    method: 'PUT',
    body: JSON.stringify({ source_record_id: sourceRecordId, identity_index: identityIndex, user_id: userId }),
  });
}

export async function unmapProviderAssigneeIdentity(connectionId: string, mappingId: string): Promise<void> {
  await apiRequest(
    `/integrations/${encodeURIComponent(connectionId)}/assignee-identities/${encodeURIComponent(mappingId)}`,
    { method: 'DELETE' },
  );
}
