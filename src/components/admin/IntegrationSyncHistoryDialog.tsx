import { useCallback, useEffect, useState } from 'react';
import { getIntegrationSyncHistory, type IntegrationSyncRun } from '../../api/integrationSyncHistory';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { ModalShell } from '../ui/ModalShell';

export function IntegrationSyncHistoryDialog({onClose}:{onClose:()=>void}) {
  const {currentProjectId,currentProject}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [runs,setRuns]=useState<IntegrationSyncRun[]>();
  const [loading,setLoading]=useState(false),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if (!isCurrent()) return;
    const signal=startRead();setRuns(undefined);setError('');
    if (!currentProjectId) {setLoading(false);return;}
    setLoading(true);
    try {const result=await getIntegrationSyncHistory(currentProjectId,signal);if (!signal.aborted && isCurrent()) setRuns(result);}
    catch(cause){if (!signal.aborted && isCurrent()) setError(cause instanceof Error?cause.message:'Sync history unavailable.');}
    finally{if (!signal.aborted && isCurrent())setLoading(false);}
  },[currentProjectId,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  if (!active) return null;
  const time=(value:string|null)=>value ? new Date(value).toLocaleString() : 'Not recorded';
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Integration sync history" tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Integration sync history" tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{currentProjectId ? currentProject : 'No project selected'} · saved integration sync runs.</p>
      <p>Read-only retained history. Disconnecting an integration can remove its saved runs. The API returns up to the 100 most recent runs; older runs may not be shown.</p>
      {!currentProjectId ? <p role="status">Select a project to review its sync history.</p> : <>
        <button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh history</button>
        {loading&&<p role="status">Loading sync history...</p>}{error&&<p role="alert">{error}</p>}
        {runs && (runs.length ? <div style={{overflowX:'auto'}}><table className="dm-table"><caption>Recent saved integration sync runs</caption><thead><tr><th scope="col">Source</th><th scope="col">Status</th><th scope="col">Started</th><th scope="col">Finished</th><th scope="col">Records saved / seen</th><th scope="col">Error code</th></tr></thead><tbody>
          {runs.map(run=><tr key={run.id}><th scope="row">{run.provider.replaceAll('_',' ')}</th><td>{run.status}</td><td>{time(run.started_at)}</td><td>{time(run.completed_at)}</td><td>{run.records_saved} / {run.records_seen}</td><td>{run.error_code ?? 'None recorded'}</td></tr>)}
        </tbody></table></div> : <p>No saved sync runs for this project.</p>)}
      </>}
    </ModalShell>
  </section>;
}
