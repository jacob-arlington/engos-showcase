import type { ProjectCardSet } from '../../types';

const insightEdgeSDETCards: ProjectCardSet = {
  projectName: 'InsightEdge Engine',
  sections: [
    {
      id: 'sm-sdet-automation',
      title: 'InsightEdge — Automation Suite',
      cards: [
        {
          id: 'sm-sdet-coverage',
          title: 'Automation Coverage',
          subtitle: 'InsightEdge · current sprint',
          icon: 'Bot',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '71%', label: 'automated', color: 'var(--amber)' },
          extraRows: [
            { label: 'Total test cases', value: '218' },
            { label: 'Automated', value: '155' },
            { label: 'Manual-only', value: '63' },
          ],
          statusLine: '⚠ Below 80% target — payment engine flows manual',
          actions: [
            { label: 'Coverage Map', icon: 'BarChart3' },
            { label: 'Generate Scripts', icon: 'Bot' },
          ],
        },
        {
          id: 'sm-sdet-ci',
          title: 'CI Pipeline Status',
          subtitle: 'InsightEdge · GitHub Actions',
          icon: 'Activity',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'Partial', label: '1 suite failing', color: 'var(--amber)' },
          extraRows: [
            { label: 'Regression suite', value: '155/218 — 63 skipped' },
            { label: 'Smoke test', value: 'Passed ✓' },
            { label: 'Build time', value: '5m 12s' },
          ],
          statusLine: '63 tests skipped — async mock failures in payment module',
          highlightBox: { text: '⚠ Payment engine async mock causing 3 flaky failures — timing race in settlement flow', color: 'amber' },
          actions: [
            { label: 'View Runs', icon: 'ScrollText' },
            { label: 'Investigate Failures', icon: 'Search' },
          ],
        },
        {
          id: 'sm-sdet-scripts',
          title: 'Script Generation Queue',
          subtitle: 'AI-generated · InsightEdge stories',
          icon: 'Wand2',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '5', label: 'scripts pending' },
          description: 'Cypress scripts for SM-0312, SM-0318, SM-0321 and 2 others.',
          statusLine: 'LLM-as-Judge score 4.4/5.0 — payment domain review needed',
          actions: [
            { label: 'Review Batch', icon: 'Eye' },
            { label: 'Approve All', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'sm-sdet-flaky',
          title: 'Flaky Test Register',
          subtitle: 'InsightEdge · non-deterministic',
          icon: 'Shuffle',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '3', label: 'flaky tests', color: 'var(--amber)' },
          extraRows: [
            { label: 'TC-4451', value: 'Async mock · payment' },
            { label: 'TC-4462', value: 'Race condition · queue' },
            { label: 'TC-4489', value: 'Timeout · settlement' },
          ],
          statusLine: 'Flake rate 1.4% — above 1% threshold; fix required',
          highlightBox: { text: '⚠ Flake rate above policy threshold (1.4% > 1%) — 3 payment engine tests need stabilisation', color: 'amber' },
          actions: [
            { label: 'Browse Flaky', icon: 'FolderOpen' },
            { label: 'Auto-stabilise', icon: 'Wand2' },
          ],
        },
        {
          id: 'sm-sdet-self-heal',
          title: 'Self-Healing Activity',
          subtitle: 'InsightEdge · auto-updated scripts',
          icon: 'RefreshCw',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2', label: 'healed this sprint', color: 'var(--amber)' },
          description: '2 scripts updated; 1 healing failed — manual fix required for payment selector.',
          statusLine: '1 self-heal failed — payment modal selector requires manual update',
          actions: [
            { label: 'Healing Log', icon: 'ScrollText' },
            { label: 'Fix Failed', icon: 'Wrench' },
          ],
        },
        {
          id: 'sm-sdet-performance',
          title: 'Execution Performance',
          subtitle: 'InsightEdge · suite runtime',
          icon: 'Zap',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '5m 12s', label: 'suite runtime', color: 'var(--amber)' },
          extraRows: [
            { label: 'Parallelism', value: '6 workers' },
            { label: 'P95 execution', value: '7m 30s' },
            { label: 'Trend', value: '+48s vs last sprint' },
          ],
          statusLine: '⚠ Runtime increasing — payment mock delays adding overhead',
          actions: [
            { label: 'Performance Report', icon: 'FileText' },
            { label: 'Tune Workers', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export { insightEdgeSDETCards };
export default insightEdgeSDETCards;
