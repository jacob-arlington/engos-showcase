import type { ProjectCardSet, RoleId } from '../../types';
import { allProjectsQualityCards } from './allProjects';
import { PROJECT_META, ALL_PROJECTS_NAME } from '../projectMeta';
import { allProjectsQACards } from '../projectCards/allProjects.qa';
import { allProjectsSDETCards } from '../projectCards/allProjects.sdet';
import { allProjectsDevSecOpsCards } from '../projectCards/allProjects.devsecops';
import { qaCardsForRole } from '../projectCards/qaRoleCards';

const qualityCardModules: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub'),
  [PROJECT_META.worknest.name]:         () => import('./worknest'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2'),
};

const qualityCardModulesBA: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.ba'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.ba'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.ba'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.ba'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.ba'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.ba'),
};

const qualityCardModulesQA: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('../projectCards/flowline.qa'),
  [PROJECT_META.insightedge.name]:        () => import('../projectCards/insightedge.qa'),
  [PROJECT_META.talentHub.name]:  () => import('../projectCards/talentHub.qa'),
  [PROJECT_META.worknest.name]:         () => import('../projectCards/worknest.qa'),
  [PROJECT_META.grantsPortal.name]:      () => import('../projectCards/grantsPortal.qa'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('../projectCards/erpUpgradeQ2.qa'),
};

const qualityCardModulesSDET: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('../projectCards/flowline.sdet'),
  [PROJECT_META.insightedge.name]:        () => import('../projectCards/insightedge.sdet'),
  [PROJECT_META.talentHub.name]:  () => import('../projectCards/talentHub.sdet'),
  [PROJECT_META.worknest.name]:         () => import('../projectCards/worknest.sdet'),
  [PROJECT_META.grantsPortal.name]:      () => import('../projectCards/grantsPortal.sdet'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('../projectCards/erpUpgradeQ2.sdet'),
};

const qualityCardModulesDevSecOps: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('../projectCards/flowline.devsecops'),
  [PROJECT_META.insightedge.name]:        () => import('../projectCards/insightedge.devsecops'),
  [PROJECT_META.talentHub.name]:  () => import('../projectCards/talentHub.devsecops'),
  [PROJECT_META.worknest.name]:         () => import('../projectCards/worknest.devsecops'),
  [PROJECT_META.grantsPortal.name]:      () => import('../projectCards/grantsPortal.devsecops'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('../projectCards/erpUpgradeQ2.devsecops'),
};

const cache = new Map<string, ProjectCardSet>();
cache.set(ALL_PROJECTS_NAME,          allProjectsQualityCards);
cache.set(`${ALL_PROJECTS_NAME}::QUALITY::QA`, qaCardsForRole(allProjectsQACards, 'QA Engineer'));
cache.set(`${ALL_PROJECTS_NAME}::QUALITY::QALead`, qaCardsForRole(allProjectsQACards, 'QA Lead'));
cache.set(`${ALL_PROJECTS_NAME}::SDET`, allProjectsSDETCards);
cache.set(`${ALL_PROJECTS_NAME}::DevSecOps`, allProjectsDevSecOpsCards);

function cacheKey(projectName: string, role?: RoleId): string {
  if (role === 'BA / PO')     return `${projectName}::QUALITY::BA`;
  if (role === 'QA Engineer') return `${projectName}::QUALITY::QA`;
  if (role === 'QA Lead')     return `${projectName}::QUALITY::QALead`;
  if (role === 'SDET')        return `${projectName}::QUALITY::SDET`;
  if (role === 'DevSecOps')   return `${projectName}::QUALITY::DevSecOps`;
  return `${projectName}::QUALITY`;
}

export async function getQualityCards(projectName: string, role?: RoleId): Promise<ProjectCardSet> {
  const key = cacheKey(projectName, role);
  if (cache.has(key)) return cache.get(key)!;

  if (role === 'QA Engineer' || role === 'QA Lead') {
    const loader = qualityCardModulesQA[projectName];
    if (loader) {
      try {
        const mod = await loader();
        const cards = qaCardsForRole(mod.default, role);
        cache.set(key, cards);
        return cards;
      } catch { /* fall through to default */ }
    }
    const cards = qaCardsForRole(allProjectsQACards, role);
    cache.set(key, cards);
    return cards;
  }

  if (role === 'SDET') {
    const loader = qualityCardModulesSDET[projectName];
    if (loader) {
      try {
        const mod = await loader();
        cache.set(key, mod.default);
        return mod.default;
      } catch { /* fall through to default */ }
    }
    cache.set(key, allProjectsSDETCards);
    return allProjectsSDETCards;
  }

  if (role === 'DevSecOps') {
    const loader = qualityCardModulesDevSecOps[projectName];
    if (loader) {
      try {
        const mod = await loader();
        cache.set(key, mod.default);
        return mod.default;
      } catch { /* fall through to the role-specific aggregate set */ }
    }
    cache.set(key, allProjectsDevSecOpsCards);
    return allProjectsDevSecOpsCards;
  }

  const map = role === 'BA / PO' ? qualityCardModulesBA : qualityCardModules;
  const loader = map[projectName];
  if (loader) {
    try {
      const mod = await loader();
      cache.set(key, mod.default);
      return mod.default;
    } catch { /* fall through to default */ }
  }

  cache.set(key, allProjectsQualityCards);
  return allProjectsQualityCards;
}
