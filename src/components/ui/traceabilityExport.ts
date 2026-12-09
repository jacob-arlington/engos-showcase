import type {TraceabilityRequirement, TraceabilityReview} from '../../api/traceabilityReview';

type ReadPage = (after?:string) => Promise<TraceabilityReview>;

// Pages are independent reads, so reject visible changes instead of exporting a partial inventory.
export async function collectTraceabilityExport(read:ReadPage):Promise<TraceabilityReview> {
  let after:string|undefined, first:TraceabilityReview|undefined;
  const rows:TraceabilityRequirement[] = [], seen = new Set<string>();
  do {
    const page = await read(after);
    if (page.gaps_only || !page.workspace_id || !page.source || !page.calculated_at || !page.freshness_reason || page.read_only !== true || !Array.isArray(page.requirements) || !page.summary || !Number.isSafeInteger(page.summary.requirements) || page.summary.requirements < 0 || !Number.isSafeInteger(page.summary.linked_requirements) || page.summary.linked_requirements < 0 || (page.summary.coverage_percent !== null && (typeof page.summary.coverage_percent !== 'number' || !Number.isFinite(page.summary.coverage_percent))))
      throw new Error('Traceability inventory is incomplete. Refresh and try again.');
    if (first && (page.project_id !== first.project_id || page.workspace_id !== first.workspace_id || page.source !== first.source || JSON.stringify(page.summary) !== JSON.stringify(first.summary)))
      throw new Error('Traceability changed during export. Refresh and try again.');
    first ??= page;
    for (const row of page.requirements) {
      if (!row.id || !row.project_id || typeof row.title !== 'string' || typeof row.project_name !== 'string' || typeof row.status !== 'string' || typeof row.updated_at !== 'string' || [row.criteria,row.approved,row.links,row.unlinked_criteria,row.invalid_links].some(value=>!Number.isSafeInteger(value)||value<0) || seen.has(row.id) || (rows.length && row.id <= rows[rows.length-1].id) || (page.project_id && row.project_id !== page.project_id))
        throw new Error('Traceability pages are inconsistent. Refresh and try again.');
      seen.add(row.id); rows.push(row);
    }
    const next = page.next_cursor;
    if (next && (!page.requirements.length || next !== page.requirements[page.requirements.length-1].id || (after && next <= after)))
      throw new Error('Traceability pages are inconsistent. Refresh and try again.');
    if (rows.length > 10000) throw new Error('This inventory exceeds the 10,000 requirement export limit.');
    after = next ?? undefined;
  } while (after);
  if (!first || rows.length !== first.summary.requirements) throw new Error('Traceability inventory changed during export. Refresh and try again.');
  return {...first, requirements:rows, next_cursor:null};
}

const cell = (value:string|number|null|undefined) => {
  const text = value == null ? 'N/A' : String(value);
  return `"${(/^\s*[=+\-@]/.test(text) ? `'${text}` : text).replace(/"/g, '""')}"`;
};

export function traceabilityCsv(review:TraceabilityReview, scope:string):string {
  const rows:(string|number|null|undefined)[][] = [
    ['Saved requirement-to-criterion traceability'],
    ['Scope', scope], ['Workspace ID', review.workspace_id], ['Project ID', review.project_id ?? 'All workspace projects'],
    ['Source', review.source], ['First page observed at', review.calculated_at],
    ['Freshness', 'N/A', review.freshness_reason],
    ['Interpretation', 'Requirement-level counts only; not individual criterion links, test execution, approval, or compliance. Pages are read separately.'],
    ['Requirements', review.summary.requirements], ['Requirements linked', review.summary.linked_requirements],
    ['Structural coverage percent', review.summary.coverage_percent], [],
    ['Requirement ID','Project ID','Project','Requirement','Status','Updated at','Criteria','Approved criteria','Valid criterion links','Unlinked criteria','Invalid links'],
    ...review.requirements.map(row=>[row.id,row.project_id,row.project_name,row.title,row.status,row.updated_at,row.criteria,row.approved,row.links,row.unlinked_criteria,row.invalid_links]),
  ];
  return rows.map(row=>row.map(cell).join(',')).join('\r\n')+'\r\n';
}
