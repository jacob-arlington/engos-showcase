import { useCallback, useEffect, useState } from 'react';
import { ModalShell } from '../ui/ModalShell';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { getProjectModes, saveProjectMode, type ProjectMode, type ProjectModePage, type ProjectModeRow } from '../../api/projectModes';
import './WorkspaceInvitations.css';

export function ProjectModesDialog({ configure, onClose, onChanged }:{configure:boolean;onClose:()=>void;onChanged:()=>void}) {
  const {currentWorkspaceId,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(null,onClose);
  const [page,setPage]=useState<ProjectModePage>();
  const [draft,setDraft]=useState<Record<string,ProjectMode>>({});
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setPage(undefined);setDraft({});setLoading(true);setError('');
    try {
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace first.');
      const result=await getProjectModes(currentWorkspaceId,signal);
      if(!signal.aborted&&isCurrent()){setPage(result);setDraft(Object.fromEntries(result.projects.map(p=>[p.id,p.mode])));}
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Project inventory unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const save=async(project:ProjectModeRow)=>{
    if(!page?.can_manage||loading||!beginMutation())return;
    const mode=draft[project.id];setBusy(true);setError('');setNotice('');
    try {
      const result=await saveProjectMode(project.id,mode,project.mode);
      if(!isCurrent())return;
      if(result.project_id!==project.id||result.workspace_id!==currentWorkspaceId||result.mode!==mode||typeof result.updated!=='boolean')throw new Error('Save result did not match this project. Refresh before retrying.');
      onChanged();await load();
      if(isCurrent())setNotice(`Saved mode for ${project.name}. No import or AI processing was started.`);
    }catch(cause){if(isCurrent()){setPage(undefined);setDraft({});setError(cause instanceof Error?cause.message:'Save could not be confirmed. Refresh before retrying.');}}
    finally{endMutation();if(isCurrent())setBusy(false);}
  };
  if(!active)return null;
  return <section ref={dialogRef} style={{position:'fixed',inset:0,zIndex:1000}} tabIndex={-1} role="dialog" aria-modal="true" aria-label={configure?'Configure project modes':'Workspace projects'} data-api-live-action="true">
    <ModalShell title={configure?'Configure project modes':'Workspace projects'} tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{currentWorkspace || 'No workspace selected'}. Saved project configuration only; modes do not prove that ingestion or AI generation has run.</p>
      <p>Enhance: improve imported work. Forge: create from evidence. Hybrid: combine both. Clearing a mode leaves it unconfigured.</p>
      <button className="low-btn" disabled={loading||busy} onClick={()=>{setNotice('');void load();}}>Refresh projects</button>
      {loading&&<p role="status">Loading authorized projects...</p>}{error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
      {page&&<><p>{page.projects.length} saved projects. {!page.can_manage&&'Only a workspace Admin may change modes.'}</p>
        {!page.projects.length?<p>No saved projects in this workspace.</p>:<div style={{overflowX:'auto'}}><table style={{width:'100%'}}><thead><tr><th>Project</th><th>Configured mode</th><th>Open</th></tr></thead><tbody>
          {page.projects.map(project=><tr key={project.id}><td>{project.name}</td><td>{configure&&page.can_manage?<form className="workspace-invitation-form" onSubmit={event=>{event.preventDefault();void save(project);}}>
            <label>Mode for {project.name}<select disabled={busy} value={draft[project.id]??''} onChange={event=>setDraft({...draft,[project.id]:(event.target.value||null) as ProjectMode})}>
              <option value="">Not configured</option><option value="enhance">Enhance</option><option value="forge">Forge</option><option value="hybrid">Hybrid</option>
            </select></label><button className="low-btn" disabled={busy||draft[project.id]===project.mode}>Save {project.name}</button>
          </form>:project.mode??'Not configured'}</td><td><button className="low-btn" disabled={busy} onClick={()=>{if(!isCurrent())return;onClose();const store=useAppStore.getState();store.selectApiProject(page.workspace_id,currentWorkspace,project.id,project.name);store.setView('projectsettings');}}>Open {project.name}</button></td></tr>)}
        </tbody></table></div>}</>}
      <p>A submitted save can finish in its original project after closing. Refresh before retrying an uncertain result; changing context never moves it to another project.</p>
    </ModalShell>
  </section>;
}
