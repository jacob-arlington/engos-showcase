import type { ProjectCardSet, RoleId } from '../../types';
import { allProjectsCards } from './allProjects';
import { allProjectsBACards } from './allProjects.ba';
import { allProjectsQACards } from './allProjects.qa';
import { allProjectsRMCards } from './allProjects.rm';
import { allProjectsEMCards } from './allProjects.em';
import { allProjectsStakeholderCards } from './allProjects.stakeholder';
import { allProjectsSDETCards } from './allProjects.sdet';
import { allProjectsDevSecOpsCards } from './allProjects.devsecops';
import { allProjectsAdminCards } from './allProjects.admin';
import { PROJECT_META, ALL_PROJECTS_NAME } from '../projectMeta';
import { qaCardsForRole } from './qaRoleCards';

// Lazy imports — Vite needs explicit string-literal paths for static analysis.
const projectCardModules: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub'),
  [PROJECT_META.worknest.name]:         () => import('./worknest'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2'),
};

const projectCardModulesBA: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.ba'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.ba'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.ba'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.ba'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.ba'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.ba'),
};

const projectCardModulesQA: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.qa'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.qa'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.qa'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.qa'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.qa'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.qa'),
};

const projectCardModulesRM: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.rm'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.rm'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.rm'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.rm'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.rm'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.rm'),
};

const projectCardModulesSDET: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.sdet'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.sdet'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.sdet'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.sdet'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.sdet'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.sdet'),
};

const projectCardModulesDevSecOps: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.devsecops'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.devsecops'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.devsecops'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.devsecops'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.devsecops'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.devsecops'),
};

const projectCardModulesEM: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.em'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.em'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.em'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.em'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.em'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.em'),
};

const projectCardModulesStakeholder: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.stakeholder'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.stakeholder'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.stakeholder'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.stakeholder'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.stakeholder'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.stakeholder'),
};

// Cache loaded card sets so we don't re-import on every render
const cache = new Map<string, ProjectCardSet>();
cache.set(ALL_PROJECTS_NAME,                    allProjectsCards);
cache.set(`${ALL_PROJECTS_NAME}::BA`,           allProjectsBACards);
cache.set(`${ALL_PROJECTS_NAME}::QA`,           qaCardsForRole(allProjectsQACards, 'QA Engineer'));
cache.set(`${ALL_PROJECTS_NAME}::QALead`,       qaCardsForRole(allProjectsQACards, 'QA Lead'));
cache.set(`${ALL_PROJECTS_NAME}::RM`,           allProjectsRMCards);
cache.set(`${ALL_PROJECTS_NAME}::EM`,           allProjectsEMCards);
cache.set(`${ALL_PROJECTS_NAME}::Stakeholder`,  allProjectsStakeholderCards);
cache.set(`${ALL_PROJECTS_NAME}::SDET`,         allProjectsSDETCards);
cache.set(`${ALL_PROJECTS_NAME}::DevSecOps`,    allProjectsDevSecOpsCards);
cache.set(`${ALL_PROJECTS_NAME}::Admin`,        allProjectsAdminCards);

/** Build a cache key — role-aware so role-specific cards don't collide */
function cacheKey(projectName: string, role?: RoleId): string {
  switch (role) {
    case 'BA / PO':         return `${projectName}::BA`;
    case 'QA Engineer':     return `${projectName}::QA`;
    case 'QA Lead':         return `${projectName}::QALead`;
    case 'Release Manager': return `${projectName}::RM`;
    case 'Eng Manager':     return `${projectName}::EM`;
    case 'Stakeholder':     return `${projectName}::Stakeholder`;
    case 'SDET':            return `${projectName}::SDET`;
    case 'DevSecOps':       return `${projectName}::DevSecOps`;
    case 'Super Admin':
    case 'Admin':           return `${projectName}::Admin`;
    default:                return projectName;
  }
}

/** Role-specific fallback card set when no project-specific module exists */
function fallbackCards(role?: RoleId): ProjectCardSet {
  switch (role) {
    case 'BA / PO':         return allProjectsBACards;
    case 'QA Engineer':     return allProjectsQACards;
    case 'QA Lead':         return qaCardsForRole(allProjectsQACards, 'QA Lead');
    case 'Release Manager': return allProjectsRMCards;
    case 'Eng Manager':     return allProjectsEMCards;
    case 'Stakeholder':     return allProjectsStakeholderCards;
    case 'SDET':            return allProjectsSDETCards;
    case 'DevSecOps':       return allProjectsDevSecOpsCards;
    case 'Admin':           return allProjectsAdminCards;
    default:                return allProjectsCards;
  }
}

/** Pick the project module map for the given role */
function moduleMap(role?: RoleId): Record<string, () => Promise<{ default: ProjectCardSet }>> {
  switch (role) {
    case 'BA / PO':         return projectCardModulesBA;
    case 'QA Engineer':     return projectCardModulesQA;
    case 'QA Lead':         return projectCardModulesQA;
    case 'Release Manager': return projectCardModulesRM;
    case 'Eng Manager':     return projectCardModulesEM;
    case 'Stakeholder':     return projectCardModulesStakeholder;
    case 'SDET':            return projectCardModulesSDET;
    case 'DevSecOps':       return projectCardModulesDevSecOps;
    default:                return projectCardModules;
  }
}

/**
 * Returns the ProjectCardSet for a given project name.
 * Loads a role-specific card set when available, otherwise falls back to
 * the role's "All Projects" card set (not the generic developer cards).
 */
export async function getProjectCards(projectName: string, role?: RoleId): Promise<ProjectCardSet> {
  const key = cacheKey(projectName, role);
  if (cache.has(key)) {
    return cache.get(key)!;
  }

  // Both admin personas use the read-only oversight catalog.
  if (role === 'Admin' || role === 'Super Admin') {
    const cards = projectName === ALL_PROJECTS_NAME
      ? allProjectsAdminCards
      : { ...allProjectsAdminCards, projectName };
    cache.set(key, cards);
    return cards;
  }

  // Try the role-specific module map first
  const map = moduleMap(role);
  const loader = map[projectName];
  if (loader) {
    try {
      const mod = await loader();
      const cards = role === 'QA Engineer' || role === 'QA Lead'
        ? qaCardsForRole(mod.default, role)
        : mod.default;
      cache.set(key, cards);
      return cards;
    } catch { /* fall through */ }
  }

  // For roles without a project-specific set, return the role's allProjects cards
  if (role && role !== 'Developer') {
    const fallback = fallbackCards(role);
    return role === 'QA Engineer' ? qaCardsForRole(fallback, role) : fallback;
  }

  // Developer / Admin: try generic module, then generic allProjects
  const genericLoader = projectCardModules[projectName];
  if (genericLoader) {
    try {
      const mod = await genericLoader();
      cache.set(key, mod.default);
      return mod.default;
    } catch { /* fall through */ }
  }

  return allProjectsCards;
}

/**
 * Synchronous version for cases where we know the card set is already cached.
 * Returns null if not cached — caller should fall back to loading state.
 */
export function getCachedProjectCards(projectName: string, role?: RoleId): ProjectCardSet | null {
  const key = cacheKey(projectName, role);
  return cache.get(key) ?? null;
}
