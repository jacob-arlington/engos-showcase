import React, { useEffect, useState } from 'react';
import { Inbox } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { ModalShell } from '../ui/ModalShell';
import { trustedWorkItemUrl } from '../ui/trustedWorkItemUrl';
import type { ImportedRIDraft } from './NewStoryModal';

type Item = { id: string; project_id: string; project_name: string; key: string; title: string; status: string; provider: string; url: string | null; issue_iid?: string | null; project_url?: string | null };
type Page = { available: boolean; project_id: string | null; workspace_id: string | null; reason?: string;
  offset?: number; limit?: number; total?: number; revision?: string; items?: Item[] };
const pageSize = 20;

export const StoryInboxItemsModal: React.FC<{onClose: () => void; onDraft: (draft: ImportedRIDraft) => void}> = ({onClose, onDraft}) => {
  const {currentProjectId, currentWorkspaceId, currentProject, currentWorkspace} = useAppStore();
  const {active, dialogRef, isCurrent, startRead} = useScopedDialog(currentProjectId, onClose);
  const [request, setRequest] = useState<{offset: number; revision?: string}>({offset: 0});
  const [refresh, setRefresh] = useState(0);
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [preparing, setPreparing] = useState(false);
  const [prepareError, setPrepareError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    let current = true;
    setPage(null); setError(''); setLoading(true);
    apiRequest<Page>('/cards/story-inbox-items', {method: 'POST', signal: controller.signal,
      body: JSON.stringify({project_id: currentProjectId, workspace_id: currentWorkspaceId,
        offset: request.offset, limit: pageSize, revision: request.revision ?? null})})
      .then(result => {
        if (!current) return;
        if (result.project_id !== currentProjectId || (currentWorkspaceId && result.workspace_id !== currentWorkspaceId)) throw new Error('The result did not match the selected scope.');
        if (!result.available) throw new Error(result.reason || 'The imported work-item inventory is unavailable.');
        if (result.offset !== request.offset || result.limit !== pageSize || !Number.isInteger(result.total) || (result.total ?? -1) < 0
          || !Array.isArray(result.items) || result.items.length !== Math.min(pageSize, Math.max(0, (result.total ?? 0) - request.offset))
          || result.items.some(item => !item || typeof item.id !== 'string' || typeof item.project_id !== 'string'
            || (currentProjectId && item.project_id !== currentProjectId) || typeof item.project_name !== 'string'
            || typeof item.key !== 'string' || typeof item.title !== 'string' || typeof item.status !== 'string' || typeof item.provider !== 'string'
            || (item.url !== null && typeof item.url !== 'string')
            || (item.issue_iid != null && typeof item.issue_iid !== 'string') || (item.project_url != null && typeof item.project_url !== 'string'))
          || !/^[0-9a-f]{64}$/.test(result.revision || '') || (request.revision && result.revision !== request.revision)) {
          throw new Error('The imported inventory changed or was incomplete. Refresh the list.');
        }
        setPage(result);
      }).catch(reason => { if (current) setError(reason instanceof Error ? reason.message : 'Imported work items are unavailable.'); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; controller.abort(); };
  }, [currentProjectId, currentWorkspaceId, request.offset, request.revision, refresh]);
  const prepareDraft = async (item: Item) => {
    if (!currentProjectId || !page?.revision || preparing) return;
    setPreparing(true); setPrepareError('');
    try {
      const draft = await apiRequest<ImportedRIDraft>('/cards/story-inbox-item-draft', {method: 'POST', signal: startRead(),
        body: JSON.stringify({project_id: currentProjectId, workspace_id: currentWorkspaceId, source_record_id: item.id, revision: page.revision})});
      if (!isCurrent()) return;
      if (draft.project_id !== currentProjectId || (currentWorkspaceId && draft.workspace_id !== currentWorkspaceId) || draft.source_record_id !== item.id
        || draft.key !== item.key || typeof draft.title !== 'string' || typeof draft.description !== 'string'
        || typeof draft.description_available !== 'boolean' || typeof draft.description_truncated !== 'boolean') throw new Error('The selected work item did not match the current project.');
      onDraft(draft);
    } catch (reason) {
      if (isCurrent()) setPrepareError(reason instanceof Error ? reason.message : 'Could not prepare the RI draft.');
    } finally { if (isCurrent()) setPreparing(false); }
  };
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Imported work items" tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Imported work items" icon={<Inbox size={16}/>} tabs={[]} activeTab="items" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProjectId ? currentProject : currentWorkspace || 'Selected workspace'} · open work items from selected, complete Jira, Azure DevOps, or GitLab inventories. These are not automatically saved as RI requirements.</p>
      {!currentProjectId && <p>Select a project to prepare an RI requirement from an item.</p>}
      <button className="low-btn" disabled={loading} onClick={() => { setRequest({offset: 0}); setRefresh(value => value + 1); }}>Refresh list</button>
      {prepareError && <p role="alert">{prepareError}</p>}
      {loading ? <p role="status">Loading imported work items…</p> : error ? <p role="alert">{error}</p> : page?.items && <>
        <p>{page.total === 0 ? 'No open work items in the selected inventory.' : `Showing ${page.offset! + 1}–${page.offset! + page.items.length} of ${page.total} open work items.`}</p>
        <ul>{page.items.map(item => {
          const label = item.key && item.title.toLowerCase() !== item.key.toLowerCase() && !item.title.toLowerCase().startsWith(`${item.key.toLowerCase()} `) ? `${item.key} · ${item.title}` : item.title;
          const url = trustedWorkItemUrl(item);
          return <li key={item.id}>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{label}</a> : <span>{label} · provider link unavailable</span>}
            <div>{item.project_name} · {item.provider} · {item.status}</div>
            <button className="low-btn" disabled={!currentProjectId || preparing} onClick={() => void prepareDraft(item)}>Prepare RI draft</button></li>;
        })}</ul>
        <button className="low-btn" disabled={page.offset === 0} onClick={() => setRequest({offset: Math.max(0, page.offset! - pageSize), revision: page.revision})}>Previous items</button>
        <button className="low-btn" disabled={page.offset! + page.items.length >= page.total!} onClick={() => setRequest({offset: page.offset! + pageSize, revision: page.revision})}>Next items</button>
      </>}
    </ModalShell>
  </section>;
};
