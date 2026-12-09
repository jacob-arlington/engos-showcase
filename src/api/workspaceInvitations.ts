import { apiRequest } from './client';

export const INVITATION_ROLES = ['Developer', 'BA / PO', 'QA Engineer', 'QA Lead', 'Release Manager', 'Eng Manager', 'Stakeholder', 'Admin', 'SDET', 'DevSecOps'] as const;
export type InvitationRole = typeof INVITATION_ROLES[number];
export interface Invitation {
  id: string; email: string; role: InvitationRole;
  status: 'pending' | 'expired' | 'accepted' | 'revoked';
  created_at: string; expires_at: string; can_revoke: boolean;
}
export interface InvitationPage { workspace_id: string; invitations: Invitation[]; next_cursor: string | null }
export interface InvitationPreview { workspace: { id: string; name: string }; role: InvitationRole; expires_at: string }

export interface WorkspaceMember { id:string; name:string; role:string; active:boolean; joined_at:string }
export interface WorkspaceMemberPage { workspace_id:string; members:WorkspaceMember[]; next_cursor:string|null }
export async function getWorkspaceMembers(workspaceId:string, signal:AbortSignal, cursor?:string) {
  const page=await apiRequest<WorkspaceMemberPage>(`/workspaces/${encodeURIComponent(workspaceId)}/members${cursor?`?cursor=${encodeURIComponent(cursor)}`:''}`,{signal});
  if(page.workspace_id!==workspaceId || !Array.isArray(page.members) || page.members.length>50
    || !page.members.every(m=>m&&typeof m.id==='string'&&m.id&&typeof m.name==='string'&&typeof m.role==='string'
      &&typeof m.active==='boolean'&&typeof m.joined_at==='string'&&Number.isFinite(Date.parse(m.joined_at)))
    || new Set(page.members.map(m=>m.id)).size!==page.members.length
    || (page.next_cursor!==null && (typeof page.next_cursor!=='string'||!page.next_cursor||page.next_cursor===cursor||page.next_cursor!==page.members.at(-1)?.id))) {
    throw new Error('Member directory did not match the selected workspace. Refresh before continuing.');
  }
  return page;
}

export function getWorkspaceInvitations(workspaceId: string, signal?: AbortSignal, cursor?: string) {
  return apiRequest<InvitationPage>(`/workspaces/${encodeURIComponent(workspaceId)}/invitation-requests${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`, { signal });
}
export function createWorkspaceInvitation(workspaceId: string, email: string, role: InvitationRole) {
  return apiRequest<{ id: string; email: string; role: InvitationRole; status: 'pending'; expires_at: string; token: string }>(`/workspaces/${encodeURIComponent(workspaceId)}/invitations`, {
    method: 'POST', body: JSON.stringify({ email, role }),
  });
}
export function revokeWorkspaceInvitation(workspaceId: string, invitationId: string) {
  return apiRequest<{ id: string; status: 'revoked' }>(`/workspaces/${encodeURIComponent(workspaceId)}/invitations/${encodeURIComponent(invitationId)}`, { method: 'DELETE' });
}
export function previewWorkspaceInvitation(token: string, signal?: AbortSignal) {
  return apiRequest<InvitationPreview>('/invitations/preview', { method: 'POST', signal, body: JSON.stringify({ token }) });
}
export function acceptWorkspaceInvitation(token: string) {
  return apiRequest<{ workspace: { id: string; name: string }; membership: { role: InvitationRole } }>('/invitations/accept', { method: 'POST', body: JSON.stringify({ token }) });
}
