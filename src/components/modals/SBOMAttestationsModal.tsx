import { PackageCheck } from 'lucide-react';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { hasValidSBOMAttestations, isScopedSBOMCard } from '../ui/sbomAttestationEvidence';

export function SBOMAttestationsModal({ card, loading, error, onRefresh, onClose }: {
  card?: SeedCard; loading: boolean; error?: string; onRefresh: () => void; onClose: () => void;
}) {
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace } = useAppStore();
  const { active, dialogRef } = useScopedDialog(currentProjectId, onClose);
  if (!active) return null;
  const available = card && !card.metric.value.startsWith('N/A');
  const entries = Array.isArray(card?.sbom_attestations) ? card.sbom_attestations : [];
  const total = card?.sbom_attestations_total;
  const scopeMatches = isScopedSBOMCard(card, currentProjectId, currentWorkspaceId);
  const valid = hasValidSBOMAttestations(card, currentProjectId, currentWorkspaceId);
  return <section data-api-live-action="true">
    <ModalShell title="SBOM attestations" dialogLabel="SBOM attestations" dialogRef={node => { dialogRef.current = node; }} icon={<PackageCheck size={18} />} tabs={[]} activeTab="sbom" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProject || currentWorkspace || 'Selected scope'} - saved release-asset verification</p>
      <button type="button" className="low-btn" style={{ width: 'auto', height: 'auto', minHeight: 40, padding: '8px 12px' }} disabled={loading} onClick={onRefresh}>Refresh SBOM evidence</button>
      {loading ? <p role="status">Loading current SBOM verification evidence...</p> : error ? <p role="alert">{error}</p>
        : card && !scopeMatches ? <p role="alert">Saved SBOM evidence belongs to another scope. Refresh the evidence.</p>
        : !available ? <p role="status">{card?.provenance?.reason || card?.description || 'No current SBOM verification inventory is available for this scope.'}</p>
        : !valid ? <p role="alert">Saved SBOM evidence is malformed or belongs to another scope. Refresh the evidence.</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p>
          <p>{entries.length} of {total} verified SBOM release assets shown.</p>
          {total === 0 && <p>No verified declared JSON SBOM assets were found in this complete inventory.</p>}
          <table className="dm-table"><caption>Verification scope and limits</caption><tbody>
            {card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{ overflowWrap: 'anywhere' }}>{detail.value}</td></tr>)}
          </tbody></table>
          <ol>{entries.map(entry => <li key={`${entry.project_id}:${entry.repository}:${entry.release_id}:${entry.asset_id}`} style={{ marginBottom: 20, overflowWrap: 'anywhere' }}>
            <h4>{entry.project_name} / {entry.asset_name}</h4>
            <p>Repository: {entry.repository} / Release: {entry.tag_name}</p>
            <p>SHA-256: <code style={{ overflowWrap: 'anywhere', whiteSpace: 'normal' }}>{entry.sha256}</code></p>
            <p>Format: {entry.sbom_format} {entry.format_version} / Components in parsed document: {entry.component_count}</p>
            <p>Verified signer: {entry.signer}</p><p>Verified at: {entry.verified_at}</p>
          </li>)}</ol>
        </>}
      <p>This verifies the bytes of declared JSON SBOM release assets against GitHub immutable-release attestations. It does not establish build provenance, an SPDX predicate attestation, component completeness or an expected-component baseline.</p>
      <p>Refresh reads saved evidence. It does not start a provider sync, sign files, change permissions or publish a release.</p>
    </ModalShell>
  </section>;
}
