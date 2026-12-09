import type { ProjectCardSet } from '../../types';

const talentHubSDETCards: ProjectCardSet = {
  projectName: 'SQ Talent Portal',
  sections: [
    {
      id: 'sq-sdet-automation',
      title: 'SQ Talent Portal — Automation Suite',
      cards: [
        {
          id: 'sq-sdet-coverage',
          title: 'Automation Coverage',
          subtitle: 'SQ Talent Portal · current sprint',
          icon: 'Bot',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '68%', label: 'automated', color: 'var(--amber)' },
          extraRows: [
            { label: 'Total test cases', value: '186' },
            { label: 'Automated', value: '126' },
            { label: 'Manual-only', value: '60' },
          ],
          statusLine: '⚠ Below 80% target — shortlisting flow scripts blocked',
          actions: [
            { label: 'Coverage Map', icon: 'BarChart3' },
            { label: 'Generate Scripts', icon: 'Bot' },
          ],
        },
        {
          id: 'sq-sdet-ci',
          title: 'CI Pipeline Status',
          subtitle: 'SQ Talent Portal · GitHub Actions',
          icon: 'Activity',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'Partial', label: '47 tests blocked', color: 'var(--amber)' },
          extraRows: [
            { label: 'Regression suite', value: '79/126 passed' },
            { label: 'Smoke test', value: 'Partial — API failure' },
            { label: 'Build time', value: '4m 58s' },
          ],
          statusLine: '47 tests blocked — WorkNest API v2 contract change broke scripts',
          highlightBox: { text: '⚠ WorkNest API v2 response schema changed — 47 automation scripts need selector/assertion updates', color: 'amber' },
          actions: [
            { label: 'View Runs', icon: 'ScrollText' },
            { label: 'Investigate Failures', icon: 'Search' },
          ],
        },
        {
          id: 'sq-sdet-scripts',
          title: 'Script Generation Queue',
          subtitle: 'AI-generated · SQ Talent stories',
          icon: 'Wand2',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '6', label: 'scripts pending' },
          description: 'Cypress scripts for SQT-0412, SQT-0418 and 4 others — shortlisting flows.',
          statusLine: 'LLM-as-Judge 4.3/5.0 — API contract context needed',
          actions: [
            { label: 'Review Batch', icon: 'Eye' },
            { label: 'Approve All', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'sq-sdet-flaky',
          title: 'Flaky Test Register',
          subtitle: 'SQ Talent Portal · non-deterministic',
          icon: 'Shuffle',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '4', label: 'flaky tests', color: 'var(--amber)' },
          extraRows: [
            { label: 'TC-5521', value: 'API timeout · worknest' },
            { label: 'TC-5534', value: 'Race · shortlist filter' },
            { label: 'TC-5541', value: 'Timeout · search index' },
            { label: 'TC-5558', value: 'Mock drift · profile' },
          ],
          statusLine: 'Flake rate 3.2% — critical, above 1% policy threshold',
          highlightBox: { text: '🔴 Flake rate 3.2% — significantly above 1% threshold; WorkNest API instability primary cause', color: 'red' },
          actions: [
            { label: 'Browse Flaky', icon: 'FolderOpen' },
            { label: 'Auto-stabilise', icon: 'Wand2' },
          ],
        },
        {
          id: 'sq-sdet-self-heal',
          title: 'Self-Healing Activity',
          subtitle: 'SQ Talent Portal · auto-updates',
          icon: 'RefreshCw',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '3', label: 'healed; 4 failed', color: 'var(--amber)' },
          description: '4 healing failures — WorkNest API v2 changes too large for auto-repair.',
          statusLine: '4 scripts need manual update — WorkNest contract update required',
          actions: [
            { label: 'Healing Log', icon: 'ScrollText' },
            { label: 'Fix Failed', icon: 'Wrench' },
          ],
        },
        {
          id: 'sq-sdet-performance',
          title: 'Execution Performance',
          subtitle: 'SQ Talent Portal · suite runtime',
          icon: 'Zap',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '4m 58s', label: 'suite runtime', color: 'var(--amber)' },
          extraRows: [
            { label: 'Parallelism', value: '6 workers' },
            { label: 'P95 execution', value: '7m 02s' },
            { label: 'Trend', value: '+1m 12s (API timeouts)' },
          ],
          statusLine: '⚠ Runtime degraded — WorkNest API timeouts adding overhead',
          actions: [
            { label: 'Performance Report', icon: 'FileText' },
            { label: 'Tune Workers', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export { talentHubSDETCards };
export default talentHubSDETCards;
