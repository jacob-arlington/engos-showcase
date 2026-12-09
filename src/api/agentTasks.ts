import { apiRequest } from './client';

export interface AgentTaskScope {
  workspaceId: string | null;
  projectId: string | null;
}

export interface AgentTask {
  id: string;
  task_type: 'ri_analysis' | 'automation_generation' | 'meeting_extraction';
  project_id: string;
  project_name: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  queued_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
}

export interface AgentTaskResponse {
  source: 'persisted_engos_ai_task_runs';
  scope: { workspace_id: string; project_id: string | null };
  summary: {
    queued: number;
    running: number;
    completed: number;
    failed: number;
    tracked: number;
    median_duration_ms: number | null;
    duration_sample_count: number;
  };
  tasks: AgentTask[];
  capabilities: {
    policy_inventory_available: boolean;
    task_controls_available: boolean;
  };
}

export function getAgentTasks(scope: AgentTaskScope, signal?: AbortSignal): Promise<AgentTaskResponse> {
  const query = new URLSearchParams();
  if (scope.workspaceId) query.set('workspace_id', scope.workspaceId);
  if (scope.projectId) query.set('project_id', scope.projectId);
  return apiRequest<AgentTaskResponse>(`/agent-tasks?${query.toString()}`, { signal });
}
