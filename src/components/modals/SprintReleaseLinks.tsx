import React, { useEffect, useState } from 'react';
import { apiRequest } from '../../api/client';
import './SprintReleaseLinks.css';

interface Option { id: string; provider: string; name: string; fingerprint: string; state?: string }
interface Link { id: string; sprint: Option | null; release: Option | null; current: boolean }
interface Inventory {
  project_id: string; workspace_id: string; can_manage: boolean;
  sprints: Option[]; releases: Option[]; links: Link[];
  sprint_reason: string | null; release_reason: string | null;
  sprints_truncated: boolean; releases_truncated: boolean; links_truncated: boolean;
}

export const SprintReleaseLinks: React.FC<{ projectId: string; refreshSignal: number; onChanged: () => void }> = ({ projectId, refreshSignal, onChanged }) => {
  const [data, setData] = useState<Inventory | null>(null);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [sprintId, setSprintId] = useState('');
  const [releaseId, setReleaseId] = useState('');
  const [busy, setBusy] = useState(false);
  const path = `/projects/${encodeURIComponent(projectId)}/sprint-release-links`;
  useEffect(() => {
    const controller = new AbortController();
    setData(null); setError(''); setSprintId(''); setReleaseId('');
    void apiRequest<Inventory>(path, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) {
        if (result.project_id !== projectId) throw new Error('Link inventory does not match the selected project.');
        setData(result);
      }
    }).catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Could not load sprint links.'); });
    return () => controller.abort();
  }, [path, projectId, revision, refreshSignal]);
  const refresh = () => { setRevision(value => value + 1); onChanged(); };
  const sprint = data?.sprints.find(item => item.id === sprintId);
  const release = data?.releases.find(item => item.id === releaseId);
  const create = async () => {
    if (!sprint || !release || busy) return;
    setBusy(true); setError('');
    try {
      await apiRequest(path, { method: 'POST', body: JSON.stringify({ sprint_id: sprint.id, release_id: release.id,
        sprint_fingerprint: sprint.fingerprint, release_fingerprint: release.fingerprint, request_id: crypto.randomUUID() }) });
      refresh();
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not save the link.'); }
    finally { setBusy(false); }
  };
  const remove = async (id: string) => {
    if (busy) return;
    setBusy(true); setError('');
    try { await apiRequest(`${path}/${encodeURIComponent(id)}`, { method: 'DELETE' }); refresh(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not remove the link.'); }
    finally { setBusy(false); }
  };
  return <section aria-label="Sprint-to-release links" style={{ marginTop: 20 }}>
    <h3>Sprint-to-release links</h3>
    <p>Link a selected current sprint or iteration to an imported Jira version, Azure DevOps classic release, or GitHub release in this project. This is planning information; it does not approve or deploy a release.</p>
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p role="status">Loading links and provider evidence...</p>}
    {data && <>
      {data.sprint_reason && <p>{data.sprint_reason}</p>}
      {data.release_reason && <p>{data.release_reason}</p>}
      {!data.sprints.length && !data.sprint_reason && <p>No current sprints or iterations were returned.</p>}
      {!data.releases.length && !data.release_reason && <p>No imported releases were returned for this project.</p>}
      {(data.sprints_truncated || data.releases_truncated || data.links_truncated) && <p>Only the first 100 items are shown.</p>}
      {data.can_manage ? <div className="sprint-release-form">
        <label className="sprint-release-field">Sprint or iteration <select value={sprintId} onChange={e => setSprintId(e.target.value)} disabled={busy}>
          <option value="">Choose a sprint</option>{data.sprints.map(item => <option key={item.id} value={item.id}>{item.provider === 'jira' ? 'Jira' : 'Azure DevOps'}: {item.name}</option>)}
        </select></label>
        <label className="sprint-release-field">Release <select value={releaseId} onChange={e => setReleaseId(e.target.value)} disabled={busy}>
          <option value="">Choose a release</option>{data.releases.map(item => <option key={item.id} value={item.id}>{item.provider === 'jira' ? 'Jira' : item.provider === 'azure_devops' ? 'Azure DevOps' : 'GitHub'}: {item.name} ({item.state})</option>)}
        </select></label>
        <button className="low-btn" type="button" disabled={!sprint || !release || busy} onClick={() => void create()}>Link sprint to release</button>
      </div> : <p>A project release manager, engineering manager, or admin can manage links.</p>}
      <h4>Saved links</h4>
      {data.links.length ? <ul>{data.links.map(link => <li key={link.id}>
        {link.current ? `${link.sprint?.name} → ${link.release?.name}` : 'Source no longer current; refresh the provider connection.'}
        {data.can_manage && <button type="button" className="low-btn" disabled={busy} onClick={() => void remove(link.id)} aria-label={`Remove link ${link.id}`}>Remove link</button>}
      </li>)}</ul> : <p>No sprint-to-release links have been saved.</p>}
    </>}
  </section>;
};
