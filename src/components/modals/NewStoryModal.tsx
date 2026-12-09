import { FileText } from 'lucide-react';
import { useState } from 'react';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { apiRequest } from '../../api/client';
import { assertRISessionScope } from '../../api/riSessions';
import { RIWorkflowPanel } from '../ri/RIWorkflowPanel';
import { ModalShell } from '../ui/ModalShell';
import { useCardSeeds } from '../ui/ApiSeedSurface';

export type ImportedRIDraft = {project_id: string; workspace_id: string; source_record_id: string; key: string; title: string; description: string; description_available: boolean; description_truncated: boolean};

export function NewStoryModal({onClose, initialDraft}: {onClose: () => void; initialDraft?: ImportedRIDraft}) {
  const {currentProjectId, currentWorkspaceId, currentWorkspace, currentProject, setRiSessionId} = useAppStore();
  const {active, dialogRef, beginMutation, endMutation, isCurrent} = useScopedDialog(currentProjectId, onClose);
  const seeds = useCardSeeds();
  const [title, setTitle] = useState(() => {
    const value = initialDraft?.title ?? '';
    const key = initialDraft?.key ?? '';
    return key && value.toLowerCase() !== key.toLowerCase() && !value.toLowerCase().startsWith(`${key.toLowerCase()} `)
      ? `${key} · ${value}`.slice(0, 300) : value;
  });
  const [description, setDescription] = useState(initialDraft?.description ?? '');
  const [saved, setSaved] = useState(false);
  const [showWorkspace, setShowWorkspace] = useState(!initialDraft);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const saveCopy = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!initialDraft || !currentProjectId || !currentWorkspaceId || initialDraft.project_id !== currentProjectId
      || initialDraft.workspace_id !== currentWorkspaceId || !beginMutation()) return;
    setBusy(true); setError('');
    try {
      const response = await apiRequest<unknown>('/ri/sessions', {method: 'POST', body: JSON.stringify({
        project_id: currentProjectId, workspace_name: currentWorkspace, project_name: currentProject,
        title: title.trim(), description: description.trim(),
      })});
      if (!isCurrent()) return;
      assertRISessionScope(response, currentProjectId, currentWorkspaceId);
      setRiSessionId(response.id); setSaved(true); seeds?.refresh();
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Could not create the RI requirement.');
    } finally { endMutation(); if (isCurrent()) setBusy(false); }
  };
  if (!active) return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Create RI requirement" data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Create RI requirement" icon={<FileText size={16}/>} tabs={[]} activeTab="" onTabChange={() => undefined} onClose={onClose}>
      <p>Create a saved EngOS requirement in the selected project. This does not create or publish a Jira, Azure DevOps, or GitLab work item.</p>
      {showWorkspace ? <RIWorkflowPanel /> : saved ? <section><p role="status">RI requirement created. It has not been analyzed.</p><button className="wide-btn" onClick={() => setShowWorkspace(true)}>Open RI workspace</button></section> : <>
        <p>Review this editable copy of {initialDraft?.key || 'the selected item'}. It is not linked or automatically synchronized with the provider.</p>
        {initialDraft && !initialDraft.description_available && <p>No description was imported for this item; add one before creating the RI requirement.</p>}
        {initialDraft?.description_truncated && <p>The imported description exceeds 12,000 characters; review the shortened copy before creating the RI requirement.</p>}
        <form className="ri-create-form" onSubmit={event => void saveCopy(event)}>
          <label>Requirement title<input value={title} onChange={event => setTitle(event.target.value)} required minLength={3} maxLength={300} autoFocus /></label>
          <label className="ri-form-wide">Description<textarea value={description} onChange={event => setDescription(event.target.value)} required maxLength={12000} rows={5} /></label>
          <button className="wide-btn" disabled={busy || title.trim().length < 3 || !description.trim()}>{busy ? 'Creating…' : 'Create RI requirement'}</button>
        </form>
        {error && <p role="alert">{error}</p>}
      </>}
    </ModalShell>
  </section>;
}
