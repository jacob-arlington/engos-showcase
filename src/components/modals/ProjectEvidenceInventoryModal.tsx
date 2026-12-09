import {useCallback, useEffect, useState} from 'react';
import {apiRequest} from '../../api/client';
import type {ProjectEvidenceSnapshot} from '../../api/integrations';
import {useScopedDialog} from '../../hooks/useScopedDialog';
import {useAppStore} from '../../store';
import {ModalShell} from '../ui/ModalShell';

export function ProjectEvidenceInventoryModal({onClose}:{onClose:()=>void}) {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [snapshot,setSnapshot]=useState<ProjectEvidenceSnapshot>();
  const [providerPage,setProviderPage]=useState(0);
  const [uploadCursors,setUploadCursors]=useState<string[]>([]);
  const before=uploadCursors.at(-1);
  const [loading,setLoading]=useState(false),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setSnapshot(undefined);setError('');
    if(!currentProjectId || !currentWorkspaceId){setLoading(false);return;}
    setLoading(true);
    try{
      const query=before?`?before=${encodeURIComponent(before)}`:'';
      const data=await apiRequest<ProjectEvidenceSnapshot>(`/projects/${encodeURIComponent(currentProjectId)}/evidence${query}`,{signal,cache:'no-store'});
      if(data.project_id!==currentProjectId||data.workspace_id!==currentWorkspaceId||typeof data.artifacts_truncated!=='boolean'
        ||(data.retry_after_seconds!==null&&(!Number.isInteger(data.retry_after_seconds)||data.retry_after_seconds<1||data.retry_after_seconds>60))
        ||!Array.isArray(data.artifacts)||!Array.isArray(data.provider_evidence)||!Array.isArray(data.provider_inventories)
        ||data.artifacts.length>100||(data.artifacts_truncated?(typeof data.artifact_next_cursor!=='string'||data.artifact_next_cursor!==data.artifacts.at(-1)?.id||data.artifact_next_cursor===before):data.artifact_next_cursor!==null)
        ||new Set(data.artifacts.map(item=>item.id)).size!==data.artifacts.length
        ||data.artifacts.some(item=>typeof item.id!=='string'||typeof item.filename!=='string'||typeof item.format!=='string'||(item.links!==undefined&&!Array.isArray(item.links)))
        ||data.provider_evidence.some(item=>typeof item.id!=='string'||typeof item.title!=='string'||typeof item.resource_name!=='string'||typeof item.evidence_kind!=='string'||!['current','stale'].includes(item.status)||!Array.isArray(item.links))
        ||data.provider_inventories.some(item=>typeof item.resource_name!=='string'||typeof item.provider!=='string'||typeof item.evidence_kind!=='string'||!['current','unavailable'].includes(item.status)||!Number.isSafeInteger(item.record_count)||item.record_count<0||(item.reason!==null&&typeof item.reason!=='string')))
        throw new Error('Evidence inventory did not match the selected project.');
      if(!signal.aborted&&isCurrent())setSnapshot(data);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Evidence inventory is unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,before,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  useEffect(()=>{if(!snapshot?.retry_after_seconds)return;const timer=setTimeout(()=>void load(),snapshot.retry_after_seconds*1000);return()=>clearTimeout(timer);},[snapshot,load]);
  if(!active)return null;
  const providerCount=snapshot?.provider_evidence.length??0;
  const page=Math.min(providerPage,Math.max(0,Math.ceil(providerCount/100)-1));
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Project evidence inventory" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Project evidence inventory" tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId?currentProject:'All workspace projects'}</p>
      <p>Read-only saved uploads and selected provider evidence. An unavailable source is not evidence that it contains zero records; these records do not by themselves prove compliance or approval.</p>
      {!currentProjectId?<p role="status">Select one project to review its evidence inventory.</p>:<button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh evidence</button>}
      {loading&&<p role="status">Loading project evidence...</p>}{error&&<p role="alert">{error}</p>}
      {snapshot&&<>
        <h3>Provider source status</h3>
        {snapshot.provider_inventories.length?<table className="dm-table"><thead><tr><th>Source</th><th>Status</th><th>Records</th></tr></thead><tbody>
          {snapshot.provider_inventories.map((item,index)=><tr key={`${item.provider}-${item.evidence_kind}-${item.resource_id ?? index}`}><td>{item.resource_name} · {item.evidence_kind.replaceAll('_',' ')}</td><td>{item.status}{item.reason?` · ${item.reason}`:''}</td><td>{item.status==='current'?item.record_count:'N/A'}</td></tr>)}
        </tbody></table>:<p>No selected provider evidence sources returned.</p>}
        <h3>Uploaded evidence</h3>
        {snapshot.artifacts_truncated&&<p role="status">More uploaded evidence is available on the next page.</p>}
        {snapshot.artifacts.length?<ul>{snapshot.artifacts.map(item=><li key={item.id}>{item.filename} · {item.format} · {(item.links??[]).length} requirement link(s)</li>)}</ul>:<p>No uploaded evidence returned.</p>}
        {(uploadCursors.length>0||snapshot.artifact_next_cursor)&&<div><button className="low-btn" disabled={!uploadCursors.length} onClick={()=>setUploadCursors(previous=>previous.slice(0,-1))}>Previous uploads</button>{' '}<button className="low-btn" disabled={!snapshot.artifact_next_cursor} onClick={()=>{if(snapshot.artifact_next_cursor)setUploadCursors(previous=>[...previous,snapshot.artifact_next_cursor!]);}}>Next uploads</button></div>}
        <h3>Provider evidence records</h3>
        {providerCount>100&&<p role="status">Showing {page*100+1}–{Math.min((page+1)*100,providerCount)} of {providerCount} returned provider records.</p>}
        {providerCount?<ul>{snapshot.provider_evidence.slice(page*100,(page+1)*100).map(item=><li key={item.id}>{item.title} · {item.resource_name} · {item.evidence_kind.replaceAll('_',' ')} · {item.status} · {item.links.length} requirement link(s){item.reason?` · ${item.reason}`:''}</li>)}</ul>:<p>No provider evidence records returned.</p>}
        {providerCount>100&&<div><button className="low-btn" disabled={page===0} onClick={()=>setProviderPage(page-1)}>Previous evidence</button>{' '}<button className="low-btn" disabled={(page+1)*100>=providerCount} onClick={()=>setProviderPage(page+1)}>Next evidence</button></div>}
      </>}
    </ModalShell>
  </section>;
}
