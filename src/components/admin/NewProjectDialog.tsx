import { useEffect, useState } from 'react';
import { FolderPlus } from 'lucide-react';
import { getOnboardingWorkspaces, saveOnboardingProject } from '../../api/integrations';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { ModalShell } from '../ui/ModalShell';
import './WorkspaceInvitations.css';

export function NewProjectDialog({onClose,createWorkspace=false}:{onClose:()=>void;createWorkspace?:boolean}) {
  const {currentWorkspaceId,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(null,onClose);
  const [allowed,setAllowed]=useState(false);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [name,setName]=useState('');
  const [workspaceName,setWorkspaceName]=useState('');
  const [existingWorkspaceIds,setExistingWorkspaceIds]=useState<string[]>([]);
  const [description,setDescription]=useState('');
  const [error,setError]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    const signal=startRead();
    setLoading(true);setAllowed(false);setError('');
    getOnboardingWorkspaces(signal).then(result=>{
      if(signal.aborted||!isCurrent())return;
      if(!Array.isArray(result.workspaces))throw new Error('Workspace permissions could not be verified.');
      setExistingWorkspaceIds(result.workspaces.map(item=>item.id));
      if(createWorkspace){setAllowed(true);return;}
      const workspace=result.workspaces.find(item=>item.id===currentWorkspaceId);
      if(!workspace||workspace.can_manage_projects!==true)throw new Error('Select an authorized workspace you administer before creating a project.');
      setAllowed(true);
    }).catch(cause=>{if(!signal.aborted&&isCurrent()){setAllowed(false);setError(cause instanceof Error?cause.message:'Workspace permissions unavailable.');}})
      .finally(()=>{if(!signal.aborted&&isCurrent())setLoading(false);});
  },[currentWorkspaceId,createWorkspace,isCurrent,startRead,revision]);
  const create=async(event:React.FormEvent)=>{
    event.preventDefault();
    if(!allowed||!(createWorkspace?workspaceName.trim():currentWorkspaceId)||!name.trim()||!beginMutation())return;
    setBusy(true);setError('');
    try{
      const result=await saveOnboardingProject({...(createWorkspace?{}:{workspace_id:currentWorkspaceId!}),workspace_name:createWorkspace?workspaceName.trim():currentWorkspace,
        project_name:name.trim(),description:description.trim(),configuration:{}});
      if(!isCurrent())return;
      const validWorkspace=createWorkspace
        ? typeof result.workspace.id==='string'&&Boolean(result.workspace.id)&&!existingWorkspaceIds.includes(result.workspace.id)&&result.workspace.name===workspaceName.trim()
        : result.workspace.id===currentWorkspaceId;
      if(result.created!==true||!validWorkspace||typeof result.project.id!=='string'||!result.project.id
        ||typeof result.project.slug!=='string'||!result.project.slug||result.project.name!==name.trim()){
        throw new Error('The creation response did not match the requested workspace and project. Refresh the workspace list before retrying.');
      }
      onClose();
      const store=useAppStore.getState();
      store.selectApiProject(result.workspace.id,result.workspace.name,result.project.id,result.project.name);
      store.setView('projectsettings');
    }catch(cause){if(isCurrent())setError(cause instanceof Error?cause.message:'Project creation could not be confirmed. Refresh your project list before retrying.');}
    finally{endMutation();if(isCurrent())setBusy(false);}
  };
  if(!active)return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label={createWorkspace?'New workspace':'New project'} tabIndex={-1} data-api-live-action="true">
    <ModalShell title={createWorkspace?'New workspace':'New project'} icon={<FolderPlus size={18}/>} tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{createWorkspace?'Create a private workspace and its first project. You become its workspace Admin, not a platform administrator.':`Create a project in ${currentWorkspace||'the selected workspace'}.`} Then open Settings to choose integrations. Existing projects and onboarding drafts are not changed.</p>
      <button className="low-btn" disabled={loading||busy} onClick={()=>setRevision(value=>value+1)}>Refresh permissions</button>
      {loading&&<p role="status">Checking workspace permissions...</p>}
      {error&&<p role="alert">{error}</p>}
      {allowed&&<form className="workspace-invitation-form" onSubmit={create}>
        <fieldset disabled={busy}><legend>Project identity</legend>
          {createWorkspace&&<label>Workspace name<input required maxLength={180} value={workspaceName} onChange={event=>setWorkspaceName(event.target.value)}/></label>}
          <label>Project name<input required maxLength={180} value={name} onChange={event=>setName(event.target.value)}/></label>
          <label>Description<textarea maxLength={12000} value={description} onChange={event=>setDescription(event.target.value)}/></label>
          <button className="low-btn" type="submit" disabled={!name.trim()||(createWorkspace&&!workspaceName.trim())||busy}>{busy?(createWorkspace?'Creating workspace...':'Creating project...'):'Create and open settings'}</button>
        </fieldset>
      </form>}
      <p>No integrations, provider tokens, resource choices or configuration are copied from another project. A submitted request may finish in its original workspace after closing; refresh your project list instead of blindly resubmitting.</p>
    </ModalShell>
  </section>;
}
