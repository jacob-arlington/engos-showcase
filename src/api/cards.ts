import { apiRequest } from './client';

export interface ProjectCardReadinessItem {
  title: string;
  status: 'measured' | 'needs_data' | 'unmapped';
  mapping_status: 'mapped' | 'unmapped';
  label: string;
  source: string;
  formula: string;
  reason: string | null;
  data_requirement?: string | null;
}

export interface ProjectCardReadinessReport {
  project_id: string;
  calculated_at: string;
  total: number;
  measured: number;
  needs_data: number;
  mapped: number;
  unmapped: number;
  cards: ProjectCardReadinessItem[];
}

export async function getProjectCardReadiness(projectId: string, cardTitles: readonly string[]): Promise<ProjectCardReadinessReport> {
  return apiRequest<ProjectCardReadinessReport>(
    `/projects/${encodeURIComponent(projectId)}/card-readiness`,
    { method: 'POST', body: JSON.stringify({ card_titles: cardTitles }), cache: 'no-store' },
  );
}
