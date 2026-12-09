import React,{useCallback,useEffect,useState} from 'react';
import {apiRequest} from '../../api/client';
import {useScopedDialog} from '../../hooks/useScopedDialog';
import {useAppStore} from '../../store';
import {ModalShell} from '../ui/ModalShell';

type Control={framework:string;control_id:string;title:string;source:string;evidence_present:boolean;source_count:number;observed_at:string|null};
type Review={workspace_id:string;project_id:string|null;read_only:boolean;source:string;boundary:string;calculated_at:string;next_cursor:string|null;
  projects:Array<{project_id:string;project_name:string;metric:{value:string;label:string};description:string;controls:Control[]}>};

export const ComplianceEvidenceModal:React.FC<{onClose:()=>void}>=({onClose})=>{
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [cursor,setCursor]=useState<string>(),[review,setReview]=useState<Review>(),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setReview(undefined);setLoading(true);setError('');
    try{
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace or project first.');
      const scope=currentProjectId?`projects/${encodeURIComponent(currentProjectId)}`:`workspaces/${encodeURIComponent(currentWorkspaceId)}`;
      const query=cursor?`?after=${encodeURIComponent(cursor)}`:'';
      const result=await apiRequest<Review>(`/${scope}/compliance-review${query}`,{signal,cache:'no-store'});
      if(result.project_id!==currentProjectId||result.workspace_id!==currentWorkspaceId||result.read_only!==true||result.source!=='project_compliance_control_mappings_and_selected_evidence'||!Array.isArray(result.projects)
        ||typeof result.boundary!=='string'||typeof result.calculated_at!=='string'||(result.next_cursor!==null&&typeof result.next_cursor!=='string')
        ||(currentProjectId&&(result.projects.length!==1||result.next_cursor!==null))
        ||result.projects.some(project=>!project.project_id||typeof project.project_name!=='string'||typeof project.description!=='string'||typeof project.metric?.value!=='string'||typeof project.metric.label!=='string'||!Array.isArray(project.controls)||(currentProjectId&&project.project_id!==currentProjectId)
          ||project.controls.some(control=>typeof control.framework!=='string'||typeof control.control_id!=='string'||typeof control.title!=='string'||typeof control.source!=='string'||typeof control.evidence_present!=='boolean'||!Number.isSafeInteger(control.source_count)||control.source_count<0||(control.evidence_present?control.source_count===0:control.source_count!==0)||(control.observed_at!==null&&typeof control.observed_at!=='string'))
          ||new Set(project.controls.map(control=>`${control.framework.toLowerCase()}\0${control.control_id.toLowerCase()}`)).size!==project.controls.length
          ||(project.metric.value==='N/A'?project.controls.length!==0:!/^\d+$/.test(project.metric.value)||Number(project.metric.value)!==project.controls.filter(control=>control.evidence_present).length)))throw new Error('Compliance evidence did not match the selected scope.');
      if(!signal.aborted&&isCurrent())setReview(result);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Compliance evidence is unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,cursor,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  if(!active)return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Compliance evidence review" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Compliance evidence review" tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId?currentProject:'All workspace projects'}</p>
      <p>Review user-defined control mappings and observed source evidence. Evidence presence does not establish control effectiveness, compliance, certification, or an audit package.</p>
      <button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh evidence</button>
      {loading&&<p role="status">Reading saved compliance evidence...</p>}{error&&<p role="alert">{error}</p>}
      {review&&<>
        {!review.projects.length&&<p>No projects in this workspace.</p>}
        {review.projects.map(project=><article className="dm-card" key={project.project_id} style={{overflowWrap:'anywhere'}}>
          <h3>{project.project_name}</h3><p>{project.metric.value} {project.metric.label}</p><p>{project.description}</p>
          {project.controls.length?<table className="dm-table"><caption>All configured control mappings for {project.project_name}</caption>
            <thead><tr><th scope="col">Control</th><th scope="col">Mapped source</th><th scope="col">Observed evidence</th></tr></thead>
            <tbody>{project.controls.map(control=><tr key={`${control.framework}:${control.control_id}`}><td>{control.framework} · {control.control_id} · {control.title}</td><td>{control.source}</td>
              <td>{control.evidence_present?`Evidence present · ${control.source_count} source record(s) · observed ${control.observed_at??'time unavailable'}`:'No matching valid evidence found'}</td></tr>)}</tbody>
          </table>:<p>No usable mappings returned for this project.</p>}
        </article>)}
        {cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(undefined)}>First page</button>}{' '}
        {review.next_cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(review.next_cursor!)}>Next page</button>}
        <p>{review.boundary}</p><p>Source: {review.source}. Observed at: {review.calculated_at}.</p>
      </>}
    </ModalShell>
  </section>;
};
