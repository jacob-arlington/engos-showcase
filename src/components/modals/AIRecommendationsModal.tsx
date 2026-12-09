import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { generateSprintRecommendations, getRecommendations, reviewRecommendation, type Decision, type RecommendationInventory } from '../../api/aiRecommendations';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

export function AIRecommendationsModal({onClose}:{onClose:()=>void}) {
  const fields=useId(), {currentProjectId,currentWorkspaceId,canAccessView}=useAppStore(), seeds=useCardSeeds();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [inventory,setInventory]=useState<RecommendationInventory|null>(null), [selected,setSelected]=useState('');
  const [decision,setDecision]=useState<Decision['decision']>('accepted'), [note,setNote]=useState('');
  const [loading,setLoading]=useState(false), [saving,setSaving]=useState(false), [error,setError]=useState('');
  const attempt=useRef<{key:string;id:string}|null>(null);
  const load=useCallback(async()=>{
    if(!currentProjectId||!currentWorkspaceId||!isCurrent())return;
    const signal=startRead();setLoading(true);setError('');setInventory(null);setSelected('');
    try{const data=await getRecommendations(currentProjectId,currentWorkspaceId,signal);if(!signal.aborted&&isCurrent())setInventory(data);}
    catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Recommendations are unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const item=inventory?.recommendations.find(row=>row.id===selected);
  const generate=async()=>{
    if(!currentProjectId||!currentWorkspaceId||!beginMutation())return;
    setSaving(true);setError('');
    try{await generateSprintRecommendations(currentProjectId,currentWorkspaceId);if(isCurrent()){await load();seeds?.refresh();}}
    catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'Sprint analysis failed.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  const save=async()=>{
    if(!item||!currentProjectId||!currentWorkspaceId||!note.trim()||!beginMutation())return;
    setSaving(true);setError('');
    try{
      const values={expected_version:item.version,decision,rationale:note.trim()};
      const key=JSON.stringify([item.id,values]);if(!attempt.current||attempt.current.key!==key)attempt.current={key,id:crypto.randomUUID()};
      await reviewRecommendation(currentProjectId,currentWorkspaceId,item.id,{...values,request_id:attempt.current.id});
      if(!isCurrent())return;
      const signal=startRead(), data=await getRecommendations(currentProjectId,currentWorkspaceId,signal);
      if(signal.aborted||!isCurrent())return;
      const saved=data.recommendations.find(row=>row.id===item.id);
      if(!saved||saved.version!==item.version+1||saved.status!==decision||!saved.reviews.some(row=>row.version===saved.version&&row.decision===decision&&row.rationale===values.rationale))
        throw new Error('The saved review could not be verified.');
      setInventory(data);setSelected('');setNote('');attempt.current=null;seeds?.refresh();
    }catch(reason){if(isCurrent())setError((reason instanceof Error?reason.message:'Review failed.')+' Refresh to verify its outcome.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  const busy=loading||saving;
  if(!active)return null;
  return <div className="release-review-backdrop" data-api-live-action="true" onClick={()=>{if(!busy)onClose();}}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-label="AI Recommendations" tabIndex={-1} onClick={event=>event.stopPropagation()}>
      <header><h2>AI Recommendations</h2><button type="button" onClick={onClose} disabled={busy}>Close</button></header>
      <p>Review suggestions from RI conflicts and model-selected sprint review actions. A review records your decision in EngOS; it does not change other systems or prove an efficiency gain.</p>
      {!currentProjectId&&<p>Select a project to review its suggestions.</p>}
      {currentProjectId&&<button type="button" disabled={busy} onClick={()=>void load()}>Refresh recommendations</button>}
      {currentProjectId&&inventory?.can_review&&<button type="button" disabled={busy} onClick={()=>void generate()}>Analyze sprint evidence</button>}
      {loading&&<p role="status">Loading recommendations...</p>}{error&&<p role="alert">{error}</p>}
      {inventory&&<><p>{inventory.summary.current_active} current active / {inventory.summary.stale_active} active with changed or unavailable source</p>
        {inventory.recommendations.length===0&&<p>No recommendations are recorded yet. Analyze sprint evidence or run a requirement analysis to find suggestions.</p>}
        {inventory.recommendations.map(row=><article key={row.id}>
          <h3>{row.source_type==='sprint'?'Sprint evidence':row.requirement_title||'Source unavailable'}</h3>
          {row.source_current&&row.source_type==='sprint'&&<><p>Model-selected action from current Jira, Azure DevOps, or GitHub Projects sprint evidence.</p><p>{row.sprint_source?.snapshot.coverage?.value}</p></>}
          {row.source_current&&row.source_type==='requirement'&&<><p>Requirement: {row.requirement_description}</p><p>Conflict: {row.conflict_summary}</p>
            {row.related_requirement?<p>Related requirement: {row.related_requirement.title} / {row.related_requirement.description}</p>:<p>The model did not link a related requirement.</p>}</>}
          <p>Suggestion: {row.suggestion}</p>
          <p>{row.status} / {row.source_current?'Source inputs match the analysis':'Source inputs changed or are unavailable'}</p>
          {row.session_id&&canAccessView('intelligence')&&<button type="button" disabled={busy} onClick={()=>{const store=useAppStore.getState();store.setRiSessionId(row.session_id!);store.setView('intelligence');onClose();}}>Open source requirement</button>}
          {row.reviews.map(review=><p key={review.version}>{review.decision}: {review.rationale} / {review.reviewer} / {review.created_at}</p>)}
          {inventory.can_review&&['proposed','accepted'].includes(row.status)&&<button type="button" disabled={busy} onClick={()=>{setSelected(row.id);setDecision(row.status==='accepted'?(row.source_current?'implemented':'rejected'):(row.source_current?'accepted':'rejected'));setNote('');attempt.current=null;}}>Review suggestion</button>}
        </article>)}
        {!inventory.can_review&&inventory.recommendations.length>0&&<p>An authorized workspace reviewer can record decisions.</p>}
        {item&&inventory.can_review&&<form onSubmit={event=>{event.preventDefault();void save();}}>
          <h3>Review selected suggestion</h3><p>{item.suggestion}</p>
          <label htmlFor={`${fields}-decision`}>Decision</label><select id={`${fields}-decision`} value={decision} disabled={busy} onChange={event=>setDecision(event.target.value as Decision['decision'])}>
            {item.status==='proposed'&&item.source_current&&<option value="accepted">Accept</option>}
            {item.status==='accepted'&&item.source_current&&<option value="implemented">Record implementation</option>}
            <option value="rejected">Reject</option>
          </select>
          <label htmlFor={`${fields}-note`}>Review note or implementation evidence</label><textarea id={`${fields}-note`} required maxLength={4000} disabled={busy} value={note} onChange={event=>setNote(event.target.value)}/>
          <button type="submit" disabled={busy||!note.trim()}>Save review</button>
        </form>}
      </>}
    </section>
  </div>;
}
