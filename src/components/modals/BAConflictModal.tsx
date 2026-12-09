import React, { useCallback, useEffect, useState } from 'react';
import { ModalShell } from '../ui/ModalShell';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { getConflictReview, type ConflictReview, type ConflictStatus, type SavedConflict } from '../../api/conflictReview';

export const BAConflictModal: React.FC<{onClose:()=>void}> = ({onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [status,setStatus]=useState<ConflictStatus>('open'),[cursor,setCursor]=useState<string>();
  const [review,setReview]=useState<ConflictReview>(),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setReview(undefined);setLoading(true);setError('');
    try{
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace or project first.');
      const value=await getConflictReview(currentProjectId,currentWorkspaceId,status,cursor,signal);
      if(!signal.aborted&&isCurrent())setReview(value);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Saved conflict review unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,status,cursor,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const openSource=(row:SavedConflict)=>{
    if(!isCurrent()||!row.session_id||!currentWorkspaceId)return;
    const store=useAppStore.getState();
    if(row.project_id!==currentProjectId)store.selectApiProject(currentWorkspaceId,currentWorkspace,row.project_id,row.project_name);
    store.setRiSessionId(row.session_id);onClose();
  };
  if(!active)return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Saved conflict review" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Conflict Radar - saved review" tabs={[{id:'open',label:'Open'},{id:'resolved',label:'Resolved'},{id:'all',label:'All saved'}]} activeTab={status} onTabChange={value=>{setCursor(undefined);setStatus(value as ConflictStatus);}} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId?currentProject:'All workspace projects'}</p>
      <p>Current persisted conflicts and explicit saved resolutions. This is not a new conflict scan, a complete dependency graph, or proof that undiscovered conflicts do not exist.</p>
      <button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh saved conflicts</button>
      {loading&&<p role="status">Reading saved conflicts...</p>}{error&&<p role="alert">{error}</p>}
      {review&&<>
        <table className="dm-table"><caption>Full-scope saved totals, independent of filter and page</caption><thead><tr><th scope="col">State</th><th scope="col">Count</th></tr></thead><tbody>
          {Object.entries(review.summary).map(([label,count])=><tr key={label}><th scope="row">{label}</th><td>{count}</td></tr>)}
        </tbody></table>
        {!review.conflicts.length&&<p>No matching saved conflicts on this page. This does not establish that the requirements are conflict-free.</p>}
        {review.conflicts.map(row=><article key={row.id} className="dm-card" style={{overflowWrap:'anywhere'}}>
          <h3>{row.summary}</h3><p>{row.project_name} / {row.requirement_title}</p>
          <p>Saved status: {row.status}. Saved severity: {row.severity} (not an independent regulatory assessment).</p>
          <p>Recommendation: {row.recommendation||'No recommendation saved.'}</p>
          {row.recommendation&&<p>{row.analysis_input_status==='current'?'Analysis inputs still match the recorded context; review the recommendation before acting.':row.analysis_input_status==='changed_or_unknown'?'Analysis inputs changed or were not recorded; review current source material before acting.':'Analysis input provenance was not recorded; review current source material before acting.'}</p>}
          <p>Created: <time dateTime={row.created_at}>{new Date(row.created_at).toLocaleString()}</time></p>
          {row.related_requirement_id&&<p>Related requirement in selected scope: {row.related_requirement_id}</p>}
          {row.status==='resolved'&&<><p>Saved resolution: {row.resolution||'No resolution note saved.'}</p><p>Resolved at: {row.resolved_at?new Date(row.resolved_at).toLocaleString():'Not recorded'}. Resolver identity is not stored on this conflict record.</p></>}
          {row.session_id?<button className="low-btn" onClick={()=>openSource(row)}>Review {row.requirement_title} in RI</button>:<p>No saved RI session is available for this source.</p>}
        </article>)}
        {cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(undefined)}>First page</button>}
        {review.next_cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(review.next_cursor!)}>Next page</button>}
        <p>Source: {review.source}. Observed at: {new Date(review.calculated_at).toLocaleString()}. Up to 50 saved conflicts per page.</p>
      </>}
      <p>Read-only report: refresh does not generate, resolve or approve anything. Open the saved requirement in RI to review its evidence and explicitly record an agreed resolution. No bulk resolution, historical resolver attribution or inferred dependency edges.</p>
    </ModalShell>
  </section>;
};
