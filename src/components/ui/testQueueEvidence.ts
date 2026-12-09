import type { SeedCard } from './ApiSeedSurface';

export function hasValidTestQueue(card: SeedCard, projectId: string | null, workspaceId: string | null): boolean {
  const cardWorkspace = card.provenance?.workspace_id;
  if ((!projectId && !workspaceId) || typeof cardWorkspace !== 'string' || !cardWorkspace
    || (workspaceId && cardWorkspace !== workspaceId) || (projectId
      ? card.provenance?.project_id !== projectId : card.provenance?.project_id != null)) return false;
  const value = card.metric?.value;
  if (typeof value !== 'string') return false;
  if (value.startsWith('N/A')) return !card.test_cases?.length;
  if (!/^(0|[1-9]\d*)$/.test(value) || !Array.isArray(card.test_cases) || card.test_cases.length !== Number(value)) return false;
  const ids = new Set<string>();
  return card.test_cases.every(item => {
    if (!item || typeof item.source_record_id !== 'string' || !item.source_record_id || ids.has(item.source_record_id)
      || typeof item.project_id !== 'string' || !item.project_id || item.workspace_id !== cardWorkspace
      || (projectId && item.project_id !== projectId) || typeof item.id !== 'string' || typeof item.title !== 'string'
      || typeof item.project !== 'string' || typeof item.status !== 'string' || typeof item.provider !== 'string'
      || (item.url !== null && typeof item.url !== 'string')) return false;
    ids.add(item.source_record_id);
    return true;
  });
}
