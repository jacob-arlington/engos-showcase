import {useCallback,useEffect,useId,useRef,useState} from 'react';
import {getRIHistory,getRIHistoryActivity,getRIHistoryDetail,type RIHistory,type HistorySession,type HistoryDetail,type HistoryActivity} from '../../api/riHistory';
import {useScopedDialog} from '../../hooks/useScopedDialog';
import {useAppStore} from '../../store';
import {ROLE_ALLOWED_VIEWS} from '../../data/views';
import '../release/ReleaseReviewModal.css';
import './RISessionHistoryModal.css';

export type HistoryMode='active'|'history'|'summary'|'audit';
const when=(value:string|null|undefined)=>value?new Date(value).toLocaleString():'Not recorded';
export function RISessionHistoryModal({onClose,initialMode='history'}:{onClose:()=>void;initialMode?:HistoryMode}){
  const {currentProjectId,currentWorkspaceId,userRole}=useAppStore(),field=useId();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [mode,setMode]=useState<HistoryMode>(initialMode),[data,setData]=useState<RIHistory|null>(null);
  const [selected,setSelected]=useState<HistoryDetail|null>(null),[activity,setActivity]=useState<HistoryActivity|null>(null);
  const [section,setSection]=useState<'analysis'|'audit'>(initialMode==='audit'?'audit':'analysis');
  const [loading,setLoading]=useState(true),[error,setError]=useState('');
  const loadedSessions=useRef(new Set<string>()),loadedActivity=useRef(new Set<string>());
  const detailRef=useRef<HTMLElement>(null);
  useEffect(()=>{if(selected)detailRef.current?.focus();},[selected?.session.id]);
  const state=mode==='active'?'active':'all';
  const load=useCallback(async(before?:string)=>{
    const signal=startRead();setLoading(true);setError('');setSelected(null);setActivity(null);if(!before)setData(null);
    try{
      if(!currentProjectId&&!currentWorkspaceId)throw new Error('Select an authorized project or workspace first.');
      const result=await getRIHistory(currentProjectId,currentWorkspaceId,state,signal,before);
      if(!isCurrent()||signal.aborted)return;
      if(before&&result.sessions.some(row=>loadedSessions.current.has(row.id)))throw new Error('Session history changed while paging. Refresh the inventory.');
      if(!before)loadedSessions.current.clear();
      result.sessions.forEach(row=>loadedSessions.current.add(row.id));
      setData(previous=>before&&previous?{...result,sessions:[...previous.sessions,...result.sessions]}:result);
    }catch(reason){if(isCurrent()&&!signal.aborted)setError(reason instanceof Error?reason.message:'RI history is unavailable.');}
    finally{if(isCurrent()&&!signal.aborted)setLoading(false);}
  },[currentProjectId,currentWorkspaceId,state,startRead,isCurrent]);
  useEffect(()=>{void load();},[load]);
  const inspect=async(row:HistorySession,nextSection=section,before?:string)=>{
    const signal=startRead();setLoading(true);setError('');if(!before){setSelected(null);setActivity(null);}setSection(nextSection);
    try{
      const detail=await getRIHistoryDetail(currentProjectId,currentWorkspaceId,row,signal);
      const records=await getRIHistoryActivity(currentProjectId,currentWorkspaceId,row,nextSection,signal,before);
      if(!isCurrent()||signal.aborted)return;
      if(before&&records.items.some(item=>loadedActivity.current.has(item.id)))throw new Error('Session activity changed while paging. Refresh the inventory.');
      if(!before)loadedActivity.current.clear();
      records.items.forEach(item=>loadedActivity.current.add(item.id));
      setSelected(detail);setActivity(previous=>before&&previous?.session_id===row.id&&previous.section===nextSection
        ?{...records,items:[...previous.items,...records.items]}:records);
    }catch(reason){if(isCurrent()&&!signal.aborted)setError(reason instanceof Error?reason.message:'Session activity is unavailable.');}
    finally{if(isCurrent()&&!signal.aborted)setLoading(false);}
  };
  const openRI=()=>{
    if(!selected||!isCurrent())return;
    const store=useAppStore.getState(),row=selected.session;
    store.selectApiProject(selected.workspace_id,selected.workspace_name,row.project_id,row.project_name);
    window.history.replaceState(null,'',`#/intelligence/${encodeURIComponent(row.project_id)}?ri_session=${encodeURIComponent(row.id)}`);
    store.setRiSessionId(row.id);store.setView('intelligence');onClose();
  };
  if(!active)return null;
  return <div className="release-review-backdrop" data-api-live-action="true" onMouseDown={event=>{if(event.target===event.currentTarget)onClose();}}>
    <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="RI session history" className="release-review-dialog ri-history-dialog">
      <header><h2>RI session history</h2><button onClick={onClose} aria-label="Close RI session history">Close</button></header>
      <p>Persisted requirements-intelligence sessions in the selected scope. An active status is a saved session state, not proof that an agent or model request is running. Session states and analysis results are not coding approvals.</p>
      <nav aria-label="Session history views">{(['active','history','summary','audit'] as const).map(value=><button key={value} disabled={loading} aria-pressed={mode===value} onClick={()=>{setSelected(null);setActivity(null);setMode(value);if(value==='audit')setSection('audit');}}>{value==='active'?'Active RI sessions':value==='history'?'All RI sessions':value==='summary'?'Session summary':'Session audit'}</button>)}<button disabled={loading} onClick={()=>void load()}>Refresh session history</button></nav>
      {loading&&<p role="status">Loading recorded RI session activity...</p>}{error&&<p role="alert">{error}</p>}
      {data&&<><h3>{data.scope_name}</h3><p>{data.total} saved sessions; {data.active_total} with saved active status. Counts cover the full scope; the list is paginated.</p>
        {mode==='summary'?<dl><dt>Total persisted RI sessions</dt><dd>{data.total}</dd><dt>Saved active status</dt><dd>{data.active_total}</dd><dt>Other saved statuses</dt><dd>{data.total-data.active_total}</dd><dt>Costs, coding duration, changed files and approval rate</dt><dd>Not measured by this session inventory.</dd></dl>:<>
          {mode==='audit'&&<p>Select a session to inspect its recorded session and analysis-run audit events. Linked requirement reviews are separate records.</p>}
          {!data.sessions.length&&<p>No {state==='active'?'active ':''}RI sessions in this scope.</p>}
          {!!data.sessions.length&&<table><caption>{data.sessions.length} of {data.filtered_total} {state==='active'?'active ':''}RI sessions loaded</caption><thead><tr><th>Session</th><th>Project</th><th>Saved status</th><th>Updated</th><th>Recorded activity</th><th>Inspect</th></tr></thead><tbody>{data.sessions.map(row=><tr key={row.id}><th scope="row">{row.title}</th><td>{row.project_name}</td><td>{row.status}</td><td>{when(row.updated_at)}</td><td>{row.message_count} messages; {row.analysis_run_count} analysis runs</td><td><button disabled={loading} onClick={()=>void inspect(row,mode==='audit'?'audit':section)}>Inspect {row.title}</button></td></tr>)}</tbody></table>}
          {data.next_cursor&&<button disabled={loading} onClick={()=>void load(data.next_cursor!)}>Load older RI sessions</button>}
        </>}
      </>}
      {selected&&activity&&<article ref={detailRef} tabIndex={-1} aria-label="Recorded RI session detail"><h3>{selected.session.title}</h3>
        <p>{selected.session.project_name} - saved status: {selected.session.status}. Created {when(selected.session.created_at)}; updated {when(selected.session.updated_at)}.</p>
        <p>Requirement: {selected.requirement.title} - saved status: {selected.requirement.status}.</p>
        {ROLE_ALLOWED_VIEWS[userRole].includes('intelligence')&&<button disabled={loading} onClick={openRI}>Open saved RI workspace</button>}
        <label htmlFor={`${field}-activity`}>Recorded activity</label><select id={`${field}-activity`} value={section} disabled={loading} onChange={event=>void inspect(selected.session,event.target.value as 'analysis'|'audit')}><option value="analysis">Analysis runs</option><option value="audit">Session and run audit</option></select>
        <p>{activity.total} recorded {section==='analysis'?'analysis runs':'audit events'}; {activity.items.length} loaded.</p>
        {!activity.items.length?<p>No recorded {section==='analysis'?'analysis runs':'session/run audit events'}.</p>:<ul>{activity.items.map(row=><li key={row.id}>{section==='analysis'?<><strong>{row.status}</strong> - queued {when(row.created_at)}; completed {when(row.completed_at)}</>:<><strong>{row.action}</strong> - actor: {row.actor_name||'Not recorded'} - {when(row.created_at)} - {row.entity_type} {row.entity_id}</>}</li>)}</ul>}
        {activity.next_cursor&&<button disabled={loading} onClick={()=>void inspect(selected.session,section,activity.next_cursor!)}>Load older session activity</button>}
        <p>Analysis payloads, raw provider errors, conversation text and arbitrary audit details are excluded from this inventory. Viewing or refreshing does not call a model, resume an agent or change source records.</p>
      </article>}
    </section>
  </div>;
}
