import type { SeedCard } from './ApiSeedSurface';

export const QUALITY_EVIDENCE_CATEGORIES = [
  'Requirement traceability', 'Automated QA execution', 'Security & compliance evidence', 'UAT & human sign-off',
] as const;

const csvCell = (value: string) => {
  const safe = /^\s*[=+\-@]/.test(value) ? `'${value}` : value;
  return `"${safe.replace(/"/g, '""')}"`;
};

export function qualitySnapshotCsv(card: SeedCard | undefined, projectId: string | null, workspaceId: string | null, scopeName: string): string | null {
  const provenance = card?.provenance;
  if (!card || card.title !== 'Quality Evidence Snapshot' || (!projectId && !workspaceId)
    || typeof provenance?.workspace_id !== 'string' || !provenance.workspace_id
    || (workspaceId && provenance.workspace_id !== workspaceId)
    || (projectId ? provenance.project_id !== projectId : provenance.project_id != null)
    || typeof scopeName !== 'string' || typeof provenance.source !== 'string'
    || (provenance.formula != null && typeof provenance.formula !== 'string')
    || (provenance.calculated_at != null && typeof provenance.calculated_at !== 'string')
    || typeof card.metric?.value !== 'string' || typeof card.metric.label !== 'string'
    || typeof card.description !== 'string' || !Array.isArray(card.details)) return null;
  const details = QUALITY_EVIDENCE_CATEGORIES.map(label => card.details!.filter(detail => detail.label === label));
  if (details.some(matches => matches.length !== 1 || typeof matches[0].value !== 'string')) return null;
  const rows = [
    ['Field', 'Value'],
    ['Scope', scopeName], ['Project ID', projectId ?? 'All projects in workspace'], ['Workspace ID', provenance.workspace_id],
    ['Snapshot', card.metric.value], ['Metric', card.metric.label],
    ...details.map(matches => [matches[0].label, matches[0].value]),
    ['Description', card.description], ['Source', provenance.source || 'Unavailable'],
    ['Calculation', provenance.formula || 'Unavailable'], ['Calculated at', provenance.calculated_at || 'Unavailable'],
    ['Interpretation', 'Evidence presence only; not a release decision, compliance verdict, or test-pass score.'],
  ];
  return rows.map(row => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
}
