import React,{useCallback,useEffect,useState} from 'react';
import {ModalShell} from '../ui/ModalShell';
import {useScopedDialog} from '../../hooks/useScopedDialog';
import {useAppStore} from '../../store';
import {getTraceabilityReview,type TraceabilityReview,type TraceabilityRequirement} from '../../api/traceabilityReview';
import {collectTraceabilityExport,traceabilityCsv} from '../ui/traceabilityExport';

export const FreshnessCoverageModal:React.FC<{initialTab?:'coverage'|'scan'|'report';notice?:string;onClose:()=>void}>=({initialTab='coverage',notice,onClose})=>{
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [tab,setTab]=useState<string>(initialTab),[cursor,setCursor]=useState<string>(),[review,setReview]=useState<TraceabilityReview>();
  const [loading,setLoading]=useState(true),[error,setError]=useState('');
  const [exporting,setExporting]=useState(false);
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setReview(undefined);setLoading(true);setError('');
    try{
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace or project first.');
      const result=await getTraceabilityReview(currentProjectId,currentWorkspaceId,{after:cursor,gapsOnly:tab==='scan',signal});
      if(!signal.aborted&&isCurrent())setReview(result);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Saved traceability review unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,cursor,tab,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  const exportInventory=async()=>{
    if(!isCurrent()||!currentWorkspaceId||exporting)return;
    const signal=startRead();setExporting(true);setError('');
    try{
      const inventory=await collectTraceabilityExport(after=>getTraceabilityReview(currentProjectId,currentWorkspaceId,{after,gapsOnly:false,signal}));
      if(signal.aborted||!isCurrent())return;
      const csv=traceabilityCsv(inventory,currentProjectId?currentProject:currentWorkspace);
      const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
      const link=document.createElement('a');link.href=url;link.download='saved-traceability.csv';link.click();
      window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Traceability export unavailable.');}
    finally{if(isCurrent())setExporting(false);}
  };
  const openRequirement=(row:TraceabilityRequirement)=>{
    if(!isCurrent()||!row.session_id||!currentWorkspaceId)return;
    const store=useAppStore.getState();
    if(row.project_id!==currentProjectId)store.selectApiProject(currentWorkspaceId,currentWorkspace,row.project_id,row.project_name);
    store.setRiSessionId(row.session_id);onClose();
  };
  if(!active)return null;
  const summary=review?.summary;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Freshness and coverage review" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Freshness & Coverage" tabs={[{id:'coverage',label:'Coverage'},{id:'scan',label:'Saved gaps'},{id:'report',label:'Report'}]}
      activeTab={tab} onTabChange={value=>{setCursor(undefined);setTab(value);}} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId?currentProject:'All workspace projects'}: saved requirement-to-acceptance-criterion traceability.</p>
      {notice&&<p>{notice}</p>}
      <p>Read-only scan of current EngOS records. Refresh does not generate criteria, run provider imports, approve requirements or resolve gaps. Review a requirement in RI to make explicit changes.</p>
      <button className="low-btn" disabled={loading||exporting} onClick={()=>void load()}>Scan saved records</button>{' '}
      <button className="low-btn" disabled={loading||exporting||!review} onClick={()=>void exportInventory()}>{exporting?'Preparing export...':'Export all saved requirements CSV'}</button>
      <p>The CSV includes all saved requirements and their criterion-link counts, including pages not shown here. It does not contain a requirement-to-test or deployment chain.</p>
      {loading&&<p role="status">Reading saved traceability records...</p>}{error&&<p role="alert">{error}</p>}
      {review&&summary&&<>
        <div className="dm-stats-row">
          <div className="dm-stat"><div className="dm-stat-label">Requirements</div><div className="dm-stat-val">{summary.requirements}</div></div>
          <div className="dm-stat"><div className="dm-stat-label">Requirements linked</div><div className="dm-stat-val">{summary.linked_requirements}</div></div>
          <div className="dm-stat"><div className="dm-stat-label">Structural coverage</div><div className="dm-stat-val">{summary.coverage_percent===null?'N/A':`${summary.coverage_percent}%`}</div></div>
        </div>
        {!summary.requirements&&<p>No saved requirements in this scope; no coverage percentage is calculated.</p>}
        <table className="dm-table"><caption>Full-scope saved inventory (not just this page)</caption><thead><tr><th scope="col">Measure</th><th scope="col">Count</th></tr></thead><tbody>
          <tr><th scope="row">Requirements without criteria</th><td>{summary.requirements_without_criteria}</td></tr>
          <tr><th scope="row">Saved criteria</th><td>{summary.criteria}</td></tr>
          <tr><th scope="row">Criteria marked approved</th><td>{summary.approved_criteria}</td></tr>
          <tr><th scope="row">Valid criterion links</th><td>{summary.valid_links}</td></tr>
          <tr><th scope="row">Criteria without a valid link</th><td>{summary.unlinked_criteria}</td></tr>
          <tr><th scope="row">Invalid links (excluded from coverage)</th><td>{summary.invalid_links}</td></tr>
        </tbody></table>
        <p>Freshness: N/A. {review.freshness_reason}</p>
        {tab!=='report'&&<>
          <h3>{tab==='scan'?'Requirements with saved structural gaps':'Saved requirements'}</h3>
          <p>{review.requirements.length} rows on this page. Full totals above are not truncated by paging or the gaps filter.</p>
          {!review.requirements.length&&<p>No matching saved requirements on this page. This is not a freshness or approval verdict.</p>}
          {review.requirements.map(row=><article key={row.id} className="dm-card" style={{overflowWrap:'anywhere'}}>
            <h4>{row.title}</h4><p>{row.project_name} · {row.status}</p>
            <p>{row.criteria} saved criteria · {row.links} valid links · {row.unlinked_criteria} unlinked criteria · {row.invalid_links} invalid links</p>
            {row.criteria===0&&<p>No saved acceptance criteria.</p>}
            <p>Requirement updated: <time dateTime={row.updated_at}>{new Date(row.updated_at).toLocaleString()}</time> (not a last-scan or criterion freshness timestamp).</p>
            {row.session_id?<button className="low-btn" onClick={()=>openRequirement(row)}>Review {row.title} in RI</button>:<p>No saved RI session is available for this requirement.</p>}
          </article>)}
          {cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(undefined)}>First page</button>}
          {review.next_cursor&&<button className="low-btn" disabled={loading} onClick={()=>setCursor(review.next_cursor!)}>Next page</button>}
        </>}
        <p>Source: {review.source}. Observed at: <time dateTime={review.calculated_at}>{new Date(review.calculated_at).toLocaleString()}</time>.</p>
        <p>Coverage counts distinct saved requirements with at least one recognized link to a criterion belonging to that same requirement, divided by all saved requirements in scope. Draft criteria can be linked; links do not establish approval, test execution, provider evidence coverage or compliance. No historical trend or age-based stale count is inferred.</p>
      </>}
    </ModalShell>
  </section>;
};
