import React, { useEffect, useState } from 'react';
import { Activity } from 'lucide-react';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';
import { RISessionHistoryModal } from '../modals/RISessionHistoryModal';
import { SecurityFindingsModal } from '../modals/SecurityFindingsModal';
import { PolicyViolationsModal } from '../modals/PolicyViolationsModal';
import { HandoffDeliveryModal } from './HandoffDeliveryModal';
import { apiRequest } from '../../api/client';
import { trustedWorkItemUrl } from '../ui/trustedWorkItemUrl';

export type DevStatusTab = 'kpi' | 'activity' | 'issues';

type AssignedItem = { id:string; project_id:string; project_name:string; key:string; title:string; status:string; provider:string; url:string | null };
type AssignedPage = { available:boolean; project_id:string | null; workspace_id:string | null; reason?:string;
  offset?:number; limit?:number; total?:number; revision?:string; items?:AssignedItem[] };

const AssignedWorkItems: React.FC<{projectId:string | null; workspaceId:string | null; total:string}> = ({projectId,workspaceId,total}) => {
  const [request, setRequest] = useState<{offset:number; revision?:string}>({offset:0});
  const [page, setPage] = useState<AssignedPage | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setPage(null); setError(''); setLoading(true);
    apiRequest<AssignedPage>('/cards/my-story-items', {method:'POST', signal:controller.signal,
      body:JSON.stringify({project_id:projectId,workspace_id:workspaceId,offset:request.offset,limit:20,revision:request.revision ?? null})})
      .then(result => {
        if (!active) return;
        if (result.project_id !== projectId || (workspaceId && result.workspace_id !== workspaceId)) throw new Error('Assigned items did not match the selected scope. Refresh evidence.');
        if (!result.available) throw new Error(result.reason || 'Assigned items are unavailable.');
        if (result.offset !== request.offset || result.limit !== 20 || !Number.isInteger(result.total) || (result.total ?? -1) < 0 || String(result.total) !== total
          || !Array.isArray(result.items) || result.items.length !== Math.min(20, Math.max(0, (result.total ?? 0) - request.offset))
          || result.items.some(item => !item || typeof item.id !== 'string' || typeof item.project_id !== 'string' || (projectId && item.project_id !== projectId)
            || typeof item.project_name !== 'string' || typeof item.key !== 'string' || typeof item.title !== 'string' || typeof item.status !== 'string'
            || typeof item.provider !== 'string' || (item.url !== null && typeof item.url !== 'string'))
          || !/^[0-9a-f]{64}$/.test(result.revision || '') || (request.revision && request.revision !== result.revision)) {
          throw new Error('Assigned items changed or were incomplete. Refresh evidence.');
        }
        setPage(result);
      }).catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Assigned items are unavailable.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; controller.abort(); };
  }, [projectId, workspaceId, total, request.offset, request.revision]);
  return <section aria-label="Assigned work items">
    <h4>Assigned work items</h4>
    {loading ? <p role="status">Loading assigned work items...</p> : error ? <p role="alert">{error}</p> : page?.items && <>
      <p>{page.total === 0 ? 'No selected work items match this account.' : `Showing ${page.offset! + 1}–${page.offset! + page.items.length} of ${page.total} assigned work items.`}</p>
      <ul>{page.items.map(item => {
        const url = trustedWorkItemUrl(item);
        const label = item.title.toLowerCase().startsWith(item.key.toLowerCase()) ? item.title : `${item.key} · ${item.title}`;
        return <li key={item.id}>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{label}</a> : <span>{label} · provider link unavailable</span>}
          <div>{item.project_name} · {item.status}</div></li>;
      })}</ul>
      <button className="low-btn" disabled={page.offset === 0} onClick={() => setRequest({offset:Math.max(0, page.offset! - 20),revision:page.revision})}>Previous items</button>
      <button className="low-btn" disabled={page.offset! + page.items.length >= page.total!} onClick={() => setRequest({offset:page.offset! + 20,revision:page.revision})}>Next items</button>
    </>}
  </section>;
};

const ScopedEvidence: React.FC<{cardTitle:string;onClose:()=>void}> = ({cardTitle,onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace} = useAppStore();
  const {active,dialogRef} = useScopedDialog(currentProjectId,onClose);
  const seeds = useCardSeeds();
  const candidate = seeds?.status === 'ready' ? seeds.cardsByTitle[cardTitle] : undefined;
  const card = candidate && (currentProjectId ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.project_id == null)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label={`${cardTitle} evidence`} tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title={`${cardTitle} evidence`} icon={<Activity size={16}/>} tabs={[]} activeTab="evidence" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProjectId ? currentProject : currentWorkspace || 'Selected workspace'} - saved evidence</p>
      <button className="low-btn" disabled={!seeds || seeds.status === 'loading'} onClick={() => seeds?.refresh()}>Refresh evidence</button>
      {!seeds || seeds.status === 'loading' ? <p role="status">Loading current evidence...</p>
        : seeds.status === 'error' ? <p role="alert">{seeds.message}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current evidence for this scope.'}</p>
        : <><h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>{cardTitle === 'My Story' ? 'Selected evidence — up to five recent work items' : 'Selected evidence'}</caption><thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail,index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody></table>
          {cardTitle === 'My Story' && <AssignedWorkItems projectId={currentProjectId} workspaceId={currentWorkspaceId} total={card.metric.value} />}
          <p>{card.provenance?.formula}</p></>}
      <p>Refresh reads saved evidence; it does not run a scan, change a work item, merge a pull request or resolve a finding.</p>
    </ModalShell>
  </section>;
};

export const DevStatusModal: React.FC<{initialTab?:DevStatusTab;initialSection?:string;title?:string;coverageOnly?:boolean;onClose:()=>void}> =
  ({initialTab='kpi',initialSection='',title='',coverageOnly=false,onClose}) => {
    if (title === 'Milestone Roadmap') return <HandoffDeliveryModal initialTab="milestones" onClose={onClose} />;
    if (initialTab === 'activity') return <RISessionHistoryModal initialMode={title === 'Agent Activity' ? 'active' : 'history'} onClose={onClose} />;
    if (initialTab === 'issues' && initialSection === 'security-cves') return <SecurityFindingsModal cardTitle="Security Findings" onClose={onClose} />;
    if (initialTab === 'issues' && initialSection !== 'ai-suggestions') return <PolicyViolationsModal onClose={onClose} />;
    const cardTitle = coverageOnly ? 'Test Coverage' : initialSection === 'ai-suggestions' ? 'AI Suggestions' : 'My Story';
    return <ScopedEvidence cardTitle={cardTitle} onClose={onClose} />;
  };
