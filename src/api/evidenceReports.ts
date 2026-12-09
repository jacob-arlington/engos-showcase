import { apiBlob, apiRequest } from './client';

export interface ReportSection {
  title: string; value: string; label: string; available: boolean; description: string; reason: string;
  metric_id: string; additional_details: number; details: Array<{label: string; value: string}>;
  provenance: Record<string,string>;
}
export interface EvidenceSnapshot {
  version: string; workspace_id: string; project_id: string | null; scope_name: string;
  project_slug: string | null; workspace_name: string; started_at: string; captured_at: string;
  created_by_name: string; title: string; note: string; measured_sections: number; total_sections: number;
  sections: ReportSection[]; measurement_limit: string;
}
export interface SavedReport {
  id: string; workspace_id: string; project_id: string | null; title: string; created_at: string;
  fingerprint: string; scope_name: string; measured_sections: number; total_sections: number;
  schedule_id: string | null; scheduled_for: string | null; snapshot?: EvidenceSnapshot;
}
export interface ReportInventory {
  workspace_id: string; project_id: string | null; can_manage: boolean; reports: SavedReport[]; total: number; next_cursor: string | null;
}
export interface ReportSchedule {
  id: string; workspace_id: string; project_id: string | null; title: string; note: string; scope_name: string;
  cadence: 'daily' | 'weekly'; status: 'active' | 'paused'; version: number; next_run_at: string;
  last_run_at: string | null; retry_after: string | null; last_error: string | null;
}
export interface ScheduleInventory {
  workspace_id: string; project_id: string | null; can_manage: boolean; schedules: ReportSchedule[]; truncated: boolean;
}
export const reportPath = (projectId: string | null, workspaceId: string | null) => projectId
  ? `/projects/${encodeURIComponent(projectId)}` : workspaceId ? `/workspaces/${encodeURIComponent(workspaceId)}` : '';
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const date = (value: unknown) => typeof value === 'string' && Number.isFinite(Date.parse(value));
function scope(data: {workspace_id: string; project_id: string | null}, projectId: string | null, workspaceId: string | null) {
  if (!data || typeof data.workspace_id !== 'string' || workspaceId && data.workspace_id !== workspaceId
      || (projectId ? data.project_id !== projectId : data.project_id !== null)) {
    throw new Error('Report response did not match the selected scope.');
  }
}
function rowValid(row: SavedReport, projectId: string | null, workspaceId: string) {
  return row && uuid.test(row.id) && typeof row.workspace_id === 'string' && row.workspace_id === workspaceId
    && (row.project_id === null || typeof row.project_id === 'string') && (!projectId || row.project_id === projectId)
    && typeof row.title === 'string' && typeof row.scope_name === 'string' && date(row.created_at)
    && /^[0-9a-f]{64}$/.test(row.fingerprint) && Number.isInteger(row.total_sections) && row.total_sections === 12
    && Number.isInteger(row.measured_sections) && row.measured_sections >= 0 && row.measured_sections <= row.total_sections;
}
export async function getReports(projectId: string | null, workspaceId: string | null, signal: AbortSignal, before?: string) {
  const data = await apiRequest<ReportInventory>(`${reportPath(projectId,workspaceId)}/executive-reports${before ? `?before=${encodeURIComponent(before)}` : ''}`, {signal});
  scope(data,projectId,workspaceId);
  if (typeof data.can_manage !== 'boolean' || !Array.isArray(data.reports) || data.reports.length > 50
      || !Number.isInteger(data.total) || data.total < data.reports.length || data.next_cursor !== null && !uuid.test(data.next_cursor)
      || new Set(data.reports.map(row=>row.id)).size !== data.reports.length || data.reports.some(row=>!rowValid(row,projectId,data.workspace_id))) {
    throw new Error('Saved report inventory is invalid.');
  }
  return data;
}
function validateReport(data: SavedReport, projectId: string | null, workspaceId: string | null) {
  if (!rowValid(data,projectId,workspaceId || data?.workspace_id)) throw new Error('Saved report scope is invalid.');
  const snapshot = data.snapshot;
  if (!snapshot || snapshot.version !== 'evidence-summary-v1' || snapshot.workspace_id !== data.workspace_id || snapshot.project_id !== data.project_id
      || !date(snapshot.started_at) || !date(snapshot.captured_at) || typeof snapshot.note !== 'string' || snapshot.title !== data.title
      || snapshot.scope_name !== data.scope_name
      || typeof snapshot.measurement_limit !== 'string' || typeof snapshot.created_by_name !== 'string'
      || !Array.isArray(snapshot.sections) || snapshot.sections.length !== data.total_sections || snapshot.total_sections !== data.total_sections
      || snapshot.measured_sections !== data.measured_sections || snapshot.sections.filter(section=>section.available).length !== data.measured_sections
      || snapshot.sections.some(section=>!section || typeof section.title !== 'string' || typeof section.value !== 'string'
        || typeof section.description !== 'string' || typeof section.reason !== 'string' || typeof section.label !== 'string'
        || section.available !== !section.value.startsWith('N/A') || !Array.isArray(section.details) || section.details.length > 20
        || section.details.some(item=>!item || typeof item.label !== 'string' || typeof item.value !== 'string')
        || !section.provenance || Object.values(section.provenance).some(value=>typeof value !== 'string'))) {
    throw new Error('Saved report did not match its evidence contract.');
  }
  return data;
}
export async function getReport(projectId: string | null, workspaceId: string | null, id: string, signal: AbortSignal) {
  const data = await apiRequest<SavedReport>(`${reportPath(projectId,workspaceId)}/executive-reports/${encodeURIComponent(id)}`, {signal});
  if (data.id !== id) throw new Error('The server returned a different report.');
  return validateReport(data,projectId,workspaceId);
}
export async function createReport(projectId: string | null, workspaceId: string | null, payload: {request_id: string; title: string; note: string}) {
  return validateReport(await apiRequest<SavedReport>(`${reportPath(projectId,workspaceId)}/executive-reports`, {
    method:'POST',body:JSON.stringify(payload)}),projectId,workspaceId);
}
export async function getSchedules(projectId: string | null, workspaceId: string | null, signal: AbortSignal) {
  const data = await apiRequest<ScheduleInventory>(`${reportPath(projectId,workspaceId)}/report-schedules`, {signal});
  scope(data,projectId,workspaceId);
  if (!Array.isArray(data.schedules) || data.schedules.length > 100 || typeof data.can_manage !== 'boolean' || typeof data.truncated !== 'boolean'
      || data.schedules.some(row=>!row || !uuid.test(row.id) || row.workspace_id !== data.workspace_id || projectId && row.project_id !== projectId
        || !Number.isInteger(row.version) || row.version < 1 || !date(row.next_run_at) || !['active','paused'].includes(row.status)
        || !['daily','weekly'].includes(row.cadence) || typeof row.title !== 'string' || typeof row.note !== 'string')) {
    throw new Error('Report schedule inventory is invalid.');
  }
  return data;
}
export async function saveSchedule(projectId: string | null, workspaceId: string | null, payload: {
  title: string; note: string; cadence: 'daily' | 'weekly'; next_run_at: string; request_id?: string; version?: number;
}, id?: string) {
  await apiRequest(`${reportPath(projectId,workspaceId)}/report-schedules${id ? '/'+encodeURIComponent(id) : ''}`, {
    method:id?'PUT':'POST',body:JSON.stringify(payload)});
}
export async function setScheduleStatus(projectId: string | null, workspaceId: string | null, row: ReportSchedule, status: 'active' | 'paused') {
  await apiRequest(`${reportPath(projectId,workspaceId)}/report-schedules/${encodeURIComponent(row.id)}/status`, {
    method:'PUT',body:JSON.stringify({version:row.version,status})});
}
export async function reportPDF(projectId: string | null, workspaceId: string | null, id: string, signal: AbortSignal) {
  const blob = await apiBlob(`${reportPath(projectId,workspaceId)}/executive-reports/${encodeURIComponent(id)}/pdf`, {signal});
  if (blob.type.split(';')[0] !== 'application/pdf' || blob.size > 5*1024*1024 || await blob.slice(0,5).text() !== '%PDF-') {
    throw new Error('The report export was not a valid bounded PDF response.');
  }
  return blob;
}
