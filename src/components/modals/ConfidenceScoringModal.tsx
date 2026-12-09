import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { confidenceDimensions, emptyWeights, getConfidence, getConfidenceHistory, recordConfidenceEvaluation, saveConfidenceRubric, type ConfidenceData, type ConfidenceEvaluation, type Dimension, type RubricWeights } from '../../api/confidence';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

export function ConfidenceScoringModal({initialTab='scores',onClose}:{initialTab?:'scores'|'trends'|'configure';onClose:()=>void}) {
  const fields=useId();const {currentProjectId,currentWorkspaceId}=useAppStore();const seeds=useCardSeeds();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [tab,setTab]=useState(initialTab);const [data,setData]=useState<ConfidenceData|null>(null);
  const [loading,setLoading]=useState(true);const [saving,setSaving]=useState(false);const [error,setError]=useState('');
  const [name,setName]=useState('');const [rationale,setRationale]=useState('');const [weights,setWeights]=useState<RubricWeights>(emptyWeights);
  const [history,setHistory]=useState<ConfidenceEvaluation[]>([]);const [cursor,setCursor]=useState<string|null>(null);const [historyLoaded,setHistoryLoaded]=useState(false);
  const requestId=useRef(crypto.randomUUID());
  const currentTab=useRef(tab);currentTab.current=tab;
  const load=useCallback(async()=>{
    if(!isCurrent())return;const signal=startRead();setLoading(true);setData(null);setHistory([]);setHistoryLoaded(false);setCursor(null);setError('');
    try{const result=await getConfidence(currentProjectId,currentWorkspaceId,signal);
      const records=currentTab.current==='trends'&&currentProjectId?await getConfidenceHistory(currentProjectId,result.workspace_id,signal):null;
      if(!signal.aborted&&isCurrent()){
      setData(result);setWeights(result.rubric?.definition.weights??emptyWeights());setName(result.rubric?.name??'');setRationale('');requestId.current=crypto.randomUUID();
      if(records){setHistory(records.evaluations);setCursor(records.next_cursor);setHistoryLoaded(true);}
    }}catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Confidence evidence unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const busy=loading||saving;
  const historyPage=async(before?:string)=>{
    if(!currentProjectId||!data||!isCurrent())return;const signal=startRead();setLoading(true);setError('');
    try{const result=await getConfidenceHistory(currentProjectId,data.workspace_id,signal,before);if(!signal.aborted&&isCurrent()){
      setHistory(previous=>before?[...previous,...result.evaluations]:result.evaluations);setCursor(result.next_cursor);setHistoryLoaded(true);
    }}catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'History unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  };
  const save=async(configure:boolean)=>{
    if(!currentProjectId||!data?.can_manage||!beginMutation())return;setSaving(true);setError('');
    try{
      if(configure)await saveConfidenceRubric(currentProjectId,data.workspace_id,data.rubric?.version??0,name,rationale,weights);
      else if(data.rubric&&data.source_fingerprint)await recordConfidenceEvaluation(currentProjectId,data.workspace_id,data.rubric,data.source_fingerprint,requestId.current);
      if(isCurrent()){seeds?.refresh();await load();}
    }catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'Save failed. Refresh to verify its outcome.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  if(!active)return null;
  const total=Object.values(weights).reduce((a,b)=>a+b,0);
  return <div data-api-live-action="true" className="release-review-backdrop" onClick={()=>{if(!busy)onClose();}}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-labelledby={`${fields}-title`} tabIndex={-1} onClick={event=>event.stopPropagation()} onKeyDown={event=>{if(event.key==='Escape'&&!busy)onClose();}}>
      <header><h2 id={`${fields}-title`}>Confidence Scoring</h2><button disabled={busy} onClick={onClose} aria-label="Close confidence scoring">Close</button></header>
      <p>Versioned project evidence-coverage rubrics and saved observations. A score is not a calibrated confidence probability, quality verdict, security sign-off, test execution result or release authorization.</p>
      <nav aria-label="Confidence sections">{([['scores','Scores'],['trends','Recorded evaluations'],['configure','Configure rubric']] as const).map(([key,label])=><button key={key} disabled={busy} aria-pressed={tab===key} onClick={()=>{setTab(key);if(key==='trends'&&currentProjectId)void historyPage();}}>{label}</button>)}</nav>
      <button disabled={busy} onClick={()=>void load()}>Refresh confidence evidence</button>
      {loading&&<p role="status">Loading confidence evidence...</p>}{error&&<p role="alert">{error}</p>}
      {data&&!currentProjectId&&<p>{data.reason}</p>}
      {data&&currentProjectId&&<>
        {data.rubric?<p>Approved rubric: {data.rubric.name} / version {data.rubric.version}. {data.rubric.approved_by_name} / {data.rubric.created_at}. Missing-data policy: all positively weighted inputs are required; unavailable inputs are never renormalized away.</p>:<p>No project rubric has been approved. No sample score or sprint trend is substituted.</p>}
        {!data.can_manage&&<p>Your actual workspace role can read evidence but cannot approve rubrics or record evaluations.</p>}
        {tab==='scores'&&<>
          <h3>Latest saved evaluation</h3>
          {data.latest?<article><p>{data.latest.stale||data.latest.snapshot.score===null?'N/A':`${data.latest.snapshot.score}/100`} / {data.latest.stale?'Stale evidence or superseded rubric':'Current source fingerprint'} / rubric version {data.latest.rubric.version}</p>
            {data.latest.stale&&<p>Historical observed score: {data.latest.snapshot.score===null?'N/A':`${data.latest.snapshot.score}/100`}. This value does not describe current evidence.</p>}
            <p>{data.latest.snapshot.reason}</p><p>Recorded by {data.latest.recorded_by_name} / {data.latest.created_at}</p></article>:<p>No evaluation has been recorded.</p>}
          <h3>Current input preview</h3><p>{data.preview?.score===null?'N/A':`${data.preview?.score}/100`} / preview only, not saved. {data.preview?.reason}</p>
          {data.preview?.inputs.map(input=><article key={input.key}><h4>{input.label}</h4><p>{input.percent===null?'N/A':`${input.numerator}/${input.denominator} (${input.percent}%)`} / approved weight {data.rubric?.definition.weights[input.key]??'Not configured'}</p>{input.reason&&<p>{input.reason}</p>}</article>)}
          {data.can_manage&&<button disabled={busy||!data.rubric} onClick={()=>void save(false)}>Record current evaluation</button>}
        </>}
        {tab==='trends'&&<><h3>Recorded evaluation history</h3><p>Observed evaluations retain their rubric version and input counts. They are not synthetic sprint comparisons.</p>
          {historyLoaded&&history.length===0&&<p>No evaluations have been recorded in this project.</p>}
          {history.map(row=><article key={row.id}><h4>Rubric version {row.rubric.version} / {row.created_at}</h4><p>{row.snapshot.score===null?'N/A':`${row.snapshot.score}/100`} / {row.stale?'Historical: source or rubric changed':'Current source fingerprint'}</p><p>{row.snapshot.reason}</p><p>{row.recorded_by_name} / {row.rubric.name}</p>
            {row.snapshot.inputs.map(input=><p key={input.key}>{input.label}: {input.percent===null?'N/A':`${input.numerator}/${input.denominator}`} / weight {row.rubric.definition.weights[input.key]}</p>)}</article>)}
          {cursor&&<button disabled={busy} onClick={()=>void historyPage(cursor)}>Older evaluations</button>}
        </>}
        {tab==='configure'&&<form onSubmit={event=>{event.preventDefault();void save(true);}}>
          <h3>Approve a new rubric version</h3><p>Existing versions and evaluations remain immutable. Zero-weight dimensions are explicitly excluded; positive weights require measured evidence. Security-review and compliance inputs are unavailable until their source inventories are integrated.</p>
          <label htmlFor={`${fields}-name`}>Rubric name</label><input id={`${fields}-name`} required maxLength={100} value={name} disabled={busy||!data.can_manage} onChange={event=>setName(event.target.value)}/>
          {(Object.keys(confidenceDimensions) as Dimension[]).map(key=><div key={key}><label htmlFor={`${fields}-${key}`}>{confidenceDimensions[key]} weight</label><input id={`${fields}-${key}`} type="number" min={0} max={100} step={1} required value={weights[key]} disabled={busy||!data.can_manage} onChange={event=>setWeights(previous=>({...previous,[key]:Number(event.target.value)}))}/></div>)}
          <p>Total weight: {total}/100</p><label htmlFor={`${fields}-rationale`}>Rubric approval rationale</label><textarea id={`${fields}-rationale`} required minLength={10} maxLength={2000} value={rationale} disabled={busy||!data.can_manage} onChange={event=>setRationale(event.target.value)}/>
          <button type="submit" disabled={busy||!data.can_manage||total!==100||!name.trim()||rationale.trim().length<10}>Approve rubric version</button>
        </form>}
      </>}
    </section>
  </div>;
}
