import type { ProjectCard, ProjectCardSet } from '../../types';

export const ROLE_TRANSFORMED_CARD_TITLES = ['Test Review Queue'] as const;

/** The fixture card definitions are shared, but approval belongs to the QA Lead. */
export function qaCardsForRole(source: ProjectCardSet, role: 'QA Engineer' | 'QA Lead'): ProjectCardSet {
  if (role === 'QA Engineer') {
    return {
      ...source,
      sections: source.sections.map(section => ({
        ...section,
        cards: section.cards.map(card => ({
          ...card,
          title: /(?:approval queue|approval backlog)/i.test(card.title) ? ROLE_TRANSFORMED_CARD_TITLES[0] : card.title,
          subtitle: /(?:approval queue|approval backlog)/i.test(card.title)
            ? 'Review drafts and submit for lead approval'
            : card.subtitle,
          actions: card.actions?.filter(action => !/\bapprov(?:e|al)\b|\bcertif(?:y|ication)\b/i.test(action.label)),
        })),
      })),
    };
  }

  const hasApprovalQueue = source.sections.some(section =>
    section.cards.some(card => /approval (?:queue|backlog)/i.test(card.title)),
  );
  const oversightCards: ProjectCard[] = [
    ...(!hasApprovalQueue ? [{
      id: 'qa-lead-test-approvals',
      title: 'Test Approval Queue',
      subtitle: 'CERTIFY gate · preview only',
      icon: 'CheckCircle',
      metric: { value: 'N/A', label: 'awaiting lead decision' },
      description: 'Test approval workflow is not connected yet.',
    }] : []),
    {
      id: 'qa-lead-team-workload',
      title: 'Team Workload',
      subtitle: 'RI test-case review assignments · API calculated',
      icon: 'Users',
      metric: { value: 'N/A', label: 'team capacity' },
      description: 'Current assigned RI-generated test-case reviews; overall team capacity is not measured.',
    },
    {
      id: 'qa-lead-ai-spend',
      title: 'AI Spend & Budget',
      subtitle: 'Usage and cost · preview only',
      icon: 'Brain',
      metric: { value: 'N/A', label: 'spend telemetry' },
      description: 'Usage, cost, and budget telemetry is not connected yet.',
    },
  ];

  return {
    ...source,
    sections: [...source.sections, { id: 'qa-lead-oversight', title: 'Lead Oversight', cards: oversightCards }],
  };
}
