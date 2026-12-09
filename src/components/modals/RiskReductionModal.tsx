import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { getRiskAssessments, getRiskHistory, type RiskProject, type RiskReview } from '../../api/riskAssessments';
import { getMitigationOutcomes, recordMitigationOutcome, type MitigationOutcome } from '../../api/riskReduction';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

export function RiskReductionModal({onClose,onOpenRegister}:{onClose:()=>void;onOpenRegister:()=>void}) {
  const fields=useId(), {currentProjectId, currentWorkspaceId}=useAppStore(), seeds=useCardSeeds();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [project,setProject]=useState<RiskProject|null>(null), [outcomes,setOutcomes]=useState<MitigationOutcome[]>([]);
  const [outcomeCursor,setOutcomeCursor]=useState<string|null>(null), [reviewOutcomeIds,setReviewOutcomeIds]=useState<string[]>([]);
  const [riskId,setRiskId]=useState(''), [history,setHistory]=useState<RiskReview[]>([]), [cursor,setCursor]=useState<string|null>(null);
  const [baseline,setBaseline]=useState(''), [action,setAction]=useState(''), [completed,setCompleted]=useState('');
  const [outcome,setOutcome]=useState(''), [observed,setObserved]=useState(''), [error,setError]=useState('');
  const [loading,setLoading]=useState(true), [saving,setSaving]=useState(false);
  const selected=useRef(riskId); selected.current=riskId;
  const attempt=useRef<{key:string;id:string}|null>(null);
  const load=useCallback(async()=>{
    if(!currentProjectId||!currentWorkspaceId||!isCurrent()){setLoading(false);return;}
    const signal=startRead();setLoading(true);setError('');setProject(null);setOutcomes([]);setOutcomeCursor(null);setReviewOutcomeIds([]);
    try{
      const [riskData,outcomeData]=await Promise.all([getRiskAssessments(currentProjectId,currentWorkspaceId,signal),
        getMitigationOutcomes(currentProjectId,currentWorkspaceId,signal)]);
      if(!signal.aborted&&isCurrent()) {setProject(riskData as RiskProject);setOutcomes(outcomeData.outcomes);setOutcomeCursor(outcomeData.next_cursor);setReviewOutcomeIds(outcomeData.review_outcome_ids);}
    }catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Risk outcomes are unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const loadOlder=async()=>{
    if(!currentProjectId||!currentWorkspaceId||!outcomeCursor||!isCurrent())return;
    const signal=startRead();setLoading(true);setError('');
    try{
      const page=await getMitigationOutcomes(currentProjectId,currentWorkspaceId,signal,outcomeCursor);
      if(!signal.aborted&&isCurrent()){
        if(page.outcomes.some(row=>outcomes.some(old=>old.id===row.id)))throw new Error('Outcome pages overlap. Refresh outcomes.');
        setOutcomes(old=>[...old,...page.outcomes]);setOutcomeCursor(page.next_cursor);setReviewOutcomeIds(page.review_outcome_ids);
      }
    }catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Older outcomes are unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  };
  const risk=project?.risks.find(row=>row.id===riskId)??null;
  const busy=loading||saving;
  const choose=async(id:string,before?:string)=>{
    if(!currentProjectId||!currentWorkspaceId||!isCurrent())return;
    if(!before){setRiskId(id);selected.current=id;setHistory([]);setBaseline('');setCursor(null);attempt.current=null;}
    if(!id)return;
    const signal=startRead();setLoading(true);setError('');
    try{
      const page=await getRiskHistory(currentProjectId,currentWorkspaceId,id,signal,before);
      if(!signal.aborted&&isCurrent()&&selected.current===id){
        if(before&&page.reviews.some(row=>history.some(old=>old.id===row.id)))throw new Error('Review pages overlap. Refresh the risk.');
        setHistory(old=>before?[...old,...page.reviews]:page.reviews);setCursor(page.next_cursor);
      }
    }catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Review history is unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  };
  const save=async()=>{
    if(!project||!risk?.review||!currentProjectId||!currentWorkspaceId||!beginMutation())return;
    setSaving(true);setError('');
    try{
      const fieldsValue={risk_id:risk.id,before_review_id:baseline,after_review_id:risk.review.id,
        action:action.trim(),action_completed_at:new Date(completed).toISOString(),outcome:outcome.trim(),outcome_observed_at:new Date(observed).toISOString()};
      const key=JSON.stringify(fieldsValue);if(!attempt.current||attempt.current.key!==key)attempt.current={key,id:crypto.randomUUID()};
      const id=await recordMitigationOutcome(currentProjectId,currentWorkspaceId,{...fieldsValue,request_id:attempt.current.id});
      if(!isCurrent())return;
      const signal=startRead(), result=await getMitigationOutcomes(currentProjectId,currentWorkspaceId,signal);
      if(signal.aborted||!isCurrent())return;
      const row=result.outcomes.find(entry=>entry.id===id);
      if(!row||row.risk_id!==risk.id||row.before_review_id!==baseline||row.after_review_id!==risk.review.id
        ||row.action!==fieldsValue.action||row.outcome!==fieldsValue.outcome
        ||Date.parse(row.action_completed_at)!==Date.parse(fieldsValue.action_completed_at)
        ||Date.parse(row.outcome_observed_at)!==Date.parse(fieldsValue.outcome_observed_at))throw new Error('Saved evidence could not be verified. Refresh before retrying.');
      setOutcomes(result.outcomes);setOutcomeCursor(result.next_cursor);setReviewOutcomeIds(result.review_outcome_ids);attempt.current=null;setAction('');setCompleted('');setOutcome('');setObserved('');setBaseline('');seeds?.refresh();
    }catch(reason){if(isCurrent())setError((reason instanceof Error?reason.message:'Outcome save failed.')+' Refresh to verify its outcome.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  const previousReview=history.filter(row=>risk?.review&&row.version<risk.review.version).sort((a,b)=>b.version-a.version)[0];
  const baselines=previousReview&&risk?.review&&previousReview.policy_id===risk.review.policy_id&&previousReview.source_was_linked
    &&previousReview.source_record_id===risk.source_record_id&&previousReview.owner_id===risk.owner_id?[previousReview]:[];
  const hasCurrentOutcome=!!risk?.review&&reviewOutcomeIds.includes(risk.review.id);
  if(!active)return null;
  return <div className="release-review-backdrop" data-api-live-action="true" onClick={()=>{if(!busy)onClose();}}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-label="Risk Reduction" tabIndex={-1} onClick={event=>event.stopPropagation()}><header><h2>Risk Reduction</h2><button type="button" onClick={onClose} disabled={busy}>Close</button></header>
      <p>Record a completed mitigation and its observed outcome between two reviews of the same source-linked risk. Review score changes are ordinal; they do not prove the action caused the change or establish overall risk reduction.</p>
      <button type="button" disabled={busy} onClick={onOpenRegister}>Open risk register</button>
      {!currentProjectId&&<p>Select a project. Different project risk policies are not combined.</p>}
      {currentProjectId&&<button type="button" disabled={busy} onClick={()=>void load()}>Refresh outcomes</button>}
      {loading&&<p role="status">Loading risk outcomes...</p>}{error&&<p role="alert">{error}</p>}
      {project&&<><h3>Recorded mitigation outcomes</h3>{outcomes.length===0&&<p>No mitigation outcomes have been recorded.</p>}
        {outcomes.map(row=><article key={row.id}><h4>{row.risk_title}</h4><p>{row.current?'Current':'Historical or stale'} / review scores {row.before_score??'N/A'} to {row.after_score??'N/A'}</p>
          <p>Action: {row.action} / completed {row.action_completed_at}</p><p>Observation: {row.outcome} / observed {row.outcome_observed_at}</p><p>Recorded by {row.recorded_by} / {row.created_at}</p></article>)}
        {outcomeCursor&&<button type="button" disabled={busy} onClick={()=>void loadOlder()}>Older outcomes</button>}
        <label htmlFor={`${fields}-risk`}>Source-linked risk</label><select id={`${fields}-risk`} disabled={busy} value={riskId} onChange={event=>void choose(event.target.value)}>
          <option value="">Choose a risk</option>{project.risks.filter(row=>row.source&&row.review_current&&row.review).map(row=><option key={row.id} value={row.id}>{row.title} / {row.source?.external_id}</option>)}
        </select>
        {risk&&<><p>Current review: {risk.review?.score} / {risk.review?.created_at}. Load earlier reviews under the same policy, owner and source.</p>
          {cursor&&<button type="button" disabled={busy} onClick={()=>void choose(risk.id,cursor)}>Older reviews</button>}
          {!risk.can_review&&<p>Only the active risk owner or an authorized manager can record an outcome.</p>}
          {hasCurrentOutcome&&<p>An outcome is already recorded for this review. Record a new risk review before adding another outcome.</p>}
          {risk.can_review&&!hasCurrentOutcome&&<form onSubmit={event=>{event.preventDefault();void save();}}>
            <label htmlFor={`${fields}-before`}>Earlier review</label><select id={`${fields}-before`} required disabled={busy} value={baseline} onChange={event=>setBaseline(event.target.value)}>
              <option value="">Choose an earlier review</option>{baselines.map(row=><option key={row.id} value={row.id}>{row.score} / {row.created_at}</option>)}
            </select>{baselines.length===0&&<p>No comparable earlier review is available.</p>}
            <label htmlFor={`${fields}-action`}>Completed mitigation</label><textarea id={`${fields}-action`} required maxLength={4000} disabled={busy} value={action} onChange={event=>setAction(event.target.value)}/>
            <label htmlFor={`${fields}-completed`}>Mitigation completed</label><input id={`${fields}-completed`} type="datetime-local" step="1" required disabled={busy} value={completed} onChange={event=>setCompleted(event.target.value)}/>
            <label htmlFor={`${fields}-outcome`}>Observed outcome</label><textarea id={`${fields}-outcome`} required maxLength={4000} disabled={busy} value={outcome} onChange={event=>setOutcome(event.target.value)}/>
            <label htmlFor={`${fields}-observed`}>Outcome observed</label><input id={`${fields}-observed`} type="datetime-local" step="1" required disabled={busy} value={observed} onChange={event=>setObserved(event.target.value)}/>
            <button type="submit" disabled={busy||!baseline||!action.trim()||!completed||!outcome.trim()||!observed}>Record mitigation outcome</button>
          </form>}
        </>}
      </>}
    </section>
  </div>;
}
