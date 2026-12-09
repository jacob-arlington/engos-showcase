import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useAppStore } from '../../store';
import { getGateOverrides, getOverrideJournal, getWaiverPolicies, requestGateOverride, saveWaiverPolicy, transitionGateOverride } from '../../api/gateOverrides';
import type { GateOverride, OverrideAction, OverrideInventory, WaiverRule } from '../../api/gateOverrides';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import './ReleaseReviewModal.css';

type Tab = 'requests'|'active'|'policy'|'history';
const futureDate=()=>{const d=new Date(Date.now()+30*60000);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);};
const label=(s:string)=>s.replaceAll('_',' ');
const actionLabels:Record<OverrideAction,string>={approve:'Approve waiver',reject:'Reject request',revoke:'Revoke waiver',cancel:'Cancel request'};
export function GateOverridesModal({onClose,initialTab='requests'}:{onClose:()=>void;initialTab?:Tab}) {
  const {currentProjectId,currentWorkspaceId,currentEnvironment}=useAppStore(),seeds=useCardSeeds(),field=useId();
  const {active,isCurrent,startRead,beginMutation,endMutation,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [tab,setTab]=useState<Tab>(initialTab),[data,setData]=useState<OverrideInventory|null>(null);
  const [loading,setLoading]=useState(true),[saving,setSaving]=useState(false),[error,setError]=useState('');
  const [name,setName]=useState(''),[policyReason,setPolicyReason]=useState(''),[rules,setRules]=useState<WaiverRule[]>([]);
  const [gate,setGate]=useState(''),[reviewer,setReviewer]=useState(''),[reference,setReference]=useState('');
  const [environment,setEnvironment]=useState<string>(currentEnvironment),[expiry,setExpiry]=useState(futureDate);
  const [rationale,setRationale]=useState(''),[controls,setControls]=useState(''),[notes,setNotes]=useState<Record<string,string>>({});
  const [journal,setJournal]=useState<Awaited<ReturnType<typeof getOverrideJournal>>|null>(null);
  const [history,setHistory]=useState<Awaited<ReturnType<typeof getWaiverPolicies>>|null>(null),[detailLoading,setDetailLoading]=useState(false);
  const detailRevision=useRef(0),requestId=useRef(crypto.randomUUID());
  const load=useCallback(async(after?:string)=>{
    if(!isCurrent())return;
    const signal=startRead();detailRevision.current++;setLoading(true);setData(null);setError('');setJournal(null);setHistory(null);
    try {
      const result=await getGateOverrides(currentProjectId,currentWorkspaceId,signal,after);
      if(signal.aborted||!isCurrent())return;
      setData(result);setName(result.policy?.name??'');setPolicyReason('');setRules(result.policy?.current?result.policy.rules:[]);
      setGate('');setReviewer('');setReference('');setRationale('');setControls('');setNotes({});setExpiry(futureDate());requestId.current=crypto.randomUUID();
    }catch(reason){if(!signal.aborted&&isCurrent())setError(reason instanceof Error?reason.message:'Waiver evidence is unavailable.');}
    finally{if(!signal.aborted&&isCurrent()){setLoading(false);setDetailLoading(false);}}
  },[currentProjectId,currentWorkspaceId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  if(!active)return null;
  const mutate=async(operation:()=>Promise<unknown>)=>{
    if(!data||!currentProjectId||!beginMutation())return;
    setSaving(true);setError('');detailRevision.current++;
    try{await operation();if(!isCurrent())return;seeds?.refresh();await load();}
    catch(reason){if(isCurrent())setError(reason instanceof Error?reason.message:'Outcome uncertain. Refresh saved records before submitting again.');}
    finally{endMutation();if(isCurrent())setSaving(false);}
  };
  const details=async(id?:string,before?:number)=>{
    if(!data||!currentProjectId||saving||loading)return;
    const revision=++detailRevision.current,signal=startRead();setJournal(null);setHistory(null);setDetailLoading(true);setError('');
    try{
      const result=id?await getOverrideJournal(currentProjectId,data.workspace_id,id,signal,before):await getWaiverPolicies(currentProjectId,data.workspace_id,signal,before);
      if(signal.aborted||!isCurrent()||revision!==detailRevision.current)return;
      if('events' in result)setJournal(result);else setHistory(result);
    }catch(reason){if(!signal.aborted&&isCurrent()&&revision===detailRevision.current)setError(reason instanceof Error?reason.message:'Saved history is unavailable.');}
    finally{if(!signal.aborted&&isCurrent()&&revision===detailRevision.current)setDetailLoading(false);}
  };
  const chooseTab=(next:Tab)=>{setTab(next);detailRevision.current++;setJournal(null);setHistory(null);setDetailLoading(false);if(next==='history')void details();};
  const candidate=data?.candidates.find(c=>c.gate_fingerprint===gate);
  const patchRule=(fingerprint:string,patch:Partial<WaiverRule>)=>setRules(previous=>previous.map(r=>r.gate_fingerprint===fingerprint?{...r,...patch}:r));
  const rows=data?.requests.filter(r=>tab!=='active'||r.effective_status==='active')??[];
  const raw=(r:GateOverride)=>r.snapshot?`${r.snapshot.name}: ${label(r.snapshot.status)}; ${r.snapshot.value??'N/A'} ${r.snapshot.unit==='percent'?'%':'count'} (threshold ${r.snapshot.operator==='at_least'?'>=':'<='} ${r.snapshot.threshold})`:'Original snapshot is unavailable; waiver cannot apply.';
  return <div className="release-review-backdrop" data-api-live-action="true" onMouseDown={e=>{if(e.target===e.currentTarget)onClose();}}>
    <section className="release-review-dialog gate-waivers-dialog" ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Gate waivers">
      <header><h2>Gate waivers</h2><button onClick={onClose} aria-label="Close gate waivers">Close</button></header>
      <p>Request a scoped exception under an explicit saved policy. Original failed or missing-data evidence stays visible. A waiver does not approve or execute a release.</p>
      <nav aria-label="Waiver sections">{([['requests','Saved requests'],['active','Active waivers'],['policy','Waiver policy'],['history','Policy history']] as const).map(([key,text])=><button key={key} aria-pressed={tab===key} disabled={saving||loading} onClick={()=>chooseTab(key)}>{text}</button>)}</nav>
      <button disabled={saving||loading} onClick={()=>void load()}>Refresh waivers</button>
      {loading&&<p role="status">Loading saved waivers...</p>}{error&&<p role="alert">{error}</p>}
      {data&&<>
        <p>{data.total} saved requests; {data.summary.active} active, current and unexpired. Snapshot as of {data.calculated_at}.</p><p>{data.limit}</p>
        {!currentProjectId&&<p>Workspace history is read-only. Select one project to request, review or configure waivers.</p>}
        {data.policy_reason&&<p role="status">{data.policy_reason}</p>}
        {(tab==='requests'||tab==='active')&&<>
          {tab==='requests'&&data.can_request&&<form onSubmit={e=>{e.preventDefault();if(!candidate||!currentProjectId||!data.policy)return;void mutate(()=>requestGateOverride(currentProjectId,data.workspace_id,{
            request_id:requestId.current,policy_version:data.policy!.version,gate_fingerprint:gate,source_fingerprint:candidate.snapshot.source_fingerprint,reviewer_id:reviewer,
            release_reference:reference,target_environment:environment,expires_at:new Date(expiry).toISOString(),rationale,compensating_controls:controls,
          }));}}>
            <h3>Request a waiver</h3>
            <label htmlFor={`${field}-gate`}>Eligible gate</label><select id={`${field}-gate`} value={gate} onChange={e=>{setGate(e.target.value);setReviewer('');}} required disabled={saving}><option value="">Choose current failed or missing-data evidence</option>{data.candidates.map(c=><option key={c.gate_fingerprint} value={c.gate_fingerprint}>{c.snapshot.name} / {label(c.snapshot.status)} / {c.snapshot.value??'N/A'}</option>)}</select>
            {candidate&&<p>Maximum {candidate.rule.max_hours} hours. Raw {label(candidate.snapshot.status)} evidence remains unchanged.</p>}
            <label htmlFor={`${field}-reviewer`}>Independent reviewer</label><select id={`${field}-reviewer`} value={reviewer} onChange={e=>setReviewer(e.target.value)} required disabled={saving}><option value="">Choose a different authorized member</option>{data.members.filter(m=>candidate?.reviewer_ids.includes(m.id)).map(m=><option key={m.id} value={m.id}>{m.name} / {m.role}</option>)}</select>
            {candidate&&!candidate.reviewer_ids.length&&<p>An independent member with an explicitly allowed reviewer role is required.</p>}
            <label>Exact release reference<input value={reference} onChange={e=>setReference(e.target.value)} required maxLength={180} disabled={saving}/></label>
            <label>Target environment<input value={environment} onChange={e=>setEnvironment(e.target.value)} required maxLength={120} disabled={saving}/></label>
            <label>Expires at<input type="datetime-local" value={expiry} onChange={e=>setExpiry(e.target.value)} required disabled={saving}/></label>
            <label>Waiver rationale<textarea value={rationale} onChange={e=>setRationale(e.target.value)} required minLength={10} maxLength={2000} disabled={saving}/></label>
            <label>Compensating controls<textarea value={controls} onChange={e=>setControls(e.target.value)} required minLength={10} maxLength={2000} disabled={saving}/></label>
            <button disabled={saving||!gate||!reviewer||!reference.trim()||!environment.trim()||rationale.trim().length<10||controls.trim().length<10}>Request independent waiver review</button>
          </form>}
          {!rows.length&&<p>No {tab==='active'?'active waivers on this page':'saved waiver requests in this scope'}.</p>}
          {rows.map(row=><article key={row.id} aria-label={`Waiver ${row.id}`}>
            <h3>{row.project_name} / {row.release_reference} / {row.target_environment}</h3>
            <p>Raw gate: {raw(row)}</p><p>Effective state: {label(row.effective_status)}. Saved decision: {row.status}. Version {row.version}.</p>
            <p>Requester: {row.requester_name}; independent reviewer: {row.reviewer_name}; expires {row.expires_at}.</p>
            <p className="review-notes">Rationale: {row.rationale}</p><p className="review-notes">Compensating controls: {row.compensating_controls}</p>
            <p>Policy version {row.policy_version}; gate {row.gate_fingerprint}; original source {row.source_fingerprint}.</p>
            {row.actions.length>0&&<><label>Decision note for {row.id}<textarea value={notes[row.id]??''} onChange={e=>setNotes(previous=>({...previous,[row.id]:e.target.value}))} required maxLength={2000} disabled={saving}/></label>
              {row.actions.map(action=><button key={action} disabled={saving||!notes[row.id]?.trim()} onClick={()=>void mutate(()=>transitionGateOverride(currentProjectId!,data.workspace_id,row,action,notes[row.id]))}>{actionLabels[action]}</button>)}</>}
            {currentProjectId&&<button disabled={saving||detailLoading} onClick={()=>void details(row.id)}>Decision history for {row.id}</button>}
            {journal?.override_id===row.id&&<><h4>Saved decision journal</h4>{journal.events.map(e=><p className="review-notes" key={e.version}>Version {e.version}: {e.action} by {e.actor_name} at {e.created_at}. {e.note}</p>)}{journal.next_before_version&&<button disabled={saving||detailLoading} onClick={()=>void details(row.id,journal.next_before_version!)}>Earlier decisions</button>}</>}
          </article>)}
          {data.next_cursor&&<button disabled={saving||loading} onClick={()=>void load(data.next_cursor!)}>Next requests page</button>}
        </>}
        {tab==='policy'&&<>
          {data.policy&&<p>Saved policy: {data.policy.name}, version {data.policy.version}, approved by {data.policy.approved_by_name}. {data.policy.current?'Current.':data.policy.reason}</p>}
          {!data.can_manage&&<p>Your actual workspace membership does not permit editing waiver policy.</p>}
          {data.can_manage&&<form onSubmit={e=>{e.preventDefault();void mutate(()=>saveWaiverPolicy(currentProjectId!,data.workspace_id,{expected_version:data.policy?.version??0,gate_policy_fingerprint:data.gate_policy_fingerprint!,name,rationale:policyReason,rules}));}}>
            <h3>Save an explicit waiver policy</h3><p>Nothing is eligible by default. Saving a new version invalidates older waivers. Disable all gates to remove waiver authority.</p>
            <label>Policy name<input value={name} onChange={e=>setName(e.target.value)} required maxLength={100} disabled={saving}/></label>
            {data.gate_options.map(g=>{const rule=rules.find(r=>r.gate_fingerprint===g.gate_fingerprint);return <fieldset key={g.gate_fingerprint} disabled={saving}>
              <legend>{g.policy.name} / {g.policy.source} / {g.policy.operator} {g.policy.threshold}</legend>
              <label><input type="checkbox" checked={!!rule} onChange={e=>setRules(previous=>e.target.checked?[...previous,{gate_fingerprint:g.gate_fingerprint,max_hours:24,statuses:['failed'],reviewer_roles:[]}]:previous.filter(r=>r.gate_fingerprint!==g.gate_fingerprint))}/>Allow scoped review for {g.policy.name}</label>
              {rule&&<><label>Maximum hours for {g.policy.name}<input type="number" min={1} max={168} step={1} value={rule.max_hours} onChange={e=>patchRule(g.gate_fingerprint,{max_hours:Number(e.target.value)})} required/></label>
                {(['failed','needs_data'] as const).map(status=><label key={status}><input type="checkbox" checked={rule.statuses.includes(status)} onChange={e=>patchRule(g.gate_fingerprint,{statuses:e.target.checked?[...rule.statuses,status]:rule.statuses.filter(s=>s!==status)})}/>Allow {label(status)} for {g.policy.name}</label>)}
                <p>Explicit reviewer roles</p>{data.reviewer_role_options.map(role=><label key={role}><input type="checkbox" checked={rule.reviewer_roles.includes(role)} onChange={e=>patchRule(g.gate_fingerprint,{reviewer_roles:e.target.checked?[...rule.reviewer_roles,role]:rule.reviewer_roles.filter(r=>r!==role)})}/>{role} for {g.policy.name}</label>)}
              </>}
            </fieldset>;})}
            {!data.gate_options.length&&<p>Configure the underlying release gates in Project Settings before enabling any rule.</p>}
            <label>Policy rationale<textarea value={policyReason} onChange={e=>setPolicyReason(e.target.value)} required minLength={10} maxLength={2000} disabled={saving}/></label>
            <button disabled={saving||!name.trim()||policyReason.trim().length<10||rules.some(r=>!r.statuses.length||!r.reviewer_roles.length||!Number.isInteger(r.max_hours)||r.max_hours<1||r.max_hours>168)}>Save new waiver policy version</button>
          </form>}
        </>}
        {tab==='history'&&<>
          {!currentProjectId&&<p>Select one project to view immutable policy versions.</p>}
          {history?.policies.length===0&&<p>No saved waiver policy versions.</p>}
          {history?.policies.map(p=><article key={p.id}><h3>{p.name} / version {p.version}</h3><p>{p.rationale}</p><p>Approved by {p.approved_by_name} at {p.created_at}. {p.current?'Current':p.reason}</p>
            {!p.rules.length&&<p>No gates eligible under this version.</p>}{p.rules.map(r=><p key={r.gate_fingerprint}>Gate {r.gate_fingerprint}: {r.statuses.map(label).join(', ')}, maximum {r.max_hours} hours; reviewers {r.reviewer_roles.join(', ')}.</p>)}
            {p.gates_snapshot.map((g,i)=><p key={i}>Archived threshold: {g.name} / {g.source} / {g.operator} {g.threshold}.</p>)}
          </article>)}
          {history?.next_before_version&&<button disabled={saving||detailLoading} onClick={()=>void details(undefined,history.next_before_version!)}>Earlier policy versions</button>}
        </>}
        {detailLoading&&<p role="status">Loading saved history...</p>}
      </>}
    </section>
  </div>;
}
