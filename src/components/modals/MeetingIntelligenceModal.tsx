import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ModalShell } from '../ui/ModalShell';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { meetingLink, meetingRequest, type MeetingPage, type MeetingDetail } from '../../api/meetingTranscripts';
import { getRISession, getRISessions, type RISessionSummary } from '../../api/riSessions';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import './MeetingIntelligenceModal.css';

export const MeetingIntelligenceModal:React.FC<{initialTab?:'queue'|'signals'|'upload';onClose:()=>void}>=({initialTab='queue',onClose})=>{
  const {currentProjectId,currentWorkspaceId,currentProject}=useAppStore();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [tab,setTab]=useState<string>(initialTab),[page,setPage]=useState<MeetingPage>(),[detail,setDetail]=useState<MeetingDetail>();
  const [cursor,setCursor]=useState<string>(),[selected,setSelected]=useState<string>();
  const [requirements,setRequirements]=useState<RISessionSummary[]>([]),[sessionId,setSessionId]=useState('');
  const [file,setFile]=useState<File>(),[consent,setConsent]=useState(false),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false),[error,setError]=useState('');
  const routeFingerprint=useRef('');
  const cardSeeds=useCardSeeds();
  const lastStatuses=useRef('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setLoading(true);
    try{
      if(!currentProjectId||!currentWorkspaceId)throw new Error('Select one authorized project first.');
      const result=await meetingRequest<MeetingPage>(currentProjectId,currentWorkspaceId,cursor?`?before=${encodeURIComponent(cursor)}`:'',{signal});
      const next=selected?await meetingRequest<MeetingDetail>(currentProjectId,currentWorkspaceId,`/${encodeURIComponent(selected)}`,{signal}):undefined;
      if(!signal.aborted&&isCurrent()){
        if(routeFingerprint.current!==result.model_route.fingerprint)setConsent(false);
        routeFingerprint.current=result.model_route.fingerprint;
        const statuses=JSON.stringify(result.transcripts.map(row=>[row.id,row.status,row.signal_count]));
        if(lastStatuses.current&&lastStatuses.current!==statuses)cardSeeds?.refresh();
        lastStatuses.current=statuses;
        setPage(result);setDetail(next);setError('');
      }
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Meeting data unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,cursor,selected,isCurrent,startRead]);
  useEffect(()=>{setDetail(undefined);void load();},[load]);
  useEffect(()=>{
    if(!page?.transcripts.some(row=>row.status==='queued'||row.status==='running')&&!detail?.status.match(/^(queued|running)$/))return;
    const timer=window.setInterval(()=>void load(),3000);return()=>window.clearInterval(timer);
  },[page,detail,load]);
  useEffect(()=>{
    let cancelled=false;
    if(currentProjectId&&currentWorkspaceId)getRISessions(currentProjectId,currentWorkspaceId).then(rows=>{if(!cancelled&&isCurrent())setRequirements(rows);}).catch(()=>{if(!cancelled&&isCurrent())setRequirements([]);});
    return()=>{cancelled=true;};
  },[currentProjectId,currentWorkspaceId,isCurrent]);
  const mutate=async(work:()=>Promise<void>)=>{
    if(!beginMutation())return;setBusy(true);setError('');
    try{await work();if(isCurrent()){setConsent(false);await load();}}
    catch(cause){if(isCurrent())setError(cause instanceof Error?cause.message:'Request failed. Refresh saved status before retrying.');}
    finally{endMutation();if(isCurrent())setBusy(false);}
  };
  const upload=()=>void mutate(async()=>{
    if(!file||!currentProjectId||!currentWorkspaceId)throw new Error('Select a text transcript and project.');
    if(file.size>131072)throw new Error('Transcript must be at most 128 KiB.');
    const content=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if(!isCurrent())return;
    const saved=await meetingRequest<MeetingDetail>(currentProjectId,currentWorkspaceId,'',{method:'POST',body:JSON.stringify({filename:file.name,content})});
    if(isCurrent()){setCursor(undefined);setSelected(saved.id);setTab('queue');setFile(undefined);}
  });
  const process=(id:string)=>void mutate(async()=>{
    if(!page||!consent||!currentProjectId||!currentWorkspaceId)throw new Error('Review and consent to the model route first.');
    await meetingRequest(currentProjectId,currentWorkspaceId,`/${encodeURIComponent(id)}/process`,{method:'POST',body:JSON.stringify({consent:true,route_fingerprint:page.model_route.fingerprint})});
  });
  if(!active)return null;
  return <section ref={dialogRef} tabIndex={-1} style={{position:'fixed',inset:0,zIndex:1000}} role="dialog" aria-modal="true" aria-label="Meeting intelligence" data-api-live-action="true">
    <ModalShell title="Meeting Intelligence" tabs={[{id:'queue',label:'Queue'},{id:'signals',label:'Extracted Signals'},{id:'upload',label:'Upload'}]} activeTab={tab} onTabChange={setTab} onClose={onClose}>
      <p>{currentProject}. Saved text transcripts only. Signals are proposals with source quotes, not approved requirements, compliance findings or source-system changes.</p>
      <p>No audio/video transcription, recording duration, attendance or Zoom/Teams connection is inferred.</p>
      {error&&<p role="alert">{error}</p>}{loading&&<p role="status">Loading saved meeting records...</p>}
      <button className="low-btn" onClick={()=>void load()} disabled={busy||loading}>Refresh saved status</button>
      {tab==='upload'?<div>
        <p>Upload UTF-8 .txt, .vtt or .srt. Maximum 128 KiB and 24,000 characters. Upload stores the transcript in this project's PostgreSQL records; it does not send it to a model.</p>
        <label>Text transcript <input type="file" accept=".txt,.vtt,.srt" disabled={busy} onChange={event=>setFile(event.target.files?.[0])}/></label>
        <button className="low-btn" disabled={busy||!file||!currentProjectId} onClick={upload}>Save transcript</button>
      </div>:<>
        {page&&<>
          <p>Model route: {page.model_route.host||'Not configured'} / {page.model_route.model||'Not configured'}. {page.model_route.ready?'Configured; successful extraction is not guaranteed.':'Extraction unavailable; saved uploads are retained.'}</p>
          <label><input type="checkbox" checked={consent} disabled={busy||!page.model_route.ready} onChange={event=>setConsent(event.target.checked)}/>I approve sending the selected transcript to this configured model for proposed signal extraction.</label>
          {!page.transcripts.length&&<p>No saved transcripts on this page.</p>}
          {page.transcripts.map(row=><div key={row.id} className="meeting-record">
            <button className="low-btn" disabled={busy} onClick={()=>{setSelected(row.id);setConsent(false);setTab('signals');}}>{row.filename}</button>
            <p>{row.status} · {row.characters} characters · {row.signal_count} proposed signals</p>
            {row.error&&<p role="alert">{row.error}</p>}
            {['uploaded','failed'].includes(row.status)&&<button className="low-btn" disabled={busy||!consent||!page.model_route.ready} onClick={()=>process(row.id)}>Extract proposals from {row.filename}</button>}
          </div>)}
          {cursor&&<button className="low-btn" disabled={busy} onClick={()=>{setCursor(undefined);setSelected(undefined);}}>First page</button>}
          {page.next_cursor&&<button className="low-btn" disabled={busy} onClick={()=>{setCursor(page.next_cursor!);setSelected(undefined);}}>Next page</button>}
        </>}
        {tab==='signals'&&(!detail?<p>Select a saved transcript to review its proposed signals.</p>:<div>
          <h3>{detail.filename}: {detail.status}</h3>
          {detail.status==='completed'&&!detail.signals.length&&<p>Extraction completed without proposed signals.</p>}
          <label>Existing project requirement <select value={sessionId} onChange={event=>setSessionId(event.target.value)} disabled={busy}>
            <option value="">Select a saved RI requirement</option>{requirements.map(row=><option key={row.id} value={row.id}>{row.title}</option>)}
          </select></label>
          <p>Links are references only; they do not edit or approve a requirement. Only requirements returned by this project's RI session inventory are offered.</p>
          {detail.signals.map(signal=><article key={signal.id} className="meeting-record">
            <h4>Proposed {signal.kind}</h4><p>{signal.summary}</p><blockquote style={{whiteSpace:'pre-wrap'}}>{signal.quote}</blockquote>
            <p>Source characters {signal.start}–{signal.end} (exclusive). Review the quote before relying on the interpretation.</p>
            <button className="low-btn" disabled={busy||!sessionId} onClick={()=>void mutate(async()=>{
              const session=await getRISession<RISessionSummary&{requirement:{id:string}}>(sessionId,currentProjectId!,currentWorkspaceId!);
              if(!isCurrent())return;
              await meetingLink(currentProjectId!,`/${detail.id}/signals/${signal.id}/links`,{method:'POST',body:JSON.stringify({requirement_id:session.requirement.id})});
            })}>Link proposed signal</button>
            {detail.links.filter(link=>link.signal_id===signal.id).map(link=><p key={link.id}>{link.title} <button className="low-btn" disabled={busy} onClick={()=>void mutate(async()=>{await meetingLink(currentProjectId!,`/${detail.id}/links/${link.id}`,{method:'DELETE'});})}>Unlink reference</button></p>)}
          </article>)}
        </div>)}
      </>}
    </ModalShell>
  </section>;
};
