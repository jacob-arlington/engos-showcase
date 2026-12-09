import { apiRequest } from './client';

export interface ReleaseApproval {
  id: string;
  release_reference: string;
  gate_name: string;
  approver: string;
  approver_role: string | null;
  approver_active: boolean;
  requested_by: string;
  request_note: string;
  due_at: string | null;
  status: 'pending' | 'approved' | 'rejected' | 'canceled';
  decision_comment: string;
  decided_at: string | null;
  created_at: string | null;
  can_decide: boolean;
  self_approval_single_owner?: boolean;
  approval_basis_label?: string | null;
}

export interface ReleaseDecision {
  id: string;
  release_reference: string;
  decision: 'go' | 'no_go' | 'hold';
  rationale: string;
  recorded_by: string;
  decided_at: string | null;
  single_owner_self_approval?: boolean;
  approval_basis_label?: string | null;
}

export interface ReleaseApproverOption {
  id: string;
  display_name: string;
  role: string;
  self_approval_single_owner?: boolean;
  label?: string;
}

export interface ReleaseGatePolicy {
  name: string;
  family: 'quality' | 'team' | 'promotion' | 'security';
  source: string;
  operator: 'at_least' | 'at_most';
  threshold: number;
}

export interface ReleaseGateEvaluationGate {
  name: string;
  family: 'quality' | 'team' | 'promotion' | 'security';
  source: string;
  source_label: string;
  unit: 'percent' | 'count';
  operator: 'at_least' | 'at_most';
  threshold: number;
  value: number | null;
  status: 'passed' | 'failed' | 'needs_data';
  effective_status?: 'passed' | 'failed' | 'needs_data' | 'waived';
  override_id?: string | null;
  override_expires_at?: string | null;
}

export interface ReleaseDeploymentAttempt {
  provider: 'github' | 'gitlab';
  resource_name: string;
  environment_name: string | null;
  ref: string | null;
  revision: string | null;
  status: string;
  deployed_at: string;
}

export interface ReleaseDeploymentOutcome {
  release_reference: string;
  target_environment: string | null;
  status: 'passed' | 'failed' | 'in_progress' | 'not_observed' | 'needs_data';
  attempt_count: number;
  selected_resource_count: number;
  attempts: ReleaseDeploymentAttempt[];
  reason: string | null;
}

export interface ReleaseGateEvaluation {
  id: string;
  release_reference: string;
  target_environment: string | null;
  deployment_outcome: ReleaseDeploymentOutcome | null;
  status: 'passed' | 'failed' | 'needs_data';
  effective_status?: 'passed' | 'failed' | 'needs_data' | 'waived';
  waived_gate_count?: number;
  evaluated_at: string | null;
  gates: ReleaseGateEvaluationGate[];
}

export interface ReleaseDeploymentOptions {
  status: 'current' | 'unavailable' | 'not_configured';
  reason: string | null;
  release_references: string[];
  target_environments: string[];
  rollback_operations: Array<{
    provider: 'github' | 'gitlab';
    operation_kind: 'task' | 'job';
    operation_name: string;
  }>;
}

export interface ReleaseGovernanceSnapshot {
  project_id: string;
  can_manage: boolean;
  current_user_id: string;
  preferred_approver_role: string | null;
  gate_policies: ReleaseGatePolicy[];
  gate_evaluations: ReleaseGateEvaluation[];
  deployment_options: ReleaseDeploymentOptions;
  approvers: ReleaseApproverOption[];
  approvals: ReleaseApproval[];
  decisions: ReleaseDecision[];
}

export interface RollbackExercise {
  id: string;
  outcome: 'passed' | 'failed' | 'blocked';
  summary: string;
  tested_by: string | null;
  tested_at: string | null;
  verification_status: 'pending' | 'verified' | 'rejected';
  verified_by: string | null;
  verified_at: string | null;
  verification_note: string;
  plan_current: boolean;
  can_verify: boolean;
}

export interface RollbackPlan {
  id: string;
  release_reference: string;
  target_environment: string;
  rollback_reference: string | null;
  automation_provider: 'github' | 'gitlab' | null;
  automation_operation: string | null;
  trigger_criteria: string;
  procedure_steps: string[];
  success_criteria: string;
  status: 'active' | 'retired';
  created_by: string | null;
  updated_by: string | null;
  created_at: string | null;
  updated_at: string | null;
  exercises: RollbackExercise[];
}

export interface RollbackPlanSnapshot {
  project_id: string;
  can_manage: boolean;
  can_test: boolean;
  can_verify: boolean;
  history_truncated: boolean;
  deployment_options: ReleaseDeploymentOptions;
  plans: RollbackPlan[];
}

export interface RollbackPlanInput {
  release_reference: string;
  target_environment: string;
  rollback_reference: string | null;
  automation_provider: 'github' | 'gitlab' | null;
  automation_operation: string | null;
  trigger_criteria: string;
  procedure_steps: string[];
  success_criteria: string;
  status: 'active' | 'retired';
}

export function getRollbackPlans(projectId: string, signal?: AbortSignal): Promise<RollbackPlanSnapshot> {
  return apiRequest<RollbackPlanSnapshot>(`/projects/${encodeURIComponent(projectId)}/rollback-plans`, { signal });
}

export function createRollbackPlan(projectId: string, input: RollbackPlanInput): Promise<RollbackPlan> {
  return apiRequest<RollbackPlan>(`/projects/${encodeURIComponent(projectId)}/rollback-plans`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export function updateRollbackPlan(projectId: string, planId: string, input: RollbackPlanInput): Promise<RollbackPlan> {
  return apiRequest<RollbackPlan>(`/projects/${encodeURIComponent(projectId)}/rollback-plans/${encodeURIComponent(planId)}`, {
    method: 'PUT',
    body: JSON.stringify(input),
  });
}

export function recordRollbackExercise(
  projectId: string,
  planId: string,
  input: { outcome: 'passed' | 'failed' | 'blocked'; summary: string },
): Promise<RollbackExercise> {
  return apiRequest<RollbackExercise>(`/projects/${encodeURIComponent(projectId)}/rollback-plans/${encodeURIComponent(planId)}/exercises`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export function verifyRollbackExercise(
  projectId: string,
  planId: string,
  exerciseId: string,
  input: { decision: 'verified' | 'rejected'; note: string },
): Promise<{ id: string; verification_status: 'verified' | 'rejected' }> {
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/rollback-plans/${encodeURIComponent(planId)}/exercises/${encodeURIComponent(exerciseId)}/verification`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export async function getProjectReleaseGatePolicies(projectId: string): Promise<{
  can_manage: boolean;
  policies: ReleaseGatePolicy[];
}> {
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/release-gate-policies`);
}

export async function saveProjectReleaseGatePolicies(
  projectId: string,
  policies: ReleaseGatePolicy[],
): Promise<{ policies: ReleaseGatePolicy[] }> {
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/release-gate-policies`, {
    method: 'PUT',
    body: JSON.stringify({ policies }),
  });
}

export async function evaluateProjectReleaseGates(
  projectId: string,
  releaseReference: string,
  targetEnvironment?: string,
): Promise<ReleaseGateEvaluation> {
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/release-gate-evaluations`, {
    method: 'POST',
    body: JSON.stringify({ release_reference: releaseReference, target_environment: targetEnvironment || null }),
  });
}

export function getReleaseGovernance(projectId: string, signal?: AbortSignal): Promise<ReleaseGovernanceSnapshot> {
  return apiRequest<ReleaseGovernanceSnapshot>(`/projects/${encodeURIComponent(projectId)}/release-governance`, { signal });
}

export function createReleaseApproval(
  projectId: string,
  input: {
    release_reference: string;
    gate_name: string;
    approver_user_id: string;
    due_at: string;
    request_note: string;
  },
): Promise<ReleaseApproval> {
  return apiRequest<ReleaseApproval>(`/projects/${encodeURIComponent(projectId)}/release-approvals`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export function decideReleaseApproval(
  approvalId: string,
  input: { decision: 'approved' | 'rejected'; comment: string },
): Promise<ReleaseApproval> {
  return apiRequest<ReleaseApproval>(`/release-approvals/${encodeURIComponent(approvalId)}/decision`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export function recordReleaseDecision(
  projectId: string,
  input: { release_reference: string; decision: 'go' | 'no_go' | 'hold'; rationale: string },
): Promise<ReleaseDecision> {
  return apiRequest<ReleaseDecision>(`/projects/${encodeURIComponent(projectId)}/release-decisions`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
