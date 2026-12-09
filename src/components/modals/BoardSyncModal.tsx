import React,{useCallback,useEffect,useState} from 'react';
import {ModalShell} from '../ui/ModalShell';
import {useAppStore} from '../../store';
import {useScopedDialog} from '../../hooks/useScopedDialog';
import {getBoardReview,type BoardReview,type BoardRecord} from '../../api/boardReview';

const timestamp=(value:string|null|undefined)=>value?new Date(value).toLocaleString():'Not recorded';
export const BoardSyncModal:React.FC<{initialTab?:'pending'|'connection'|'history';onClose:()=>void}>=({initialTab='pending',onClose})=>{
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [tab,setTab]=useState<string>(initialTab),[cursor,setCursor]=useState<string>(),[review,setReview]=useState<BoardReview>();
  const [loading,setLoading]=useState(false),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setReview(undefined);setError('');setLoading(tab!=='pending');
    if(tab==='pending')return;
    try{
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace or project first.');
      const value=await getBoardReview(currentProjectId,currentWorkspaceId,tab==='history'?'history':'connections',cursor,signal);
      if(!signal.aborted&&isCurrent())setReview(value);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Board report unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,tab,cursor,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const settings=(row?:BoardRecord)=>{
    if(!isCurrent()||!currentWorkspaceId||!row&&!currentProjectId)return;
    const state=useAppStore.getState();
    if(row&&row.project_id!==currentProjectId)state.selectApiProject(currentWorkspaceId,currentWorkspace,row.project_id,row.project_name);
    state.setView('projectsettings');onClose();
  };
  if(!active)return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Saved board connections and imports" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Board connections and import history" tabs={[{id:'pending',label:'Publishing availability'},{id:'connection',label:'Connections'},{id:'history',label:'Import history'}]} activeTab={tab} onTabChange={value=>{setCursor(undefined);setTab(value);}} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId?currentProject:'All workspace projects'}</p>
      <p>Jira, Azure DevOps and GitLab imports are read-only. Import history records whole integration syncs; it does not establish complete work-item coverage, webhook health or latency.</p>
      {tab==='pending'?<p>Outbound publishing is unavailable. No story push queue or pending-write count is supported. No provider write has been queued by this dialog. Review connections to configure sign-in and selected resources.</p>:<>
        <button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh board report</button>
        {loading&&<p role="status">Reading saved board records...</p>}{error&&<p role="alert">{error}</p>}
        {review&&<>
          <p>Saved {review.section==='history'?'import runs':'connections'} in scope: {review.total}.</p>
          {!review.items.length&&<p>No saved board records on this page.</p>}
          {review.items.map(row=><article key={row.id} className="dm-card" style={{overflowWrap:'anywhere'}}>
            <h3>{row.project_name} / {row.provider==='jira'?'Jira':row.provider==='azure_devops'?'Azure DevOps':'GitLab'}</h3>
            <p>Saved status: {row.status}. {row.has_error?'An error is recorded.':''}</p>
            {review.section==='connections'?<><p>{row.account_name||'Account name not recorded'}. Selected resources: {row.selected_resources}.</p><p>Last verified: {timestamp(row.last_verified_at)}. Last successful import timestamp: {timestamp(row.last_sync_at)}.</p><button className="low-btn" onClick={()=>settings(row)}>Open connection settings for {row.project_name}</button></>:<><p>Import record: {row.id}. Records seen: {row.records_seen}; records saved: {row.records_saved}.</p><p>Started: {timestamp(row.started_at)}. Completed: {timestamp(row.completed_at)}.</p></>}
          </article>)}
          {cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(undefined)}>First page</button>}
          {review.next_cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(review.next_cursor!)}>Next page</button>}
          <p>Source: {review.source}. Observed at: {timestamp(review.calculated_at)}. Up to 50 records per page. Import runs are ordered by saved start time, newest first; records from disconnected sources are excluded.</p>
        </>}
      </>}
      {currentProjectId&&<button className="low-btn" onClick={()=>settings()}>Open project connection settings</button>}
    </ModalShell>
  </section>;
};
