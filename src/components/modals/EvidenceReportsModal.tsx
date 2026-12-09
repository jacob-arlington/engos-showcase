import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createReport, getReport, getReports, getSchedules, reportPath, reportPDF, saveSchedule, setScheduleStatus,
  type ReportInventory, type ReportSchedule, type SavedReport, type ScheduleInventory } from '../../api/evidenceReports';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';
import './EvidenceReportsModal.css';

export type EvidenceReportMode = 'reports' | 'generate' | 'schedule';
const firstRun = () => {
  const date = new Date(Date.now()+3600000);
  return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);
};
export function EvidenceReportsModal({onClose, initialMode='reports', initialReportId}: {
  onClose: () => void; initialMode?: EvidenceReportMode; initialReportId?: string;
}) {
  const {currentProjectId,currentWorkspaceId} = useAppStore();
  const seeds=useCardSeeds(), field=useId();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [mode,setMode]=useState<EvidenceReportMode>(initialMode);
  const [inventory,setInventory]=useState<ReportInventory|null>(null);
  const [schedules,setSchedules]=useState<ScheduleInventory|null>(null);
  const [selected,setSelected]=useState<SavedReport|null>(null);
  const [loading,setLoading]=useState(true), [busy,setBusy]=useState(false), [error,setError]=useState(''), [notice,setNotice]=useState('');
  const [title,setTitle]=useState('Executive evidence summary'), [note,setNote]=useState('');
  const [cadence,setCadence]=useState<'daily'|'weekly'>('weekly'), [nextRun,setNextRun]=useState(firstRun);
  const [scheduleTarget,setScheduleTarget]=useState<ReportSchedule|null>(null);
  const requestId=useRef(crypto.randomUUID());
  const path=reportPath(currentProjectId,currentWorkspaceId);
  const reload=useCallback(async (before?:string) => {
    if (!isCurrent() || !path) return false;
    const signal=startRead(); setLoading(true); setError('');
    try {
      const [reports,savedSchedules]=await Promise.all([
        getReports(currentProjectId,currentWorkspaceId,signal,before),getSchedules(currentProjectId,currentWorkspaceId,signal)]);
      if (!isCurrent() || signal.aborted) return false;
      setInventory(previous=>before && previous ? {...reports,reports:[...previous.reports,...reports.reports]} : reports);
      setSchedules(savedSchedules);return true;
    } catch(reason) {
      if (isCurrent() && !signal.aborted) {setError(reason instanceof Error?reason.message:'Could not load report evidence.');setInventory(null);setSchedules(null);}
      return false;
    } finally {if (isCurrent() && !signal.aborted) setLoading(false);}
  },[currentProjectId,currentWorkspaceId,isCurrent,path,startRead]);
  const openReport=async(id:string) => {
    if (!isCurrent()) return;
    const signal=startRead();setSelected(null);setError('');setLoading(true);setMode('reports');
    try {
      const report=await getReport(currentProjectId,currentWorkspaceId,id,signal);
      if(isCurrent()&&!signal.aborted)setSelected(report);
    }catch(reason){if(isCurrent()&&!signal.aborted)setError(reason instanceof Error?reason.message:'Could not open saved report.');}
    finally{if(isCurrent()&&!signal.aborted)setLoading(false);}
  };
  useEffect(()=>{void reload().then(ok=>{if(ok&&initialReportId&&isCurrent())void openReport(initialReportId);});},[]);
  const download=async(report:SavedReport) => {
    const signal=startRead();
    const blob=await reportPDF(currentProjectId,currentWorkspaceId,report.id,signal);
    if(!isCurrent()||signal.aborted)return;
    const url=URL.createObjectURL(blob),anchor=document.createElement('a');
    anchor.href=url;anchor.download=`engos-report-${report.id}.pdf`;anchor.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  const generate=async(exportPDF:boolean) => {
    if(!beginMutation())return;
    setBusy(true);setError('');setNotice('');
    try {
      const report=await createReport(currentProjectId,currentWorkspaceId,{request_id:requestId.current,title,note});
      if(!isCurrent())return;
      requestId.current=crypto.randomUUID();setSelected(report);setMode('reports');
      setNotice('Snapshot saved. Its values will not change when source data changes.');seeds?.refresh();
      await reload();
      if(isCurrent()&&exportPDF)await download(report);
    }catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'Could not generate the report.');}
    finally{endMutation();if(isCurrent())setBusy(false);}
  };
  const exportSelected=async()=>{
    if(!selected||!beginMutation())return;
    setBusy(true);setError('');
    try{await download(selected);}catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'PDF export failed.');}
    finally{endMutation();if(isCurrent())setBusy(false);}
  };
  const copyLink=async()=>{
    if(!selected?.snapshot||!isCurrent())return;
    const query=new URLSearchParams({report:selected.id});
    if(!selected.project_id)query.set('workspace',selected.workspace_id);
    const link=`${window.location.origin}/#/insights${selected.project_id?'/'+encodeURIComponent(selected.project_id):''}?${query}`;
    try{await navigator.clipboard.writeText(link);if(isCurrent())setNotice('Private link copied. Opening it requires workspace membership and Insights access.');}
    catch{if(isCurrent())setError('Could not copy the private link.');}
  };
  const save=async()=>{
    if(!beginMutation())return;
    setBusy(true);setError('');setNotice('');
    try{
      const instant=new Date(nextRun);
      if(!Number.isFinite(instant.getTime()))throw new Error('Choose a valid first run.');
      await saveSchedule(currentProjectId,currentWorkspaceId,{title,note,cadence,next_run_at:instant.toISOString(),
        ...(scheduleTarget?{version:scheduleTarget.version}:{request_id:requestId.current})},scheduleTarget?.id);
      if(!isCurrent())return;
      requestId.current=crypto.randomUUID();setScheduleTarget(null);setNotice('Schedule saved. Reports stay inside EngOS; no email will be sent.');await reload();
    }catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'Could not save the schedule.');}
    finally{endMutation();if(isCurrent())setBusy(false);}
  };
  const toggle=async(row:ReportSchedule)=>{
    if(!beginMutation())return;
    setBusy(true);setError('');
    try{await setScheduleStatus(currentProjectId,currentWorkspaceId,row,row.status==='active'?'paused':'active');if(isCurrent())await reload();}
    catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'Could not update the schedule.');}
    finally{endMutation();if(isCurrent())setBusy(false);}
  };
  const chooseMode=(next:EvidenceReportMode)=>{
    setMode(next);setError('');setNotice('');setScheduleTarget(null);requestId.current=crypto.randomUUID();
  };
  if(!active)return null;
  return <div data-api-live-action="true" className="release-review-backdrop" onMouseDown={event=>{if(event.target===event.currentTarget)onClose();}}>
    <section ref={dialogRef} tabIndex={-1} className="release-review-dialog evidence-report-dialog" role="dialog" aria-modal="true" aria-label="Executive evidence reports" onClick={event=>event.stopPropagation()}>
      <header><h2>Executive evidence reports</h2><button onClick={onClose} aria-label="Close evidence reports">Close</button></header>
      <p>Save current measured evidence with its capture times, source definitions and missing-data reasons. Snapshots are private observations, not forecasts, approvals or a composite quality score.</p>
      {!path?<p role="status">Select a project or workspace first.</p>:<>
        <nav aria-label="Report tools"><button onClick={()=>chooseMode('reports')} disabled={busy}>Saved reports</button>{inventory?.can_manage&&<>
          <button onClick={()=>chooseMode('generate')} disabled={busy}>New snapshot</button><button onClick={()=>chooseMode('schedule')} disabled={busy}>Schedules</button></>}
          <button onClick={()=>void reload()} disabled={busy||loading}>Refresh reports</button></nav>
        {loading&&<p role="status">Loading saved report evidence...</p>}{busy&&<p role="status">Processing this report request...</p>}
        {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
        {inventory&&<p>{inventory.total} saved reports in this scope. Saved snapshots may differ from current source data.</p>}
        {inventory&&!inventory.can_manage&&<p>Your workspace role can read saved reports but cannot create or schedule them.</p>}
        {mode==='generate'&&inventory?.can_manage&&<form onSubmit={event=>{event.preventDefault();void generate(true);}}>
          <label htmlFor={`${field}-title`}>Report title<input id={`${field}-title`} value={title} maxLength={180} required onChange={event=>setTitle(event.target.value)} disabled={busy}/></label>
          <label htmlFor={`${field}-note`}>Author note (optional)<textarea id={`${field}-note`} value={note} maxLength={2000} onChange={event=>setNote(event.target.value)} disabled={busy}/></label>
          <button type="submit" disabled={busy||loading}>Save snapshot and download PDF</button><button type="button" onClick={()=>void generate(false)} disabled={busy||loading||!title.trim()}>Save snapshot only</button>
        </form>}
        {mode==='reports'&&inventory&&<>
          {!inventory.reports.length&&<p>No reports have been saved in this scope.</p>}
          <ul>{inventory.reports.map(row=><li key={row.id}><button disabled={busy||loading} onClick={()=>void openReport(row.id)}>
            Open {row.title}</button> - {row.scope_name} - {new Date(row.created_at).toLocaleString()} - {row.measured_sections}/{row.total_sections} measured sections</li>)}</ul>
          {inventory.next_cursor&&<button onClick={()=>void reload(inventory.next_cursor!)} disabled={busy||loading}>Load older reports</button>}
        </>}
        {mode==='reports'&&selected?.snapshot&&<article aria-label="Saved evidence snapshot">
          <h3>{selected.title}</h3><p>{selected.scope_name} - captured {new Date(selected.created_at).toLocaleString()} by {selected.snapshot.created_by_name}</p>
          <p>{selected.snapshot.measurement_limit}</p>{selected.snapshot.note&&<p className="review-notes">Author note: {selected.snapshot.note}</p>}
          <button onClick={()=>void exportSelected()} disabled={busy||loading}>Download PDF</button><button onClick={()=>void copyLink()} disabled={busy||loading}>Copy private report link</button>
          <p>{selected.measured_sections}/{selected.total_sections} measured sections. Unavailable sections are not zero.</p>
          {selected.snapshot.sections.map((section,index)=><section key={index} aria-label={section.title}>
            <h4>{section.title}: {section.value} {section.label}</h4><p>{section.description}</p>{section.reason&&<p>Availability: {section.reason}</p>}
            <dl>{section.details.map((item,i)=><div key={i}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl>
            {section.additional_details>0&&<p>{section.additional_details} source detail rows were omitted from this bounded snapshot.</p>}
            <details><summary>Source definition for {section.title}</summary>{Object.entries(section.provenance).map(([key,value])=><p key={key}>{key}: {value}</p>)}</details>
          </section>)}<p>Snapshot fingerprint: {selected.fingerprint}</p>
        </article>}
        {mode==='schedule'&&schedules&&<>
          <p>Schedules save new snapshots inside EngOS. They do not send email. Missed intervals are not backfilled; each report records its actual capture time.</p>
          {schedules.can_manage&&<form onSubmit={event=>{event.preventDefault();void save();}}>
            <h3>{scheduleTarget?'Edit schedule':'New schedule'}</h3>
            <label htmlFor={`${field}-schedule-title`}>Scheduled report title<input id={`${field}-schedule-title`} required maxLength={180} value={title} onChange={event=>setTitle(event.target.value)} disabled={busy}/></label>
            <label htmlFor={`${field}-schedule-note`}>Scheduled author note<textarea id={`${field}-schedule-note`} maxLength={2000} value={note} onChange={event=>setNote(event.target.value)} disabled={busy}/></label>
            <label htmlFor={`${field}-cadence`}>Repeat interval<select id={`${field}-cadence`} value={cadence} onChange={event=>setCadence(event.target.value as 'daily'|'weekly')} disabled={busy}><option value="daily">Every 24 hours</option><option value="weekly">Every 7 days</option></select></label>
            <label htmlFor={`${field}-first-run`}>First run (your local time)<input id={`${field}-first-run`} type="datetime-local" required value={nextRun} onChange={event=>setNextRun(event.target.value)} disabled={busy}/></label>
            <button type="submit" disabled={busy||loading}>Save report schedule</button>
          </form>}
          {schedules.truncated&&<p>Only the first 100 schedules are shown.</p>}
          {!schedules.schedules.length&&<p>No report schedules in this scope.</p>}
          {schedules.schedules.map(row=><article key={row.id}><h4>{row.title}</h4><p>{row.scope_name} - {row.status} - {row.cadence==='daily'?'Every 24 hours':'Every 7 days'} - next due {new Date(row.next_run_at).toLocaleString()}</p>
            {row.last_run_at&&<p>Last captured {new Date(row.last_run_at).toLocaleString()}</p>}{row.last_error&&<p role="status">{row.last_error==='owner_not_authorized'?'Paused: the schedule owner no longer has report permissions.':'The last capture failed; no partial report was saved.'}{row.retry_after?' Retry after '+new Date(row.retry_after).toLocaleString():''}</p>}
            {row.last_error==='owner_not_authorized'&&<p>Create a new schedule under an authorized owner.</p>}
            {schedules.can_manage&&<><button disabled={busy||loading||row.status==='paused'&&row.last_error==='owner_not_authorized'} onClick={()=>void toggle(row)}>{row.status==='active'?'Pause':'Resume'} {row.title}</button>
              <button disabled={busy||loading} onClick={()=>{setScheduleTarget(row);setTitle(row.title);setNote(row.note);setCadence(row.cadence);setNextRun(firstRun());}}>Edit {row.title}</button></>}
          </article>)}
        </>}
      </>}
    </section>
  </div>;
}
