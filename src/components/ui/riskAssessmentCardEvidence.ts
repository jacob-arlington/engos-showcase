import type { SeedCard } from './ApiSeedSurface';

// Reject mismatched or malformed values before they reach either the card or Ask RI.
export function hasValidRiskAssessmentCard(card: SeedCard, projectId: string | null, workspaceId: string | null): boolean {
  const provenance = card.provenance;
  const strategic = card.title === 'Strategic Risk Assessment';
  if (!['Risk Assessment','Strategic Risk Assessment'].includes(card.title) || (provenance?.project_id ?? null) !== projectId
      || (provenance?.workspace_id ?? null) !== workspaceId || typeof card.metric?.value !== 'string') return false;
  if (card.metric.value === 'N/A') return true;
  const count = provenance?.record_count;
  if (!workspaceId || provenance?.source !== (strategic ? 'persisted_strategic_risks_and_versioned_review_policy' : 'persisted_owned_risks_and_versioned_review_policy')
      || typeof count !== 'number' || !Number.isInteger(count) || count < 0) return false;
  if (!projectId) return card.metric.value === String(count) && card.metric.label === 'recorded open risks';
  if (count === 0) return card.metric.value === '0' && card.metric.label === 'recorded open risks';
  return ['Low', 'Medium', 'High'].includes(card.metric.value) && card.metric.label === 'highest recorded risk band';
}
