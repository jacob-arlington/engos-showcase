import React from 'react';
import { AlertCircle, CheckCircle2, ExternalLink, KeyRound, LoaderCircle, RefreshCw, Save, ShieldCheck, Trash2 } from 'lucide-react';
import { ApiError, apiRequest } from '../../api/client';
import './PlatformCredentialCenter.css';

type CredentialField = { key: string; label: string; secret: boolean; configured: boolean; source: string; value?: string };
type CredentialGroup = {
  id: string; title: string; description: string; services: string[]; fields: CredentialField[];
  setup_url: string; permissions: string[]; callback_urls: Record<string, string>; status: string; version: number;
};
type RuntimeStatus = { name: string; configured?: boolean; source: string; value?: string; status?: string };
type CredentialSnapshot = { groups: CredentialGroup[]; runtime: RuntimeStatus[] };
type ValidationResult = { status: string; message: string };

const endpoint = '/admin/platform-credentials';
const statusLabel = (status: string) => ({
  not_configured: 'Not configured', incomplete: 'Incomplete configuration', ready_to_connect: 'Ready to connect',
  configured_by_deployment: 'Configured by deployment', configured: 'Configured',
}[status] ?? status.replaceAll('_', ' '));
const statusClass = (status: string) => status === 'not_configured' ? 'missing'
  : status === 'incomplete' || status === 'failed' ? 'warning' : 'ready';

export const PlatformCredentialCenter: React.FC<{ onChanged?: () => void }> = ({ onChanged }) => {
  const [snapshot, setSnapshot] = React.useState<CredentialSnapshot | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  const [working, setWorking] = React.useState('');
  const [drafts, setDrafts] = React.useState<Record<string, Record<string, string>>>({});
  const [validation, setValidation] = React.useState<Record<string, ValidationResult>>({});
  const [notice, setNotice] = React.useState<Record<string, string>>({});

  const load = React.useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const result = await apiRequest<CredentialSnapshot>(endpoint, { cache: 'no-store' });
      setSnapshot(result);
      setDrafts((current) => {
        const next = { ...current };
        for (const group of result.groups) {
          const values = { ...(next[group.id] ?? {}) };
          for (const field of group.fields) if (!field.secret) values[field.key] = field.value ?? '';
          next[group.id] = values;
        }
        return next;
      });
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : 'Platform credential settings could not be loaded.';
      setError(caught instanceof ApiError && caught.status === 403
        ? 'Platform Credentials require platform-admin access. Local Docker development enables the Admin and Super Admin personas; deployed environments require the engos-platform-admin OIDC realm role.'
        : message);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => { void load(); }, [load]);
  const updateDraft = (groupId: string, key: string, value: string) => {
    setDrafts((current) => ({ ...current, [groupId]: { ...(current[groupId] ?? {}), [key]: value } }));
  };
  const replaceSnapshot = (result: CredentialSnapshot, groupId: string) => {
    setSnapshot(result);
    setDrafts((current) => ({
      ...current,
      [groupId]: Object.fromEntries((result.groups.find((group) => group.id === groupId)?.fields ?? [])
        .filter((field) => !field.secret).map((field) => [field.key, field.value ?? ''])),
    }));
    setValidation((current) => { const next = { ...current }; delete next[groupId]; return next; });
  };

  const save = async (group: CredentialGroup) => {
    setWorking(group.id); setError(''); setNotice((current) => ({ ...current, [group.id]: '' }));
    try {
      const currentFields = snapshot?.groups.find((item) => item.id === group.id)?.fields ?? [];
      const draft = drafts[group.id] ?? {};
      const values = Object.fromEntries(currentFields.flatMap((field) => {
        const value = draft[field.key] ?? '';
        if (field.secret) return value.trim() ? [[field.key, value]] : [];
        return value !== (field.value ?? '') ? [[field.key, value]] : [];
      }));
      const result = await apiRequest<CredentialSnapshot>(`${endpoint}/${group.id}`, { method: 'PUT', body: JSON.stringify({ values }) });
      replaceSnapshot(result, group.id);
      onChanged?.();
      setNotice((current) => ({ ...current, [group.id]: 'Saved securely. Runtime consumers use the new value without a service restart.' }));
    } catch (caught) {
      setNotice((current) => ({ ...current, [group.id]: caught instanceof Error ? caught.message : 'Save failed.' }));
    } finally { setWorking(''); }
  };

  const validate = async (group: CredentialGroup) => {
    setWorking(`${group.id}:validate`); setNotice((current) => ({ ...current, [group.id]: '' }));
    try {
      const result = await apiRequest<ValidationResult>(`${endpoint}/${group.id}/validate`, { method: 'POST' });
      setValidation((current) => ({ ...current, [group.id]: result }));
    } catch (caught) {
      setValidation((current) => ({ ...current, [group.id]: { status: 'failed', message: caught instanceof Error ? caught.message : 'Validation failed.' } }));
    } finally { setWorking(''); }
  };

  const clear = async (group: CredentialGroup) => {
    if (!window.confirm(`Clear the EngOS vault override for ${group.title}? This removes that saved configuration and falls back to deployment settings, if present.`)) return;
    setWorking(`${group.id}:clear`); setNotice((current) => ({ ...current, [group.id]: '' }));
    try {
      const result = await apiRequest<CredentialSnapshot>(`${endpoint}/${group.id}`, { method: 'DELETE' });
      replaceSnapshot(result, group.id);
      onChanged?.();
      setNotice((current) => ({ ...current, [group.id]: 'Vault override removed. Deployment configuration, if any, is now active.' }));
    } catch (caught) {
      setNotice((current) => ({ ...current, [group.id]: caught instanceof Error ? caught.message : 'Could not clear this override.' }));
    } finally { setWorking(''); }
  };

  return (
    <section className="platform-credential-center" aria-labelledby="platform-credentials-title">
      <header className="pcc-header">
        <div className="pcc-heading-icon"><ShieldCheck size={19} /></div>
        <div className="pcc-heading-copy">
          <div className="pcc-eyebrow">ENGOS OPERATIONS</div>
          <h2 id="platform-credentials-title" tabIndex={-1}>Platform Credentials</h2>
          <p>Configure EngOS-owned provider apps once. Customers sign in and approve access; they never enter shared API keys.</p>
        </div>
        <button type="button" className="pcc-button secondary" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={14} className={loading ? 'pcc-spin' : ''} /> Refresh
        </button>
      </header>
      <div className="pcc-security-note"><KeyRound size={15} /><span>Secrets are encrypted at rest with a deployment-held key. Values are never returned to this page, browser storage, or audit logs. Blank secret fields keep the saved value.</span></div>
      {error && <div className="pcc-error" role="alert"><AlertCircle size={16} />{error}</div>}
      {loading && !snapshot && <div className="pcc-loading"><LoaderCircle size={18} className="pcc-spin" /> Loading platform configuration…</div>}
      {snapshot && <>
        <div className="pcc-grid">
          {snapshot.groups.map((group) => {
            const currentValidation = validation[group.id];
            const visibleStatus = currentValidation?.status === 'failed' ? 'failed'
              : currentValidation?.status === 'verified' ? 'configured'
                : currentValidation?.status === 'ready_to_connect' ? 'ready_to_connect' : group.status;
            const isWorking = working === group.id || working === `${group.id}:validate` || working === `${group.id}:clear`;
            return (
              <article className="pcc-card" key={group.id}>
                <div className="pcc-card-heading">
                  <div><h3 id={group.id === 'opencode' ? 'platform-ai-route' : undefined} tabIndex={group.id === 'opencode' ? -1 : undefined}>{group.title}</h3><p>{group.description}</p></div>
                  <span className={`pcc-status ${statusClass(visibleStatus)}`}><span />{currentValidation?.status === 'failed' ? 'Validation failed' : statusLabel(visibleStatus)}</span>
                </div>
                <div className="pcc-services">{group.services.map((service) => <span key={service}>{service}</span>)}</div>
                <div className="pcc-fields">
                  {group.fields.map((field) => (
                    <label className="pcc-field" key={field.key}>
                      <span className="pcc-field-label">{field.label}<span className={`pcc-source ${field.configured ? 'on' : ''}`}>{field.configured ? (field.source === 'deployment' ? 'Deployment' : 'Configured') : 'Not set'}</span></span>
                      <input
                        type={field.secret ? 'password' : 'text'} autoComplete={field.secret ? 'new-password' : 'off'} spellCheck={false}
                        value={drafts[group.id]?.[field.key] ?? ''}
                        placeholder={field.secret ? (field.configured ? 'Saved; leave blank to keep' : 'Enter value') : 'Not configured'}
                        onChange={(event) => updateDraft(group.id, field.key, event.target.value)} disabled={isWorking} aria-label={field.label}
                      />
                    </label>
                  ))}
                </div>
                {Object.keys(group.callback_urls).length > 0 && <div className="pcc-guidance">
                  <strong>OAuth callback URLs</strong>
                  {Object.entries(group.callback_urls).map(([provider, callback]) => callback && <div className="pcc-callback" key={provider}><span>{provider}</span><code>{callback}</code></div>)}
                </div>}
                {group.permissions.length > 0 && <details className="pcc-guidance pcc-permissions">
                  <summary>Required scopes and permissions</summary><div>{group.permissions.map((permission) => <code key={permission}>{permission}</code>)}</div>
                </details>}
                {group.setup_url && <a className="pcc-setup-link" href={group.setup_url} target="_blank" rel="noreferrer">Provider app setup <ExternalLink size={13} /></a>}
                {currentValidation && <div className={`pcc-validation ${currentValidation.status === 'failed' ? 'failed' : ''}`} role="status">{currentValidation.message}</div>}
                {notice[group.id] && <div className="pcc-validation" role="status">{notice[group.id]}</div>}
                <div className="pcc-actions">
                  <button type="button" className="pcc-button primary" onClick={() => void save(group)} disabled={isWorking}>{working === group.id ? <LoaderCircle size={14} className="pcc-spin" /> : <Save size={14} />} Save</button>
                  <button type="button" className="pcc-button secondary" onClick={() => void validate(group)} disabled={isWorking}>{working === `${group.id}:validate` ? <LoaderCircle size={14} className="pcc-spin" /> : <CheckCircle2 size={14} />} Test</button>
                  <button type="button" className="pcc-button danger" onClick={() => void clear(group)} disabled={isWorking}>{working === `${group.id}:clear` ? <LoaderCircle size={14} className="pcc-spin" /> : <Trash2 size={14} />} Clear override</button>
                </div>
              </article>
            );
          })}
        </div>
        <section className="pcc-runtime" aria-labelledby="pcc-runtime-title">
          <div className="pcc-runtime-title"><h3 id="pcc-runtime-title">Deployment-managed configuration</h3><p>Read-only health and source details. These values are not editable in the web vault.</p></div>
          <div className="pcc-runtime-list">{snapshot.runtime.map((item) => <div className="pcc-runtime-row" key={item.name}>
            <span>{item.name}</span><code>{item.value ?? item.source}</code><span className={`pcc-runtime-state ${item.configured ? 'on' : item.status ? '' : 'off'}`}>{item.status ?? (item.configured ? 'Configured' : 'Not configured')}</span>
          </div>)}</div>
        </section>
      </>}
    </section>
  );
};
