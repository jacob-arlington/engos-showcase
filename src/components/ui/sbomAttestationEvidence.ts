import type { SeedCard } from './ApiSeedSurface';

// Both cards read the same verified GitHub SBOM release-asset inventory.
export const SBOM_ATTESTATION_TITLES = ['SBOM Attestation', 'SBOM & Artifact Signing'];

export function isSBOMAttestationTitle(title: string | undefined): boolean {
  return !!title && SBOM_ATTESTATION_TITLES.includes(title);
}

export function isScopedSBOMCard(card: SeedCard | undefined, projectId: string | null, workspaceId: string | null): boolean {
  return isSBOMAttestationTitle(card?.title) && (card?.provenance?.workspace_id ?? null) === workspaceId
    && (card?.provenance?.project_id ?? null) === projectId;
}

export function hasValidSBOMAttestations(card: SeedCard | undefined, projectId: string | null, workspaceId: string | null): boolean {
  if (!workspaceId || !isScopedSBOMCard(card, projectId, workspaceId) || !card) return false;
  const entries = card.sbom_attestations, total = card.sbom_attestations_total;
  return Array.isArray(entries) && entries.length <= 50
    && typeof total === 'number' && Number.isInteger(total) && total >= 0 && card.metric.value === String(total)
    && (card.sbom_attestations_truncated === true ? total > 50 && entries.length === 50 : card.sbom_attestations_truncated === false && total === entries.length)
    && entries.every(entry => entry && ['project_id', 'workspace_id', 'project_name', 'repository', 'tag_name', 'release_id', 'asset_id', 'asset_name', 'sha256', 'sbom_format', 'format_version', 'signer', 'verified_at'].every(key => typeof entry[key as keyof typeof entry] === 'string' && entry[key as keyof typeof entry] !== '')
      && entry.workspace_id === workspaceId && (!projectId || entry.project_id === projectId)
      && /^[a-f0-9]{64}$/.test(entry.sha256) && Number.isInteger(entry.component_count) && entry.component_count >= 0
      && entry.signer === 'https://dotcom.releases.github.com' && ['spdx', 'cyclonedx'].includes(entry.sbom_format)
      && Number.isFinite(Date.parse(entry.verified_at)))
    && new Set(entries.map(entry => `${entry.project_id}:${entry.repository}:${entry.release_id}:${entry.asset_id}`)).size === entries.length;
}
