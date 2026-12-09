import { apiRequest } from './client';

type Scope = { project_id: string | null; workspace_id: string };
export type RiskDomain = 'general' | 'strategic';
export type RiskDefinition = { impact_labels: string[]; likelihood_labels: string[]; low_max: number; high_min: number; max_review_age_days: number };
export type RiskPolicy = Scope & { domain?: RiskDomain; id: string; version: number; name: string; rationale: string; approved_by: string; created_at: string; definition: RiskDefinition };
export type RiskSource = Scope & { id: string; external_id: string; title: string };
export type RiskOwner = { id: string; workspace_id: string; name: string };
export type RiskReview = Scope & { id: string; risk_id: string; version: number; policy_id: string; owner_id: string | null; owner_name: string;
  reviewed_by: string; impact: number; likelihood: number; score: number; band: 'low' | 'medium' | 'high'; rationale: string;
  mitigation_plan: string; source_was_linked: boolean; source_record_id: string | null; created_at: string; due_at: string };
export type RiskItem = Scope & { domain?: RiskDomain; id: string; version: number; title: string; description: string; status: 'open' | 'closed';
  owner_id: string | null; owner_name: string; source_record_id: string | null; source: RiskSource | null; review: RiskReview | null;
  review_current: boolean; review_reason: string | null; can_review: boolean; created_at: string; updated_at: string };
export type RiskSummary = { recorded_open: number; current_reviews: number; needs_review: number; highest_band: 'low' | 'medium' | 'high' | null };
export type RiskProject = Scope & { domain?: RiskDomain; project_id: string; can_manage: boolean; policy: RiskPolicy | null; risks: RiskItem[]; summary: RiskSummary; limit: string };
export type RiskWorkspace = Scope & { domain?: RiskDomain; project_id: null; can_manage: false; read_only: true; projects: Array<Scope & { project_id: string; project_name: string; policy_version: number | null; summary: RiskSummary }>;
  summary: { projects: number; configured_projects: number; recorded_open: number; current_reviews: number; needs_review: number }; limit: string };
export type RiskFields = { title: string; description: string; owner_id: string; source_record_id: string | null };
export type RiskReviewFields = { expected_version: number; policy_version: number; impact: number; likelihood: number; rationale: string; mitigation_plan: string; due_at: string };

const text = (value: unknown): value is string => typeof value === 'string' && value.length > 0;
const nullable = (value: unknown) => value === null || text(value);
const count = (value: unknown): value is number => Number.isInteger(value) && Number(value) >= 0;
const positive = (value: unknown): value is number => count(value) && value > 0;
const date = (value: unknown) => typeof value === 'string' && Number.isFinite(Date.parse(value));
const scope = (row: Scope, project: string | null, workspace: string | null) => !!row && row.project_id === project
  && text(row.workspace_id) && (!workspace || row.workspace_id === workspace);
const unique = (ids: string[]) => new Set(ids).size === ids.length;
const validDomain = (value: RiskDomain | undefined, expected: RiskDomain) => value === expected || expected === 'general' && value === undefined;
const domainQuery = (domain: RiskDomain) => domain === 'general' ? '' : '?domain=strategic';
const validDefinition = (row: RiskDefinition) => !!row && [row.impact_labels, row.likelihood_labels].every(labels => Array.isArray(labels)
  && labels.length === 5 && labels.every(label => text(label) && label.trim().length > 0 && label.length <= 80) && unique(labels.map(label => label.trim().toLocaleLowerCase())))
  && positive(row.low_max) && positive(row.high_min) && row.low_max < row.high_min && row.high_min <= 25
  && positive(row.max_review_age_days) && row.max_review_age_days <= 365
  && [1,2,3,4,5].some(impact => [1,2,3,4,5].some(likelihood => row.low_max < impact * likelihood && impact * likelihood < row.high_min));
const validPolicy = (row: RiskPolicy, project: string, workspace: string) => !!row && scope(row, project, workspace)
  && text(row.id) && positive(row.version) && text(row.name) && text(row.rationale) && text(row.approved_by) && date(row.created_at) && validDefinition(row.definition);
const validReview = (row: RiskReview, project: string, workspace: string, risk: string) => !!row && scope(row, project, workspace)
  && row.risk_id === risk && text(row.id) && text(row.policy_id) && positive(row.version) && nullable(row.owner_id) && text(row.owner_name)
  && text(row.reviewed_by) && positive(row.impact) && row.impact <= 5 && positive(row.likelihood) && row.likelihood <= 5
  && row.score === row.impact * row.likelihood && ['low','medium','high'].includes(row.band) && text(row.rationale) && text(row.mitigation_plan)
  && typeof row.source_was_linked === 'boolean' && nullable(row.source_record_id) && date(row.created_at) && date(row.due_at)
  && Date.parse(row.due_at) >= Date.parse(row.created_at);
const validSource = (row: RiskSource, project: string, workspace: string) => !!row && scope(row, project, workspace)
  && text(row.id) && text(row.external_id) && typeof row.title === 'string';
const validSummary = (row: RiskSummary) => !!row && count(row.recorded_open) && count(row.current_reviews) && count(row.needs_review)
  && row.current_reviews + row.needs_review === row.recorded_open && (row.highest_band === null || ['low','medium','high'].includes(row.highest_band));

function projectValid(data: RiskProject, project: string, workspace: string | null, domain: RiskDomain) {
  if (!scope(data, project, workspace) || !validDomain(data.domain,domain) || typeof data.can_manage !== 'boolean' || typeof data.limit !== 'string'
    || data.policy !== null && !validPolicy(data.policy, project, data.workspace_id)
    || data.policy !== null && !validDomain(data.policy.domain,domain)
    || !Array.isArray(data.risks) || data.risks.length > 500 || !validSummary(data.summary)) return false;
  const seen: string[] = [];
  for (const item of data.risks) {
    if (!item || !scope(item, project, data.workspace_id) || !validDomain(item.domain,domain) || !text(item.id) || !positive(item.version) || !text(item.title)
      || !text(item.description) || !['open','closed'].includes(item.status) || !nullable(item.owner_id) || !text(item.owner_name)
      || !nullable(item.source_record_id) || item.source !== null && (!validSource(item.source, project, data.workspace_id) || item.source.id !== item.source_record_id)
      || item.review !== null && !validReview(item.review, project, data.workspace_id, item.id)
      || typeof item.review_current !== 'boolean' || (item.review_reason !== null && typeof item.review_reason !== 'string')
      || typeof item.can_review !== 'boolean' || !date(item.created_at) || !date(item.updated_at)) return false;
    if (item.review_current) {
      const review = item.review, policy = data.policy;
      if (!review || !policy || item.review_reason !== null || review.version !== item.version || review.policy_id !== policy.id
        || review.owner_id !== item.owner_id || review.source_was_linked && (!item.source || review.source_record_id !== item.source.id)) return false;
      const expected = review.score <= policy.definition.low_max ? 'low' : review.score >= policy.definition.high_min ? 'high' : 'medium';
      if (review.band !== expected) return false;
    } else if (!text(item.review_reason)) return false;
    seen.push(item.id);
  }
  const open = data.risks.filter(item => item.status === 'open');
  const current = open.filter(item => item.review_current), missing = open.length - current.length;
  const rank = {low: 0, medium: 1, high: 2};
  const highest = !missing && current.length ? current.reduce((best, item) => rank[item.review!.band] > rank[best] ? item.review!.band : best, 'low' as 'low'|'medium'|'high') : null;
  return unique(seen) && data.summary.recorded_open === open.length && data.summary.current_reviews === current.length
    && data.summary.needs_review === missing && data.summary.highest_band === highest;
}

function workspaceValid(data: RiskWorkspace, workspace: string, domain: RiskDomain) {
  if (!scope(data, null, workspace) || !validDomain(data.domain,domain) || data.can_manage !== false || data.read_only !== true || typeof data.limit !== 'string'
    || !Array.isArray(data.projects) || data.projects.length > 100 || !data.summary) return false;
  const rows = data.projects;
  if (rows.some(row => !row || !text(row.project_id) || row.workspace_id !== workspace || !text(row.project_name)
    || row.policy_version !== null && !positive(row.policy_version) || !validSummary(row.summary))) return false;
  return unique(rows.map(row => row.project_id)) && data.summary.projects === rows.length
    && data.summary.configured_projects === rows.filter(row => row.policy_version !== null).length
    && data.summary.recorded_open === rows.reduce((sum,row) => sum + row.summary.recorded_open, 0)
    && data.summary.current_reviews === rows.reduce((sum,row) => sum + row.summary.current_reviews, 0)
    && data.summary.needs_review === rows.reduce((sum,row) => sum + row.summary.needs_review, 0);
}

export async function getRiskAssessments(project: string | null, workspace: string | null, signal: AbortSignal, domain: RiskDomain = 'general'): Promise<RiskProject | RiskWorkspace> {
  if (!project && !workspace) throw new Error('Select an authorized project or workspace.');
  const data = await apiRequest<RiskProject | RiskWorkspace>(`/${project ? 'projects/'+encodeURIComponent(project) : 'workspaces/'+encodeURIComponent(workspace!)}/risk-assessments${domainQuery(domain)}`, {signal});
  if (project ? !projectValid(data as RiskProject, project, workspace,domain) : !workspaceValid(data as RiskWorkspace, workspace!,domain))
    throw new Error('Risk evidence did not match the selected scope or response format.');
  return data;
}
export async function getRiskOwners(project: string, workspace: string, signal: AbortSignal) {
  const data = await apiRequest<Scope & {owners: RiskOwner[]}>(`/projects/${encodeURIComponent(project)}/risk-assessments/owners`, {signal});
  if (!scope(data, project, workspace) || !Array.isArray(data.owners) || data.owners.length > 500
    || data.owners.some(row => !row || !text(row.id) || !text(row.name) || row.workspace_id !== workspace)
    || !unique(data.owners.map(row => row.id))) throw new Error('The owner list did not match this workspace.');
  return data.owners;
}
export async function getRiskSources(project: string, workspace: string, signal: AbortSignal, after?: string) {
  const data = await apiRequest<Scope & {sources: RiskSource[]; next_cursor: string | null}>(`/projects/${encodeURIComponent(project)}/risk-assessments/source-options${after?'?after='+encodeURIComponent(after):''}`, {signal});
  if (!scope(data, project, workspace) || !Array.isArray(data.sources) || data.sources.length > 50
    || data.sources.some(row => !validSource(row, project, workspace)) || !unique(data.sources.map(row => row.id))
    || data.next_cursor !== null && (!text(data.next_cursor) || data.sources.at(-1)?.id !== data.next_cursor)) throw new Error('The source list did not match this project.');
  return data;
}
export async function saveRiskPolicy(project: string, workspace: string, expected: number, name: string, rationale: string, definition: RiskDefinition, domain: RiskDomain = 'general') {
  const data = await apiRequest<Scope & {policy: RiskPolicy}>(`/projects/${encodeURIComponent(project)}/risk-assessments/policies${domainQuery(domain)}`, {method:'POST', body:JSON.stringify({expected_version:expected,name,rationale,definition})});
  if (!scope(data, project, workspace) || !validPolicy(data.policy, project, workspace) || !validDomain(data.policy.domain,domain) || data.policy.version !== expected + 1
    || data.policy.definition.low_max !== definition.low_max || data.policy.definition.high_min !== definition.high_min
    || data.policy.definition.max_review_age_days !== definition.max_review_age_days
    || data.policy.definition.impact_labels.some((label, index) => label !== definition.impact_labels[index])
    || data.policy.definition.likelihood_labels.some((label, index) => label !== definition.likelihood_labels[index])) throw new Error('The saved policy did not match this project or version. Refresh to verify its outcome.');
  return data.policy;
}
export async function createRisk(project: string, workspace: string, fields: RiskFields, requestId: string, domain: RiskDomain = 'general') {
  const data = await apiRequest<Scope & {risk_id: string; replayed: boolean}>(`/projects/${encodeURIComponent(project)}/risk-assessments${domainQuery(domain)}`, {method:'POST', body:JSON.stringify({...fields,request_id:requestId})});
  if (!scope(data, project, workspace) || !text(data.risk_id) || typeof data.replayed !== 'boolean') throw new Error('The saved risk did not match this project. Refresh to verify its outcome.');
  return data.risk_id;
}
export async function updateRisk(project: string, workspace: string, risk: RiskItem, fields: RiskFields, status: RiskItem['status'], domain: RiskDomain = 'general') {
  const data = await apiRequest<Scope & {risk_id: string; version: number}>(`/projects/${encodeURIComponent(project)}/risk-assessments/${encodeURIComponent(risk.id)}${domainQuery(domain)}`, {method:'PUT', body:JSON.stringify({...fields,status,expected_version:risk.version})});
  if (!scope(data, project, workspace) || data.risk_id !== risk.id || data.version !== risk.version + 1) throw new Error('The updated risk did not match this project or version. Refresh to verify its outcome.');
}
export async function recordRiskReview(project: string, workspace: string, risk: RiskItem, policy: RiskPolicy, fields: RiskReviewFields, requestId: string, domain: RiskDomain = 'general') {
  const data = await apiRequest<Scope & {review: RiskReview; replayed: boolean}>(`/projects/${encodeURIComponent(project)}/risk-assessments/${encodeURIComponent(risk.id)}/reviews${domainQuery(domain)}`, {method:'POST', body:JSON.stringify({...fields,request_id:requestId})});
  const row = data.review, expectedBand = fields.impact * fields.likelihood <= policy.definition.low_max ? 'low' : fields.impact * fields.likelihood >= policy.definition.high_min ? 'high' : 'medium';
  if (!scope(data, project, workspace) || !validReview(row, project, workspace, risk.id) || row.version !== fields.expected_version + 1
    || row.policy_id !== policy.id || row.owner_id !== risk.owner_id || row.impact !== fields.impact || row.likelihood !== fields.likelihood
    || row.band !== expectedBand || typeof data.replayed !== 'boolean') throw new Error('The saved review did not match this risk or policy. Refresh to verify its outcome.');
  return row;
}
export async function getRiskHistory(project: string, workspace: string, risk: string, signal: AbortSignal, before?: string, domain: RiskDomain = 'general') {
  const params = new URLSearchParams(); if (domain !== 'general') params.set('domain',domain); if (before) params.set('before',before);
  const data = await apiRequest<Scope & {risk_id: string; reviews: RiskReview[]; next_cursor: string | null}>(`/projects/${encodeURIComponent(project)}/risk-assessments/${encodeURIComponent(risk)}/reviews${params.size?'?'+params:''}`, {signal});
  if (!scope(data, project, workspace) || data.risk_id !== risk || !Array.isArray(data.reviews) || data.reviews.length > 50
    || data.reviews.some(row => !validReview(row, project, workspace, risk)) || !unique(data.reviews.map(row => row.id))
    || data.next_cursor !== null && (!text(data.next_cursor) || data.reviews.at(-1)?.id !== data.next_cursor)) throw new Error('Review history did not match this risk.');
  return data;
}
