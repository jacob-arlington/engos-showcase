import type { ProjectCardSet } from '../../types';

const worknestSDETCards: ProjectCardSet = {
  projectName: 'WorkNest',
  sections: [
    {
      id: 'ur-sdet-automation',
      title: 'WorkNest — Automation Suite',
      cards: [
        {
          id: 'ur-sdet-coverage',
          title: 'Automation Coverage',
          subtitle: 'WorkNest · current sprint',
          icon: 'Bot',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'automated', color: 'var(--green)' },
          extraRows: [
            { label: 'Total test cases', value: '198' },
            { label: 'Automated', value: '186' },
            { label: 'Manual-only', value: '12' },
          ],
          statusLine: '✓ Above 90% target — excellent automation coverage',
          actions: [
            { label: 'Coverage Map', icon: 'BarChart3' },
            { label: 'Generate Scripts', icon: 'Bot' },
          ],
        },
        {
          id: 'ur-sdet-ci',
          title: 'CI Pipeline Status',
          subtitle: 'WorkNest · GitHub Actions',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Green', label: 'all checks passing', color: 'var(--green)' },
          extraRows: [
            { label: 'Regression suite', value: '186/186 ✓' },
            { label: 'Smoke test', value: 'Passed ✓' },
            { label: 'Build time', value: '3m 22s' },
          ],
          statusLine: '✓ All 186 tests passing — CI green',
          actions: [
            { label: 'View Runs', icon: 'ScrollText' },
            { label: 'Trigger Build', icon: 'Play' },
          ],
        },
        {
          id: 'ur-sdet-scripts',
          title: 'Script Generation Queue',
          subtitle: 'AI-generated · WorkNest stories',
          icon: 'Wand2',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '2', label: 'scripts pending' },
          description: 'Playwright scripts for UR-0614, UR-0617 — workspace management flows.',
          statusLine: 'LLM-as-Judge score 4.7/5.0 — ready for review',
          actions: [
            { label: 'Review Batch', icon: 'Eye' },
            { label: 'Approve All', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'ur-sdet-flaky',
          title: 'Flaky Test Register',
          subtitle: 'WorkNest · non-deterministic',
          icon: 'Shuffle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0', label: 'flaky tests', color: 'var(--green)' },
          description: 'No flaky tests detected this sprint. Flake rate: 0.0%.',
          statusLine: '✓ Zero flaky tests — automation suite fully stable',
          actions: [
            { label: 'Browse All Tests', icon: 'FolderOpen' },
            { label: 'Flake History', icon: 'ScrollText' },
          ],
        },
        {
          id: 'ur-sdet-self-heal',
          title: 'Self-Healing Activity',
          subtitle: 'WorkNest · auto-updated scripts',
          icon: 'RefreshCw',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '3', label: 'healed this sprint', color: 'var(--green)' },
          description: '3 scripts auto-updated after workspace API v2 rollout — all successful.',
          statusLine: '✓ All self-heals successful — no manual intervention needed',
          actions: [
            { label: 'Healing Log', icon: 'ScrollText' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'ur-sdet-performance',
          title: 'Execution Performance',
          subtitle: 'WorkNest · suite runtime',
          icon: 'Zap',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '3m 22s', label: 'full suite runtime', color: 'var(--green)' },
          extraRows: [
            { label: 'Parallelism', value: '8 workers' },
            { label: 'P95 execution', value: '4m 01s' },
            { label: 'Trend', value: '−18s vs last sprint' },
          ],
          statusLine: '✓ Fastest suite across all projects — runtime improving',
          actions: [
            { label: 'Performance Report', icon: 'FileText' },
            { label: 'Tune Workers', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export { worknestSDETCards };
export default worknestSDETCards;
