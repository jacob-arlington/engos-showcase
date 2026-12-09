import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { getQualityHistory, getQualityScore, recordQualityEvaluation, saveQualityPolicy,
  type QualityDefinition, type QualityEvaluation, type QualityProject, type QualitySource, type QualityWorkspace } from '../../api/qualityScore';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

const labels:Record<QualitySource,string>={quality_trend:'JUnit test pass rate',test_coverage:'Measured line coverage'};
type Draft={weight:string;baseline:string;target:string;max_age_hours:string};
const empty=():Draft=>({weight:'',baseline:'',target:'',max_age_hours:''});
type Attempt={key:string;id:string};

export function QualityScoreModal({onClose}:{onClose:()=>void}){
  const id=useId();const {currentProjectId,currentWorkspaceId}=useAppStore();const seeds=useCardSeeds();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [data,setData]=useState<QualityProject|QualityWorkspace|null>(null);
  const [loading,setLoading]=useState(true),[saving,setSaving]=useState(false),[error,setError]=useState('');
  const [tab,setTab]=useState<'score'|'policy'|'history'>('score');
  const [name,setName]=useState(''),[rationale,setRationale]=useState(''),[low,setLow]=useState(''),[high,setHigh]=useState('');
  const [inputs,setInputs]=useState<Record<QualitySource,Draft>>({quality_trend:empty(),test_coverage:empty()});
  const [history,setHistory]=useState<QualityEvaluation[]>([]),[cursor,setCursor]=useState<string|null>(null),[historyLoaded,setHistoryLoaded]=useState(false);
  const attempt=useRef<Attempt|null>(null);
  const load=useCallback(async()=>{
    if(!isCurrent())return;const signal=startRead();setLoading(true);setData(null);setError('');setHistory([]);setHistoryLoaded(false);setCursor(null);
    try{
      const result=await getQualityScore(currentProjectId,currentWorkspaceId,signal);
      if(signal.aborted||!isCurrent())return;setData(result);
      if(result.project_id){
        const policy=(result as QualityProject).policy;setName(policy?.name??'');setRationale('');
        setLow(policy?String(policy.definition.low_max):'');setHigh(policy?String(policy.definition.high_min):'');
        setInputs(Object.fromEntries((['quality_trend','test_coverage'] as const).map(source=>{
          const row=policy?.definition.inputs.find(item=>item.source===source);
          return [source,row?{weight:String(row.weight),baseline:String(row.baseline),target:String(row.target),max_age_hours:String(row.max_age_hours)}:empty()];
        })) as Record<QualitySource,Draft>);
      }
    }catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Quality evidence is unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const project=currentProjectId&&data?.project_id===currentProjectId?data as QualityProject:null;
  const busy=loading||saving;
  const save=async()=>{
    if(!currentProjectId||!project?.can_manage||!beginMutation())return;
    setSaving(true);setError('');
    const definition:QualityDefinition={inputs:(['quality_trend','test_coverage'] as const).map(source=>({source,
      weight:Number(inputs[source].weight),baseline:Number(inputs[source].baseline),target:Number(inputs[source].target),max_age_hours:Number(inputs[source].max_age_hours)})),low_max:Number(low),high_min:Number(high)};
    try{await saveQualityPolicy(currentProjectId,project.workspace_id,project.policy?.version??0,name.trim(),rationale.trim(),definition);
      if(isCurrent()){seeds?.refresh();await load();}}
    catch(reason){if(isCurrent())setError((reason instanceof Error?reason.message:'Policy save failed.')+' Refresh to verify its outcome.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  const evaluate=async()=>{
    if(!currentProjectId||!project?.can_manage||!project.policy||!project.source_fingerprint||project.preview.score===null||!beginMutation())return;
    setSaving(true);setError('');const key=project.policy.id+':'+project.source_fingerprint;
    if(!attempt.current||attempt.current.key!==key)attempt.current={key,id:crypto.randomUUID()};
    try{await recordQualityEvaluation(currentProjectId,project.workspace_id,project.policy,project.source_fingerprint,attempt.current.id);
      if(isCurrent()){attempt.current=null;seeds?.refresh();await load();}}
    catch(reason){if(isCurrent())setError((reason instanceof Error?reason.message:'Evaluation failed.')+' Refresh to verify its outcome.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  const historyPage=async(before?:string)=>{
    if(!currentProjectId||!project||!isCurrent())return;const signal=startRead();setLoading(true);setError('');
    try{const result=await getQualityHistory(currentProjectId,project.workspace_id,signal,before);
      if(!signal.aborted&&isCurrent()){
        if(before&&result.evaluations.some(row=>history.some(old=>old.id===row.id)))throw new Error('History pages overlapped. Refresh before continuing.');
        setHistory(previous=>before?[...previous,...result.evaluations]:result.evaluations);setCursor(result.next_cursor);setHistoryLoaded(true);
      }}catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Quality history is unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  };
  if(!active)return null;
  return <div className="release-review-backdrop" data-api-live-action="true" onClick={()=>{if(!busy)onClose();}}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-title`} tabIndex={-1} onClick={event=>event.stopPropagation()}>
      <header><h2 id={`${id}-title`}>Quality Score</h2><button disabled={busy} onClick={onClose} aria-label="Close quality score">Close</button></header>
      <p>Uses the latest validated JUnit test run and measured-line coverage from one selected GitHub repository. Reports can come from different runs and do not establish whole-repository coverage, overall product quality, or release approval.</p>
      <button disabled={busy} onClick={()=>void load()}>Refresh quality evidence</button>
      {loading&&<p role="status">Loading quality evidence...</p>}{error&&<p role="alert">{error}</p>}
      {data&&!currentProjectId&&<p>{(data as QualityWorkspace).reason}</p>}
      {project&&<>
        <nav aria-label="Quality score sections"><button disabled={busy} aria-pressed={tab==='score'} onClick={()=>setTab('score')}>Score</button>
          <button disabled={busy} aria-pressed={tab==='policy'} onClick={()=>setTab('policy')}>Policy</button>
          <button disabled={busy} aria-pressed={tab==='history'} onClick={()=>{setTab('history');if(!historyLoaded)void historyPage();}}>History</button></nav>
        {project.policy?<p>Approved policy: {project.policy.name} / version {project.policy.version} / {project.policy.approved_by}.</p>:<p>No quality-scoring policy is approved. No sample score is substituted.</p>}
        {!project.can_manage&&<p>Only an authorized workspace governance manager can approve a policy or record an evaluation.</p>}
        {tab==='score'&&<><h3>Current evidence</h3><p>{project.reason||'Both required reports are available under the policy freshness limits.'}</p>
          {project.preview.inputs.map(row=><article key={row.source}><h4>{labels[row.source]}</h4><p>{row.value.toFixed(2)}% / weight {row.weight}% / normalized {row.normalized.toFixed(2)} / observed {row.observed_at}</p></article>)}
          {project.preview.missing.length>0&&<p>Unavailable: {project.preview.missing.map(source=>labels[source]).join(', ')}.</p>}
          <p>{project.latest&&!project.latest.stale?`Recorded score: ${project.latest.snapshot.score}/100 / ${project.latest.snapshot.band}`:'N/A: no current recorded evaluation.'}</p>
          <button disabled={busy||!project.can_manage||!project.policy||!project.source_fingerprint||project.preview.score===null} onClick={()=>void evaluate()}>Record current evaluation</button></>}
        {tab==='policy'&&<form onSubmit={event=>{event.preventDefault();void save();}}><h3>Approve a scoring policy</h3>
          <p>Set both weights to total 100%. Each baseline maps to 0 and each target maps to 100. Thresholds classify this configured score; they are not a universal quality grade.</p>
          <label htmlFor={`${id}-name`}>Policy name</label><input id={`${id}-name`} required maxLength={100} disabled={busy||!project.can_manage} value={name} onChange={event=>setName(event.target.value)}/>
          {(['quality_trend','test_coverage'] as const).map(source=><fieldset key={source}><legend>{labels[source]}</legend>
            {(['weight','baseline','target','max_age_hours'] as const).map(key=>{const label=key==='weight'?'Weight %':key==='baseline'?'Baseline %':key==='target'?'Target %':'Maximum age in hours';
              return <div key={key}><label htmlFor={`${id}-${source}-${key}`}>{labels[source]} {label}</label><input id={`${id}-${source}-${key}`} type="number" required
                min={key==='weight'||key==='max_age_hours'?1:0} max={key==='max_age_hours'?720:100} step={key==='baseline'||key==='target'?'any':1}
                disabled={busy||!project.can_manage} value={inputs[source][key]} onChange={event=>setInputs(previous=>({...previous,[source]:{...previous[source],[key]:event.target.value}}))}/></div>;})}</fieldset>)}
          <label htmlFor={`${id}-low`}>Maximum low score</label><input id={`${id}-low`} type="number" min={0} max={98} required disabled={busy||!project.can_manage} value={low} onChange={event=>setLow(event.target.value)}/>
          <label htmlFor={`${id}-high`}>Minimum high score</label><input id={`${id}-high`} type="number" min={2} max={100} required disabled={busy||!project.can_manage} value={high} onChange={event=>setHigh(event.target.value)}/>
          <label htmlFor={`${id}-rationale`}>Approval rationale</label><textarea id={`${id}-rationale`} required minLength={10} maxLength={2000} disabled={busy||!project.can_manage} value={rationale} onChange={event=>setRationale(event.target.value)}/>
          <button type="submit" disabled={busy||!project.can_manage}>Approve quality policy</button></form>}
        {tab==='history'&&<><h3>Recorded evaluations</h3>{historyLoaded&&!history.length&&<p>No evaluations have been recorded.</p>}
          {history.map(row=><article key={row.id}><h4>{row.created_at}</h4><p>{row.snapshot.score}/100 / {row.snapshot.band} / policy {row.policy.version} / {row.stale?'stale':'current'}</p><p>Recorded by {row.recorded_by}</p></article>)}
          {cursor&&<button disabled={busy} onClick={()=>void historyPage(cursor)}>Older evaluations</button>}</>}
      </>}
    </section>
  </div>;
}
