import type { ProjectCardSet } from '../../types';

const flowlineSDETCards: ProjectCardSet = {
  projectName: 'FlowLine',
  sections: [
    {
      id: 'fp-sdet-automation',
      title: 'FlowLine — Automation Suite',
      cards: [
        {
          id: 'fp-sdet-coverage',
          title: 'Automation Coverage',
          subtitle: 'FlowLine · current sprint',
          icon: 'Bot',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '96%', label: 'automated', color: 'var(--green)' },
          extraRows: [
            { label: 'Total test cases', value: '312' },
            { label: 'Automated', value: '300' },
            { label: 'Manual-only', value: '12' },
          ],
          statusLine: '✓ Above 90% target — logistics edge cases queued',
          actions: [
            { label: 'Coverage Map', icon: 'BarChart3' },
            { label: 'Generate Scripts', icon: 'Bot' },
          ],
        },
        {
          id: 'fp-sdet-ci',
          title: 'CI Pipeline Status',
          subtitle: 'FlowLine · GitHub Actions',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Green', label: 'all checks passing', color: 'var(--green)' },
          extraRows: [
            { label: 'Regression suite', value: '312/312 ✓' },
            { label: 'Smoke test', value: 'Passed ✓' },
            { label: 'Build time', value: '3m 48s' },
          ],
          statusLine: '✓ Clean run — all 312 tests passing',
          actions: [
            { label: 'View Runs', icon: 'ScrollText' },
            { label: 'Trigger Build', icon: 'Play' },
          ],
        },
        {
          id: 'fp-sdet-scripts',
          title: 'Script Generation Queue',
          subtitle: 'AI-generated · FlowLine stories',
          icon: 'Wand2',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '3', label: 'scripts pending' },
          description: 'Playwright scripts for FP-2041, FP-2044, FP-2048.',
          statusLine: 'LLM-as-Judge score 4.8/5.0 — ready for review',
          actions: [
            { label: 'Review Batch', icon: 'Eye' },
            { label: 'Approve All', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'fp-sdet-flaky',
          title: 'Flaky Test Register',
          subtitle: 'FlowLine · non-deterministic failures',
          icon: 'Shuffle',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2', label: 'flaky tests', color: 'var(--amber)' },
          extraRows: [
            { label: 'TC-8812', value: 'Timing issue · async' },
            { label: 'TC-9103', value: 'Race condition · login' },
          ],
          statusLine: 'Flake rate 0.6% — within policy; stabilise next sprint',
          actions: [
            { label: 'Browse Flaky', icon: 'FolderOpen' },
            { label: 'Auto-stabilise', icon: 'Wand2' },
          ],
        },
        {
          id: 'fp-sdet-self-heal',
          title: 'Self-Healing Activity',
          subtitle: 'FlowLine · auto-updated scripts',
          icon: 'RefreshCw',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4', label: 'healed this sprint', color: 'var(--green)' },
          description: '4 Playwright selectors updated after UI component rename.',
          statusLine: '✓ All self-heals successful — no manual intervention needed',
          actions: [
            { label: 'Healing Log', icon: 'ScrollText' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'fp-sdet-performance',
          title: 'Execution Performance',
          subtitle: 'FlowLine · suite runtime',
          icon: 'Zap',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '3m 48s', label: 'full suite runtime', color: 'var(--green)' },
          extraRows: [
            { label: 'Parallelism', value: '8 workers' },
            { label: 'P95 execution', value: '4m 12s' },
            { label: 'Trend', value: '−22s vs last sprint' },
          ],
          statusLine: '✓ Runtime improving — parallelism optimisation working',
          actions: [
            { label: 'Performance Report', icon: 'FileText' },
            { label: 'Tune Workers', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export { flowlineSDETCards };
export default flowlineSDETCards;
