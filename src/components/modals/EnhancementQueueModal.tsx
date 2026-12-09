import React,{useCallback,useEffect,useState} from 'react';
import {ModalShell} from '../ui/ModalShell';
import {useAppStore} from '../../store';
import {useScopedDialog} from '../../hooks/useScopedDialog';
import {getRefinementReview,type RefinementReview,type RefinementRequirement} from '../../api/refinementReview';
import {RIWorkflowPanel} from '../ri/RIWorkflowPanel';

const RefinementQueue:React.FC<{onClose:()=>void;onOpen:(row:RefinementRequirement)=>void}>=({onClose,onOpen})=>{
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [tab,setTab]=useState('queue'),[cursor,setCursor]=useState<string>(),[review,setReview]=useState<RefinementReview>();
  const [loading,setLoading]=useState(true),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setReview(undefined);setLoading(true);setError('');
    try{
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace or project first.');
      const value=await getRefinementReview(currentProjectId,currentWorkspaceId,tab==='queue',cursor,signal);
      if(!signal.aborted&&isCurrent())setReview(value);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Saved refinement queue unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,tab,cursor,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  if(!active)return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Saved refinement queue" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Enhancement Queue - saved refinement" tabs={[{id:'queue',label:'Saved gaps'},{id:'all',label:'All saved requirements'}]} activeTab={tab} onTabChange={value=>{setCursor(undefined);setTab(value);}} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId?currentProject:'All workspace projects'}</p>
      <p>Saved checks only: title/narrative, non-empty acceptance criteria, a completed RI analysis and open conflicts. These gaps do not imply vague criteria, duplicate wording, missing edge cases or approval.</p>
      <button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh saved queue</button>
      {loading&&<p role="status">Reading saved refinement records...</p>}{error&&<p role="alert">{error}</p>}
      {review&&<>
        <table className="dm-table"><caption>Full-scope saved inventory, independent of filter and page</caption><thead><tr><th scope="col">Measure</th><th scope="col">Count</th></tr></thead><tbody>
          {Object.entries(review.summary).map(([label,count])=><tr key={label}><th scope="row">{label.replaceAll('_',' ')}</th><td>{count}</td></tr>)}
        </tbody></table>
        {!review.requirements.length&&<p>No matching saved requirements on this page. This is not proof of semantic quality or completed review.</p>}
        {review.requirements.map(row=><article key={row.id} className="dm-card" style={{overflowWrap:'anywhere'}}>
          <h3>{row.title||'Untitled requirement'}</h3><p>{row.project_name} / saved status: {row.status}</p>
          {row.gaps.length?<ul>{row.gaps.map(gap=><li key={gap}>{gap}</li>)}</ul>:<p>The recorded structural checks are met; approval, source freshness and test execution remain separate.</p>}
          <p>Requirement updated: {new Date(row.updated_at).toLocaleString()}</p>
          {row.session_id?<button className="low-btn" onClick={()=>{if(isCurrent())onOpen(row);}}>Review {row.title||'untitled requirement'} in RI</button>:<p>No saved RI session is available for this requirement.</p>}
        </article>)}
        {cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(undefined)}>First page</button>}
        {review.next_cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(review.next_cursor!)}>Next page</button>}
        <p>Source: {review.source}. Observed at: {new Date(review.calculated_at).toLocaleString()}. Up to 50 records per page.</p>
      </>}
      <p>Queue reads never auto-fix, approve, skip persistently or push to a provider. Open a requirement to explicitly edit saved source or run the real configured RI analysis and review its results. No canned before/after text or fabricated completion times.</p>
    </ModalShell>
  </section>;
};

const RefinementEditor:React.FC<{onClose:()=>void;onBack:()=>void}>=({onClose,onBack})=>{
  const {currentProjectId,currentProject}=useAppStore();
  const {active,dialogRef}=useScopedDialog(currentProjectId,onClose);
  if(!active)return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Refinement source editor" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title={`Review saved requirement - ${currentProject}`} tabs={[]} activeTab="source" onTabChange={()=>undefined} onClose={onClose}>
      <button className="low-btn" onClick={onBack}>Back to saved queue</button>
      <p>This is the persisted RI workflow. Edit and save explicitly; Analyze with RI invokes the configured model, can fail, and does not imply approval or provider publication.</p>
      <RIWorkflowPanel/>
    </ModalShell>
  </section>;
};

export const EnhancementQueueModal:React.FC<{onClose:()=>void}>=({onClose})=>{
  const [editing,setEditing]=useState(false);
  const openSource=(row:RefinementRequirement)=>{
    const store=useAppStore.getState();
    if(!store.currentWorkspaceId||!row.session_id)return;
    if(row.project_id!==store.currentProjectId)store.selectApiProject(store.currentWorkspaceId,store.currentWorkspace,row.project_id,row.project_name);
    store.setRiSessionId(row.session_id);setEditing(true);
  };
  return editing?<RefinementEditor onClose={onClose} onBack={()=>setEditing(false)}/>:<RefinementQueue onClose={onClose} onOpen={openSource}/>;
};
