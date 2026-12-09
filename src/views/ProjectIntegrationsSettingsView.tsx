import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, CheckCircle2, CircleAlert, Clock3, Link2, RefreshCw, ShieldCheck, Unplug } from 'lucide-react';
import {
  disconnectProjectIntegration,
  getIntegrationCatalog,
  getProjectIntegrations,
  type IntegrationConnection,
  type IntegrationProvider,
} from '../api/integrations';
import { getIntegrationSyncState } from '../api/integrationSyncState';
import { IntegrationConnectDialog } from '../components/onboarding/IntegrationConnectDialog';
import { ServerModelRoute } from '../components/ui/ServerModelRoute';
import { useAppStore } from '../store';
import './ProjectIntegrationsSettingsView.css';

const catalogStatusLabel: Record<IntegrationProvider['status'], string> = {
  ready_to_connect: 'Ready to connect',
  connected: 'Connected',
  reconnect_required: 'Reconnect required',
  unavailable: 'Unavailable',
};

export const ProjectIntegrationsSettingsView: React.FC = () => {
  const { currentProject, currentProjectId, baseView, setView } = useAppStore();
  const [providers, setProviders] = useState<IntegrationProvider[]>([]);
  const [connections, setConnections] = useState<IntegrationConnection[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [modelRouteRevision, setModelRouteRevision] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [disconnectingId, setDisconnectingId] = useState('');
  const [confirmDisconnectId, setConfirmDisconnectId] = useState('');
  const [dialog, setDialog] = useState<{ providerId: string; connection: IntegrationConnection | null } | null>(null);

  const refresh = useCallback(async () => {
    if (!currentProjectId) {
      setProviders([]);
      setConnections([]);
      setLoading(false);
      return;
    }
    setRefreshing(true);
    setError('');
    try {
      const [catalog, projectConnections] = await Promise.all([
        getIntegrationCatalog(currentProjectId),
        getProjectIntegrations(currentProjectId),
      ]);
      setProviders(catalog);
      setConnections(projectConnections);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load project integrations.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [currentProjectId]);

  useEffect(() => { void refresh(); }, [refresh]);

  const connectionsByProvider = useMemo(() => {
    const grouped = new Map<string, IntegrationConnection[]>();
    for (const connection of connections) {
      grouped.set(connection.provider, [...(grouped.get(connection.provider) || []), connection]);
    }
    return grouped;
  }, [connections]);

  const hasActiveSync = connections.some(connection =>
    ['queued', 'running'].includes(connection.latest_sync?.status.toLocaleLowerCase() || ''),
  );

  useEffect(() => {
    if (!currentProjectId || !hasActiveSync || refreshing) return;
    const interval = window.setInterval(() => { void refresh(); }, 4000);
    return () => window.clearInterval(interval);
  }, [currentProjectId, hasActiveSync, refreshing, refresh]);

  const disconnect = async (connection: IntegrationConnection) => {
    setDisconnectingId(connection.id);
    setError('');
    setNotice('');
    try {
      const result = await disconnectProjectIntegration(connection.id);
      const revocationMessage = result.provider_revocation === 'revoked'
        ? ' Provider access was revoked.'
        : result.provider_revocation === 'retained'
          ? ' Provider approval remains active because another EngOS project still uses this account.'
          : result.provider_revocation === 'already_inactive'
            ? ' Provider access was already inactive.'
            : ' Provider-side approval may remain active; this project is cleared in EngOS.';
      setNotice(`Disconnected. EngOS connection data was cleared.${revocationMessage}`);
      setConfirmDisconnectId('');
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not disconnect this integration.');
    } finally {
      setDisconnectingId('');
    }
  };

  const goBack = () => setView(baseView === 'projectsettings' || baseView === 'projectlibrary' ? 'dashboard' : baseView);

  return (
    <section className="project-integrations-settings" aria-labelledby="project-connections-title">
      <header className="project-integrations-header">
        <div>
          <p className="project-integrations-eyebrow">PROJECT SETTINGS</p>
          <h1 id="project-connections-title">Connections</h1>
          <p>Connect approved provider accounts and choose which project resources EngOS may read.</p>
        </div>
        <div className="project-integrations-header-actions">
          <button type="button" className="project-integrations-button is-secondary" onClick={goBack}>
            <ArrowLeft size={15} /> Back to project
          </button>
          <button type="button" className="project-integrations-button is-secondary" onClick={() => { setModelRouteRevision(value => value + 1); void refresh(); }} disabled={refreshing || !currentProjectId}>
            <RefreshCw size={15} className={refreshing ? 'is-spinning' : ''} /> Refresh
          </button>
        </div>
      </header>

      <div className="project-integrations-project"><span>Project</span><strong>{currentProject || 'No project selected'}</strong></div>
      <section className="project-integrations-project" aria-label="AI model route">
        <span>AI model route</span><strong><ServerModelRoute key={modelRouteRevision} /></strong>
      </section>

      {!currentProjectId ? (
        <section className="project-integrations-empty">
          <CircleAlert size={20} />
          <div><strong>Select a saved project</strong><p>Choose a project from the workspace switcher before managing its connections.</p></div>
        </section>
      ) : loading ? (
        <section className="project-integrations-empty"><RefreshCw size={18} className="is-spinning" /> Loading the live integration catalog...</section>
      ) : (
        <>
          <div className="project-integrations-privacy"><ShieldCheck size={17} /><span>EngOS manages provider app setup and server-side credentials. Users sign in, approve access, then select resources. No API keys or app secrets are entered here.</span></div>
          {error && <div className="project-integrations-alert is-error" role="alert">{error}</div>}
          {notice && <div className="project-integrations-alert is-notice" role="status">{notice}</div>}

          <section className="project-integrations-grid" aria-label="Available integrations">
            {providers.map(provider => {
              const providerConnections = connectionsByProvider.get(provider.id) || [];
              const canConnect = provider.connect_available && provider.auth_method !== 'unavailable';
              return (
                <article className="project-integration-card" key={provider.id}>
                  <div className="project-integration-card-heading">
                    <div><h2>{provider.label}</h2><span>{provider.category.replaceAll('_', ' ')}</span></div>
                    <span className={`project-integration-status is-${provider.status.replaceAll('_', '-')}`}>{catalogStatusLabel[provider.status]}</span>
                  </div>
                  {providerConnections.length === 0 ? (
                    <p className="project-integration-description">
                      {canConnect ? 'Sign in with the provider, approve read-only access, and choose resources.' : provider.availability_reason || 'EngOS-managed sign-in is not available yet.'}
                    </p>
                  ) : (
                    <div className="project-integration-accounts">
                      {providerConnections.map(connection => {
                        const currentSync = getIntegrationSyncState(connection);
                        return (
                          <div className="project-integration-account" key={connection.id}>
                            <div className="project-integration-account-title"><Link2 size={15} /><strong>{connection.account_name || 'Connected account'}</strong></div>
                            <div className={`project-integration-sync is-${currentSync.tone}`}>
                              {currentSync.tone === 'ready' ? <CheckCircle2 size={14} /> : currentSync.tone === 'error' ? <CircleAlert size={14} /> : currentSync.tone === 'syncing' ? <RefreshCw size={14} className="is-spinning" /> : <Clock3 size={14} />}
                              <span>{currentSync.label}</span><small>{currentSync.detail}</small>
                            </div>
                            <div className="project-integration-actions">
                              <button type="button" className="project-integrations-button is-secondary" onClick={() => setDialog({ providerId: provider.id, connection })} disabled={connection.status !== 'connected'}>Manage resources</button>
                              {connection.status === 'error' && canConnect && (
                                <button type="button" className="project-integrations-button is-primary" onClick={() => setDialog({ providerId: provider.id, connection: null })}>Reconnect</button>
                              )}
                              <button type="button" className="project-integrations-button is-danger" onClick={() => setConfirmDisconnectId(connection.id)} disabled={disconnectingId === connection.id}>
                                <Unplug size={14} /> {disconnectingId === connection.id ? 'Disconnecting...' : 'Disconnect'}
                              </button>
                            </div>
                            {confirmDisconnectId === connection.id && (
                              <div className="project-integrations-alert" role="group" aria-label="Confirm disconnect">
                                <p>Disconnect {connection.account_name || connection.provider}? This removes the EngOS token, selected resources, mappings, sync history, and imported records for this connection. It does not sign out of the provider; its browser session may be reused next time. Unrelated project content is preserved.</p>
                                <div className="project-integration-actions">
                                  <button type="button" className="project-integrations-button is-secondary" onClick={() => setConfirmDisconnectId('')} disabled={disconnectingId === connection.id}>Cancel disconnect</button>
                                  <button type="button" className="project-integrations-button is-danger" onClick={() => void disconnect(connection)} disabled={disconnectingId === connection.id}>{disconnectingId === connection.id ? 'Disconnecting...' : 'Confirm disconnect'}</button>
                                </div>
                              </div>
                            )}
                            {connection.status === 'error' && !canConnect && (
                              <p className="project-integration-availability-note">
                                {provider.availability_reason || 'EngOS-managed sign-in is unavailable. Contact your EngOS administrator.'}
                              </p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                  {providerConnections.length === 0 ? (
                    <div className="project-integration-actions">
                      {canConnect ? (
                        <button type="button" className="project-integrations-button is-primary" onClick={() => setDialog({ providerId: provider.id, connection: null })}>Connect {provider.label}</button>
                      ) : <span className="project-integration-unavailable">Unavailable - no customer credentials accepted</span>}
                    </div>
                  ) : canConnect && (
                    <div className="project-integration-actions">
                      <button type="button" className="project-integrations-button is-secondary" onClick={() => setDialog({ providerId: provider.id, connection: null })}>Connect another account</button>
                    </div>
                  )}
                </article>
              );
            })}
          </section>
        </>
      )}

      {dialog && currentProjectId && (
        <IntegrationConnectDialog
          projectId={currentProjectId}
          providerId={dialog.providerId}
          existingConnection={dialog.connection}
          manageResources
          onConnected={() => { setNotice(''); void refresh(); }}
          onClose={() => { setDialog(null); void refresh(); }}
        />
      )}
    </section>
  );
};
