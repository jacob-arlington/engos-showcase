import type { ProjectCardSet, RoleId } from '../../types';
import { allProjectsInsightsCards } from './allProjects';
import { PROJECT_META, ALL_PROJECTS_NAME } from '../projectMeta';
import { allProjectsEMCards } from '../projectCards/allProjects.em';
import { allProjectsStakeholderCards } from '../projectCards/allProjects.stakeholder';
import { getProjectCards } from '../projectCards';

const insightsCardModules: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub'),
  [PROJECT_META.worknest.name]:         () => import('./worknest'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2'),
};

const insightsCardModulesBA: Record<string, () => Promise<{ default: ProjectCardSet }>> = {
  [PROJECT_META.flowline.name]:        () => import('./flowline.ba'),
  [PROJECT_META.insightedge.name]:        () => import('./insightedge.ba'),
  [PROJECT_META.talentHub.name]:  () => import('./talentHub.ba'),
  [PROJECT_META.worknest.name]:         () => import('./worknest.ba'),
  [PROJECT_META.grantsPortal.name]:      () => import('./grantsPortal.ba'),
  [PROJECT_META.erpUpgradeQ2.name]:    () => import('./erpUpgradeQ2.ba'),
};

const cache = new Map<string, ProjectCardSet>();
cache.set(ALL_PROJECTS_NAME,                   allProjectsInsightsCards);
cache.set(`${ALL_PROJECTS_NAME}::INSIGHTS::EM`,          allProjectsEMCards);
cache.set(`${ALL_PROJECTS_NAME}::INSIGHTS::Stakeholder`, withStakeholderAudit(allProjectsStakeholderCards));

function withStakeholderAudit(source: ProjectCardSet): ProjectCardSet {
  return {
    ...source,
    sections: [...source.sections, {
      id: 'stakeholder-audit',
      title: 'Governance & Audit',
      cards: [{
        id: 'stakeholder-audit-trail',
        title: 'Audit Trail',
        subtitle: 'Read-only events and evidence · preview only',
        icon: 'Scroll',
        metric: { value: 'N/A', label: 'auditable events' },
        description: 'A role-filtered, read-only audit event feed is not connected yet.',
      }],
    }],
  };
}

function cacheKey(projectName: string, role?: RoleId): string {
  if (role === 'BA / PO')   return `${projectName}::INSIGHTS::BA`;
  if (role === 'Eng Manager') return `${projectName}::INSIGHTS::EM`;
  if (role === 'Stakeholder') return `${projectName}::INSIGHTS::Stakeholder`;
  return `${projectName}::INSIGHTS`;
}

export async function getInsightsCards(projectName: string, role?: RoleId): Promise<ProjectCardSet> {
  const key = cacheKey(projectName, role);
  if (cache.has(key)) return cache.get(key)!;

  // The selected project's role-specific cards are available in the shared catalog.
  if (role === 'Eng Manager') {
    const cards = await getProjectCards(projectName, role);
    cache.set(key, cards);
    return cards;
  }
  if (role === 'Stakeholder') {
    const cards = withStakeholderAudit(await getProjectCards(projectName, role));
    cache.set(key, cards);
    return cards;
  }

  const map = role === 'BA / PO' ? insightsCardModulesBA : insightsCardModules;
  const loader = map[projectName];
  if (loader) {
    try {
      const mod = await loader();
      cache.set(key, mod.default);
      return mod.default;
    } catch { /* fall through to default */ }
  }

  cache.set(key, allProjectsInsightsCards);
  return allProjectsInsightsCards;
}
