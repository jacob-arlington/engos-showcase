import { useCallback, useEffect, useId, useState } from 'react';
import { getCIPolicy, saveCIPolicy, type CIPolicyProject } from '../../api/ciPolicy';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

export function CIPolicyModal({ onClose }: { onClose: () => void }) {
  const id = useId(); const { currentProjectId } = useAppStore(); const seeds = useCardSeeds();
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [data, setData] = useState<CIPolicyProject | null>(null);
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false), [error, setError] = useState('');
  const [name, setName] = useState(''), [rationale, setRationale] = useState(''), [branch, setBranch] = useState('main');
  const [windowDays, setWindowDays] = useState('30'), [required, setRequired] = useState<string[]>([]);
  const load = useCallback(async () => {
    if (!currentProjectId || !isCurrent()) { setLoading(false); return; }
    const signal = startRead(); setLoading(true); setData(null); setError('');
    try {
      const result = await getCIPolicy(currentProjectId, signal);
      if (signal.aborted || !isCurrent()) return;
      setData(result); setRationale('');
      const policy = result.policy;
      setName(policy?.name ?? ''); setBranch(policy?.definition.branch ?? 'main');
      setWindowDays(String(policy?.definition.window_days ?? 30));
      setRequired(policy?.definition.required_workflows ?? []);
    } catch (reason) { if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'CI policy evidence is unavailable.'); }
    finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  const busy = loading || saving;
  const save = async () => {
    if (!currentProjectId || !data?.can_manage || !beginMutation()) return;
    setSaving(true); setError('');
    try {
      await saveCIPolicy(currentProjectId, data.policy?.version ?? 0, name.trim(), rationale.trim(),
        { branch: branch.trim(), required_workflows: required, window_days: Number(windowDays) });
      if (isCurrent()) { seeds?.refresh(); await load(); }
    } catch (reason) { if (isCurrent()) setError((reason instanceof Error ? reason.message : 'Policy save failed.') + ' Refresh to verify its outcome.'); }
    finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  if (!active) return null;
  const counts = data?.preview?.counts;
  return <div className="release-review-backdrop" data-api-live-action="true" onClick={() => { if (!busy) onClose(); }}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-title`} tabIndex={-1} onClick={event => event.stopPropagation()}>
      <header><h2 id={`${id}-title`}>CI policy</h2><button disabled={busy} onClick={onClose} aria-label="Close CI policy">Close</button></header>
      <p>Choose the synced GitHub Actions workflows that must pass on every push to a branch. The score counts only those pushes in the latest synced run window; nothing is assumed for workflows that are not selected.</p>
      <button disabled={busy} onClick={() => void load()}>Refresh CI evidence</button>
      {!currentProjectId && <p>Select a project. CI policies are approved per project.</p>}
      {loading && <p role="status">Loading CI policy...</p>}{error && <p role="alert">{error}</p>}
      {data && <>
        {data.policy ? <p>Approved policy: {data.policy.name} / version {data.policy.version} / {data.policy.approved_by}.</p> : <p>No CI policy is approved. The Policy Compliance Score stays N/A until one is.</p>}
        {counts ? <p>{counts.compliant} of {data.preview!.evaluated} pushes met the policy · {counts.failed} failed · {counts.missing} missing a required workflow · {counts.pending} still running.</p>
          : data.reason && <p>{data.reason}</p>}
        {!data.can_manage && <p>Only an authorized workspace governance manager can approve a CI policy.</p>}
        <form onSubmit={event => { event.preventDefault(); void save(); }}>
          <h3>Required workflows</h3>
          {!data.workflows.length && <p>No GitHub Actions workflows are synced for this project yet.</p>}
          {data.workflows.map(row => <div key={row.id}><input id={`${id}-${row.id}`} type="checkbox" disabled={busy || !data.can_manage}
            checked={required.includes(row.id)} onChange={event => setRequired(previous => event.target.checked ? [...previous, row.id] : previous.filter(item => item !== row.id))} />
            <label htmlFor={`${id}-${row.id}`}>{row.name} ({row.path ?? 'unknown path'}{row.state && row.state !== 'active' ? `, ${row.state}` : ''})</label></div>)}
          <label htmlFor={`${id}-name`}>Policy name</label><input id={`${id}-name`} required maxLength={100} disabled={busy || !data.can_manage} value={name} onChange={event => setName(event.target.value)} />
          <label htmlFor={`${id}-branch`}>Branch</label><input id={`${id}-branch`} required maxLength={255} disabled={busy || !data.can_manage} value={branch} onChange={event => setBranch(event.target.value)} />
          <label htmlFor={`${id}-window`}>Window in days</label><input id={`${id}-window`} type="number" min={1} max={90} required disabled={busy || !data.can_manage} value={windowDays} onChange={event => setWindowDays(event.target.value)} />
          <label htmlFor={`${id}-rationale`}>Approval rationale</label><textarea id={`${id}-rationale`} required minLength={10} maxLength={2000} disabled={busy || !data.can_manage} value={rationale} onChange={event => setRationale(event.target.value)} />
          <button type="submit" disabled={busy || !data.can_manage || !required.length}>Approve CI policy</button>
        </form>
      </>}
    </section>
  </div>;
}
