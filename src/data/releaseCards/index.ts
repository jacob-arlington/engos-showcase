import type { ProjectCardSet, RoleId } from '../../types';
import { allProjectsReleaseCards } from './allProjects';
import { PROJECT_META, ALL_PROJECTS_NAME } from '../projectMeta';
import { allProjectsRMCards } from '../projectCards/allProjects.rm';
import { allProjectsDevSecOpsReleaseCards } from './allProjects.devsecops';

const releaseCardModules: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub'),
  [PROJECT_META.worknest.name]:         () => import('./worknest'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2'),
};

const releaseCardModulesBA: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.ba'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.ba'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.ba'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.ba'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.ba'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.ba'),
};

const releaseCardModulesRM: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('../projectCards/flowline.rm'),
  [PROJECT_META.insightedge.name]:        () => import('../projectCards/insightedge.rm'),
  [PROJECT_META.talentHub.name]:  () => import('../projectCards/talentHub.rm'),
  [PROJECT_META.worknest.name]:         () => import('../projectCards/worknest.rm'),
  [PROJECT_META.grantsPortal.name]:      () => import('../projectCards/grantsPortal.rm'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('../projectCards/erpUpgradeQ2.rm'),
};

const cache = new Map<string, ProjectCardSet>();
cache.set(ALL_PROJECTS_NAME,          allProjectsReleaseCards);
cache.set(`${ALL_PROJECTS_NAME}::RELEASE::RM`, withReleaseDecision(allProjectsRMCards));
cache.set(`${ALL_PROJECTS_NAME}::RELEASE::DEVSECOPS`, allProjectsDevSecOpsReleaseCards);

function withReleaseDecision(source: ProjectCardSet): ProjectCardSet {
  return {
    ...source,
    sections: [...source.sections, {
      id: 'release-decision',
      title: 'Formal Release Decision',
      cards: [{
        id: 'release-go-no-go',
        title: 'Go / No-Go Decision',
        subtitle: 'Readiness evidence and accountable decision · preview only',
        icon: 'ShieldCheck',
        metric: { value: 'N/A', label: 'decision status' },
        description: 'Live gate evidence, approver identity, and a recorded release decision are not connected yet.',
        actions: [
          { label: 'Approval Queue', icon: 'List', onClick: 'release-governance--open' },
          { label: 'Record Decision', icon: 'ShieldCheck', onClick: 'release-governance--open' },
        ],
      }],
    }],
  };
}

function cacheKey(projectName: string, role?: RoleId): string {
  if (role === 'BA / PO')         return `${projectName}::RELEASE::BA`;
  if (role === 'Release Manager') return `${projectName}::RELEASE::RM`;
  if (role === 'DevSecOps')       return `${projectName}::RELEASE::DEVSECOPS`;
  return `${projectName}::RELEASE`;
}

export async function getReleaseCards(projectName: string, role?: RoleId): Promise<ProjectCardSet> {
  const key = cacheKey(projectName, role);
  if (cache.has(key)) return cache.get(key)!;

  if (role === 'DevSecOps') {
    const cards = projectName === ALL_PROJECTS_NAME
      ? allProjectsDevSecOpsReleaseCards
      : { ...allProjectsDevSecOpsReleaseCards, projectName };
    cache.set(key, cards);
    return cards;
  }

  if (role === 'Release Manager') {
    const loader = releaseCardModulesRM[projectName];
    if (loader) {
      try {
        const mod = await loader();
        const cards = withReleaseDecision(mod.default);
        cache.set(key, cards);
        return cards;
      } catch { /* fall through to default */ }
    }
    const cards = withReleaseDecision(allProjectsRMCards);
    cache.set(key, cards);
    return cards;
  }

  const map = role === 'BA / PO' ? releaseCardModulesBA : releaseCardModules;
  const loader = map[projectName];
  if (loader) {
    try {
      const mod = await loader();
      cache.set(key, mod.default);
      return mod.default;
    } catch { /* fall through to default */ }
  }

  cache.set(key, allProjectsReleaseCards);
  return allProjectsReleaseCards;
}
