import type { ProjectCardSet } from '../../types';

export const allProjectsDevCards: ProjectCardSet = {
  projectName: 'All Projects',
  sections: [
    {
      id: 'dev-tools',
      title: '🛠️ Developer Tools',
      cards: [
        {
          id: 'dev-delivery-metrics',
          title: 'Delivery Metrics',
          subtitle: '',
          icon: 'TrendingUp',
          iconColor: 'accent-green',
          span: 12,
          metric: { value: 'N/A', label: 'on-time delivery' },
          description: 'Delivery evidence from selected Jira and Azure DevOps stories.',
          extraRows: [
            { label: 'Cycle Time', value: 'N/A' },
            { label: 'Throughput', value: 'N/A' },
            { label: 'Due-date evidence coverage', value: 'N/A' },
            { label: 'Delivered on time', value: 'N/A' },
            { label: 'Delivered late', value: 'N/A' },
          ],
        },
        {
          id: 'dev-code-health',
          title: 'Code Health',
          subtitle: 'Static analysis & quality metrics',
          icon: 'Wrench',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'A-', label: 'grade' },
          description: 'Shows code quality, complexity, duplication, and lint issues.',
          actions: [
            { label: 'View Health', icon: 'BarChart2', onClick: 'dev-code-health' },
          ],
        },
        {
          id: 'dev-security',
          title: 'Security Findings',
          subtitle: 'Open CVEs and policy violations',
          icon: 'ShieldCheck',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '2', label: 'active issues' },
          description: 'Shows current security alerts and policy violations.',
          actions: [
            { label: 'View Issues', icon: 'AlertTriangle', onClick: 'dev-security' },
          ],
        },
      ],
    },
  ],
};
