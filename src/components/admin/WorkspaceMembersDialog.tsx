import { useCallback, useEffect, useState } from 'react';
import { ModalShell } from '../ui/ModalShell';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { getWorkspaceMembers, type WorkspaceMemberPage } from '../../api/workspaceInvitations';

export function WorkspaceMembersDialog({onClose}:{onClose:()=>void}) {
  const {currentWorkspaceId,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(null,onClose);
  const [page,setPage]=useState<WorkspaceMemberPage>();
  const [cursor,setCursor]=useState<string>();
  const [loading,setLoading]=useState(true),[error,setError]=useState('');
  const load=useCallback(async(next?:string)=>{
    if(!isCurrent())return;
    const signal=startRead();setPage(undefined);setLoading(true);setError('');
    try {
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace first.');
      const result=await getWorkspaceMembers(currentWorkspaceId,signal,next);
      if(!signal.aborted&&isCurrent()){setPage(result);setCursor(next);}
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Member directory unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  if(!active)return null;
  return <section ref={dialogRef} tabIndex={-1} style={{position:'fixed',inset:0,zIndex:1000}} role="dialog" aria-modal="true" aria-label="Workspace members" data-api-live-action="true">
    <ModalShell title="Workspace members" tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{currentWorkspace||'No workspace selected'}. Workspace Admins only. Read-only saved memberships; account status is not participation, recent activity or performance.</p>
      <p>Email addresses, sign-in subjects and provider identities are not included as directory fields. This view cannot change roles, disable accounts or grant access.</p>
      <button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh directory</button>
      {cursor&&<button className="low-btn" disabled={loading} onClick={()=>void load()}>First page</button>}
      {loading&&<p role="status">Loading workspace members...</p>}{error&&<p role="alert">{error}</p>}
      {page&&<><p>{page.members.length} saved memberships on this page.</p>
        {!page.members.length?<p>No saved memberships returned.</p>:<div style={{overflowX:'auto'}}><table style={{width:'100%'}}><thead><tr><th>Member</th><th>Workspace role</th><th>Account</th><th>Membership created</th></tr></thead><tbody>
          {page.members.map(member=><tr key={member.id}><td>{member.name||'Unnamed account'}</td><td>{member.role}</td><td>{member.active?'Active':'Inactive'}</td><td><time dateTime={member.joined_at}>{new Date(member.joined_at).toLocaleString()}</time></td></tr>)}
        </tbody></table></div>}
        {page.next_cursor&&<button className="low-btn" disabled={loading} onClick={()=>void load(page.next_cursor!)}>Next page</button>}
      </>}
      <p>Pages reflect current saved memberships, not a frozen directory snapshot. Refresh starts from the first page. No changes are made by viewing or paging.</p>
    </ModalShell>
  </section>;
}
