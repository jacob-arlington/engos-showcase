import { useState } from 'react';
import { ClipboardCheck } from 'lucide-react';
import { uploadProjectEvidence } from '../../api/integrations';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';

export function BDDExecutionModal({ projectId, card, scopeName, loading, error, onRefresh, onClose }: {
  projectId: string | null; card?: SeedCard; scopeName: string; loading: boolean; error?: string;
  onRefresh: () => void; onClose: () => void;
}) {
  const { active, isCurrent, beginMutation, endMutation, dialogRef } = useScopedDialog(projectId, onClose);
  const [file, setFile] = useState<File | null>(null);
  const [inputVersion, setInputVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [uploadError, setUploadError] = useState('');
  const upload = async () => {
    if (!projectId || !file || !beginMutation()) return;
    setBusy(true); setMessage(''); setUploadError('');
    try {
      if (file.size > 10 * 1024 * 1024) throw new Error('The report exceeds the 10 MiB upload limit.');
      const result = await uploadProjectEvidence(projectId, 'cucumber_messages', file);
      if (isCurrent()) {
        setFile(null);
        setInputVersion(value => value + 1);
        setMessage(result.duplicate ? 'This report was already saved. Refreshing evidence.' : 'Report saved. Refreshing evidence.');
        onRefresh();
      }
    } catch (reason) {
      if (isCurrent()) setUploadError(reason instanceof Error ? reason.message : 'The report could not be saved.');
    } finally {
      endMutation();
      if (isCurrent()) setBusy(false);
    }
  };
  if (!active) return null;
  return <div ref={dialogRef as React.RefObject<HTMLDivElement>} role="dialog" aria-modal="true" aria-label="BDD execution evidence" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="BDD execution evidence" icon={<ClipboardCheck size={18} />} tabs={[]} activeTab="evidence" onTabChange={() => undefined} onClose={onClose}>
      <p>{scopeName} - latest complete Cucumber Messages execution</p>
      <button type="button" className="low-btn" disabled={loading || busy} onClick={onRefresh}>Refresh evidence</button>
      {loading ? <p role="status">Loading BDD execution evidence...</p>
        : error ? <p role="alert">{error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current BDD execution evidence for the selected scope.'}</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Saved Cucumber execution summary</caption>
            <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{overflowWrap:'anywhere'}}>{detail.value}</td></tr>)}</tbody>
          </table>
          <details><summary>Source and measurement limits</summary><p>Source: {card.provenance?.source ?? 'Not reported'}</p><p>{card.provenance?.formula}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p></details>
        </>}
      <p>Only complete Cucumber Messages NDJSON runs within 30 days are counted. EngOS stores outcome counts and the run timestamp, not scenario text, step output, or attachments. This does not prove coverage or release readiness.</p>
      {projectId ? <div>
        <label>Cucumber Messages report <input key={inputVersion} type="file" accept=".ndjson,.jsonl" disabled={busy} onChange={event => { setFile(event.target.files?.[0] ?? null); setMessage(''); setUploadError(''); }} /></label>
        <button type="button" className="low-btn" disabled={!file || busy} onClick={() => void upload()}>{busy ? 'Uploading...' : 'Upload report'}</button>
        {message && <p role="status">{message}</p>}{uploadError && <p role="alert">{uploadError}</p>}
      </div> : <p>Select one project to upload a report. Workspace results require current reports for all projects.</p>}
    </ModalShell>
  </div>;
}
