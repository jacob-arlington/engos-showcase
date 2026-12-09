import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { getHandoffs, getHandoffCandidates, getHandoffHistory, saveHandoff, handoffStates, type HandoffInventory, type HandoffCandidates, type HandoffRequest, type HandoffAction, type HandoffHistory } from '../../api/handoff';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

export function HandoffSignalsModal({ initialTab='signals', onClose }: { initialTab?: 'signals'|'gates'|'history'; onClose: () => void }) {
  const fields=useId();
  const {currentProjectId,currentWorkspaceId}=useAppStore();
  const seeds=useCardSeeds();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [tab,setTab]=useState(initialTab);
  const [data,setData]=useState<HandoffInventory|null>(null);
  const [candidatePage,setCandidatePage]=useState<HandoffCandidates|null>(null);
  const [history,setHistory]=useState<HandoffHistory|null>(null);
  const [historyTarget,setHistoryTarget]=useState<HandoffRequest|null>(null);
  const [sourceId,setSourceId]=useState(''); const [reviewerId,setReviewerId]=useState(''); const [note,setNote]=useState('');
  const [transition,setTransition]=useState<{row:HandoffRequest;action:HandoffAction}|null>(null);
  const [transitionNote,setTransitionNote]=useState('');
  const [loading,setLoading]=useState(true); const [saving,setSaving]=useState(false); const [error,setError]=useState('');
  const requestId=useRef(crypto.randomUUID());
  const load=useCallback(async(after?:string)=>{
    if(!isCurrent())return;
    const signal=startRead();setLoading(true);setData(null);setCandidatePage(null);setHistory(null);setHistoryTarget(null);
    setTransition(null);setTransitionNote('');setSourceId('');setReviewerId('');setNote('');setError('');
    try {
      const response=await getHandoffs(currentProjectId,currentWorkspaceId,signal,after);
      const candidates=currentProjectId?await getHandoffCandidates(currentProjectId,response.workspace_id,signal):null;
      if(!signal.aborted&&isCurrent()){requestId.current=crypto.randomUUID();setData(response);setCandidatePage(candidates);}
    }catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Handoff queue unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const moreCandidates=async()=>{
    if(!currentProjectId||!data||!candidatePage?.next_cursor||!isCurrent())return;
    const signal=startRead();setLoading(true);setError('');
    try {
      const response=await getHandoffCandidates(currentProjectId,data.workspace_id,signal,candidatePage.next_cursor);
      if(!signal.aborted&&isCurrent()){
        const combined=[...candidatePage.candidates,...response.candidates];
        if(new Set(combined.map(row=>row.source_record_id)).size!==combined.length)throw new Error('Candidate inventory changed. Refresh before choosing an item.');
        setCandidatePage({...response,candidates:combined});
      }
    }catch(reason){if(!signal.aborted&&isCurrent()){setCandidatePage(null);setSourceId('');setError(reason instanceof Error?reason.message:'Candidates unavailable.');}}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  };
  const showHistory=async(row:HandoffRequest,before?:number)=>{
    if(!data||!isCurrent())return;
    const signal=startRead();setHistory(null);setHistoryTarget(row);setLoading(true);setError('');setTab('history');
    try {
      const response=await getHandoffHistory(row.project_id,data.workspace_id,row.id,signal,before);
      if(!signal.aborted&&isCurrent())setHistory(response);
    }catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'History unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  };
  const save=async()=>{
    if(!currentProjectId||!data||!beginMutation())return;
    const selected=candidatePage?.candidates.find(row=>row.source_record_id===sourceId);
    const target=transition?.row;
    if(!target&&(!data.can_request||!selected)){endMutation();return;}
    setSaving(true);setError('');
    try {
      await saveHandoff(currentProjectId,data.workspace_id,target?{version:target.version,action:transition!.action,note:transitionNote}:{
        request_id:requestId.current,source_record_id:sourceId,source_fingerprint:selected!.fingerprint,reviewer_id:reviewerId,note},target);
      if(!isCurrent())return;
      requestId.current=crypto.randomUUID();seeds?.refresh();await load();
    }catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'The outcome is uncertain. Refresh before retrying.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  if(!active)return null;
  const busy=loading||saving;
  return <div data-api-live-action="true" className="release-review-backdrop" onMouseDown={event=>{if(event.target===event.currentTarget)onClose();}}>
    <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="QA handoff reviews" className="release-review-dialog">
      <header><h2>QA handoff reviews</h2><button onClick={onClose} aria-label="Close QA handoff reviews">Close</button></header>
      <p>Request an independent review of a current mapped Jira or Azure DevOps item. Acceptance acknowledges receipt; it does not approve QA, security or release gates, move provider work items, broadcast messages or authorize delivery. Forced handoff and gate bypass are unavailable.</p>
      <nav aria-label="Handoff sections">{([['signals','Requests'],['gates','Source readiness'],['history','Recorded history']] as const).map(([key,label])=><button key={key} disabled={busy} aria-pressed={tab===key} onClick={()=>setTab(key)}>{label}</button>)}</nav>
      <button disabled={busy} onClick={()=>void load()}>Refresh handoff queue</button>
      {loading&&<p role="status">Loading handoff evidence...</p>}{error&&<p role="alert">{error}</p>}
      {data&&<>
        <p>{data.total} recorded requests across the full selected scope. {handoffStates.map(state=>`${state}: ${data.summary[state]}`).join('; ')}. These are saved request states, not a current readiness score.</p>
        {data.read_only&&<p>Workspace view is read-only; source currency is not checked here. Select a project to request, pause, cancel or acknowledge a review.</p>}
        {tab==='gates'&&<><h3>Current provider-item readiness</h3>
          <p>{data.read_only?'Select a project to inspect current provider-item readiness.':data.candidate_status.reason||`${data.candidate_status.total} items in mapped handoff-ready states across ${data.candidate_status.covered_resources} complete current selected provider inventories.`}</p>
          <p>Every selected Jira/Azure DevOps project needs exact workflow mappings and a fresh complete import. A mapped status is not test execution, a passed security gate, a sealed traceability graph or a QA sign-off. Release gate evaluations remain separate in Release &amp; Deployment.</p>
        </>}
        {tab==='signals'&&currentProjectId&&<>
          {candidatePage?.reason&&<p role="status">{candidatePage.reason}</p>}
          {!data.can_request&&<p>Your actual workspace role can read these requests but cannot create one.</p>}
          {data.can_request&&<form onSubmit={event=>{event.preventDefault();void save();}}>
            <h3>Request QA handoff review</h3>
            <label htmlFor={`${fields}-source`}>Current mapped work item</label><select id={`${fields}-source`} required disabled={busy||!!transition||!candidatePage?.candidates.length} value={sourceId} onChange={event=>setSourceId(event.target.value)}>
              <option value="">Choose a current item</option>{candidatePage?.candidates.map(row=><option key={row.source_record_id} value={row.source_record_id}>{row.provider} / {row.external_id} / {row.title} / {row.status}</option>)}
            </select>
            {candidatePage?.next_cursor&&<button type="button" disabled={busy} onClick={()=>void moreCandidates()}>Load more candidate items</button>}
            <label htmlFor={`${fields}-reviewer`}>Assigned independent reviewer</label><select id={`${fields}-reviewer`} required disabled={busy||!!transition} value={reviewerId} onChange={event=>setReviewerId(event.target.value)}>
              <option value="">Choose another active reviewer</option>{data.reviewers.map(row=><option key={row.id} value={row.id}>{row.name} / {row.role}</option>)}
            </select>
            {data.reviewers.length===0&&<p>No other active QA reviewer or release/engineering manager is available in this workspace.</p>}
            <label htmlFor={`${fields}-note`}>Handoff request note</label><textarea id={`${fields}-note`} required maxLength={2000} disabled={busy||!!transition} value={note} onChange={event=>setNote(event.target.value)}/>
            <button type="submit" disabled={busy||!!transition||!sourceId||!reviewerId||!note.trim()}>Request review</button>
          </form>}
        </>}
        {tab!=='gates'&&<><h3>Recorded requests</h3>{data.requests.length===0&&<p>No handoff reviews have been recorded in this scope.</p>}
          {data.requests.map(row=><article key={row.id}>
            <h4>{row.project_name} / {row.snapshot.external_id} / {row.snapshot.title}</h4>
            <p>{row.status} / version {row.version}. Requested by {row.requester_name}; assigned to {row.reviewer_name}{!row.reviewer_available&&' (unavailable reviewer)'}.</p>
            <p>Recorded source: {row.snapshot.provider} / {row.snapshot.resource_name} / {row.snapshot.status}. Provider updated: {row.snapshot.source_updated_at||'Not reported'}. Request created: {row.created_at}.</p>
            <p>{row.source_current===null?'Source currency not checked in workspace view.':row.source_current?'The recorded item snapshot is current in a complete mapped inventory.':`Source changed, disconnected, unmapped or unavailable. ${['pending','paused'].includes(row.status)?'Return or cancel this request and request a fresh review when current data is available.':'The historical outcome remains recorded; a new review requires current source evidence.'}`}</p>
            <p className="review-notes">{row.note}</p>
            {row.actions.map(action=><button key={action} disabled={busy} onClick={()=>{setTransition({row,action});setTransitionNote('');setError('');}} aria-label={`${action} review ${row.snapshot.external_id}`}>{action} request</button>)}
            <button disabled={busy} onClick={()=>void showHistory(row)} aria-label={`Review history ${row.snapshot.external_id}`}>Review history</button>
          </article>)}
          {data.next_cursor&&<button disabled={busy} onClick={()=>void load(data.next_cursor!)}>Next review requests</button>}
        </>}
        {transition&&<form onSubmit={event=>{event.preventDefault();void save();}}>
          <h3>{transition.action} review {transition.row.snapshot.external_id} / version {transition.row.version}</h3>
          <label htmlFor={`${fields}-transition`}>Transition note</label><textarea id={`${fields}-transition`} required maxLength={2000} value={transitionNote} disabled={busy} onChange={event=>setTransitionNote(event.target.value)}/>
          <button type="submit" disabled={busy||!transitionNote.trim()}>Record {transition.action}</button>
          <button type="button" disabled={busy} onClick={()=>setTransition(null)}>Cancel status edit</button>
        </form>}
      </>}
      {tab==='history'&&history&&<><h3>Recorded review history</h3>{history.events.map(event=><article key={event.version}><h4>Version {event.version} / {event.action}</h4><p>{event.actor_name} / {event.created_at}</p><p className="review-notes">{event.note}</p></article>)}
        {history.next_before_version&&historyTarget&&<button disabled={busy} onClick={()=>void showHistory(historyTarget,history.next_before_version!)}>Older review events</button>}
      </>}
    </section>
  </div>;
}
