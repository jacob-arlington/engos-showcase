import type { ProjectCardSet } from '../../types';
import { allProjectsDevCards } from './allProjects';
import { PROJECT_META, ALL_PROJECTS_NAME } from '../projectMeta';

const devCardModules: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub'),
  [PROJECT_META.worknest.name]:         () => import('./worknest'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2'),
};

const cache = new Map<string, ProjectCardSet>();
cache.set(ALL_PROJECTS_NAME, allProjectsDevCards);

function cacheKey(projectName: string): string {
  return `${projectName}::DEV`;
}

export async function getDevelopmentCards(projectName: string): Promise<ProjectCardSet> {
  const key = cacheKey(projectName);
  if (cache.has(key)) return cache.get(key)!;

  const loader = devCardModules[projectName];
  if (loader) {
    try {
      const mod = await loader();
      cache.set(key, mod.default);
      return mod.default;
    } catch { /* fall through to default */ }
  }

  cache.set(key, allProjectsDevCards);
  return allProjectsDevCards;
}
