import { apiRequest } from './client';

export type ProjectMode = 'enhance' | 'forge' | 'hybrid' | null;
export interface ProjectModeRow { id:string; name:string; slug:string; mode:ProjectMode }
export interface ProjectModePage { workspace_id:string; can_manage:boolean; projects:ProjectModeRow[] }
export const validProjectMode = (mode:unknown):mode is ProjectMode => mode===null || (typeof mode==='string' && ['enhance','forge','hybrid'].includes(mode));
export async function getProjectModes(workspaceId:string, signal:AbortSignal) {
  const result=await apiRequest<ProjectModePage>(`/workspaces/${encodeURIComponent(workspaceId)}/project-modes`,{signal});
  if(result.workspace_id!==workspaceId || typeof result.can_manage!=='boolean' || !Array.isArray(result.projects)
    || !result.projects.every(p=>p && typeof p.id==='string' && p.id && typeof p.name==='string' && typeof p.slug==='string' && p.slug && validProjectMode(p.mode))
    || new Set(result.projects.map(p=>p.id)).size!==result.projects.length) throw new Error('Project inventory did not match the selected workspace. Refresh before editing.');
  return result;
}
export function saveProjectMode(projectId:string, mode:ProjectMode, expectedMode:ProjectMode) {
  return apiRequest<{project_id:string;workspace_id:string;mode:ProjectMode;updated:boolean}>(`/projects/${encodeURIComponent(projectId)}/ingestion-mode`,{
    method:'PATCH',body:JSON.stringify({mode,expected_mode:expectedMode})});
}
